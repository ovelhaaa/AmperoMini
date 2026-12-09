# M1.6 — Orçamento preliminar da cadeia futura

## 1. Premissas

Cadeia alvo:

```text
guitarra → AMP → CAB/IR → Delay → Reverb estéreo → saída
```

Motores futuros citados: **TE-2350** ou **Hydra Tape Engine** (delay) e
**GreyCloud** ou **Earthpedal** (reverb). Nada disso é integrado na M1.6; este
documento estima se o STM32H743VIT6 da WeAct consegue acomodar a cadeia.

- Placa: WeActStudio MiniSTM32H7xx, H743VIT6, 2 MiB flash, 1 MiB RAM interna,
  8 MiB QSPI flash, 8 MiB SPI flash, **sem SDRAM/RAM externa**.
- Taxa primária: 44,1 kHz, bloco nativo de 64 frames (1,451 ms).
- Clock: **400 MHz (HSE, padrão)**; 480 MHz opt-in e revision-gated na M1.6.1.
- Números de AMP: instruções Unicorn, não ciclos M7. Percentuais são estimativas
  com 1 IPC; a faixa com 0,5 IPC está indicada.

## 2. Orçamento de CPU

Bloco de 64 frames a 44,1 kHz = 1,451 ms → **696.480 ciclos** a 480 MHz
(580.400 a 400 MHz).

| Estágio | Evidência | Instruções/bloco | % bloco (1 IPC, 480 MHz) | Faixa 0,5 IPC |
|---|---|---:|---:|---:|
| AMP mediano | medido Unicorn | 54.986 | 7,9% | 15,8% |
| AMP pior default (AMP:19) | medido Unicorn | 106.130 | 15,2% | 30,5% |
| AMP pior estressado (AMP:4, Bass=55) | medido Unicorn | ~255.000 | 36,6% | 73,2% |
| CAB portátil 1024 taps | estimativa algorítmica (~20k flops/bloco) | ~20.000 | ~2,9% | ~5,8% |
| Delay (2 taps + modulação, 1 motor) | **estimativa** | 20.000–60.000 | 3–9% | 6–18% |
| Reverb (rede de delays/FFT) | **estimativa** | 60.000–150.000 | 9–22% | 18–44% |

Cenário conservador: AMP pior default 15% + CAB 3% + delay 9% + reverb 22% ≈
**49%** a 1 IPC. Cenário pessimista: AMP estressado 37% + CAB 6% + delay 18% +
reverb 44% ≈ **105%** — não cabe. A conclusão depende do motor de reverb e de o
AMP permanecer no caminho de 255k. **Medição DWT no hardware é obrigatória**
antes de prometer a cadeia completa.

Meta de engenharia sugerida: manter a cadeia completa abaixo de 75% do bloco
com margem para picos, interrupções e USB.

## 3. Orçamento de memória

RAM interna total: 1 MiB (AXI 512 KiB + D2 288 KiB + D3 64 KiB + DTCM 128 KiB +
ITCM 64 KiB), descontando regiões reservadas.

| Recurso | Capacidade | Uso M1.6 | Disponível futuro |
|---|---:|---:|---:|
| AXI SRAM | 512 KiB | ~74 KiB `.bss` (CAB sintético 43 KiB + protocolo ~27 KiB) + 0,25 KiB `.data` | ~438 KiB |
| D2 SRAM | 288 KiB | 0 | 288 KiB (DMA/áudio/delay) |
| D3 SRAM | 64 KiB | 0 | 64 KiB (DMA) |
| DTCM | 128 KiB | estado 6 KiB, pilha 8 KiB, fault 4 KiB, scratch 4 KiB | ~106 KiB (não DMA) |
| ITCM | 64 KiB | overlay 32 KiB | 32 KiB (código de efeitos) |
| FLASH | 2 MiB | ~89 KiB com 6 assets; ~730 KiB estimados com 55 | ~1,3 MiB |
| QSPI flash | 8 MiB | 0 | assets/IRs/presets (não é RAM) |

### 3.1 Delay

- 1 s estéreo a 44,1 kHz em float32 = `44100 × 2 × 4` = 352.800 B = **344,5 KiB**.
- 2 s estéreo = 705.600 B = **689,1 KiB**.
- 1 s mono = 176.400 B = **172,3 KiB**.

Sem SDRAM, um delay estéreo de 2 s não cabe confortavelmente ao lado de reverb
nos ~438 KiB livres do AXI. Opções:
- delay mono (172 KiB) em AXI/D2;
- delay estéreo de 1 s (345 KiB) em AXI, deixando pouco para reverb;
- usar D2 (288 KiB) + AXI para delay, e reverb em AXI/DTCM;
- reduzir a taxa de delay (ex.: 24 kHz internos) ou usar compressão;
- **não** usar QSPI flash como buffer de áudio (latência/desgaste).

