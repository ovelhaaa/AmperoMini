# STM32H743 bare-metal AMP overlay lab

Minimal, reproducible bare-metal firmware for the **WeAct MiniSTM32H743VIT6**
that copies a locally relocated Ampero **AMP** overlay into ITCM at
`0x00008000` and executes it through the original AAPCS32 entry points.
There is no vendor HAL, no USB, and no audio peripheral. USART1 provides a
versioned command/response protocol, DWT cycle statistics, and fault capture.

> **Physical execution has NOT been performed by the author of this tree.**
> No board was flashed and no cycle counts or audio measurements were taken
> on silicon. All reference vectors below come from the host Unicorn runtime.
> The statement "PASS" in an offline report means only that the host reference
> was produced and checked; a hardware run is required before claiming
> physical validation.

---

## 1. Layout

| Path | Purpose |
|---|---|
| `CMakeLists.txt` | build, asset generation, `.bin`/`.hex`, map check |
| `toolchain/arm-none-eabi.cmake` | `arm-none-eabi-gcc` cross toolchain |
| `linker/stm32h743vit6.ld` | memory map, `.amp_state`, overlay window, stack |
| `include/` | minimal CMSIS-style register definitions and module headers |
| `src/startup_stm32h743.S` | vector table, reset handler, fault entry stubs |
| `src/system.c` | clock, FPU, MPU, I/D cache, DWT |
| `src/uart.c` | polled USART1 PA9/PA10, 115200 8N1 |
| `src/overlay.c` | asset validation, ITCM copy, ABI adapter, state slot |
| `src/protocol.c` | framed protocol, CRC-32, duplicate suppression, fault service |
| `src/fault.c` | HardFault/MemManage/BusFault/UsageFault snapshot |
| `src/bench.c` | cycle sample ring and min/median/p95/p99/max |
| `src/crc32.c`, `src/sha256.c` | frame CRC-32 and payload integrity |
| `assets/` | **generated, git-ignored** C arrays and allow-list |
| `build/` | **generated, git-ignored** ELF/BIN/HEX/MAP and reports |
| `tools/check_map.py` | post-link map/ELF layout checker |
| `../../tools/prepare_firmware_assets.py` | local asset generator |
| `../../tools/validate_stm32.py` | host protocol/reference validator |

`amp_assets.c` and `amp_assets.h` are generated **only** under
`dsp-lab/targets/stm32h743/assets/` (or the CMake build directory). They are
never at the target root and are excluded by the local `.gitignore`.

### Local assets are not committed

`assets/` and `build/` are ignored by `dsp-lab/targets/stm32h743/.gitignore`.
The tracked source contains no overlay payload bytes. Verify with:

```powershell
git status --porcelain --untracked-files=all |
  Select-String 'amp_assets|_itcm\.bin|payload'
# expected: no output
```

---

## 2. Build

Prerequisites used for the reported build:

* `arm-none-eabi-gcc` 10.3.1 (GNU Arm Embedded Toolchain 10 2021.10)
* CMake 4.1.1, Ninja 1.12.1
* Python 3.14 (asset generation; only standard library + local `dsp-lab/runtime`)

From the repository root (PowerShell), using an absolute toolchain path:

```powershell
$target = (Resolve-Path dsp-lab/targets/stm32h743).Path
cmake -S $target -B "$target/build" -G Ninja `
      "-DCMAKE_TOOLCHAIN_FILE=$target/toolchain/arm-none-eabi.cmake"
cmake --build "$target/build"
```

From `cmd.exe`:

```bat
cmake -S dsp-lab\targets\stm32h743 -B dsp-lab\targets\stm32h743\build -G Ninja ^
  -DCMAKE_TOOLCHAIN_FILE=%CD%\dsp-lab\targets\stm32h743\toolchain\arm-none-eabi.cmake
