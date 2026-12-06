# M01 — Relatório final

O laboratório renderizou um WAV estéreo float32 completo pelo Tweed Lux original. O arquivo sintético tem 88.217 frames a 44,1 kHz. A execução fez 1.379 chamadas de bloco, incluindo o bloco final parcial, e produziu os mesmos 88.217 frames no WAV. Duas renderizações deram SHA-256 `990b1f1310751140047ea527c5cd35e29b56e6f6f2a224ecefedbb175bc5f13a` e erro numérico zero. Smart Gate → Tweed Lux executou a mesma entrada em cadeia, com resultado distinto e duração preservada. [Renderizações](../reports/m01_render.json)

## Estabilidade e timings consolidados

Os seis ensaios longos usaram o perfil reduzido C, 20.672 blocos por modelo, com 30,00018 s por execução. DTCM indica o span de leituras e escritas observado, que pode conter lacunas. A pilha indica o pico observado pelo hook de bloco. Não houve acesso à SDRAM nos seis ensaios. RTF é tempo de parede medido dividido pela duração do áudio. A coluna de determinismo indica a duração do teste de repetição disponível. [Relatório de estabilidade](../reports/m01_stability.json)

| ID e modelo | Init / process | Duração de áudio | Mediana / p95 ms | RTF | Span DTCM / stack B | Knobs | Estabilidade e determinismo |
|---|---|---:|---:|---:|---:|---|---|
| AMP:0 Tweed Lux | OK / OK | 30,00018 s | 2,845 / 3,194 | 2,13 | 475 / 192 | 33, 60, 50 | Finito, WAV repetido ×2 e reset + isolamento bit a bit |
| AMP:2 Black Twin | OK / OK | 30,00018 s | 2,835 / 3,875 | 2,43 | 591 / 168 | 35, 50, 60, 33, 70, 0 | Finito, benchmark 96 blocos repetido bit a bit |
| AMP:25 Marshell 800 | OK / OK | 30,00018 s | 2,378 / 4,076 | 2,57 | 543 / 208 | 77, 50, 50, 50, 50, 50 | Finito, um ensaio longo |
| AMP:36 Eddie 51 | OK / OK | 30,00018 s | 3,614 / 4,061 | 2,78 | 699 / 176 | 50, 60, 50, 40, 33, 60 | Finito, benchmark 96 blocos repetido bit a bit |
| AMP:47 Alchemy Pre | OK / OK | 30,00018 s | 1,005 / 1,156 | 0,70 | 368 / 80 | 50, 1, 50, 30, 60 | Finito, pico 1,3651 e benchmark 96 blocos repetido bit a bit |
| AMP:52 Acoustic Preamp 1 | OK / OK | 30,00018 s | 1,306 / 1,427 | 0,91 | 252 / 184 | 80, 70, 55, 50, 50, 50 | Finito, um ensaio longo |
| AMP:24 Soloist 100 Crunch | OK / falha no primeiro bloco | 0 | — | — | Diagnóstico abaixo | 50, 50, 50, 50, 50, 50 | Falha determinística em `0x3126a` |
| AMP:0–54, varredura curta | 55 OK / 54 OK | 6 blocos por sucesso, 4 medidos | Por ID | Por ID | Por ID | Defaults por ID | 54 sem NaN/Inf nos vetores usados |
| NR:0 Smart Gate | OK / OK | 88.217 frames em cadeia | — | — | Ver M00 para isolamento | 20 | Original, regressão M0 e 1.379 blocos em cadeia |

| Frente | Resultado |
|---|---|
| Parâmetros e estado | Atualização Volume 33→70 no bloco 32 sem init, com delta máximo 0,139495. Enable=0 passou o áudio exatamente no Tweed Lux. Reset e duas instâncias intercaladas repetiram 128 blocos com erro zero. Silêncio contínuo de 5,001 s com pico zero. |
| Instrumentação | Guardas rejeitam escrita em código, padding mapeado, stack inválida e destino fora do overlay. Fault contém PC, LR, SP, instrução, acesso e registradores. A mediana do Tweed Lux no benchmark isolado foi 92,487 ms em trace completo e 3,076 ms no reduzido C. |
| CAB | Catálogo disponível. Original bloqueado por contagem incorreta na multiplicação complexa, reproduzida com o objeto CMSIS fornecido. As cadeias com CAB e a resposta ao impulso completo ainda não foram medidas. |
| Sound Clone | Protocolo de 8 KiB e entrada R1 documentados. `VTSI` e a relação do array de 8.840 bytes com clones seguem abertos. Nenhum fixture neural foi enviado. |
| Testes e CI | 20 testes do laboratório e 3 testes originais do empacotador passaram localmente. O workflow contém job rápido e job estendido manual, com dependências fixadas. O job hospedado aguarda publicação e execução no GitHub. |

