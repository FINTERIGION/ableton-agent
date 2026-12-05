"""Meta, handshake, and undo/redo handlers."""

from .common import CommandError


def _get_live_version(app):
    try:
        major = app.get_major_version()
        minor = app.get_minor_version()
        bugfix = app.get_bugfix_version()
        return "%d.%d.%d" % (major, minor, bugfix)
    except Exception:
        return "unknown"


def handle_ping(ctx, params):
    return {
        "pong": True,
        "script_version": ctx.script_version,
        "protocol_version": ctx.protocol_version,
        "state_revision": ctx.state_revision,
    }


def handle_get_script_info(ctx, params):
    app = ctx.get_application()
    live_song = ctx.get_song()
    return {
        "script_name": "AbletonAgent",
        "script_version": ctx.script_version,
        "protocol_version": ctx.protocol_version,
        "framework": ctx.framework_name,
        "live_version": _get_live_version(app),
        "state_revision": ctx.state_revision,
        "capabilities": {
            "atomic_undo": callable(getattr(live_song, "begin_undo_step", None)),
            "scale_awareness": hasattr(live_song, "root_note") and hasattr(live_song, "scale_name"),
            "extended_midi_notes": True,
            "time_sliced_browser_scan": True,
            "exact_volume_db_lut": True,
            "return_and_master_devices": True,
            "synced_arrangement_transport": True,
            "device_reorder_and_delete": True,
            "device_sidechain_routing": True,
            "musical_context_snapshot": True,
            "clip_duplication_and_partial_edit": True,
        },
    }


def handle_undo(ctx, params):
    steps = int(params.get("steps", 1))
    if steps < 1 or steps > 20:
        raise CommandError("ERR_INVALID_PARAM", "steps must be between 1 and 20.")
    live_song = ctx.get_song()
    performed = 0
    for _ in range(steps):
        if getattr(live_song, "can_undo", True):
            live_song.undo()
            performed += 1
        else:
            break
    ctx.bump_revision()
    return {
        "undone_steps": performed,
        "can_undo": bool(getattr(live_song, "can_undo", False)),
        "can_redo": bool(getattr(live_song, "can_redo", False)),
    }


def handle_redo(ctx, params):
    steps = int(params.get("steps", 1))
    if steps < 1 or steps > 20:
        raise CommandError("ERR_INVALID_PARAM", "steps must be between 1 and 20.")
    live_song = ctx.get_song()
    performed = 0
    for _ in range(steps):
        if getattr(live_song, "can_redo", True):
            live_song.redo()
            performed += 1
        else:
            break
    ctx.bump_revision()
    return {
        "redone_steps": performed,
        "can_undo": bool(getattr(live_song, "can_undo", False)),
        "can_redo": bool(getattr(live_song, "can_redo", False)),
    }