cmake --build dsp-lab\targets\stm32h743\build
```

At configure time CMake runs `prepare_firmware_assets.py` for the selected
`AMP_ASSET_PROFILE` (default `priority`, 6 models). The generated
`amp_assets.{c,h}` and `amp_assets_manifest.json` live inside the build
directory, never in the source tree.

| Profile | Content | Missing assets |
|---|---|---|
| `complete` | AMP 0…54 | configure **fails** unless 55 are present |
| `priority` | AMP 0,2,25,36,47,52 | configure **fails** unless 6 are present |
| `local` | explicit `AMP_ASSET_MODELS` | configure **fails** if missing |
| `dev` | whatever exists | explicit opt-in to an empty allow-list |
| `test` | synthetic overlay 0xFF00 | self-contained; no vendor data |

Hash/size/descriptor mismatches always fail. `-DAMP_CLOCK_FORCE_CONSERVATIVE=ON`
forces the 400 MHz plan; `-DAMP_ENABLE_IWDG=ON` enables the optional watchdog.
See [M16_ASSET_REPRODUCIBILITY](../../docs/M16_ASSET_REPRODUCIBILITY.md).

Clean rebuild:

```powershell
Remove-Item -Recurse -Force dsp-lab/targets/stm32h743/build
cmake -S ... -B ... -G Ninja "-DCMAKE_TOOLCHAIN_FILE=..."
cmake --build ...
```

### Reported clean-build result

With the six local priority payloads (AMP `0,2,25,36,47,52`):

```text
Memory region         Used Size  Region Size  %age Used
           FLASH:       79700 B         2 MB      3.80%
        ITCM_LOW:          0 GB        32 KB      0.00%
    ITCM_OVERLAY:         32 KB        32 KB    100.00%
        DTCM_LOW:          4 KB       109 KB      3.67%
       AMP_STATE:          6 KB         6 KB    100.00%
        DTCM_MID:          0 GB         5 KB      0.00%
           STACK:          8 KB         8 KB    100.00%
             AXI:       31904 B       512 KB      6.09%
              D2:          0 GB       288 KB      0.00%
              D3:          0 GB        64 KB      0.00%
   text    data     bss     dec     hex filename
  79684      16   83088  162788   27be4 firmware.elf

