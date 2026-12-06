# M015 — Mapa de memória do STM32H743VIT6

Alvos verificados na documentação da ST (RM0433/datasheet do STM32H743) e no
mapa canônico usado por toolchains STM32H7
([stm32h7xx-hal memory.x](https://raw.githubusercontent.com/stm32-rs/stm32h7xx-hal/bcb9248c003f3670e5a8c9e19cb54b823bec10ff/memory.x),
[página do produto STM32H743VI](https://www.st.com/en/microcontrollers-microprocessors/stm32h743vi.html)).
Não há SDRAM/PSRAM externa presumida.

## Regiões

| Região | Endereço | Tamanho | Domínio | Executa | Cacheável | DMA | Observações |
|---|---:|---:|---|---|---|---|---|
| ITCM | `0x00000000` | 64 KiB | TCM | sim | não (TCM) | não | 64 KiB dedicados ao núcleo; não é vista por DMA |
| DTCM | `0x20000000` | 128 KiB | TCM | sim (na prática para dados) | não (TCM) | não | dois bancos de 64 KiB; não alcançável por DMA |
| SRAM AXI | `0x24000000` | 512 KiB | D1 | sim | sim | sim (todos os mestres exceto BDMA) | 512 KiB contíguos |
| SRAM1 | `0x30000000` | 128 KiB | D2 | sim | sim | sim (DMA1/DMA2) | D2 |
| SRAM2 | `0x30020000` | 128 KiB | D2 | sim | sim | sim (DMA1/DMA2) | D2 |
| SRAM3 | `0x30040000` | 32 KiB | D2 | sim | sim | sim (DMA1/DMA2) | D2 |
| SRAM4 | `0x38000000` | 64 KiB | D3 | sim | sim | sim (BDMA) | D3 |
| Backup SRAM | `0x38800000` | 4 KiB | D3 | — | — | — | domínio de backup; não usar como RAM de trabalho |
| Flash interna | `0x08000000` | 2 MiB | — | sim | via ART/cache | não | dois bancos de 1 MiB; leitura durante escrita |
| Periféricos | `0x40000000…` | — | — | não | — | — | MPU com XN |

A SRAM total é de 1 MiB, mas **não é uma região única**: são 128 KiB de DTCM
(não DMA), 512 KiB de AXI (DMA), 288 KiB em D2 e 64 KiB em D3. "RAM contígua"
só vale dentro de cada linha. D2 é contígua em endereço (`0x30000000…
0x30048000`) mas os três bancos têm mestres DMA próprios; não trate como um
bloco uniforme para desempenho.

O Cortex-M7 do H743 tem 16 KiB de I-cache e 16 KiB de D-cache (não confundir
com o ART Accelerator da flash). A 480 MHz exige VOS0 e revisão de silício
compatível; abaixo disso use 400 MHz. O firmware lê o clock efetivo e o reporta.

## Slot AMP na DTCM

O estado original do AMP fica em `0x2001B400`, 6 KiB
(`0x2001B400…0x2001CC00`). Isso cabe integralmente na DTCM de 128 KiB, o que
permite preservar todas as 1.453 referências absolutas de estado sem patch.
O linker script reserva a seção exata:

```ld
.amp_state 0x2001B400 (NOLOAD) :
{
    KEEP(*(.amp_state))
    . = . + 0x1800;
} > DTCMRAM

ASSERT(__amp_state_start == 0x2001B400, "AMP state slot moved")
ASSERT(__amp_state_end <= 0x2001CC00, "AMP state slot overflow")
```

O layout efetivo do firmware usa quatro faixas na DTCM:

| Seção | Faixa | Tamanho | Uso |
|---|---|---:|---|
| `.fault_stack` | `0x20000000…0x20001000` | 4 KiB | pilha de exceção (MSP no handler) |
| livre | `0x20001000…0x2001B400` | ~105 KiB | não usada nesta etapa |
| `.amp_state` | `0x2001B400…0x2001CC00` | 6 KiB | estado AMP reservado |
| `.stack` | `0x2001E000…0x20020000` | 8 KiB | pilha principal |

O linker script verifica `ADDR(.amp_state) == 0x2001B400`,
`SIZEOF(.amp_state) == 0x1800`, `ADDR(.stack) >= 0x2001CC00`,
`_estack == 0x20020000` e `_efault_stack <= 0x2001B400`. O `.map` gerado
confirma as quatro faixas sem sobreposição. Antes de cada `init` e de cada
troca de modelo o slot inteiro é zerado; ele não é `.bss` normal e não é
inicializado pelo startup.

A memória realmente tocada nos ensaios M1 ficou entre 252 e 699 bytes por
modelo, mas isso é o span observado, não a capacidade comprovada. A reserva
continua sendo os 6 KiB completos.

## Mapa preliminar da pedaleira

| Uso | Região | Justificativa |
|---|---|---|
| Overlay AMP e código DSP crítico | ITCM `0x00008000` (32 KiB) | execução determinística, sem cache; um overlay por vez |
| Estado AMP + pilha principal + estados pequenos | DTCM `0x20000000` | endereço absoluto preservado; sem DMA |
| Arena de efeitos (delay/reverb/CAB) | SRAM AXI `0x24000000` | 512 KiB, DMA, cacheável |
| Buffers SAI/DMA, USB, UART/SPI do controlador | SRAM D2 `0x30000000` | DMA1/DMA2, sem cache por MPU ou com manutenção explícita |
| Estruturas auxiliares, logs | SRAM D3 `0x38000000` | BDMA, domínio separado |
| Recursos persistentes (IRs, presets) | flash interna/externa | nunca como RAM de trabalho |

O código do firmware e a tabela de vetores ficam na flash interna. A cópia da
tabela de vetores para a ITCM é opcional e deve ser decidida depois de medir a
latência real; a M1.5 não a habilita.

## Cache e DMA

- Código em ITCM não passa por cache; código em AXI passa por I-cache. Depois de
  carregar/relocar um overlay em AXI: `SCB_CleanDCache` da região, `DSB`, `ISB`.
- Buffers de áudio compartilhados com DMA em D2 devem ser alinhados a 32 bytes e
  tratados com `SCB_CleanDCache_by_Addr` antes de entregar ao DMA e
  `SCB_InvalidateDCache_by_Addr` depois de receber, respeitando o alinhamento da
  linha de cache.
- DTCM e ITCM não são acessíveis por DMA; qualquer buffer de DMA precisa estar
  em AXI/D2/D3.
- O MPU do firmware experimental marca ITCM/AXI como executáveis e D2/D3 como
  `XN` para dados, reduzindo o risco de executar um ponteiro corrompido.

## Limitações

- A placa WeAct pode ou não trazer flash externa e não é presumida SDRAM. O
  firmware usa apenas RAM interna.
- O mapa acima é uma proposta de engenharia; a validação física de
  acessibilidade, wait states e contenção só existe após medir no hardware.
