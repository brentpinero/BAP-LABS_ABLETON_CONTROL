# Tracktion Engine patches (the fork)

The engine is upstream Tracktion Engine at commit `e42d82f` (branch `develop`) plus the
patches here, applied in order. They are kept as a patch series so the public repo carries
the changes without a second copy of the engine.

```bash
sh daw_bench/tracktion_patches/apply.sh          # builds build/tracktion_fork (gitignored)
cmake -S daw_bench/tracktion_probe -B build/tracktion_probe -DCMAKE_BUILD_TYPE=Release \
      -DTRACKTION_ENGINE_DIR=$PWD/build/tracktion_fork
cmake --build build/tracktion_probe -j 10
python -m pytest daw_bench/test_tracktion_target.py     # includes the engine-core gates
```

| Patch | What it fixes | Measured (`engine_bench.py`) |
|---|---|---|
| `0001` sinc bypass at 1:1 | A sinc resampler still filtered a clip already at the project rate | `unity_src`: −21…−27 dBFS → −164 dBFS |
| `0002` render block offset | The render wrote the wrong slice of one block when the graph latency was not a multiple of the block size | `pdc_t0`: −28 dBFS over the first 250 ms → −164 dBFS |
| `0003` stretcher timing | With the Signalsmith stretcher, a stretched clip drifted (input frames per block were rounded) and started late (the stretcher was primed at speed 1 before the clip's speed was known) | `daw_project/test_render.py`: drift +56 ms per minute -> 0.0; start offset +15.8 ms at 1.2x -> 0.0 |
| `0004` automated faders | An automated volume or pan took its value at the start of each block and glided to it over 15 ms, so every ramp trailed by that much | `daw_project/test_render.py`: a fader ramp 0.29 dB off -> 0.004; a pan sweep 0.53 dB off -> 0.002 |

64-bit summing needs no patch: set `SettingID::use64Bit` (probe job field `sum_64bit`).

To add a patch: commit on `feature/agent_daw` in `build/tracktion_fork` (upstream's message
style, `Component: What changed`), then
`git -C build/tracktion_fork format-patch --no-signature -o daw_bench/tracktion_patches e42d82f`.
Patches 0001 to 0003 are candidates to send upstream; 0004 changes how automated faders behave, which upstream may see as a design choice.
