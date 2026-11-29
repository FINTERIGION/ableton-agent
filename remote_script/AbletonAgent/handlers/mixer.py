"""Mixer control and exact Live str_for_value() dB <-> parameter curve mapper."""

from .common import CommandError, resolve_track, safe_str_for_value


def _parse_db_display(display_str):
    """Parse Ableton's str_for_value() output (e.g. '-6.0 dB', '0.0 dB', '-inf dB')."""
    text = str(display_str).strip().replace("\u2212", "-").replace(",", ".")
    lower = text.lower()
    if "inf" in lower or "\u221e" in lower or text == "-oo" or lower == "off":
        return None
    cleaned = lower.replace("db", "").strip()
    try:
        return float(cleaned)
    except ValueError:
        return None


class VolumeMapper:
    """Exact dB <-> LOM parameter value conversion isolated per taper curve (volume vs send)."""

    def __init__(self):
        # Keyed by (curve_signature, rounded_0.1_db) so Track Volume (+6 dB max)
        # and Send (0 dB max) never collide in cache.
        self._db_cache = {}
        self._max_db_cache = {}

    def _curve_signature(self, param):
        p_min = round(float(getattr(param, "min", 0.0)), 4)
        p_max = round(float(getattr(param, "max", 1.0)), 4)
        max_disp = safe_str_for_value(param, p_max)
        return (p_min, p_max, max_disp)

    def _max_db_for_curve(self, param, sig):
        if sig not in self._max_db_cache:
            parsed = _parse_db_display(sig[2])
            self._max_db_cache[sig] = parsed if parsed is not None else 6.0
        return self._max_db_cache[sig]

    def value_to_db(self, volume_param, value):
        parsed = _parse_db_display(safe_str_for_value(volume_param, value))
        if parsed is None:
            return None
        rounded = round(parsed, 2)
        return 0.0 if rounded == 0.0 else rounded

    def db_to_value(self, volume_param, target_db):
        target = float(target_db)
        p_min = float(getattr(volume_param, "min", 0.0))
        p_max = float(getattr(volume_param, "max", 1.0))
        sig = self._curve_signature(volume_param)
        max_db = self._max_db_for_curve(volume_param, sig)

        if target <= -70.0:
            return p_min
        if target >= max_db:
            return p_max

        cache_key = (sig, round(target, 1))
        if cache_key in self._db_cache:
            return self._db_cache[cache_key]

        low = p_min
        high = p_max
        best = p_min + 0.85 * (p_max - p_min)
        for _ in range(18):
            mid = 0.5 * (low + high)
            mid_db = _parse_db_display(safe_str_for_value(volume_param, mid))
            if mid_db is None or mid_db < target:
                low = mid
            else:
                high = mid
            best = mid

        self._db_cache[cache_key] = best
        return best


def _resolve_send_index(live_song, send_key, send_count):
    if isinstance(send_key, int):
        if 0 <= send_key < send_count:
            return send_key
        raise CommandError("ERR_INVALID_PARAM", "Send index %d out of range." % send_key)

    key_str = str(send_key).strip()
    if key_str.isdigit():
        return _resolve_send_index(live_song, int(key_str), send_count)

    if len(key_str) == 1 and key_str.isalpha():
        idx = ord(key_str.upper()) - ord("A")
        if 0 <= idx < send_count:
            return idx

    for idx, rtrack in enumerate(live_song.return_tracks):
        if idx < send_count and rtrack.name.lower() == key_str.lower():
            return idx

    raise CommandError("ERR_INVALID_PARAM", "Send target '%s' not found." % send_key)


def handle_set_mixer(ctx, params):
    live_song = ctx.get_song()
    updates = params.get("updates") or []
    if not isinstance(updates, list) or not updates:
        raise CommandError("ERR_INVALID_PARAM", "updates must be a non-empty list.")

    applied = []
    for item in updates:
        track, kind, idx = resolve_track(live_song, item.get("track_ref"))
        mixer_dev = track.mixer_device
        result_item = {"track_ref": item.get("track_ref"), "kind": kind, "index": idx, "name": track.name}

        if "volume_db" in item and item["volume_db"] is not None:
            raw_val = ctx.volume_mapper.db_to_value(mixer_dev.volume, float(item["volume_db"]))
            mixer_dev.volume.value = raw_val
            result_item["volume_db"] = ctx.volume_mapper.value_to_db(mixer_dev.volume, mixer_dev.volume.value)
            result_item["volume_display"] = safe_str_for_value(mixer_dev.volume, mixer_dev.volume.value)

        if "pan" in item and item["pan"] is not None:
            pan = max(-1.0, min(1.0, float(item["pan"])))
            mixer_dev.panning.value = pan
            result_item["pan"] = round(float(mixer_dev.panning.value), 3)

        if kind != "master":
            if "mute" in item and item["mute"] is not None:
                track.mute = bool(item["mute"])
                result_item["mute"] = bool(track.mute)
            if "solo" in item and item["solo"] is not None:
                track.solo = bool(item["solo"])
                result_item["solo"] = bool(track.solo)

        if "sends" in item and item["sends"] is not None:
            sends_list = list(getattr(mixer_dev, "sends", []))
            sends_applied = {}
            sends_spec = item["sends"]
            if isinstance(sends_spec, dict):
                pairs = list(sends_spec.items())
            elif isinstance(sends_spec, list):
                pairs = [(s.get("return_ref", i), s.get("level")) for i, s in enumerate(sends_spec)]
            else:
                raise CommandError("ERR_INVALID_PARAM", "sends must be a dict or list.")

            for send_key, level in pairs:
                s_idx = _resolve_send_index(live_song, send_key, len(sends_list))
                send_param = sends_list[s_idx]
                if isinstance(level, dict) and "db" in level:
                    raw = ctx.volume_mapper.db_to_value(send_param, float(level["db"]))
                elif isinstance(level, str) and "db" in level.lower():
                    parsed_db = _parse_db_display(level)
                    raw = (
                        float(getattr(send_param, "min", 0.0))
                        if parsed_db is None
                        else ctx.volume_mapper.db_to_value(send_param, parsed_db)
                    )
                else:
                    val = float(level)
                    raw = (
                        ctx.volume_mapper.db_to_value(send_param, val)
                        if val < 0.0
                        else max(0.0, min(1.0, val))
                    )
                send_param.value = raw
                sends_applied[str(s_idx)] = safe_str_for_value(send_param, send_param.value)
            result_item["sends"] = sends_applied

        applied.append(result_item)

    return {"updated": applied}
