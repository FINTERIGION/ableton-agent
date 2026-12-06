"""Command routing and atomic Undo transaction wrapper."""

from . import arrangement, browser, clips, devices, meta, mixer, song, tracks
from .common import CommandError, DeferredResponse, check_revision

# Command registry: (handler_fn, wraps_in_undo_step)
COMMANDS = {
    # Meta & Undo
    "ping": (meta.handle_ping, False),
    "get_script_info": (meta.handle_get_script_info, False),
    "undo": (meta.handle_undo, False),
    "redo": (meta.handle_redo, False),
    # Song & Transport
    "get_project_overview": (song.handle_get_project_overview, False),
    "get_musical_context": (song.handle_get_musical_context, False),
    "set_song_settings": (song.handle_set_song_settings, True),
    "set_locators": (song.handle_set_locators, False),
    "play_section": (song.handle_play_section, False),
    # Tracks
    "get_track_detail": (tracks.handle_get_track_detail, False),
    "create_track": (tracks.handle_create_track, True),
    "delete_track": (tracks.handle_delete_track, True),
    "rename_track": (tracks.handle_rename_track, True),
    "set_track_routing": (tracks.handle_set_track_routing, True),
    # Mixer
    "set_mixer": (mixer.handle_set_mixer, True),
    # Devices & Browser
    "scan_browser_chunk": (browser.handle_scan_browser_chunk, False),
    "close_browser_scan": (browser.handle_close_browser_scan, False),
    "load_device": (devices.handle_load_device, True),
    "get_drum_pads": (devices.handle_get_drum_pads, False),
    "get_device_params": (devices.handle_get_device_params, False),
    "set_device_params": (devices.handle_set_device_params, True),
    "set_device_routing": (devices.handle_set_device_routing, True),
    "delete_device": (devices.handle_delete_device, True),
    "move_device": (devices.handle_move_device, True),
    "inspect_device": (devices.handle_inspect_device, False),
    "rename_device": (devices.handle_rename_device, True),
    # Clips
    "write_midi_clip": (clips.handle_write_midi_clip, True),
    "read_clip_notes": (clips.handle_read_clip_notes, False),
    "import_audio_clip": (clips.handle_import_audio_clip, True),
    "edit_clip_properties": (clips.handle_edit_clip_properties, True),
    "duplicate_clip": (clips.handle_duplicate_clip, True),
    "edit_clip_notes": (clips.handle_edit_clip_notes, True),
    # Arrangement & Automation
    "batch_arrange": (arrangement.handle_batch_arrange, True),
    "write_clip_automation": (arrangement.handle_write_clip_automation, True),
}


def dispatch_command(ctx, command, params):
    entry = COMMANDS.get(command)
    if entry is None:
        raise CommandError("ERR_UNKNOWN_COMMAND", "Unknown command: %s" % command)

    handler, use_undo_step = entry
    if use_undo_step:
        check_revision(ctx, params)
        live_song = ctx.get_song()
        has_undo_tx = callable(getattr(live_song, "begin_undo_step", None)) and callable(
            getattr(live_song, "end_undo_step", None)
        )
        if has_undo_tx:
            live_song.begin_undo_step()
        try:
            result = handler(ctx, params)
            if not isinstance(result, DeferredResponse):
                ctx.bump_revision()
            return result
        except CommandError:
            raise
        except Exception:
            # Unexpected error mid-handler may have partially mutated Live state; bump revision defensively
            ctx.bump_revision()
            raise
        finally:
            if has_undo_tx:
                live_song.end_undo_step()
    return handler(ctx, params)


__all__ = ["CommandError", "COMMANDS", "DeferredResponse", "dispatch_command"]