check_map: PASS (10 regions, 14 sections)
```

Artifacts (current local asset set):

| File | Bytes |
|---|---|
| `build/firmware.elf` | 206,108 |
| `build/firmware.bin` | 79,700 |
| `build/firmware.hex` | 224,247 |
| `build/firmware.map` | 56,930 |

A clean build with the exact flags below produced **no compiler warnings**
(`-Wall -Wextra`). The `-Wattribute-alias` warnings from an earlier draft were
removed by replacing the AEABI aliases with correctly typed wrappers.

Compile flags:

```text
-mcpu=cortex-m7 -mthumb -mfpu=fpv5-d16 -mfloat-abi=hard -O2
-ffunction-sections -fdata-sections -ffreestanding -fno-common
-Wall -Wextra -std=gnu11
```

Link flags:

```text
-nostdlib -Tlinker/stm32h743vit6.ld -Wl,--gc-sections -Wl,--cref
-Wl,-Map=firmware.map -Wl,--print-memory-usage -lgcc
```

### Layout check

The post-link step runs `tools/check_map.py`, and a standalone target exists:

```powershell
cmake --build dsp-lab/targets/stm32h743/build --target check_map
```

It fails if `.amp_state` is not exactly `0x2001B400 + 0x1800`, if the overlay
window is not `0x00008000 + 0x8000`, if the stack overlaps the state slot, if
the memory regions overlap, or if `_estack`/`_samp_state`/`_soverlay` disagree.
The linker script has matching `ASSERT()`s.

---

## 3. Memory map

| Region | Base | Size | Contents / notes |
|---|---:|---:|---|
| `FLASH` | `0x08000000` | 2 MiB | vector table, `.text`, `.rodata`, `.data` LMA |
| `ITCM_LOW` | `0x00000000` | 32 KiB | unused by this image |
| `ITCM_OVERLAY` | `0x00008000` | 32 KiB | `.overlay_window` NOLOAD, relocated payload |
| `DTCM_LOW` | `0x20000000` | 0x1B400 (109 KiB) | `.fault_stack` 4 KiB at base; rest free |
| `AMP_STATE` | `0x2001B400` | 0x1800 (6 KiB) | `.amp_state` NOLOAD; exact ABI address |
| `DTCM_MID` | `0x2001CC00` | 0x1400 (5 KiB) | unused gap above the state slot |
| `STACK` | `0x2001E000` | 8 KiB | main MSP stack, `_estack = 0x20020000` |
| `AXI` | `0x24000000` | 512 KiB | `.data`, `.bss`, protocol buffers, audio scratch |
| `D2` | `0x30000000` | 288 KiB | declared, unused |
| `D3` | `0x38000000` | 64 KiB | declared, unused |

The DTCM is split into non-overlapping linker regions solely so the AMP state
slot keeps its original absolute address. `DTCM_LOW + AMP_STATE + DTCM_MID +
STACK = 128 KiB` exactly.

Stack choice: the main stack is **above** the state slot
(`0x2001E000..0x20020000`), so it cannot overlap `0x2001B400..0x2001CC00`.
The overlay's own frames grow down from `0x20020000`. The emulator measured
192–208 bytes of overlay stack use for the priority models; 8 KiB is reserved.
The 4 KiB fault-diagnostic stack is at `0x20000000`.

`.amp_state` is `NOLOAD`; the overlay loader zeros all 1536 words before
`init`, before model changes and on `RESET`. **`PARAMS` does not touch it**: a
live parameter update publishes a coherent double-buffered snapshot. The state
is preserved across `PROCESS` blocks and across `PARAMS`.

---

## 4. Clock, FPU, MPU and caches

### Clock

The target is the **WeActStudio MiniSTM32H7xx core board, STM32H743VIT6**
(2 MiB flash, 1 MiB RAM, 8 MiB QSPI flash, 8 MiB SPI flash, no SDRAM). The
official board repository defines `HSE_VALUE = 25000000`; the default plan uses
that HSE. The internal HSI 64 MHz is the diagnostic fallback, not the normal
source.

Two HSE PLL1 plans are implemented in `include/clock_plan.h`:

| Plan | M | N | P | VCO | SYSCLK/HCLK | Flash | VOS | Revisions |
|---|---:|---:|---:|---:|---:|---|---|---|
| 400 MHz (default) | 5 | 160 | 2 | **800 MHz** | 400/200 MHz | 3 WS | VOS1 | all |
| 480 MHz (opt-in) | 5 | 96 | 1 | **480 MHz** | 480/240 MHz | 4 WS | VOS0 + ODEN | V (`0x2003`) or newer |

The 400 MHz VCO is 800 MHz, inside the documented 192–836 MHz wide range:
`25/5 × 160 / 2 = 400 MHz`. The 480 MHz plan uses `25/5 × 96 / 1 = 480 MHz`.
The M1.5 configuration used `N=60`, `P=2`, which produced a **960 MHz VCO**,
outside the documented range.

Sequence:

1. HSI on, ready, `HSIDIV = /1`; read `DBGMCU_IDCODE` (`DEV_ID`, `REV_ID`).
2. Enable HSE, wait `HSERDY` with a timeout; on failure fall back to HSI.
3. Select 400 by default. Select 480 only when built with
   `-DAMP_CLOCK_ALLOW_480=ON` and the revision is `0x2xxx`; otherwise 400.
   HSI is explicit or a failure fallback.
4. Enable SYSCFG clock; require the internal LDO (`PWR_CR3.LDOEN`).
5. Voltage: VOS1 → wait `ACTVOSRDY`; for 480, set `ODEN` and verify
   `ACTVOS = 0b11`.
6. Flash latency for the plan, with readback.
7. PLL1 off, source/M/RGE/VCOSEL configured, `PLL1DIVR` encoded as
   `(N-1, P-1, Q-1, R-1)`, `PLL1ON`, wait `PLL1RDY`.
8. D1/D2/D3 prescalers, switch `SW=PLL1`, wait `SWS=PLL1` using the shifted
   field (`0x18`).
9. Recompute the effective clock **from the registers** (decoding the dividers
   with `+1`) and compare with the plan; any mismatch falls back to HSI.

If any step fails, the firmware returns to HSI 64 MHz, sets the prescalers to
`/1`, uses 2 flash wait states, and reports `clock_fallback = 1` plus a reason
code in `INFO`/`DIAG`. The reported effective clock is register-derived
nominal, **not measured**; it is not a claim of silicon accuracy. A hardware
qualification run rejects any fallback. See
[M16_CLOCK_CONFIGURATION](../../docs/M16_CLOCK_CONFIGURATION.md).

### FPU

* `CPACR` CP10/CP11 full access before any C floating-point code.
* `FPSCR = 0` before every `init` and `process` call.
* AAPCS makes FPSCR caller-saved; the firmware treats it as clobbered across
  calls and re-establishes zero each time. The original overlay may use double
  precision in a few paths; `fpv5-d16` is required. VOS0 is used only by the
  opt-in 480 MHz plan.

### MPU

The MPU is programmed with seven regions, then enabled with
`PRIVDEFENA = 1` (privileged default map for flash/peripherals not covered).
`HFNMIENA` is left clear so the fault service runs on the default map.

| # | Region | Base | Size | Attributes | XN |
|---:|---|---:|---:|---|---|
| 0 | flash | `0x08000000` | 2 MiB | normal, write-through, RO | no |
| 1 | ITCM | `0x00000000` | 64 KiB | normal, non-cacheable | no |
| 2 | DTCM | `0x20000000` | 128 KiB | normal, non-cacheable | yes |
| 3 | AXI SRAM | `0x24000000` | 512 KiB | normal, write-back/write-allocate | yes |
| 4 | D2 SRAM | `0x30000000` | 256 KiB | normal, non-cacheable | yes |
| 5 | D2 SRAM | `0x30040000` | 32 KiB | normal, non-cacheable | yes |
| 6 | D3 SRAM | `0x38000000` | 64 KiB | normal, non-cacheable | yes |

D2 is split because 288 KiB is not a power of two and MPU regions must be
power-of-two sized/aligned.

### Caches

* I-cache and D-cache enabled in `SCB_CCR` after a full invalidate.
* `dcache_clean_range`, `dcache_invalidate_range`,
  `dcache_clean_invalidate_range`, `icache_invalidate_all` are provided.
* Overlay load does: copy → `dcache_clean_range` → `DSB` → `ISB` →
  `icache_invalidate_all` → `DSB`/`ISB` before the first call.
* ITCM is normal non-cacheable, so the D-cache clean over the overlay window is
  architecturally a no-op; it is still executed to keep the sequence correct if
  the strategy is ever changed.
* `.data`/`.bss` and protocol buffers are in AXI (cacheable). There is no DMA
  in this firmware, so CPU cache coherence is sufficient.

---

## 5. Overlay ABI and loader

Descriptor at the payload start (5 words, little endian):

```c
typedef struct {
    const char *name;          /* pointer inside the relocated payload */
    void (*init)(volatile uint16_t *knobs, uint16_t *tapTempo);
    void (*process)(float *data, uint16_t scalarCount,
                    volatile uint16_t *knobs, uint8_t *bypass,
                    uint8_t *moduleSwitch, uint16_t *tapTempo,
                    uint16_t *extParam);
    uint32_t magic;            /* 0x5555AAAA */
    uint32_t next;             /* 0 */
} amp_descriptor;
```

The entry pointers carry the Thumb bit (`bit 0 = 1`). `process` receives
R0=data, R1=128 scalars (64 stereo frames), R2=knobs, R3=bypass; the three
32-bit **pointers** `moduleSwitch` (enable), `tapTempo`, `extParam` are at
`[SP]`, `[SP+4]`, `[SP+8]`. The adapter is compiled with the same signature;
disassembly confirms `SP` is 8-byte aligned and the three stack words are
stored in that order. `init` receives R0=knobs, R1=tapTempo.

Loader steps in `amp_load()`:

1. refuse if a fault is latched, the model is not in the generated allow-list,
   or the asset table is empty;
2. check payload size (20 bytes ≤ size ≤ 32 KiB, multiple of 4), window base
   `0x8000`, state base `0x2001B400`, and that the payload fits the 32 KiB
   window;
3. zero the full 6 KiB state slot, copy the payload into ITCM;
4. re-hash the copied bytes with SHA-256 and CRC-32 and compare with the
   generated asset;
5. validate descriptor magic/next, name pointer, Thumb bits, and both entry
   points inside `[0x8000, 0x8000+size)`;
6. clean/invalidate caches, `DSB`/`ISB`, select the model.

`amp_init()` zeroes the state slot, sets `FPSCR=0`, calls the Thumb `init`
pointer, and records the cycle count. `amp_set_params()` publishes a coherent
double-buffered parameter snapshot and **does not touch the state slot or call
`init`**: ordinary parameter changes preserve filter, nonlinear, delay and
dynamic state. `amp_reset()` is the explicit full reset (zero state + `init`).
`amp_set_control()` publishes enable/bypass/tempo without touching the state;
`amp_unload()` zeroes the state and clears the selection. The block consumes a
15-word snapshot copied with a short PRIMASK save/restore, so multiple control
publications during a block cannot tear the values.

`amp_parameter_meta()` exposes name/max/default; `amp_state_crc32()`,
`amp_param_generation()` and `amp_control_generation()` are diagnostic hooks
used by `DIAG`. See [M16_RUNTIME_HARDENING](../../docs/M16_RUNTIME_HARDENING.md).

### Allowed models (generated from local manifests)

| ID | Name | Payload bytes | Patches | Init (Thumb) | Process (Thumb) |
|---:|---|---:|---:|---:|---:|
| 0 | Tweed Lux | 13,408 | 12 | `0x00009729` | `0x00009A91` |
| 2 | Black Twin | 12,096 | 14 | `0x00008DC9` | `0x0000912D` |
| 25 | Marshell 800 | 9,584 | 12 | `0x00008DB1` | `0x00008FBD` |
| 36 | Eddie 51 | 12,056 | 14 | `0x00008F2D` | `0x000093A5` |
| 47 | Alchemy Pre | 4,848 | 11 | `0x00008159` | `0x000083F9` |
| 52 | Acoustic Preamp 1 | 15,028 | 15 | `0x000095E9` | `0x0000982D` |

Payload SHA-256 values:

```text
AMP:0   6980220ad1d6cc91a3bed210b1eab900e5fbd9f06594b7b42787e2bdd0f53e5f
AMP:2   0f9393fd9d14fa733fa7c091d74ac8f48ff8aef1d932ea9fc88a0015c790c941
AMP:25  b234bc2f1d998619bc21cf8212c05a1c341bff3a92380d16fe80319b7893cb57
AMP:36  c5bc0071a95c439c3a4d144495b92ec7983785ce5871d2d3d1eb928cc1fb8e7f
AMP:47  95779b8c14ff01a49611adf5c571d55a824b2fdfbbdb6cdae64eab6cbbef7716
AMP:52  10ba5ea859abdb92af9c32e6d09bb2d15d224c2cc835f6845720637ee14f6323
```

Generate payloads and assets locally:

```powershell
python -B dsp-lab/tools/relocate_overlay.py --group AMP --id 0 --strategy itcm --analyze
python -B dsp-lab/tools/prepare_firmware_assets.py --models priority
```

`--models all` uses every manifest present; `--models 0,2,47` selects explicit
IDs. The generator refuses unresolved manifests, missing payloads for explicit
IDs, payload-without-manifest, and any hash/size/descriptor mismatch.

---

## 6. Serial wiring and protocol

USART1 on the WeAct MiniSTM32H743VIT6:

| Board pin | Signal | USB-UART adapter |
|---|---|---|
| PA9 | USART1_TX (AF7) | RXD |
| PA10 | USART1_RX (AF7) | TXD |
| GND | ground | GND |
| 3V3 | logic reference | 3V3 (do not back-power) |

**115200 baud, 8 data bits, no parity, 1 stop bit, no flow control.** Do not
connect a 5 V adapter without level shifting. The firmware polls USART1; no
interrupt is required.

### Frame

Little endian, 20-byte header + payload:

| Offset | Size | Field |
|---:|---:|---|
| 0 | 4 | magic `0x314D5041` (`"AMP1"`) |
| 4 | 1 | protocol version = 1 |
| 5 | 1 | message type |
| 6 | 1 | status (0 in requests) |
| 7 | 1 | flags = 0 |
| 8 | 4 | sequence |
| 12 | 2 | payload length (≤ 8192) |
| 14 | 2 | reserved = 0 |
| 16 | 4 | CRC-32 over bytes 0–15 and the payload |
| 20 | N | payload |

CRC-32 is IEEE 802.3 (reflected `0xEDB88320`, init/final xor `0xFFFFFFFF`),
the same as Python `binascii.crc32` and `crc32("123456789") = 0xCBF43926`.

### Commands

| Type | Command | Request payload | Response type | Response payload |
|---:|---|---|---:|---|
| `0x01` | `PING` | none | `0x81` | `<II` uptime ms, protocol |
| `0x02` | `INFO` | none | `0x82` | 160-byte status block |
| `0x03` | `LOAD` | `<H` model id | `0x83` | 64-byte asset reply |
| `0x04` | `INIT` | 15×`u16` params + `u16` tempo = 32 B | `0x84` | `<II` init cycles, state base |
| `0x05` | `PROCESS` | 1–8 × 512-byte blocks | `0x85` | `<HHI` + per-block cycles/samples |
| `0x06` | `PARAMS` | 32 B, same as `INIT` | `0x86` | `<II` **update** cycles, state base |
| `0x07` | `RESET` | none | `0x87` | none |
| `0x08` | `UNLOAD` | none | `0x88` | none |
| `0x09` | `GET_FAULT` | none | `0x89` | 72-byte fault snapshot |
| `0x0A` | `SET_CONTROL` | `u8 enable, u8 bypass, u16 tempo` | `0x8B` | none |
| `0x0B` | `DIAG` | none | `0x8C` | 288-byte diagnostic block |
| `0x0C` | `SELFTEST` | none or `u32 groups` | `0x8D` | 128-byte self-test result |
| `0x0D` | `GET_PARAM` | `u16 model, u8 index` | `0x8E` | 40-byte parameter metadata |
| — | `FAULT_EVENT` | unsolicited | `0x8A` | 72-byte fault snapshot |
| — | `ERROR` | unknown request / pre-dispatch failure | `0x8F` | 32-byte error |

Status codes (header byte 6): `0 OK`, `1 UNKNOWN_CMD`, `2 BAD_LENGTH`,
`3 UNKNOWN_MODEL`, `4 BAD_PAYLOAD`, `5 NOT_LOADED`, `6 NOT_READY`, `7 CRC`,
`8 BUSY`, `9 FAULT`, `10 TIMEOUT`, `11 VERSION`, `12 INTERNAL`,
`13 BAD_PARAM`. Error responses carry 32 bytes: `u32 detail` + 28-byte
NUL-padded ASCII message.

`INIT`/`PARAMS` payload layout: `p0..p14` as 15 little-endian `uint16`, then
`tempo` as `uint16` (offset 30). `LOAD` selects a model; `INIT` may be issued
only after `LOAD`, and `PROCESS` requires a successful `INIT`. **`PARAMS` is a
live, state-preserving update** and does not initialize the model; use `RESET`
for a full state reset. The 32-byte layout is unchanged for M1.5 clients, but
the M1.5 PARAMS-first startup sequence is no longer valid.

`DIAG` exposes revision/IDCODE, clock plan readback (including VCO), VOS and
flash latency, MPU region count, stack high-water/free, asset count, loaded
model, parameter/control generations, state CRC-32, last init/process/update
DWT cycles, uptime, reset count, heap bytes (always 0), memory bases, build IDs,
`SCB_CCR`/cache-enabled, `CPACR`, the boot FPU/DWT results, watchdog state and
whether the active clock is the 400/480 MHz performance plan with a consistent
readback. `SELFTEST` groups: bit0 memory, bit1 FPU, bit2 clock, bit3 overlay,
bit4 cabinet, bit5 stack; `0` means all.

`SELFTEST` side effects: with no model selected, the overlay group loads the
first generated asset, initializes it, runs four synthetic blocks and unloads
it. With a model already selected, it keeps that selection; if the model is
loaded but not initialized it initializes it, and if it is initialized the four
blocks advance its state. It never replaces a selected model with another asset.
Run it before `LOAD` during qualification. `GET_PARAM` returns
`u16 model, u16 index, u16 max, u16 default, u32 flags, char name[28]`.


`PROCESS` response layout:

```text
u16 block_count; u16 reserved; u32 output_crc32;
repeat block_count times:
    u32 dwt_cycles;
    512 bytes of float32 interleaved stereo (64 frames)
