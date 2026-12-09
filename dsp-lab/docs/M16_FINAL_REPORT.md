# M1.6 — Relatório final

> **Documento histórico.** A M1.6.1 substitui este relatório para clock
> (HSE 400 MHz padrão, 480 opt-in), CRC do fixture (`0xD5DCFBCB`), gates de
> continuidade e procedimento físico. Consulte
> [M161_FINAL_REPORT](M161_FINAL_REPORT.md). Os valores de continuidade deste
> documento foram produzidos com a métrica antiga (baseline de canal/DC
> defeituoso) e não são comparáveis aos da M1.6.1.

**Status do milestone:** `SOFTWARE_QUALIFIED` · `HARDWARE_READY` ·
`HARDWARE_VERIFIED` **não atingido** (nenhuma execução física).

Data: 2026-12-07. Base: `3f76b07fd008b8dec85a4280dc4d855e662dd3dc` (M1.5).
Branch: `m1.6-runtime-hardening`.

## 1. Resultado verificável

| Resultado | Evidência |
|---|---|
| 55/55 AMP relocados e revalidados | `m16_differential.json`, matriz com 55 modelos |
| 55/55 equivalência bit a bit na validação M1.6 | 52/55 em JIT; 3/55 em instrução única (AMP:3, 10, 24) por limitação do Unicorn |
| 55/55 continuidade nos gates duros | `m16_continuity.json`; 0 resets de estado em updates live |
| 6/6 prioritários com full trace, 128 blocos e `indirect_targets_equal=true` | `m16_priority_full.json`; o falso negativo da M1.5 foi corrigido |
| 791 patches, 0 referências críticas não resolvidas | manifestos versionados |
| Clock corrigido para VCO de 480/400 MHz | `clock_plan.h`, teste de host, build ARM |
| `PARAMS` live sem reset | bancos duplos, teste de host, contrato de fonte, continuidade |
| CAB validado e benchmark de FIR | 21 testes de CAB, `m16_cab_fir_bench.json` |
| Firmware reproduzível com perfis de assets | builds `priority` e `test`, `check_map` |
| Hardware executado | **não** |

## 2. Defeitos corrigidos

1. **PLL inválido (crítico).** A M1.5 usava `M=4,N=60,P=2` → VCO de 960 MHz,
   fora da faixa 192–836 MHz do H743. A M1.6 usa `M=4,N=30,P=1` → VCO de
   480 MHz; plano de 400 MHz para revisão Y/desconhecida; fallback HSI.
2. **Reset em `amp_set_params` (crítico para áudio).** O firmware zerava 6 KiB de
   estado e chamava `init` a cada mudança. Agora publica um snapshot duplo e
   preserva o estado; `RESET` é o caminho explícito.
3. **`indirect_targets_equal` falso.** A normalização subtraía o delta de base
   de alvos absolutos. Corrigida; 6/6 full traces agora passam.
4. **Build de assets silenciosamente vazio.** `--allow-empty` no perfil padrão
   foi removido; perfis estritos falham no configure.
5. **Semântica ambígua de `reinit`.** Documentada e separada de `reset`; a
   comparação M1.5 usa reset completo.
6. **Caminho longo do AMP:4.** Descoberto com Bass=55 (~255k instruções/bloco
   vs ~63k default); o orçamento de continuidade foi elevado para medir, não
   para esconder.
7. **Instrumentação ausente.** Stack high-water, CRC do estado, gerações de
   parâmetros/controle, DIAG e SELFTEST adicionados.
8. **CAB sem fronteira/histórico explícitos.** Testes de histórico FIR de 1024
   taps e continuidade na fronteira adicionados.

## 3. Cobertura exata dos modelos

- AMP 0…54 (55 modelos). Todos têm manifesto, payload ITCM e validação.
- **52** executam em JIT: `m16` completo (2 silêncios + 2 impulsos + 2 senos
  fracos + 2 senos fortes + 2 multitons + 16 sweep + 8 guitarra + 4 ruído +
  2 senos fortes + 2 silêncios), `repeated` (32 blocos com updates), `bypass`
  (40 blocos) e `standard` (16 blocos); os 6 prioritários têm ainda 128 blocos
  contínuos e full trace de 6 blocos.
