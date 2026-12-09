# Ampero DSP Lab — M1.6.1

Laboratório experimental local e não comercial. A M1.6.1 conclui as correções
de revisão da M1.6 e prepara a primeira execução física no STM32H743. Nenhum
hardware STM32H743 foi executado nesta milestone; o status é
**SOFTWARE_QUALIFIED / HARDWARE_READY**, não `HARDWARE_VERIFIED`.

Resumo verificável da M1.6.1:

- clock do H743 com **HSE 25 MHz/400 MHz** por padrão, 480 MHz opt-in e
  revision-gated; `RCC_PLL1DIVR` codificado/decodificado com −1, `SWS`
  corrigido e VOS1 confirmado contra RM0433/CMSIS/HAL;
- protocolo serial com tabela explícita de requisição/resposta e fluxo
  completo validado sem hardware;
- fixture sintético de **220 B** (múltiplo de 4), contrato do loader testado;
- CRC-32/ISO-HDLC unificado; valor do firmware **`0xD5DCFBCB`** confirmado;
- continuidade prioritária **6/6** no gate corrigido (55/55 diferencial
  histórico preservado nos relatórios M1.6);
- builds `test`, `priority` e `480+IWDG` com `check_map` PASS.

[Relatório M1.6.1](docs/M161_FINAL_REPORT.md) ·
[Revisões](docs/M161_REVIEW_RESOLUTION.md) ·
[Laika-Daisy](docs/M161_LAIKA_BOARD_REUSE.md) ·
[Primeira execução](docs/M161_FIRST_POWER_ON.md) ·
[Relatório M1.6 (histórico)](docs/M16_FINAL_REPORT.md) ·
[Auditoria de base](docs/M16_BASELINE_AUDIT.md)

## Instalação

Python 3.12+ (testado em 3.14 no Windows) e, para CAB/firmware, `gcc` e
`arm-none-eabi-gcc` + CMake/Ninja. Instale as dependências antes de desconectar
da rede.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r dsp-lab/requirements.txt
.\.venv\Scripts\python.exe dsp-lab/tools/render.py --list-amps
```

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -r dsp-lab/requirements.txt
```

O guard nativo é opcional e acelera os testes. Em Linux:
`export AMPERO_LAB_NATIVE_GUARD=1`. Em Windows, o mesmo comando compila um DLL
local em `dsp-lab/build/native_guard/` com `gcc`.

## Relocação e validação

```sh
python -B dsp-lab/tools/analyze_relocation.py --group AMP --id 0 --dynamic \
  --out dsp-lab/reports/relocation/manifests/AMP_0.json
python -B dsp-lab/tools/relocate_overlay.py --group AMP --id 0 --strategy itcm \
  --manifest dsp-lab/reports/relocation/manifests/AMP_0.json
python -B dsp-lab/tools/validate_relocation.py --models priority --blocks 24 \
  --long 256 --extended --json dsp-lab/reports/m16_priority_full.json
python -B dsp-lab/tools/validate_relocation.py --models all --blocks 16 \
  --json dsp-lab/reports/m16_amp_matrix.json
python -B dsp-lab/tools/validate_m16.py --models all --mode all \
  --json dsp-lab/reports/m16_validation.json
```

O `validate_m16.py` separa equivalência de referência (bit a bit) de
continuidade musical (métricas). Ele roda 55 modelos, silêncio, impulsos, senos,
multitons, sweep, transientes, amplitudes, atualizações repetidas, bypass e
reset. `indirect_targets_equal` foi corrigido: antes o delta de base era
subtraído de alvos absolutos (`RETURN`/buffers), gerando falsos negativos.

Para regenerar os 55 payloads locais:

