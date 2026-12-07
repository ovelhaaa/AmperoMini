# M1.6 — Qualificação de hardware (STM32H743VIT6 WeAct)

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
  de 25 MHz); o firmware usa HSI e não depende do HSE.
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

Alternativas: STM32 ST-LINK Utility ou OpenOCD.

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

Critérios de PASS:

- `bit_exact=yes` e `max_abs_error=0.0` para o vetor determinístico;
- `boot_failures=0`;
- `param_state_preserved=yes`, `param_generation_advanced=yes`;
- `SELFTEST.failures=0` (quando solicitado);
- nenhuma `FAULT_EVENT` e `fault.valid=0`.

Para o perfil `test`, o `SELFTEST` executa o overlay sintético com os quatro
blocos determinísticos e deve reportar `detail[15] = 0x24344155` (CRC-32 dos
quatro blocos; confirmado no host por
`test_m16.SyntheticOverlayTests.test_selftest_crc_matches_firmware_expectation`).
O `SELFTEST` carrega o fixture, mede e descarrega; o `LOAD` seguinte é
independente.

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

| Campo | Esperado (rev V) | Esperado (rev Y) |
|---|---|---|
| `rev_id` | `0x2003` | `0x1003` |
| `dev_id` | `0x450` | `0x450` |
| `sysclk_hz` | 480.000.000 | 400.000.000 |
| `hclk_hz` | 240.000.000 | 200.000.000 |
| `pll_vco_hz` | 480.000.000 | 400.000.000 |
| `flash_latency` | 4 | 3 |
| `vos_actual` | 0b11 (VOS0) | 0b10 (VOS1) |
| `overdrive` | 1 | 0 |
| `clock_flags` | PLL+OD+readback+LDO | PLL+readback+conservative |

Valores fora da faixa de VCO 192–836 MHz, `fallback_reason != 0`, ou
`boot_failures != 0` reprovam a qualificação de clock.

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
