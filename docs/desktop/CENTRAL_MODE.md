# Desktop: modo central (Home Server) e modo local

## 1. O que estava errado

O Desktop subia sempre o seu próprio backend. A função que calculava a URL era:

```ts
export function backendUrl(apiUrl: string): string {
    return `http://127.0.0.1:${backendPort(apiUrl)}`;
}
```

Ela **descartava o host**. Configurar `https://gasflow.exemplo.com` em
`gasflowApiUrl` produzia `http://127.0.0.1:8000`: era estruturalmente impossível
apontar o Desktop para o Home Server. O app operava sempre contra o SQLite em
`userData`, um banco que o painel web nunca vê.

## 2. Os dois modos

| | `central` (principal) | `local` (contingência) |
|---|---|---|
| Backend | Home Server (processo externo) | uvicorn embutido, `127.0.0.1` |
| Banco | PostgreSQL central | SQLite em `userData` |
| Gateway WhatsApp | do Home Server | local |
| Agente local | não sobe | sobe |
| Impressão | **local** (a impressora está na máquina) | local |
| Relay do entregador | **local** (escuta o app do entregador) | local |

`mode: "local"` é o **default**: nenhuma instalação existente muda de
comportamento sem uma escolha explícita do operador.

## 3. Configuração

`%APPDATA%\GasFlow\settings.json`:

```jsonc
{
  "mode": "central",
  "centralUrl": "https://gasflow.exemplo.com"
}
```

Regras de validação (`normalizeServerUrl`):

- apenas `http`/`https` — `file:`, `javascript:`, `data:` recusados;
- sem credenciais embutidas (`user:senha@host`);
- sem query string nem fragmento;
- **host remoto exige HTTPS**; HTTP é aceito apenas em loopback
  (`localhost`, `127.0.0.1`, `::1`) para homologação local;
- barra final removida.

Configuração inválida é **fail-closed**: o app mostra um diálogo e encerra. Ele
**não** cai para o backend local — cair esconderia o erro enquanto o operador
acharia estar no banco central.

## 4. Por que não sincronizar os dois bancos

O modo central deliberadamente **não** sobe backend local. Ler e escrever em
dois bancos exige contrato de dados, resolução de conflito e idempotência, e
qualquer atalho produz divergência silenciosa (pedido no SQLite, cliente no
PostgreSQL). A migração de uma instalação é uma decisão operacional, não um
efeito colateral de configuração.

## 5. Credenciais

Antes: `gasflowToken`, `backendAdminPassword`, `waApiKey` e `relayToken` em
**texto puro** em `settings.json`, e a senha do admin também em `LOGIN.txt`.

Agora:

- os segredos vão para `secrets.bin`, cifrado pelo `safeStorage` (DPAPI no
  Windows);
- `settings.json` fica sem eles;
- `LOGIN.txt` deixa de conter a senha (apenas indica onde consultá-la).

Migração automática no boot, na ordem segura: lê o texto puro → cifra → regrava
o JSON sem os segredos → só então o valor antigo deixa de existir. Se o
armazenamento seguro **não** estiver disponível, nada é apagado
(`blocked=true`) — apagar sem conseguir cifrar deixaria o usuário sem acesso.

`safeStorage` protege o segredo **em repouso**. Ele não autentica ninguém: a
autenticação continua sendo do servidor (JWT). Confundir os dois é o erro que a
própria documentação do Electron alerta para não cometer.

## 6. Endurecimento da janela

| Item | Antes | Agora |
|---|---|---|
| Política de navegação | nenhuma | `will-navigate` só permite a origem do backend |
| Links externos | abriam janela Electron nova | `setWindowOpenHandler` → `shell.openExternal`, janela negada |
| Permissões de dispositivo | sem handler | `setPermissionRequestHandler` nega tudo |
| `sandbox` | só no painel WhatsApp Web | `sandbox: true` na janela principal |

O preload só usa `require("electron")`, que continua disponível sob sandbox.

## 7. Atualizador

`electron-updater` foi preservado (provider GitHub, NSIS, `allowDowngrade:
false`, checagem em 15 s e a cada 6 h).

**Não corrigido — bloqueado por dependência externa:** o instalador não é
assinado (Authenticode). `electron-builder.yml` declara a ausência de
certificado e o SmartScreen mostra aviso. Sem certificado de code signing não
existe como provar a origem do binário; a documentação do pipeline está
preparada para recebê-lo.

## 8. Credenciais de impressão e relay no modo central

Impressão e relay continuam sendo executados **nesta máquina** (a térmica USB
e a escuta do App do Entregador estão nela), mas a autenticação contra o Home
Server mudou:

- o Desktop **não gera** chave local de serviço quando `mode: "central"`;
- o administrador registra o computador
  (`POST /admin/service-credentials/devices`) e instala a chave devolvida em
  **Configurações → Impressora → Credencial deste computador**
  (tipo “Dispositivo (central)”);
- a chave fica no cofre DPAPI (`deviceServiceKey`), nunca no `settings.json`;
- sem credencial, os dois serviços não iniciam (fail-closed) e o log/notificação
  explicam o que falta;
- uma chave global (`PRINTER_SERVICE_KEY`/`RELAY_SERVICE_KEY`) **não** é
  distribuída aos desktops: ela daria a qualquer máquina acesso de todos os
  tenants e não seria revogável por dispositivo.

Rotação, revogação e recuperação (cofre perdido) estão em
`docs/security/SERVICE_CREDENTIALS.md`.