```powershell
0..54 | ForEach-Object {
  python -B dsp-lab/tools/relocate_overlay.py --group AMP --id $_ --strategy itcm `
    --manifest "dsp-lab/reports/relocation/manifests/AMP_$_.json"
}
```

## Parâmetros em tempo real

- `PARAMS` é **live update**: publica um snapshot duplo e **não** reinicializa o
  modelo. `RESET` é o reset completo explícito.
- `SET_CONTROL` ajusta enable/bypass/tempo sem tocar no estado.
- `DIAG` traz revisão, PLL/VCO/VOS, pilha, memória, gerações e CRC do estado.
- `SELFTEST` roda memória, FPU, clock, pilha, overlay, cabinet e DWT no alvo.
- `GET_PARAM` devolve nome, máximo e default de cada parâmetro.

```powershell
python -B -m unittest dsp-lab.tests.test_native_units -v
python -B dsp-lab/tools/validate_m16.py --models priority --mode continuity --quick
python -B dsp-lab/tools/render_continuity.py --models priority
```

Os WAVs de escuta ficam em `dsp-lab/build/continuity/` (git-ignored). Eles usam
sinais gerados; não são prova de transparência perceptual.
[Runtime](docs/M16_RUNTIME_HARDENING.md) ·
[Continuidade](docs/M16_PARAMETER_CONTINUITY.md).

## Gabinete (CAB)

```sh
python -B dsp-lab/tools/cab_build.py
python -B -m unittest dsp-lab.tests.test_cab -v
python -B dsp-lab/tools/cab_fir_bench.py
python -B dsp-lab/tools/render_continuity.py --models priority
```

O backend `--cab-backend original` usa uma cópia host corrigida do algoritmo
original; `--cab-backend portable` usa a alternativa independente. Nenhum dos
dois é apresentado como reprodução comprovada do gabinete comercial. A M1.6
adiciona testes de histórico FIR entre blocos, continuidade na fronteira e um
benchmark FIR direto × convolução particionada; o default não foi trocado.
[Validação do CAB](docs/M16_CAB_VALIDATION.md) ·
[Correção M1.5](docs/M015_CAB_CORRECTION.md).

## Firmware STM32H743

```powershell
$target = (Resolve-Path dsp-lab/targets/stm32h743).Path
python -B dsp-lab/tools/prepare_firmware_assets.py --models priority --profile priority
cmake -S $target -B "$target/build" -G Ninja `
  "-DCMAKE_TOOLCHAIN_FILE=$target/toolchain/arm-none-eabi.cmake"
cmake --build "$target/build"
python -B dsp-lab/tools/validate_stm32.py --self-test
```

Perfis de assets: `complete` (55), `priority` (6, padrão), `local`, `dev`
(allow-list vazia explícita) e `test` (fixture sintético, sem dados
proprietários):

```powershell
cmake -S $target -B "$target/build-test" -G Ninja `
  "-DCMAKE_TOOLCHAIN_FILE=$target/toolchain/arm-none-eabi.cmake" `
  -DAMP_ASSET_PROFILE=test
cmake --build "$target/build-test"
```

A placa alvo é a WeActStudio MiniSTM32H7xx (STM32H743VIT6, 2 MiB flash, 1 MiB
RAM, 8 MiB QSPI flash, 8 MiB SPI flash, sem SDRAM; HSE de 25 MHz no
`stm32h7xx_hal_conf.h` oficial). O firmware usa HSI 64 MHz e PLL1 com VCO de
480/400 MHz; o HSE não é habilitado nesta milestone.
[Clock](docs/M16_CLOCK_CONFIGURATION.md) ·
[Mapa de memória](docs/M16_MEMORY_MAP.md) ·
[Assets](docs/M16_ASSET_REPRODUCIBILITY.md) ·
[Qualificação de hardware](docs/M16_HARDWARE_QUALIFICATION.md).

## Testes

```sh
AMPERO_LAB_NATIVE_GUARD=1 python -B -m unittest discover -s dsp-lab/tests -v
python -B -m unittest discover -s Tools/tests -v
```