```

The `output_crc32` is CRC-32 over the concatenated output samples. Each block
is a separate `process` call with `scalarCount = 128`.

`INFO` payload offsets (160 bytes):

| Offset | Type | Field |
|---:|---|---|
| 0 | u32 | `"INFO"` magic `0x4F464E49` |
| 4 | u16 | protocol version |
| 6 | u16 | firmware version |
| 8 | u32 | CRC-32 of build id + asset id |
| 12 | char[20] | build id, NUL padded |
| 32 | char[20] | asset/set id, NUL padded |
| 52 | u32 | effective CPU clock Hz |
| 56 | u32 | HCLK Hz |
| 60 | u32 | PCLK2 Hz |
| 64 | u32 | clock flags (bit0 fallback, 1 PLL, 2 overdrive, 3 readback, 4 LDO, 5 HSI, 6 rev-gated, 7 conservative, 8 HSE, 9 VOS-ok) |
| 68 | u32 | state base (`0x2001B400`) |
| 72 | u32 | state size (`0x1800`) |
| 76 | u32 | overlay base (`0x8000`) |
| 80 | u32 | overlay size (`0x8000`) |
| 84 | u16 | loaded model id, or `0xFFFF` |
| 86 | u16 | asset count |
| 88 | u32 | uptime ms |
| 92 | u32 | init call count |
| 96 | u32 | process call count |
| 100 | u32 | init min |
| 104 | u32 | init median |
| 108 | u32 | init p95 |
| 112 | u32 | init p99 |
| 116 | u32 | init max |
| 120 | u32 | process min |
| 124 | u32 | process median |
| 128 | u32 | process p95 |
| 132 | u32 | process p99 |
| 136 | u32 | process max |
| 140 | u32 | median cycles per 64-frame block ÷ 64 |
| 144 | u32 | fault valid |
| 148 | u32 | fault kind |
| 152 | u32 | reset count |
| 156 | u32 | status flags (bit0 DWT ok, bit1 UART ready, bit2 fault) |

`LOAD` reply offsets (64 bytes): `u16 model`, `u16 parameter_count`,
`u32 size`, `u32 crc32`, `u8 sha256[32]`, `u32 init`, `u32 process`,
`u32 patches`, `u32 descriptor_magic`, `u32 original_size`.

`GET_FAULT`/`FAULT_EVENT` payload (64 bytes, 16 × u32): `valid`, `kind`,
`pc`, `lr`, `sp`, `xpsr`, `cfsr`, `hfsr`, `mmfar`, `bfar`, `active_model`,
`phase`, `first`, `exc_return`, `fault_count`, `frame_pointer`.

### Timeouts, retry, resync

* The device parser resets a partial frame after 2 s without a byte.
* The host retries the **same sequence number** up to `--retries` times.
  The device caches the last response keyed by `(seq, type, request CRC)` and
  resends it without re-running `PROCESS`/`INIT`, so a lost response does not
  advance DSP state twice.
* On CRC failure, version/length mismatch, or garbage, both sides discard one
  byte and rescan for the magic; the host drains input before a retry.
* Maximum payload is 8192 bytes; `PROCESS` accepts 1–8 blocks per frame. A
  4 KiB request takes about 355 ms on the wire at 115200 8N1; the host default
  timeout is 15 s.

---

## 7. Fault handling

`HardFault`, `MemManage`, `BusFault` and `UsageFault` enter a common assembly
stub that captures the exception frame, switches to the dedicated 4 KiB fault
stack at `0x20000000`, and calls `fault_entry()`.

The first fault is snapshotted (later faults only increment `fault_count`):
PC, LR, SP, xPSR, CFSR, HFSR, MMFAR, BFAR, active model, phase, EXC_RETURN,
frame pointer, and `first = 1`. CFSR/HFSR are then cleared in the hardware
registers, keeping the snapshot.

The handler sends an unsolicited `FAULT_EVENT` frame and enters a restricted
service loop that accepts only `PING`, `INFO`, `GET_FAULT`, `RESET` and
`UNLOAD`. `RESET`/`UNLOAD` reply, wait for TX complete, and reboot via
`AIRCR.SYSRESETREQ`; there is no unsafe attempt to resume the interrupted
overlay. `GET_FAULT` returns the snapshot over the normal framed protocol.

The firmware never fabricates samples or cycle counts. If the DWT counter did
not run, `INFO.status_flags` bit0 is clear and host reports a warning.

---

## 8. Host validation tool

`dsp-lab/tools/validate_stm32.py`

* Uses the same deterministic sequence as
  `dsp-lab/runtime/differential.py` (`standard_sequence(..., continuous=False)`).
* Optionally executes the relocated payload through the lab Unicorn runtime
  (`Store` + `RelocatedOverlay` + `Instance`) to produce the reference bytes.
* Sends `LOAD`, `INIT`, `PROCESS` (chunks of ≤8 blocks), compares float32
  output bit-exactly, computes max abs error/rmse, and reports DWT cycles.
* `--self-test` requires no hardware and no optional packages. It tests CRC-32,
  frame encoding, corruption rejection, parser resync, protocol layout sizes,
  the block generator, and a PING loopback through the real client code.
* `pyserial` is optional and needed only with `--port`. `unicorn`/`dsp-lab`
  runtime is optional when a saved `--reference` file is used.

Examples:

```powershell
# Protocol/generator self-test, no hardware
python -B dsp-lab/tools/validate_stm32.py --self-test