- **3** (AMP:3, 10, 24) executam em instrução única, com subconjuntos de 8
  blocos para `m16`/`repeated`/`standard` e 20 blocos para `bypass` (alcança a
  transição no bloco 8 e a reativação no bloco 16), por uma limitação do
  tradutor do Unicorn 2.1.4; não é uma falha do binário. O full trace de 6
  blocos não é executado nesses 3.
- Continuidade: 3 parâmetros por modelo (Volume/Gain/Master, Bass, Middle/
  Treble/Presence/Tone) para os 52 em JIT; 1 parâmetro e sequências curtas para
  os 3 em step. Casos: sweep, repeated a cada bloco, silêncio, transiente,
  bypass, reset e troca de modelo entre os 6 prioritários.
- Benchmark: 55/55; 52 com instruções JIT e 3 em step (marcados).

## 4. Números finais

### Validação diferencial

- 55/55 `differential_pass`; 0 falhas; 0 amostras não finitas.
- 6/6 full trace com `bit_exact`, `instructions_equal` e
  `indirect_targets_equal`.
- 3 modelos em step com `bit_exact` nos subconjuntos.
- 791 patches.

### Continuidade

- 55/55 `continuity_pass`; **0** `state_resets` em updates live; **2.612**
  resets no caminho M1.5 (parâmetro + reset completo), o comparativo que prova a
  diferença.
- `silence_max_abs = 0,0`; nenhum NaN/Inf; `min_energy_ratio = 0,0242`
  (limite 0,01); `max_dc_step = 0,165` (limite 0,25); `possible_clicks = 0` nos
  sweeps/repeated/transient.
- Transições de bypass são uma comutação seca: salto máximo 4,20 no AMP:4, sem
  reset de estado. Documentado como indicador de clique; crossfade fica para
  M2.
- WAVs de escuta para os 6 prioritários em `dsp-lab/build/continuity/`.

### Benchmarks (host, não M7)

- 52 modelos JIT: instruções por bloco nativo min 7.100, mediana 54.986, p95
  96.098, máx 106.130 (AMP:19).
- Pior caminho estressado: AMP:4 ~255.000 instruções/bloco.
- Estimativa a 1 IPC/480 MHz: 7,9% mediano, 15,2% pior default, 36,6% pior
  estressado do bloco de 1,451 ms; a 0,5 IPC, dobre. **Estimativa, não medição.**
- CAB portátil 1024 taps: ~4,5 µs/bloco no host x86; FIR direto ~51,5 µs/bloco
  (~11,4× mais lento), benchmark host, não M7.

## 5. Firmware e recursos

| Build | Flash usada | `.text` | `.data` | `.bss` | Assets |
|---|---:|---:|---:|---:|---:|
| `priority` | 89.588 B (4,27%) | 89.572 | 16 | 131.096 | 6 |
| `test` (sintético) | 21.476 B | 21.460 | 16 | 131.096 | 1 |

Mapa: `.amp_state` em `0x2001B400+0x1800`; `.overlay_window` em
`0x00008000+0x8000`; `.stack` em `0x2001E000+0x2000`; `.fault_stack` em
`0x20000000+0x1000`; `.dtcm_scratch` em `0x2001CC00+0x1000`; `s_cab_state`
43.284 B no AXI. `check_map` passa. Sem heap. Stack high-water é reportado no
`DIAG`; no silício ainda não medido.

## 6. Assets e reprodutibilidade

Perfis `complete`/`priority`/`local`/`dev`/`test`; fixture sintético de ~219 B
sem dados proprietários; manifesto `amp_assets_manifest.json` com SHA-256,
tamanho, init/process, patches e metadados de 15 parâmetros. Perfil estrito
falha no configure se faltar asset. Nenhum payload/IR é versionado ou
redistribuído.

## 7. Testes realmente executados

