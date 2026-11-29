"""Shared error types and LOM lookup helpers for Remote Script handlers."""


class CommandError(Exception):
    """Structured domain error returned cleanly over the framed protocol."""

    def __init__(self, code, message, details=None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details or {}


class DeferredResponse:
    """Returned by non-undo main-thread handlers that settle across Live ticks before replying."""

    def __init__(self, starter_fn):
        self.starter_fn = starter_fn


def track_kind_str(track):
    if getattr(track, "is_foldable", False):
        return "group"
    if getattr(track, "has_midi_input", False):
        return "midi"
    if getattr(track, "has_audio_input", False):
        return "audio"
    return "other"


def resolve_track(live_song, track_ref):
    """Resolve track_ref (int index, 'master', 'return:0', 'return:A', or track name)."""
    if track_ref is None:
        raise CommandError("ERR_INVALID_PARAM", "track_ref is required.")

    all_tracks = list(live_song.tracks)
    return_tracks = list(live_song.return_tracks)

    if isinstance(track_ref, int) and not isinstance(track_ref, bool):
        if 0 <= track_ref < len(all_tracks):
            return all_tracks[track_ref], "track", track_ref
        raise CommandError(
            "ERR_TRACK_NOT_FOUND",
            "Track index %d out of range (0..%d)." % (track_ref, len(all_tracks) - 1),
            {"track_count": len(all_tracks)},
        )

    ref_str = str(track_ref).strip()
    lower = ref_str.lower()

    if lower in ("master", "main"):
        return live_song.master_track, "master", -1

    if lower.startswith("return:"):
        key = ref_str.split(":", 1)[1].strip()
        if key.isdigit():
            idx = int(key)
            if 0 <= idx < len(return_tracks):
                return return_tracks[idx], "return", idx
            raise CommandError(
                "ERR_TRACK_NOT_FOUND",
                "Return track index %d out of range (0..%d)." % (idx, len(return_tracks) - 1),
            )
        if len(key) == 1 and key.isalpha():
            idx = ord(key.upper()) - ord("A")
            if 0 <= idx < len(return_tracks):
                return return_tracks[idx], "return", idx
        for idx, rtrack in enumerate(return_tracks):
            if rtrack.name.lower() == key.lower():
                return rtrack, "return", idx
        raise CommandError("ERR_TRACK_NOT_FOUND", "Return track '%s' not found." % key)

    if lower.startswith("track:"):
        key = ref_str.split(":", 1)[1].strip()
        if key.isdigit():
            return resolve_track(live_song, int(key))

    if ref_str.isdigit():
        return resolve_track(live_song, int(ref_str))

    matches = [(idx, t) for idx, t in enumerate(all_tracks) if t.name.lower() == lower]
    if len(matches) == 1:
        return matches[0][1], "track", matches[0][0]
    if len(matches) > 1:
        raise CommandError(
            "ERR_INVALID_PARAM",
            "Ambiguous track name '%s'; matched indices %s. Use numeric index instead."
            % (ref_str, [m[0] for m in matches]),
            {"matched_indices": [m[0] for m in matches]},
        )

    for idx, rtrack in enumerate(return_tracks):
        if rtrack.name.lower() == lower:
            return rtrack, "return", idx

    raise CommandError(
        "ERR_TRACK_NOT_FOUND",
        "Track '%s' not found." % ref_str,
        {"available_tracks": [{"index": i, "name": t.name} for i, t in enumerate(all_tracks)]},
    )


def resolve_device(track, device_ref):
    """Resolve a device on a track by index or case-insensitive name/class_name."""
    dev_list = list(track.devices)
    if isinstance(device_ref, int) and not isinstance(device_ref, bool):
        if 0 <= device_ref < len(dev_list):
            return dev_list[device_ref], device_ref
        raise CommandError(
            "ERR_DEVICE_NOT_FOUND",
            "Device index %d out of range on track '%s' (0..%d)."
            % (device_ref, track.name, len(dev_list) - 1),
        )

    ref_str = str(device_ref).strip()
    if ref_str.isdigit():
        return resolve_device(track, int(ref_str))

    lower = ref_str.lower()
    for idx, dev in enumerate(dev_list):
        if dev.name.lower() == lower:
            return dev, idx
    for idx, dev in enumerate(dev_list):
        if getattr(dev, "class_name", "").lower() == lower or lower in dev.name.lower():
            return dev, idx

    raise CommandError(
        "ERR_DEVICE_NOT_FOUND",
        "Device '%s' not found on track '%s'." % (ref_str, track.name),
        {"available_devices": [{"index": i, "name": d.name} for i, d in enumerate(dev_list)]},
    )


def resolve_parameter(device, param_key):
    """Find a DeviceParameter by index, exact name, case-insensitive name, or substring."""
    params = list(device.parameters)
    if isinstance(param_key, int) and not isinstance(param_key, bool):
        if 0 <= param_key < len(params):
            return params[param_key], param_key
        raise CommandError(
            "ERR_INVALID_PARAM",
            "Parameter index %d out of range on device '%s'." % (param_key, device.name),
        )

    # Strip accidental outer single/double quotes from serialized tool arguments
    key_str = str(param_key).strip().strip('"').strip("'").strip()
    if key_str.isdigit():
        return resolve_parameter(device, int(key_str))

    lower = key_str.lower()
    for idx, p in enumerate(params):
        if p.name == key_str:
            return p, idx
    for idx, p in enumerate(params):
        if p.name.lower() == lower:
            return p, idx
    for idx, p in enumerate(params):
        if lower in p.name.lower():
            return p, idx

    raise CommandError(
        "ERR_INVALID_PARAM",
        "Parameter '%s' not found on device '%s'." % (key_str, device.name),
        {"available_params": [p.name for p in params[:40]]},
    )


def check_revision(ctx, params):
    """Reject stale writes when expected_revision does not match current Live state."""
    expected = params.get("expected_revision")
    if expected is None:
        return
    current = ctx.state_revision
    if int(expected) != current:
        live_song = ctx.get_song()
        raise CommandError(
            "ERR_REVISION_MISMATCH",
            "Live project changed since last read (expected revision %s, current %s). "
            "Call get_project_overview to resync before writing." % (expected, current),
            {
                "expected_revision": int(expected),
                "current_revision": current,
                "tracks": [{"index": i, "name": t.name} for i, t in enumerate(live_song.tracks)],
            },
        )


def safe_str_for_value(param, value):
    try:
        return str(param.str_for_value(value)).strip()
    except Exception:
        return str(round(float(value), 4))
