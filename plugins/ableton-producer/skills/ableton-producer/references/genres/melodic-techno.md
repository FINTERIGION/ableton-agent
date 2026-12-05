<!-- AUTO-GENERATED from src/ableton_agent/genres/data/*.yaml via `ableton-agent sync-docs` -->
# Genre Playbook: Melodic Techno

## Musical DNA
- **BPM**: `124 – 134 BPM` (sweet spot: `128 BPM`, 4/4 time).
- **Recommended Keys & Scales**: `F# Minor`, `C# Minor`, `D Minor`, `G Phrygian`, `A Harmonic Minor` (`scale_mode=True`).
- **Typical Structure**:
  - `DJ Intro` (Bars 1–17, 16 bars): Punchy 909 kick + rumble sub + crisp 16th hats
  - `Tension Build` (Bars 17–49, 32 bars): Hypnotic 16th dark arpeggio slowly opening via `filter_sweep`
  - `Main Breakdown` (Bars 49–65, 16 bars): Strip kick, emotional string/pad tension + `buildup_snare_roll` + `riser_sweep`
  - `Peak Drop` (Bars 65–97, 32 bars): Full 4/4 kick + rumble + open arpeggio + brassy lead stabs
  - `Outro` (Bars 97–113, 16 bars): Close arpeggio filter down, ride drums out

## Composition & Groove Playbook
- Drums: `generate_pattern_clip(pattern_type='four_on_floor_drums', params={'style': 'melodic_techno'}, humanize='tight_electronic')`.
- Hypnotic 16th Arp: `pattern_type='arpeggio'` (`pattern='up'`, `rate='1/16'`, `accent_every=3`) + 8-bar `filter_sweep` opening.
- Rumble / Sub: `pattern_type='bassline'` (`pocket='rolling_16th'`) + `sidechain_duck` (`source_track='Drums'`, `duck_amount=65`).

## Live 12 Suite Native Sound Search Keywords
Use `search_browser()` with these high-hit keywords:
- **Drums**: "909", "Techno", "Minimal", "Industrial", "Club"
- **Arp / Lead**: "Meld", "Wavetable", "Acid", "Dark Arp", "Pluck", "Lead"
- **Bass / Rumble**: "Sub Bass", "Techno Bass", "Rumble", "Analog Bass"
- **FX**: "Roar", "Drum Buss", "Auto Filter", "Hybrid Reverb", "Echo"

## Starting Mix & Acoustic Targets (`genre="melodic_techno"`)
- **Headroom before Master**: Kick/Drums `-5 dB`, Sub/Rumble `-7 dB`, Dark Arp `-9 dB`, Pad `-12 dB`, Lead `-8.5 dB`.
- **Semantic Mixing Defaults**:
  - `Drums`: `channel_strip` (`low_cut_hz=30`, `warmth=35`, `punch=65`, `stereo_width=95`)
  - `Rumble / Sub`: `channel_strip` (`low_cut_hz=28`, `warmth=40`, `stereo_width=0`) + `sidechain_duck` (`source_track='Drums'`, `duck_amount=65`)
  - `Arp / Pad`: `channel_strip` (`low_cut_hz=160`, `warmth=25`, `presence=1.0`, `stereo_width=125`) + `sidechain_duck` (`source_track='Drums'`, `duck_amount=50`)
  - `Master`: `master_chain` (`glue=50`, `air=1.0`, `loudness=58`, `ceiling_db=-1.0`)
- **Target `listen_and_analyze` Metrics**:
  - `integrated_lufs`: `-11.0` to `-6.5 LUFS`
  - `true_peak_dbtp`: `<= -1.0 dBTP`
  - `crest_factor_db`: `>= 5.0 dB`
  - `band_energy_pct`: Sub `<= 34%`, Bass `22–50%`, Low-Mid `<= 26%`, High `6–25%`.