# Offline reference (Unicorn), writes the reference JSON
python -B dsp-lab/tools/validate_stm32.py --amp 0 --blocks 8 `
  --reference dsp-lab/targets/stm32h743/build/reference_AMP_0.json

# Compare hardware against the reference
python -B dsp-lab/tools/validate_stm32.py --port COM5 --amp 0 --blocks 8 `
  --reference dsp-lab/targets/stm32h743/build/reference_AMP_0.json `
  --json dsp-lab/targets/stm32h743/build/validation_AMP_0.json
```

Offline mode prints `physical_execution: false` and never claims hardware
execution. A hardware report includes `physical_execution: true`, the device
`INFO`, the `LOAD` SHA-256, init cycles, per-block cycle stats, bit-exactness,
max abs error, and the final fault snapshot.

---

## 9. Expected host reference outputs

These are **host Unicorn reference values**, produced from the local relocated
payload and the deterministic 8-block sequence. They are not hardware results.
Full float32 reference bytes are written to the local, git-ignored JSON by
`--reference`.

| ID | Model | 8-block output SHA-256 |
|---:|---|---|
| 0 | Tweed Lux | `edf6d1b92f8909a039d06f3b9ae93bb48618658be4ec920b1b8564d39031dcec` |
| 2 | Black Twin | `15e6af4d2ee852036b512e11540beaba816eba3764995a07e0c6e6ed272dc960` |
| 25 | Marshell 800 | `b76c7699f016f24e052444d7b6484bb4608ffc48d221b88818f1b5370f212b90` |
| 36 | Eddie 51 | `72c573874cd190432decb74540ad24e21e43e08cdfb3ebf18a0af58347bb8ff7` |
| 47 | Alchemy Pre | `41ab558bf676c695ae89117fb819cab750673b4ab958319a1d17edd3391384cb` |
| 52 | Acoustic Preamp 1 | `bf9838544bb68db0131a983c5c5d51732adae165c8dd18516d751102abd08c9d` |

