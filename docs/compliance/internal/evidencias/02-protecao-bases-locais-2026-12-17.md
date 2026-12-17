# Evidência — Proteção das bases SQLite locais (2026-12-17)

Nenhum dado pessoal é reproduzido neste arquivo.

## 1. Verificação Git

- `git check-ignore -v`:
  - `backend/gasflow.db` → `.gitignore:87:*.db`
  - `whatsapp/data/app.db` → `whatsapp/.gitignore:3:data/`
  - `desktop/data/app.db` → `.gitignore:32:desktop/data/`
- `git ls-files` não lista nenhum `.db`/`.sqlite3` atual; o único binário
  sensível rastreado identificado é `mobile/android/app/debug.keystore`
  (keystore de debug, já registrado em S7).
- Histórico (`git log --all --diff-filter=A -- '*.db' '*.sqlite3'`):
  aparições antigas apenas de `_legado_raiz/gasflow.db` e
  `data/prototype-contacts/app.db`. Não foi feita reescrita de histórico nem
  force push. Avaliar com o responsável se o histórico remoto precisa de
  remediação (rotação de qualquer credencial que tenha estado nesses arquivos).

## 2. Permissões

- Antes: os bancos herdavam ACL do diretório OneDrive, incluindo o grupo
  local `CodexSandboxUsers` com leitura/execução (`RX`).
- Ação: `scripts/security/protect-local-data.ps1` aplicado.
  - Remove herança e concede acesso total apenas ao usuário atual
    (`marcos gas`), `SYSTEM` e `Administrators`.
  - Arquivos: `backend/gasflow.db` (+ `-wal`/`-shm`), `whatsapp/data/app.db`
    (+ `-wal`/`-shm`), `desktop/data/app.db` (quando existe).
  - Diretórios: `backend/gasflow.db.backups`, `whatsapp/data/backups`
    (recursivo).
- Depois (`icacls`): os arquivos listam apenas
  `Administradores:(F)`, `SISTEMA:(F)` e `marcos gas:(F)`. O grupo
  `CodexSandboxUsers` não aparece mais.
- Reversão: `protect-local-data.ps1 -Restore` volta a herdar do diretório pai.

## 3. OneDrive e disco

- O projeto está em `C:\Users\mathe\OneDrive\Desktop\automação zap\GasFlow`.
  Bancos SQLite ativos dentro de pasta sincronizada podem sofrer cópia,
  conflito ou corrupção durante o sync, e a sincronização envia o arquivo para
  a nuvem do provedor. **Não foi movido/renomeado nesta sessão** (regra de
  preservação).
- Plano de transição reversível (documentado em `04-INVENTARIO-BANCOS.md`):
  1. Colocar a pasta de dados local fora do OneDrive (ex.: `%LOCALAPPDATA%`
     ou disco criptografado), com serviço parado.
  2. Copiar o SQLite com `VACUUM INTO`, verificar `PRAGMA integrity_check` e
     contagens (sem imprimir PII).
  3. Apontar `WA_DB_PATH` / `DATABASE_URL` local para o novo caminho.
  4. Manter o arquivo original como reversão por período definido e só então
     remover a sincronização dele, com autorização do responsável.
  5. Backup criptografado em destino controlado.
- BitLocker em `C:`: status consultado = **descryptado / proteção desligada**.
  Não foi ativado nesta sessão para não bloquear a máquina sem plano de
  recuperação. Ação recomendada: habilitar BitLocker (ou criptografia de
  volume equivalente) com chave de recuperação guardada fora do computador.

## 4. O que não foi feito

- Não houve movimentação, renomeação ou exclusão de bancos.
- Não foi possível verificar se o OneDrive já sincronizou esses arquivos para
  a nuvem; verificar no histórico de versões do OneDrive com o responsável.
  Se houver indício de exposição, tratar como incidente (documento `11`).
