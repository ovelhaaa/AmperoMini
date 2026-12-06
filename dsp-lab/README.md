# Ampero DSP Lab — M1.5

Laboratório experimental local e não comercial. A M1.5 reloca os overlays AMP
originais para uma base compatível com o STM32H743, valida a execução contra o
runtime Unicorn da M1 e prepara a primeira execução física. Nenhum amplificador
foi substituído por aproximação e nenhuma instrução DSP foi alterada.

Resumo verificável: **55/55 amplificadores convencionais com equivalência bit a
bit** nas duas bases relocadas (ITCM `0x00008000` e SRAM AXI `0x24000000`), 791
patches auditáveis, **zero referências críticas não resolvidas**, **55/55 sem a
janela SDRAM** nos cenários testados, estado DTCM preservado em `0x2001B400`,
CAB com correção experimental e cadeia AMP + CAB renderizada offline, firmware
STM32H743 compilável com loader, protocolo serial e DWT.
[Relatório final](docs/M015_FINAL_REPORT.md)

## Instalação

Python 3.12+ (testado em 3.14 no Windows e 3.12 no Linux) e, para o CAB e o
firmware, `gcc` e `arm-none-eabi-gcc` + CMake/Ninja. Instale as dependências
antes de desconectar da rede.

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
local em `dsp-lab/build/native_guard/` com `gcc`; sem ele o guard Python padrão
funciona, mais lento.

## Relocação e validação

```sh
python -B dsp-lab/tools/analyze_relocation.py --group AMP --id 0 --dynamic \
  --out dsp-lab/reports/relocation/manifests/AMP_0.json
python -B dsp-lab/tools/relocate_overlay.py --group AMP --id 0 --strategy itcm --analyze
python -B dsp-lab/tools/relocate_overlay.py --group AMP --id 0 --strategy axi --analyze
python -B dsp-lab/tools/validate_relocation.py --models priority --blocks 24 --long 256 --extended
python -B dsp-lab/tools/validate_relocation.py --models all --blocks 16 --long 256
python -B dsp-lab/tools/sdram_independence.py --models all
```

Os payloads relocados ficam em `dsp-lab/build/` (ignorado pelo Git) e os
manifestos auditáveis em `dsp-lab/reports/relocation/`. Nenhum blob é
publicado. [Análise](docs/M015_RELOCATION_ANALYSIS.md),
[motor](docs/M015_RELOCATION_ENGINE.md),
[validação](docs/M015_RELOCATION_VALIDATION.md),
[matriz](docs/M015_AMP_COMPATIBILITY_MATRIX.md),
[SDRAM](docs/M015_SDRAM_DEPENDENCY.md).

## Gabinete (CAB)

```sh
python -B dsp-lab/tools/cab_build.py
python -B -m unittest dsp-lab.tests.test_cab -v
python -B dsp-lab/tools/render.py --input guitar_di.wav --output tweed_cab.wav --amp 0 --cab 0
python -B dsp-lab/tools/render_reference.py --input guitar_di.wav
```

O backend `--cab-backend original` usa uma cópia host corrigida do algoritmo
original; `--cab-backend portable` usa a alternativa independente. Nenhum dos
dois é apresentado como reprodução comprovada do gabinete comercial.
[Correção e testes](docs/M015_CAB_CORRECTION.md).

## Firmware STM32H743

```sh
python -B dsp-lab/tools/prepare_firmware_assets.py --models priority
cmake -S dsp-lab/targets/stm32h743 -B dsp-lab/targets/stm32h743/build -G Ninja
cmake --build dsp-lab/targets/stm32h743/build
python -B dsp-lab/tools/validate_stm32.py --self-test
python -B dsp-lab/tools/validate_stm32.py --port COM5 --amp 0
```

O firmware não contém blobs proprietários: os assets são gerados localmente em
`dsp-lab/targets/stm32h743/assets/` (ignorado). Não houve execução física.
[Mapa de memória](docs/M015_STM32H743_MEMORY_MAP.md),
[ABI](docs/M015_STM32H743_NATIVE_ABI.md),
[benchmark](docs/M015_EMBEDDED_BENCHMARK.md),
[validação física](docs/M015_HARDWARE_VALIDATION.md).

## Testes

```sh
AMPERO_LAB_NATIVE_GUARD=1 python -B -m unittest discover -s dsp-lab/tests -v
python -B -m unittest discover -s Tools/tests -v
```

Os testes anteriores (M0/M1) continuam no mesmo conjunto. Os casos rápidos
cobrem classificação, patches, determinismo, Thumb, hash, equivalência,
ausência da base original, ausência de SDRAM, CAB e limites. O workflow
`.github/workflows/dsp-lab.yml` separa job rápido e job estendido; nenhum
artifact com payload é publicado.

## Documentos

- [Análise de relocação](docs/M015_RELOCATION_ANALYSIS.md)
- [Motor de relocação](docs/M015_RELOCATION_ENGINE.md)
- [Validação diferencial](docs/M015_RELOCATION_VALIDATION.md)
- [Matriz dos 55 AMP](docs/M015_AMP_COMPATIBILITY_MATRIX.md)
- [Mapa do STM32H743](docs/M015_STM32H743_MEMORY_MAP.md)
- [ABI nativa](docs/M015_STM32H743_NATIVE_ABI.md)
- [Dependência de SDRAM](docs/M015_SDRAM_DEPENDENCY.md)
- [Correção do CAB](docs/M015_CAB_CORRECTION.md)
- [Benchmark embarcado](docs/M015_EMBEDDED_BENCHMARK.md)
- [Validação física](docs/M015_HARDWARE_VALIDATION.md)
- [Arquitetura da pedaleira](docs/M015_MULTIFX_ARCHITECTURE.md)
- [Relatório final](docs/M015_FINAL_REPORT.md) e [roadmap](docs/ROADMAP.md)

## Referência M0 e M1

A auditoria usa o upstream Hotone na revisão
`8c5de8a7c950a4073cf9920bac74971353f2c95c`. O firmware, os projetos Keil e os
pacotes do checkout permanecem intactos. A M0 documentou o pacote, a ABI e a
PoC Unicorn; a M1 documentou o runtime, a renderização, a estabilidade e o
bloqueio do CAB. [Relatório M1](docs/M01_FINAL_REPORT.md).

- [Auditoria](docs/M00_REPOSITORY_AUDIT.md), [arquitetura](docs/M00_DSP_ARCHITECTURE.md),
  [formato](docs/M00_BINARY_FORMAT.md), [ABI](docs/M00_ALGORITHM_ABI.md),
  [viabilidade](docs/M00_EMULATION_FEASIBILITY.md), [licença](docs/M00_LICENSE_ANALYSIS.md)
- [Catálogo](catalog/algorithms.md) · [JSON](catalog/algorithms.json)
- [Runtime M1](docs/M01_RUNTIME_ARCHITECTURE.md), [memória](docs/M01_MEMORY_SAFETY.md),
  [renderizador](docs/M01_OFFLINE_RENDERER.md), [parâmetros](docs/M01_PARAMETER_MAPPING.md),
  [benchmark](docs/M01_BENCHMARK.md), [CAB M1](docs/M01_CAB_INTEGRATION.md)

## Licença e proveniência

O laboratório lê o checkout original e não redistribui firmware, IRs ou
payloads. A licença Source Available Non-Commercial da Hotone permanece em
análise; dúvidas de autorização devem ser documentadas, não presumidas. Uso
pessoal e não comercial, conforme o escopo do projeto.
