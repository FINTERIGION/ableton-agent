# Genre Playbook: Future Bass

## Musical DNA
- **BPM**: `135 – 155 BPM` Half-Time (sweet spot: `148 BPM`, 4/4 time).
- **Recommended Keys & Scales**: `F Major`, `Eb Major`, `C Minor`, `Ab Major`, `G Minor` (`scale_mode=True`).
- **Typical Structure (~2:50 at 148 BPM)**:
  - `Intro` (Bars 1–9, 8 bars): Warm filtered pluck/piano + sparse vocal/bell motif
  - `Verse` (Bars 9–25, 16 bars): Half-time rim/snap groove + warm 808 + emotional chords
  - `Build-Up` (Bars 25–33, 8 bars): `buildup_snare_roll` (`pre_drop_gap_beats=0.5`) + `riser` + `riser_sweep` automation
  - `Drop 1` (Bars 33–49, 16 bars): Punchy Half-Time drums + `trap_hats` + huge `supersaw_chords` + 808 sub + bright lead
  - `Breakdown` (Bars 49–57, 8 bars): Strip drums, intimate piano/pad + call-and-response vocal chop
  - `Build 2 & Drop 2` (Bars 57–81, 24 bars): Double-energy build + wider octave lead harmony
  - `Outro` (Bars 81–89, 8 bars): Soft plucked chord cadence

## Supersaw Chords, Trap Hats & Build-Ups
- **Drums**:
  1. `generate_pattern_clip(track_ref="Drums", pattern_type="halftime_drums", params={"style": "future_bass"}, humanize="halftime_heavy")`
  2. Layer rolls with `mode="append"`: `generate_pattern_clip(track_ref="Drums", pattern_type="trap_hats", mode="append", params={"roll_density": 0.65, "roll_subdivisions": ["1/16", "1/16T", "1/32"]}, humanize="tight_electronic")`
  3. Build-Up slot: `generate_pattern_clip(..., pattern_type="buildup_snare_roll", params={"pre_drop_gap_beats": 0.5, "include_kick_pulse": True})`.
- **Supersaw Stack**: `generate_pattern_clip(pattern_type="supersaw_chords", params={"rhythm": "future_bass_stabs", "voicing_width": "wide", "include_bass_octave": False}, scale_lock="snap", humanize="halftime_heavy")`.
  - Automate LPF cutoff or `Utility` gain with `write_clip_automation(..., template="pump_envelope", template_params={"rate": "1/4", "depth": 0.65, "curve": "log"})` OR `template="wobble"` (`rate="1/8"`, `waveform="saw_down"`) for iconic Future Bass chord pumping!

## Live 12 Suite Native Sound Search Keywords
- **Drums**: `"Trap"`, `"808"`, `"Future"`, `"Hip Hop"`, `"Electronic"` (`category="drums"`)
- **Supersaw / Pads**: `"Supersaw"`, `"Wavetable"`, `"Unison"`, `"Bright Pad"`, `"Saw"`, `"Meld"` (`category="sounds"` or `"instruments"`)
- **808 / Sub**: `"808 Bass"`, `"Sub Bass"`, `"Glide"`, `"Hip Hop Bass"` (`category="sounds"`)
- **Lead / Pluck**: `"Pluck"`, `"Vocal"`, `"Bell"`, `"Choir"`, `"Synth Lead"` (`category="sounds"`)
- **Polish FX**: `"OTT"`, `"Multiband Dynamics"`, `"Roar"`, `"Hybrid Reverb"`, `"Auto Filter"` (`category="audio_effects"`)

## Starting Mix & Acoustic Targets (`genre="future_bass"`)
- **Headroom before Master**: Drums `-5 dB`, 808 Sub `-6.5 dB`, Supersaw Chords `-9 dB`, Lead/Pluck `-8.5 dB`, Riser/FX `-12 dB`.
- **Semantic Mixing Defaults**:
  - `Drums`: `channel_strip` (`low_cut_hz=32`, `warmth=30`, `punch=65`, `stereo_width=100`)
  - `808 Sub`: `channel_strip` (`low_cut_hz=28`, `warmth=40`, `stereo_width=0`)
  - `Supersaw Chords`: `channel_strip` (`low_cut_hz=150`, `presence=1.0`, `stereo_width=135`) + `ott_polish` (`amount=50`, `time="medium"`, `low_cut_hz=150`, `high_tame_db=-1.0`, `output_db=-2.5`) + `pump_duck` (`duck_amount=60`, `rate="1/4"`, `shape="sharp"`)
  - `Lead`: `ott_polish` (`amount=40`, `time="fast"`, `low_cut_hz=180`, `output_db=-2.0`)
  - `Master`: `master_chain` (`glue=45`, `air=1.5`, `loudness=60`, `ceiling_db=-1.0`)
- **Target `listen_and_analyze` Metrics**:
  - `integrated_lufs`: `-10.5` to `-6.0 LUFS`
  - `true_peak_dbtp`: `<= -1.0 dBTP`
  - `crest_factor_db`: `>= 5.0 dB`
  - `band_energy_pct`: Sub `<= 32%`, Bass `18–45%`, Low-Mid `<= 28%`, High `8–30%`.
