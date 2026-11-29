# Genre Playbook: Lo-fi Hip-Hop / Chillhop

## Musical DNA
- **BPM**: `75 – 88 BPM` (sweet spot: `82 BPM`, 4/4 time).
- **Recommended Keys & Scales**: `F Minor`, `D Minor`, `Eb Major`, `C Dorian`, `Bb Major` (Live 12 `scale_mode=True`).
- **Typical Structure (~2:15 – 2:45 at 82 BPM)**:
  - `Intro` (Bars 1–9, 8 bars): Warm chords (LPF sweep opening) + vinyl/ambient texture
  - `Verse 1` (Bars 9–25, 16 bars): Dusty drums + warm sub bass + Rhodes chords
  - `Hook 1` (Bars 25–41, 16 bars): Full drums + bass + Rhodes + sparse lead motif + ear candy
  - `Breakdown` (Bars 41–49, 8 bars): Drop kick/bass, filtered chords + drum fill on Bar 48
  - `Hook 2` (Bars 49–65, 16 bars): Full energy + subtle octave/harmony lift on motif
  - `Outro` (Bars 65–73, 8 bars): Strip drums/bass, fade out chords with LPF sweep

## Chord Voicings (4-Bar or 8-Bar Loops)
Avoid plain root-position triads! Use lush 7th/9th voicings clustered around `C3–G4` (MIDI `48–67`):
- Example in **F Minor** (jazzy ii–V–i–VI feel):
  - Bar 1: `Gm7b5` or `Bbm9` (`Bb2, Db3, F3, Ab3, C4`)
  - Bar 2: `Eb9` or `C7alt` (`C3, E3, Bb3, Eb4`)
  - Bar 3: `Fm9` (`F2, Ab3, C4, Eb4, G4`)
  - Bar 4: `Dbmaj9` (`Db3, F3, Ab3, C4, Eb4`)
- Always apply `humanize="jazzy_keys"` or `"lofi_dilla"` so chord notes gently strum (`18–22ms`) and breathe with velocity variation.

## Boom-Bap / Dilla Drum Pocket
1. **Always call `get_drum_pads()` first!**
2. **Kick**: Syncopated Boom-Bap pattern — e.g. beats `1.0`, `2.75` (vel 78 ghost), `3.5`, `4.25` (vel 72).
3. **Snare / Rimshot**: Anchored on beats `2.0` and `4.0` (vel 88–98) plus occasional ghost notes (`probability=0.7`, vel 45–55).
4. **Closed Hi-Hat**: 8th notes with alternating velocities (`76, 52, 68, 48...`) and 16th-note swing (`humanize="lofi_dilla"` automatically adds +11ms snare layback, swing 0.18, and Live 12 `velocity_deviation`).

## Live 12 Suite Native Sound Search Keywords
Use `search_browser()` with these high-hit keywords:
- **Drums**: `"Boom Bap"`, `"Dusty"`, `"Vinyl Kit"`, `"Hip Hop"`, `"Lo-Fi"`, `"Jazz Kit"` (`category="drums"`)
- **Keys / Chords**: `"Electric"`, `"Rhodes"`, `"Wurlitzer"`, `"Tine"`, `"Warm Keys"`, `"Felt"` (`category="sounds"` or `"instruments"`)
- **Bass**: `"Sub Bass"`, `"Warm Bass"`, `"Hip Hop Bass"`, `"Analog Bass"`, `"Mellow Bass"` (`category="sounds"`)
- **Motif / Lead**: `"Bell"`, `"Pluck"`, `"Flute"`, `"Guitar"`, `"Mellow Lead"`, `"Drift"` (`category="sounds"`)
- **Lo-fi Character Effects**: `"Vinyl Distortion"`, `"Redux"`, `"Roar"`, `"Echo"`, `"Hybrid Reverb"` (`category="audio_effects"`)

## Starting Mix & Acoustic Targets (`genre="lofi_hiphop"`)
- **Headroom before Master**: Kick/Drums `-6 dB`, Bass `-8 dB`, Chords `-10 dB`, Motif `-9 dB`, Texture `-18 dB`.
- **Semantic Mixing Defaults**:
  - `Chords`: `channel_strip` (`low_cut_hz=150`, `warmth=45`, `presence=-1.5`, `stereo_width=115`) + `pump_duck` (`duck_amount=30`, `rate="1/4"`, `shape="smooth"`)
  - `Drums`: `channel_strip` (`low_cut_hz=35`, `warmth=30`, `punch=50`, `stereo_width=95`)
  - `Bass`: `channel_strip` (`low_cut_hz=30`, `warmth=35`, `stereo_width=0`)
  - `Master`: `master_chain` (`glue=35`, `air=-0.5`, `loudness=40`, `ceiling_db=-1.0`)
- **Target `listen_and_analyze` Metrics**:
  - `integrated_lufs`: `-15.0` to `-10.5 LUFS`
  - `true_peak_dbtp`: `<= -1.0 dBTP`
  - `crest_factor_db`: `>= 7.0 dB` (keep cozy dynamics — do not brickwall!)
  - `band_energy_pct`: Sub `<= 24%`, Bass `18–48%`, Low-Mid `<= 34%`, High `2–18%` (smooth rolled-off highs).
