# M1.6 — Assets e reprodutibilidade de build

## 1. Princípio

O repositório **não contém** firmware proprietário, payloads extraídos, IRs de
fábrica, chaves ou blobs. Todo payload é gerado localmente a partir do pacote
original presente no checkout (`Components/Effects/ADSP_Algor.c`) ou de um
fixture sintético. Um build sem assets não pode parecer funcional por acidente:
o perfil é explícito e falha no configure quando o conjunto exigido não existe.

## 2. Perfis de build

`dsp-lab/targets/stm32h743/CMakeLists.txt` aceita
`-DAMP_ASSET_PROFILE=<perfil>`:

| Perfil | Assets | Comportamento |
|---|---|---|
| `complete` | AMP 0…54 (55) | exige 55 manifestos+payloads; falha se faltar qualquer um |
| `priority` | AMP 0,2,25,36,47,52 (6) | **padrão**; exige os 6; falha se faltar |
| `local` | lista `-DAMP_ASSET_MODELS=...` | exige os IDs indicados |
| `dev` | o que existir | explícito; permite allow-list vazia e avisa |
| `test` | fixture sintético | **não usa dados proprietários**; gera um overlay de teste |

O diretório de assets gerados fica em
`dsp-lab/targets/stm32h743/build*/generated/assets/`, dentro do build. Dois
perfis podem coexistir em diretórios de build diferentes. O caminho
`targets/stm32h743/assets/` é legado, ignorado pelo Git e não é usado pelo CMake.

### Comandos

```powershell
# Perfil padrão (6 prioritários): requer os payloads locais
python -B dsp-lab/tools/relocate_overlay.py --group AMP --id 0 --strategy itcm `
  --manifest dsp-lab/reports/relocation/manifests/AMP_0.json
# ... repetir para 2,25,36,47,52
cmake -S dsp-lab/targets/stm32h743 -B dsp-lab/targets/stm32h743/build -G Ninja `
  "-DCMAKE_TOOLCHAIN_FILE=$PWD/dsp-lab/targets/stm32h743/toolchain/arm-none-eabi.cmake"
cmake --build dsp-lab/targets/stm32h743/build

# Perfil completo (55)
cmake -S dsp-lab/targets/stm32h743 -B dsp-lab/targets/stm32h743/build-complete -G Ninja `
  "-DCMAKE_TOOLCHAIN_FILE=$PWD/dsp-lab/targets/stm32h743/toolchain/arm-none-eabi.cmake" `
  -DAMP_ASSET_PROFILE=complete
cmake --build dsp-lab/targets/stm32h743/build-complete

# Perfil de teste, sem nenhum asset proprietário
cmake -S dsp-lab/targets/stm32h743 -B dsp-lab/targets/stm32h743/build-test -G Ninja `
  "-DCMAKE_TOOLCHAIN_FILE=$PWD/dsp-lab/targets/stm32h743/toolchain/arm-none-eabi.cmake" `
  -DAMP_ASSET_PROFILE=test
cmake --build dsp-lab/targets/stm32h743/build-test
```

## 3. Fixture sintético

`dsp-lab/targets/stm32h743/test_assets/synthetic_overlay.c` implementa o ABI AMP
com:

- um filtro one-pole por canal, ganho `knob[0]/100`, estado em `0x2001B400`;
- `bypass`/`enable` que devolvem o bloco intacto;
- descritor com `magic 0x5555AAAA`, nome e entradas Thumb.

`dsp-lab/tools/build_synthetic_overlay.py` compila e linka em `0x8000`, extrai
o binário e verifica o descritor. O linker faz `ALIGN(4)` no fim de `.payload`
e o gerador rejeita qualquer tamanho que não seja múltiplo de 4, porque
`amp_load()` rejeita `size & 3`. O payload tem 220 B (219 B de conteúdo + 1 B
de padding), não contém código ou dados de fabricante, e é gerado no configure
do perfil `test`.

O `SELFTEST` do firmware carrega esse modelo (ID `0xFF00`) e valida loader,
`init`, `process`, estado, FPU, clocks, memórias, pilha, DWT e o cabinet
portátil. É a via para qualificar o hardware **sem** assets restritos.

## 4. Arquivos e checksums

O gerador grava `amp_assets_manifest.json` com:

```json
{
  "schema": "ampero-firmware-assets/1",
  "profile": "priority",
  "count": 6,
  "set_sha256": "...",
  "assets": [
    {"model_id": 0, "name": "Tweed Lux", "size": 13408,
     "sha256": "...", "init": 38697, "process": 39569, "patches": 12,
     "parameters": [{"name": "Volume", "max": 100, "default": 33}, ...]}
  ]
}
```

O firmware valida, em tempo de carga, tamanho, CRC-32, SHA-256, magic,
`next`, nome, ponteiros Thumb e limites. O build não publica artifact com
payload.

Assets de entrada esperados (locais, nunca versionados):

| Arquivo | Papel |
|---|---|
| `dsp-lab/reports/relocation/manifests/AMP_<id>.json` | manifesto versionado (auditável) |
| `dsp-lab/build/overlays/AMP_<id>_itcm.bin` | payload relocado local |
| `dsp-lab/build/reports/AMP_<id>_itcm.patches.json` | relatório de patches (opcional) |
| `dsp-lab/reports/relocation/manifests/` | 55 manifestos |

O toolchain é `arm-none-eabi-gcc` (testado 10.3.1) + CMake ≥ 3.20 + Ninja +
Python 3.12+. `arm-none-eabi-objcopy/size/readelf/nm` são necessários.

## 5. O que um build prova

- **Compilar** prova que o código e o conjunto de assets selecionado linkam e
  que o mapa respeita as regiões. **Não** prova que os 55 modelos executam.
- O perfil `test` prova o caminho de carga/execução sem dados proprietários.
- O perfil `priority` prova a presença dos 6; os outros 49 só entram no
  `complete`.
- Um build `dev` com 0 assets é intencionalmente não funcional para `LOAD`
  (allow-list vazia) e reporta `assets:empty` no `INFO`.
- A licença Source Available Non-Commercial da Hotone continua em análise; os
  payloads não são redistribuídos.

## 6. Comandos de verificação

```powershell
python -B dsp-lab/tools/prepare_firmware_assets.py --models priority --profile priority
python -B dsp-lab/tools/build_synthetic_overlay.py `
  --out dsp-lab/build/synthetic/synthetic_overlay.bin `
  --json-out dsp-lab/build/synthetic/synthetic_overlay.json
python -B dsp-lab/tools/prepare_firmware_assets.py --models none `
  --synthetic-json dsp-lab/build/synthetic/synthetic_overlay.json `
  --target-dir dsp-lab/build/test-assets --profile test --require-count 1
python -B -m unittest dsp-lab.tests.test_assets -v
```

O teste `test_strict_profile_refuses_empty_asset_set` prova que um perfil
estrito não emite allow-list vazia.
