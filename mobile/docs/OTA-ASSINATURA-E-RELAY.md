# Onda 2 — Assinatura do manifesto OTA + credencial do relay no mobile

## 1. Assinatura do manifesto OTA

### O que mudou

O manifesto (`stable.json`/`beta.json`) carrega `manifest_signature`
(ECDSA P-256 + SHA-256, assinatura DER em base64) sobre todos os campos de
decisão — inclusive `apk_sha256`, `apk_url` e `version_code`. O app verifica
no módulo nativo Kotlin (`java.security`, sem dependência nova) antes de
cachear, avaliar ou baixar.

A partir da 1.4.2 a chave pública de produção já está embutida em
`src/logic/manifestSignature.ts` (`key_id = ota-2027-1`; chave privada fora do
repositório). O store 1.4.2 só é gerado com `--require-signature`, portanto
todo manifesto publicado já sai assinado. A flag `REQUIRE_MANIFEST_SIGNATURE`
permanece `false` até o ciclo de homologação em aparelho físico comprovar a
chave — mas manifesto assinado com chave desconhecida/adulterado continua
recusado de forma fail-closed.

Política de transição (parque instalado não quebra):

| Manifesto | Chave pública embutida | Resultado |
|---|---|---|
| sem assinatura | sim | legado aceito (HTTPS/pinagem + SHA-256 + certificado), enquanto `REQUIRE_MANIFEST_SIGNATURE=false` |
| assinado válido | sim (`ota-2027-1`) | aceito (`verified`) |
| assinado adulterado / hash trocado | sim | **recusado** |
| assinado com chave desconhecida | não | **recusado** (fail-closed — nunca vira legado) |
| sem assinatura | sim + `REQUIRE_MANIFEST_SIGNATURE=true` | **recusado** |

Anti-downgrade continua valendo igual: assinatura válida não autoriza
`version_code` menor ou igual ao instalado.

### Política anti-replay (por canal, contra o último manifesto aceito em cache)

| Situação | Resultado |
|---|---|
| `version_code` maior que o do cache | aceito (upgrade) |
| `version_code` menor que o do cache | **recusado** (`older`); cai para o cache |
| mesmo `version_code`, payload canônico idêntico | aceito (repetição idempotente do mesmo manifesto/artefato) |
| mesmo `version_code`, payload diferente | **recusado** (`divergent`) — corrija subindo `version_code` |
| mesmo `version_code`, manifesto que era assinado perde a assinatura | **recusado** (`divergent`) |
| reinstalação da mesma versão instalada | bloqueada pelo anti-downgrade (`version_code > instalado`) |
| retomada de instalação interrompida | `resumeInstall` reverifica assinatura, SHA-256/tamanho e signer do APK antes de instalar |

O payload comparado é o `canonicalManifestPayload` (campos de decisão; a
assinatura em si pode ser reemitida por ser aleatória). Sem cache válido
(primeiro boot ou dados apagados) não há referência de replay; o instalado
a ainda bloqueia downgrade por `version_code` e HTTPS/pinagem + assinatura
protegem o caminho.

### Estado atual e passo do dono (na ordem)

Estado da chave em produção (1.4.2):

- `key_id`: `ota-2027-1`;
- pública: `OTA_MANIFEST_PUBLIC_KEY_SPKI_BASE64` em
  `src/logic/manifestSignature.ts` (EC P-256 SPKI, 124 caracteres, termina em
  `==`), espelhada em `scripts/updates/trusted-keys.json` e
  `desktop/src/main/updater.ts`;
