# Fase M2.31 — Homologação Android (Driver App)

**Data da execução:** 27/11/2026
**Aparelho-alvo:** Samsung Galaxy S10 (SM-G973F), Android 12 / SDK 31, arm64-v8a
**Package:** `com.gasflowdriver`
**Versão:** `1.2.2` / `versionCode 5`

> Escopo cumprido nesta execução: toolchain identificada e montada, build de
> **release** executado, APK **gerado, assinado e verificado** (package,
> versionCode, assinatura, bundle Hermes). Roteiro de homologação preparado.
> **Nenhum teste no aparelho real foi executado** — esta execução roda em
> ambiente cloud sem acesso ao S10 nem a `adb` do dispositivo. O item
> "homologação" segue **pendente de execução manual**.

> **Atualização de 27/11/2026 — Parte B (§11 em diante):** revisão de segurança
> pedida pelo briefing M2.31. Nenhuma instalação, desinstalação ou alteração foi
> feita no aparelho. O S10 **não está conectado** a esta máquina (ADB presente,
> zero dispositivos), portanto a comparação de assinatura com o app instalado
> **não pôde ser medida no aparelho** — a divergência descrita é inferida da
> documentação de release. Leia a §11 antes de qualquer tentativa de instalação.

---

## 1. Preservação do worktree

| Item | Estado |
| --- | --- |
| Branch | `freebuff/e0ae90e3c1d81f4e069b1d8b` (worktree isolado) |
| `git status` antes | limpo |
| `git status` depois | limpo (nenhum arquivo versionado alterado) |
| Commit/push/merge | **nenhum** (não autorizado) |
| Backend / Desktop / Server / infra | **não tocados** |
| Arquivos gerados | apenas *gitignored* (`local.properties`, `keystore.properties`, `*.keystore`, `android/app/build/`) |

`mobile/android/gradlew` estava com modo `644` no clone (não executável). Foi
feito `chmod +x` **apenas para o build** e o modo foi **restaurado para 644** no
fim, mantendo a árvore limpa. Quem for buildar precisa repetir `chmod +x gradlew`.

---

## 2. Toolchain encontrada / montada

Nada de JDK ou Android SDK estava presente no ambiente; ambos foram instalados
em diretório **de usuário** (sem root, sem alterar configuração global).

| Componente | Versão / caminho | Situação |
| --- | --- | --- |
| JDK | Temurin **17.0.21.1** — `~/tools/jdk17` | instalado (exigência do AGP 8.6 / RN 0.76) |
| Gradle | **8.10.2** (wrapper do repo, `gradle-8.10.2-all.zip`) | baixado pelo wrapper |
| Android Gradle Plugin | **8.6.0** (via `@react-native/gradle-plugin`) | ok |
| Kotlin | **1.9.24** (`android/build.gradle`) | ok |
| Android SDK | `~/Android/Sdk` (`ANDROID_HOME`) | instalado |
| Platform | **android-35** (`compileSdk 35`) | instalado |
| Build Tools | **35.0.0** | instalado |
| Platform Tools (adb) | 37.0.3 | instalado |
| NDK | **26.1.10909125** (declarado; baixado automaticamente pelo AGP) | ok |
| Node.js | v24.22.1 | já existente |

Variáveis usadas no build (somente na sessão do comando):

```bash
export JAVA_HOME="$HOME/tools/jdk17"
export ANDROID_HOME="$HOME/Android/Sdk"
export TMPDIR="$HOME/tmp"        # ver "gotcha" abaixo
export PATH="$JAVA_HOME/bin:$ANDROID_HOME/platform-tools:$PATH"
```

`mobile/android/local.properties` (gitignored) recebeu `sdk.dir=~/Android/Sdk`.

### Gotcha de ambiente (não é bug do projeto)

O primeiro `assembleRelease` falhou em `:app:createBundleReleaseJsAndAssets`:

```
error EACCES, Permission denied: '/tmp/metro-cache/05'
```