For AMP:0 (Tweed Lux, defaults `[33, 60, 50, 0...]`, tempo 500) the
reference block hashes are:

```text
block 0  076a27c79e5ace2a3d47f9dd2e83e4ff6ea8872b3c2218f66c92b89b55f36560
block 1  f66d7d7e9b4aeaec0a83211003343a06fbef306300bf32a12ea3141fe891156d
block 2  7f60efe76e136734e42e81abdc2d61d11d8ae71a8e7344946792d02e6325cde2
block 3  ae9037feb1df5e83f9aafbaebda6824028e61de677b4f4e0eb6f67a62e4d7d48
block 4  d036eda512fb43d7e1b8a412afc2600b18b7e6998ab2e88006cfb786ac191d4f
block 5  d4e3e615b127d4edac441c2cfa255e9f5e0e629c519c9452999c7c9675993a44
block 6  ecc312571404c7f1dc39dbc3587836d952f65d3ae0ed284d3531eb9e28dee18c
block 7  bd5ca22617d2e198398ccc0365abc0c22e6d186cdaf45e11100cfa515e2938c7
```

First eight float32 samples of block 2 are intentionally not reproduced in this
tracked document; the full reference bytes are written locally to the
git-ignored `build/reference_AMP_0.json` (`output_bytes_b64`) so the exact
float payload stays out of the repository. The block hashes above are the
exact comparison keys.