### 3.2 Reverb

Redes de delays modulados (GreyCloud/Earthpedal) costumam usar 8–16 linhas de
delay de 20–100 ms + filtros. Em float32 mono, 100 ms × 44,1k = 4410 amostras
× 4 B = 17,6 KiB por linha; 16 linhas ≈ 282 KiB mono. Em estéreo, o mesmo
conjunto ocupa ≈ 551,3 KiB. Isso compete diretamente com o delay. Um reverb FFT
por convolução precisa de buffers de partição adicionais.

### 3.3 Conclusão de memória

- AMP + CAB + delay mono + reverb moderado: **cabe** nos ~438 KiB do AXI com
  margem apertada, usando D2 para DMA/scratch.
- Delay estéreo longo + reverb denso: **não cabe** sem SDRAM externa ou
  redução de taxa/profundidade. A placa WeAct não tem SDRAM; uma futura revisão
  de hardware ou um board com SDRAM seria necessária.
- O QSPI de 8 MiB serve para assets/IRs, não para delay em tempo real.

## 4. Memória rápida e code placement

- Overlay AMP em ITCM (32 KiB) é o caminho mais determinístico; sobram 32 KiB de
  ITCM para kernels de delay/reverb, se cupirem.
- Estado do AMP em DTCM (6 KiB) é rápido e não-cacheable; o CAB em AXI é
  cacheable.
- Código do firmware em flash com I-cache; funções quentes (FFT/FIR) podem ir
  para ITCM, mas 32 KiB é pouco para um reverb grande.
- Buffers de áudio DMA devem ir para D2/D3/AXI, nunca DTCM/ITCM; se AXI for
  cacheable, usar manutenção de cache ou região non-cacheable.

## 5. DMA, periféricos e conflitos

- SAI/I2S + DMA: usar D2/D3; não há DMA hoje. O codec futuro define MCLK e taxa.
- UART do ESP32-S3: USART1 já usada pelo protocolo de laboratório; uma UART
  dedicada ou a mesma com framing de controle pode ser usada depois.
- QSPI: leitura de assets/IRs; pode competir com acessos de instrução se o
  código estiver no QSPI (não recomendado).
- USB: **HSI48** é o clock USB (não PLL1Q). O PLL1Q do plano de 400 MHz é
  200 MHz e o do plano de 480 MHz é 48 MHz, mas ambos ficam reservados para
  diagnóstico; o CRS/HSI48 precisa ser validado na M5.
- Cache: áudio DMA em AXI exige clean/invalidate por linha; DTCM não é DMA.

## 6. Mono → estéreo

O AMP e a cópia CAB atuais produzem L/R; o CAB portátil duplica o mono. O ponto
natural de transição para estéreo é a saída do CAB (delay/reverb estéreo). Se o
AMP for mono internamente, duplicar antes do CAB evita pagar dois caminhos de
amp. Isso precisa ser confirmado por modelo; a M1.6 não altera o roteamento.

## 7. Amostragem

- 44,1 kHz: taxa dos modelos recuperados e do CAB.
- 48 kHz: não validado; exigiria re-derivação dos filtros/constantes do AMP e do
  CAB. A convolução aceitaria 48 kHz, mas os modelos não são declarados
  independentes da taxa.
- Um futuro codec pode operar a 48 kHz; a cadeia precisa de um plano de
  reamostragem ou de re-derivação. Não assumir que “só trocar o clock” resolve.

## 8. Gargalos arquiteturais

1. ABI de 64 frames: delay/reverb podem preferir blocos maiores; o AMP fixa 64.
2. Sem parâmetro de sample rate no ABI.
3. Troca de modelo reinicializa o estado e pode gerar clique; precisa de
   crossfade/dupla instância em M2.
4. RAM interna limita delay/reverb longos.
5. Medição real de ciclos e memória no silício é o único caminho para confirmar
   o orçamento.
6. ESP32-S3 deve ficar fora do caminho crítico; UART não pode bloquear o áudio.

## 9. Veredito preliminar

O H743 **pode** hospedar AMP + CAB + delay curto + reverb moderado com os
números atuais, desde que o AMP fique no caminho default e a memória seja
cuidadosamente particionada. Uma cadeia com delay estéreo longo e reverb denso
**não** cabe na WeAct sem SDRAM externa. A decisão final depende de medições DWT
no hardware e do consumo real dos motores TE-2350/Hydra/GreyCloud/Earthpedal,
que não foram integrados.
