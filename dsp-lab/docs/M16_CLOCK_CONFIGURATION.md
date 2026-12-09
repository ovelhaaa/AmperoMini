# M1.6.1 — Configuração de clock do STM32H743

Este documento substitui a versão M1.6. A implementação efetiva passou a usar o
**HSE de 25 MHz da placa WeAct** como fonte do PLL1, com 400 MHz como perfil
conservador padrão. O HSI de 64 MHz permanece apenas como fallback de
diagnóstico; o plano de 480 MHz é opt-in e continua condicionado à revisão do
silício.

## 1. Fonte de oscilação e placa

A placa alvo é a **WeActStudio MiniSTM32H7xx core board, STM32H743VIT6**
(2 MiB flash, 1 MiB RAM, 8 MiB QSPI flash, 8 MiB SPI flash; sem SDRAM). O
`HSE_VALUE` da placa é 25 MHz. A implementação de referência Laika-Daisy
(commit `c1f55dcaad7bed98a06be0d28598ab224f5f410b`) usa a mesma placa, HSE 25 MHz,
LDO, VOS1, `M=5`, `N=160`, `P=2`, `Q=4`, `R=2` e 400 MHz efetivos. Os
comentários daquele repositório mencionam 480 MHz, mas o código configura
400 MHz; este projeto segue o **código efetivo**, não os comentários.

O HSI de 64 MHz continua disponível para duas finalidades:

- fallback automático quando o HSE não inicia, o PLL não trava, a leitura de
  volta diverge ou qualquer etapa de VOS/FLASH falha;
- perfil explícito `AMP_CLOCK_PROFILE_HSI` para diagnóstico básico em uma placa
  sem cristal.

O HSI **não** é usado silenciosamente no lugar do HSE. Uma execução em HSI tem
`clock_fallback=1` e não pode receber qualificação de desempenho.

## 2. Referências oficiais

- **RM0433 Rev 9**, seção 8 (RCC):
  - entrada do PLL1 (`ref1_ck`): 1 a 16 MHz;
  - VCO largo: **192 a 836 MHz**; VCO médio: 150 a 420 MHz;
  - `PLL1RGE`: `00`=1–2, `01`=2–4, `10`=4–8, `11`=8–16 MHz;
  - `RCC_PLL1DIVR.DIVN1/DIVP1/DIVQ1/DIVR1` = **fator de divisão − 1**;
  - `RCC_PLLCKSELR.DIVM1` = **fator de divisão direto** (1..63).
- **RM0433 Rev 9, Tabela 17** (wait states do FLASH):
  - 200 MHz no AXI em VOS1 → **2 WS** mínimo, `WRHIGHFREQ=10`;
  - 240 MHz no AXI em VOS0 → **4 WS**, `WRHIGHFREQ=10`.
  - O plano de 400 MHz usa 3 WS (um WS extra, conservador).
- **RM0433 Rev 9, seção 9 (PWR)**: `VOS[1:0]` = `00` VOS3, `01` VOS2,
  **`10` VOS1**, `11` VOS0. O `PWR_D3CR_VOS_SCALE1` do firmware é `0x8000`
  (`10`), confirmado contra o header oficial CMSIS e a HAL
  (`PWR_REGULATOR_VOLTAGE_SCALE1 = PWR_D3CR_VOS_1`).
- **ES0392 Rev 16, limitação 2.2.21**: VOS0/480 MHz não está disponível em
  silício revisão Y (`REV_ID 0x1003`); revisão V (`REV_ID 0x2003`) suporta.

### 2.1 Sobre o apontamento de VOS da revisão

O apontamento do CodeRabbit afirmava que `0b10` selecionava VOS2. Essa
afirmação foi verificada contra a RM0433, o header CMSIS `stm32h743xx.h` e a
HAL oficial: `0b10` é **VOS1**; VOS2 é `0b01` (`0x4000`). O código M1.6 já
estava correto nesse ponto. O teste de host agora fixa os três valores
(`VOS0=0xC000`, `VOS1=0x8000`, `VOS2=0x4000`) para impedir regressão, e o
apontamento foi encerrado como **inválido**, com evidência, em vez de alterar
um valor correto.