A suíte inclui os testes M0/M1/M1.5, os novos testes de clock/param bank
(compilados no host), assets/perfis, continuidade, long path do AMP:4, fixture
sintético e mapeamento do linker (este último com
`AMPERO_LAB_TEST_FIRMWARE=1`). O workflow separa job rápido, estendido e
firmware; nenhum artifact com payload é publicado.

## Documentos

- [Auditoria de base M1.6](docs/M16_BASELINE_AUDIT.md)
- [Runtime e controle em tempo real](docs/M16_RUNTIME_HARDENING.md)
- [Clock do STM32H743](docs/M16_CLOCK_CONFIGURATION.md)
- [Continuidade musical](docs/M16_PARAMETER_CONTINUITY.md)
- [Validação do CAB](docs/M16_CAB_VALIDATION.md)
- [Benchmarks](docs/M16_BENCHMARKS.md)
- [Mapa de memória](docs/M16_MEMORY_MAP.md)
- [Assets e reprodutibilidade](docs/M16_ASSET_REPRODUCIBILITY.md)
- [Qualificação de hardware](docs/M16_HARDWARE_QUALIFICATION.md)
- [Orçamento da cadeia futura](docs/M16_DSP_RESOURCE_BUDGET.md)
- [Sumário machine-readable](reports/m16_summary.json)
- [Relatório final M1.6](docs/M16_FINAL_REPORT.md) e [roadmap](docs/ROADMAP.md)

## Referência M0/M1/M1.5

A auditoria usa o upstream Hotone na revisão
`8c5de8a7c950a4073cf9920bac74971353f2c95c`. O firmware, os projetos Keil e os
pacotes do checkout permanecem intactos. A M0 documentou o pacote, a ABI e a
PoC Unicorn; a M1 documentou o runtime, a renderização e o bloqueio do CAB; a
M1.5 documentou a relocação dos 55 overlays e o primeiro firmware.
[Relatório M1](docs/M01_FINAL_REPORT.md) ·
[Relatório M1.5](docs/M015_FINAL_REPORT.md).

- [Auditoria](docs/M00_REPOSITORY_AUDIT.md), [arquitetura](docs/M00_DSP_ARCHITECTURE.md),
  [formato](docs/M00_BINARY_FORMAT.md), [ABI](docs/M00_ALGORITHM_ABI.md),
  [viabilidade](docs/M00_EMULATION_FEASIBILITY.md), [licença](docs/M00_LICENSE_ANALYSIS.md)
- [Catálogo](catalog/algorithms.md) · [JSON](catalog/algorithms.json)
- [Runtime M1](docs/M01_RUNTIME_ARCHITECTURE.md), [memória](docs/M01_MEMORY_SAFETY.md),
  [renderizador](docs/M01_OFFLINE_RENDERER.md), [parâmetros](docs/M01_PARAMETER_MAPPING.md),
  [benchmark](docs/M01_BENCHMARK.md), [CAB M1](docs/M01_CAB_INTEGRATION.md)
- [Relocação M1.5](docs/M015_RELOCATION_ANALYSIS.md),
  [motor](docs/M015_RELOCATION_ENGINE.md), [validação](docs/M015_RELOCATION_VALIDATION.md),
  [matriz](docs/M015_AMP_COMPATIBILITY_MATRIX.md),
  [STM32H743](docs/M015_STM32H743_MEMORY_MAP.md), [ABI](docs/M015_STM32H743_NATIVE_ABI.md),
  [SDRAM](docs/M015_SDRAM_DEPENDENCY.md), [CAB](docs/M015_CAB_CORRECTION.md),
  [benchmark](docs/M015_EMBEDDED_BENCHMARK.md), [hardware](docs/M015_HARDWARE_VALIDATION.md)

## Licença e proveniência

O laboratório lê o checkout original e não redistribui firmware, IRs ou
payloads. A licença Source Available Non-Commercial da Hotone permanece em
análise; dúvidas de autorização devem ser documentadas, não presumidas. Uso
pessoal e não comercial, conforme o escopo do projeto.
