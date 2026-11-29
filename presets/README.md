# Optional Semantic `.adg` Macro Racks

`ableton-agent` works **zero-config out of the box**: when `apply_semantic_chain()` is called and no custom `.adg` exists in your Ableton User Library, it automatically assembles and controls Live 12 Suite native devices (`EQ Eight`, `Compressor`, `Saturator`, `Utility`, `Auto Pan-Tremolo`, `Multiband Dynamics`, `Glue Compressor`, `Limiter`).

If you prefer compact single-rack Macro control in Live's device view, you can optionally create any of the 4 Audio Effect Racks below in Ableton Live 12 Suite, save them into your User Library (e.g. `User Library/Presets/Audio Effects/Audio Effect Rack/`), and run `sync_browser_index()`. `apply_semantic_chain()` will automatically detect and prefer them.

## 1. `AI_ChannelStrip.adg`
Chain: `EQ Eight` → `Compressor` → `Saturator` → `Utility`
Macro names (exact):
- `Low Cut` (EQ Eight Band 1 HPF frequency: 20 Hz – 600 Hz)
- `Warmth` (Saturator Drive + Dry/Wet with gentle Output trim)
- `Presence` (EQ Eight Band 3 Bell at ~3.2 kHz: -6 dB – +6 dB)
- `Punch` (Compressor Threshold + Ratio/Dry-Wet)
- `Stereo Width` (Utility Width: 0% – 200%)
- `Gain` (Utility Gain: -18 dB – +12 dB)

## 2. `AI_PumpDuck.adg`
Chain: `Auto Pan` (Phase = 0°, Beat Sync = 1/4, Waveform = Inverted Sawtooth) or Shaper-mapped Utility Gain
Macro names (exact):
- `Duck Amount` (Auto Pan Amount: 0% – 85%)
- `Shape` (Auto Pan Shape: smooth to sharp)

## 3. `AI_MasterChain.adg`
Chain: `Glue Compressor` (Soft Clip On) → `EQ Eight` (High Shelf ~10.5 kHz) → `Limiter` (Ceiling max -1.0 dB)
Macro names (exact):
- `Glue` (Glue Compressor Threshold + Mix)
- `Air` (EQ Eight High Shelf Gain: -3 dB – +3 dB)
- `Loudness` (Limiter Gain: 0 dB – +9 dB)
- `Ceiling` (Limiter Ceiling: -6.0 dB – -1.0 dB)

## 4. `AI_OTTPolish.adg`
Chain: `Multiband Dynamics` (`OTT.adv` preset) → `EQ Eight` → `Utility`
Macro names (exact):
- `Amount` (Multiband Dynamics Amount: 0% – 100%)
- `Time` (Multiband Dynamics Time: 10% – 1000%)
- `Low Cut` (EQ Eight Band 1 HPF frequency: 20 Hz – 600 Hz)
- `High Tame` (EQ Eight Band 4 High Shelf at ~8.5 kHz: -6 dB – +4 dB)
- `Output` (Utility Gain: -18 dB – +12 dB)
