# Onda 2 — Assinatura do manifesto OTA + credencial do relay no mobile

## 1. Assinatura do manifesto OTA

### O que mudou

O manifesto (`stable.json`/`beta.json`) pode carregar `manifest_signature`
(ECDSA P-256 + SHA-256, assinatura DER em base64) sobre todos os campos de
decisão — inclusive `apk_sha256`, `apk_url` e `version_code`. O app verifica
no módulo nativo Kotlin (`java.security`, sem dependência nova) antes de
cachear, avaliar ou baixar.

Política de transição (parque instalado não quebra):

| Manifesto | Chave pública embutida | Resultado |
|---|---|---|
| sem assinatura | qualquer | legado aceito (HTTPS/pinagem + SHA-256 + certificado), enquanto `REQUIRE_MANIFEST_SIGNATURE=false` |
| assinado válido | sim | aceito (`verified`) |
| assinado adulterado / hash trocado | sim | **recusado** |
| assinado | **não** (estado atual) | **recusado** (fail-closed — nunca vira legado) |
| sem assinatura | sim + `REQUIRE_MANIFEST_SIGNATURE=true` | **recusado** |

Anti-downgrade continua valendo igual: assinatura válida não autoriza
`version_code` menor ou igual ao instalado.

### Passo do dono para ativar (na ordem)

1. **Gerar o par fora do repositório** (o script recusa gerar dentro dele):
   ```bash
   cd mobile
   node scripts/sign-manifest.mjs --generate-keypair ~/gasflow-ota-keys
   ```
   Guarde `ota-signing-private.pem` com backup cifrado (gerenciador de
   senhas/cofre). **Nunca commite a chave privada.** Perder a chave =
   gerar outra e repetir o ciclo abaixo; vazar a chave = qualquer um
   assina manifesto (ainda precisaria do certificado do APK para
   instalar, mas a camada cai).
2. **Embutir a pública**: cole o conteúdo de `ota-signing-public.spki.b64`
   em `OTA_MANIFEST_PUBLIC_KEY_SPKI_BASE64` e defina `OTA_MANIFEST_KEY_ID`
   (ex.: `ota-2026-1`) em `src/logic/manifestSignature.ts`. Gere um
   **release do app** com isso e distribua. (App sem a chave recusa
   manifesto assinado — por isso a chave entra no app ANTES de assinar
   o manifesto publicado.)
3. **Assinar ao publicar**, de uma das formas:
   ```bash
   node scripts/generate-manifest.mjs --apk ... --apk-url ... \
     --sign-key ~/gasflow-ota-keys/ota-signing-private.pem --key-id ota-2026-1 \
     --out dist/mobile/stable.json
   # ou, manifesto já gerado:
   node scripts/sign-manifest.mjs dist/mobile/stable.json \
     --key ~/gasflow-ota-keys/ota-signing-private.pem --key-id ota-2026-1
   ```
4. **Conferir antes de publicar**:
   ```bash
   node scripts/validate-manifest.mjs dist/mobile/stable.json \
     --public-key ~/gasflow-ota-keys/ota-signing-public.spki.b64
   ```
5. **Fechar o legado** (um ciclo depois, com o parque já na versão com a
   chave): mude `REQUIRE_MANIFEST_SIGNATURE` para `true` em
   `manifestSignature.ts` e gere novo release. A partir daí manifesto sem
   assinatura é recusado.

Rotação: gere par novo, embuta a pública nova + `key_id` novo num release,
depois passe a assinar com a privada nova. (Só uma chave ativa por vez
nesta versão.)

## 2. Credencial assinada do relay no mobile

Protocolo do PR #105: o backend emite `relay_driver_token`
(`v1.<payload>.<hmac>`, escopo `driver.location`, TTL 24 h) no login e no
pareamento por QR, **se** `GASFLOW_RELAY_DRIVER_SIGNING_SECRET` estiver
configurado. O mobile agora:

- captura o token no login/QR (e no refresh, se o backend passar a
  reemitir) e guarda no Keystore (`gasflow.driver.relay`), nunca em
  AsyncStorage; logout limpa;
- no envio de localização em modo cloud (tracking e fila offline),
  apresenta o token assinado no header `X-Relay-Token` quando ele é do
  próprio entregador e não expirou; senão cai para o token legado
  configurado (dual-accept) ou para o envio direto com JWT;
- **não** guarda nenhum segredo compartilhado novo no APK — a assinatura
  HMAC é do backend, o relay verifica.

Para fechar o achado do relay depois do merge: configurar o mesmo segredo
no backend e no relay (`RELAY_DRIVER_SIGNING_SECRET`), confirmar envio
assinado em aparelho real e só então desligar o legado
(`RELAY_LEGACY_DRIVER_TOKEN=off`) e rotacionar o token que esteve no APK.

### Bloqueio conhecido (backend, fora desta frente)

O `POST /auth/refresh` do #105 **não reemite** `relay_driver_token` (só
login e QR emitem). Com TTL de 24 h, um aparelho que fica logado por dias
só renovando o refresh perde a credencial assinada e volta ao
legado/direto até o próximo login. O mobile já captura o campo se ele
vier no refresh; falta o backend incluí-lo na resposta do refresh
(mesmo `_relay_driver_credential(user)` do login).

## 3. Homologação pendente

Sem Galaxy S10: verificação nativa ECDSA, Keystore da credencial e envio
assinado ao relay foram provados por teste unitário (Node `crypto` com o
mesmo formato DER/SPKI do Kotlin) e vetor conhecido do protocolo, **não**
em aparelho físico.
