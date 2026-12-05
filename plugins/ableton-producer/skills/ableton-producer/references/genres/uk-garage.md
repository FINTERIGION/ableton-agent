<!-- AUTO-GENERATED from src/ableton_agent/genres/data/*.yaml via `ableton-agent sync-docs` -->
# Genre Playbook: UK Garage (2-Step)

## Musical DNA
- **BPM**: `128 – 136 BPM` (sweet spot: `132 BPM`, 4/4 time with heavy 16th-note swing).
- **Recommended Keys & Scales**: `F Minor`, `G Minor`, `C Minor`, `D Dorian`, `Bb Minor` (`scale_mode=True`).
- **Typical Structure**:
  - `Intro` (Bars 1–9, 8 bars): Skippy rim/hat groove + filtered Rhodes/organ chord stabs
  - `Verse / Build` (Bars 9–25, 16 bars): Full 2-step drums + syncopated organ/Reese bass + chopped vocal motif
  - `Drop / Chorus 1` (Bars 25–41, 16 bars): Full skippy drums + punchy sub/organ bass + jazzy 9th stabs + vocal chops
  - `Breakdown` (Bars 41–49, 8 bars): Strip kick, soulful Rhodes chords + vocal echo + `riser_sweep`
  - `Drop / Chorus 2` (Bars 49–65, 16 bars): Full energy + extra percussion & octave vocal harmonies
  - `Outro` (Bars 65–73, 8 bars): Strip bass/chords down to skippy drums

## Composition & Groove Playbook
- Drums: `generate_pattern_clip(pattern_type='ukg_2step_drums', humanize='ukg_2step')` (`swing=0.22`, snappy ghost rims).
- Chords: jazzy 7th/9th house stabs (`pattern_type='chords'`, `rhythm='house_stabs'`, `voicing_style='drop2'`, `humanize='ukg_2step'`).
- Bass: syncopated FM organ or warm Reese/sub (`pattern_type='bassline'`, `pocket='avoid_kick'`, `style='funk_walk'`).

## Live 12 Suite Native Sound Search Keywords
Use `search_browser()` with these high-hit keywords:
- **Drums**: "Garage", "2-Step", "909", "House", "Rim", "Trap"
- **Bass**: "Organ Bass", "FM Bass", "Reese", "Sub Bass", "Analog Bass"
- **Keys / Vocals**: "Electric", "Rhodes", "Vocal", "Choir", "Pluck", "Pad"
- **FX**: "Drum Buss", "Chorus-Ensemble", "Echo", "Auto Filter", "Hybrid Reverb"

## Starting Mix & Acoustic Targets (`genre="uk_garage"`)
- **Headroom before Master**: Drums `-5.5 dB`, Bass `-7 dB`, Chord Stabs `-9.5 dB`, Vocal Chops `-8.5 dB`.
- **Semantic Mixing Defaults**:
  - `Drums`: `channel_strip` (`low_cut_hz=30`, `warmth=30`, `punch=60`, `stereo_width=95`)
  - `Bass`: `channel_strip` (`low_cut_hz=30`, `warmth=35`, `punch=40`, `stereo_width=0`)
  - `Chords / Vocals`: `channel_strip` (`low_cut_hz=170`, `warmth=25`, `presence=1.5`, `stereo_width=120`) + `sidechain_duck` (`source_track='Drums'`, `duck_amount=40`)
  - `Master`: `master_chain` (`glue=45`, `air=1.5`, `loudness=52`, `ceiling_db=-1.0`)
- **Target `listen_and_analyze` Metrics**:
  - `integrated_lufs`: `-11.5` to `-7.5 LUFS`
  - `true_peak_dbtp`: `<= -1.0 dBTP`
  - `crest_factor_db`: `>= 6.0 dB`
  - `band_energy_pct`: Sub `<= 32%`, Bass `22–48%`, Low-Mid `<= 28%`, High `6–26%`.
