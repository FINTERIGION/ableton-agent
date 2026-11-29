"""Windows WASAPI Loopback audio capture (zero virtual audio cable) using PyAudioWPatch."""

from __future__ import annotations

import threading
import time
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class LoopbackDeviceInfo:
    index: int
    name: str
    channels: int
    sample_rate: int
    is_default: bool


class AudioCaptureError(RuntimeError):
    """Raised when Windows audio loopback capture cannot initialize or run."""


def _import_pyaudio():
    try:
        import pyaudiowpatch as pyaudio  # type: ignore[import-untyped]

        return pyaudio
    except ImportError as exc:
        raise AudioCaptureError(
            "PyAudioWPatch is not installed. Run `uv sync` on Windows to enable zero-cable WASAPI Loopback capture."
        ) from exc


def list_loopback_devices() -> list[LoopbackDeviceInfo]:
    """Enumerate Windows WASAPI loopback devices and identify the default speaker loopback."""
    pyaudio = _import_pyaudio()
    devices: list[LoopbackDeviceInfo] = []
    with pyaudio.PyAudio() as p:
        try:
            default_loopback = p.get_default_wasapi_loopback()
            default_idx = int(default_loopback["index"])
        except Exception:
            default_idx = -1

        for dev in p.get_loopback_device_info_generator():
            idx = int(dev["index"])
            devices.append(
                LoopbackDeviceInfo(
                    index=idx,
                    name=str(dev["name"]),
                    channels=max(1, int(dev["maxInputChannels"])),
                    sample_rate=int(round(float(dev["defaultSampleRate"]))),
                    is_default=(idx == default_idx),
                )
            )
    return devices


def resolve_capture_device(p: Any, device_query: str | None = None) -> dict[str, Any]:
    """Select default WASAPI loopback device, or match an explicit device name (e.g. ASIO/VB-Cable)."""
    if not device_query:
        try:
            return dict(p.get_default_wasapi_loopback())
        except Exception as exc:
            raise AudioCaptureError(
                f"Could not find Windows default WASAPI loopback output device: {exc}. "
                "Verify an active Windows playback device exists or pass audio_device explicitly."
            ) from exc

    q = device_query.strip().lower()
    # First search WASAPI loopback endpoints
    for dev in p.get_loopback_device_info_generator():
        if q in str(dev["name"]).lower():
            return dict(dev)

    # Fallback: search standard audio input devices (e.g., VB-Cable / VoiceMeeter / hardware loopback)
    for i in range(p.get_device_count()):
        dev = p.get_device_info_by_index(i)
        if int(dev.get("maxInputChannels", 0)) > 0 and q in str(dev["name"]).lower():
            return dict(dev)

    raise AudioCaptureError(
        f"No loopback or input audio device matched {device_query!r}. "
        "Run `ableton-agent doctor` to inspect available audio devices."
    )


def rotate_captures(captures_dir: Path, max_files: int = 20) -> None:
    if not captures_dir.is_dir():
        return
    wavs = sorted(captures_dir.glob("capture_*.wav"), key=lambda p: p.stat().st_mtime, reverse=True)
    for stale in wavs[max_files:]:
        try:
            stale.unlink()
        except OSError:
            pass


def record_loopback_wav(
    *,
    duration_sec: float,
    output_path: Path,
    audio_device: str | None = None,
    on_stream_ready: Any | None = None,
) -> dict[str, Any]:
    """Record Windows WASAPI loopback audio asynchronously so silent output never blocks forever.

    Calls `on_stream_ready()` right after opening the capture stream so Live playback starts in sync.
    """
    pyaudio = _import_pyaudio()
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    duration_sec = max(0.5, min(90.0, float(duration_sec)))

    frames: list[bytes] = []
    frames_lock = threading.Lock()
    stop_evt = threading.Event()

    with pyaudio.PyAudio() as p:
        dev = resolve_capture_device(p, audio_device)
        channels = min(2, max(1, int(dev["maxInputChannels"])))
        sample_rate = int(round(float(dev["defaultSampleRate"])))

        def _callback(in_data, frame_count, time_info, status_flags):
            if not stop_evt.is_set() and in_data:
                with frames_lock:
                    frames.append(in_data)
            return (None, pyaudio.paContinue)

        stream = p.open(
            format=pyaudio.paInt16,
            channels=channels,
            rate=sample_rate,
            input=True,
            input_device_index=int(dev["index"]),
            frames_per_buffer=1024,
            stream_callback=_callback,
        )
        try:
            stream.start_stream()
            t_start = time.monotonic()
            if callable(on_stream_ready):
                on_stream_ready()
            # on_stream_ready() includes multi-tick transport setup BEFORE audio starts playing;
            # only credit at most 0.10s (post-start verification tick) so musical tail is never truncated.
            elapsed = time.monotonic() - t_start
            post_start_credit = min(elapsed, 0.10)
            remaining = max(0.25, duration_sec - post_start_credit)
            stop_evt.wait(timeout=remaining)
        finally:
            stop_evt.set()
            try:
                stream.stop_stream()
                stream.close()
            except Exception:
                pass

    with frames_lock:
        raw_bytes = b"".join(frames)

    # If Windows WASAPI sent zero callbacks because audio was completely silent, emit clean silent WAV
    expected_bytes = int(sample_rate * duration_sec) * channels * 2
    if not raw_bytes:
        raw_bytes = b"\x00" * expected_bytes

    with wave.open(str(output_path), "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(2)  # 16-bit PCM
        wf.setframerate(sample_rate)
        wf.writeframes(raw_bytes)

    rotate_captures(output_path.parent)
    recorded_sec = len(raw_bytes) / float(sample_rate * channels * 2)
    return {
        "wav_path": str(output_path),
        "device_name": str(dev["name"]),
        "sample_rate": sample_rate,
        "channels": channels,
        "recorded_sec": round(recorded_sec, 2),
        "received_audio_frames": len(frames) > 0,
    }
