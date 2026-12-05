<!-- AUTO-GENERATED from src/ableton_agent/genres/data/*.yaml via `ableton-agent sync-docs` -->
# Genre Playbook: Future Bass

## Musical DNA
- **BPM**: `135 – 155 BPM` (sweet spot: `148 BPM`, Half-Time 4/4).
- **Recommended Keys & Scales**: `F Major`, `Eb Major`, `C Minor`, `Ab Major`, `G Minor` (`scale_mode=True`).
- **Typical Structure**:
  - `Intro` (Bars 1–9, 8 bars): Warm filtered pluck/piano + sparse vocal/bell motif
  - `Verse` (Bars 9–25, 16 bars): Half-time rim/snap groove + warm 808 + emotional chords
  - `Build-Up` (Bars 25–33, 8 bars): `buildup_snare_roll` (`pre_drop_gap_beats=0.5`) + `riser` + `riser_sweep` automation
  - `Drop 1` (Bars 33–49, 16 bars): Punchy Half-Time drums + `trap_hats` + huge `supersaw_chords` + 808 sub + bright lead
  - `Breakdown` (Bars 49–57, 8 bars): Strip drums, intimate piano/pad + call-and-response vocal chop
  - `Build 2 & Drop 2` (Bars 57–81, 24 bars): Double-energy build + wider octave lead harmony
  - `Outro` (Bars 81–89, 8 bars): Soft plucked chord cadence

## Composition & Groove Playbook
- Drums: `halftime_drums(style='future_bass')` + layer `trap_hats` via `mode='append'` + Build-Up `buildup_snare_roll(pre_drop_gap_beats=0.5)`.
- Supersaw Stack: `generate_pattern_clip(pattern_type='supersaw_chords', params={'rhythm': 'future_bass_stabs', 'voicing_style': 'wide'}, scale_lock='snap')` + rhythmic `wobble` or `pump_envelope` LPF automation.
- 808 Sub: `pattern_type='bassline'` locked to drums (`drum_track_ref='Drums'`, `pocket='lock_kick'`).

## Live 12 Suite Native Sound Search Keywords
Use `search_browser()` with these high-hit keywords:
- **Drums**: "Trap", "808", "Future", "Hip Hop", "Electronic"
- **Supersaw / Pads**: "Supersaw", "Wavetable", "Unison", "Bright Pad", "Saw", "Meld"
- **808 / Sub**: "808 Bass", "Sub Bass", "Glide", "Hip Hop Bass"
- **Lead / Pluck**: "Pluck", "Vocal", "Bell", "Choir", "Synth Lead"
- **Polish FX**: "OTT", "Multiband Dynamics", "Roar", "Hybrid Reverb", "Auto Filter"

## Starting Mix & Acoustic Targets (`genre="future_bass"`)
- **Headroom before Master**: Drums `-5 dB`, 808 Sub `-6.5 dB`, Supersaw Chords `-9 dB`, Lead/Pluck `-8.5 dB`, Riser/FX `-12 dB`.
- **Semantic Mixing Defaults**:
  - `Drums`: `channel_strip` (`low_cut_hz=32`, `warmth=30`, `punch=65`, `stereo_width=100`)
  - `808 Sub`: `channel_strip` (`low_cut_hz=28`, `warmth=40`, `stereo_width=0`)
  - `Supersaw Chords`: `channel_strip` (`low_cut_hz=150`, `presence=1.0`, `stereo_width=135`) + `ott_polish` (`amount=50`, `low_cut_hz=150`, `high_tame_db=-1.0`, `output_db=-2.5`) + `sidechain_duck` (`source_track='Drums'`, `duck_amount=60`)
  - `Lead`: `ott_polish` (`amount=40`, `time='fast'`, `low_cut_hz=180`, `output_db=-2.0`)
  - `Master`: `master_chain` (`glue=45`, `air=1.5`, `loudness=60`, `ceiling_db=-1.0`)
- **Target `listen_and_analyze` Metrics**:
  - `integrated_lufs`: `-10.5` to `-6.0 LUFS`
  - `true_peak_dbtp`: `<= -1.0 dBTP`
  - `crest_factor_db`: `>= 5.0 dB`
  - `band_energy_pct`: Sub `<= 32%`, Bass `18–45%`, Low-Mid `<= 28%`, High `8–30%`.
