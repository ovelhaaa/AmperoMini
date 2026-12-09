# M1.6 — Continuidade musical de parâmetros

> **M1.6.1:** a métrica foi corrigida (canal direito, DC assinado por canal,
> execução incompleta, bypass e reset explícito). Os números de 55/55 e os
> extremos abaixo são históricos. A M1.6.1 reexecutou os 6 prioritários com
> **6/6** no gate corrigido; consulte
> [M161_FINAL_REPORT](M161_FINAL_REPORT.md) §4.1.

## 1. Objetivo e separação de critérios

Este documento mede o comportamento do **controle em tempo real** (API Python
e, por desenho, os bancos do firmware). Ele é separado da equivalência de
referência: um teste bit a bit contra o overlay original não prova que o
controle é musical, e uma métrica de continuidade não prova que o som é
perceptual ou comercialmente idêntico.

As execuções usam o overlay relocado ITCM e o runtime Unicorn. O firmware usa o
mesmo contrato de bancos duplos, mas a validação definitiva no silício é o
`DIAG.state_crc32` antes/depois de `PARAMS` (pendente).

## 2. Sinais e casos

- silêncio, impulso, seno de baixa amplitude (0,003), seno de alta amplitude
  (0,95), multitom, sweep logarítmico contínuo de 60 Hz a 8 kHz;
- frase “guitarra” determinística (seis harmônicos, envelope de palhetada e
  ruído de palheta), não áudio amostrado;
- atualização de Volume/Gain/Master, Bass, Middle, Treble/Presence e Tone,
  subindo e descendo em passos pequenos;
- atualizações repetidas a cada bloco (≈689 Hz a 44,1 kHz/64), inclusive durante
  silêncio e transientes;
- bypass, reativação, enable/disable;
- reset explícito;
- troca de modelo entre os seis prioritários.

Os mesmos blocos e eventos são aplicados no caminho live e no caminho M1.5
(“aplicar parâmetro + reset completo”), para comparação.

## 3. Métricas e limites

| Métrica | Definição | Limite duro? |
|---|---|---|
| `non_finite` | amostras NaN/Inf | **sim, 0** |
| `state_resets` | hash do DTCM antes/depois do update | **sim, 0** no live |
| `max_boundary_jump` | maior \|y[0]−y[−1]\| na fronteira do bloco de update | indicador |
| `max_boundary_ratio` | salto / p99,9 das diferenças locais | indicador de clique |
| `min_energy_ratio` | RMS pós/pré (4 blocos) | **sim, ≥0,01** |
| `max_dc_step` | \|DC pós−DC pré\| na janela do update (por canal) | **sim, ≤0,25** |
| `max_dc` | maior \|DC\| de bloco | **sim, ≤0,75** |
| `possible_clicks` | salto >0,1 **e** ratio >6 | indicador, não gate |

Justificativa dos limites:

- **0 não-finitos**: qualquer NaN/Inf contamina o bloco e o estado; inegociável.
- **0 resets**: o contrato M1.6 é que `PARAMS` não reconstrói o motor. Um reset
  aparece como mudança do hash de 6 KiB do DTCM.
- **energia ≥1%**: −40 dB em relação ao pré-update. Abaixo disso, um parâmetro
  que não seja mute produziu silêncio/dropout, indicando reset ou bypass
  acidental.
- **DC step ≤0,25**: 0,25 em escala plena é −12 dBFS; um degrau maior que isso
  numa janela de 4 blocos é um artefato de baixa frequência, não uma mudança
  musical típica. O limite não é um critério perceptual.
- **clique**: 0,1 (−20 dBFS) e 6× a diferença local p99,9. É um indicador
  conservador; um degrau de ganho pode ser intencional e ser reportado sem
  reprovar.

## 4. Resultados

Execução completa: `python -B dsp-lab/tools/validate_m16.py --models all
--mode continuity --json dsp-lab/reports/m16_continuity.json`.

- **55/55 modelos** passaram nos gates duros (finitos, sem reset live,
  energia, DC step) na execução registrada.
