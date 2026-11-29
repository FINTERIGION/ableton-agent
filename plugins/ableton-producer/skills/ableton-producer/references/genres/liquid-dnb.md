# Genre Playbook: Liquid Drum & Bass

## Musical DNA
- **BPM**: `168 – 176 BPM` (sweet spot: `172 BPM`, 4/4 time).
- **Recommended Keys & Scales**: `F Minor`, `D Minor`, `A Minor`, `E Dorian`, `C Minor` (`scale_mode=True`).
- **Typical Structure (~3:15 at 172 BPM)**:
  - `Intro` (Bars 1–17, 16 bars): Soulful Rhodes/pad + filtered break (`filter_sweep` opening)
  - `Build` (Bars 17–33, 16 bars): Full break + rising sub/pad + `riser_sweep`
  - `Drop 1` (Bars 33–65, 32 bars): Crisp Two-Step break + gliding sub/Reese + emotional piano/pad + bright arp
  - `Breakdown` (Bars 65–81, 16 bars): Strip drums/sub, lush chords + atmospheric vocal/bell motif
  - `Drop 2` (Bars 81–113, 32 bars): Full energy + layered ride cymbal + counter-melody
  - `DJ Outro` (Bars 113–129, 16 bars): Break + ride + sub fading clean

## Two-Step Break, Gliding Sub & Soulful Chords
- **Drums**: `generate_pattern_clip(pattern_type="dnb_break_drums", params={"include_ride": True}, humanize="liquid_dnb")`.
  - Signature pocket: Kick on beats `1.0` and `3.5`, crisp high-passed snare on `2.0` and `4.0`, ghost snares at `2.75`/`4.75`, driving 16th hi-hats.
- **Bass**: Pure mono sine sub (`F1–C2`) gliding with sustained 1–2 bar notes + filtered mid-Reese layer high-passed above `110 Hz`.
- **Chords & Arp**: `generate_pattern_clip(pattern_type="supersaw_chords", params={"rhythm": "sustain", "voicing_width": "wide"}, humanize="jazzy_keys", scale_lock="snap")` plus rolling `1/8` or `1/16` `arpeggio`.

## Live 12 Suite Native Sound Search Keywords
- **Drums**: `"Drum & Bass"`, `"Break"`, `"Liquid"`, `"Jungle"`, `"Amen"`, `"Electronic"` (`category="drums"`)
- **Bass**: `"Reese"`, `"Sub Bass"`, `"808"`, `"Deep Bass"`, `"Analog Bass"` (`category="sounds"`)
- **Keys / Pads**: `"Rhodes"`, `"Electric"`, `"Grand Piano"`, `"Warm Pad"`, `"Strings"`, `"Choir"` (`category="sounds"`)
- **FX**: `"OTT"`, `"Auto Filter"`, `"Hybrid Reverb"`, `"Echo"`, `"Drum Buss"` (`category="audio_effects"`)

## Starting Mix & Acoustic Targets (`genre="liquid_dnb"`)
- **Headroom before Master**: Drums `-5 dB`, Sub Bass `-6.5 dB`, Reese Mid `-10.5 dB`, Chords/Pad `-11 dB`, Arp/Lead `-9 dB`.
- **Semantic Mixing Defaults**:
  - `Drums`: `channel_strip` (`low_cut_hz=35`, `warmth=25`, `punch=60`, `presence=1.5`, `stereo_width=95`)
  - `Sub Bass`: `channel_strip` (`low_cut_hz=28`, `warmth=20`, `stereo_width=0`)
  - `Chords / Arp`: `channel_strip` (`low_cut_hz=170`, `warmth=20`, `stereo_width=125`) + light `ott_polish` (`amount=25`, `time="fast"`, `low_cut_hz=170`, `output_db=-1.5`)
  - `Master`: `master_chain` (`glue=45`, `air=1.5`, `loudness=58`, `ceiling_db=-1.0`)
- **Target `listen_and_analyze` Metrics**:
  - `integrated_lufs`: `-10.5` to `-6.5 LUFS`
  - `true_peak_dbtp`: `<= -1.0 dBTP`
  - `crest_factor_db`: `>= 5.5 dB`
  - `band_energy_pct`: Sub `<= 34%`, Bass `18–45%`, Low-Mid `<= 26%`, High `8–30%`.
