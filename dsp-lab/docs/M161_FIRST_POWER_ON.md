# M1.6.1 — Primeira execução física (Windows)

Este procedimento começa pelo perfil **`test`**, que não usa nenhum asset da
Hotone. Execute as fases em ordem; não pule para a Fase C antes de A e B
passarem.

## 0. Material

- Placa **WeAct Mini STM32H743VIT6** (a mesma do Laika-Daisy).
- Cabo USB de dados (o mesmo conector serve para DFU e para o UART? **não**:
  o UART é em PA9/PA10; use um adaptador USB-serial 3,3 V).
- Adaptador USB-serial 3,3 V (CP2102/FT232/CH340 desde que 3,3 V).
- Opcional: ST-LINK/SWD para recuperação.
- Windows com:
  - Python 3.10+;
  - CMake ≥ 3.20 e Ninja;
  - `arm-none-eabi-gcc` 10.3.1 no PATH;
  - `dfu-util` 0.11+ no PATH;
  - `python -m pip install pyserial`.

Confira:

```powershell
python --version
cmake --version
ninja --version
arm-none-eabi-gcc --version
dfu-util --version
python -c "import serial; print(serial.__version__)"
```

## 1. Compilar o firmware de teste

No diretório do repositório:

```powershell
cmake -S dsp-lab/targets/stm32h743 -B dsp-lab/targets/stm32h743/build-test -G Ninja `
  "-DCMAKE_TOOLCHAIN_FILE=$PWD/dsp-lab/targets/stm32h743/toolchain/arm-none-eabi.cmake" `
  -DAMP_ASSET_PROFILE=test
cmake --build dsp-lab/targets/stm32h743/build-test
```

Saídas esperadas:

```text
dsp-lab/targets/stm32h743/build-test/firmware.bin
dsp-lab/targets/stm32h743/build-test/firmware.hex
dsp-lab/targets/stm32h743/build-test/firmware.map
dsp-lab/targets/stm32h743/build-test/generated/synthetic_overlay.json
```

O build deve terminar com `check_map: PASS` e mostrar
`.amp_state 0x2001b400 + 0x1800`, `.overlay_window 0x00008000 + 0x8000` e
`.stack 0x2001e000 + 0x2000`. Se o mapa falhar, **não grave**.

## 2. Gravar por DFU (USB)

1. Desconecte a alimentação da placa.
2. Segure **BOOT0**.
3. Pressione e solte **RESET**.
4. Solte **BOOT0**. A placa deve enumerar como DFU.
5. Confirme:

```powershell
dfu-util -l
```

Deve aparecer `[0483:df11]` com `Internal Flash`.

6. Grave:

```powershell
dfu-util -d 0483:df11 -a 0 -s 0x08000000:leave `
  -D dsp-lab/targets/stm32h743/build-test/firmware.bin
```

7. A placa reinicia sozinha. O LED PE3 deve acender durante o boot e apagar
   depois do self-test. Se ele piscar um padrão, anote a quantidade de pulsos
   (1=HardFault, 2=MemManage, 3=BusFault, 4=UsageFault, 5=default).

Alternativa SWD (se o DFU não funcionar):

```powershell
STM32_Programmer_CLI -c port=SWD -w dsp-lab/targets/stm32h743/build-test/firmware.hex -v -rst
```

## 3. Ligar o UART

| Placa | Adaptador |
|---|---|
| PA9 (USART1_TX) | RXD |
| PA10 (USART1_RX) | TXD |
| GND | GND |

**Não** conecte 5 V do adaptador. Alimente a placa pelo USB. O UART é
**115200 8N1**, sem flow control.

Descubra a porta:

```powershell
python -m serial.tools.list_ports
```

## 4. Fase A — hardware básico

Com a porta `COM5` (troque pela sua):

```powershell
python -B dsp-lab/tools/validate_stm32.py --port COM5 --amp 65280 --blocks 4 `
  --synthetic-json dsp-lab/targets/stm32h743/build-test/generated/synthetic_overlay.json `
  --json dsp-lab/build/phase_a.json
