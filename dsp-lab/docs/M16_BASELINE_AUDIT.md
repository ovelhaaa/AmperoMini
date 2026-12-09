# M1.6 — Auditoria de base

> **M1.6.1:** o plano de clock descrito aqui (`M=4,N=30,P=1` a partir do HSI)
> foi substituído por HSE 25 MHz → `M=5,N=160,P=2` (400 MHz padrão) e
> `M=5,N=96,P=1` (480 MHz opt-in). Consulte
> [M16_CLOCK_CONFIGURATION](M16_CLOCK_CONFIGURATION.md) e
> [M161_FINAL_REPORT](M161_FINAL_REPORT.md).

Data da auditoria: 2026-12-07. HEAD auditado:
`3f76b07fd008b8dec85a4280dc4d855e662dd3dc` (M1.5). Branch de trabalho:
`m1.6-runtime-hardening`.

Este documento registra o que foi **verificado no código e nos dados atuais**,
não o que a M1.5 afirmou. Nenhum hardware STM32H743 estava conectado durante a
auditoria; a qualificação física continua pendente.

## 1. Ambiente reproduzido

| Item | Valor |
|---|---|
| Python | 3.14.0 (Windows) |
| Unicorn | 2.1.4 |
| Capstone | 5.0.7 |
| arm-none-eabi-gcc | 10.3.1 (GNU Arm Embedded 10 2021.10) |
| CMake / Ninja | 4.x / 1.12 |
| Pacote original | `Components/Effects/ADSP_Algor.c` presente |
| Payloads locais | 55/55 gerados por `relocate_overlay.py` (ITCM) |
| Manifestos | 55/55 em `reports/relocation/manifests/` |

## 2. Claims da M1.5 verificados

| Claim | Resultado | Evidência |
|---|---|---|
| 55/55 amplificadores relocados | **VERIFICADO** | 55 manifestos, 55 payloads ITCM; soma de 791 patches; 0 referências críticas não resolvidas |
| Equivalência bit a bit em ITCM e AXI | **VERIFICADO COM RESSALVA** | 52/55 bit-exatos em JIT; 3/55 (AMP:3, 10, 24) exigem execução em instrução única; com *step*, 55/55 |
| Estado DTCM em `0x2001B400` (6 KiB) | **VERIFICADO** | linker, `overlay.c`, `check_map.py`, mapa ELF |
| SDRAM não necessária nos cenários testados | **VERIFICADO** | `m015_sdram.json`, 55/55 sem a janela |
| CAB corrigido e testado | **PARCIALMENTE VERIFICADO** | 19 testes de CAB passam; é uma variante experimental, não o gabinete comercial |
| Firmware compila | **VERIFICADO** | build limpo, `.map` com 10 regiões e 13 seções após a M1.6 |
| Nenhuma execução física | **VERIFICADO** | nenhum ST-Link/STM32 nas portas; apenas Bluetooth e ESP32-S3 (VID 303A) |
| 54 testes passam | **VERIFICADO** | suíte M1.5: 54 testes, 5 skips |

## 3. Divergências encontradas

### 3.1 PLL com VCO de 960 MHz (crítico)

`system.c` configurava `M=4`, `N=60`, `P=2` a partir do HSI de 64 MHz. O VCO
resultante é `64/4 × 60 = 960 MHz`, fora da faixa documentada do PLL1 no
STM32H743: **192 a 836 MHz** (RM0433, RCC; VCO largo). O clock de 480 MHz
reportado era, portanto, derivado de uma configuração inválida. A M1.5 não
mediu o silício e não detectou a violação.

Correção na M1.6: `M=4`, `N=30`, `P=1` → VCO de 480 MHz, SYSCLK 480 MHz; plano
conservador `N=25`, `P=1` → VCO/SYSCLK 400 MHz. Ver
[M16_CLOCK_CONFIGURATION](M16_CLOCK_CONFIGURATION.md).

