# M1.6/M1.6.1 — Qualificação de hardware (STM32H743VIT6 WeAct)

> **M1.6.1:** este documento foi mantido como referência de qualificação. O
> procedimento operacional completo, incluindo DFU e Windows, está em
> [M161_FIRST_POWER_ON](M161_FIRST_POWER_ON.md). O clock padrão passou a ser
> HSE 400 MHz; 480 MHz é opt-in. Os critérios de PASS e o CRC abaixo foram
> atualizados.

## 1. Status

| Gate | Status |
|---|---|
| Compilação ARM reproduzível | **VERIFICADO** |
| Mapa de linker e self-tests de host | **VERIFICADO** |
| Execução física | **NÃO REALIZADA** |
| Clocks medidos no silício | **NÃO REALIZADOS** |

**Status do milestone: `HARDWARE_READY`.** Não é `HARDWARE_VERIFIED`. Nenhum
ST-Link/STM32H743 estava conectado nesta sessão; as portas seriais presentes
eram Bluetooth e um ESP32-S3 (VID `303A`), não a placa alvo.

## 2. Material

- WeActStudio MiniSTM32H7xx core board, STM32H743VIT6 (2 MiB flash, 1 MiB RAM,
  8 MiB QSPI flash, 8 MiB SPI flash, sem SDRAM). Referência oficial:
  [WeActStudio/MiniSTM32H7xx](https://github.com/WeActStudio/MiniSTM32H7xx).
  O `stm32h7xx_hal_conf.h` do repositório define `HSE_VALUE=25000000` (cristal
  de 25 MHz); a M1.6.1 usa esse HSE como fonte padrão, com HSI apenas como
  fallback de diagnóstico.
- ST-LINK V2/V3 ou o ST-LINK embutido na placa, conforme a revisão.
- Adaptador USB-serial 3,3 V em PA9 (TX) / PA10 (RX) / GND, 115200 8N1.
- **Não** conectar adaptador 5 V sem level shifting.

## 3. Build para qualificação sem assets proprietários

```powershell
$target = (Resolve-Path dsp-lab/targets/stm32h743).Path
cmake -S $target -B "$target/build-test" -G Ninja `
  "-DCMAKE_TOOLCHAIN_FILE=$target/toolchain/arm-none-eabi.cmake" `
  -DAMP_ASSET_PROFILE=test
cmake --build "$target/build-test"
python -B dsp-lab/targets/stm32h743/tools/check_map.py `
  --elf "$target/build-test/firmware.elf" --map "$target/build-test/firmware.map"
```

Esse firmware contém apenas o overlay sintético `0xFF00`, que exercita loader,
`init`, `process`, estado DTCM, FPU, clocks, memória, pilha, DWT e cabinet
portátil. Ele **não** contém dados da Hotone.

Para os modelos reais, use `-DAMP_ASSET_PROFILE=priority` (6) ou `complete`
(55), com os payloads gerados localmente.

## 4. Gravação

```powershell
STM32_Programmer_CLI -c port=SWD -w dsp-lab/targets/stm32h743/build-test/firmware.hex -v -rst
# ou
STM32_Programmer_CLI -c port=SWD -w dsp-lab/targets/stm32h743/build-test/firmware.bin 0x08000000 -v -rst
```

DFU (BOOT0 + RESET, depois `dfu-util -l` e
`dfu-util -d 0483:df11 -a 0 -s 0x08000000:leave -D .../firmware.bin`) está
detalhado em [M161_FIRST_POWER_ON](M161_FIRST_POWER_ON.md) §2.

## 5. Procedimento de qualificação

### 5.1 Diagnóstico inicial

```powershell
python -B dsp-lab/tools/validate_stm32.py --port COM5 `
  --synthetic-json dsp-lab/targets/stm32h743/build-test/generated/synthetic_overlay.json `
  --blocks 8 --device-selftest `
  --json dsp-lab/targets/stm32h743/build-test/qualification_synthetic.json
```

O cliente executa, em ordem:

1. `PING` (uptime, versão do protocolo);
2. `INFO` (build, assets, clocks nominais, flags);
3. `DIAG` (revisão, PLL, VCO, VOS, latência, pilha, memória, gerações, CRC do
   estado);
4. `SELFTEST` opcional (memória, FPU, clock, pilha, overlay, cabinet, DWT);
5. `LOAD` do modelo (`0xFF00` no perfil de teste);
6. `INIT` e `PROCESS` de 8 blocos, comparação bit a bit com a referência Unicorn;
7. `PARAMS` live e novo `DIAG`: o `state_crc32` deve ser **idêntico** e a
   `param_generation` deve avançar em 1;
8. `SET_CONTROL`, `RESET`, `GET_FAULT`, `UNLOAD`.

Critérios de PASS (M1.6.1):

- `bit_exact=yes`, `max_abs_error=0.0`, `completed=true`;
- `fallback_reason=0`, `performance_clock=1`, `clock_readback_ok=1`;
- `pll_vco_hz` em 192–836 MHz e plano coerente com 400/480 MHz;
- `boot_failures=0`, `dwt_ok=1` e `dwt_ok_confirm=1`;
- `param_state_preserved=yes`, `param_generation_advanced=yes`;
- `SELFTEST.failures=0` (sempre executado no run de hardware);
- `stack_ok=1`, nenhuma `FAULT_EVENT` e `fault.valid=0`.

Para o perfil `test`, o `SELFTEST` executa o overlay sintético com os quatro
blocos determinísticos e deve reportar CRC-32 `0xD5DCFBCB` (convenção
CRC-32/ISO-HDLC; confirmado no host por
`test_m16.SyntheticOverlayTests.test_selftest_crc_matches_firmware_expectation`
e pelo teste C `crc32_test`). O valor antigo `0x24344155` estava errado. O
`SELFTEST` mantém a seleção do modelo; ver README §6.

### 5.2 Modelos reais

```powershell
# gerar referência Unicorn para AMP:0 (offline)
python -B dsp-lab/tools/validate_stm32.py --amp 0 --blocks 8 `
  --reference dsp-lab/targets/stm32h743/build-test/reference_AMP_0.json

# comparar no hardware
python -B dsp-lab/tools/validate_stm32.py --port COM5 --amp 0 --blocks 8 `
  --reference dsp-lab/targets/stm32h743/build-test/reference_AMP_0.json `
  --json dsp-lab/targets/stm32h743/build-test/validation_AMP_0.json
```

Repetir para os 6 prioritários e, no perfil `complete`, para os 55.

### 5.3 Interpretação do `DIAG`

| Campo | Padrão 400 MHz (todas as revisões) | 480 MHz opt-in (revisão V) |
|---|---|---|
| `rev_id` | `0x1003`/`0x2003`/outra | `0x2003` (ou 0x2xxx) |
| `dev_id` | `0x450` | `0x450` |
| `sysclk_hz` | 400.000.000 | 480.000.000 |
| `hclk_hz` | 200.000.000 | 240.000.000 |
| `pll_m/n/p` | 5 / 160 / 2 | 5 / 96 / 1 |
| `pll_vco_hz` | 800.000.000 | 480.000.000 |
| `flash_latency` | 3 | 4 |
| `vos_actual` | 0b10 (VOS1) | 0b11 (VOS0) |
| `overdrive` | 0 | 1 |
| `clock_flags` | HSE+PLL+readback+LDO | HSE+PLL+OD+readback+LDO |

Valores fora da faixa de VCO 192–836 MHz, `fallback_reason != 0`,
`clock_readback_ok=0` ou `boot_failures != 0` reprovam a qualificação de clock.
O perfil de 480 MHz exige `-DAMP_CLOCK_ALLOW_480=ON`; em revisão Y/desconhecida
o firmware cai para 400 MHz e marca `rev_gated`.

### 5.4 Recuperação de falhas

O handler captura PC, LR, SP, xPSR, CFSR, HFSR, MMFAR, BFAR, modelo, fase,
`EXC_RETURN`, frame pointer e contagem. Ele envia `FAULT_EVENT` e entra em um
loop restrito (`PING`, `INFO`, `GET_FAULT`, `RESET`, `UNLOAD`). `GET_FAULT`
devolve o snapshot; `RESET`/`UNLOAD` reiniciam via `AIRCR.SYSRESETREQ`.

Se o firmware for compilado com `-DAMP_ENABLE_IWDG=ON`, o watchdog é habilitado
com ~32 s e atualizado no loop principal (nunca no handler de falha). O padrão é
desligado para não mascarar uma sessão de debug.

## 6. O que ainda não pode ser declarado

- Frequência real, jitter, wait states e tensão no silício.
- Execução dos 55 overlays no hardware.
- Áudio contínuo em um codec/SAI, latência, DMA, USB.
- Estabilidade térmica e de longo prazo.
- Compatibilidade do estado DTCM com caches/MPU em todas as revisões.

Somente após executar este procedimento e anexar os JSONs gerados o milestone
poderá ser promovido a `HARDWARE_VERIFIED`.
