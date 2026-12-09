# M1.6.1 — Reaproveitamento do suporte de placa Laika-Daisy

## 1. Origem e método

- Repositório: <https://github.com/ovelhaaa/laika_daisy>
- Branch `main`, commit **`c1f55dcaad7bed98a06be0d28598ab224f5f410b`**.
- O repositório **não foi modificado**. O snapshot foi obtido por
  `codeload.github.com` e lido localmente; a árvore não contém `.git`, então o
  commit é identificado pelo nome do snapshot e pela URL.
- Arquivos lidos: `README.md`, `platformio.ini`, `src/system.cpp`,
  `src/system.h`, `src/audio_sai.cpp`, `src/audio_sai.h`, `src/tusb_config.h`,
  `src/usb_descriptors.c`, `src/tinyusb_glue.c`, `src/main.cpp`,
  `linker/STM32H743_WEACT.ld`, `add_hardfloat.py`,
  `DAISYSP_PORTING_GUIDE.md`, `include/audio_conf.h`, `include/main.h`,
  `.gitmodules`, `.github/workflows/deploy.yml`.
- O build do Laika usa PlatformIO `ststm32` 19.4.0, board
  `weact_mini_h743vitx`, framework `stm32cube` (STM32CubeH7 1.12.1),
  toolchain GCC 7.2.1 e dfu-util 1.11. `stm32h7xx_hal_conf.h`,
  `startup_stm32h743xx.S` e `system_stm32h7xx.c` vêm do framework e **não**
  estão versionados no repositório. O diretório `lib/DaisySP` é um submódulo
  vazio no snapshot; `build.log` está desatualizado e não foi usado como
  evidência.
- Licenças: o README do Laika declara o código do projeto como MIT, DaisySP
  como MIT/LGPL (módulos específicos) e TinyUSB como MIT. Nenhum byte de
  DaisySP, TinyUSB ou de código do Laika foi copiado para este repositório.
  O que foi reutilizado são **parâmetros de placa e sequências de
  inicialização**, reescritos para a camada bare-metal do Ampero; os avisos de
  copyright do Laika/ST permanecem nos arquivos de origem e não foram
  relicenciados.

## 2. O que foi efetivamente reutilizado

| Componente | Classificação | Uso no Ampero M1.6.1 |
|---|---|---|
| HSE 25 MHz + PLL1 `M=5, N=160, P=2, Q=4, R=2` → 400 MHz, VOS1, LDO | **REUSE_WITH_ADAPTATION** | Valores adotados no plano HSE 400 MHz padrão, reescritos em `clock_plan.h`/`system.c` bare-metal. O código HAL não foi importado. |
| HSE 25 MHz como fonte do PLL1, com `HSERDY` e fallback | **REUSE_WITH_ADAPTATION** | `clock_start_hse()` com timeout; falha → HSI 64 MHz e `CLOCK_FALLBACK_HSE`. |
| LDO + VOS1 antes de subir o clock; VOS0/ODEN só em 480 MHz | **REUSE_WITH_ADAPTATION** | `clock_configure_voltage()`; VOS1 confirmado como `0b10` na RM0433/CMSIS. |
| Espelho de pinos SAI1: PE2 MCLK, PE4 FS, PE5 SCK, PE6 SD, AF6 | **REFERENCE_ONLY** | Documentado para a M3; nenhum periférico de áudio foi implementado na M1.6.1. |
| SAI1 Block A master TX, 2 slots de 32 bits, frame 64 bits, DMA2 Stream1 circular | **REFERENCE_ONLY** | Receita documentada para M3; não copiada porque o Ampero usa 44,1 kHz e ainda não tem driver SAI. |
| PLL3Q como fonte do SAI1 | **REFERENCE_ONLY** | Confirmado que o SAI1SEL seleciona PLL3Q; os valores de 48 kHz do Laika **não** foram copiados. |
| MPU: D2 não-cacheável para buffers de DMA | **REUSE_WITH_ADAPTATION** | O Ampero já marcava D2 non-cacheable; a M1.6.1 cobre os 288 KiB inteiros (256 KiB + 32 KiB) e mantém AXI write-back. |
| HSI48 + PA11/PA12 AF10 + ULPI clock desligado + detector USB | **REUSE_WITH_ADAPTATION** | Documentado para M5; HSI48 será o clock USB, mas CRS e UAC2 são novos. |
| TinyUSB glue, `tud_int_handler`, IRQ OTG_FS | **REFERENCE_ONLY** | Só a integração/ordem de init é referência; o Ampero não usa TinyUSB na M1.6.1. |
| LED PE3 ativo em nível baixo | **REUSE_WITH_ADAPTATION** | Implementado `led_init/on/off/fault_pattern`; PE3 conflita com `SAI1_SD_B` e deve ser reavaliado na M3. |
| DFU por BOOT0/RESET + `dfu-util` | **REUSE_WITH_ADAPTATION** | Procedimento documentado para o binário CMake; o upload do Laika via `pio run -t upload` não é usado. |
| Linker do Laika (128 KiB heap, 16 KiB stack, `_estack` no topo do AXI) | **REFERENCE_ONLY** | O linker do Ampero foi mantido; heap zero, stack 8 KiB e estado em DTCM. |
| `add_hardfloat.py` | **KEEP_AMPERO_IMPLEMENTATION** | O CMake já passa `-mfpu=fpv5-d16 -mfloat-abi=hard` em compilação e link; o hook do PlatformIO é desnecessário. |
| DaisySP/SynthEngine/Voice | **DEFER_TO_FUTURE_MILESTONE** | Arquitetura DSP diferente; não faz parte do Ampero. |