`/tmp/metro-cache` é compartilhado entre chats desta VM e pertence a outro
usuário; o Metro tenta limpá-lo no boot e recebe `EACCES`. Contornado com
`TMPDIR` próprio — **nenhuma alteração no repositório**. Em máquina local esse
erro não aparece.

---

## 3. Build executado

```bash
cd mobile/android
./gradlew assembleRelease --no-daemon --stacktrace
# BUILD SUCCESSFUL in 4m 19s — 324 actionable tasks: 306 executed, 18 up-to-date
```

Configuração aplicada: `newArchEnabled=false`, `hermesEnabled=true`,
`reactNativeArchitectures=armeabi-v7a,arm64-v8a,x86,x86_64`,
`minifyEnabled=false` (como no repo), `versionName`/`versionCode` lidos de
`mobile/version.json` em tempo de build (fonte única).

### Assinatura

O repositório **não contém** a keystore de produção (por desenho —
`keystore.properties` e `*.keystore` são gitignored; o build de release falha
sem ela, nunca cai na debug key). A keystore de produção é segredo de
administrador e não estava disponível nesta execução.

Para gerar um artefato instalável **sem** expor segredo, foi criada uma keystore
**de homologação** local (gitignored, senha aleatória gerada na hora, gravada
somente em `mobile/android/keystore.properties`, que não entra no APK nem no
repositório):

| Campo | Valor |
| --- | --- |
| Certificado (DN) | `CN=GasFlow Driver Homologation, O=GasFlow, L=Homolog, C=BR` |
| Algoritmo | RSA 2048 / SHA256withRSA |
| SHA-256 do certificado | `55:18:DE:79:F1:32:5F:9C:36:AA:89:38:CD:1D:20:58:48:42:22:8C:BD:05:FA:53:8B:AE:23:1B:03:77:99:9B` |
| Esquemas | APK Signature Scheme **v2** (v1/v3 ausentes) |

> **Isto NÃO é o certificado de produção.** O certificado de release esperado
> (documentado em `mobile/android/BUILD.md`) é
> `47:10:07:3C:…:6B:D7:0C`. Consequência prática no S10, que já roda a 1.2.1
> assinada com a chave de produção: **este APK não atualiza por cima** —
> `INSTALL_FAILED_UPDATE_INCOMPATIBLE`. Para instalar é preciso desinstalar a
> versão atual (perde sessão, consentimento LGPD e fila offline) **ou** buildar
> com a keystore de produção. Ver `docs/mobile/MOBILE-DEPLOY.md` §1.

---

## 4. Artefato

| Item | Valor |
| --- | --- |
| Arquivo | `mobile/android/app/build/outputs/apk/release/GasFlowDriver-1.2.2-vc5-homolog.apk` |
| Original do Gradle | `mobile/android/app/build/outputs/apk/release/app-release.apk` |
| Tamanho | 52.911.390 bytes (50,5 MiB) |
| **SHA-256** | `4be27e48696135e3b39ad81920f188e8cdac4555ca1f92a01d3403e876a45855` |

Verificações feitas **no arquivo final** (`aapt2` + `apksigner` da build-tools 35.0.0):

| Verificação | Resultado |
| --- | --- |
| `package` | `com.gasflowdriver` — **confere** |
| `versionCode` / `versionName` | `5` / `1.2.2` — **confere** com `mobile/version.json` |
| `minSdkVersion` / `targetSdkVersion` | `24` / `34` — compatível com Android 12 (SDK 31) |
| ABIs nativas | `arm64-v8a`, `armeabi-v7a`, `armeabi`, `x86`, `x86_64` (S10 = arm64-v8a) |
| Bundle JS | `assets/index.android.bundle` presente — 1.227.024 bytes (Hermes bytecode) → **não é bundle solto nem APK de dev** |
| `apksigner verify` | `Verifies` (v2), 1 assinante |
| Vazamento de segredo | nenhum `.keystore`/`.jks`/`keystore.properties`/`.env` dentro do APK; bundle sem chave privada |

