# Genre Playbook: Ambient / Game Score

## Musical DNA
- **BPM**: `65 – 100 BPM` (sweet spot: `76 BPM`, 4/4 or 3/4 time).
- **Recommended Keys & Scales**: `D Dorian`, `F Lydian`, `A Minor`, `C Major`, `E Phrygian` (`scale_mode=True`).
- **Typical Structure (~3:00 – 4:00 at 76 BPM)**:
  - `Mist Intro` (Bars 1–9, 8 bars): Evolving drone pad + subtle field/vinyl texture
  - `Theme A` (Bars 9–25, 16 bars): Sparse felt piano / bell motif + slow `arpeggio` (`rate="1/4"`)
  - `Swell / Climax` (Bars 25–41, 16 bars): Layered strings/pads + deep sub drone + long `filter_sweep` opening
  - `Resolve / Outro` (Bars 41–57, 16 bars): Strip sub & top arp, let Hybrid Reverb tails decay

## Harmony, Pads & Sparse Melodies
- Favor open fifths, `sus2`, `add9`, and `maj7` voicings across `C3–E5` with slow harmonic rhythm (1 chord every 2–4 bars).
- Use `generate_pattern_clip(pattern_type="supersaw_chords", params={"rhythm": "sustain", "voicing_width": "wide"}, humanize="chillstep_lush", scale_lock="snap")` with long attack/release pads instead of bright aggressive saws.
- Sparse motif or slow arpeggio: `generate_pattern_clip(pattern_type="arpeggio", params={"pattern": "up_down", "rate": "1/8", "gate": 0.9, "octaves": 2}, humanize="jazzy_keys")`.

## Automation & Space
- Use `write_clip_automation(..., template="filter_sweep", template_params={"direction": "arch", "curve": "s_curve", "min_val": 0.18, "max_val": 0.72}, length_bars=8)` on evolving pads.
- Route tracks generously (`-12` to `-6 dB` sends) to Return A (`Hybrid Reverb` / `Echo` synced dotted-8th).

## Live 12 Suite Native Sound Search Keywords
- **Pads / Drones**: `"Ambient"`, `"Evolving"`, `"Pad"`, `"Strings"`, `"Drone"`, `"Meld"`, `"Wavetable"` (`category="sounds"` or `"instruments"`)
- **Keys / Plucks**: `"Felt"`, `"Upright"`, `"Grand Piano"`, `"Bell"`, `"Mallet"`, `"Kalimba"` (`category="sounds"`)
- **Sub / Weight**: `"Deep Sub"`, `"Warm Sub"`, `"Sine Bass"` (`category="sounds"`)
- **Space FX**: `"Hybrid Reverb"`, `"Shimmer"`, `"Spectral"`, `"Echo"`, `"Auto Filter"` (`category="audio_effects"`)

## Starting Mix & Acoustic Targets (`genre="ambient"`)
- **Headroom before Master**: Pad `-11 dB`, Keys/Motif `-9 dB`, Sub Drone `-13 dB`, Texture `-16 dB`, Percussion (if any) `-12 dB`.
- **Semantic Mixing Defaults**:
  - `Pads`: `channel_strip` (`low_cut_hz=120`, `warmth=20`, `presence=-1.0`, `stereo_width=135`)
  - `Keys/Motif`: `channel_strip` (`low_cut_hz=150`, `warmth=25`, `stereo_width=110`)
  - `Sub`: `channel_strip` (`low_cut_hz=28`, `warmth=15`, `stereo_width=0`)
  - `Master`: `master_chain` (`glue=15`, `air=0.5`, `loudness=20`, `ceiling_db=-1.0`) — avoid heavy `ott_polish` to preserve wide dynamics.
- **Target `listen_and_analyze` Metrics**:
  - `integrated_lufs`: `-20.0` to `-13.0 LUFS`
  - `true_peak_dbtp`: `<= -1.0 dBTP`
  - `crest_factor_db`: `>= 9.0 dB` (preserve cinematic dynamic range)
  - `band_energy_pct`: Sub `<= 25%`, Bass `12–42%`, Low-Mid `<= 36%`, High `2–22%`.
