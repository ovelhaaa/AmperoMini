# M00 — Arquitetura DSP

```mermaid
flowchart LR
    User["UI / footswitch / MIDI / editor USB"] --> MCU["MainMCU: presets, IDs, parâmetros, flash"]
    MCU -->|comandos e recursos| DSP["MainDSP: fila de mensagens e estado"]
    MCU <-->|SPI de áudio: USB e bateria| IO["Roteamento dry/wet e mistura"]
    ADC["Entrada / codec / SAI + DMA"] --> IO
    DSP --> Graph
    IO --> Pre["Ganho, rampas, pré-processamento conforme modo"]
    Pre --> PreLoop["Looper PRE opcional"]
    PreLoop --> Graph["9 slots em ordem de preset"]
    Graph --> GEQ["EQ global"]
    GEQ --> Post["Pós-processamento, ganho e looper POST opcional"]
    Post --> IO
    IO --> DAC["Codec / saída analógica"]
```

O firmware DSP usa blocos com 64 quadros de dois canais, 128 valores intercalados. O caminho tem palavras `int32_t` no I/O e converte a `float` com `RCPUNIT` para a cadeia. A configuração DSP de 44.100 Hz dá cerca de 1,451 ms por bloco. A conversão inversa usa `UNIT = 3045000.f`; a representação do barramento do codec e a escala interna merecem conversões distintas ao importar WAVE. O ISR SAI alterna buffers DMA, mistura bateria na saída e transfere áudio por SPI. A tarefa de áudio faz ganho/fades e escolhe modos de mute, looper e processamento normal. O tap USB wet sai depois do EQ global e da escala de volume e antes de `postProcess`. [app.h](../../MainDSP/Audio/app.h) · [app_audio_process.c](../../MainDSP/Audio/app_audio_process.c) · [app_algorithm.c](../../MainDSP/Audio/app_algorithm.c)

Os nove tipos, pela numeração do DSP, são FX1, FX2, AMP, NR, CAB, EQ, FX3, DLY e REVB. O despacho usa `process_sequence` do preset e o ponteiro process. Passa ponteiros de bypass e enable ao módulo. Em NR, uma cópia do canal par de entrada da cadeia é entregue no canal ímpar quando o gate está ligado. CAB tem modos de isolamento por canal que selecionam ou preservam um canal. Os caminhos por modo alteram a posição efetiva do looper, os taps USB e a participação do CAB. [app_algorithm.c](../../MainDSP/Audio/app_algorithm.c) · [app_looper.c](../../MainDSP/Audio/app_looper.c)

O CAB ativo é `IR_CAB_IR_init/process` em C. Ele recebe 1.024 amostras que chegam do MCU, aplica escala Q23 e usa FFT de 128 pontos com partições de 64 amostras, além de filtros de microfone, posição e cortes. Faz chamadas CMSIS-DSP de FFT real/complexa e multiplicação complexa. O recurso `SysWavIR.bin` tem 60 registros de 4.128 bytes, cada um com nome de 32 bytes e 1.024 palavras. Os IDs 60–69 são slots de usuário e seus nomes dependem da flash. O EQ global em C roda depois dos módulos, separadamente do slot EQ binário. [cabinet_ir.c](../../Components/Effects/cabinet_ir.c) · [FlashDataProcess.c](../../Drivers/FlexSPI/FlashDataProcess.c) · [GlobalEQ.c](../../MainDSP/Audio/GlobalEQ.c)

No controle, as mensagens do MCU transportam preset, seleção e parâmetros; `app_msg_process.c` decodifica atualizações e recebe por grupos de palavras os dados de CAB e Sound Clone. O MCU fornece também afinador via biblioteca e bateria via componente próprio. A assinatura de `AlgorithmFrameProcess` do MCU é outra interface e não estabelece o contrato dos overlays MainDSP. [dsp_realtime_control.c](../../MainMCU/Audio/dsp_realtime_control.c) · [app_msg_process.c](../../MainDSP/Audio/app_msg_process.c) · [algorithm.c do MCU](../../MainMCU/Audio/Algorithm/algorithm.c)
