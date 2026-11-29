# Genre Playbook: Chillstep

## Musical DNA
- **BPM**: `130 – 145 BPM` Half-Time (sweet spot: `140 BPM`, 4/4 time — feels like 70 BPM with lush double-time detail).
- **Recommended Keys & Scales**: `F Minor`, `D Minor`, `C Minor`, `A Minor`, `G Dorian` (`scale_mode=True`).
- **Typical Structure (~3:00 at 140 BPM)**:
  - `Atmosphere Intro` (Bars 1–17, 16 bars): Ethereal pad + piano/pluck motif + vinyl/rain texture (`filter_sweep` opening)
  - `Build-Up` (Bars 17–25, 8 bars): Soft snare roll (`buildup_snare_roll` low velocity) + gentle `riser_sweep`
  - `Drop 1 (Chill)` (Bars 25–41, 16 bars): Half-Time drums + deep warm sub/slow sine Wobble + lush chords + glassy pluck/vocal chop
  - `Breakdown` (Bars 41–57, 16 bars): Strip kick/sub, piano/pad call-and-response + atmospheric echo
  - `Drop 2` (Bars 57–73, 16 bars): Full Half-Time groove + upper octave arp layer
  - `Outro` (Bars 73–81, 8 bars): Fade drums & sub, resolve on warm pad tail

## Harmony, Plucks & Deep Smooth Bass
- Favor emotional minor 9th / sus2 / add9 progressions (e.g. `Fm9 - Dbmaj9 - Abmaj7 - Ebsus2`).
- **Pads / Chords**: `generate_pattern_clip(pattern_type="supersaw_chords", params={"rhythm": "chillstep_pad", "voicing_width": "wide"}, humanize="chillstep_lush", scale_lock="snap")`.
- **Glass Arp / Pluck**: `generate_pattern_clip(pattern_type="arpeggio", params={"pattern": "up_down", "rate": "1/8", "octaves": 2, "gate": 0.75}, humanize="chillstep_lush")`.
- **Sub & Soft Wobble Bass**: Keep a clean mono sine sub below `90 Hz`, plus an optional filtered Reese / Wavetable mid-bass layer automated with a gentle sine wobble:
  - `write_clip_automation(track_ref="Mid Bass", device_ref="Auto Filter", param_name="Frequency", template="wobble", template_params={"rate": "1/2", "waveform": "sine", "min_val": 0.18, "max_val": 0.62}, length_bars=4)`.

## Half-Time Chillstep Drum Pocket
1. Always call `get_drum_pads()` or let `generate_pattern_clip` auto-map the loaded Drum Rack.
2. Core loop: `generate_pattern_clip(pattern_type="halftime_drums", params={"style": "chillstep", "hat_rate": "1/8", "ghost_notes": True}, humanize="chillstep_lush")`.
3. Signature feel: Kick on beat 1 + gentle syncopated kicks (`2.75`/`4.5`), **beat 3 snare layered with rimshot** fed into a long `Hybrid Reverb` send (`-10 dB`), soft brushed hats.

## Live 12 Suite Native Sound Search Keywords
- **Drums**: `"Chill"`, `"Ambient Kit"`, `"Vinyl Kit"`, `"Electronic"`, `"Trap"`, `"808"` (`category="drums"`)
- **Pads / Chords**: `"Ethereal"`, `"Warm Pad"`, `"Atmospheric"`, `"Choir"`, `"Wavetable"`, `"Meld"` (`category="sounds"`)
- **Plucks / Keys**: `"Glass"`, `"Pluck"`, `"Felt Piano"`, `"Electric"`, `"Bell"`, `"Vocal"` (`category="sounds"`)
- **Bass**: `"Sub Bass"`, `"Reese"`, `"Warm Bass"`, `"Analog Bass"` (`category="sounds"`)
- **Tone & Space**: `"Auto Filter"`, `"Hybrid Reverb"`, `"Echo"`, `"OTT"`, `"Chorus-Ensemble"` (`category="audio_effects"`)

## Starting Mix & Acoustic Targets (`genre="chillstep"`)
- **Headroom before Master**: Kick/Drums `-6 dB`, Sub Bass `-7 dB`, Mid Wobble/Reese `-11 dB`, Pads `-11 dB`, Pluck/Arp `-9 dB`, Texture `-17 dB`.
- **Semantic Mixing Defaults**:
  - `Drums`: `channel_strip` (`low_cut_hz=32`, `warmth=25`, `punch=40`, `stereo_width=100`)
  - `Sub Bass`: `channel_strip` (`low_cut_hz=28`, `warmth=20`, `stereo_width=0`)
  - `Pads`: `channel_strip` (`low_cut_hz=150`, `warmth=25`, `presence=-1.5`, `stereo_width=130`) + `pump_duck` (`duck_amount=35`, `rate="1/2"`, `shape="smooth"`)
  - `Pluck / Arp`: `channel_strip` (`low_cut_hz=170`, `presence=0.5`, `stereo_width=115`) + light `ott_polish` (`amount=25`, `time="slow"`, `low_cut_hz=170`, `high_tame_db=-1.5`, `output_db=-2.0`)
  - `Master`: `master_chain` (`glue=30`, `air=0.5`, `loudness=42`, `ceiling_db=-1.0`)
- **Target `listen_and_analyze` Metrics**:
  - `integrated_lufs`: `-13.5` to `-9.5 LUFS`
  - `true_peak_dbtp`: `<= -1.0 dBTP`
  - `crest_factor_db`: `>= 7.0 dB` (keep airy breathing room — never brickwall like aggressive Dubstep)
  - `band_energy_pct`: Sub `<= 34%`, Bass `20–48%`, Low-Mid `<= 30%`, High `4–20%` (smooth, non-fatiguing highs).
