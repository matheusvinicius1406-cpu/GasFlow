# Atualização de APK (auto-update)

A partir da **1.2.2** o app do entregador atualiza sozinho, usando o **store
próprio do GasFlow** (sem depender de GitHub Releases nem GitHub Pages).

- **Manifesto estável:** `{publicBaseUrl}/updates/mobile/stable.json`
- **Manifesto beta (separado):** `{publicBaseUrl}/updates/mobile/beta.json`
- **APK:** `{publicBaseUrl}/updates/releases/{channel}/GasFlowDriver-{versão}.apk`
- **`publicBaseUrl`:** definido em `mobile/version.json` (embutido no build).
  Os hosts aceitos para `apk_url` são o host HTTPS do `publicBaseUrl`
  configurado (e o `lanFallbackBaseUrl`, quando definido). GitHub e hosts
  genéricos são recusados.

> O manifesto é sempre a autoridade e aponta para o binário exato + SHA-256 +
> tamanho. A URL precisa ser HTTPS, sem credenciais e sem porta fora da 443.

## Fluxo

1. **Boot:** 1,5 s após abrir, o app consulta o manifesto do canal em segundo
   plano. Falha de rede/offline é silenciosa e **não bloqueia** login nem uso.
2. **Validação do manifesto:** schema, `application_id`, canal, `versionCode`,
   runtime, URL HTTPS + host autorizado, SHA-256, tamanho, data, changelog e
   assinatura (`manifest_signature`, ECDSA P-256) quando presente. Manifesto
   assinado com chave desconhecida/adulterado é recusado (fail-closed).
3. **Decisão:** `version_code` igual/menor nunca é atualização (bloqueio de
   downgrade). Atualização obrigatória vem de `minimum_supported_version_code`
   — não do campo `mandatory` sozinho.
4. **UI:** só aparece quando existe atualização. Mostra versão atual → nova,
   changelog e tamanho. Opcional pode ser adiada (por `versionCode`);
   obrigatória não pode ser dispensada. O login continua funcionando.
5. **Download:** streaming nativo para `cacheDir/apk-updates`, com progresso
   real e cancelamento. Sem `Content-Length`, a UI mostra bytes baixados.
6. **Verificação antes de instalar:**
   - tamanho do arquivo;
   - SHA-256 calculado no device;
   - `applicationId`;
   - `versionCode` e `versionName`;
   - SHA-256 do certificado do APK **igual ao da instalação atual**.
   Qualquer divergência rejeita o arquivo — nada é entregue ao Android.
7. **Instalação:** `PackageInstaller` (API oficial), com confirmação do
   usuário. Se "instalar apps desconhecidos" estiver bloqueado, o app abre as
   configurações e permite retomar sem baixar de novo. **Não existe instalação
   silenciosa** e o app não tenta contornar a confirmação do Android.
8. **Cache:** o último manifesto válido é guardado por canal. Ele é
   **revalidado** antes de uso; cache nunca é fonte de confiança. Se a rede
   cair, o app ainda pode avisar da atualização usando o cache.

## Manifesto (schema v1)

```json
{
  "schema_version": 1,
  "application_id": "com.gasflowdriver",
  "channel": "stable",
  "version_name": "1.4.2",
  "version_code": 12,
  "minimum_supported_version_code": 11,
  "runtime_version": "gasflow-rn076-1",
  "apk_url": "https://gasflow.exemplo.com/updates/releases/stable/GasFlowDriver-1.4.2.apk",
  "apk_sha256": "<64 hex>",
  "apk_size_bytes": 52836098,
  "release_date": "2027-01-01",
  "changelog": ["..."],
  "mandatory": false,
  "minimum_supported_android": 24,
  "manifest_signature": {
    "algorithm": "ecdsa-p256-sha256",
    "key_id": "ota-2027-1",
    "signature": "<DER base64>"
  }
}
```

## Gerar e validar localmente

O caminho oficial é gerar o store completo (Desktop + Mobile) com assinatura
obrigatória:

```bash
node scripts/updates/generate-updates-store.mjs \
  --desktop "dist-release/1.4.2-artifacts/GasFlow-Desktop-Setup-1.4.2.exe" \
  --mobile  "dist-release/1.4.2-artifacts/GasFlowDriver-1.4.2.apk" \
  --public-base-url "https://gasflow.exemplo.com" \
  --sign-key "C:\\GasFlowData\\keys\\ota-signing-private.pem" \
  --key-id ota-2027-1 \
  --require-signature

node mobile/scripts/validate-manifest.mjs updates/mobile/stable.json \
  --current-version-code 0 \
  --public-key "C:\\GasFlowData\\keys\\ota-signing-public.spki.b64" \
  --key-id ota-2027-1
```

Alternativa manual para um manifesto avulso:

```bash
cd mobile
node scripts/generate-manifest.mjs \
  --apk dist/GasFlowDriver-1.4.2.apk \
  --apk-url https://gasflow.exemplo.com/updates/releases/stable/GasFlowDriver-1.4.2.apk \
  --changelog-file release-notes/1.4.2.md \
  --sign-key "C:\\GasFlowData\\keys\\ota-signing-private.pem" \
  --key-id ota-2027-1 \
  --out dist/mobile/stable.json

node scripts/validate-manifest.mjs dist/mobile/stable.json \
  --current-version-code 11 \
  --public-key "C:\\GasFlowData\\keys\\ota-signing-public.spki.b64" \
  --key-id ota-2027-1
```

`generate-manifest` calcula hash/tamanho do APK real e passa o resultado pelo
mesmo validador do app. `validate-manifest` também confere coerência com
`version.json`, assinatura e bloqueio de downgrade/republicação.

> **O SHA-256 muda a cada build** (mesmo com o mesmo código). Gere o manifesto
> sempre a partir do APK exato que será publicado e nunca reaproveite hash de
> um build anterior. O workflow de release faz isso na mesma run.

## Recuperação

Se o download falhar, o app mostra erro e permite **tentar de novo**. Se o
arquivo for corrompido, ele é rejeitado e o usuário pode baixar novamente. Se o
manifesto estiver inválido, o app tenta o cache e, sem cache, segue offline —
o app nunca trava no boot por causa do atualizador.

## O que ainda depende de validação física

- Download real, progresso e cancelamento em aparelho.
- Permissão "instalar apps desconhecidos" e retomada.
- Instalação por cima preservando dados/sessão/servidor.
- Assinatura e `versionCode` do APK publicado.
- Atualização obrigatória e opcional no device.
- Aceitação do manifesto assinado com a chave embutida `ota-2027-1` e recusa
  de manifesto adulterado.

Sem aparelho ADB conectado, esses itens permanecem **implementados, mas não
validados fisicamente** (`BLOQUEADO POR DEPENDÊNCIA EXTERNA`).
