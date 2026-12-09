# GasFlow — Auditoria de Release Engineering e Auto-Update

**Data:** 2026-12-06
**Autor:** IA1 (missão de auditoria — somente leitura)
**Repositório:** `C:\Users\mathe\OneDrive\Desktop\automação zap\GasFlow`
**Branch / HEAD auditados:** `main` / `3a95444178cf7dc1e09d876e8b30b457aa4e4e7b`
**Estado do Git no início e no fim da auditoria:** `M mobile/package.json` (apenas line endings) e `?? mobile/release-notes/1.2.3.md`.

> **Escopo desta entrega:** auditoria e documentação. Nada foi commitado, tagueado, publicado, enviado (push) ou implantado. Nenhum workflow, secret ou arquivo de código compartilhado foi alterado.

---

## 0. Sumário executivo

1. **O pipeline de release nunca publicou nada desde a reescrita da `main`.** As tags `v1.2.0`, `v1.2.1` e `v1.2.2` apontam para commits que **não estão no histórico da `main` atual**. O `ci_gate.py` espera uma run de CI para o SHA da tag; como ela não existe, o job espera 75 minutos e falha. A run do `v1.2.2` falhou exatamente assim (1h15m34s).
2. **O auto-update do Mobile está morto em produção por configuração de hospedagem, não por código.** O manifesto é lido de uma URL fixa do GitHub Pages; o Pages responde **404** porque o repositório é privado. Assets de release privado também não são baixáveis por um aparelho sem autenticação.
3. **O `mobile-release.yml` está tecnicamente correto e bem guardado**, mas nunca rodou (nenhuma tag `mobile-v*`). O APK móvel que existe hoje está anexado ao release **Desktop** `v1.2.1` com o nome genérico `app-release.apk`.
4. **As release notes da 1.2.3 não estão versionadas.** O CI **não falha** por isso: ele degrada silenciosamente para `--generate-notes` e para um changelog genérico de uma linha.
5. **O servidor não sabe a própria versão.** `app_version` existe em `config.py` mas não é lido por nenhum endpoint.
6. **Os espelhos `mobile_version.json` já anunciam 1.2.3/6 sem integridade** (`apk_sha256: null`) apontando para um release que não existe — se esse endpoint estiver no ar, ele oferece uma atualização que não pode ser baixada nem verificada.
7. **Três linhas de versão independentes** (Mobile 1.2.3, Desktop/Frontend/Backend 1.2.1, WhatsApp/Agent 1.1.7) sem matriz de compatibilidade declarada.

---

## 1. Estado real dos workflows

| Workflow | Gatilho | Jobs | Papel | Observação verificada |
|---|---|---|---|---|
| `ci.yml` | PR + push `main` | backend, frontend, whatsapp, mobile, agent, desktop, migrations, trivy | Testes/lint/build | `permissions: contents: read` |
| `mobile-ci.yml` | PR/push `main` em `mobile/**` | mobile (version/typecheck/test), android-debug | Gate do app | `version:check` + `typecheck` + `test` |
| `release.yml` | push de tag `v*` | ci-gate → build-windows → publish | Desktop (electron-builder) | **Sem checagem tag × `desktop/package.json`** |
| `mobile-release.yml` | push de tag `mobile-v*` | preflight → build → release → pages | APK + manifesto | Nunca executado |
| `build-push.yml` | push `main` e tags `v*.*.*` | matrix 4 imagens → ghcr | Imagens Docker | `packages: write` |
| `e2e.yml` | — | E2E | Não faz parte do gate de release | `ci_gate.py` só exige backend/frontend/whatsapp/agent |

### 1.1 `release.yml` (Desktop) — o que ele garante

- `ci-gate` aguarda a run de `ci.yml` para o SHA da tag e exige os jobs **Backend, Frontend, WhatsApp service, Agent** verdes (`REQUIRED_JOBS` em `.github/scripts/ci_gate.py`).
- `build-windows` compila backend com PyInstaller (Python 3.14), instala deps irmãs, compila o instalador com retry de rede (3 tentativas) e publica via `electron-builder --publish always`.
- Pós-publicação confere que `.exe`, `.exe.blockmap` e `latest.yml` existem, que o release **não é draft** e alerta se houver release duplicada para a mesma tag.
- **Não** verifica se a tag corresponde à versão em `desktop/package.json`.

