# GasFlow Driver — app Android do entregador

App React Native 0.76 (bare, sem Expo) do entregador. Ele autentica pela auth
**principal** do backend (`/auth/login`), é forçado a trocar a senha no primeiro
acesso e opera só nas rotas do namespace `/driver/*`.

- **Login / sessão:** `/auth/login` (access JWT + refresh) — token em
  `react-native-keychain` (Keystore/Keychain), nunca em `AsyncStorage` puro.
- **Gate de senha pendente:** HTTP `403` + header
  `X-GasFlow-Password-Change-Required: 1`, e WebSocket fechando `4003`. Ambos
  levam à tela de troca de senha como **estado de app**, não erro genérico.
- **Realtime:** WebSocket `/ws` no canal `driver:{driver_id}` com backoff.
- **Rastreio:** gate por rota (B2) + cadência do `/driver/me` + fila offline
  (kind `location`, dedupe por `recorded_at`, retenção de 7 dias).

> Detalhes da receita de build (caminho ASCII, JDK 17, `react-native-screens`
> 4.4.0, `newArchEnabled=false`): **`android/BUILD.md`**.

## Identidade visual

A UI segue o design system dark do projeto em **`src/theme`** (tokens copiados
do `frontend/src/index.css`), com componentes compartilhados em
**`src/components/ui/`** (`Button`, `Input`, `Card`, `StatusChip`, `Banner`,
`EmptyState`, `Logo`). Nada de hex solto em `StyleSheet`.

O símbolo do app — launcher Android (legado + adaptive), `src/assets/logo-*.png`,
ícone do desktop e favicon do web — é gerado pelo mesmo script:

```bash
# todos os destinos (mobile + desktop + web)
python scripts/generate_brand_icons.py

# somente o Android/assets do app — NÃO toca em Desktop nem Web
python scripts/generate_brand_icons.py --target mobile
```

Mudou a paleta ou o desenho da marca, rode o script de novo: ele regrava todos
os destinos a partir da mesma geometria (inclusive o `favicon.svg` vetorial).
O foreground adaptativo é gerado em **todas** as densidades (mdpi–xxxhdpi) com
margem para a safe zone do launcher; antes só existia xxxhdpi.

## Versionamento centralizado

A única fonte de verdade é **`mobile/version.json`**:

```json
{
  "schemaVersion": 1,
  "versionName": "1.2.2",
  "versionCode": 5,
  "runtimeVersion": "gasflow-rn076-1",
  "releaseChannel": "stable",
  "minimumSupportedVersionCode": 4,
  "minimumSupportedAndroid": 24
}
```

- `android/app/build.gradle` **lê o JSON** no build (não há versão digitada lá).
- `src/generated/version.ts`, `package.json` e `package-lock.json` são
  sincronizados por `npm run version:sync`.
- `npm run version:check` falha se qualquer arquivo divergir (roda na CI).

Para publicar uma versão nova, altere **somente** `version.json` e rode
`npm run version:sync`; nunca edite `versionCode`/`versionName` à mão nos
outros arquivos.

## ⚠️ Bloqueio conhecido — GPS em segundo plano (Fase 5)

A lib indicada, **`@ikolvi/tracelet@0.1.0-alpha.1`**, **não compila** no projeto
Android:

- `:ikolvi_tracelet:compileReleaseKotlin` → `Unresolved reference: core`
  (o pacote publicado não inclui o submódulo `core` que o módulo Android importa);
- o manifest da lib traz um `<service>` **fora** do `<application>` → AAPT
  rejeita (`unexpected element <service> found in <manifest>`);
- exige `minSdk 26` (o app usa 24).

Por isso a dependência **não** está instalada: o rastreio hoje é o de primeiro
plano (`@react-native-community/geolocation`), **atrás da costura**
`src/logic/backgroundTracking.ts`. O adaptador já implementa config
(`distanceFilter` ~20 m, precisão HIGH, foreground service, lote 50, retenção
7 dias), geofencing (~150 m) e **fallback** quando a lib não está disponível —
coberto por testes com um fake.

Para ligar o background quando houver uma versão utilizável:

1. reinstalar a lib (`npm i @ikolvi/tracelet@<versão>`);
2. subir `minSdkVersion` para 26 em `android/build.gradle` (API 26 = Android 8);
3. em `src/containers/wired.tsx`, trocar `tracelet: null` por
   `tracelet: Tracelet` (import de `@ikolvi/tracelet`).

Candidatas alternativas (open source, sem conta/API key) devem ser avaliadas
antes de trocar a costura.

## Build

Pré-requisitos: **JDK 17** e caminho do projeto **ASCII** (sem acentos/espaços).
O repo vive em `…\OneDrive\Desktop\automação zap\…`, o que quebra o NDK/CMake —
por isso o build roda numa cópia em `C:\gflow`. Passo a passo completo em
`android/BUILD.md`.