O APK de release empacota o bundle Hermes e **não** depende de Metro/dev server.

---

## 5. Testes automatizados executados nesta execução

| Checagem | Comando | Resultado |
| --- | --- | --- |
| Suíte mobile | `npm test` | **203 testes, 203 pass, 0 fail**, 23 arquivos |
| Typecheck | `npm run typecheck` | exit 0 (sem erros) |
| Drift de versão | `npm run version:check` | `OK — 1.2.2 (5) sincronizado` |
| Dependências | `npm ci` | exit 0 (lockfile preservado) |

> **Divergência registrada:** o briefing cita **221 testes aprovados**; a suíte
> deste worktree executa **203** (23 arquivos em `mobile/tests/`). Não houve
> falha nem teste pulado — a diferença é de contagem de origem anterior, não de
> regressão deste build. Nenhum teste foi adicionado, removido ou enfraquecido.

---

## 6. Roteiro de homologação (Galaxy S10)

Pré-condições no aparelho: APK instalado, Home Server acessível na mesma rede
WiFi, credencial de entregador válida em mão.

A URL do servidor é digitada **na tela de login** (painel expansível) e
persistida no Keychain — formato `http://IP_DO_SERVIDOR` (nginx na porta 80;
a `:8000` do backend não é publicada). Em release, cleartext HTTP está liberado
por `usesCleartextTraffic="true"` (necessário para o modo LAN).

| # | Fluxo | Como testar | Esperado (app) | Pronto para homologar? |
| --- | --- | --- | --- | --- |
| 1 | Login | URL do servidor + usuário/senha → Entrar | Sessão aberta, rota do dia carrega | Sim |
| 2 | Refresh token | Deixar o app parado além do TTL do access token e puxar a lista | Renova sozinho; sem tela de erro | Sim |
| 3 | Logout | Menu → Sair | Token e fila local limpos; volta ao login | Sim |
| 4 | Alteração obrigatória de senha | Login com usuário marcado `must_change_password` | App força a troca antes da rota | Sim (depende do backend marcar o flag) |
| 5 | Status disponível/pausado/indisponível | Alternar o status na tela de rota | Indicador muda; servidor reflete | Sim |
| 6 | Recebimento de entregas | Atribuir entrega no painel → atualizar app | Entrega aparece na lista do motorista | Sim (requer atribuição no painel) |
| 7 | Início e chegada | `Iniciar` → `Cheguei` na entrega | Estados `EN_ROUTE` → `ARRIVED` | Sim |
| 8 | Confirmação de entrega | `Concluir` | `DELIVERED` com `proof_type=MANUAL_CONFIRMATION` | Sim (só confirmação manual) |
| 9 | Código OTP | — | **Não implementado no app nem validado no servidor** | **Não** — ver §7 |
| 10 | GPS | Conceder localização e iniciar rota | Posição enviada ao backend em primeiro plano | Sim (só 1º plano) |
| 11 | Fila offline | Modo avião → `Iniciar entrega` | Ação enfileirada, UI não quebra | Sim |
| 12 | Sincronização após reconexão | Religar rede | Fila esvazia; servidor aceita **uma** vez (idempotência) | Sim |
| 13 | QR pairing | Login → "Vincular aparelho" | **Sem câmera neste build**: o app mostra "Leitor de câmera não instalado" e aceita **colar** o payload `GASFLOW_DRIVER_PAIR_V1:…` | Parcial |
| 14 | Navegação Waze/Google Maps | Detalhe da entrega → "Abrir rota" | Abre **Waze** (`https://waze.com/ul?q=…`). Não há botão para Google Maps | Parcial |
| 15 | Erros e sessão expirada | Token inválido / 401 no meio do fluxo | Mensagem clara + volta ao login sem crash | Sim |

