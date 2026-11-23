# Release Android — processo administrativo

Este documento descreve o processo **completo**, mas a publicação real depende
de autorização explícita. Nada aqui é executado automaticamente ao commitar.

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

2. **GitHub Pages** habilitado com **Source = GitHub Actions**
   (Settings → Pages). O workflow publica `mobile/stable.json` no artefato do
   Pages; a URL final é
   `https://matheusvinicius1406-cpu.github.io/GasFlow/mobile/stable.json`.

3. **Ambiente `github-pages`** disponível (criado automaticamente na primeira
   execução). Se quiser aprovação manual, proteja o environment
   `mobile-release`/`github-pages` com required reviewers.

4. **Arquivo de release notes** opcional:
   `mobile/release-notes/<versão>.md` (usado no corpo da Release e como
   changelog do manifesto).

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
   - bloqueia se `versionCode` <= manifesto publicado;
   - exige os quatro secrets (falha se ausentes);
   - builda `assembleRelease` com a keystore decodificada em memória de runner;
   - roda `apksigner verify --print-certs` e compara o SHA-256 do certificado;
   - confere `applicationId`, `versionCode` e `versionName` via `aapt`;
   - gera o manifesto com SHA-256/tamanho do APK **daquela run**;
   - valida o manifesto contra `version.json` e contra o publicado;
   - cria a Release `mobile-vX.Y.Z` com APK + `stable.json`;
   - publica `mobile/stable.json` no GitHub Pages.

   > O hash do APK muda a cada build. O manifesto é sempre gerado do APK
   > publicado na mesma run — nunca reaproveite um `stable.json` antigo.

4. **Validar antes de liberar para a frota**

   - Baixar o APK da Release em um **aparelho de teste**.
   - Conferir `apksigner verify --print-certs` (SHA-256 esperado abaixo).
   - Instalar por cima da versão anterior e confirmar que dados, sessão e URL
     do servidor foram preservados.
   - Abrir o app e confirmar que o manifesto é lido e a atualização aparece.
   - Testar download, cancelamento, falta de internet, atualização opcional e
     obrigatória.
   - Só então liberar para os demais aparelhos.

5. **Aguardar a frota** detectar a atualização (checagem no boot; o app não
   força atualização opcional).

## Certificado esperado

```
SHA-256: 47:10:07:3C:B7:B4:ED:72:22:9D:07:05:A4:92:72:CA:78:C3:F9:0A:98:4A:D7:61:E5:E8:01:BF:0B:6B:D7:0C
```

O workflow falha se o APK não for assinado por este certificado.

## O que o workflow NUNCA faz

- Apagar Releases antigas.
- Republicar um `versionCode` já existente.
- Publicar downgrade.
- Usar a debug key.
- Publicar sem os secrets.
- Imprimir senha/keystore.
- Publicar o Pages se o job `release` não passou.

## Estado atual da autorização

Implementado e preparado localmente. **Não executado:** push, tag, Release,
Pages e alteração de secrets. A primeira publicação exige nova autorização e a
configuração administrativa acima.
