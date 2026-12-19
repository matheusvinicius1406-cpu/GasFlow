# GasFlow — Dependency Audit (Onda 1, frente D/E)

**Base:** `main` @ `fa395a2` · PR #104 (`fix/hardening-onda-1`) aberto.
**Método:** leitura dos manifests (`requirements*.txt`, `constraints.txt`,
`package.json` de cada serviço, Dockerfiles) via API do GitHub. Sem
instalação e sem consulta a registry: CVE/versão-mais-recente **não**
foram verificados aqui — isso é papel de Trivy/Dependabot na CI.
**Regra da onda:** nenhuma atualização indiscriminada; nenhuma
dependência nova; Baileys preservado; Ollama nunca obrigatório; nada pago.

Classes: **A** necessária · **B** conveniente · **C** redundante ·
**D** desnecessária (no lugar onde está).

## Resumo executivo

1. **Lockfiles JS existem em todos os serviços** (`package-lock.json` em
   frontend, mobile, whatsapp, desktop, server-app, agent, e2e) e os
   Dockerfiles JS usam `npm ci`. Bom.
2. **Backend Python**: `requirements.txt` é quase todo sem pin, mas o
   Dockerfile instala com `-c constraints.txt` (pins exatos extraídos da
   imagem F3.4.1) sobre `python:3.14-slim` pinado por digest. O risco é
   fora do Docker (dev/CI sem constraints = resolve fresco).
3. **`cryptography`**: declarado `>=42.0.0` em `requirements.txt`, mas
   **ausente das constraints originais** (extraídas antes dela entrar).
   O PR #104 já adiciona `cryptography>=42.0.0` às constraints com o
   aviso correto: **falta o pin exato** (`cryptography==<versão da imagem
   atual>` + transitivos `cffi`/`pycparser`, também ausentes). Não pinar
   `42.0.0` (sem wheel cp314, conforme o próprio PR). Ação: `pip freeze`
   da imagem atual e fechar o pin — não inventar versão aqui.
4. **Pré-releases em produção**: RN CLI `15.0.0-alpha.2` (mobile, pin
   exato) e Baileys `^7.0.0-rc14` (whatsapp, decisão preservada).
   Nenhum outro alpha/beta/rc nos manifests.
5. **Relay é o serviço menos travado**: `requirements.txt` só com pisos
   (`fastapi>=0.110` etc.), sem constraints/lock, `python:3.12-slim` sem
   digest, e `pytest`/`pytest-asyncio` dentro das dependências de
   produção.

## Por serviço

### Backend (`backend/`, Python 3.14, imagem pinada por digest)

| Dependência | Declarado | Classe | Nota |
|---|---|---|---|
| fastapi / uvicorn[standard] / pydantic / starlette (transitiva) | sem pin; constraints: fastapi 0.162.4, uvicorn 0.54.0, pydantic 2.14.3 | A | Núcleo da API. |
| sqlalchemy | `==2.1.6` (pin consciente, comentado) | A | Manter pin até decisão de upgrade com mypy. |
| psycopg2-binary | sem pin; constraints 2.9.13 | A | Driver Postgres. Avaliar psycopg3 só em onda própria. |
| alembic | sem pin; constraints 1.20.1 | A | Migrações. |
| bcrypt | sem pin; constraints 5.0.0 | A | Hash de senha. |
| cryptography | `>=42.0.0`; **sem pin exato nas constraints** | A | Ver item 3 do resumo. Fechar pin via freeze da imagem. |
| python-multipart | `>=0.0.32`; constraints 0.0.33 | A | Upload; piso por advisory, comentado no arquivo. |
| httpx | sem pin; constraints 0.28.1 | A | Cliente HTTP (integrações/testes). |
| redis | sem pin; constraints 8.1.0 | B | Rate limit distribuído opcional; sistema roda sem. |
| prometheus-client | `>=0.26.0`; constraints 0.26.0 | B | `/metrics`. |
| reportlab / qrcode / Pillow | sem pin; constraints 5.1.0 / 8.2 / 13.0.0 | A/B | PDF diário, PIX BR Code/QR. |
| ortools | sem pin; constraints 9.15.6755 | B | VRP/TSP opcional no código (import opcional, comentado); traz numpy/pandas/absl/protobuf para a imagem — peso real, benefício só na otimização de rota. Manter, mas é o maior custo de imagem. |
| tzdata | sem pin; constraints 2026.6 | A | Obrigatório no Windows/exe; inofensivo no Linux. |
| python-dotenv | sem pin; constraints 1.2.4 | B | Conveniência de dev; em produção env vem do compose. |
| pyinstaller | `==6.22.3` em `requirements.txt` | **D na imagem do servidor** | É empacotamento do exe desktop; entra na imagem Docker do backend sem uso. Mover para `requirements-dev.txt` ou arquivo de build desktop — **não feito nesta onda** (mexe no build do exe; precisa de teste no Windows). |
| pandas / numpy (constraints) | 3.1.1 / 2.5.4 | C (transitivas) | Não são diretas; vêm via ortools. Não remover à mão das constraints. |