| Comando | Resultado |
|---|---|
| `python -B -m unittest discover -s dsp-lab/tests -v` | **69 testes, 0 falhas, 5 skips** (2 de firmware por env, 1 de Zig, 2 opt-in) |
| `python -B -m unittest dsp-lab.tests.test_cab -v` | 21/21 |
| `python -B dsp-lab/tools/validate_m16.py --models all --mode differential` | 55/55 |
| `python -B dsp-lab/tools/validate_m16.py --models all --mode continuity` | 55/55 |
| `python -B dsp-lab/tools/validate_relocation.py --models priority --extended` | 6/6, full trace e `indirect_targets_equal=true` |
| `python -B dsp-lab/tools/validate_stm32.py --self-test` | 9/9 |
| `python -B dsp-lab/tools/benchmark_m16.py --models all` | 55/55 |
| `python -B dsp-lab/tools/cab_fir_bench.py` | executado |
| CMake/Ninja `priority` e `test` + `check_map.py` | PASS |
| `python -B dsp-lab/tools/validate_stm32.py --synthetic-json ...` | referência offline gerada |
| `python -B dsp-lab/tools/m16_summary.py` | sumário machine-readable |

Os 5 skips são condicionais: `AMPERO_LAB_TEST_FIRMWARE=1` (2, executados à
parte com sucesso), `AMPERO_LAB_ZIG` (1), guard nativo opt-in (1) e `ar` para o
probe CMSIS (1).

O workflow `.github/workflows/dsp-lab.yml` também foi executado no GitHub
Actions via `workflow_dispatch` (run `47853582474`): job **tests** e job
**firmware** concluíram com sucesso; o job estendido não foi solicitado.

## 8. Testes de hardware pendentes

Nada foi gravado ou executado no STM32H743. Pendentes:

- boot e `DIAG`/`SELFTEST` no silício (perfil `test`, sem assets restritos);
- clock real: 480/VOS0 em rev V ou 400/VOS1 em rev Y; VCO, 4/3 WS, `ACTVOS`,
  fallback, jitter;
- ABI: pilha, FPSCR, Thumb, retorno, alinhamento;
- ciclos DWT de `init`/`process`/`PARAMS`, incluindo o caminho de 255k do AMP:4;
- preservação do `state_crc32` no `PARAMS` real;
- 55 modelos no hardware, depois CAB/IR;
- SAI/DAC/ADC, DMA, caches, USB.

O procedimento e os critérios estão em
[M16_HARDWARE_QUALIFICATION](M16_HARDWARE_QUALIFICATION.md). A promoção a
`HARDWARE_VERIFIED` exige os JSONs de uma execução física anexados.

## 9. Incertezas remanescentes

- Unicorn não é silício: 3 modelos dependem de step e o comportamento no M7
  pode divergir em caches/wait states.
- O clock é derivado de registradores, não medido.
- O caminho de 255k instruções não foi convertido em ciclos M7.
- O CAB comercial não é reproduzido bit a bit; parâmetros de microfone/tom não
  têm mapeamento perceptual validado.
- 48 kHz não é suportado/validado.
- Delay/reverb futuros não foram integrados; o orçamento de memória mostra que
  uma cadeia longa estéreo não cabe sem SDRAM externa.
- Licença Source Available Non-Commercial da Hotone continua em análise.

## 10. Recomendação para M2

1. Gravar o firmware `test` e rodar `DIAG`/`SELFTEST`/`validate_stm32.py`.
2. Confirmar clock e ABI no silício; medir DWT dos 6 prioritários.
3. Medir o caminho longo do AMP:4 e definir o orçamento de pior caso.
4. Repetir os 55 no hardware; publicar matriz com ciclos reais.
5. Levar o CAB ao hardware e decidir CMSIS-DSP FIR × particionado com medição.
6. Só então SAI/DAC/ADC/DMA e USB Audio.
7. Delay/reverb: começar por um motor mono curto; memória externa é necessária
   para cadeia estéreo longa.

## 11. Critérios de aceitação

