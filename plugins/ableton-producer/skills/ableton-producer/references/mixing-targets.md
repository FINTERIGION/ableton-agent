# Mixing Targets & 10-Genre Acoustic Diagnostic Decision Tree

## 10-Genre Acoustic Targets (`listen_and_analyze`)

| Genre (`genre` key) | Integrated LUFS | True Peak | Crest Min | Sub Max | Bass Range | Low-Mid Max | High Range |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `lofi_hiphop` | `-15.0 .. -10.5` | `<= -1.0` | `7.0 dB` | `24%` | `18–48%` | `34%` | `2–18%` |
| `ambient` | `-20.0 .. -13.0` | `<= -1.0` | `9.0 dB` | `25%` | `12–42%` | `36%` | `2–22%` |
| **`chillstep`** | **`-13.5 .. -9.5`** | **`<= -1.0`** | **`7.0 dB`** | **`34%`** | **`20–48%`** | **`30%`** | **`4–20%`** |
| `deep_house` | `-12.0 .. -7.5` | `<= -1.0` | `5.5 dB` | `30%` | `22–48%` | `28%` | `5–24%` |
| `synthwave` | `-13.0 .. -8.5` | `<= -1.0` | `6.0 dB` | `25%` | `20–45%` | `30%` | `6–26%` |
| `melodic_techno` | `-11.0 .. -6.5` | `<= -1.0` | `5.0 dB` | `34%` | `22–50%` | `26%` | `6–25%` |
| `uk_garage` | `-11.5 .. -7.5` | `<= -1.0` | `6.0 dB` | `32%` | `22–48%` | `28%` | `6–26%` |
| `liquid_dnb` | `-10.5 .. -6.5` | `<= -1.0` | `5.5 dB` | `34%` | `18–45%` | `26%` | `8–30%` |
| `future_bass` | `-10.5 .. -6.0` | `<= -1.0` | `5.0 dB` | `32%` | `18–45%` | `28%` | `8–30%` |
| `dubstep` | `-9.5 .. -5.5` | `<= -1.0` | `4.5 dB` | `36%` | `20–48%` | `26%` | `8–32%` |

---

## Acoustic Warning Fix Decision Tree

When `listen_and_analyze()` returns warnings, translate them systematically into concrete DAW actions and re-test:

| Diagnostic Warning | Root Cause | Recommended Fix Sequence |
| :--- | :--- | :--- |
| `SILENCE_DETECTED` | Muted tracks, Session/Arrangement mismatch, or Live output routed away from Windows default device | 1. Call `get_project_overview()` to verify `mute=False` and clips exist in `start_bar..end_bar`.<br>2. Confirm `mode="arrangement"` vs `mode="session"`.<br>3. Ask user to verify Live `Audio Output Device` uses Windows default output (or pass `audio_device`). |
| `CLIPPING_RISK` (`true_peak_dbtp > -1.0`) | Master bus pushing past ceiling or missing Limiter | 1. Ensure `master` has `apply_semantic_chain("master", "master_chain", {"ceiling_db": -1.0, "loudness": ...})`.<br>2. Trim loudest track faders by `-2.0` to `-3.0 dB` via `set_mixer()`. |
| `MUDDY_LOW_MIDS` (`250–800 Hz` too high) | Chords, pads, reverb returns, and bass fighting in the 300 Hz region | 1. Raise `low_cut_hz` to `150–220 Hz` on Chords, Pads, Motif, and Reverb Return via `apply_semantic_chain`.<br>2. Lower Chords volume by `1.5–2 dB` or add `pump_duck` (`duck_amount=35..55`, `rate="1/4"` or `"1/2"`). |
| `EXCESS_SUB` (`20–60 Hz` too high) | Unfiltered low-end rumble on non-bass instruments or loud sub | 1. High-pass non-bass tracks (`low_cut_hz >= 110`, including `ott_polish` `low_cut_hz`!).<br>2. Trim Sub/Bass track by `-1.5` to `-3.0 dB` via `set_mixer()`. |
| `BOOMY_BASS` (`60–250 Hz` too high) | Over-boosted mid-bass / kick body masking clarity | 1. Lower Bass/Kick fader by `1.5–2.5 dB` via `set_mixer()`.<br>2. Reduce `warmth` on `channel_strip` or slightly raise `low_cut_hz` on mid-bass layers. |
| `THIN_BASS` (`60–250 Hz` too low) | Sub/bass tucked too far back or over-high-passed | 1. Add `warmth` (`30–45`) on Bass/Kick `channel_strip`.<br>2. Boost Bass/Kick track by `+1.5` to `+3.0 dB` via `set_mixer()`. |
| `HARSH_HIGHS` (`4–20 kHz` too high) | Bright hi-hats, aggressive OTT/saturation, or sharp synth filter | 1. Lower `presence` (`-2` to `-3 dB`), set `ott_polish` `high_tame_db=-2.0`, or lower `air` on Master.<br>2. Trim Hi-Hat / Drums level or darken synth cutoff with `set_device_params()`. |
| `DULL_MIX` (`4–20 kHz` too low) | Over-filtered chords/drums or lack of modern upper-mid sheen | 1. On Future Bass / Dubstep / DnB, apply `ott_polish` (`amount=30..55`, `low_cut_hz=160`) on Supersaws/Leads.<br>2. Add `+1.0` to `+2.0 dB` `air` on `master_chain` or lift `presence` on Motif/Drums. |
| `LOW_DYNAMICS` (`crest_factor_db` too low) | Over-compression or excessive Limiter drive | 1. Reduce `master_chain` `loudness` and `glue` by `15–25`.<br>2. Lower `ott_polish` `amount` or back off `punch` on Drum/Instrument strips. |
| `PHASE_ISSUE` (`stereo_correlation < 0.0`) | Excessive stereo widening or phase-inverted layers | 1. Set `stereo_width=0` on Sub/Bass and `<= 100` on Drums.<br>2. Reduce `stereo_width` to `<= 120` on Supersaws/Pads/Chords. |
| `TOO_QUIET` (`integrated_lufs` below target) | Conservative gain staging prior to mastering | 1. Verify tracks sit cleanly around `-6 dB` peak into Master.<br>2. Raise `master_chain` `loudness` in steps of `+15` while re-checking `true_peak_dbtp <= -1.0`. |
