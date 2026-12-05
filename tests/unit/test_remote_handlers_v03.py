"""Unit tests for Remote Script v0.2.1 handlers: Arrangement sync, device params/move/delete, rename_track, duplicate_clip, edit_clip_notes."""

from __future__ import annotations

import sys
import types
from pathlib import Path

import pytest

REMOTE_HANDLERS_PARENT = Path(__file__).resolve().parents[2] / "remote_script"
if str(REMOTE_HANDLERS_PARENT) not in sys.path:
    sys.path.insert(0, str(REMOTE_HANDLERS_PARENT))

from AbletonAgent.handlers.clips import handle_duplicate_clip, handle_edit_clip_notes  # noqa: E402
from AbletonAgent.handlers.common import CommandError, DeferredResponse  # noqa: E402
from AbletonAgent.handlers.devices import (  # noqa: E402
    handle_delete_device,
    handle_get_device_params,
    handle_inspect_device,
    handle_load_device,
    handle_move_device,
)
from AbletonAgent.handlers.song import handle_play_section  # noqa: E402
from AbletonAgent.handlers.tracks import handle_rename_track  # noqa: E402


def _ensure_fake_live_module(monkeypatch):
    class _MidiNoteSpec:
        def __init__(
            self,
            *,
            pitch,
            start_time,
            duration,
            velocity=100,
            mute=False,
            probability=1.0,
            velocity_deviation=0.0,
            release_velocity=64.0,
        ):
            self.pitch = pitch
            self.start_time = start_time
            self.duration = duration
            self.velocity = velocity
            self.mute = mute
            self.probability = probability
            self.velocity_deviation = velocity_deviation
            self.release_velocity = release_velocity

    live_mod = types.ModuleType("Live")
    clip_ns = types.SimpleNamespace(MidiNoteSpecification=_MidiNoteSpec)
    live_mod.Clip = clip_ns
    monkeypatch.setitem(sys.modules, "Live", live_mod)


class _FakeParam:
    def __init__(
        self,
        name: str,
        value: float = 0.5,
        p_min: float = 0.0,
        p_max: float = 1.0,
        *,
        display: str | None = None,
        is_quantized: bool = False,
        is_enabled: bool = True,
        automation_state: int = 0,
        value_items: list[str] | None = None,
    ):
        self.name = name
        self.value = value
        self.min = p_min
        self.max = p_max
        self._display = display
        self.is_quantized = is_quantized
        self.is_enabled = is_enabled
        self.automation_state = automation_state
        if value_items is not None:
            self.value_items = value_items

    def str_for_value(self, v):
        if self._display is not None:
            return self._display
        return f"{v:.2f}"


class _FakeDevice:
    def __init__(self, name: str, class_name: str = "AudioEffect", params=None, live_ptr: int | None = None):
        self.name = name
        self.class_name = class_name
        self.is_active = True
        self.can_have_drum_pads = False
        self.parameters = list(params or [])
        self._live_ptr = live_ptr if live_ptr is not None else id(self)


class _FakeNote:
    def __init__(
        self,
        note_id: int,
        pitch: int,
        start_time: float,
        duration: float,
        velocity: float = 100.0,
        mute: bool = False,
        probability: float = 1.0,
        velocity_deviation: float = 0.0,
        release_velocity: float = 64.0,
    ):
        self.note_id = note_id
        self.pitch = pitch
        self.start_time = start_time
        self.duration = duration
        self.velocity = velocity
        self.mute = mute
        self.probability = probability
        self.velocity_deviation = velocity_deviation
        self.release_velocity = release_velocity


