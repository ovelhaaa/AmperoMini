# M00 — Auditoria do repositório

A base examinada foi o upstream público `hotonelabs/AmperoMini`, commit `8c5de8a7c950a4073cf9920bac74971353f2c95c` (V2.2). O workspace chegou sem checkout do fork. Foram usados o inventário recursivo da árvore Git (673 arquivos), identificação de arquivos e membros de arquivos `ar`, cruzamento dos projetos e leitura direcionada das rotas de áudio, recursos e compilação. O [inventário verificável](../catalog/repository_inventory.json) inclui tamanhos e SHA-256 dos oito arquivos `.bin` e `.lib`. A revisão semântica concentrou-se nos caminhos DSP e de empacotamento.

| Caminho | Disponibilidade observada |
|---|---|
| `MainDSP/{Audio,Board,Config,Core,Project,State}` | C, startup, placas, loop de áudio e mensagens, looper, filtros, pré/pós, EQ global e loader. `namClo.c` é um array gerado. |
| `MainMCU/{Audio,Board,Config,Core,GUI,Input,Project}` | C do controle, parâmetros e presets, USB/áudio de apoio, interface, entradas e atualização. `Audio/Algorithm/algorithm.c` tem uma API própria e uma função `process` vazia. |
| `Components/Effects` | `cabinet_ir.c/.h` e vibrato de teste em `TestAlgorithm.c` legíveis. `ADSP_Algor.c` contém bytes de módulos compilados. |
| `Components/{Drum,MIDI,Tuner,USB}` | Código de controle e integração. O afinador tem `tunerlib3.lib` com 1 objeto, `tunerlib.o`. Drum também contém dados de áudio em C. |
| `SDK/{Audio,CMSIS,devices,middleware}` | BSP NXP, startup ARM, drivers de SoC, middleware (incluindo USB), cabeçalhos e código de apoio. `arm_cortexM7lfsp_math.lib` tem 272 objetos; `emWin_M4F.lib` tem 1026. As implementações integrais dessas bibliotecas não acompanham seus cabeçalhos no checkout. |
| `Drivers` | C para ADC, codec, display, flash/FlexSPI, GPIO, I²C, SAI, SPI, touch e UART, além de utilitários de processamento. |
| `Tools/Bin` e `Tools/Output` | Imagens MCU e DSP, banco de presets, banco de IR e pacote USB pronto. |
| `Docs` | Manifesto SHA-256 de dependência local do MCU. |

Os dois `.uvprojx` selecionam Cortex-M7/MIMXRT1052DVL6B, little-endian, DFPU, Arm Compiler 5 e um arquivo scatter `.scf` por alvo. O pós-build chama `fromelf.exe --bin` sobre o AXF. O empacotador lê os segmentos de vetor/ROM e SDRAM, monta um cabeçalho de aplicação de sete palavras e produz o contêiner `FRMW` com tabela MCU/DSP/IR/banco e soma de bytes de 8 bits. Aplica também padding DSP para a lógica de transferência USB. `pack_usb.cmd` é a entrada Windows e `Tools/tests/test_pack_usb.py` cobre o empacotador. O laboratório leu os originais e manteve o build original intacto. [MainDSP.uvprojx](../../MainDSP/Project/MainDSP.uvprojx) · [MainMCU.uvprojx](../../MainMCU/Project/MainMCU.uvprojx) · [pack_usb.py](../../Tools/pack_usb.py)

Os 1.969.244 bytes do pacote DSP aparecem integralmente no `MainDSP.bin` a partir do offset 50.048 e no pacote USB a partir de 4.807.700. O array NAM exato de 8.840 bytes não foi localizado nessas imagens por busca de subsequência. Palavras de configuração e dados de fábrica coexistem com executáveis; a extensão `.bin` sozinha não identifica o conteúdo. [Formato dos módulos](M00_BINARY_FORMAT.md)
