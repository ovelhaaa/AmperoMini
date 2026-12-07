# M1.6 — Configuração de clock do STM32H743

## 1. Fonte de oscilação

A placa alvo é a **WeActStudio MiniSTM32H7xx core board, STM32H743VIT6**
(2 MiB flash, 1 MiB RAM, 8 MiB QSPI flash, 8 MiB SPI flash; sem SDRAM). O
repositório oficial da placa
([WeActStudio/MiniSTM32H7xx](https://github.com/WeActStudio/MiniSTM32H7xx))
define `HSE_VALUE = 25000000UL` em
`SDK/HAL/STM32H743/01-GPIO/Core/Inc/stm32h7xx_hal_conf.h`, portanto a placa
monta um cristal **HSE de 25 MHz**. A mesma referência não declara SDRAM; o
QSPI/SPI de 8 MiB é flash, não RAM.

O firmware usa o **HSI interno de 64 MHz** como fonte do PLL1. Justificativa:

- é sempre disponível e não depende de o cristal da placa específica estar
  montado/populado ou de o HSE iniciar dentro do timeout;
- o exemplo oficial da própria WeAct para o H743 usa HSI, não HSE;
- o clock do MCU não define a taxa de amostragem do áudio futuro: o codec/SAI
  terá seu próprio MCLK/PLL. Para USB Audio, o PLL1Q de 48 MHz fica disponível;
- o HSI é dividido por 1 (`HSIDIV=0`) e usado como referência do PLL1.

Um plano HSE de 25 MHz é tecnicamente possível (`M=5` → 5 MHz, `N=96` → 480 MHz
VCO, `P=1`), mas não foi habilitado nem testado no silício nesta milestone. Se
for adotado, deve ser um plano explícito com fallback HSI e validação de
`HSERDY`; não substituir o HSI silenciosamente.

## 2. Referências oficiais

- **RM0433 Rev 8**, seção 9 (RCC):
  - entrada do PLL1 (`ref1_ck`): 1 a 16 MHz;
  - VCO largo: **192 a 836 MHz**; VCO médio: 150 a 420 MHz;
  - `PLL1RGE`: `00`=1–2, `01`=2–4, `10`=4–8, `11`=8–16 MHz.
- **RM0433 Rev 8, Table 17** (wait states do FLASH):
  - 240 MHz no AXI em VOS0 → 4 wait states;
  - 200 MHz no AXI em VOS1 → 3 wait states (valor conservador adotado).
- **ES0392 Rev 9, limitação 2.2.20**: VOS0/480 MHz não existe em silício
  revisão Y (`REV_ID 0x1003`); revisão V (`REV_ID 0x2003`) suporta 480 MHz.
- **DM00306681** (nota de aplicação ST): 240 MHz no AXI com VOS0 exige 4 wait
  states.

## 3. Planos implementados

A aritmética pura está em
[`include/clock_plan.h`](../targets/stm32h743/include/clock_plan.h) e é
compilada tanto para o alvo quanto para o teste de host.

### 3.1 Plano de 480 MHz (revisão V ou posterior)

| Parâmetro | Valor |
|---|---:|
| HSI | 64 MHz |
| `DIVM1` (M) | 4 → ref 16 MHz |
| `DIVN1` (N) | 30 → VCO 480 MHz |
| `DIVP1` (P) | 1 → PLL1P 480 MHz |
| `DIVQ1` (Q) | 10 → PLL1Q 48 MHz (reservado para USB futuro) |
| `DIVR1` (R) | 2 → PLL1R 240 MHz (não usado) |
| `PLL1RGE` | `11` (8–16 MHz) |
| `PLL1VCOSEL` | `0` (VCO largo, 192–836 MHz) |
| D1CPRE / HPRE | /1 / /2 |
| SYSCLK / HCLK | 480 / 240 MHz |
| PCLK1 / PCLK2 / PCLK4 | 120 / 120 / 120 MHz |
| FLASH LATENCY / WRHIGHFREQ | 4 WS / `10` |
| VOS | VOS0 (`ODEN=1`) |
| Revisão mínima | `REV_ID >= 0x2003` e `< 0x3000` |

O VCO é **480 MHz**, não 960 MHz. O erro da M1.5 era usar `P=2` com `N=60`,
produzindo 960 MHz; `P=1` mantém o VCO na faixa documentada e entrega os mesmos
480 MHz.

### 3.2 Plano conservador de 400 MHz (todas as revisões)

| Parâmetro | Valor |
|---|---:|
| M / N / P | 4 / 25 / 1 |
| VCO / PLL1P | 400 MHz / 400 MHz |
| Q / R | 8 → 50 MHz / 4 → 100 MHz |
| SYSCLK / HCLK | 400 / 200 MHz |
| PCLK1 / PCLK2 / PCLK4 | 100 / 100 / 100 MHz |
| FLASH LATENCY / WRHIGHFREQ | 3 WS / `10` |
| VOS | VOS1, sem overdrive |
| Revisão | qualquer |

Esse plano é selecionado automaticamente para revisões Y, desconhecidas ou
IDCODE inválido, e pode ser forçado em qualquer placa com
`-DAMP_CLOCK_FORCE_CONSERVATIVE=ON`.

### 3.3 Fallback HSI 64 MHz

Se qualquer etapa falhar (LDO, VOS, FLASH, PLL, switch ou leitura de volta), o
firmware volta para HSI/1, zera os prescalers, usa 2 WS e reporta
`clock_fallback=1` e o motivo em `INFO`/`DIAG`. O fallback é sempre mais lento,
nunca mais rápido que o documentado.

## 4. Sequência de inicialização

1. HSI ligado, pronto, `/1`.
2. Clock do SYSCFG habilitado.
3. Identificação via `DBGMCU_IDCODE` (`DEV_ID`, `REV_ID`).
4. Seleção do plano (AUTO: 480 somente em revisão 0x2xxx; senão 400).
5. Verificação do LDO interno (`PWR_CR3.LDOEN`).
6. Tensão: VOS1 → aguarda `ACTVOSRDY`; para 480, `ODEN=1` e `ACTVOS=0b11`.
7. `FLASH_ACR` com a latência do plano, com leitura de volta.
8. PLL1 desligado, divisores e fonte reescritos, PLL ligado, aguarda lock.
9. Prescalers D1/D2/D3.
10. `SW=PLL1`, aguarda `SWS`.
11. Recalcula as frequências **a partir dos registradores** e compara com o
    plano; qualquer divergência cai no fallback.

## 5. FPU, caches, TCM, MPU e DWT

- **FPU**: CP10/CP11 com acesso total; `FPSCR=0` antes de cada `init` e
  `process`. O ABI original é AAPCS32 hard-float; o firmware usa `fpv5-d16`.
- **Caches**: I-cache e D-cache habilitados após invalidação completa. O
  carregamento do overlay faz `dcache_clean_range` → `DSB` → `ISB` →
  `icache_invalidate_all` → `DSB`/`ISB`. A janela ITCM é non-cacheable; a
  sequência é mantida caso a estratégia mude para AXI.
- **TCM**: ITCM 64 KiB (overlay em `0x8000`), DTCM 128 KiB (estado em
  `0x2001B400`, scratch de self-test em `0x2001CC00`, pilha em `0x2001E000`).
- **MPU**: 7 regiões, `PRIVDEFENA=1`, `HFNMIENA=0`; AXI como write-back
  write-allocate **não-shareable** (single-core), demais SRAM non-cacheable.
- **DWT**: `DEMCR.TRCENA`, `CYCCNT` habilitado, verificado por contagem. Se não
  contar, `status_flags.DWT=0` e o host avisa; nenhum ciclo é inventado.

## 6. Frequências pretendidas vs. medidas

`g_clock.sysclk_hz`, `hclk_hz`, `pclk*_hz` são **derivados dos registradores**,
não medidos. `INFO` e `DIAG` reportam esses valores, `REV_ID`, `DEV_ID`,
`PLL_M/N/P/Q/R`, `VCO`, latência e flags. A única medição de frequência real
seria via MCO/analisador ou timers; não foi feita.

## 7. Validação executada

- `dsp-lab/tests/native/clock_plan_test.c` (host, GCC): planos 480/400/HSI,
  seleção por revisão, rejeição de VCO 960 MHz, latência insuficiente e
  `HCLK` acima do limite. **Passa**.
- `test_firmware.py` verifica a constante `836 MHz`, `N=30`, `P=1` e a ausência
  de 960 MHz no header. **Passa**.
- Build ARM com `-Wall -Wextra`, sem warnings; `check_map` passa.
- **Não executado em hardware.** A frequência real, os wait states e a
  estabilidade do PLL no silício continuam pendentes.