Dev (`requirements-dev.txt`): pytest, pytest-asyncio, pytest-timeout,
ruff, mypy `==2.4.1` (pin consciente), vulture — todos **B/A de CI**,
corretamente fora da imagem. Pisos sem teto: resolve de CI pode mudar
sozinho; considerar constraints de dev quando a CI quebrar por isso.

### Frontend (`frontend/`, painel React 19.3 / Vite 8.3 / TS 6.0.3)

| Dependência | Versão | Classe | Nota |
|---|---|---|---|
| react / react-dom | ^19.3.0 | A | |
| react-router-dom | ^7.18.4 | A | |
| @tanstack/react-query | ^5.104.1 | A | |
| @tanstack/react-query-devtools | ^5.104.2 em `dependencies` | **D em dependencies** | Devtool em produção aumenta bundle; mover para `devDependencies` (e import condicional) em onda de frontend — frente C, não tocado aqui. |
| axios | ^1.20.0 | B/C | Coexiste com fetch nativo em partes do painel (a confirmar); padronizar um cliente só é onda de frontend. |
| react-hook-form + @hookform/resolvers + zod | ^7.88 / ^5.9.1 / ^4.6.7 | A/B | Formulários/validação. |
| leaflet | ^1.9.4 | A | Mapa (open source, sem custo). |
| recharts | ^3.10.1 | B | Gráficos; pesado — candidato a lazy-load (code-splitting já é achado P2). |
| lucide-react | ^1.57.0 | B | Ícones. Versão difere do server-app (^1.45.0): alinhar quando mexer. |
| tailwindcss 4.3.3 + @tailwindcss/vite, clsx, tailwind-merge, class-variance-authority | — | A/B | Stack de estilo padrão. |
| eslint 10 / typescript-eslint / vitest 5 / testing-library / jsdom | dev | B | CI/dev, fora do bundle. |

Dockerfile: `node:26-slim` (sem digest) → `nginx:alpine` (sem digest,
tag móvel). Recomendação: pin por digest como o backend já faz.

### Mobile (`mobile/`, React Native 0.76.0 / React 18.3.1)

| Dependência | Versão | Classe | Nota |
|---|---|---|---|
| react-native | 0.76.0 (pin exato) | A | |
| @react-native-community/cli + cli-platform-android | **15.0.0-alpha.2** (pin exato) | A, com risco | Alpha em produção. Pin exato contém o risco; sair do alpha exige upgrade coordenado de RN — onda própria com homologação no aparelho. Não atualizar isolado. |
| @react-native/babel-preset / metro-config | 0.76.0 | A | Casados com o RN. |
| @react-navigation/native + native-stack | ^7.0.0 | A | |
| react-native-screens / safe-area-context | 4.4.0 / ^4.11.0 | A | |
| @react-native-async-storage/async-storage | ^2.1.0 | A | |
| react-native-keychain | ^9.2.3 | A | Token em cofre do aparelho. |
| react-native-permissions / geolocation | ^5.6.2 / ^3.4.0 | A/B | Localização do entregador. |
| zustand | ^5.0.0 | B | Estado. |
| jest / babel-jest / testing-library / typescript 5.6 | dev | B | TS atrás do resto (6.0.3) por compatibilidade RN — esperado. |

React 18.3.1 (mobile) × 19.3 (painel/server-app) é divergência
esperada do ecossistema RN 0.76, não redundância a corrigir agora.

### WhatsApp (`whatsapp/`, Node 26, Express 5.3)

| Dependência | Versão | Classe | Nota |
|---|---|---|---|
| @whiskeysockets/baileys | **^7.0.0-rc14** | A (decisão preservada) | RC em produção por decisão do dono. `^` sobre RC: o lockfile é quem segura a versão; conferir que o lock está commitado e `npm ci` é o caminho (Dockerfile usa). Não trocar de motor. |
| whatsapp-web.js | ^1.26.0 | C (rollback) | Motor antigo mantido como rollback (`BUILD_WWEBJS`); `puppeteer.skipDownload` evita baixar Chromium. Remover só quando o rollback for aposentado por decisão explícita. |
| express | ^5.3.0 | A | |
| pino / prom-client / dotenv / qrcode / @hapi/boom | ^10.4 / ^15.1.3 / ^18.0.8 / ^1.5.4 / ^10.0.1 | A/B | Log, métricas, env, QR, erros do Baileys. |
| overrides (body-parser, qs, ws, cross-spawn, extract-zip, unzipper) | pisos de segurança | A | Manter; revisar quando o Baileys sair de RC. |
| eslint/tsx/typescript 6.0.3 | dev | B | |

