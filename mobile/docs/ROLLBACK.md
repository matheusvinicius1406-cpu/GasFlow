# Rollback e recuperação — app do entregador

## Regras invioláveis

- **Nunca** apagar Releases antigas — elas são o último APK bom disponível.
- **Nunca** reduzir `versionCode`.
- **Nunca** trocar `applicationId`.
- **Nunca** trocar o certificado de assinatura.
- **Nunca** desinstalar o app como forma de "atualizar" — desinstalar apaga
  dados locais, fila offline e sessão.
- **Nunca** publicar no manifesto estável um `version_code` menor/igual ao que
  já está instalado: o app bloqueia downgrade e o usuário ficaria sem saída.

## Cenário 1 — versão nova com bug, mas instalável

O caminho correto é **corrigir e publicar uma versão maior**:

1. Corrigir o código.
2. Incrementar `versionName` e `versionCode` em `mobile/version.json`
   (`versionCode` > versão com bug).
3. `npm run version:sync` + testes.
4. Tag `mobile-vX.Y.Z` e pipeline.
5. Publicar a Release e o novo manifesto.

Isso preserva dados e permite que quem já atualizou receba a correção.

## Cenário 2 — versão nova quebrou a instalação/download

1. **Não apague** a Release com bug (rastreabilidade e auditoria).
2. Corrija o problema (ex.: URL/hash errados) e publique uma versão **maior**.
3. Se o problema for só o manifesto (ex.: hash divergente), publique um novo
   manifesto corrigido **para uma versão maior** — ou, se a versão com bug
   ainda não chegou aos aparelhos, aponte o estável de volta para a última
   versão boa **apenas se** ela tiver `versionCode` maior que o instalado nos
   aparelhos afetados. Caso contrário, a correção precisa ser uma versão nova.

> O app nunca instala `version_code` menor/igual ao instalado. "Voltar o
> manifesto" só funciona para aparelhos que ainda não subiram de versão.

## Cenário 3 — manifesto publicado inválido

Sintomas: app fica offline na checagem ou mostra erro de manifesto inválido.
O app não trava: usa cache válido ou segue sem atualização.

1. Rodar `node scripts/validate-manifest.mjs <manifesto>` localmente.
2. Corrigir o JSON (URL HTTPS/host, SHA-256, tamanho, versão, app id).
3. Republicar o Pages com o manifesto corrigido (nova run do workflow a partir
   de uma tag válida, ou procedimento administrativo autorizado).
4. Confirmar com `curl` que a URL pública devolve o JSON esperado.

## Cenário 4 — aparelho preso em "atualização obrigatória"

1. Confirmar que o manifesto aponta para um APK existente e válido.
2. Verificar a conectividade do aparelho (Wi-Fi/dados) e o horário do sistema.
3. Conferir se "instalar apps desconhecidos" está permitido para o GasFlow.
4. Como último recurso, instalar o APK da Release por sideload
   (`adb install -r`) — **sem desinstalar** — preservando os dados.
5. Se o APK de destino tiver assinatura diferente, o Android recusa. Nesse caso
   **não** desinstale: o certificado foi trocado indevidamente e exige
   investigação (nunca deve acontecer no fluxo normal).

## Preservação de dados

Atualização normal (`PackageInstaller`, mesma assinatura, `versionCode` maior)
preserva:

- sessão e tokens no Keychain/Keystore;
- URL do servidor;
- consentimento LGPD;
- fila offline;
- configurações locais.

**Desinstalar** apaga tudo isso. O rollback nunca deve passar por desinstalação.

## Checklist pós-incidente

- [ ] Versão com bug continua disponível na Release?
- [ ] Versão corrigida tem `versionCode` maior?
- [ ] Assinatura é a mesma (`47:10:...:0C`)?
- [ ] Manifesto passou em `validate-manifest.mjs`?
- [ ] APK foi testado em aparelho de teste antes da frota?
- [ ] Dados/sessão/servidor preservados após instalar por cima?