## 3. Planos implementados

A aritmética pura e a codificação/decodificação dos registradores estão em
[`include/clock_plan.h`](../targets/stm32h743/include/clock_plan.h), compiladas
tanto para o alvo quanto para o teste de host.

### 3.1 Plano padrão HSE 400 MHz (`AUTO`)

| Parâmetro | Valor |
|---|---:|
| Fonte | HSE 25 MHz |
| `DIVM1` (M) | 5 → ref 5 MHz (`PLL1RGE=10`, 4–8 MHz) |
| `DIVN1` (N) | 160 → VCO 800 MHz (faixa larga) |
| `DIVP1` (P) | 2 → PLL1P 400 MHz |
| `DIVQ1` (Q) | 4 → PLL1Q 200 MHz (não usado; USB usa HSI48) |
| `DIVR1` (R) | 2 → PLL1R 400 MHz (não usado) |
| SYSCLK / HCLK | 400 / 200 MHz |
| PCLK1 / PCLK2 / PCLK4 | 100 / 100 / 100 MHz |
| FLASH LATENCY / WRHIGHFREQ | 3 WS / `10` |
| VOS | VOS1 (`0b10`), sem overdrive |
| Revisão | qualquer H743 |

Esse é o plano que `AMP_CLOCK_PROFILE_AUTO` seleciona em **todas** as revisões.
Ele não habilita overdrive automaticamente, porque o proprietário ainda não
executou o plano de 480 MHz no silício.

### 3.2 Plano opt-in HSE 480 MHz

| Parâmetro | Valor |
|---|---:|
| Fonte | HSE 25 MHz |
| M / N / P | 5 / 96 / 1 → VCO 480 MHz / PLL1P 480 MHz |
| Q / R | 10 → 48 MHz / 2 → 240 MHz |
| SYSCLK / HCLK | 480 / 240 MHz |
| PCLK1 / PCLK2 / PCLK4 | 120 / 120 / 120 MHz |
| FLASH LATENCY / WRHIGHFREQ | 4 WS / `10` |
| VOS | VOS0 (`0b11`) + `ODEN=1` |
| Revisão mínima | `REV_ID >= 0x2003` e `< 0x3000` |

Para compilar esse perfil use `-DAMP_CLOCK_ALLOW_480=ON`. Em revisão Y,
desconhecida ou IDCODE inválido, a seleção cai para o plano de 400 MHz e marca
`CLOCK_FLAG_REV_GATED`; o overdrive nunca é habilitado em revisão desconhecida.

### 3.3 Fallback HSI 64 MHz

Se qualquer etapa falhar (HSE, LDO, VOS, FLASH, PLL, switch ou leitura de
volta), o firmware volta para HSI/1, zera os prescalers, usa 2 WS e reporta
`clock_fallback=1` e o motivo (`CLOCK_FALLBACK_HSE`, `_PLL_LOCK`, `_SWITCH`,
`_READBACK`, ...) em `INFO`/`DIAG`. O fallback é sempre mais lento, nunca mais
rápido que o documentado. A qualificação de hardware rejeita qualquer
`fallback_reason != 0`.

## 4. Codificação dos registradores

O defeito principal da M1.6 era tratar os divisores como valores diretos:

```c
/* errado: grava o fator, não o fator − 1 */
RCC_PLL1DIVR = (N << 0) | (P << 9) | (Q << 16) | (R << 24);
```

A implementação M1.6.1 usa uma única função para codificar e outra para
decodificar:

```c
RCC_PLL1DIVR = amp_clock_encode_divr(N, P, Q, R); /* (N-1) etc. */
amp_clock_decode_divr(raw, &n, &p, &q, &r);       /* +1 etc. */
```

O teste de host compara o valor bruto esperado (`0x0103029F` para o plano de
400 MHz) e prova que a codificação antiga decodifica como `N+1/P+1/Q+1/R+1`.
Também testa `PLL1RGE` a partir de `ref_hz` (5 MHz → `10`) e `PLL1VCOSEL=0`
(VCO largo).