class _FakeMidiClip:
    def __init__(self, name: str, length: float, notes: list[_FakeNote] | None = None):
        self.name = name
        self.length = length
        self.is_midi_clip = True
        self.looping = True
        self.color_index = 1
        self._notes = list(notes or [])
        self._next_id = max((n.note_id for n in self._notes), default=0) + 1
        self.removed_ids_log: list[list[int]] = []

    def get_notes_extended(self, from_pitch, pitch_span, from_time, time_span):
        return [
            n
            for n in self._notes
            if from_pitch <= n.pitch < from_pitch + pitch_span
            and from_time <= n.start_time < from_time + time_span
        ]

    def remove_notes_by_id(self, ids):
        id_set = set(ids)
        self.removed_ids_log.append(list(ids))
        self._notes = [n for n in self._notes if n.note_id not in id_set]

    def remove_notes_extended(self, from_pitch, pitch_span, from_time, time_span):
        self._notes = [
            n
            for n in self._notes
            if not (
                from_pitch <= n.pitch < from_pitch + pitch_span
                and from_time <= n.start_time < from_time + time_span
            )
        ]

    def add_new_notes(self, specs):
        for sp in specs:
            self._notes.append(
                _FakeNote(
                    note_id=self._next_id,
                    pitch=sp.pitch,
                    start_time=sp.start_time,
                    duration=sp.duration,
                    velocity=sp.velocity,
                    mute=sp.mute,
                    probability=sp.probability,
                    velocity_deviation=sp.velocity_deviation,
                    release_velocity=sp.release_velocity,
                )
            )
            self._next_id += 1


class _FakeClipSlot:
    def __init__(self, clip=None):
        self.clip = clip

    @property
    def has_clip(self):
        return self.clip is not None

    def duplicate_clip_to(self, target_slot):
        src = self.clip
        cloned_notes = [
            _FakeNote(
                n.note_id,
                n.pitch,
                n.start_time,
                n.duration,
                n.velocity,
                n.mute,
                n.probability,
                n.velocity_deviation,
                n.release_velocity,
            )
            for n in src._notes
        ]
        target_slot.clip = _FakeMidiClip(src.name, src.length, cloned_notes)


class _FakeTrack:
    def __init__(self, name: str, *, is_midi: bool = True, devices=None, num_slots: int = 4):
        self.name = name
        self.has_midi_input = is_midi
        self.has_audio_input = not is_midi
        self.is_foldable = False
        self.color_index = 0
        self.devices = list(devices or [])
        self.clip_slots = [_FakeClipSlot() for _ in range(num_slots)]
        self.arrangement_clips = []

    def delete_device(self, idx: int):
        del self.devices[idx]


