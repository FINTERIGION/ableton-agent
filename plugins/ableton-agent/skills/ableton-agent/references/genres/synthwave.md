<!-- AUTO-GENERATED from src/ableton_agent/genres/data/*.yaml via `ableton-agent sync-docs` -->
# Genre Playbook: Synthwave

## Musical DNA
- **BPM**: `100 – 118 BPM` (sweet spot: `108 BPM`, 4/4 time).
- **Recommended Keys & Scales**: `A Minor`, `C Minor`, `D Minor`, `F Minor`, `E Minor` (`scale_mode=True`).
- **Typical Structure**:
  - `Neon Intro` (Bars 1–9, 8 bars): Driving 16th octave bass (`filter_sweep` opening) + analog pad
  - `Verse 1` (Bars 9–25, 16 bars): Vintage 707/Linn-style 4/4 drums + octave bass + retro arpeggio
  - `Chorus 1` (Bars 25–41, 16 bars): Full drums + analog brass/polysynth chords + soaring lead melody
  - `Bridge` (Bars 41–49, 8 bars): Half-time tom fill + dreamy pad/arp
  - `Chorus 2` (Bars 49–65, 16 bars): Full chorus + upper octave lead harmony
  - `Outro` (Bars 65–73, 8 bars): Fade synth chords down via `filter_sweep(direction='down')`

## Composition & Groove Playbook
- Drums: `generate_pattern_clip(pattern_type='four_on_floor_drums', params={'style': 'synthwave'}, humanize='tight_electronic')` + send snare to short dense reverb.
- Rolling 16th octave bass: `pattern_type='bassline'` (`pocket='rolling_16th'`, `style='octave_drive'`) or `arpeggio(pattern='octave_bass', rate='1/16')`.
- Analog brass/polysynth chords: `pattern_type='chords'` (`rhythm='sustain'`, `voicing_style='lush'`).

## Live 12 Suite Native Sound Search Keywords
Use `search_browser()` with these high-hit keywords:
- **Drums**: "707", "Linn", "80s", "Synthwave", "Retro", "DrumMachine"
- **Bass**: "Analog Bass", "Synth Bass", "Moog", "Drift", "Analog"
- **Chords / Brass / Lead**: "Brass", "Polysynth", "Juno", "Saw Lead", "Retro Pad", "Drift"
- **80s Character FX**: "Chorus-Ensemble", "Saturator", "Echo", "Reverb", "Auto Filter"

## Starting Mix & Acoustic Targets (`genre="synthwave"`)
- **Headroom before Master**: Drums `-6 dB`, Octave Bass `-7.5 dB`, Brass Chords `-10 dB`, Arp `-11 dB`, Lead `-8.5 dB`.
- **Semantic Mixing Defaults**:
  - `Drums`: `channel_strip` (`low_cut_hz=35`, `warmth=40`, `punch=55`, `stereo_width=95`)
  - `Bass`: `channel_strip` (`low_cut_hz=32`, `warmth=45`, `punch=35`, `stereo_width=0`)
  - `Chords / Arp`: `channel_strip` (`low_cut_hz=150`, `warmth=35`, `presence=0.5`, `stereo_width=125`) + `sidechain_duck` (`source_track='Drums'`, `duck_amount=35`)
  - `Master`: `master_chain` (`glue=40`, `air=1.0`, `loudness=48`, `ceiling_db=-1.0`)
- **Target `listen_and_analyze` Metrics**:
  - `integrated_lufs`: `-13.0` to `-8.5 LUFS`
  - `true_peak_dbtp`: `<= -1.0 dBTP`
  - `crest_factor_db`: `>= 6.0 dB`
  - `band_energy_pct`: Sub `<= 25%`, Bass `20–45%`, Low-Mid `<= 30%`, High `6–26%`.