### 1.2 `mobile-release.yml` — o que ele garante (bem projetado)

- `preflight` falha cedo se faltar qualquer um dos 4 secrets de assinatura ou se o Pages não estiver habilitado.
- `build` confere `tag == mobile-v$(version.json).versionName`, bloqueia downgrade comparando com o manifesto publicado, valida assinatura por SHA-256 do certificado (`EXPECTED_SIGNER_SHA256`), confere `applicationId`/`versionCode`/`versionName` via `aapt`, gera o manifesto a partir do APK daquela run e valida com o mesmo parser do app.
- `release` não sobrescreve release existente; `pages` só roda depois de `release` verde.
- **Nunca foi executado** (não existe tag `mobile-v*`, local nem remota).

---

## 2. O problema das release notes (resposta direta)

**Arquivo:** `mobile/release-notes/1.2.3.md`
**Estado:** `??` (untracked). O arquivo é **UTF-8 válido** (bytes `c3 ad` para "í"); a aparência corrompida era apenas codepage do terminal.

Perguntas da missão, respondidas com evidência:

| Pergunta | Resposta |
|---|---|
| Por que não está versionado? | Não há commit que o inclua; só `mobile/release-notes/1.2.2.md` está no `HEAD`. |
| Qual workflow usa as notas? | `mobile-release.yml`, em dois pontos: `build` (linha 186-193, `--changelog-file`) e `release` (linha 234-245, `--notes-file`). |
| Como são encontradas? | Por convenção de caminho: `release-notes/<versionName>.md`. |
| O CI falha, ignora ou publica incompleto? | **Ignora silenciosamente.** Se o arquivo não existe, `build` não passa `--changelog-file` (linha 191) e `release` usa `--generate-notes` (linha 244). Não há erro nem warning. |
| Publica release incompleta? | Sim, no sentido editorial: o corpo da Release e o `changelog` do manifesto ficam genéricos. `generate-manifest.mjs` cai no fallback `"Atualização <versão> do GasFlow Entregador."` (linha 92). |
| Outros arquivos necessários também untracked? | **Sim:** apenas `mobile/release-notes/1.2.3.md`. O `mobile/package.json` modificado é só line-ending (bytes idênticos). |

**Conclusão:** não é um bug de build; é um **risco de qualidade silencioso**. O gate não protege contra "publicar sem notas".

---

## 3. Inventário de versões

| Produto | Fonte de verdade | Versão atual | Observação |
|---|---|---|---|
| Mobile Driver | `mobile/version.json` | **1.2.3 (code 6)**, runtime `gasflow-rn076-1`, canal `stable` | piso `1.2.1` (code 4), Android mínimo 24 |
| Desktop | `desktop/package.json` | **1.2.1** | release publicado mais recente = `v1.2.1` |
| Frontend | `frontend/package.json` | 1.2.1 | |
| Backend | `backend/app/core/config.py` `app_version` | 1.2.1 | **campo morto** (nenhum uso) |
| WhatsApp | `whatsapp/package.json` | 1.1.7 | |
| Agent | `agent/package.json` | 1.1.7 | |

**Tags remotas:** `v1.2.0`, `v1.2.1`, `v1.2.2` (todas existem no remoto). **Releases publicados:** `v1.2.1` (Latest, 2026-10-21), `v1.2.0`, `1.1.6`, `1.1.5`, `1.1.4`, `1.1.3`, `1.1.1`. **`v1.2.2` não tem release** — a run falhou.

**Assets do release `v1.2.1`:**

| Asset | Tamanho |
|---|---|
| `app-release.apk` | 52.836.098 bytes |
| `GasFlow-Desktop-Setup-1.2.1.exe` | 192.188.895 bytes |
| `GasFlow-Desktop-Setup-1.2.1.exe.blockmap` | 199.967 bytes |
| `latest.yml` | 359 bytes |

O APK móvel está no release **Desktop**, com nome genérico — evidência de que o pipeline móvel nunca rodou.

---

## 4. Fluxo de publicação atual

### 4.1 Mobile (pretendido)

