# M1.6 — STM32H743 native runtime hardening & DSP validation

**Status:** `SOFTWARE_QUALIFIED` / `HARDWARE_READY` — **not** `HARDWARE_VERIFIED`.
No physical STM32H743 execution was performed in this branch.

## What changed

- **Clock (critical):** the M1.5 PLL produced a 960 MHz VCO (outside the H743
  192–836 MHz range). New plans use `M=4,N=30,P=1` → 480 MHz VCO (rev V+) and
  `M=4,N=25,P=1` → 400 MHz (rev Y/unknown), with VOS0/VOS1, correct flash
  latency, register readback and HSI fallback.
- **Live parameters (critical):** `amp_set_params()` no longer zeroes the 6 KiB
  state slot or calls `init`. Double-buffered parameter/control snapshots are
  published atomically; the audio block consumes a coherent 15-word snapshot.
  `RESET` remains the explicit full reset.
- **Protocol:** `PARAMS` is a live update; added `SET_CONTROL`, `DIAG`,
  `SELFTEST`, `GET_PARAM`; `INFO` layout unchanged.
- **Validation:** new M1.6 differential/continuity suite over all 55 models
  (silence, impulses, amplitudes, multitone, sweep, transients, repeated
  updates, bypass, reset, model switch, NaN/Inf), plus WAVs for listening.
- **CAB:** FIR history/block-boundary tests, bypass tests, and a host
  direct-FIR vs partitioned benchmark. The default backend was not changed.
- **Assets/build:** explicit `complete`/`priority`/`local`/`dev`/`test` profiles,
  strict checksum validation, and a synthetic 219-byte overlay for hardware
  qualification without proprietary assets.
- **Firmware:** DIAG/SELFTEST, stack high-water, state CRC, optional watchdog,
  DTCM scratch, updated linker/map checks, test-only build.
- **Documentation:** baseline audit, clock, runtime, continuity, CAB, benchmark,
  memory, assets, hardware procedure, resource budget, final report, roadmap.

## Verified results

- 55/55 differential pass (52 JIT + 3 single-step for a Unicorn translator
  limitation: AMP:3, 10, 24).
- 55/55 continuity pass; 0 live state resets; 2,612 resets in the old
  parameter+reset path (comparison).
- 6/6 priority full traces: `bit_exact`, `instructions_equal`,
  `indirect_targets_equal` (M1.5 reported false negatives due to a normalization
  bug).
- 69 unit/host tests pass, 3 conditional skips; 21 CAB tests; 9/9 protocol
  self-tests.
- Firmware builds: `priority` (6 assets, 89,588 B flash) and `test` (synthetic,
  21,476 B flash); `check_map` PASS.
- GitHub Actions `workflow_dispatch` run `47853582474`: **tests** and
  **firmware** jobs pass.
- Benchmarks: 52 JIT models, 7,100–106,130 instructions per 64-frame block
  (median 54,986); AMP:4 stress path ~255k. Host/Unicorn only, not M7 cycles.

## Not verified / risks

- No physical board; clock frequencies, DWT cycles, ABI, caches, MPU and audio
  I/O are pending.
- 3 models require single-step emulation; not a hardware result.
- CAB is an experimental host copy, not a bit-exact commercial cabinet.
- 48 kHz not validated.
- Long stereo delay/reverb likely does not fit the WeAct board without external
  SDRAM.

## Test plan

```sh
AMPERO_LAB_NATIVE_GUARD=1 python -B -m unittest discover -s dsp-lab/tests -v
AMPERO_LAB_NATIVE_GUARD=1 python -B dsp-lab/tools/validate_m16.py --models all --mode differential
AMPERO_LAB_NATIVE_GUARD=1 python -B dsp-lab/tools/validate_m16.py --models all --mode continuity
AMPERO_LAB_NATIVE_GUARD=1 python -B dsp-lab/tools/validate_relocation.py --models priority --extended
python -B dsp-lab/tools/validate_stm32.py --self-test
cmake ... -DAMP_ASSET_PROFILE=priority && cmake --build ...
cmake ... -DAMP_ASSET_PROFILE=test && cmake --build ...
python -B dsp-lab/tools/m16_summary.py
```

Hardware qualification: see
`dsp-lab/docs/M16_HARDWARE_QUALIFICATION.md`. Do not mark
`HARDWARE_VERIFIED` without attaching the physical `validate_stm32.py` JSONs.

Full report: `dsp-lab/docs/M16_FINAL_REPORT.md`.