```bash
# cópia ASCII (exclui node_modules e artefatos)
robocopy "C:\Users\mathe\OneDrive\Desktop\AUTOMA~1\GasFlow\mobile" ^
         "C:\gflow\mobile" /E /MT:16 /XD node_modules .cxx build .gradle
cd /c/gflow/mobile && npm ci --no-audit --no-fund
npm run version:check
cd android
JAVA_HOME="C:/Program Files/Eclipse Adoptium/jdk-17.0.19.10-hotspot" \
  ./gradlew assembleRelease --no-daemon
```

> **Release exige keystore.** Sem `android/keystore.properties` (ou com
> `storeFile` apontando para arquivo inexistente) o build **falha na hora**.
> A debug key nunca assina produção. Configuração em `android/BUILD.md`.

Artefato: `android/app/build/outputs/apk/release/app-release.apk` (~53 MB).
O APK fica **fora do git** (`mobile/.gitignore` → `android/app/build/`).

## Desenvolvimento (debug × release)

**Regra de ouro:** `debug` é desenvolvimento e **só roda com Metro**; `release` é
uso real, com o bundle JS embutido. O celular do entregador recebe **release** —
nunca debug.

| | `debug` | `release` |
|---|---|---|
| Bundle JS | baixado do Metro (`localhost:8081`) | embutido (`assets/index.android.bundle`) |
| Abre sem Metro | não | sim (até em modo avião) |
| Rótulo na gaveta | `GasFlow Entregador (dev)` | `GasFlowDriver` |
| Assinatura | debug key | keystore de release |

O rótulo distinto vem do overlay `android/app/src/debug/res/values/strings.xml`;
o do release, de `android/app/src/main/res/values/strings.xml`.

### Instalar o release no aparelho

```bash
# assinaturas debug/release não se sobrepõem — desinstale antes
adb uninstall com.gasflowdriver
adb install -r android/app/build/outputs/apk/release/app-release.apk

# confirma que NÃO é debuggable
adb shell dumpsys package com.gasflowdriver | grep -E "versionName|debuggable"
```

Atalho para a instalação: `npm run android:release`.

### Rodar em modo debug (só para desenvolvimento)

Opção A — **USB** (recomendado: não depende de Wi-Fi nem de IP adivinhado):

```bash
adb reverse tcp:8081 tcp:8081     # a porta 8081 do celular aponta para o PC
npm start                         # Metro (deixe numa aba)
npx react-native run-android      # instala o debug e conecta no Metro
```

Opção B — **Wi-Fi** (celular na mesma rede do PC):

1. `ipconfig` → anotar o IPv4 do PC (ex.: `192.168.0.10`).
2. No app: **Dev Menu** (chacoalhar o celular) → *Dev Settings* →
   *Debug server host & port for device* → `192.168.0.10:8081`.
3. `npm start`.
4. Liberar a porta **8081** no firewall do Windows.

### Confirmar que o release embutiu o bundle

```bash
unzip -l android/app/build/outputs/apk/release/app-release.apk | grep index.android.bundle
```

Precisa aparecer `assets/index.android.bundle`. Nesta versão (RN 0.76) o
bundling é do plugin `com.facebook.react`, aplicado em `android/app/build.gradle`
com `debuggableVariants` no default (`["debug"]`) — ou seja, **só** o debug pula a
task de bundle. Não existe `apply from: "…/react.gradle"` aqui: esse é o formato
antigo do RN e, adicionado nesta versão, duplicaria a configuração.

## Erros comuns

### "Could not connect to development server"

Você instalou o APK **debug**. O debug não embute o bundle JS — ele carrega do
Metro (`localhost:8081`) a cada abertura e só funciona com o celular alcançando
um Metro rodando. A URL do erro denuncia: `dev=true` + `minify=false`.

Solução: instalar o **release**.

```bash
adb uninstall com.gasflowdriver
adb install -r android/app/build/outputs/apk/release/app-release.apk
```

Para trabalhar em modo debug (desenvolvimento), siga a seção "Desenvolvimento".

### "Unable to load script … bundle 'index.android.bundle' is packaged correctly for release"

Mesma causa do erro acima: o debug não tem bundle para carregar. Se aparecer com
o **release** instalado, o bundle não foi embutido no build — confira o
`assets/index.android.bundle` dentro do APK (ver "Desenvolvimento") e refaça o
`./gradlew assembleRelease`.

## Assinatura e custódia da keystore

O `release` lê `android/keystore.properties` (gitignored). **Sem o arquivo, o
build de release falha** — não existe fallback para a debug key. A regra vale
para `assembleRelease`, `bundleRelease` e também para tarefas genéricas como
`build`/`assemble` que compilam a variante release.

```properties
storeFile=gasflow-release.keystore
storePassword=<SEGREDO>
keyAlias=gasflow
keyPassword=<SEGREDO>
```

