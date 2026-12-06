# M01 — Renderizador WAVE offline

A CLI aceita RIFF/WAVE PCM16, PCM24 e IEEE float32 a 44.100 Hz, com um ou dois canais. Para WAVE extensível, aceita os mesmos subtipos com bits válidos iguais à largura do contêiner. Mono é duplicado em L e R. Estéreo é preservado no transporte. PCM entra dividido por 32768 ou 8388608. A escala do codec físico não é aplicada. O último bloco recebe zeros e a saída é truncada ao número original de frames. A saída tem dois canais. [Implementação](../runtime/wav.py) · [CLI](../tools/render.py)

Float32 preserva os níveis produzidos, inclusive acima da unidade. PCM24 multiplica por 2²³, arredonda para o inteiro mais próximo com empate para par e limita ao intervalo −8388608 a +8388607. O JSON reporta quantos escalares foram limitados. Ganhos opcionais são fatores lineares explícitos. Não há compensação automática, dither ou normalização. Entradas e saídas não finitas são recusadas.

```sh
python dsp-lab/tools/render.py --list-amps
python dsp-lab/tools/render.py --describe AMP:0
python dsp-lab/tools/render.py --input guitar_di.wav --output tweed_low.wav --amp 0 --params 15,60,50 --format pcm24
python dsp-lab/tools/render.py --input guitar_di.wav --output tweed_high.wav --amp 0 --params 70,60,50
python dsp-lab/tools/render.py --input guitar_di.wav --output black_twin.wav --amp 2
python dsp-lab/tools/render.py --input guitar_di.wav --output eddie_51.wav --amp 36
python dsp-lab/tools/render.py --input guitar_di.wav --output gate_amp.wav --nr 0 --amp 0
python dsp-lab/tools/render.py --list-cabs
```

Use uma gravação própria a 44,1 kHz. Nenhuma DI adequada foi encontrada no checkout. Para testar sinteticamente sem publicar áudio, execute os comandos de reprodução do relatório final. O comando `--cab 0` reporta explicitamente o bloqueio. `--model NR:0` processa o gate isolado. [CAB](M01_CAB_INTEGRATION.md) · [Relatório final](M01_FINAL_REPORT.md)
