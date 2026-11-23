# Build Android (APK) — GasFlowDriver

> **Requisito de ambiente:** caminho **ASCII** (sem acentos/espaços) + JDK 17.
> O repo vive em `…\OneDrive\Desktop\automação zap\GasFlow` — o `ç` e o
> OneDrive corrompem o CMake/ninja do NDK (`ninja: fatal: chdir …`).
> `JAVA_HOME` do sistema aponta para o JDK 8; o build exige o 17
> (Temurin instalado em `C:\Program Files\Eclipse Adoptium`).

## Receita validada (2026-09-18)

```bash
# 1. Copiar o mobile/ para um caminho ASCII (robocopy preserva tudo;
#    exclui node_modules e artefatos — reinstalamos/geramos lá dentro)
robocopy "C:\Users\mathe\OneDrive\Desktop\AUTOMA~1\GasFlow\mobile" ^
         "C:\gflow\mobile" /E /MT:16 /XD node_modules .cxx build .gradle

# 2. Dependências
cd /c/gflow/mobile
npm ci --no-audit --no-fund

# 3. Build (JDK 17 no JAVA_HOME do comando)
cd android
JAVA_HOME="C:/Program Files/Eclipse Adoptium/jdk-17.0.19.10-hotspot" \
  ./gradlew assembleDebug --no-daemon

# 4. Artefato
ls app/build/outputs/apk/debug/app-debug.apk   # ~107MB (universal, 4 ABIs)

# 5. Copiar o APK de volta para o repo (pasta é gitignored)
cp app/build/outputs/apk/debug/app-debug.apk \
   "C:\Users\mathe\OneDrive\Desktop\AUTOMA~1\GasFlow\mobile\android\app\build\outputs\apk\debug\"
```

## Versão do build

A versão não é digitada no Gradle: `android/app/build.gradle` lê
`mobile/version.json` em tempo de build (`versionCode`/`versionName`). Antes de
buildar:

```bash
cd mobile
npm run version:sync   # version.json → package/lock/TS
npm run version:check  # falha se houver drift
```

Se `version.json` não existir, o build falha de propósito — não há fallback
hardcoded.

## Release assinado

Release exige a keystore de produção. **Sem ela o build falha**; a debug key
nunca é usada como fallback.

1. Criar `android/keystore.properties` (gitignored):

```properties
storeFile=gasflow-release.keystore
storePassword=<SEGREDO>
keyAlias=gasflow
keyPassword=<SEGREDO>
```

2. Colocar a keystore em `android/app/gasflow-release.keystore`
   (`storeFile` é relativo a `android/app/`, porque o Gradle usa `file()`).

3. Build:

```bash
cd android
JAVA_HOME="C:/Program Files/Eclipse Adoptium/jdk-17.0.19.10-hotspot" \
  ./gradlew assembleRelease --no-daemon
```

4. Conferir assinatura (usar a senha só quando o `apksigner` pedir; nunca
   imprimir a senha em log):

```bash
$ANDROID_HOME/build-tools/<versão>/apksigner verify --print-certs \
  app/build/outputs/apk/release/app-release.apk
```

O SHA-256 do certificado precisa ser:

```
47:10:07:3C:B7:B4:ED:72:22:9D:07:05:A4:92:72:CA:78:C3:F9:0A:98:4A:D7:61:E5:E8:01:BF:0B:6B:D7:0C
```

### GitHub Actions

O workflow `.github/workflows/mobile-release.yml` espera quatro secrets
(cadastrados manualmente por um administrador — nunca no repositório):

| Secret | Conteúdo |
|---|---|
| `ANDROID_KEYSTORE_BASE64` | keystore codificada (`base64 -w0 gasflow-release.keystore`) |
| `ANDROID_KEYSTORE_PASSWORD` | senha do store |
| `ANDROID_KEY_ALIAS` | `gasflow` |
| `ANDROID_KEY_PASSWORD` | senha da chave |

O workflow decodifica a keystore em `android/app/release.keystore`, gera o
`keystore.properties` temporário, builda, valida `apksigner`/`aapt` e apaga os
dois arquivos no fim. Nenhum secret é impresso. Detalhes de publicação em
`../docs/RELEASE.md`.

## Notas

- **`react-native-screens` fixada em 4.4.0** — versões novas (4.28+)
  derrubam o codegen do RN 0.76 com
  `Unknown prop type "accessibilityContainerViewIsModal"`.
- **`newArchEnabled=false`** em `gradle.properties` — pela mesma limitação
  de caminho não-ASCII; reativar (Fabric/TurboModules) quando o repo
  migrar para um caminho ASCII definitivo.
- **Rebuild incremental**: repetir apenas o passo 3 no `C:\gflow`
  (sem recopiar) — Gradle cache em `android/.gradle` é local da cópia.
- Para release assinado: ver a seção "Release assinado" acima. O build falha
  sem keystore; não existe fallback para `debug.keystore`.
- Instalar no aparelho: `adb install -r app-debug.apk` (depuração USB) ou
  copiar o APK para o telefone e abrir.
- **Build em CI:** `.github/workflows/mobile-ci.yml` roda `assembleDebug` em
  `ubuntu-latest` (JDK 17 + Android SDK do runner) e não toca em secrets.
