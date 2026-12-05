<!-- AUTO-GENERATED from src/ableton_agent/genres/data/*.yaml via `ableton-agent sync-docs` -->
# Genre Playbook: Ambient / Score

## Musical DNA
- **BPM**: `65 – 100 BPM` (sweet spot: `76 BPM`, 4/4 or 3/4 time).
- **Recommended Keys & Scales**: `D Dorian`, `F Lydian`, `A Minor`, `C Major`, `E Phrygian` (`scale_mode=True`).
- **Typical Structure**:
  - `Mist Intro` (Bars 1–9, 8 bars): Evolving drone pad + subtle field/vinyl texture
  - `Theme A` (Bars 9–25, 16 bars): Sparse felt piano / bell motif + slow `arpeggio` (`rate='1/4'`)
  - `Swell / Climax` (Bars 25–41, 16 bars): Layered strings/pads + deep sub drone + long `filter_sweep` opening
  - `Resolve / Outro` (Bars 41–57, 16 bars): Strip sub & top arp, let Hybrid Reverb tails decay

## Composition & Groove Playbook
- Favor open fifths, `sus2`, `add9`, and `maj7` voice-led pads (`pattern_type='chords'`, `rhythm='sustain'`, `voicing_style='wide'`, `humanize='chillstep_lush'`).
- Automate evolving pad brightness with `write_clip_automation(..., template='filter_sweep', template_params={'direction': 'arch', 'curve': 's_curve'})`.
- Use `apply_semantic_chain('return:0', 'space_send', {'decay_sec': 4.5, 'low_cut_hz': 260, 'source_sends': {'Pads': -8.0}})` for clean cinematic space.

## Live 12 Suite Native Sound Search Keywords
Use `search_browser()` with these high-hit keywords:
- **Pads / Drones**: "Ambient", "Evolving", "Pad", "Strings", "Drone", "Meld", "Wavetable"
- **Keys / Plucks**: "Felt", "Upright", "Grand Piano", "Bell", "Mallet", "Kalimba"
- **Sub / Weight**: "Deep Sub", "Warm Sub", "Sine Bass"
- **Space FX**: "Hybrid Reverb", "Shimmer", "Spectral", "Echo", "Auto Filter"

## Starting Mix & Acoustic Targets (`genre="ambient"`)
- **Headroom before Master**: Pad `-11 dB`, Keys/Motif `-9 dB`, Sub Drone `-13 dB`, Texture `-16 dB`, Percussion `-12 dB`.
- **Semantic Mixing Defaults**:
  - `Pads`: `channel_strip` (`low_cut_hz=120`, `warmth=20`, `presence=-1.0`, `stereo_width=135`)
  - `Keys/Motif`: `channel_strip` (`low_cut_hz=150`, `warmth=25`, `stereo_width=110`)
  - `Sub`: `channel_strip` (`low_cut_hz=28`, `warmth=15`, `stereo_width=0`)
  - `Master`: `master_chain` (`glue=15`, `air=0.5`, `loudness=20`, `ceiling_db=-1.0`) — preserve wide cinematic dynamics
- **Target `listen_and_analyze` Metrics**:
  - `integrated_lufs`: `-20.0` to `-13.0 LUFS`
  - `true_peak_dbtp`: `<= -1.0 dBTP`
  - `crest_factor_db`: `>= 9.0 dB`
  - `band_energy_pct`: Sub `<= 25%`, Bass `12–42%`, Low-Mid `<= 36%`, High `2–22%`.
