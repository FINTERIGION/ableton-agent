<!-- AUTO-GENERATED from src/ableton_agent/genres/data/*.yaml via `ableton-agent sync-docs` -->
# Genre Playbook: Chillstep

## Musical DNA
- **BPM**: `130 – 145 BPM` (sweet spot: `140 BPM`, Half-Time 4/4 (feels like 70 BPM)).
- **Recommended Keys & Scales**: `F Minor`, `D Minor`, `C Minor`, `A Minor`, `G Dorian` (`scale_mode=True`).
- **Typical Structure**:
  - `Atmosphere Intro` (Bars 1–17, 16 bars): Ethereal pad + piano/pluck motif + vinyl/rain texture (`filter_sweep` opening)
  - `Build-Up` (Bars 17–25, 8 bars): Soft snare roll (`buildup_snare_roll` low velocity) + gentle `riser_sweep`
  - `Drop 1 (Chill)` (Bars 25–41, 16 bars): Half-Time drums + deep warm sub/slow sine Wobble + lush chords + glassy pluck/vocal chop
  - `Breakdown` (Bars 41–57, 16 bars): Strip kick/sub, piano/pad call-and-response + atmospheric echo
  - `Drop 2` (Bars 57–73, 16 bars): Full Half-Time groove + upper octave arp layer
  - `Outro` (Bars 73–81, 8 bars): Fade drums & sub, resolve on warm pad tail

## Composition & Groove Playbook
- Half-time groove: `generate_pattern_clip(pattern_type='halftime_drums', params={'style': 'chillstep', 'hat_rate': '1/8'}, humanize='chillstep_lush')`.
- Lush emotional pads: `pattern_type='chords'`, `rhythm='chillstep_pad'`, `voicing_style='wide'`, plus `pattern_type='motif'` or glass `arpeggio`.
- Sub & Soft Wobble: clean mono sine sub below `90 Hz` + filtered Reese/Wavetable mid-bass automated with slow sine `wobble` (`rate='1/2'`).

## Live 12 Suite Native Sound Search Keywords
Use `search_browser()` with these high-hit keywords:
- **Drums**: "Chill", "Ambient Kit", "Vinyl Kit", "Electronic", "Trap", "808"
- **Pads / Chords**: "Ethereal", "Warm Pad", "Atmospheric", "Choir", "Wavetable", "Meld"
- **Plucks / Keys**: "Glass", "Pluck", "Felt Piano", "Electric", "Bell", "Vocal"
- **Bass**: "Sub Bass", "Reese", "Warm Bass", "Analog Bass"
- **Tone & Space**: "Auto Filter", "Hybrid Reverb", "Echo", "OTT", "Chorus-Ensemble"

## Starting Mix & Acoustic Targets (`genre="chillstep"`)
- **Headroom before Master**: Kick/Drums `-6 dB`, Sub Bass `-7 dB`, Mid Wobble/Reese `-11 dB`, Pads `-11 dB`, Pluck/Arp `-9 dB`, Texture `-17 dB`.
- **Semantic Mixing Defaults**:
  - `Drums`: `channel_strip` (`low_cut_hz=32`, `warmth=25`, `punch=40`, `stereo_width=100`)
  - `Sub Bass`: `channel_strip` (`low_cut_hz=28`, `warmth=20`, `stereo_width=0`)
  - `Pads`: `channel_strip` (`low_cut_hz=150`, `warmth=25`, `presence=-1.5`, `stereo_width=130`) + `sidechain_duck` (`source_track='Drums'`, `duck_amount=35`) or `pump_duck(rate='1/2')`
  - `Pluck / Arp`: `channel_strip` (`low_cut_hz=170`, `presence=0.5`, `stereo_width=115`) + light `ott_polish` (`amount=25`, `time='slow'`, `low_cut_hz=170`, `high_tame_db=-1.5`, `output_db=-2.0`)
  - `Master`: `master_chain` (`glue=30`, `air=0.5`, `loudness=42`, `ceiling_db=-1.0`)
- **Target `listen_and_analyze` Metrics**:
  - `integrated_lufs`: `-13.5` to `-9.5 LUFS`
  - `true_peak_dbtp`: `<= -1.0 dBTP`
  - `crest_factor_db`: `>= 7.0 dB`
  - `band_energy_pct`: Sub `<= 34%`, Bass `20–48%`, Low-Mid `<= 30%`, High `4–20%`.
