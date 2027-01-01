# Release Android — processo administrativo

Este documento descreve o processo **completo**, mas a publicação real depende
de autorização explícita. Nada aqui é executado automaticamente ao commitar.

O app do entregador é atualizado pelo **store próprio do GasFlow**
(`/updates/mobile/stable.json` e `/updates/releases/stable/GasFlowDriver-*.apk`).
Não há dependência de GitHub Releases nem de GitHub Pages.

## Pré-requisitos (uma vez)

1. **Secrets de assinatura** no GitHub (Settings → Secrets and variables →
   Actions):

   | Secret | Como gerar |
   |---|---|
   | `ANDROID_KEYSTORE_BASE64` | `base64 -w0 android/app/gasflow-release.keystore` |
   | `ANDROID_KEYSTORE_PASSWORD` | senha do store (cofre) |
   | `ANDROID_KEY_ALIAS` | `gasflow` |
   | `ANDROID_KEY_PASSWORD` | senha da chave (cofre) |

   Nunca commitar a keystore, o `keystore.properties` ou as senhas. Nunca
   imprimir a senha em log de CI.

2. **URL pública do servidor** na variável de repositório
   `GASFLOW_PUBLIC_BASE_URL` (Settings → Secrets and variables → Actions →
   Variables), por exemplo `https://gasflow.exemplo.com`. Essa URL deve
   servir HTTPS em `/updates/...` (o próprio backend expõe `/updates/*`).
   Se a variável não existir, o workflow usa
   `https://gasflow-server.shares.zrok.io` (o `publicBaseUrl` de
   `mobile/version.json`).

3. **Deploy opcional**: cadastre `UPDATES_DEPLOY_HOST`, `UPDATES_DEPLOY_USER`,
   `UPDATES_DEPLOY_SSH_KEY`, `UPDATES_DEPLOY_PATH` e, se necessário,
   `UPDATES_DEPLOY_PORT`. Sem esses secrets, o store fica disponível como
   artefato da run (`gasflow-mobile-updates-store`) para publicação manual.
   A chave SSH nunca vai para o repositório.

4. **Arquivo de release notes** opcional:
   `mobile/release-notes/<versão>.md` (usado como changelog do manifesto).

## Contrato de atualização — fonte única

`mobile/version.json` é a **única** fonte de versão do app. O Gradle lê
`versionName`/`versionCode`/piso direto dela, e `npm run version:sync` gera:

| Arquivo | Papel |
|---|---|
| `mobile/src/generated/version.ts` | constantes usadas pelo app (inclui `publicBaseUrl`) |
| `mobile/package.json` / `package-lock.json` | versão npm |
| `mobile_version.json` (raiz) | espelho legado do endpoint |
| `backend/app/presentation/api/mobile_version.json` | espelho **embutido na imagem** do backend |

O espelho do backend é o único que o container enxerga (o contexto de build é
`./backend`). Sem ele o endpoint `/api/v1/mobile/version` cai nos defaults e
anuncia uma versão diferente da que o app tem. Por isso:

- `npm run version:check` (no CI) falha se qualquer arquivo acima divergir;
- o teste `backend/tests/test_mobile_version.py` compara o payload com
  `mobile/version.json`;
- o piso tem duas formas no `version.json`: `minimumSupportedVersionCode`
  (numérico, autoridade) e `minimumSupportedVersionName` (`x.y.z`, legado).

Depois do build, o workflow gera o store próprio
(`updates/mobile/stable.json`, `updates/manifest.json`, `.sha256` e o APK em
`updates/releases/stable/`) com o SHA-256 e o tamanho reais daquela run, e
atualiza os espelhos. O CI não faz commit: adote os manifestos/espelhos no
repositório e publique o store no servidor/volume.

## Publicar uma versão

1. **Atualizar a fonte única**

   ```bash
   cd mobile
   # editar version.json: versionName + versionCode (SEMPRE maior)
   npm run version:sync
   npm run version:check
   npm test
   npm run typecheck
   ```

2. **Criar a tag** `mobile-vX.Y.Z` **igual** ao `versionName`:

   ```bash
   git tag mobile-v1.2.2
   git push origin mobile-v1.2.2   # exige autorização de push
   ```

3. **Pipeline** `.github/workflows/mobile-release.yml`:
   - confere tag × `version.json`;
   - bloqueia se `versionCode` <= manifesto publicado em
     `{GASFLOW_PUBLIC_BASE_URL}/updates/mobile/stable.json` (quando acessível);
   - exige os quatro secrets de assinatura (falha se ausentes);
   - builda `assembleRelease` com a keystore decodificada em memória de runner;
   - roda `apksigner verify --print-certs` e compara o SHA-256 do certificado;
   - confere `applicationId`, `versionCode` e `versionName` via `aapt`;
   - gera o store próprio com `scripts/updates/generate-updates-store.mjs`
     (SHA-256/tamanho do APK daquela run);
   - valida `updates/mobile/stable.json` contra `version.json` e contra o
     publicado;
   - publica o artefato `gasflow-mobile-updates-store`;
   - opcionalmente envia o store ao servidor por rsync/SSH.

   > O hash do APK muda a cada build. O manifesto é sempre gerado do APK
   > publicado na mesma run — nunca reaproveite um `stable.json` antigo.

4. **Publicar no servidor/volume**

   Baixe o artefato `gasflow-mobile-updates-store` e copie o conteúdo para o
   diretório do store (`UPDATES_DIR`, ex. `/var/lib/gasflow/updates`), ou deixe
   o job `publish` fazer o envio via SSH. Confirme
   `GET https://<host>/updates/mobile/stable.json` e o SHA-256 do APK.

5. **Validar antes de liberar para a frota**

   - Baixar o APK do store próprio em um **aparelho de teste**.
   - Conferir `apksigner verify --print-certs` (SHA-256 esperado abaixo).
   - Instalar por cima da versão anterior e confirmar que dados, sessão e URL
     do servidor foram preservados.
   - Abrir o app e confirmar que `GET /updates/mobile/stable.json` é lido e a
     atualização aparece.
   - Testar download, cancelamento, falta de internet, atualização opcional e
     obrigatória.
   - Só então liberar para os demais aparelhos.

6. **Aguardar a frota** detectar a atualização (checagem no boot; o app não
   força atualização opcional).

## Certificado esperado

```
SHA-256: 47:10:07:3C:B7:B4:ED:72:22:9D:07:05:A4:92:72:CA:78:C3:F9:0A:98:4A:D7:61:E5:E8:01:BF:0B:6B:D7:0C
```

O workflow falha se o APK não for assinado por este certificado.

## O que o workflow NUNCA faz

- Publicar em GitHub Releases ou GitHub Pages.
- Republicar um `versionCode` já existente.
- Publicar downgrade.
- Usar a debug key.
- Publicar sem os secrets de assinatura.
- Imprimir senha/keystore.
- Commitar a keystore, o `keystore.properties` ou o `mobile_version.json`.

Antes de compilar, o job `preflight` confere os quatro secrets de assinatura e
se `GASFLOW_PUBLIC_BASE_URL` é HTTPS. Se faltar algo, ele falha nos primeiros
minutos com a ação exata, em vez de gastar meia hora de runner para morrer no
`assembleRelease`.

## Estado atual da autorização

Implementado e preparado localmente. **Não executado:** push, tag, publicação
no servidor e alteração de secrets. A primeira publicação exige nova
autorização e a configuração administrativa acima. Ver também
[`docs/architecture/AUTO_UPDATES.md`](../../docs/architecture/AUTO_UPDATES.md).
