# Mixing Targets & Acoustic Diagnostic Decision Tree

When `listen_and_analyze()` returns warnings, translate them systematically into concrete DAW actions and re-test:

| Diagnostic Warning | Root Cause | Recommended Fix Sequence |
| :--- | :--- | :--- |
| `SILENCE_DETECTED` | Muted tracks, Session/Arrangement mismatch, or Live output routed away from Windows default device | 1. Call `get_project_overview()` to verify `mute=False` and clips exist in `start_bar..end_bar`.<br>2. Confirm `mode="arrangement"` vs `mode="session"`.<br>3. Ask user to verify Live `Audio Output Device` uses Windows default output (or pass `audio_device`). |
| `CLIPPING_RISK` (`true_peak_dbtp > -1.0`) | Master bus pushing past ceiling or missing Limiter | 1. Ensure `master` has `apply_semantic_chain("master", "master_chain", {"ceiling_db": -1.0, "loudness": ...})`.<br>2. Trim loudest track faders by `-2.0` to `-3.0 dB` via `set_mixer()`. |
| `MUDDY_LOW_MIDS` (`250–800 Hz` too high) | Chords, pads, reverb returns, and bass fighting in the 300 Hz region | 1. Raise `low_cut_hz` to `150–220 Hz` on Chords, Pads, Motif, and Reverb Return via `apply_semantic_chain`.<br>2. Lower Chords volume by `1.5–2 dB` or add gentle `pump_duck` (`duck_amount=30`). |
| `EXCESS_SUB` (`20–60 Hz` too high) | Unfiltered low-end rumble on non-bass instruments or loud sub | 1. High-pass non-bass tracks (`low_cut_hz >= 110`).<br>2. Trim Bass track by `-2.0 dB` via `set_mixer()`. |
| `HARSH_HIGHS` (`4–20 kHz` too high) | Bright hi-hats, aggressive saturation, or sharp synth filter | 1. Lower `presence` (`-2` to `-3 dB`) on bright tracks and `air` (`-1 dB`) on Master.<br>2. Trim Hi-Hat / Drums level or darken synth cutoff with `set_device_params()`. |
| `DULL_MIX` (`4–20 kHz` too low) | Over-filtered chords/drums or missing top percussion | 1. Add `+1.0` to `+2.0 dB` `air` on `master_chain`.<br>2. Lift `presence` (`+1.5 dB`) on Motif/Drums. |
| `LOW_DYNAMICS` (`crest_factor_db` too low) | Over-compression or excessive Limiter drive | 1. Reduce `master_chain` `loudness` and `glue` by `15–25`.<br>2. Back off `punch` on Drum/Instrument channel strips. |
| `PHASE_ISSUE` (`stereo_correlation < 0.0`) | Excessive stereo widening or phase-inverted layers | 1. Set `stereo_width=0` on Bass and `<= 100` on Drums.<br>2. Reduce `stereo_width` to `<= 115` on Pads/Chords. |
| `TOO_QUIET` (`integrated_lufs` below target) | Conservative gain staging prior to mastering | 1. Verify tracks sit cleanly around `-6 dB` peak into Master.<br>2. Raise `master_chain` `loudness` in steps of `+15` while re-checking `true_peak_dbtp <= -1.0`. |