```
editar mobile/version.json (versionName/versionCode)
  → npm run version:sync   (gera version.ts, package.json/lock, espelhos)
  → npm run version:check + typecheck + test
  → git tag mobile-vX.Y.Z && git push origin mobile-vX.Y.Z
  → mobile-release.yml
       preflight (4 secrets + Pages)
       build (tag×version, anti-downgrade, assembleRelease, apksigner, aapt, manifest)
       release (gh release create, sem sobrescrever)
       pages (publica mobile/stable.json)
```

### 4.2 Desktop (real)

```
git tag vX.Y.Z && git push origin vX.Y.Z
  → release.yml
       ci-gate (espera CI do SHA da tag: Backend/Frontend/WhatsApp/Agent)
       build-windows (PyInstaller + electron-builder, retry)
       publish (pré-cria release, anexa .exe/.blockmap/latest.yml, valida completude)
```

### 4.3 Server / Home Server

Não há pipeline de release dedicado a "server". Existem:
- `build-push.yml` → imagens `ghcr.io/<owner>/<repo>/gasflow-{backend,frontend,whatsapp,agent}` com tags `latest`, `sha-<commit>`, `vX.Y.Z`.
- Deploy manual por `DEPLOY.md` (`git pull` / imagem nova) e `docker-compose.*.yml`.
- Home Server em WSL (`GasFlow-HS`) com tarefas agendadas `GasFlow Home Server` e `GasFlow Home Server Health`.

---

## 5. Fluxo de auto-update atual

### 5.1 Mobile

- URL fixa em tempo de compilação: `STABLE_MANIFEST_URL = https://matheusvinicius1406-cpu.github.io/GasFlow/mobile/stable.json` e `BETA_MANIFEST_URL` (`mobile/src/logic/updateManifest.ts`).
- Hosts de APK aceitos: `github.com`, `objects.githubusercontent.com`, `githubusercontent.com`, `matheusvinicius1406-cpu.github.io`.
- Decisão: `versionCode` é autoridade; `<=` instalado nunca atualiza; canal `stable` só aceita `stable`; SHA-256 e tamanho (5 MiB–300 MiB) obrigatórios.
- Segunda fonte: `GET /api/v1/mobile/version` no backend, que lê o espelho `mobile_version.json` embutido na imagem.

### 5.2 Desktop

- `electron-updater` com provider GitHub (`electron-builder.yml`), lê `latest.yml` do release.
- `allowDowngrade = false`, `allowPrerelease = false`, `autoDownload = true`, `autoInstallOnAppQuit = true`.
- Checagem 15 s após o renderer carregar e a cada 6 h. Canal configurável por `settings.json` (`latest`/`beta`).

### 5.3 Server

- Não há auto-update de servidor. Atualização é manual (deploy), sem verificação de digest/assinatura no cliente.

---

## 6. Falhas e riscos encontrados

### F1 — [P0] Tags fora da `main` quebram o gate de release

- `git merge-base --is-ancestor` retorna **não** para `v1.2.0`, `v1.2.1` e `v1.2.2`.
- `v1.2.2` → `b617611`, presente em `feat/driver-pro-redesign`, `feat/f8-home-server-ui`, `feat/ai-final-homolog`.
- Run `47380622890` (v1.2.2) falhou em **1h15m34s**; o log repete `tentativa N: run de CI ainda não registrada para b617611adc41` até o timeout de 75 min.
- `archive/main-local-pre-sync-20261127` (2026-10-22, 517 commits atrás) indica reescrita/“sync” da `main` em 2026-11-27, órfãos os tags antigos.
- **Impacto:** nenhum release novo publica; o `latest` do Desktop continua 1.2.1.

### F2 — [P0] Distribuição inalcançável para o cliente final

- `gh api repos/.../pages` → **404** (Pages não habilitado).
- Repositório privado: assets de release não são baixáveis anonimamente; o app não tem token.
- **Impacto:** OTA móvel impossível hoje, mesmo com manifesto válido. Desktop idem para instalações novas/atualizações fora de uma sessão autenticada.

### F3 — [P1] Release notes untracked degradam silenciosamente

Ver seção 2.

### F4 — [P1] `release.yml` não valida tag × versão do Desktop