## 3. O que foi apenas consultado

- Estrutura de `SystemClock_Config()` com HAL, `RCC_OscInitTypeDef` e
  `RCC_ClkInitTypeDef`: serviu para conferir a **intenção** (HSE, PLL, VOS1,
  divisores), mas foi reimplementada em registradores.
- `linker/STM32H743_WEACT.ld`: conferiu a existência de AXI/D2/DTCM/ITCM e a
  ideia de colocar buffers de áudio em D2. As reservas de heap/stack não foram
  copiadas.
- `usb_descriptors.c`, `tusb_config.h`, `tinyusb_glue.c`: conferiram o
  pinout, o clock HSI48, o IRQ e o fato de o projeto existente ser **USB MIDI**,
  não USB Audio.
- `DAISYSP_PORTING_GUIDE.md` e `audio_conf.h`: conferiram 48 kHz, blocos de 48
  frames e o formato de saída; o Ampero usa 44,1 kHz e 64 frames.
- `platformio.ini`: conferiu `upload_protocol = dfu`, `weact_mini_h743vitx`,
  `ststm32`, `stm32cube` e hard-float.

## 4. O que precisou ser corrigido no material do Laika

O código do Laika foi auditado, não copiado. Defeitos encontrados e **não
reproduzidos** no Ampero:

1. **Comentário 480 vs. código 400**: o cabeçalho de `system.cpp` e o README
   dizem 480 MHz, mas o `RCC_OscInitStruct` efetivo usa `N=160`, `P=2` →
   400 MHz. O Ampero segue o código (400 MHz) e documenta a diferença.
2. **Duas chamadas a `HAL_RCC_ClockConfig`**: a primeira tenta 2 WS e a segunda
   4 WS; o comentário reconhece a dúvida. O Ampero define a latência antes de
   subir o clock e confere o readback uma única vez.
3. **MPU cobre só 32 KiB de D2**: o Laika declara 288 KiB de D2 e mapeia apenas
   os primeiros 32 KiB como não-cacheáveis; o `audio_tx_buf` está no início,
   mas os buffers de delay (250 KiB) ficam fora da região. O Ampero cobre
   256 KiB + 32 KiB.
4. **CRS não configurado**: o comentário diz que o HSI48 é auto-calibrado pelo
   CRS, mas nenhum registro do CRS é programado. Para M5 isso precisa ser
   implementado e validado.
5. **PLL3 “exato”**: `PLL3M=25, N=196, FRACN=4980, Q=16` produz 12,287994 MHz,
   não 12,288000 MHz (≈ −0,5 ppm). O Ampero não copia esses valores; a M3 deve
   recalcular para 44,1 kHz e verificar o erro.
6. **DMAMUX1 não habilitado**: o Laika habilita SAI1/DMA2/GPIOE, mas não
   `__HAL_RCC_DMAMUX1_CLK_ENABLE()`; o request `DMA_REQUEST_SAI1_A` passa pelo
   DMAMUX1. A M3 deve habilitar o DMAMUX1 e verificar o request.
7. **`/DISCARD/` de libc/libm/libgcc** no linker do Laika remove `memcpy` e
   `strlen` ainda usados por `usb_descriptors.c`; o linker do Ampero não faz
   isso.
8. **LED PE3 × SAI1_SD_B**: o LED onboard usa PE3, que também é o candidato a
   `SAI1_SD_B` (AF6). Para a M3, o LED precisa mudar de pino ou o RX precisa
   usar outro pino; não foi inventado um pinout.
9. **Falhas de init silenciosas**: o Laika ignora retornos de
   `HAL_SAI_InitProtocol`, `HAL_SAI_Transmit_DMA` e do clock; o Ampero usa
   timeouts e fallback explícito.
10. **Build.log desatualizado e TinyUSB não compilado**: não foi usado como
    evidência de build.

## 5. O que foi deliberadamente mantido do Ampero

- Camada de registradores bare-metal (`registers.h`), sem HAL. A decisão foi
  manter a abordagem A da M1.6.1: uma correção rigorosa de registradores
  resolve o bloqueador com muito menos risco de integração do que introduzir
  STM32CubeH7 no firmware inteiro.
