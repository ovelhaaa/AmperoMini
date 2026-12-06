# Ampero DSP Lab — M0

Laboratório experimental não comercial. A auditoria usa o upstream Hotone, revisão `8c5de8a7c950a4073cf9920bac74971353f2c95c`. O firmware, projetos Keil e pacotes do checkout permanecem intactos.

A Hotone publicou a estrutura do firmware e 248 overlays em um array C. O caminho ativo usa até 247 overlays e uma implementação C de gabinete. O catálogo une 317 seleções do MCU a overlays ou IRs quando a correlação existe. A PoC executou o gate Smart Gate e o amplificador Tweed Lux originais em ambiente Cortex-M7 isolado. A comparação bit a bit foi obtida para uma primitiva de filtro disponível em fonte. A fidelidade dos dois overlays frente ao hardware permanece em aberto.

- [Auditoria e disponibilidade](docs/M00_REPOSITORY_AUDIT.md)
- [Arquitetura de áudio](docs/M00_DSP_ARCHITECTURE.md)
- [Formato binário e Sound Clone](docs/M00_BINARY_FORMAT.md)
- [ABI e memória dos módulos](docs/M00_ALGORITHM_ABI.md)
- [Viabilidade e resultados experimentais](docs/M00_EMULATION_FEASIBILITY.md)
- [Licença](docs/M00_LICENSE_ANALYSIS.md)
- [Catálogo Markdown](catalog/algorithms.md) e [JSON](catalog/algorithms.json)
- [Resultados brutos](catalog/m00_execution.json)
- [Proposta M1](docs/ROADMAP.md)

## Reprodução offline

Execute na raiz do checkout. Ao usar outro checkout compatível, passe `--root /caminho/do/checkout` para a ferramenta de auditoria. As ferramentas leem os arquivos locais, validam limites e imprimem metadados no stdout.

```sh
python -B dsp-lab/tools/audit.py inventory
python -B dsp-lab/tools/audit.py modules
python -B dsp-lab/tools/audit.py catalog
python -B dsp-lab/tools/audit.py markdown
python -B -m unittest discover -s dsp-lab/tests -v
```

O relatório Thumb usa Capstone. A PoC usa o compilador C nativo (`CC`), Zig 0.15.2, Unicorn e pyelftools. A instalação de dependências pode ser feita antes de desconectar da rede.

```sh
python -m venv /tmp/ampero-lab-venv
. /tmp/ampero-lab-venv/bin/activate
python -m pip install capstone==5.0.7 unicorn==2.1.4 pyelftools==0.33 ziglang==0.15.2
python -B dsp-lab/tools/audit.py thumb > /tmp/ampero-thumb.json
python -B -m unittest discover -s dsp-lab/tests -v
AMPERO_LAB_ZIG=python-zig python -B -m unittest discover -s dsp-lab/tests -v
python -B dsp-lab/tools/poc.py --zig python-zig --overlays
```

`thumb` lista intervalos de código candidatos por offset no bloco, literais PC-relative e locais de controle indireto ou não resolvido. Os formatos, limites de inferência e termos consultados estão nos relatórios. A PoC cria somente artefatos de compilação temporários. O JSON de execução armazena hashes e medidas, e o código proprietário é lido diretamente do checkout.
