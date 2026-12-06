# M01 — Caracterização DSP do Tweed Lux

O script gera vetores determinísticos a 44,1 kHz e inicializa uma VM separada por estímulo. Mede silêncio, impulso, degrau, DC 0,005, sweep logarítmico 30 Hz–10 kHz, multitom coerente, ruído uniforme com seed 81273, rampa de amplitude, bursts com silêncio posterior e uma matriz de seno com Volume 15/33/70 e pico de entrada 0,02/0,2/0,9. Tone=60 e Output=50. O padrão é 8.192 frames por janela. O seno tem duas janelas, das quais a primeira serve para assentamento. [Ferramenta](../tools/characterize.py)

Pico e contagem acima da unidade usam ambos os canais. RMS e ganho usam L, salvo indicação em contrário. A média mede DC por canal e o RMS de L−R mede diferença estéreo. O multitom reporta 20 log₁₀ da razão das magnitudes de saída e entrada nas frequências excitadas. É uma medida dependente de amplitude, estado e sinal. A rampa e bursts reportam RMS por segmentos; a cauda usa quartos da metade silenciosa. [JSON](../reports/m01_characterization.json) · [CSV](../reports/m01_characterization.csv)

Na janela coerente de seno, o bin 79 corresponde a 425,28 Hz. THD é a raiz da soma quadrática das magnitudes RMS dos harmônicos 2–10 sobre o fundamental, em dB. THD+N usa o RMS residual após subtrair DC e o fundamental ajustado pela FFT, também em dB. Usa janela retangular e toda a banda digital dentro de Nyquist; inclui resíduos de assentamento, produtos não harmônicos e alias nessa janela. Descartar a primeira janela reduz transientes, e o reporte permanece associado a duração e configuração descritas.

| Volume | Pico de entrada | Ganho RMS dB | THD dB | THD+N dB |
|---:|---:|---:|---:|---:|
| 15 | 0,20 | −41,02 | −72,88 | −72,87 |
| 33 | 0,20 | −22,23 | −53,99 | −53,99 |
| 70 | 0,20 | −5,81 | −36,82 | −36,82 |
| 70 | 0,90 | −7,95 | −23,42 | −23,42 |

O pico após o impulso de 0,5 ocorreu no frame 6 e atingiu 0,0181178. Isso é a posição do pico do estímulo definido, não uma estimativa de latência de transporte. A cauda dos bursts caiu de RMS 1,28×10⁻⁵ no primeiro quarto silencioso até zero no último. A variação de ganho e distorção com amplitude dá evidência de não linearidade nesse ensaio. Sag, histerese e arquitetura física continuam hipóteses sem medições isoladas. [Resultados](../reports/m01_characterization.json)