Block 0 is digital silence and has the same hash for every model:
`076a27c79e5ace2a3d47f9dd2e83e4ff6ea8872b3c2218f66c92b89b55f36560`.
The first non-silent block (impulse) differs per model; the full per-block
hashes are in the generated reference JSON.

The expected successful offline invocation is:

```text
reference AMP:0 blocks=8 digest=edf6d1b92f8909a039d06f3b9ae93bb48618658be4ec920b1b8564d39031dcec source=computed
offline reference mode: no hardware was contacted
```

A hardware run is expected to print `bit_exact=yes` and `max_abs_error=0.0`
for these vectors if the board and clock are as configured. That expectation
has **not** been verified on silicon here.

---

## 10. Flashing

The board is a WeAct MiniSTM32H743VIT6 with an ST-LINK/SWD header. Use one of
the following; all assume `build/firmware.hex` or `.bin` from the build.

STM32CubeProgrammer CLI:

```powershell
STM32_Programmer_CLI -c port=SWD -w dsp-lab/targets/stm32h743/build/firmware.hex -v -rst
# or, with an explicit base address:
STM32_Programmer_CLI -c port=SWD -w dsp-lab/targets/stm32h743/build/firmware.bin 0x08000000 -v -rst
```

STM32 ST-LINK Utility: open `firmware.hex`, target → program & verify, reset.

