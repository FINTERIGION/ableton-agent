<!-- AUTO-GENERATED from src/ableton_agent/genres/data/*.yaml via `ableton-agent sync-docs` -->
# Genre Playbook: Deep House / Techno

## Musical DNA
- **BPM**: `118 – 126 BPM` (sweet spot: `122 BPM`, 4/4 time).
- **Recommended Keys & Scales**: `A Minor`, `F Minor`, `D Dorian`, `G Minor`, `C# Minor` (`scale_mode=True`).
- **Typical Structure**:
  - `DJ Intro` (Bars 1–17, 16 bars): Kick + tight hat groove (16-bar DJ mix-in)
  - `Groove Build` (Bars 17–33, 16 bars): Rolling bass + filtered chord stabs (`filter_sweep` opening)
  - `Breakdown` (Bars 33–49, 16 bars): Drop kick, lush pad + melodic pluck + gentle `riser_sweep`
  - `Main Drop / Peak` (Bars 49–81, 32 bars): Full 4/4 groove + rolling bass + open chords + counter-melody
  - `DJ Outro` (Bars 81–97, 16 bars): Strip chords/lead down to kick + hat loop

## Composition & Groove Playbook
- Drums: `generate_pattern_clip(pattern_type='four_on_floor_drums', params={'style': 'deep_house'}, humanize='subtle')`.
- Chords: minor 9th/11th warm stabs (`pattern_type='chords'`, `rhythm='house_stabs'`, `voicing_style='drop2'`).
- Bass: offbeat syncopated sub/organ bass dodging 4/4 kick transients (`pattern_type='bassline'`, `pocket='avoid_kick'`, `drum_track_ref='Drums'`).

## Live 12 Suite Native Sound Search Keywords
Use `search_browser()` with these high-hit keywords:
- **Drums**: "House", "909", "808", "Deep House", "Tech House"
- **Bass**: "Organ Bass", "Deep Bass", "Sub Bass", "Analog Bass", "FM Bass"
- **Chords / Plucks**: "Electric", "House Chord", "Warm Pad", "Marimba", "Pluck"
- **FX**: "Auto Pan", "Auto Filter", "Echo", "Hybrid Reverb", "Drum Buss"

## Starting Mix & Acoustic Targets (`genre="deep_house"`)
- **Headroom before Master**: Kick/Drums `-5.5 dB`, Bass `-7 dB`, Chords `-10 dB`, Pad `-13 dB`, Pluck/Lead `-9 dB`.
- **Semantic Mixing Defaults**:
  - `Drums`: `channel_strip` (`low_cut_hz=30`, `warmth=25`, `punch=55`, `stereo_width=95`)
  - `Bass`: `channel_strip` (`low_cut_hz=30`, `warmth=30`, `punch=35`, `stereo_width=0`)
  - `Chords / Pads`: `channel_strip` (`low_cut_hz=150`, `warmth=25`, `stereo_width=125`) + `sidechain_duck` (`source_track='Drums'`, `duck_amount=55`)
  - `Master`: `master_chain` (`glue=45`, `air=1.0`, `loudness=50`, `ceiling_db=-1.0`)
- **Target `listen_and_analyze` Metrics**:
  - `integrated_lufs`: `-12.0` to `-7.5 LUFS`
  - `true_peak_dbtp`: `<= -1.0 dBTP`
  - `crest_factor_db`: `>= 5.5 dB`
  - `band_energy_pct`: Sub `<= 30%`, Bass `22–48%`, Low-Mid `<= 28%`, High `5–24%`.
