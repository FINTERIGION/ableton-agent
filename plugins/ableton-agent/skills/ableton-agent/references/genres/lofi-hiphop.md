<!-- AUTO-GENERATED from src/ableton_agent/genres/data/*.yaml via `ableton-agent sync-docs` -->
# Genre Playbook: Lo-fi Hip-Hop / Chillhop

## Musical DNA
- **BPM**: `75 – 88 BPM` (sweet spot: `82 BPM`, 4/4 time).
- **Recommended Keys & Scales**: `F Minor`, `D Minor`, `Eb Major`, `C Dorian`, `Bb Major` (`scale_mode=True`).
- **Typical Structure**:
  - `Intro` (Bars 1–9, 8 bars): Warm chords (LPF sweep opening) + vinyl/ambient texture
  - `Verse 1` (Bars 9–25, 16 bars): Dusty drums + warm sub bass + Rhodes chords
  - `Hook 1` (Bars 25–41, 16 bars): Full drums + bass + Rhodes + sparse lead motif + ear candy
  - `Breakdown` (Bars 41–49, 8 bars): Drop kick/bass, filtered chords + drum fill on Bar 48
  - `Hook 2` (Bars 49–65, 16 bars): Full energy + subtle octave/harmony lift on motif
  - `Outro` (Bars 65–73, 8 bars): Strip drums/bass, fade out chords with LPF sweep

## Composition & Groove Playbook
- Use `generate_pattern_clip(pattern_type='boombap_drums', humanize='lofi_dilla')` for syncopated Boom-Bap pocket with +11ms snare layback and 16th-note swing.
- Favor lush 7th/9th Viterbi voice-led chords (`pattern_type='chords'`, `rhythm='lofi_keys'`, `voicing_style='lush'`, `humanize='jazzy_keys'`).
- Lock warm sub bass to kick pocket via `pattern_type='bassline'` with `drum_track_ref='Drums'` and `chord_track_ref='Chords'`.

## Live 12 Suite Native Sound Search Keywords
Use `search_browser()` with these high-hit keywords:
- **Drums**: "Boom Bap", "Dusty", "Vinyl Kit", "Hip Hop", "Lo-Fi", "Jazz Kit"
- **Keys / Chords**: "Electric", "Rhodes", "Wurlitzer", "Tine", "Warm Keys", "Felt"
- **Bass**: "Sub Bass", "Warm Bass", "Hip Hop Bass", "Analog Bass", "Mellow Bass"
- **Motif / Lead**: "Bell", "Pluck", "Flute", "Guitar", "Mellow Lead", "Drift"
- **Lo-fi Character FX**: "Vinyl Distortion", "Redux", "Roar", "Echo", "Hybrid Reverb"

## Starting Mix & Acoustic Targets (`genre="lofi_hiphop"`)
- **Headroom before Master**: Kick/Drums `-6 dB`, Bass `-8 dB`, Chords `-10 dB`, Motif `-9 dB`, Texture `-18 dB`.
- **Semantic Mixing Defaults**:
  - `Chords`: `channel_strip` (`low_cut_hz=150`, `warmth=45`, `presence=-1.5`, `stereo_width=115`) + `sidechain_duck` (`source_track='Drums'`, `duck_amount=30`) or `pump_duck`
  - `Drums`: `channel_strip` (`low_cut_hz=35`, `warmth=30`, `punch=50`, `stereo_width=95`)
  - `Bass`: `channel_strip` (`low_cut_hz=30`, `warmth=35`, `stereo_width=0`)
  - `Master`: `master_chain` (`glue=35`, `air=-0.5`, `loudness=40`, `ceiling_db=-1.0`)
- **Target `listen_and_analyze` Metrics**:
  - `integrated_lufs`: `-15.0` to `-10.5 LUFS`
  - `true_peak_dbtp`: `<= -1.0 dBTP`
  - `crest_factor_db`: `>= 7.0 dB`
  - `band_energy_pct`: Sub `<= 24%`, Bass `18–48%`, Low-Mid `<= 34%`, High `2–18%`.
