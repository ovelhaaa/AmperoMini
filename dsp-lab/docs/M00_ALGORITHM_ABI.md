# M00 — ABI dos algoritmos MainDSP

```mermaid
flowchart TD
    A["Boot: MemoryAllocationInit registra slots, RAM e tag"] --> B["Preset e parâmetros temporários recebidos do MCU"]
    B --> C["algorithm_list_load copia parâmetros no estado de mute"]
    C --> D{"Slot CAB?"}
    D -->|sim| E["Seleciona IR_CAB_IR_init/process em C"]
    D -->|não| F["AlgorBinCopy: consulta grupo/ID, zera slots de código e DTCM e copia bloco se ID mudou"]
    F --> G["Lê descritor e retorna os ponteiros Thumb em +4 e +8"]
    E --> H["init(knob, tempo ou buffer Clone)"]
    G --> H
    H --> I["process(buffer LR, 128, knob, bypass, enable, tempo, ext)"]
```

## Interface observada

```c
void AlgorBinCopy(uint32_t type, uint32_t id,
                  AlgorFunctionInit_t *init, AlgorFunction_t *process);
void init(volatile uint16_t *knob, uint16_t *tapTempo);
void process(float *data, uint16_t frameSize, volatile uint16_t *knob,
             uint8_t *bypassType, uint8_t *moduleSwitch,
             uint16_t *tapTempo, uint16_t *extParam);
```

No contrato ARM de 32 bits segundo AAPCS, init usa R0/R1. Process usa R0 = áudio, R1 = número de valores, R2 = knobs, R3 = bypass. A partir de SP na entrada ficam enable, tempo e parâmetros extras, três palavras de 32 bits. A pilha está alinhada a 8 bytes na fronteira da chamada; LR leva o retorno com bit Thumb. `AlgorBinCopy` usa R0–R3 para tipo, ID e ponteiros de saída. As interfaces retornam `void`. Os valores de áudio passam por ponteiro, de modo que o uso de registradores core no contrato é compatível com as variantes base e VFP. Os projetos especificam M7 little-endian com DFPU; CPU modelado e CP10/CP11 foram habilitados na PoC. A variante VFP usada em interfaces internas de cada overlay e o ambiente exato de FPSCR do firmware ainda exigem evidência. [config.h](../../MainDSP/Config/config.h) · [Projeto Keil](../../MainDSP/Project/MainDSP.uvprojx) · [AAPCS32](https://github.com/ARM-software/abi-aa/blob/main/aapcs32/aapcs32.rst)

O áudio é `float32` LR intercalado, 128 valores por chamada (64 amostras por canal) a 44,1 kHz. A saída ocupa o mesmo buffer da entrada. A estrutura `algorithm_list` armazena 15 palavras de 16 bits para parâmetros correntes, 15 temporárias e 15 externas. Bypass e enable são entregues como ponteiros de byte. Tempo é `uint16_t`; a exceção no init é Sound Clone, que recebe o buffer de 8 KiB. Os domínios e valores codificados são dados pelas tabelas do MCU. Algumas faixas de taxa ou tempo mudam com Sync, e o máximo é computado pelo firmware. Atualizações de preset são aplicadas através de valores temporários durante a transição de mute. A mensagem de parâmetro individual também pode atualizar `param_val` diretamente, conforme a condição do handler. O smoothing interno depende de cada algoritmo. [app.h](../../MainDSP/Audio/app.h) · [app_msg_process.c](../../MainDSP/Audio/app_msg_process.c) · [Catálogo](../catalog/algorithms.json)

## Mapa e estado

| Tipo | Código ITCM | Capacidade código KiB | Estado DTCM | Capacidade estado KiB | Reserva SDRAM KiB |
|---|---:|---:|---:|---:|---:|
| FX1 | `0x23800` | 25 | `0x20016C00` | 9 | 512 |
| FX2 | `0x29C00` | 25 | `0x20019000` | 9 | 256 |
| AMP | `0x30000` | 32 | `0x2001B400` | 6 | 256 |
| NR | `0x38000` | 13 | `0x2001CC00` | 2 | 0 |
| CAB | `0x3B400` | 1 | `0x2001D400` | 1 | 0 |
| EQ | `0x3B800` | 19 | `0x2001D800` | 2 | 0 |
| FX3 | `0x40400` | 20 | `0x2001E000` | 10 | 128 |
| DLY | `0x45400` | 15 | `0x20020800` | 4 | 3072 |
| REVB | `0x49000` | 25 | `0x20021800` | 10 | 384 |

Esses valores são reservas por tipo, calculadas do header e do scatter, e não medidas da memória usada por cada modelo. A reserva FX3 aparece no layout; a tabela de ponteiros SDRAM do loader registra FX1, FX2, AMP, DLY, REVB, looper e o array. O loader carrega um modelo por tipo em memória fixa. O descritor contém endereços absolutos; copiar para outra base exige reproduzir o mapa ou identificar e ajustar referências, incluindo os dados. Ao mudar ID, o loader zera código e DTCM e recopia o bloco. A reaplicação de preset pode chamar init novamente sobre um bloco residente. A área SDRAM não é zerada por `AlgorBinCopy`. Não há contrato visível de reset separado, criação de instâncias simultâneas ou alocador por módulo. Variáveis estáticas e alocação interna ainda pedem rastreio. [memory_layout.h](../../MainDSP/Project/Memory/memory_layout.h) · [Scatter](../../MainDSP/Project/Memory/MIMXRT1052xxxxx_sdram_MP1000.scf) · [memory_layout.c](../../MainDSP/Project/Memory/memory_layout.c)

O firmware completo depende de startup Cortex-M7/NXP, FlexRAM/TCM, SEMC/SDRAM, DMA, SAI, SPI, clocks, codec e cache/MPU. Smart Gate e Tweed Lux concluíram as chamadas testadas com slots e buffers mapeados e sem hospedar esses periféricos, serviços de firmware ou CMSIS-DSP. A ligação do CAB em C com CMSIS-DSP é explícita. Os demais módulos precisam de rastreio por caminho para resolver chamadas indiretas, bibliotecas incorporadas, RAM realmente usada e dependências externas. Ausência de falha no intervalo mapeado não prova ausência de acesso a regiões opcionais. [system_MIMXRT1052.c](../../SDK/devices/MIMXRT1052/system_MIMXRT1052.c) · [Resultados](../catalog/m00_execution.json)