OpenOCD (if installed with an ST-LINK config):

```powershell
openocd -f interface/stlink.cfg -f target/stm32h7x.cfg `
  -c "program dsp-lab/targets/stm32h743/build/firmware.elf verify reset exit"
```

After reset, the firmware starts silently and waits for a valid frame. Open the
host serial port at 115200 8N1 and send `PING` first, then `INFO`, `LOAD`,
`INIT`, and `PROCESS`. Do not expect debug text on the UART outside the framed
protocol; unsolicited output is limited to `FAULT_EVENT`.

---

## 11. Known limitations

* **No physical execution**: nothing here was flashed or measured on hardware.
  All reference outputs and cycle claims are host-side or nominal.
* No ADC, DAC, SAI, USB, audio codec, DMA, or real-time audio clock. `PROCESS`
  uses a caller-supplied 512-byte interleaved float32 block.
* Only the six priority AMP models with local manifests/payloads are in the
  allow-list. `--models all` still means "all locally available manifests".
* `PROCESS` accepts at most 8 blocks (4 KiB) per request; the protocol maximum
  payload is 8 KiB.
* Clock fallback is 64 MHz HSI; the default is HSE 400 MHz. The 480 MHz path
  is opt-in (`-DAMP_CLOCK_ALLOW_480=ON`) and requires the internal LDO plus a
  revision-V (or newer 0x2xxx) part with VOS0/overdrive; revision Y and unknown
  IDCODEs get the 400 MHz VOS1 plan. No clock was measured on silicon. The
  reported effective clock is derived from registers, not measured.
* The fault service is a one-way diagnostic/reboot path. It cannot resume the
  interrupted DSP call.
* The overlay window is ITCM and non-cacheable. If a future strategy moves the
  payload to cacheable AXI SRAM, the provided clean/invalidate helpers must be
  used around the copy and before execution.
* `PARAMS` is now a live, state-preserving update (double-buffered snapshot).
  It is not a click-free guarantee: the overlay decides how a knob maps to its
  internal coefficients, and the continuity suite measures the resulting step.
  `RESET` is the explicit full-state reset.
* The recovered ABI is 44.1 kHz and processes 64 frames per call; 32/128/256
  frame blocks require aggregation or an ABI change.
* Physical execution has not been performed. `PARAMS` state-CRC preservation,
  DWT cycles and clock frequencies are host/compilation evidence only.
* The `-nostdlib` image provides its own `memcpy`/`memset`/AEABI helpers; it
  does not link newlib.