| Gate | Status |
|---|---|
| Testes de referência M1.5 continuam passando | **SIM** |
| 55 modelos contabilizados | **SIM** |
| Inconsistências de validação resolvidas/documentadas | **SIM** |
| `PARAMS` não reinicializa o estado | **SIM (host/fonte); silício pendente** |
| Continuidade implementada e passando | **SIM (55/55)** |
| CAB documentado/testado | **SIM** |
| Clock corrigido e justificado | **SIM (host/build); silício pendente** |
| Firmware reproduzível | **SIM** |
| Requisitos de assets explícitos | **SIM** |
| Memória auditada | **SIM** |
| Benchmark operacional | **SIM (host/DWT no firmware)** |
| Sem novas questões críticas de tempo real | **SIM no escopo auditado** |
| Execução física | **PENDENTE** |

**Conclusão:** `SOFTWARE_QUALIFIED` e `HARDWARE_READY`. Não é
`HARDWARE_VERIFIED`.

## 12. Comandos exatos

```sh
# dependências
python -m pip install -r dsp-lab/requirements.txt

# payloads locais (55)
for id in $(seq 0 54); do
  python -B dsp-lab/tools/relocate_overlay.py --group AMP --id "$id" \
    --strategy itcm --manifest "dsp-lab/reports/relocation/manifests/AMP_$id.json"
done

# validação M1.6
AMPERO_LAB_NATIVE_GUARD=1 python -B dsp-lab/tools/validate_m16.py \
  --models all --mode differential --json dsp-lab/reports/m16_differential.json
AMPERO_LAB_NATIVE_GUARD=1 python -B dsp-lab/tools/validate_m16.py \
  --models all --mode continuity --json dsp-lab/reports/m16_continuity.json
AMPERO_LAB_NATIVE_GUARD=1 python -B dsp-lab/tools/validate_relocation.py \
  --models priority --blocks 16 --long 128 --extended \
  --json dsp-lab/reports/m16_priority_full.json

# benchmarks
AMPERO_LAB_NATIVE_GUARD=1 python -B dsp-lab/tools/benchmark_m16.py \
  --models all --blocks 8 --json dsp-lab/reports/m16_benchmark.json
python -B dsp-lab/tools/cab_fir_bench.py

# firmware
python -B dsp-lab/tools/prepare_firmware_assets.py --models priority --profile priority
cmake -S dsp-lab/targets/stm32h743 -B dsp-lab/targets/stm32h743/build -G Ninja \
  "-DCMAKE_TOOLCHAIN_FILE=$PWD/dsp-lab/targets/stm32h743/toolchain/arm-none-eabi.cmake"
cmake --build dsp-lab/targets/stm32h743/build
python -B dsp-lab/tools/firmware_report.py --build dsp-lab/targets/stm32h743/build
cmake -S dsp-lab/targets/stm32h743 -B dsp-lab/targets/stm32h743/build-test -G Ninja \
  "-DCMAKE_TOOLCHAIN_FILE=$PWD/dsp-lab/targets/stm32h743/toolchain/arm-none-eabi.cmake" \
  -DAMP_ASSET_PROFILE=test
cmake --build dsp-lab/targets/stm32h743/build-test

# testes
AMPERO_LAB_NATIVE_GUARD=1 python -B -m unittest discover -s dsp-lab/tests -v
python -B dsp-lab/tools/validate_stm32.py --self-test
python -B dsp-lab/tools/m16_summary.py
```

## 13. Níveis de evidência

| Nível | O que foi feito |
|---|---|
| Análise estática | 55 overlays, 791 patches, manifestos |
| Execução original em Unicorn | 55 modelos, sequências M1.6 |
| Execução relocada em Unicorn | 55 modelos, ITCM, estado e full trace prioritário |
| Continuidade | 55 modelos, métricas e WAVs |
| Compilação ARM | `priority` e `test`, `check_map` |
| Execução física | **não realizada** |

## 14. Entrega

A implementação está no branch `m1.6-runtime-hardening`, em um único pull
request. O merge não foi feito automaticamente. O corpo do PR deve apontar para
este relatório, para a auditoria e para os JSONs de resultados.