```

O comando acima usa o modelo sintético `0xFF00`. Ele executa PING, INFO, DIAG,
SELFTEST, LOAD, INIT, PROCESS, PARAMS, SET_CONTROL, GET_PARAM, RESET e UNLOAD.
O `--amp 65280` é redundante com o JSON, mas deixa o log explícito.

Confirme no `phase_a.json`/saída:

- `INFO`: `sysclk_hz = 400000000`, `hclk_hz = 200000000`.
- `DIAG`:
  - `rev_id` diferente de `0` e `0xFFFFFFFF`;
  - `sysclk_hz = 400000000`, `hclk_hz = 200000000`;
  - `pll_m=5`, `pll_n=160`, `pll_p=2`, `pll_q=4`, `pll_r=2`;
  - `pll_vco_hz = 800000000` (192–836 MHz);
  - `flash_latency = 3`, `flash_wrhighfreq = 2`;
  - `vos_actual = 2` (VOS1) e `overdrive = 0`;
  - `fallback_reason = 0`, `clock_readback_ok = 1`,
    `performance_clock = 1`;
  - `dwt_ok = 1` e `dwt_ok_confirm = 1`;
  - `stack_ok = 1`, `mpu_regions >= 7`;
  - `fpu_ok = 1`, `cache_enabled = 1`.
- `device_selftest.failures = 0`.
- `fault.valid = 0`.

Se `fallback_reason != 0`, pare e registre o motivo; não trate como
qualificação de desempenho.

### Fase A — checagem manual opcional

Abra um terminal serial em 115200 8N1 e envie o frame PING pelo script. O LED
deve apagar após o self-test. O `DIAG` acima já é a evidência.

## 5. Fase B — DSP sintético

Repita a Fase A com 8 blocos:

```powershell
python -B dsp-lab/tools/validate_stm32.py --port COM5 --amp 65280 --blocks 8 `
  --synthetic-json dsp-lab/targets/stm32h743/build-test/generated/synthetic_overlay.json `
  --json dsp-lab/build/phase_b.json
```

Confirme:

- `completed = true`, `blocks_completed = 8`;
- `comparison.bit_exact = true` e `max_abs_error = 0`;
- `param_state_preserved = true` e `param_generation_advanced = true`;
- `device_selftest.passed = true`;
- `qualification = HARDWARE_VERIFIED` (somente se tudo acima passou);
- CRC do SELFTEST: o firmware reporta `0xD5DCFBCB` para as 4 saídas do
  fixture; o host compara o mesmo valor.

Se `qualification != HARDWARE_VERIFIED`, o JSON contém `checks:` com
`clock/selftest/dwt/comm/complete/output/params/fault_free/stack`. Corrija
antes de prosseguir.

### Repetir o reset e o ciclo

```powershell
python -B dsp-lab/tools/validate_stm32.py --port COM5 --amp 65280 --blocks 8 `
  --synthetic-json dsp-lab/targets/stm32h743/build-test/generated/synthetic_overlay.json `
  --json dsp-lab/build/phase_b_reset.json
```

O `state_crc32` antes/depois de `PARAMS` deve ser igual; após `RESET`, o
próximo `INIT` deve funcionar sem `LOAD` novo (o modelo continua carregado).

## 6. Fase C — primeiro amplificador (Tweed Lux)

Só depois de A e B aprovados.

1. Gere o payload e o manifesto local do AMP:0 (o `priority` já contém 0):

```powershell
python -B dsp-lab/tools/relocate_overlay.py --group AMP --id 0 --strategy itcm --analyze
```

2. Compile o perfil `priority`:

```powershell
cmake -S dsp-lab/targets/stm32h743 -B dsp-lab/targets/stm32h743/build -G Ninja `
  "-DCMAKE_TOOLCHAIN_FILE=$PWD/dsp-lab/targets/stm32h743/toolchain/arm-none-eabi.cmake" `
  -DAMP_ASSET_PROFILE=priority