- **0** resets de estado em updates live; no caminho M1.5 (parâmetro + reset
  completo), **2.612** resets foram medidos. A diferença é a evidência do
  defeito corrigido.
- 3 modelos (AMP:3, 10, 24) usam execução em instrução única por limitação do
  tradutor do Unicorn; a continuidade deles é medida no mesmo modo, com um
  parâmetro, e está identificada no JSON.
- `explicit_reset.state_changed=true` e saída finita em 55/55.
- Atualização durante silêncio: resíduo máximo **0,0**; nenhum modelo injetou
  energia ou NaN.
- Métricas agregadas (todos os sweeps + repeated + transient + bypass):
  - `max_boundary_jump` máximo **4,20** (transição de bypass do AMP:4);
  - `max_boundary_ratio` máximo **40,6** (salto pequeno em sinal quase
    silencioso; o indicador de clique exige também salto >0,1);
  - `max_dc_step` máximo **0,165** (limite 0,25);
  - `min_energy_ratio` mínimo **0,0242** (limite 0,01);
  - `possible_clicks` **0** nos sweeps/repeated/transient; as transições de
    bypass são reportadas à parte.
- `bypass_passthrough_max_error` é reportado por modelo; quando o modelo não
  implementa bypass interno, o erro é grande e isso é documentado, não
  “corrigido” no teste.

Comparação live × reset (Volume, mesmos blocos/eventos):

| Modelo | Salto live | Salto com reset M1.5 | Resets de estado no caminho reset |
|---|---:|---:|---:|
| AMP:4 | 0,0091 | 2,0065 | 9 |
| AMP:47 | 0,0088 | 0,2187 | 9 |
| AMP:50 | 0,0079 | 0,4953 | 9 |
| AMP:52 | 0,0039 | 0,0947 | 9 |

O reset completo produz saltos 10–220× maiores nos casos medidos. Isso é
evidência do defeito corrigido; não é uma promessa de que todo update live é
inaudível.

### 4.1 Bypass e reativação

O bypass é uma comutação seca entre o sinal processado e o seco; o salto medido
pode chegar a 4,20 no AMP:4. **Não** é um reset de estado (0 resets), mas é um
indicador de clique audível. Uma implementação futura deve fazer crossfade de
bypass em ~5–20 ms. A M1.6 mede e documenta; não introduz o crossfade para não
alterar o comportamento recuperado.

### 4.1 Caminho longo descoberto no AMP:4

A varredura de **Bass** no AMP:4 (Jazz Clean) expôs um caminho legítimo de
~255.000 instruções por bloco, contra ~63.000 no valor default — ~4×. O limite
de segurança de 250.000 instruções do runtime antigo abortava o bloco 6. A M1.6
eleva o orçamento de continuidade para 1.000.000 e registra o caso como
`test_amp4_bass_update_exceeds_default_budget`, sem suprimir a medição. No
hardware, esse caminho precisa ser medido com DWT antes de definir o orçamento
de pior caso.

## 5. Arquivos de escuta

`python -B dsp-lab/tools/render_continuity.py --models priority` gera, em
`dsp-lab/build/continuity/`:

- `input_guitar_gain_sweep.wav` (sinal de entrada);
- `amp<id>_gain_sweep_live.wav`;
- `amp<id>_gain_sweep_reset.wav` (comportamento M1.5, para comparação).

Os arquivos usam PCM24 e reportam clipping em
[`m16_continuity_render.json`](../reports/m16_continuity_render.json). AMP:47
clipa no topo do ganho (pico 1,077) — comportamento esperado do modelo, não
normalizado artificialmente.

## 6. Limitações

- Métricas numéricas não provam transparência perceptual; a escuta é necessária.
- O ABI processa 64 frames por chamada; não há teste de taxa de controle abaixo
  de ~689 Hz nem de blocos de 32/128/256 frames sem agregação.
- O update é aplicado na fronteira do bloco do runtime. O overlay pode aplicar
  degraus internos; o teste mede, mas não corrige o modelo.
- Nenhum hardware foi executado; o CRC de estado e os ciclos de update no
  silício continuam pendentes.
