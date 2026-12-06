# M01 — Parâmetros e automação

O catálogo preserva nomes, IDs, defaults e limites brutos. Para Tweed Lux os knobs são Volume 33, Tone 60 e Output 50 de fábrica, cada um no domínio inteiro 0–100. São unidades de controle do editor. A relação desses números com dB ou ganho elétrico ainda precisa de medição. Os slots podem declarar max 1, valores discretos ou limites dependentes de Sync. O runtime valida o vetor inteiro antes de escrever os knobs de 16 bits e resolve os casos com múltiplos Sync observados em Trem Jet, Sweep Eko e Trem Eko. [Catálogo](../catalog/algorithms.json) · [Validação](../runtime/parameters.py)

Nomes de apresentação confirmados são expostos por `--describe`. Exemplos incluem Bright `Off/On` em Black Twin, Char `Cool/Hot` em Voxy 30HW TB e as cinco frequências rotuladas em Ampage Classic. Os rótulos têm os valores 0 em diante na ordem declarada pelo MCU. Use `--set Bright=On` ou `--set Volume=70` para aplicar valores antes de init. Os demais controles aceitam o valor bruto, inclusive quando selecionados por nome. O parâmetro `tempo` é o valor de ABI inteiro 0–65535. O laboratório usa 500 por padrão, em concordância com os vetores M0. Bypass é um byte do guest, e a interpretação depende do módulo. [GetParaValDisplayAMP](../../MainMCU/Audio/amp_parameters.c)

O arquivo `automation.json` contém eventos com bloco zero-based e estágio. Eventos no mesmo bloco são aplicados na ordem do JSON antes do processamento. As alterações preservam o estado interno e não chamam init.

```json
[
  {"block": 20, "stage": "AMP", "friendly": {"Volume": 70}},
  {"block": 25, "stage": "AMP", "raw": [33, 60, 50], "tempo": 500},
  {"block": 30, "stage": "AMP", "enabled": false, "bypass": 1},
  {"block": 40, "stage": "AMP", "enabled": true, "bypass": 0}
]
```

Execute o renderizador com `--automation automation.json` sobre um arquivo com pelo menos 41 blocos. No Tweed Lux testado, enable=0 produziu passagem exata. Bypass=1 com enable=1 ainda produziu processamento. O ensaio documenta a diferença sem aplicar bypass adicional no host. [Validação de controles](../reports/m01_controls.json)