### 3.2 `amp_set_params()` reinicializava o modelo (crítico para áudio)

No firmware M1.5, `amp_set_params()` chamava `amp_init_with_phase()`, que zera
os 6 KiB de estado DTCM e executa a entrada `init`. Isso é um reset completo a
cada mudança de parâmetro, inaceitável para controle musical contínuo.

O runtime Python já fazia atualização sem reset (`Instance.update`), portanto os
testes de equivalência da M1.5 **não** cobriam o comportamento do firmware.
Correção na M1.6: bancos duplos de parâmetros/controle, publicação atômica,
snapshot por bloco e `amp_set_params()` sem `zero_state`/`init`. Ver
[M16_RUNTIME_HARDENING](M16_RUNTIME_HARDENING.md).

### 3.3 `indirect_targets_equal` falso nos relatórios da M1.5

Os seis full-traces prioritários tinham `bit_exact=true`,
`instructions_equal=true`, mas `indirect_targets_equal=false`. A causa era a
normalização: o código subtraía o delta de base de **todos** os alvos indiretos,
inclusive `RETURN`/buffers absolutos que não se deslocam. Corrigido em
`runtime/differential.py`; a verificação de AMP:0 agora retorna
`indirect_targets_equal=true`. O relatório M1.5 é mantido como evidência
histórica e a discrepância está explicitada em
[M16_FINAL_REPORT](M16_FINAL_REPORT.md).

### 3.4 Cobertura real dos 55 modelos

A matriz M1.5 classifica 55/55 como `RELOCATION_VALIDATED`, mas apenas 52/55
têm `relocated_itcm=true` e `relocated_axi=true` em JIT. Os IDs 3, 10 e 24
dependem de `step_bit_exact`. Isso está documentado no relatório M1.5, porém o
título "55/55 bit a bit" precisa da ressalva "3 em instrução única". A M1.6
mantém a mesma classificação e reporta a distinção em todos os artefatos.

### 3.5 Build de firmware silenciosamente vazio

O `CMakeLists.txt` executava `prepare_firmware_assets.py --models priority
--allow-empty`. Sem payloads locais, o build tinha sucesso com allow-list vazia:
o firmware compilava, mas nenhum `LOAD` funcionava. A M1.6 substituiu isso por
perfis explícitos (`complete`, `priority`, `local`, `dev`, `test`); perfis
estritos falham no configure. Ver
[M16_ASSET_REPRODUCIBILITY](M16_ASSET_REPRODUCIBILITY.md).

### 3.6 Semântica de `reinit` no runtime Python

`Instance.reinit()` reexecuta `init` **sem** zerar o slot DTCM; `Instance.reset()`
cria uma máquina nova (estado zerado). O firmware M1.5, ao contrário, zerava o
slot antes de `init`. A M1.6 separa explicitamente as operações e usa
`reset()` para reproduzir o comportamento antigo de `PARAMS` nas comparações de
continuidade. Ver [M16_RUNTIME_HARDENING](M16_RUNTIME_HARDENING.md).

## 4. O que NÃO foi verificado

- Execução física, clocks medidos, wait states, caches, MPU, FPSCR, ABI no
  silício, DWT real.
- Compatibilidade elétrica do codec/SAI, DMA, USB.
- Modelos 55–59 (Sound Clone), fora do escopo.
- Caminhos internos não exercitados dos overlays continuam sem cobertura
  formal; a matriz de instruções/CFG é a evidência disponível.
- O CAB corrigido não é uma reprodução bit a bit do gabinete comercial.

## 5. Conclusão da auditoria

A M1.5 é reproduzível nos pontos que declara, com duas exceções materiais: a
configuração de clock era inválida e o firmware reinicializava o modelo a cada
parâmetro. Ambas foram corrigidas na M1.6, junto com a normalização do relatório
de alvos indiretos e o build de assets. A qualificação de hardware permanece um
gate separado.