- Mapa de memória: ITCM 64 KiB com janela de overlay em `0x8000`, estado AMP
  em `0x2001B400` (6 KiB), pilha principal de 8 KiB no topo do DTCM, fault
  stack de 4 KiB, scratch de 4 KiB.
- Loader de overlay com CRC-32/SHA-256/descritor/Thumb e a janela NOLOAD.
- Protocolo serial, bancos duplos de parâmetros, self-test, DWT, CAB portátil.
- Pipeline de assets e perfis `complete/priority/local/dev/test`.
- Build CMake/Ninja e o `check_map.py`. Não há duas implementações do motor
  DSP.

## 6. Preparação para M3 (SAI/DMA a 44,1 kHz)

Nada de áudio físico foi implementado na M1.6.1. O material abaixo é a base de
projeto para a M3.

- **Fonte**: HSE 25 MHz. PLL3 com `M=25` (ref 1 MHz), `N=282`,
  `FRACN=1966`, `Q=25` → VCO ≈ 282,24 MHz (faixa larga/média), `PLL3Q =
  11,2896 MHz` (erro ≈ −0,035 ppm). Alternativa com ref 5 MHz: `M=5, N=56,
  FRACN≈3670, Q=25`. Validar contra a RM0433 (PLL3RGE, VCO, jitter).
- **SAI1SEL**: seleciona **PLL3Q**; PLL3P/PLL3R não são roteáveis para o SAI1.
  Confirmar no `RCC_D2CCIP1R`.
- **MCLK**: 256 × 44.100 = 11.289,6 kHz. `BCLK` = 64 × 44.100 = 2.822,4 kHz;
  frame de 64 bits, dois slots de 32 bits. O divisor `MCKDIV` do SAI e a
  relação MCLK/BCLK precisam ser conferidos na RM0433 antes de fixar
  `Mckdiv`/`MckOverSampling`; não copiar o `Mckdiv=1` do Laika sem essa
  conferência.
- **RX**: SAI1 Block B em `SAI_MODESLAVE_RX` + `SAI_SYNCHRONOUS`, frame
  idêntico ao Block A, FS/SCK internos; só `SD_B` é necessário. Candidato
  `PE3` (AF6), que hoje é o LED; verificar no datasheet da placa e no
  schematic antes de usar. **Não inventar pinout.**
- **PCM1808**: precisa de SCKI = 256·fs e BCK = 64·fs; o MCLK do SAI deve
  alimentar SCKI. **PCM5102/PCM5100**: DAC mestre ou escravo, validar a
  relação MCLK/LRCK/BCLK escolhida.
- **Formato**: float32 interno; PCM24/PCM32 convertido nas fronteiras com
  saturação e sem clipping silencioso.
- **Blocos**: 64 frames = 1,451 ms. A interrupção de DMA deve apenas sinalizar
  meio-buffer; o processamento DSP e a troca de parâmetros devem ocorrer na
  fronteira de bloco, com snapshot dos bancos e sem alocação.
- **Sincronismo ADC/DAC**: usar o mesmo MCLK/LRCK derivado do PLL3; medir
  deriva e decidir mestre. Para USB Audio futuro, o feedback assíncrono
  resolve a diferença entre o clock do host e o do SAI.

## 7. Preparação para M5 (TinyUSB / USB Audio)

Reutilizável do Laika:

- HSI48 como clock USB e seleção `RCC_USBCLKSOURCE_HSI48`.
- PA11/PA12 em AF10, PHY FS interno, clock ULPI explicitamente desligado.
- Detector de tensão USB (`HAL_PWREx_EnableUSBVoltageDetector`) e a ordem de
  init.
- `OTG_FS_IRQn` → `tud_int_handler(0)`, prioridade e integração com o loop.
- Estrutura `tusb_config.h`/glue, sem o `#include ".../dcd_dwc2.c"`.

O que **não** serve:

- Os descritores e a configuração são **USB MIDI**, não UAC2.
- UAC2 exige descriptores AC/AS, clock source, IAD, endpoints isócronos,
  feedback assíncrono, buffers de sincronização e tratamento de
  `tud_audio_*`; é trabalho novo da M5.
- CRS não está configurado no Laika e precisa ser implementado/validado.
- O plano de 44,1 kHz, 2×2, PCM24, reamping, monitoramento e feedback
  assíncrono não existe em nenhum dos dois projetos.

## 8. Evidências de compilação/testes

- Firmware `test`: link e `check_map` passam; ver
  [M161_FINAL_REPORT](M161_FINAL_REPORT.md).
- Firmware `priority`: 6 assets locais, link e `check_map` passam.
- Firmware 480 MHz + IWDG: compila e passa `check_map`; **não executado**.
- Testes de host do clock provam a codificação/decodificação do PLL1 e a
  seleção por revisão.
- Nenhum arquivo do Laika foi compilado, copiado ou redistribuído nesta
  entrega.