Observações de escopo (app atual, não são defeitos de build):

- **QR (#13):** `com.gasflowdriver` não traz biblioteca de câmera. O componente
  `QRCodeScanner` é um contrato de adapter e o host injeta `null`, logo a leitura
  óptica não existe neste APK; a vinculação por colar o conteúdo funciona.
- **Navegação (#14):** só há integração Waze (`DeliveryDetailScreen.tsx`). Para
  Google Maps seria preciso novo botão/intent — não implementado nesta fase.

---

## 7. Bloqueios de backend (documentados, não implementados)

Nada de backend/domínio foi alterado. Situação encontrada no código:

| Bloqueio | Evidência | O que falta |
| --- | --- | --- |
| **Upload de foto e assinatura** | `backend/app/presentation/api/logistics/driver_v1.py:197` expõe `POST /api/v1/driver/proofs` com `proof_type` + `notes` (texto). Não há `UploadFile`/multipart nesse endpoint. O app só envia `proof_type=MANUAL_CONFIRMATION` (`mobile/src/containers/wired.tsx:842`). | Endpoint de upload binário (armazenamento de arquivo) + tela de câmera/assinatura no app |
| **Validação server-side de OTP** | Existe apenas o enum/`otp_code` (`backend/app/domain/delivery/delivery.py:40,66`) e `"OTP"` na lista de `proof_type` (`driver_api.py:973`). Não há geração, envio nem verificação de código. | Fluxo completo: emitir código, TTL, tentativas, endpoint de verificação |
| **Notificações push** | Zero ocorrências de FCM/Firebase/APNs/webpush em `backend/` e `mobile/`. `mobile/package.json` não tem lib de push. | Projeto FCM, token por dispositivo, envio no backend, permissão no app |
| **GPS em segundo plano** | `AndroidManifest.xml` não declara `ACCESS_BACKGROUND_LOCATION` nem foreground service; comentário indica decisão de MVP. `logic/backgroundTracking.ts` depende de `@ikolvi/tracelet`, **ausente** de `package.json` → cai no fallback de primeiro plano. | Lib nativa + permissão de background + serviço em primeiro plano + revisão de política na Play Store |

---

## 8. O que foi e o que não foi executado no aparelho real

- **Executado:** nada no S10 nesta execução. O ambiente é cloud e não tem o
  aparelho nem `adb` conectado a ele.
- **Não executado:** instalação do APK, abertura do app, os 15 fluxos, qualquer
  verificação de logcat.
- **Histórico do próprio repo (não é desta execução):**
  `docs/mobile/ROTEIRO-DE-CAMPO-MOBILE.md` registra que em 30/10/2026 o mesmo
  S10 (serial `RX8M90CBTXK`) recebeu a 1.2.1 por `adb install -r` com sucesso e
  abriu sem crash; os fluxos de login em diante ficaram **PENDENTES**.

---

## 9. Pendências e bloqueios externos

1. **Instalar no S10:** exige desinstalar a versão de produção (assinatura
   diferente) **ou** rebuildar com a keystore de produção. Desinstalar apaga
   sessão, consentimento e fila offline.
2. **Executar os 15 fluxos** com backend real de lab/homologação — não
   simulados, conforme exigido.
3. **Câmera do QR:** decidir se a homologação aceita o modo "colar payload" ou
   se entra uma lib de câmera.
4. **Botão Google Maps:** hoje só Waze.
5. **Os quatro bloqueios de backend** da §7 (foto/assinatura, OTP server-side,
   push, GPS em background).
6. **Contagem de testes:** reconciliar 221 (briefing) × 203 (suíte real).
7. **Keystore de produção** não está no repositório (correto) — o build oficial
   continua sendo o workflow `mobile-release.yml` com os 4 secrets.

---

## 10. Conclusão baseada em evidências

| Entrega | Estado | Evidência |
| --- | --- | --- |
| Toolchain pronta | **100%** | JDK 17 + SDK 35 + build-tools 35 + NDK, build completo |
| APK de release instalável | **100%** | arquivo de 50,5 MiB, SHA-256, assinatura v2 verificada, `com.gasflowdriver` 1.2.2 (5) |
| Suíte automatizada | **100%** | 203/203 pass, typecheck e version:check ok |
| Roteiro de homologação | **100%** (preparado) | tabela de 15 fluxos na §6 |
| Execução no aparelho real | **0 de 15 fluxos** | nenhum acesso ao S10 nesta execução |
| Bloqueios de backend | **0 de 4 resolvidos** | §7 |

**Percentual de conclusão da fase M2.31: 45%.**
(APK pronto para instalar + roteiro pronto ≈ metade da fase; a outra metade é a
execução dos fluxos no S10 e o fechamento dos bloqueios de backend.)

**O que fazer agora, no aparelho:** ~~desinstalar a versão antiga~~ — **essa
recomendação foi revogada pela §11**: desinstalar apaga sessão, consentimento
LGPD e fila offline e é proibido pelas regras desta fase. O caminho correto é
rebuildar com a keystore de produção (no ambiente que já a possui) e aplicar
`adb install -r`, preservando os dados. Ver §11.4.

---

# Parte B — Homologação segura no Galaxy S10 (revisão de 27/11/2026)

Esta parte responde ao briefing de homologação segura. **Nada foi instalado,
desinstalado, limpo ou apagado.** O único arquivo alterado nesta revisão é este
relatório (untracked). Nenhum commit, push, merge, reset ou clean foi feito.

## 11.1 Estado do Galaxy S10

| Verificação | Comando | Resultado |
| --- | --- | --- |
| ADB disponível na máquina | `~/Android/Sdk/platform-tools/adb version` | **Sim** — Android Debug Bridge 1.0.41 / 37.0.3-16887417 |
| Daemon ADB | `adb devices -l` | sobe (`tcp:5037`), **lista vazia** |
| Galaxy S10 conectado | `adb devices -l` | **Não** — `List of devices attached` sem linhas, em duas execuções |
| Autorização USB | — | **Não aplicável**: sem dispositivo para autorizar |
| Modelo / Android / ABI | `adb shell getprop …` | **Não medido** — sem dispositivo |
| `com.gasflowdriver` instalado | `adb shell pm path …` | **Não medido** — sem dispositivo |

**Causa da limitação (ambiental, não é defeito do app):** esta execução roda em
uma VM Linux na nuvem (`/workspace/chats/…`), sem barramento USB e sem rota até
a rede local onde o S10 está. ADB over Wi-Fi (`adb connect`) também não se
aplica: o aparelho está em outra rede, sem endereço alcançável a partir daqui.

**Consequência:** as Etapas 1 (inspeção do aparelho), 2 (decisão de instalação
medida no aparelho) e 4 (homologação física) **não podem ser concluídas nesta
máquina**. Nenhum resultado foi inventado.

## 11.2 Estado do aplicativo instalado

**Não inspecionado.** Versão, `versionCode`, certificado e caminho do APK
instalado no S10 não foram lidos — exigem o aparelho. O que o repositório
registra (histórico, **não** medição desta execução): em 30/10/2026 o mesmo S10
(serial `RX8M90CBTXK`) recebeu a **1.2.1** por `adb install -r` e abriu sem
crash; os fluxos a partir do login ficaram pendentes
(`docs/mobile/ROTEIRO-DE-CAMPO-MOBILE.md`).

Para medir sem alterar nada, no computador que tem o aparelho:

```bash
adb devices -l
adb shell getprop ro.product.model          # esperado: SM-G973F
adb shell getprop ro.build.version.release  # esperado: 12
adb shell getprop ro.product.cpu.abi        # esperado: arm64-v8a
adb shell dumpsys package com.gasflowdriver | grep -E "versionCode|versionName|firstInstallTime|lastUpdateTime"
adb shell pm path com.gasflowdriver
```

Nenhum desses comandos modifica o app.

## 11.3 Comparação das assinaturas

| Origem | Certificado (DN) | SHA-256 do certificado |
| --- | --- | --- |
| APK M2.31 `GasFlowDriver-1.2.2-vc5-homolog.apk` (**medido agora** com `apksigner verify --print-certs`) | `CN=GasFlow Driver Homologation, O=GasFlow, L=Homolog, C=BR` | `55:18:DE:79:F1:32:5F:9C:36:AA:89:38:CD:1D:20:58:48:42:22:8C:BD:05:FA:53:8B:AE:23:1B:03:77:99:9B` |
| Release de produção esperada (**documentado** em `mobile/android/BUILD.md:85`) | não registrado no doc | `47:10:07:3C:B7:B4:ED:72:22:9D:07:05:A4:92:72:CA:78:C3:F9:0A:98:4A:D7:61:E5:E8:01:BF:0B:6B:D7:0C` |
| App instalado no S10 (**não medido** — sem dispositivo) | — | — |

- A assinatura do APK é **v2 (APK Signature Scheme v2)**, 1 signatário, RSA
  2048, `Verifies`. v1/v3/v4 ausentes — normal para `minSdk 24` com AGP 8.6.
- Os dois fingerprints conhecidos são **diferentes** → o APK de homologação
  **não é aceito como atualização** de uma instalação assinada em produção.
  O Android responde `INSTALL_FAILED_UPDATE_INCOMPATIBLE` e **não altera** o
  app instalado (a falha é segura: nada é sobrescrito).
- O certificado do app **instalado** continua não medido: a conclusão de
  incompatibilidade é inferida do certificado de produção documentado, não de
  uma leitura do aparelho. Se o S10 tiver sido reinstalado com outra chave, a
  conclusão pode mudar — daí a medição da §11.2 ser pré-requisito.
- Nenhuma senha, keystore ou chave privada foi lida, impressa ou copiada.

## 11.4 Estratégia de instalação recomendada

Regras respeitadas: não desinstalar, não `pm clear`, não apagar dados/cache, não
contornar assinatura, não instalar APK incompatível, não alterar versão.

**Opção A — recomendada: rebuildar com a keystore de produção e `adb install -r`.**

1. O build tem de acontecer **no ambiente que já possui** a keystore de
   produção e o `mobile/android/keystore.properties` (a máquina do responsável
   ou o workflow `mobile-release.yml`, que lê os 4 secrets do repositório).
   Este worktree **não** contém e **não deve** receber essa chave.
2. Manter `versionCode 5` / `1.2.2` (já é maior que a 1.2.1 instalada, então o
   Android aceita a atualização).
3. `adb install -r <apk-assinado-em-producao>` — preserva sessão, consentimento
   LGPD, fila offline, configurações e dados locais.
4. Conferir antes: `apksigner verify --print-certs` deve mostrar o SHA-256
   `47:10:07:…:6B:D7:0C`. Se não mostrar, **parar**.

Custo: um build a mais no ambiente com segredo. Risco para os dados: nenhum.

**Opção B — instalar em paralelo, sem tocar no app atual (requer autorização).**

Buildar uma variante com `applicationId` distinto (ex.:
`com.gasflowdriver.homolog`). O Android trata como outro app: instala ao lado,
sem conflito de assinatura, e o app de produção e seus dados ficam intactos.
Limitações: **não valida o caminho de atualização real**, os dados locais são
separados (sessão/consentimento/fila começam vazios) e exige mudança de
configuração de build — por isso **não foi feito** nesta fase e depende de
autorização explícita.

**Opção C — desinstalar e reinstalar: rejeitada.** Viola as regras 1–3 do
briefing e destrói sessão, consentimento LGPD e fila offline.

**Não existe** caminho de atualização entre assinaturas diferentes em aparelho
sem root — e contornar isso é explicitamente proibido (regra 4). Portanto a
instalação fica **parada** até a Opção A ou uma autorização para a Opção B.

## 11.5 Confirmação de preservação dos dados

| Garantia | Evidência |
| --- | --- |
| Nenhuma operação no aparelho | `adb devices -l` vazio; nenhum `install`/`uninstall`/`pm` executado |
| Nenhum dado apagado | nenhum `pm clear`, `rm`, `clean`, `reset` executado |
| APK inalterado | SHA-256 `4be27e48696135e3b39ad81920f188e8cdac4555ca1f92a01d3403e876a45855` reconferido |
| Versão não aumentada | `mobile/version.json` segue `1.2.2` / `versionCode 5`; `npm run version:check` → `OK — 1.2.2 (5) sincronizado` |
| Árvore git preservada | `git status --short` mostra apenas `?? M2_31_ANDROID_HOMOLOGATION_REPORT.md` |
| Segredos fora do artefato | keystore de homologação e `keystore.properties` são gitignored e não entram no APK; nenhum valor impresso |

## 11.6 Resultado dos testes automatizados (reexecutados nesta revisão)

| Checagem | Comando | Resultado |
| --- | --- | --- |
| Suíte mobile | `npm test` (dentro de `mobile/`) | **203 testes, 203 pass, 0 fail, 0 skipped**, 23 arquivos, 9 `describe`, ~2,1 s |
| Typecheck | `npm run typecheck` | exit **0** |
| Drift de versão | `npm run version:check` | `OK — 1.2.2 (5) sincronizado` |

Runner: `node --test "tests/**/*.test.ts"` (script `test` do `mobile/package.json`),
Node **v24.22.1**. Nenhum teste foi criado, removido, pulado ou enfraquecido.
Estes números são de **teste automatizado**, não de homologação.

## 11.7 Reconciliação 203 × 221

| Medida | Valor |
| --- | --- |
| Arquivos de teste | **23** (`mobile/tests/*.test.ts`) — nenhum teste fora dessa pasta |
| Declarações `test(`/`it(` no código | **203** |
| Testes reportados pelo runner | **203** (`tests 203`, `pass 203`, `fail 0`) |
| `describe` (suítes) | 9 |
| Número do briefing | 221 |

**Conclusão:** **203 é o número correto e reprodutível**; **221 não tem origem
no repositório**. Evidências da investigação:

- `grep` por `221` em todo o repo (fora de `node_modules`) só encontra
  ocorrências não relacionadas (números de linha, hashes, `3221225786`,
  `homolog_m221` em fixture).
- A contagem de declarações por arquivo soma exatamente 203, e o runner confirma
  203 — não há testes "escondidos" que o glob não pegue.
- O histórico de `mobile/tests` mostra a evolução **203 → 166 → 101 → …**: não
  existe commit com 221. Não houve remoção de 18 testes nesta fase.
- A hipótese mais provável é soma indevida no briefing (203 + 18 itens que não
  são casos de teste, ou contagem de outro escopo/execução anterior).

Nada foi adicionado para "chegar a 221", conforme instruído.

## 11.8 Resultado dos 15 fluxos

**Nenhum fluxo foi executado** — sem dispositivo conectado. Todos ficam
**BLOCKED** por limitação de ambiente, não por falha do app.

| # | Fluxo | Resultado | Evidência |
| --- | --- | --- | --- |
| 1 | Login | **BLOCKED** | sem aparelho |
| 2 | Refresh token | **BLOCKED** | sem aparelho |
| 3 | Logout | **BLOCKED** | sem aparelho |
| 4 | Troca obrigatória de senha | **BLOCKED** | sem aparelho |
| 5 | Status disponível/pausado/indisponível | **BLOCKED** | sem aparelho |
| 6 | Recebimento de entregas | **BLOCKED** | sem aparelho |
| 7 | Início e chegada | **BLOCKED** | sem aparelho |
| 8 | Confirmação de entrega | **BLOCKED** | sem aparelho |
| 9 | Código OTP | **BLOCKED** | sem aparelho **e** sem backend (§7) |
| 10 | GPS em primeiro plano | **BLOCKED** | sem aparelho |
| 11 | Fila offline | **BLOCKED** | sem aparelho |
| 12 | Sincronização após reconexão | **BLOCKED** | sem aparelho |
| 13 | QR pairing (colar payload) | **BLOCKED** | sem aparelho; build sem câmera |
| 14 | Navegação Waze / Google Maps | **BLOCKED** | sem aparelho; só Waze |
| 15 | Erros e sessão expirada | **BLOCKED** | sem aparelho |

Verificações **estáticas** feitas nesta revisão (não substituem runtime): todos
os caminhos de API usados pelo app (`/api/v1/driver/me`, `/availability`,
`/location`, `/location/relay`, `/deliveries`, `/deliveries/{id}/start|arrive|
complete|fail|accept`, `/proofs`, `/sync`, `/auth/mobile/login|refresh|logout`)
existem como rota declarada no backend. **Disponibilidade em runtime não foi
testada**: o Home Server está na rede local do usuário, inalcançável daqui.

**Plano de coleta de logs (para a execução no aparelho), sem dados sensíveis:**

```bash
adb logcat -c
adb logcat -v time ReactNativeJS:V AndroidRuntime:E ActivityManager:I *:S > m2_31_flowNN.log
# encerrar com Ctrl+C e revisar antes de anexar:
grep -niE "token|senha|password|authorization|bearer|cpf|telefone|placa|otp" m2_31_flowNN.log
```

Regras: nunca colar token/JWT, senha, `Authorization`, CPF/telefone/placa
completos nem URL com credenciais; mascarar identificadores
(`entregador ***123`, `entrega ***`); anexar só o trecho da falha.

## 11.9 Bloqueios restantes

| # | Bloqueio | Estado |
| --- | --- | --- |
| 1 | Instalação segura no S10 | **BLOQUEADO** — assinatura de homologação ≠ produção; exige build com keystore de produção (Opção A) ou autorização para variante paralela (Opção B) |
| 2 | 15 fluxos físicos | **BLOQUEADO** — aparelho não conectado à máquina do agente |
| 3 | Certificado do app instalado | **NÃO MEDIDO** — depende do aparelho |
| 4 | Upload de foto/assinatura | Pendente de backend (sem multipart em `/proofs`) |
| 5 | OTP server-side | Pendente de backend (só enum/`otp_code`) |
| 6 | Push notifications | Pendente (sem FCM/APNs no app nem no backend) |
| 7 | GPS em segundo plano | Pendente (sem permissão/serviço; `@ikolvi/tracelet` ausente) |
| 8 | QR por câmera | Pendente (build sem lib de câmera; só colar payload) |
| 9 | Botão Google Maps | Pendente (só Waze) |

## 11.10 Próxima ação necessária

**Decisão do responsável, uma das duas:**

1. **Opção A (recomendada):** gerar o APK 1.2.2 (vc 5) no ambiente que possui a
   keystore de produção e instalar com `adb install -r`, preservando os dados.
   Antes de instalar, conferir `apksigner verify --print-certs` =
   `47:10:07:…:6B:D7:0C`. Depois rodar a §6 fluxo a fluxo, registrando
   PASS/FAIL/BLOCKED com logcat redigido.
2. **Opção B:** autorizar explicitamente uma variante com `applicationId`
   distinto para homologar sem tocar no app atual (não valida upgrade).

Enquanto nenhuma for autorizada, **a instalação permanece parada** — este
relatório é o ponto final desta etapa.

**Critério de conclusão da fase:** não atingido. Não há evidência real de
homologação no aparelho; 0 de 15 fluxos executados. APK gerado ≠ homologado;
compilar ≠ testar; teste automatizado ≠ teste físico.