### Desktop (`desktop/`) e Server-app (`server-app/`, Electron)

| Dependência | Versão | Classe | Nota |
|---|---|---|---|
| electron | ^44.3.0 (ambos) | A | Runtime; acompanhar CVE de Chromium via Dependabot. |
| electron-builder | ^26.15.3 (ambos) | B | Build Windows. |
| electron-log / electron-updater | ^5.4.4 / ^6.8.9 (desktop) | A/B | Log e auto-update do desktop. |
| react/react-dom/lucide-react (server-app) | ^19.3 / ^1.45.0 | A/B | lucide desalinhado do painel (^1.57). |
| vite 8.3 / @vitejs/plugin-react / typescript 6.0.3 | dev | B | Alinhados com o painel. |
| tsx (desktop ^4.20) | dev | B | Testes. |

Achado já conhecido (P2): desktop com fonte compilada + `dist/`
versionado — não é dependência, fica registrado.

### Agent (`agent/`), E2E (`e2e/`), Relay (`relay/`)

| Serviço | Dependências | Classe | Nota |
|---|---|---|---|
| agent | node-html-parser ^6.1.13; dev tsx/typescript 5.8 | A/B | Enxuto. TS 5.8 atrás do padrão 6.0.3 — alinhar em onda de manutenção. |
| e2e | @playwright/test ^1.65.2 (dev) | B | Correto fora de produção. Versão do pacote é `1.0.0-rc.3` (rótulo interno, não dependência). |
| relay | fastapi>=0.110, uvicorn>=0.29, pydantic>=2.6, httpx>=0.27 | A, mal travadas | Só pisos, sem constraints/lock; imagem `python:3.12-slim` sem digest (backend é 3.14 com digest). Recomendação: constraints próprias geradas do ambiente atual + digest. |
| relay | pytest>=8.0, pytest-asyncio>=0.23 em `requirements.txt` | **D em produção** | Teste dentro da imagem do relay. Mover para `requirements-dev.txt` — mudança pequena e segura, mas **não aplicada nesta onda** para não misturar com a frente do relay (segurança do relay é outra frente); fica como recomendação pronta. |

## Imagens base (Docker)

| Serviço | Base | Pin |
|---|---|---|
| backend | python:3.14-slim | **digest** ✔ |
| frontend | node:26-slim → nginx:alpine | tag móvel |
| whatsapp / agent | node:26-slim | tag móvel |
| relay | python:3.12-slim | tag móvel, versão atrás do backend |
| compose dev | postgres:16-alpine, redis:7-alpine | tag maior fixa |
| osrm | ghcr.io/project-osrm/osrm-backend:latest | **`:latest`** — pinar versão/digest quando o OSRM for adotado de fato |

## Recomendações (ordem sugerida, nenhuma executada aqui)

1. Fechar pin exato de `cryptography` (+ `cffi`/`pycparser`) a partir de
   `pip freeze` da imagem atual. (PR #104 já deixou o piso + aviso.)
2. Relay: constraints + digest + pytest fora da imagem.
3. `pyinstaller` fora de `backend/requirements.txt` (build desktop
   próprio), com teste do exe no Windows.
4. `@tanstack/react-query-devtools` para `devDependencies` (frente C).
5. Digest nas imagens base JS/nginx e pin do OSRM (sair do `:latest`).
6. RN CLI alpha: plano de saída junto com upgrade de RN e homologação
   física; nunca update isolado.
7. Baileys RC: manter; reavaliar só quando houver release estável do
   motor, com o rollback wwebjs ainda disponível.
8. Alinhamentos menores (lucide-react, typescript do agent) oportunistas,
   junto de outra mudança no serviço — não abrir PR só para isso.

## O que este audit não prova

- Vulnerabilidades conhecidas (CVE) de cada versão: exige Trivy/
  Dependabot/pip-audit na CI sobre lockfiles e imagem.
- Se o `package-lock.json` de cada serviço está em sincronia com o
  `package.json` (só `npm ci` prova).
- Versões efetivamente rodando no Home Server/desktop (sem acesso).