def test_play_section_arrangement_multi_tick_fixes_bta_loop_and_stale_cursor():
    """Simulate Live 12's real async quirks: bta bounces back, loop lags, continue_playing resumes stale beat."""

    class _QuirkyLiveSong:
        tempo = 140.0
        signature_numerator = 4
        signature_denominator = 4
        tracks = []
        return_tracks = []
        scenes = []

        def __init__(self):
            self.is_playing = True
            self._bta = True
            self._bta_clear_attempts = 0
            self._loop = False
            self._loop_set_attempts = 0
            self.loop_start = 0.0
            self.loop_length = 16.0
            self.current_song_time = 63.75  # Stale paused cursor near end of bar 16!
            self.stop_all_clips_args: list[tuple] = []
            self._continue_calls = 0

        @property
        def back_to_arranger(self):
            return self._bta

        @back_to_arranger.setter
        def back_to_arranger(self, val):
            self._bta_clear_attempts += 1
            # Simulate Live ignoring the very first same-tick clear after stop_all_clips
            if self._bta_clear_attempts >= 2:
                self._bta = bool(val)

        @property
        def loop(self):
            return self._loop

        @loop.setter
        def loop(self, val):
            self._loop_set_attempts += 1
            if self._loop_set_attempts >= 2:
                self._loop = bool(val)

        def stop_playing(self):
            self.is_playing = False

        def stop_all_clips(self, quantized=True):
            self.stop_all_clips_args.append((quantized,))

        def continue_playing(self):
            self._continue_calls += 1
            self.is_playing = True
            # Simulate Live's continue_playing jumping back to stale 63.75 on first start!
            if self._continue_calls == 1:
                self.current_song_time = 63.75

    class _TickCtx:
        def __init__(self, live_song):
            self._song = live_song
            self._disconnected = False
            self.scheduled: list = []

        def get_song(self):
            return self._song

        def schedule_message(self, ticks, cb):
            self.scheduled.append((ticks, cb))

        def pump_ticks(self, max_ticks=20):
            for _ in range(max_ticks):
                if not self.scheduled:
                    break
                batch = list(self.scheduled)
                self.scheduled.clear()
                for _t, cb in batch:
                    cb()

    song = _QuirkyLiveSong()
    ctx = _TickCtx(song)

    deferred = handle_play_section(
        ctx,
        {"action": "play", "mode": "arrangement", "start_beat": 48.0, "end_beat": 64.0, "loop": True},
    )
    assert isinstance(deferred, DeferredResponse)

    outcome: dict = {}
    deferred.starter_fn(lambda r: outcome.setdefault("ok", r), lambda e: outcome.setdefault("err", e))
    ctx.pump_ticks()

    assert "ok" in outcome
    res = outcome["ok"]
    assert res["is_playing"] is True
    assert res["back_to_arranger"] is False
    assert res["loop"] is True
    assert res["current_beat"] == pytest.approx(48.0, abs=0.1)
    assert res["current_bar"] == pytest.approx(13.0, abs=0.1)
    # Verified unquantized stop_all_clips(False) was used
    assert (False,) in song.stop_all_clips_args

    # Test action='prepare' (used by listen_and_analyze before opening WASAPI stream)
    song.is_playing = True
    song.current_song_time = 70.0
    prep_def = handle_play_section(
        ctx,
        {"action": "prepare", "mode": "arrangement", "start_beat": 24.0, "end_beat": 40.0, "loop": False},
    )
    assert isinstance(prep_def, DeferredResponse)
    prep_out: dict = {}
    prep_def.starter_fn(lambda r: prep_out.setdefault("ok", r), lambda e: prep_out.setdefault("err", e))
    ctx.pump_ticks()
    assert prep_out["ok"]["action"] == "prepare"
    assert prep_out["ok"]["is_playing"] is False
    assert prep_out["ok"]["back_to_arranger"] is False
    assert prep_out["ok"]["current_beat"] == pytest.approx(24.0)


def test_get_device_params_filtering_pagination_and_quantized_items():
    params = [_FakeParam(f"Param {i}", value=float(i) / 100.0) for i in range(93)]
    params[26] = _FakeParam("Flt 1 Freq", value=0.62, display="1.24 kHz", automation_state=1)
    params[27] = _FakeParam(
        "Flt 1 Type",
        value=0.0,
        p_min=0.0,
        p_max=2.0,
        display="Lowpass",
        is_quantized=True,
        value_items=["Lowpass", "Highpass", "Bandpass"],
    )
    params[28] = _FakeParam("Flt 1 Disabled", value=0.0, is_enabled=False)

    dev = _FakeDevice("Brutal Quad Saw", class_name="InstrumentVector", params=params)
    tr = _FakeTrack("Wobble Bass", devices=[dev])
    song = types.SimpleNamespace(tracks=[tr], return_tracks=[], master_track=_FakeTrack("Master"))
    ctx = types.SimpleNamespace(get_song=lambda: song)

    # Multi-token query finds param #26 beyond the old 16-param cap
    res_q = handle_get_device_params(ctx, {"track_ref": "Wobble Bass", "device_ref": 0, "query": "flt freq"})
    assert res_q["total_parameters"] == 93
    assert res_q["matched_count"] == 1
    assert res_q["parameters"][0]["index"] == 26
    assert res_q["parameters"][0]["name"] == "Flt 1 Freq"
    assert res_q["parameters"][0]["normalized_value"] == pytest.approx(0.62)
    assert res_q["parameters"][0]["automation_state"] == 1

    # Quantized value_items + only_enabled filter
    res_flt = handle_get_device_params(
        ctx, {"track_ref": 0, "device_ref": 0, "query": "flt", "only_enabled": True}
    )
    assert res_flt["matched_count"] == 2
    assert res_flt["parameters"][1]["value_items"] == ["Lowpass", "Highpass", "Bandpass"]

    # Pagination
    page = handle_get_device_params(ctx, {"track_ref": 0, "device_ref": 0, "offset": 20, "limit": 10})
    assert len(page["parameters"]) == 10
    assert page["parameters"][0]["index"] == 20
    assert page["has_more"] is True