[Varredura dos 55 modelos](../reports/m01_amp_smoke.json) · [Falha AMP:24](../reports/m01_amp24_fault.json) · [Benchmark](../reports/m01_benchmark.json) · [Controles](../reports/m01_controls.json) · [CAB](M01_CAB_INTEGRATION.md) · [Sound Clone](M01_SOUND_CLONE_INVESTIGATION.md)

## Reprodução exata

Execute a partir da raiz, com ambiente do [README](../README.md). As saídas abaixo ficam locais. Use o comando de setup do Linux para o guard C e os testes de compilação.

```sh
export AMPERO_LAB_NATIVE_GUARD=1
python dsp-lab/tools/characterize.py --demo-input /tmp/ampero-m1-synthetic.wav
python dsp-lab/tools/render.py --input /tmp/ampero-m1-synthetic.wav --output /tmp/ampero-m1-tweed.wav --amp 0
python dsp-lab/tools/render.py --input /tmp/ampero-m1-synthetic.wav --output /tmp/ampero-m1-tweed-repeat.wav --amp 0
cmp /tmp/ampero-m1-tweed.wav /tmp/ampero-m1-tweed-repeat.wav
python dsp-lab/tools/render.py --input /tmp/ampero-m1-synthetic.wav --output /tmp/ampero-m1-nr-amp.wav --nr 0 --amp 0
python dsp-lab/tools/benchmark.py --models priority --blocks 20672 --warmup 0 --trace reduced > /tmp/ampero-m1-stability.json
python dsp-lab/tools/benchmark.py --models all --blocks 4 --trace full > /tmp/ampero-m1-smoke.json
python dsp-lab/tools/benchmark.py --models 0,2,36,47 --blocks 96 --warmup 8 --trace both --repeat > /tmp/ampero-m1-benchmark.json
python dsp-lab/tools/benchmark.py --models 24 --blocks 4 --trace both > /tmp/ampero-m1-24.json
python dsp-lab/tools/characterize.py --csv /tmp/ampero-m1-characterization.csv > /tmp/ampero-m1-characterization.json
python dsp-lab/tools/validate.py > /tmp/ampero-m1-validation.json
python dsp-lab/tools/probe_cab.py
python dsp-lab/tools/probe_clone.py
AMPERO_LAB_ZIG=python-zig AMPERO_LAB_TEST_NATIVE=1 python -B -m unittest discover -s dsp-lab/tests -v
python -B -m unittest discover -s Tools/tests -v
```

## Decisões e limites

A proteção por página sozinha deixou endereços de padding acessíveis e foi complementada por guardas lógicos. O custo do trace de instrução levou à implementação opcional do guard C medido. A falha AMP:24 se manteve com ambos os perfis e com budget aumentado, descartando esse limite como causa imediata. A suposição de que o CAB poderia ligar diretamente contra a biblioteca original foi descartada após o teste de limites. O campo `bypass` isolado não implicou passagem no Tweed Lux. Para os parâmetros, os domínios com Sync foram tratados separadamente e as conversões de apresentação foram limitadas às tabelas verificadas. [Segurança de memória](M01_MEMORY_SAFETY.md) · [Parâmetros](M01_PARAMETER_MAPPING.md)

Áudio e estabilidade referem-se à execução emulada do código original nos sinais registrados. Os ensaios não estabelecem equivalência sonora externa, cobertura dos demais efeitos, acesso a perfis comerciais ou compatibilidade neural. A licença source-available é não comercial e permanece marcada como rascunho. Os resultados armazenados são metadados. Nenhum blob, IR ou WAV foi adicionado aos arquivos distribuíveis do laboratório. [Protocolo físico](M01_HARDWARE_VALIDATION_PROTOCOL.md) · [Licença M00](M00_LICENSE_ANALYSIS.md)

**M2.** Primeiro, medir fidelidade com as capturas definidas no protocolo e resolver os bloqueios AMP:24 e CAB com um segundo backend ou versão de origem confirmada. Depois, reduzir overhead de chamadas em lote e medir latência de cauda antes de colocar um callback de áudio em tempo real. Expandir efeitos por família e manter o baseline offline como referência regressiva. WASM e Cortex-M7 nativo ficam para depois dessas medições. [Roadmap](ROADMAP.md)