- privada: **fora do repositório**, em `C:\GasFlowData\keys\`
  (`ota-signing-private.pem`, nunca commitar/imprimir) e no secret de CI
  `GASFLOW_MANIFEST_SIGNING_KEY`;
- `REQUIRE_MANIFEST_SIGNATURE=false` (fechar só após o passo 5).

Procedimento (novo par ou rotação):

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
   em `src/logic/manifestSignature.ts`; registre a mesma pública em
   `scripts/updates/trusted-keys.json` (o gerador recusa assinar se a privada
   não corresponder). Gere um **release do app** com isso e distribua. (App
   sem a chave recusa manifesto assinado — por isso a chave entra no app ANTES
   de assinar o manifesto publicado.)
3. **Assinar ao publicar**: use o gerador de store oficial, que assina o
   manifesto e o pacote desktop e só publica com `--require-signature`:
   ```bash
   node scripts/updates/generate-updates-store.mjs \
     --desktop ... --mobile ... --channel stable \
     --public-base-url https://seu-dominio \
     --sign-key "C:\GasFlowData\keys\ota-signing-private.pem" \
     --key-id ota-2027-1 --require-signature
   ```
   Alternativa manual para manifesto avulso:
   ```bash
   node mobile/scripts/generate-manifest.mjs --apk ... --apk-url ... \
     --sign-key ~/gasflow-ota-keys/ota-signing-private.pem --key-id ota-2027-1 \
     --out dist/mobile/stable.json
   node mobile/scripts/sign-manifest.mjs dist/mobile/stable.json \
     --key ~/gasflow-ota-keys/ota-signing-private.pem --key-id ota-2027-1
   ```
4. **Conferir antes de publicar** (os dois canais, se beta estiver ativo):
   ```bash
   node mobile/scripts/validate-manifest.mjs dist/mobile/stable.json \
     --public-key ~/gasflow-ota-keys/ota-signing-public.spki.b64 \
     --key-id ota-2027-1
   ```
   Confira também que a constante embutida é EXATAMENTE o arquivo:
   `grep OTA_MANIFEST_PUBLIC_KEY_SPKI_BASE64 src/logic/manifestSignature.ts`
   deve mostrar o mesmo conteúdo de `ota-signing-public.spki.b64`, e
   `OTA_MANIFEST_KEY_ID` o mesmo `--key-id` usado ao assinar. Chave embutida
   vazia/malformada ou `key_id` embutido vazio = manifesto assinado recusado
   (fail-closed).
5. **Testar em aparelho real** (ex.: Galaxy S10): app com a chave aceita o
   manifesto assinado; adulterar um byte do manifesto publicado de teste
   faz o app recusar. Só depois disso o passo 6. **Sem aparelho físico
   conectado, este passo permanece `BLOQUEADO POR DEPENDÊNCIA EXTERNA`.**
6. **Fechar o legado** (um ciclo depois, com o parque já na versão com a
   chave): mude `REQUIRE_MANIFEST_SIGNATURE` para `true` em
   `manifestSignature.ts` e gere novo release. Pré-condições, TODAS:
   chave pública + `key_id` embutidos (passo 2), manifestos publicados
   dos canais ativos já assinados e validados (passo 4), teste em
   aparelho feito (passo 5). Ligar o REQUIRE sem chave embutida recusa
   TODO manifesto (assinado e legado) e trava o OTA até um release
   corretor instalado manualmente.

Rotação planejada: gere par novo fora do repo, embuta a pública nova +
`key_id` novo num release, distribua, e só então passe a assinar com a
privada nova. (Só uma chave ativa por vez nesta versão — durante a
transição, manifesto assinado com a chave velha é recusado por app já
com a nova, e vice-versa; coordene a virada do manifesto com a adoção
do release.)

**Vazamento/perda da chave privada**: trate como comprometida. Gere par
novo, embuta pública + `key_id` novos em release de emergência e assine
só com a nova. Apps antigos (chave velha embutida) continuam aceitando
manifesto assinado com a chave vazada até atualizarem — o certificado
do APK continua sendo a última barreira de instalação. Perda sem
vazamento: mesmo procedimento, sem urgência de emergência.

**Rollback de release quebrada**: nunca publique manifesto com
`version_code` menor (anti-downgrade e anti-replay recusam). Rollback =
novo release com o código antigo, `version_code` MAIOR que o quebrado,
manifesto assinado normalmente. Guarde APK + manifesto assinado de cada
release publicada para conseguir republicar/reassinar sem reconstruir.

## 2. Credencial assinada do relay no mobile

Protocolo do PR #105: o backend emite `relay_driver_token`
(`v1.<payload>.<hmac>`, escopo `driver.location`, TTL 24 h) no login, no
pareamento por QR e no refresh, **se** `GASFLOW_RELAY_DRIVER_SIGNING_SECRET` estiver
configurado. O mobile agora:

- captura o token no login/QR/refresh e guarda no Keystore (`gasflow.driver.relay`), nunca em
  AsyncStorage; logout limpa;
- no envio de localização em modo cloud (tracking e fila offline),
  apresenta o token assinado no header `X-Relay-Token` quando ele é do
  próprio entregador e não expirou; senão cai para o token legado
  configurado (dual-accept) ou para o envio direto com JWT;
- **não** guarda nenhum segredo compartilhado novo no APK — a assinatura
  HMAC é do backend, o relay verifica.

Se o relay recusar a credencial assinada (401/403 — revogação ou rotação
do segredo), o mobile limpa a credencial guardada e tenta o legado ou o
direto com JWT na mesma tentativa; a próxima credencial vem no próximo
login/QR/refresh.

Para fechar o achado do relay depois do merge: configurar o mesmo segredo
no backend e no relay (`RELAY_DRIVER_SIGNING_SECRET`), confirmar envio
assinado em aparelho real e só então desligar o legado
(`RELAY_LEGACY_DRIVER_TOKEN=off`) e rotacionar o token que esteve no APK.

### Refresh reemite a credencial (backend #105)

O `POST /auth/refresh` do #105 **já reemite** `relay_driver_token` com a
mesma identidade da sessão (sessão revogada/expirada/reuso/membership
ambígua não ganha token novo). O token v1 é stateless: reemitir não
invalida o anterior, que segue verificável até o próprio `exp` (TTL
24 h) — revogar um token já emitido exige expirar ou rotacionar o
segredo. Atenção à janela de renovação da sessão no backend: se ela for
curta, o aparelho volta ao login antes de o TTL do relay importar.

## 3. Homologação pendente

Sem Galaxy S10: verificação nativa ECDSA, Keystore da credencial e envio
assinado ao relay foram provados por teste unitário (Node `crypto` com o
mesmo formato DER/SPKI do Kotlin) e vetor conhecido do protocolo, **não**
em aparelho físico.
