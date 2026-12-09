# M1.6.1 — Hardware readiness, review fixes & Laika-Daisy board support

**Status:** `SOFTWARE_QUALIFIED` / `HARDWARE_READY` — **not**
`HARDWARE_VERIFIED`. No physical STM32H743 execution was performed.

This PR keeps the M1.6 scope and fixes the defects found in review. It does not
add features beyond bring-up readiness.

## What changed

- **Clock (critical):** PLL1 `DIVN1/DIVP1/DIVQ1/DIVR1` are now encoded and
  decoded as `factor − 1`, matching RM0433. `SWS` uses the shifted field
  (`0x18`). The default plan is the Laika-Daisy/WeAct **HSE 25 MHz →
  M=5, N=160, P=2 → 400 MHz**, VOS1, LDO, 3 WS. The **480 MHz** plan is
  opt-in (`-DAMP_CLOCK_ALLOW_480=ON`), VOS0/revision-V gated, 4 WS. HSI 64 MHz
  remains the diagnostic fallback. HSE has a bounded `HSERDY` wait and a
  fallback reason. The CodeRabbit VOS1 claim was checked and found invalid:
  `0b10` is VOS1, not VOS2.
- **Protocol:** explicit request → reply table in firmware and host.
  `SET_CONTROL`=0x8B, `DIAG`=0x8C, `SELFTEST`=0x8D, `GET_PARAM`=0x8E; 0x8A is
  reserved for the fault event; unknown/pre-dispatch errors use 0x8F. Errors
  use the same declared reply type. `PARAMS` remains live-only; INIT is
  required before PROCESS. A reference transport validates the full
  PING→INFO→DIAG→SELFTEST→LOAD→INIT→PROCESS→PARAMS→SET_CONTROL→GET_PARAM→RESET→UNLOAD
  flow without hardware.
- **Fixture/CRC:** synthetic `.payload` is 4-byte aligned (219 → **220 B**);
  the generator and a loader-contract test reject non-multiples of 4, bad
  descriptor pointers and wrong hashes. CRC is one documented
  CRC-32/ISO-HDLC convention; the firmware value for the 4 synthetic blocks is
  **0xD5DCFBCB**, confirmed experimentally and cross-checked in C and Python.
  The old 0x24344155 test double-applied init/xorout.
- **Watchdog/faults:** IWDG starts before PR/RLR writes and waits for
  PVU/RVU/WVU with a timeout. The fault handler validates the frame pointer,
  handles extended-FPU/standard frames, captures frame validity, blinks the
  onboard LED (PE3, active low), and works before UART init. Fault payload is
  72 bytes (host accepts 64/72).
- **Continuity/qualification:** incomplete runs, runtime failures, non-finite
  samples, state resets, silence residual, explicit-reset failure and bypass
  problems now fail. The local baseline uses the correct channel; DC is signed
  per channel. Module-disable passthrough is a hard contract; effect-bypass
  passthrough and switching discontinuity are measured separately and the
  crossfade requirement is recorded. The host qualification rejects clock
  fallback, inconsistent readback, wrong VOS/VCO, bad revision, SELFTEST/DWT/
  stack/state failures.
- **Assets/build:** CMake tracks the synthetic generator inputs; the `dev`
  empty manifest is accepted; PlatformIO was not added (CMake kept as the
  single implementation, DFU documented).
- **Docs:** `M161_FINAL_REPORT`, `M161_REVIEW_RESOLUTION`,
  `M161_LAIKA_BOARD_REUSE`, `M161_FIRST_POWER_ON`, updated clock/qualification/
  memory/README/roadmap.

## Verified results

- 71/71 host tests pass (M0/M1/M1.5/M1.6 + clock registers + CRC + synthetic
  contract + protocol reference flow + CAB).
- `validate_stm32.py --self-test`: 14/14.
- Firmware builds: `test` (22,980 B flash), `priority` (91,092 B), and
  `480 MHz + IWDG` (23,316 B); all three `check_map: PASS`.
- Corrected continuity on the six priority models: **6/6**.
- No proprietary payload, IR or firmware artifact is published.

## Known limitations

- No physical execution yet. The first run must use the `test` profile; see
  `M161_FIRST_POWER_ON.md`.
- 480 MHz compiles but is not silicon-validated.
- Full 55-model continuity was run in quick mode under the corrected metric:
  54/55, with AMP:54's disabled-passthrough exception documented for M2.
- Bypass switching needs crossfade in M2; SAI/DMA and USB Audio are M3/M5.
- `PE3` LED conflicts with the candidate `SAI1_SD_B`; resolve before M3 RX.