cmake --build dsp-lab/targets/stm32h743/build
```

3. Grave `build/firmware.bin` pelo mesmo DFU (passo 2), **substituindo** o
   `build-test`.

4. Gere a referência Unicorn e rode o hardware:

```powershell
python -B dsp-lab/tools/validate_stm32.py --amp 0 --blocks 8 `
  --reference dsp-lab/build/reference_AMP_0.json
python -B dsp-lab/tools/validate_stm32.py --port COM5 --amp 0 --blocks 8 `
  --reference dsp-lab/build/reference_AMP_0.json `
  --json dsp-lab/build/phase_c_amp0.json
```

A Fase C só é aprovada com `bit_exact=true`, `completed=true`, `fault.valid=0`,
`param_state_preserved=true`, `device_selftest.passed=true` e
`fallback_reason=0`.

## 7. Fase D — modelos prioritários

Repita a Fase C para, nesta ordem:

1. AMP:0 Tweed Lux;
2. AMP:2 Black Twin;
3. AMP:25 Marshell 800;
4. AMP:36 Eddie 51;
5. AMP:47 Alchemy Pre;
6. AMP:52 Acoustic Preamp 1;
7. AMP:4 Jazz Clean (maior custo; por último).

Use `--amp <id>` e um `--reference` por modelo. O `priority` contém 0,2,25,36,
47,52; o AMP:4 exige gerar o payload local e recompilar em perfil `local`:

```powershell
python -B dsp-lab/tools/relocate_overlay.py --group AMP --id 4 --strategy itcm --analyze
cmake -S dsp-lab/targets/stm32h743 -B dsp-lab/targets/stm32h743/build-local -G Ninja `
  "-DCMAKE_TOOLCHAIN_FILE=$PWD/dsp-lab/targets/stm32h743/toolchain/arm-none-eabi.cmake" `
  -DAMP_ASSET_PROFILE=local -DAMP_ASSET_MODELS=0,2,25,36,47,52,4
cmake --build dsp-lab/targets/stm32h743/build-local
```

## 8. Watchdog e 480 MHz (opcionais, depois da Fase B)

Compile e grave somente para diagnóstico:

```powershell
cmake -S dsp-lab/targets/stm32h743 -B dsp-lab/targets/stm32h743/build-480-wdg -G Ninja `
  "-DCMAKE_TOOLCHAIN_FILE=$PWD/dsp-lab/targets/stm32h743/toolchain/arm-none-eabi.cmake" `
  -DAMP_ASSET_PROFILE=test -DAMP_CLOCK_ALLOW_480=ON -DAMP_ENABLE_IWDG=ON
cmake --build dsp-lab/targets/stm32h743/build-480-wdg
```

- O watchdog deve reiniciar a placa se o loop principal travar.
- O perfil de 480 MHz só é aceito em revisão `0x2xxx`; em revisão Y o firmware
  cai para 400 MHz e marca `rev_gated`.
- Não use o resultado de 480 MHz para qualificar nada antes de o plano de
  400 MHz estar estável.

## 9. Diagnóstico de falhas

| Sintoma | Verificação |
|---|---|
| LED pisca N vezes e para | `GET_FAULT` via script; N indica o tipo. O fault handler tenta subir o UART. |
| `DeviceTimeout` no PING | TX/RX invertidos, baud, GND, ou firmware não está rodando. |
| `DIAG.fallback_reason != 0` | HSE não iniciou, PLL não travou, VOS/FLASH/readback falhou. Não qualifique. |
| `stack_ok = 0` | stack esgotada ou instrumentação não pintada; reduza o teste e reporte. |
| DFU não enumera | BOOT0/RESET, cabo, driver; use SWD como recuperação. |
| `HARDWARE_VERIFIED` não aparece | `checks:` mostra qual gate falhou; o host imprime `FAIL`. |

## 10. Registro

Guarde, por execução:

- commit e `AMP_BUILD_ID` (aparece em `INFO`/`DIAG`);
- `phase_a.json`, `phase_b.json`, `phase_c_amp0.json`, `phase_d_*.json`;
- tipo de placa/adaptação, tensão, temperatura ambiente;
- `DIAG` completo e qualquer padrão de LED;
- resultado `HARDWARE_VERIFIED` **somente** se o host o emitir.

Este documento não declara a Fase C/D aprovadas; elas dependem do resultado
físico do proprietário.