def test_load_device_position_hints_move_device_and_delete_device():
    d0 = _FakeDevice("Wavetable", "InstrumentVector", live_ptr=100)
    d1 = _FakeDevice("[AI:CS] EQ Eight", "Eq8", live_ptr=101)
    d2 = _FakeDevice("[AI:OTT] OTT", "MultibandDynamics", live_ptr=102)
    tr = _FakeTrack("Wobble Bass", devices=[d0, d1, d2])
    tr2 = _FakeTrack("Other", devices=[])

    class _FakeBrowserItem:
        def __init__(self, name, uri, new_dev):
            self.name = name
            self.uri = uri
            self.is_loadable = True
            self._new_dev = new_dev

    roar_dev = _FakeDevice(
        "Roar",
        "Roar",
        params=[_FakeParam("Output", value=0.2, display="-12.0 dB")],
        live_ptr=103,
    )
    arp_dev = _FakeDevice(
        "Azimuth Arp Plucks",
        "InstrumentGroupDevice",
        params=[_FakeParam("Arp Rate", value=0.5, display="1/16")],
        live_ptr=104,
    )
    item_roar = _FakeBrowserItem("Roar", "uri:fx:roar", roar_dev)
    item_arp = _FakeBrowserItem("Azimuth Arp Plucks", "uri:snd:arp", arp_dev)

    class _FakeView:
        selected_track = tr

        def select_device(self, d):
            self.selected_device = d

    class _FakeSong:
        tracks = [tr, tr2]
        return_tracks = []
        master_track = _FakeTrack("Master")
        view = _FakeView()

        def move_device(self, dev, target_track, target_pos):
            # Simulate Live's pre-removal index semantics on same-track moves!
            for t in (tr, tr2):
                if dev in t.devices:
                    old_i = t.devices.index(dev)
                    if t is target_track:
                        insert_at = max(0, min(target_pos, len(t.devices)))
                        t.devices.pop(old_i)
                        if insert_at > old_i:
                            insert_at -= 1
                        insert_at = max(0, min(insert_at, len(t.devices)))
                        t.devices.insert(insert_at, dev)
                        return insert_at
                    t.devices.pop(old_i)
                    break
            insert_at = max(0, min(target_pos, len(target_track.devices)))
            target_track.devices.insert(insert_at, dev)
            return insert_at

    song = _FakeSong()

    class _FakeBrowser:
        def load_item(self, item):
            # Browser always appends to end before move_device repositions it
            song.view.selected_track.devices.append(item._new_dev)

    ctx = types.SimpleNamespace(
        get_song=lambda: song,
        get_application=lambda: types.SimpleNamespace(browser=_FakeBrowser()),
        browser_uri_cache={"uri:fx:roar": item_roar, "uri:snd:arp": item_arp},
    )

    # Load Roar right BEFORE [AI:OTT] OTT (index 2)
    ld = handle_load_device(
        ctx,
        {"track_ref": "Wobble Bass", "uri": "uri:fx:roar", "position": "before:[AI:OTT] OTT"},
    )
    assert [d["name"] for d in ld["device_chain"]] == ["Wavetable", "[AI:CS] EQ Eight", "Roar", "[AI:OTT] OTT"]
    assert ld["added_devices"][0]["index"] == 2
    assert any("-12.0 dB" in h for h in ld["hints"])

    # Move [AI:CS] EQ Eight rightward to 'after:Roar' -> compensates pre-removal shift cleanly!
    mv = handle_move_device(
        ctx,
        {"track_ref": "Wobble Bass", "device_ref": "[AI:CS] EQ Eight", "target_position": "after:Roar"},
    )
    assert [d["name"] for d in mv["target_devices"]] == ["Wavetable", "Roar", "[AI:CS] EQ Eight", "[AI:OTT] OTT"]
    assert mv["new_index"] == 2

    # Move Roar cross-track to 'Other'
    mv_cross = handle_move_device(
        ctx,
        {"track_ref": "Wobble Bass", "device_ref": "Roar", "target_track_ref": "Other", "target_position": 0},
    )
    assert mv_cross["target_track_name"] == "Other"
    assert [d.name for d in tr2.devices] == ["Roar"]

    # Load Arp preset -> surfaces Arpeggiator hint
    ld_arp = handle_load_device(ctx, {"track_ref": "Other", "uri": "uri:snd:arp", "position": 0})
    assert any("Arpeggiator" in h for h in ld_arp["hints"])

    # Delete single device
    dl = handle_delete_device(ctx, {"track_ref": "Other", "device_ref": "Roar"})
    assert dl["deleted"] is True and dl["deleted_device_name"] == "Roar"
    assert [d["name"] for d in dl["remaining_devices"]] == ["Azimuth Arp Plucks"]


