# Genre Playbook: Deep / Melodic House

## Musical DNA
- **BPM**: `118 – 126 BPM` (sweet spot: `122 BPM`, 4/4 time).
- **Recommended Keys & Scales**: `A Minor`, `F Minor`, `D Dorian`, `G Minor`, `C# Minor` (`scale_mode=True`).
- **Typical Structure (~3:30 – 4:30 at 122 BPM)**:
  - `DJ Intro` (Bars 1–17, 16 bars): Kick + tight hat groove (16-bar DJ mix-in)
  - `Groove Build` (Bars 17–33, 16 bars): Rolling bass + filtered chord stabs (`filter_sweep` opening)
  - `Breakdown` (Bars 33–49, 16 bars): Drop kick, lush pad + melodic pluck + gentle `riser_sweep`
  - `Main Drop / Peak` (Bars 49–81, 32 bars): Full 4/4 groove + rolling bass + open chords + counter-melody
  - `DJ Outro` (Bars 81–97, 16 bars): Strip chords/lead down to kick + hat loop

## Groove, Chords & Rolling Bass
- **Drums**: `generate_pattern_clip(pattern_type="four_on_floor_drums", params={"style": "deep_house"}, humanize="subtle")`.
- **Chords**: Minor 9th / 11th warm Rhodes or Analog stabs (`generate_pattern_clip(pattern_type="supersaw_chords", params={"rhythm": "house_stabs", "voicing_width": "medium"}, humanize="subtle", scale_lock="snap")`).
- **Rolling Bass**: Offbeat 16th syncopated sub/organ bass dodging the beat-1/2/3/4 kick transients (use `arpeggio` or hand-crafted 16th pocket notes on `F1–C3`).

## Live 12 Suite Native Sound Search Keywords
- **Drums**: `"House"`, `"909"`, `"808"`, `"Deep House"`, `"Tech House"` (`category="drums"`)
- **Bass**: `"Organ Bass"`, `"Deep Bass"`, `"Sub Bass"`, `"Analog Bass"`, `"FM Bass"` (`category="sounds"`)
- **Chords / Plucks**: `"Electric"`, `"House Chord"`, `"Warm Pad"`, `"Marimba"`, `"Pluck"` (`category="sounds"`)
- **Effects**: `"Auto Pan"`, `"Auto Filter"`, `"Echo"`, `"Hybrid Reverb"`, `"Drum Buss"` (`category="audio_effects"`)

## Starting Mix & Acoustic Targets (`genre="deep_house"`)
- **Headroom before Master**: Kick/Drums `-5.5 dB`, Bass `-7 dB`, Chords `-10 dB`, Pad `-13 dB`, Pluck/Lead `-9 dB`.
- **Semantic Mixing Defaults**:
  - `Drums`: `channel_strip` (`low_cut_hz=30`, `warmth=25`, `punch=55`, `stereo_width=95`)
  - `Bass`: `channel_strip` (`low_cut_hz=30`, `warmth=30`, `punch=35`, `stereo_width=0`)
  - `Chords / Pads`: `channel_strip` (`low_cut_hz=150`, `warmth=25`, `stereo_width=125`) + `pump_duck` (`duck_amount=55`, `rate="1/4"`, `shape="smooth"`)
  - `Master`: `master_chain` (`glue=45`, `air=1.0`, `loudness=50`, `ceiling_db=-1.0`)
- **Target `listen_and_analyze` Metrics**:
  - `integrated_lufs`: `-12.0` to `-7.5 LUFS`
  - `true_peak_dbtp`: `<= -1.0 dBTP`
  - `crest_factor_db`: `>= 5.5 dB`
  - `band_energy_pct`: Sub `<= 30%`, Bass `22–48%`, Low-Mid `<= 28%`, High `5–24%`.