## 5. Sequência de inicialização

1. HSI ligado, pronto, `/1`; identificação via `DBGMCU_IDCODE`.
2. Clock do SYSCFG habilitado.
3. HSE ligado (`HSEON`), `HSEBYP=0`, espera `HSERDY` com timeout; se falhar,
   `CLOCK_FALLBACK_HSE` e HSI.
4. Seleção do plano (AUTO → 400; 480 apenas se `AMP_CLOCK_ALLOW_480` e revisão
   suportada; HSI apenas explícito).
5. Verificação do LDO interno (`PWR_CR3.LDOEN`).
6. Tensão: VOS1 → aguarda `ACTVOSRDY`; para 480, `ODEN=1` e `ACTVOS=0b11`.
7. `FLASH_ACR` com a latência do plano, com leitura de volta.
8. PLL1 desligado, `PLLCKSELR` (M + fonte), `PLLCFGR` (RGE/VCOSEL/saídas),
   `PLL1DIVR` codificado, PLL ligado, espera lock.
9. Prescalers D1/D2/D3.
10. `SW=PLL1`, aguarda `SWS` com a **máscara deslocada** (`0x18`, não `3`).
11. Recalcula as frequências **a partir dos registradores** (decodificando
    N/P/Q/R com `+1`) e compara com o plano; qualquer divergência cai no
    fallback.

O defeito de `SWS` da M1.6 era comparar `(CFGR & 0x38)` com `3` em vez de
`0x18`; a espera nunca terminava e o boot caía no fallback. O código agora usa
`AMP_RCC_CFGR_SWS_PLL1_FIELD` e um helper `amp_clock_sws()` testado no host.

## 6. FPU, caches, TCM, MPU, DWT e watchdog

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
- **DWT**: `DEMCR.TRCENA`, `CYCCNT` habilitado, verificado por contagem.
- **IWDG**: desabilitado por padrão; quando `AMP_ENABLE_IWDG=ON`, inicia o
  watchdog **antes** de escrever PR/RLR (o LSI é ligado pelo start), espera os
  flags `PVU/RVU/WVU` com timeout e recarrega. A ordem antiga (esperar antes de
  iniciar) travava o boot.
- **LED**: PE3 ativo em nível baixo. O firmware acende no boot, apaga após o
  self-test e usa padrões de piscada no handler de fault. PE3 também é
  candidato a `SAI1_SD_B`; a M3 deve revisar essa atribuição antes do RX.

## 7. Frequências pretendidas vs. medidas

`g_clock.sysclk_hz`, `hclk_hz`, `pclk*_hz` são **derivados dos registradores**,
não medidos. `INFO` e `DIAG` reportam esses valores, `REV_ID`, `DEV_ID`,
`PLL_M/N/P/Q/R`, `VCO`, `PLL1RGE`, fonte (HSI/HSE), latência, VOS e flags. A
única medição de frequência real seria via MCO/analisador ou timers; não foi
feita. A qualificação não trata frequência calculada por readback como
frequência fisicamente medida.

## 8. Validação executada

- `dsp-lab/tests/native/clock_plan_test.c` (host, GCC): planos HSE 400/HSE
  480/HSI, seleção por revisão, revisão gated, ausência de HSE, codificação e
  decodificação de `PLL1DIVR`, `PLL1RGE`, `PLL1VCOSEL`, SWS, VOS oficial,
  VCO 960 MHz, latência insuficiente, `HCLK` acima do limite e divisores.
- `test_firmware.py` verifica as constantes do header.
- Build ARM com `-Wall -Wextra`, sem warnings; `check_map` passa para o perfil
  `test`.
- **Não executado em hardware.** A frequência real, os wait states e a
  estabilidade do PLL no silício continuam pendentes. O primeiro teste físico
  deve usar o perfil `test` e confirmar `DIAG` (fonte HSE, VOS1, VCO 800 MHz,
  `fallback_reason=0`) antes de qualquer qualificação de desempenho.
