# M015 — Arquitetura da pedaleira e integração futura

Documento de arquitetura. Nada aqui foi portado ou executado em hardware nesta
etapa; a M1.5 apenas prepara o caminho.

## Dois microcontroladores

### MCU DSP — STM32H743VIT6

- áudio em tempo real, blocos de 64 frames estéreo a 44,1 kHz;
- amplificadores originais (overlays relocados), gabinete por IR, efeitos;
- gerenciamento das arenas de memória DSP;
- USB Audio bidirecional e reamping digital;
- SAI/DMA, telemetria, watchdog.

### MCU Controller — ESP32-P4 ou ESP32-S3

- touchscreen, LVGL, presets, footswitches, encoders, MIDI, SD;
- comunicação por UART ou SPI com o MCU DSP;
- **fora** do caminho crítico de áudio: o controlador nunca processa amostras.

Parâmetros são enviados em fronteiras de bloco, com número de sequência e
versão. O MCU DSP aplica o vetor inteiro antes de chamar o próximo bloco; não
há escrita de parâmetro no meio de um bloco. Um protocolo mínimo:
`SET_PARAMS(seq, stage, raw[15], tempo)` e `ACK(seq, applied_block)`.

## Cadeia de processamento

```
ADC externo -> SAI RX -> DMA -> ring buffer
    -> NR -> AMP -> CAB -> FX -> DLY -> RVB -> EQ -> gain
    -> SAI TX -> DMA -> DAC externo
                         \-> USB Audio (captura)
USB Audio (reprodução) -> ring buffer -> cadeia
```

Todos os estágios falam `float32` intercalado. O adaptador de cada motor
converte para o formato interno (por exemplo Q31) quando necessário.

## Interface comum dos motores DSP

```cpp
size_t required_memory(float sample_rate);

bool init(float sample_rate, void* memory, size_t memory_size);

void process_block(float* interleaved_audio, size_t frames);

void reset();

bool set_parameter(uint16_t id, float value);
```

Contrato:

- `float32` como formato comum da cadeia; adaptadores para Q31;
- efeitos mono e estéreo declarados;
- estado persistente entre blocos;
- memória fornecida pelo host, sem `malloc` no processamento;
- parâmetros suavizados no início do bloco, nunca no meio;
- telemetria de ciclos por bloco;
- bypass explícito e política de cauda (preservar ou descartar);
- alinhamento e tamanho de arena verificados em `init`.

Os motores próprios (`hydra-tape-engine`, `te2350`, `earthpedal`, `greycloud`,
`dimension5`, `driftbrigade`) **não são portados na M1.5**. A integração futura
usa adaptadores independentes; nenhum deles é acoplado ao formato de overlay da
Hotone.

## Arenas de memória

| Arena | Região | Conteúdo |
|---|---|---|
| Código crítico/overlay | ITCM 32 KiB | um overlay AMP por vez |
| Estado AMP + pilha | DTCM | slot de 6 KiB em `0x2001B400` + pilha |
| Arena A (efeitos simultâneos) | SRAM AXI | delay + reverb simultâneos, IR do CAB |
| Arena B (mutuamente exclusivos) | SRAM AXI | Hydra Tape **ou** Antigravity **ou** Apollo **ou** Nimbus |
| Buffers de I/O | SRAM D2 | SAI, USB, ring buffers, DMA |
| Auxiliares | SRAM D3 | logs, estruturas pequenas, BDMA |

Quando delay e reverb rodam juntos, cada um recebe uma subarena explícita; não
há sobreposição. A arena B só é compartilhada entre motores que nunca rodam ao
mesmo tempo. O host calcula `required_memory()` antes de carregar e recusa se a
soma exceder a região.

Flash externa, quando presente, guarda IRs e presets; **não** é RAM de trabalho.
A RAM interna de 1 MiB não é uma região única: DTCM não é acessível por DMA e a
SRAM AXI/D2/D3 têm mestres diferentes.

## USB Audio (proposta, não implementada)

- USB Full-Speed inicialmente, TinyUSB ou stack equivalente;
- UAC 2.0, PCM24, 44,1 kHz;
- reprodução estéreo e gravação estéreo (2 canais cada);
- feedback assíncrono para sincronizar o clock do host com o SAI;
- ring buffers em SRAM D2, alinhados a 32 bytes, com limpeza/invalidação de
  cache;
- monitoramento direto e reamping digital (DI + processado);
- interface de controle separada (HID/vendor) para presets e telemetria.

Quatro canais de gravação e dois de reprodução são viáveis em HS, mas em FS o
payload e o agendamento isócrono precisam ser calculados antes de prometer.
Nada disso é implementado na M1.5.

## Latência e orçamento

- Bloco de 64 frames = 1,451 ms a 44,1 kHz.
- Meta: cadeia completa sustentada abaixo de 70–75 % do orçamento de ciclos,
  medida no pior caso, com margem para USB, SAI/DMA e controle.
- A latência total inclui ADC, SAI, bloco, USB e DAC; só será declarada após
  medição.

## Ordem de integração recomendada

1. AMP nativo no hardware + comparação com Unicorn (M2).
2. CAB por IR validado e medido no hardware.
3. Delay/reverb próprios em arena A/B, com telemetria.
4. USB Audio e reamping.
5. Controlador e interface gráfica, fora do caminho de áudio.