def test_rename_track_duplicate_clip_and_edit_clip_notes(monkeypatch):
    _ensure_fake_live_module(monkeypatch)
    tr1 = _FakeTrack("1-MIDI", is_midi=True, num_slots=4)
    tr2 = _FakeTrack("2-MIDI", is_midi=True, num_slots=4)
    tr_aud = _FakeTrack("3-Audio", is_midi=False, num_slots=4)
    ret0 = _FakeTrack("A-Reverb", is_midi=False, num_slots=0)
    master = _FakeTrack("Master", is_midi=False, num_slots=0)

    song = types.SimpleNamespace(
        tracks=[tr1, tr2, tr_aud],
        return_tracks=[ret0],
        master_track=master,
        create_scene=lambda _idx: [t.clip_slots.append(_FakeClipSlot()) for t in (tr1, tr2, tr_aud)],
    )
    ctx = types.SimpleNamespace(get_song=lambda: song)

    # Rename default tracks
    r1 = handle_rename_track(ctx, {"track_ref": "1-MIDI", "name": "Supersaw Chords", "color_index": 5})
    assert r1["old_name"] == "1-MIDI" and r1["name"] == "Supersaw Chords" and r1["color_index"] == 5
    r2 = handle_rename_track(ctx, {"track_ref": "2-MIDI", "name": "Supersaw High"})
    assert r2["name"] == "Supersaw High"
    with pytest.raises(CommandError):
        handle_rename_track(ctx, {"track_ref": "master", "name": "Main"})

    # Seed clip on Supersaw Chords slot 0 (16 beats)
    src_notes = [
        _FakeNote(1, 53, 0.0, 8.0, 90.0),
        _FakeNote(2, 60, 0.0, 8.0, 88.0),
        _FakeNote(3, 53, 8.0, 7.9, 92.0),  # sustains past 15.0 -> should be trimmed!
        _FakeNote(4, 60, 15.25, 0.5, 86.0),  # starts after 15.0 -> should be removed!
    ]
    tr1.clip_slots[0].clip = _FakeMidiClip("Build Chords", 16.0, src_notes)

    # Duplicate cross-track to Supersaw High slot 0
    dup = handle_duplicate_clip(
        ctx,
        {
            "source_track_ref": "Supersaw Chords",
            "source_slot_index": 0,
            "target_track_ref": "Supersaw High",
            "target_slot_index": 0,
            "name": "Build Chords High",
        },
    )
    assert dup["duplicated"] is True and dup["clip_name"] == "Build Chords High"
    assert len(tr2.clip_slots[0].clip._notes) == 4

    # Reject MIDI -> Audio cross-track duplicate
    with pytest.raises(CommandError):
        handle_duplicate_clip(
            ctx,
            {
                "source_track_ref": "Supersaw Chords",
                "source_slot_index": 0,
                "target_track_ref": "3-Audio",
                "target_slot_index": 0,
            },
        )

    # Surgical trim_end with pre_drop_gap_beats=1.0 on Supersaw Chords
    tr_res = handle_edit_clip_notes(
        ctx,
        {"track_ref": "Supersaw Chords", "action": "trim_end", "pre_drop_gap_beats": 1.0},
    )
    assert tr_res["removed_count"] == 1
    assert tr_res["modified_count"] == 1
    assert tr_res["remaining_note_count"] == 3
    ch_notes = tr1.clip_slots[0].clip._notes
    assert all(n.start_time + n.duration <= 15.0 + 1e-4 for n in ch_notes)
    # Untouched notes (ids 1 & 2) were NEVER removed!
    assert tr1.clip_slots[0].clip.removed_ids_log == [[3, 4]]

    # Transpose Supersaw High +12 semitones
    tp_res = handle_edit_clip_notes(
        ctx,
        {"track_ref": "Supersaw High", "action": "transpose", "semitones": 12},
    )
    assert tp_res["modified_count"] == 4
    assert sorted(n.pitch for n in tr2.clip_slots[0].clip._notes) == [65, 65, 72, 72]

    # Scale velocity & delete_range
    sv_res = handle_edit_clip_notes(
        ctx,
        {"track_ref": "Supersaw High", "action": "scale_velocity", "velocity_delta": -10},
    )
    assert sv_res["modified_count"] == 4
    dr_res = handle_edit_clip_notes(
        ctx,
        {"track_ref": "Supersaw High", "action": "delete_range", "start_beat": 8.0, "end_beat": 16.0},
    )
    assert dr_res["removed_count"] == 2 and dr_res["remaining_note_count"] == 2