- `mobile-release.yml` valida (linhas 97-103); `release.yml` não.
- **Risco:** tag `vX.Y.Z` publicando instalador com versão diferente; `latest.yml` passa a mentir e o updater não enxerga a atualização (ou pior, oferece downgrade mascarado).

### F5 — [P1] Servidor não sabe sua própria versão

- `app_version: str = "1.2.1"` em `backend/app/core/config.py:61` é a **única** ocorrência no código — não há endpoint que a exponha.
- **Impacto:** não é possível auditar qual versão de servidor está no ar; requisito “o servidor saiba sua própria versão” não atendido.

### F6 — [P1] Espelhos anunciam versão sem integridade e com URL morta

- `mobile_version.json` (raiz) e `backend/app/presentation/api/mobile_version.json` dizem `1.2.3`/`6` com `apk_sha256: null`, `apk_size_bytes: null` e `download_url` para `releases/download/mobile-v1.2.3/...` (release inexistente).
- `mobile_version.py` aceita `apk_sha256=None` e serve assim mesmo.
- **Impacto:** se o endpoint estiver no ar, o app é convidado a baixar um link 404 sem poder verificar integridade.

### F7 — [P2] Gate de release não cobre Desktop, Mobile nem Migrations

- `REQUIRED_JOBS = ("Backend","Frontend","WhatsApp service","Agent")`.
- **Risco:** release Desktop sai com CI Desktop vermelho; migrations não são gate antes de um release que pode conter mudança de schema.

### F8 — [P2] Adoção do `mobile_version.json` é manual

- O próprio `mobile/docs/RELEASE.md` diz “O CI não faz commit: a adoção é uma decisão do operador”.
- **Impacto:** drift garantido entre o manifesto publicado e o espelho servido pelo backend.

### F9 — [P2] Anti-downgrade do Desktop é só no cliente

- `allowDowngrade=false` protege a instalação, mas não há verificação no CI de `versão nova > versão publicada` (o Mobile tem, linhas 105-120).

### F10 — [P3] `CHANGELOG.md` (118 KB) não é usado por nenhum release

- Desktop usa `--generate-notes`; Mobile usa `--notes-file`/`--generate-notes`.

### F11 — [P3] APK móvel anexado ao release Desktop com nome genérico

- `app-release.apk` no `v1.2.1`; quebra a convenção `GasFlowDriver-<versão>.apk` que o manifesto espera.

---

## 7. Matriz de compatibilidade (estado atual)

| Cliente | Versão | Fonte de update | Piso suportado | Canal | Verificação de integridade |
|---|---|---|---|---|---|
| Mobile Driver | 1.2.3 (6) | `stable.json` (Pages) | 1.2.1 (4) | stable/beta | SHA-256 + tamanho + host |
| Desktop | 1.2.1 | `latest.yml` (Release) | — | latest/beta | blockmap (sha512 interno) |
| Backend | 1.2.1 (não exposto) | manual | — | — | nenhuma |
| WhatsApp/Agent | 1.1.7 | embutidos no Desktop | — | — | — |

**Não existe** contrato declarando qual versão de cliente é compatível com qual versão de backend. A compatibilidade hoje é implícita (mesmo commit/release).

---

## 8. Arquitetura recomendada

1. **Um manifesto por produto, publicado em host público e versionado:**
   - `mobile/stable.json`, `desktop/latest.yml` (já existe) e `server/version.json`.
   - Cada cliente lê **apenas** o manifesto do seu produto.
2. **Fonte única de versão por produto**, com `version:check` no CI (o Mobile já tem; replicar para Desktop/Server).
3. **Gate de release unificado:** exigir CI do SHA **e** validar `tag == versão do produto` para Desktop e Mobile; incluir Desktop e Migrations no `REQUIRED_JOBS`.
4. **Disciplina de tag:** tag só é criada a partir de commit já na `main` (ou o gate passa a aceitar o CI do merge-base, com registro explícito). Sem isso, o gate de 75 min sempre falha.
5. **Distribuição pública:** repositório público **ou** host externo (Cloudflare R2/Pages público) para manifestos e APK/instalador; nunca depender de asset privado.
6. **Servidor expõe `GET /api/v1/version`** (produto, versão, commit, build time, schema/migration head) e `GET /api/v1/updates/{product}`.
7. **Integridade obrigatória:** `apk_sha256`/tamanho nunca nulos no que é servido; endpoint rejeita espelho sem integridade.
8. **Adoção automática do espelho** no CI (commit ou artifact assinado), eliminando o passo manual.

