# M01 — Validação de amplificadores

A varredura roda os 55 IDs convencionais com defaults do catálogo, dois blocos de warm-up e quatro blocos medidos com seno de 431 Hz, amplitude 0,004 à esquerda e 0,625 dessa amplitude à direita. Rodou com trace completo e 250.000 instruções por chamada. Todos inicializaram e 54 concluíram os seis blocos sem falha reportada. O JSON contém parâmetros, métricas, hash, spans, tempo, fault e alvos por ID. A prova curta verifica a ABI nesse estímulo. [Varredura](../reports/m01_amp_smoke.json)

AMP:24 Soloist 100 Crunch falhou no primeiro processamento com `UC_ERR_INSN_INVALID` em `0x3126a`. Capstone decodifica esse PC como `ble #0x3127c`, após `vmrs apsr_nzcv, fpscr` em `0x31266`. O ponto de falha foi o mesmo no trace completo e no reduzido C, em silêncio e com amplitudes constantes de 0,004, 0,35 e 0,97. Aumentar o budget para 1.000.000 e inicializar FPSCR com DN/FZ não mudou o resultado. Não houve diagnóstico de padding ou MMIO nesse caso. A causa ainda pode estar no estado arquitetural, no fluxo do binário ou no tradutor. Nenhuma instrução foi substituída. Para a faixa crunch, AMP:25 Marshell 800 concluiu o ensaio longo. [Diagnósticos](../reports/m01_amp24_fault.json)

## Ensaios contínuos

Cada ID abaixo completou 20.672 blocos consecutivos (30,00018 s), em sequência de amplitude 0,004, 0,35, 0,97 e silêncio, com troca a cada 128 blocos e uma inicialização. Todos produziram valores finitos, saída diferente do estímulo e zero falha de acesso. O Tweed Lux também processou 3.446 blocos de silêncio contínuo em uma execução separada e produziu zero em todos os frames. O teste de reset com outra instância executando em paralelo lógico obteve igualdade de bits e erro absoluto máximo zero em 128 blocos. [Estabilidade](../reports/m01_stability.json) · [Controles](../reports/m01_controls.json)

| AMP | Modelo | Categoria ou papel | Defaults |
|---:|---|---|---|
| 0 | Tweed Lux | Clean inicial de referência | 33, 60, 50 |
| 2 | Black Twin | Clean com Bright discreto | Ver JSON |
| 25 | Marshell 800 | Drive, representante crunch | Ver JSON |
| 36 | Eddie 51 | High Gain | Ver JSON |
| 47 | Alchemy Pre | Bass | Ver JSON |
| 52 | Acoustic Preamp 1 | Pré-amplificador acústico | Ver JSON |

Com volume alterado de 33 para 70 no bloco 32, o maior delta foi 0,139495 em relação ao controle; os primeiros 32 blocos permaneceram idênticos. Ao reabilitar o módulo, a saída voltou a mudar. Alchemy Pre chegou a pico 1,365071, registrado na escala float do guest. Resultados de estabilidade são evidência operacional dos caminhos exercitados. Fidelidade externa e qualidade musical permanecem sem validação. [Controles](../reports/m01_controls.json) · [Estabilidade](../reports/m01_stability.json)