> `storeFile` é resolvido relativo a `android/app/` (o `file()` do Gradle), não
> a `android/`. Use `storeFile=gasflow-release.keystore` para o arquivo em
> `android/app/gasflow-release.keystore`.

| Item | Valor |
|---|---|
| Alias | `gasflow` |
| Arquivo | `android/app/gasflow-release.keystore` (gitignored) |
| SHA-256 | `47:10:07:3C:B7:B4:ED:72:22:9D:07:05:A4:92:72:CA:78:C3:F9:0A:98:4A:D7:61:E5:E8:01:BF:0B:6B:D7:0C` |
| SHA-1 | `CA:C6:91:BA:15:B7:85:52:2E:25:E0:9D:C8:C5:04:09:80:E1:78:69` |

Regenerar (só se a keystore for perdida — **exige novo app id para publicar**):

```bash
keytool -genkeypair -v -keystore android/app/gasflow-release.keystore \
  -alias gasflow -keyalg RSA -keysize 2048 -validity 10000 \
  -dname "CN=GasFlow Driver, O=GasFlow, C=BR"
```

**Custódia:** guarde a keystore **e** a senha num cofre (1Password/Bitwarden/
cofre corporativo). Perder a keystore = não conseguir atualizar um app já
publicado. **Rotação:** gerar keystore nova e republicar só é possível com
novo `applicationId`; para trocar a senha sem trocar a chave, use
`keytool -storepasswd` e atualize `keystore.properties`. **Nunca** commitar
`.keystore` nem `keystore.properties` (ambos já estão no `.gitignore`).

## Ambientes

A base URL **nunca** é hardcoded em produção: é resolvida em runtime pela tela
de conexão (`src/logic/connection.ts`), com modos `lan` / `cloud` / `offline`.
Em `dev`/`staging`/`prod` muda apenas o endereço informado pelo operador —
o mesmo binário serve os três.

O modo `lan` fala **HTTP em texto puro**, então o manifest principal declara
`android:usesCleartextTraffic="true"` (`android/app/src/main/AndroidManifest.xml`).
Sem isso o release (targetSdk 34) bloqueia cleartext desde o Android 9 e só o
debug funcionaria na rede do depósito. O modo `cloud` usa HTTPS. Mudar essa
política exige **rebuild do release** — não basta reinstalar o APK.

## Distribuição

A partir da **1.2.2** o app tem atualização própria, independente do Home
Server. O fluxo completo está em **`docs/UPDATE.md`** e **`docs/RELEASE.md`**.

1. **Auto-update (recomendado):** o app consulta
   `https://matheusvinicius1406-cpu.github.io/GasFlow/mobile/stable.json`,
   baixa o APK de uma Release `mobile-v*`, confere SHA-256/tamanho/versão/
   assinatura e abre o instalador do Android. O usuário sempre confirma.
2. **Sideload / link direto:** publicar o `app-release.apk` num link interno e
   instalar com `adb install -r app-release.apk` (o aparelho precisa permitir
   "fontes desconhecidas").
3. **Google Play — trilha de teste interno:** enviar o mesmo APK (ou um AAB)
   pela trilha interna; exige a keystore acima e o `applicationId` definitivo.
4. **MDM** (frota gerenciada): distribuir via Intune/Microsoft Endpoint etc.

O APK e o manifesto **não são publicados automaticamente** neste repositório
sem uma tag `mobile-v*` e os secrets de assinatura configurados. Ver
`docs/RELEASE.md`.

## Em caso de problema

- **Rollback:** nunca apague Releases antigas, nunca reduza `versionCode`,
  nunca troque `applicationId`/certificado. Ver `docs/ROLLBACK.md`.
- **Primeira migração (1.2.1 → 1.2.2):** `docs/MIGRATION-1.2.2.md`.
- **Atualizador:** `docs/UPDATE.md`.

## Teste manual end-to-end

1. Admin cria o entregador → anota a **senha temporária** (aparece uma vez).
2. Instalar o `app-release.apk` num **aparelho real**.
3. Login com a temporária → o app **deve** cair na tela de troca de senha.
4. Trocar a senha → entra nas telas do entregador.
5. Verificar no backend que o WebSocket conectou em `driver:{driver_id}`.
6. Fechar e reabrir o app → a sessão persiste (keychain).
7. Logout → volta ao login.
8. Desativar o entregador no admin → a próxima request retorna 401/403 e o app
   limpa a sessão.

## Testes e typecheck

```bash
npm run version:check # version.json × package/lock/TS
npm test              # node --test (lógica pura — sem device)
npm run typecheck     # tsc --noEmit
npm run update:validate -- <manifest.json>  # schema + coerência com version.json
```

Cobertura nova da 1.2.2: versionamento, manifesto (schema/host/hash/tamanho/
downgrade/canal), cache, orquestração de rede/offline, verificação de APK e
validação do login. **Instalação e assinatura em aparelho real não são testadas
por unit test** — exigem device via ADB (ver `docs/UPDATE.md`).