---

## 9. Plano de correções por prioridade

> Nenhuma destas ações foi executada. Todas exigem autorização.

**P0 — desbloqueiam qualquer release**
1. Corrigir a disciplina de tags: recriar/mover as tags para commits da `main` **ou** ajustar `ci_gate.py` para localizar o CI do commit de merge-base e exigir que a tag esteja contida na `main`.
2. Tornar a distribuição alcançável: repositório público ou host público de manifestos/artefatos.
3. Cadastrar os 4 secrets de assinatura Android.
4. Habilitar Pages (Source = GitHub Actions).

**P1 — confiabilidade**
5. Versionar `mobile/release-notes/1.2.3.md` (e falhar o build se a nota da versão não existir).
6. Adicionar checagem tag × `desktop/package.json` no `release.yml`.
7. Implementar `GET /api/v1/version` no backend usando `app_version`.
8. Preencher os espelhos com SHA-256/tamanho reais e URL válida; fazer o endpoint rejeitar espelho sem integridade.

**P2 — robustez**
9. Incluir Desktop, Mobile e Migrations no `REQUIRED_JOBS` (ou gates equivalentes).
10. Automatizar a adoção do `mobile_version.json`.
11. Verificação de “nova versão > publicada” também no Desktop.
12. Assinatura/atestação de imagens Docker (cosign/provenance) e deploy por digest.

**P3 — higiene**
13. Unificar `CHANGELOG.md` com o que é publicado.
14. Padronizar nomes de assets (`GasFlowDriver-<versão>.apk`).

---

## 10. Testes necessários para homologação

1. **Tag fora da main:** criar tag num commit de feature e confirmar que o gate falha **rápido** (não em 75 min) com mensagem acionável.
2. **Tag correta:** tag na `main` → release publica; `latest.yml`/`stable.json` com a versão da tag.
3. **Mobile ponta a ponta:** instalar 1.2.1, publicar 1.2.3, abrir o app e confirmar detecção, download, SHA-256, instalação e preservação de sessão/dados.
4. **Release notes ausente:** confirmar que o build **falha** (após a correção P1) em vez de publicar changelog genérico.
5. **Anti-downgrade:** tentar publicar `versionCode` menor → bloqueado no CI e no app.
6. **Endpoint sem integridade:** espelho com `apk_sha256: null` → endpoint rejeita/omite.
7. **Compatibilidade:** backend novo + cliente antigo abaixo do piso → atualização marcada como obrigatória.
8. **Desktop:** instalar 1.2.1, publicar 1.2.2, confirmar update via `latest.yml`, blockmap e `allowDowngrade=false`.
9. **Falha de rede no download:** app não instala pacote corrompido e oferece nova tentativa.
10. **Migrations:** release com migration nova passa pelo gate de migrations antes de publicar.

---

## Anexo — evidências coletadas (somente leitura)

| Evidência | Comando/observação |
|---|---|
| HEAD | `3a95444178cf7dc1e09d876e8b30b457aa4e4e7b` (`main`) |
| Tags fora da main | `git merge-base --is-ancestor v1.2.0/v1.2.1/v1.2.2 main` → exit 1 |
| Falha v1.2.2 | run `47380622890`, `1h15m34s`, log “run de CI ainda não registrada para b617611adc41” |
| Pages | `gh api repos/.../pages` → HTTP 404 |
| Release latest | `v1.2.1` (2026-10-21), assets `app-release.apk`, `...Setup-1.2.1.exe`, `.blockmap`, `latest.yml` |
| `app_version` morto | única ocorrência em `backend/app/core/config.py:61` |
| Espelhos | `apk_sha256: null`, `apk_size_bytes: null`, URL `mobile-v1.2.3` |
| Release notes | `?? mobile/release-notes/1.2.3.md`; `1.2.2.md` versionado |
| Gate | `REQUIRED_JOBS` sem Desktop/Mobile/Migrations |