def test_load_device_compact_preview_and_inspect_device_full_params():
    params = [
        _FakeParam(f"Disabled {i}", value=0.0, is_enabled=False) if i % 3 == 0 else _FakeParam(f"Knob {i}", value=0.5, display=f"{i} %")
        for i in range(30)
    ]
    params[1] = _FakeParam("NaN Knob", value=float("nan"), display="0 dB")
    synth = _FakeDevice("Drift", "Drift", params=params, live_ptr=201)
    tr = _FakeTrack("Lead", devices=[])

    class _Item:
        name = "Drift"
        uri = "uri:inst:drift"
        is_loadable = True

    class _View:
        selected_track = tr

        def select_device(self, d):
            self.selected_device = d

    song = types.SimpleNamespace(
        tracks=[tr],
        return_tracks=[],
        master_track=_FakeTrack("Master"),
        view=_View(),
    )

    class _Browser:
        def load_item(self, _item):
            tr.devices.append(synth)

    ctx = types.SimpleNamespace(
        get_song=lambda: song,
        get_application=lambda: types.SimpleNamespace(browser=_Browser()),
        browser_uri_cache={"uri:inst:drift": _Item()},
    )

    ld = handle_load_device(ctx, {"track_ref": "Lead", "uri": "uri:inst:drift"})
    added = ld["added_devices"][0]
    assert added["parameter_count"] == 30
    assert len(added["parameters"]) == 12
    assert all(set(p.keys()) == {"index", "name", "display"} for p in added["parameters"])
    assert all(not p["name"].startswith("Disabled") for p in added["parameters"])

    # inspect_device and get_device_params retain full parameter fields and sanitize non-finite floats
    insp = handle_inspect_device(ctx, {"track_ref": "Lead", "device_ref": 0})
    assert len(insp["device"]["parameters"]) == 30
    assert insp["device"]["parameters"][1]["value"] == 0.0
    assert "normalized_value" in insp["device"]["parameters"][2]


def test_dump_json_sanitizes_non_finite_and_invalid_chars():
    import json

    from ableton_agent.mcp_server.context import dump_json

    raw = dump_json(
        {
            "ok": True,
            "nan_val": float("nan"),
            "inf_val": float("inf"),
            "ninf_val": float("-inf"),
            "clean_str": "电钢\x00Rhodes\x07\ud800\n第二行\tOK",
            "nested": [{"x": float("nan"), "flag": True, "count": 3}],
        }
    )
    parsed = json.loads(raw)
    assert parsed["ok"] is True
    assert parsed["nan_val"] is None
    assert parsed["inf_val"] is None
    assert parsed["ninf_val"] is None
    assert parsed["clean_str"] == "电钢Rhodes\n第二行\tOK"
    assert parsed["nested"] == [{"x": None, "flag": True, "count": 3}]
