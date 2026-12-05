<!-- AUTO-GENERATED from src/ableton_agent/genres/data/*.yaml via `ableton-agent sync-docs` -->
# Genre Playbook: Dubstep / Melodic Dubstep

## Musical DNA
- **BPM**: `140 – 150 BPM` (sweet spot: `140 BPM`, Half-Time 4/4).
- **Recommended Keys & Scales**: `F Minor`, `D Minor`, `E Phrygian`, `G Minor`, `C# Minor` (`scale_mode=True`).
- **Typical Structure**:
  - `Intro` (Bars 1–17, 16 bars): Dark cinematic pad + sparse motif + sub tension
  - `Build-Up` (Bars 17–25, 8 bars): `buildup_snare_roll` (`pre_drop_gap_beats=1.0`) + `riser` + `riser_sweep` (`pre_drop_cut_beats=1.0`)
  - `Drop 1` (Bars 25–41, 16 bars): Heavy Half-Time kick/snare + multi-rate Wobble/Growl Bass + mono Sub + wide `supersaw_chords`
  - `Breakdown` (Bars 41–57, 16 bars): Strip heavy bass, orchestral/piano chords + vocal atmosphere
  - `Build 2 & Drop 2` (Bars 57–81, 24 bars): Switch-up wobble rhythms (`1/8T` triplet fills + `1/16` stabs)
  - `Outro` (Bars 81–89, 8 bars): Pad decay + sub release

## Composition & Groove Playbook
- Drums: `halftime_drums(style='dubstep')` + Build-Up `buildup_snare_roll(pre_drop_gap_beats=1.0)` (add `pitch_ramp_semitones=12` on standalone Simpler snare) + `riser` auto-sweep.
- Wobble / Growl Bass: automate `Auto Filter` `Frequency` via `write_clip_automation(template='wobble', template_params={'waveform': 'sharkfin', 'rate_sequence': [{'bars': 1, 'rate': '1/4'}, {'bars': 1, 'rate': '1/8'}, {'bars': 1, 'rate': '1/8T'}, {'bars': 1, 'rate': '1/16'}]})`.
- Melodic Dubstep Supersaws: `supersaw_chords(rhythm='melodic_dubstep_swell', voicing_style='wide')`.

## Live 12 Suite Native Sound Search Keywords
Use `search_browser()` with these high-hit keywords:
- **Drums**: "Dubstep", "Heavy", "Trap", "808", "Electronic"
- **Bass / Growl**: "Wobble", "Growl", "Wavetable", "Operator", "Meld", "Reese", "Sub Bass"
- **Melodic Layers**: "Supersaw", "Choir", "Strings", "Piano", "Pluck"
- **Sound Design FX**: "OTT", "Multiband Dynamics", "Drum Buss", "Roar", "Corpus", "Erosion", "Auto Filter"

## Starting Mix & Acoustic Targets (`genre="dubstep"`)
- **Headroom before Master**: Drums `-4.5 dB`, Sub Bass `-6 dB`, Wobble/Growl Mid Bass `-7.5 dB`, Melodic Supersaws `-10 dB`, Riser/FX `-12 dB`.
- **Semantic Mixing Defaults**:
  - `Drums`: `channel_strip` (`low_cut_hz=32`, `warmth=35`, `punch=75`, `stereo_width=95`)
  - `Mono Sub`: `channel_strip` (`low_cut_hz=28`, `warmth=30`, `stereo_width=0`)
  - `Wobble / Growl Bass`: `channel_strip` (`low_cut_hz=110`, `warmth=45`, `presence=2.0`, `stereo_width=115`) + `ott_polish` (`amount=65`, `low_cut_hz=110`, `high_tame_db=-1.0`, `output_db=-3.0`)
  - `Melodic Supersaws`: `channel_strip` (`low_cut_hz=160`, `stereo_width=135`) + `ott_polish` (`amount=50`, `low_cut_hz=160`, `output_db=-2.0`) + `sidechain_duck` (`source_track='Drums'`, `duck_amount=65`)
  - `Master`: `master_chain` (`glue=55`, `air=1.5`, `loudness=70`, `ceiling_db=-1.0`)
- **Target `listen_and_analyze` Metrics**:
  - `integrated_lufs`: `-9.5` to `-5.5 LUFS`
  - `true_peak_dbtp`: `<= -1.0 dBTP`
  - `crest_factor_db`: `>= 4.5 dB`
  - `band_energy_pct`: Sub `<= 36%`, Bass `20–48%`, Low-Mid `<= 26%`, High `8–32%`.
