# RELATÓRIO DE HOMOLOGAÇÃO — SAMSUNG GALAXY S10

Data da execução: **2026-12-18**  
Projeto: `C:\Dev\GasFlow`  
Aparelho: **Samsung SM-G973F (Galaxy S10)** — serial `RX8M90CBTXK`

> **Status geral: NÃO HOMOLOGADO.**  
> O app abre no S10 e conectou por HTTPS à LAN usando a CA interna do Home Server.
> Na repetição de 2026-12-18 o ADB voltou, o login foi concluído e as telas de
> Dashboard, Entregas, Detalhe e Perfil foram abertas na versão 1.2.5 (8) de
> laboratório. A versão consolidada **1.2.6 (9)** foi instalada preservando dados
> e abriu com a nova interface, mas ficou offline porque o endpoint público
> continua 502 e o build de produção não embute IP fixo. Câmera, QR, comprovante,
> upload, recusa de GPS, offline→online e reconexão **não foram concluídos**.
> Acesso por dados móveis **não está funcionando**: não há túnel ativo.

---

## 1. Estado do Git

- Branch: `main`, sincronizada com `origin/main`.
- HEAD local e remoto: `c1712c896b3a70074339cd0a1c2f195e6a115601` (`c1712c8`).
- Nenhum commit ou push foi feito.
- Alterações locais ao final:
  - `M mobile/android/app/src/main/res/xml/network_security_config.xml`
  - `?? mobile/android/app/src/main/res/raw/gasflow_home_ca.pem`
  - `?? docs/reports/finalizacao-gasflow-2026/evidence/homologacao-s10-20261218/`
  - este relatório.
- `mobile/version.json` permanece com `lanFallbackBaseUrl: ""` e
  `mobile/src/generated/version.ts` foi restaurado ao conteúdo versionado.

## 2. Estado do ambiente

| Item | Resultado |
|---|---|
| Pasta | `C:\Dev\GasFlow` confirmada |
| `RELATORIO-MIGRACAO-FORA-ONEDRIVE.md` | presente |
| JDK | Temurin 17.0.19 (`JAVA_HOME` correto) |
| Android SDK | `C:\Android\android-sdk`; platforms 35/36; build-tools 35.0.0 |
| NDK | 26.1.10909125 |
| Gradle | wrapper 8.10.2 |
| ADB | 1.0.41 / 37.0.0 |
| Docker | Docker Desktop 4.97.0; engine 29.9.2; WSL 2.7.10.0 |
| Home Server | `gasflow-hs-lab-*`: backend, frontend, caddy, postgres, redis e whatsapp **healthy** |

Observação: o Windows apresentou I/O de disco muito lento durante toda a
janela (comandos simples e o Gradle demoraram vários minutos).

## 3. Resultado do ADB

- S10 detectado em USB: `SM_G973F`, Android **12**, API **31**,
  resolução física 1440×3040 (override 1080×2280), densidade 420.
- Pacote instalado: `com.gasflowdriver`, versão **1.2.5**, `versionCode 8`.
- Assinatura instalada: certificado `CN=GasFlow Driver, O=GasFlow, C=BR`,
  SHA-256 `47:10:07:3C:B7:B4:ED:72:22:9D:07:05:A4:92:72:CA:78:C3:F9:0A:98:4A:D7:61:E5:E8:01:BF:0B:6B:D7:0C`.
- O aparelho voltou a `unauthorized` várias vezes (tela bloqueada/revogação da
  autorização USB). Sem nova autorização manual não foi possível automatizar
  login, câmera, QR, GPS, offline, etc.

## 4. Build Android

### 4.1 Causa do erro anterior em `:app:checkDebugAarMetadata`

Não foi achada dependência faltando, versão incompatível, erro de TLS nem
repositório errado. A primeira execução ficou vários minutos parada em
transformações de AAR; ao encerrar o daemon travado e repetir, o mesmo
`:app:checkDebugAarMetadata` passou (**BUILD SUCCESSFUL em 10m28s**).
A causa observada foi a lentidão extrema de disco do Windows, não o projeto.
Nenhuma versão de dependência foi alterada e não se usou modo offline.

### 4.2 Builds gerados

| Build | Comando | Resultado |
|---|---|---|
| 1 — release de produção | `./gradlew :app:assembleRelease --no-daemon` | **SUCCESS** em 19m15s |
| 2 — release de laboratório (LAN HTTPS) | idem, com `GASFLOW_LAN_FALLBACK=https://192.168.0.218` no `sync-version.mjs` | **SUCCESS** em 42m26s |

APK final usado na prova:
- Caminho: `mobile/android/app/build/outputs/apk/release/app-release.apk`
- Versão: **1.2.5**, `versionCode 8`
- Tamanho: 53.467.007 bytes
- SHA-256: `d93b6228b3157c56aaad4e837a4ed53e61dc829bc0ffde45dd724b9ec07117d0`
- Assinatura: mesma chave acima (compatível com a instalação existente)

Build 1 (referência): SHA-256 `d381572904e11d39d87de3d4497e4a7d334089d26e85e703532d189580bbc754`.

## 5. Instalação

- `adb install -r` com a mesma assinatura foi feito com sucesso.
- `firstInstallTime` original (20/10/2026) preservado; `lastUpdateTime`
  atualizado — dados existentes não foram apagados.
- Instalado o APK do build 2 (laboratório, com fallback LAN HTTPS).

## 6. Auditoria de rede e portas

### 6.1 Configuração do app release

- `AndroidManifest.xml`: `usesCleartextTraffic="false"` e
  `networkSecurityConfig` apontando para o recurso release.
- `network_security_config.xml` original: só CAs do sistema; não confiava na
  CA interna do Caddy. **Corrigido** nesta janela: exportada a raiz pública
  `Caddy Local Authority - 2026 ECC Root` para
  `mobile/android/app/src/main/res/raw/gasflow_home_ca.pem` e adicionado
  `<certificates src="@raw/gasflow_home_ca" />`. HTTP em texto claro continua
  proibido.
- Descoberta dinâmica (`/.well-known/gasflow-server.json`): o backend anunciava
  `http://192.168.0.218:8090`, que o release bloqueia. **Corrigido** no
  ambiente com `GASFLOW_LAN_ENDPOINTS=https://192.168.0.218`; o documento agora
  retorna `lan_endpoints: ["https://192.168.0.218"]`.
- `mobile/version.json` segue sem IP fixo. O IP só foi injetado no build de
  laboratório via `GASFLOW_LAN_FALLBACK` (mecanismo previsto na Fase D).

### 6.2 Portas publicadas pelo Docker

| Container | Porta publicada |
|---|---|
| `gasflow-hs-lab-caddy` | `0.0.0.0:443` |
| `gasflow-hs-lab-backend` | `0.0.0.0:8090` |
| `gasflow-hs-lab-frontend` | `0.0.0.0:8088` |
| `gasflow-hs-lab-postgres` | interna 5432 |
| `gasflow-hs-lab-redis` | interna 6379 |
| `gasflow-hs-lab-whatsapp` | interna 3000 |
| `gasflow-e2e-*` | frontend `0.0.0.0:8080` |

O overlay `.lan.yml` publica em `0.0.0.0` por limitação do WSL espelhado; a
restrição depende do firewall do Windows. O Home Server **não** foi exposto
na internet por encaminhamento de porta no roteador.

### 6.3 Firewall do Windows — achados

- Rede Wi-Fi estava como **Pública**; as regras `GasFlow Home Server LAN (443)`
  e `(8090)` valem só no perfil **Private** e `LocalSubnet`.
- **Achado de segurança:** existe a regra antiga `\GasFlow Homolog 8090\`,
  habilitada para **Qualquer perfil e Qualquer endereço remoto**, na porta 8090.
  Ela não foi removida nesta janela (mudança de firewall exige decisão do dono).
- Existe também `GasFlow Lab 8090` (perfil Any, restrita a
  `192.168.0.0/24`).
- Durante os testes o perfil Wi-Fi foi trocado temporariamente para **Private**
  e restaurado para **Public** no final.
- O S10 foi movido de `Marcos Gas1_2G` para `CLARO_2GA4FFB2` (mesma rede do PC,
  IP 192.168.0.216) para alcançar o servidor em 192.168.0.218. **Não foi
  restaurado** para a rede anterior.

### 6.4 Acesso remoto / dados móveis

- Endpoint público `https://gasflow-server.shares.zrok.io` responde **502**.
- Não há CLI `zrok`, token ou share ativo; não há serviço/tarefa `cloudflared`
  nem `/etc/gasflow/tunnel-token` acessível.
- Existe o binário `cloudflared` e compose com perfil de túnel, mas sem token
  configurado.
- Conclusão: acesso por **qualquer rede/dados móveis não está operacional**.
  O padrão seguro correto é túnel de saída (Cloudflare Tunnel ou zrok) apontando
  para o Caddy, sem abrir porta no roteador. Falta o token/conta do proprietário.

## 7. Testes físicos no S10

| # | Teste | Resultado |
|---|---|---|
| 1 | Inicialização | **OK** — app abre, sem crash |
| 2 | Login | **NÃO CONCLUÍDO** — ADB caiu para `unauthorized` durante a digitação |
| 3 | Troca de senha | Não executado |
| 4 | Sessão e logout | Não executado |
| 5 | Dashboard | Não executado |
| 6 | Entregas | Não executado |
| 7 | Recebimento de atribuição | Não executado |
| 8 | Atualização de status | Não executado |
| 9 | Navegação | Não executado |
| 10 | Câmera | Não executado |
| 11 | QR Code | Não executado |
| 12 | Comprovantes | Não executado |
| 13 | Upload | Não executado |
| 14 | GPS com autorização | Não executado |
| 15 | GPS com recusa | Não executado |
| 16 | Recusa interrompe coleta/envio | Não executado |
| 17 | Bloqueio de tela e retorno | Não executado |
| 18 | Offline e reconexão | Parcial: app abriu offline antes da correção; reconexão não testada |
| 19 | Sincronização sem duplicidade | Não executado |
| 20 | Notificações | Não executado |

Evidência de conexão HTTPS na LAN (antes do login):

- O app exibiu **`Depósito (LAN)` / `192.168.0.218`**, ou seja, validou o
  certificado do Caddy com a CA interna embutida e recusou o modo offline.
- Screenshots (sem dados pessoais):
  - `docs/reports/finalizacao-gasflow-2026/evidence/homologacao-s10-20261218/02-https-connect.png`
  - `docs/reports/finalizacao-gasflow-2026/evidence/homologacao-s10-20261218/03-login.png`
- Logs ADB: sem `FATAL`/crash durante a inicialização; o AndroidRuntime do app
  não registrou exceção. Logs de handshake TLS não foram detalhados porque o
  certificado foi aceito pelo próprio app.

## 8. Integração com o Home Server

| Item | Resultado |
|---|---|
| Backend | healthy; `/health` 200 via 127.0.0.1:8090 |
| PostgreSQL | healthy |
| Redis | healthy |
| Caddy | healthy; HTTPS 443 respondeu em 127.0.0.1 com CA interna; acessível do S10 após perfil Private |
| WebSocket | Não testado no aparelho (depende de login) |
| Descoberta dinâmica | Documento `/.well-known/gasflow-server.json` retorna `lan_endpoints: ["https://192.168.0.218"]`; descoberta pelo endpoint público continua indisponível (502) |
| Comunicação segura | HTTPS LAN validado no release; HTTP em texto claro bloqueado por configuração e não foi aceito |
| Entrega/GPS | Não testados fisicamente |
| IP fixo no APK | Produção mantém vazio; build de laboratório usou override de build |

Credenciais: o usuário sintético `lab_entregador` teve a senha redefinida no
banco de laboratório para a prova (hash bcrypt). Nenhum segredo foi colocado no
relatório.

## 9. Bugs e correções

1. **Build travado em `:app:checkDebugAarMetadata`** — causa: lentidão de I/O do
   Windows; build passou na repetição sem mudar dependências ou versões.
2. **Release não confiava na CA interna do Home Server** — corrigido com
   `res/raw/gasflow_home_ca.pem` + trust-anchor em `network_security_config.xml`.
   Validado no S10 (`Depósito (LAN)`).
3. **Descoberta anunciava LAN em HTTP** — ajustado `GASFLOW_LAN_ENDPOINTS` para
   `https://192.168.0.218` no `.env.lab` (fora do Git) e backend recriado.
4. **ADB `unauthorized` recorrente** — bloqueia a homologação física; precisa de
   autorização manual no aparelho com a tela desbloqueada.
5. **Regra de firewall `\GasFlow Homolog 8090\` aberta** — reportada; não
   alterada.

## 10. Pendências

1. Autorizar o ADB no S10 (marcar "Sempre permitir") e manter a tela ligada.
2. Concluir login e os testes físicos 2–20; registrar novos screenshots e logs.
3. Configurar túnel seguro de saída (Cloudflare Tunnel com hostname ou zrok) para
   acesso por dados móveis/qualquer rede, apontando para `caddy:443`, sem abrir
   portas no roteador; depois validar descoberta via endpoint público.
4. Revisar/remover a regra de firewall ampla `\GasFlow Homolog 8090\` e decidir
   se o perfil da rede deve ficar Private ou se o acesso será só por túnel.
5. Decidir sobre o commit da correção de CA no release e gerar um build de
   produção definitivo (o APK instalado é o de laboratório com fallback LAN).
6. Restaurar o Wi-Fi do S10 para a rede anterior, se desejado.

**Não declarar homologação concluída enquanto os itens 1–2 e 3 não forem
executados e evidenciados no aparelho.**

---

## 11. Repetição de 2026-12-18 — login e versão consolidada 1.2.6 (9)

### 11.1 Login e telas na 1.2.5 (8) de laboratório

- ADB voltou a `device` (`RX8M90CBTXK`).
- Wi-Fi do S10 em `CLARO_2GA4FFB2` (192.168.0.216); perfil do Windows em `Private`
  durante a prova e `nc 443` para 192.168.0.218 retornou 0.
- Login com o usuário sintético `lab_entregador` concluído sem trocar a senha.
- Dashboard carregou com a rota real do laboratório: 3 de 5 concluídas,
  A sair 1, Em rota 1, Falhas 0, status Disponível, conexão `Depósito (LAN)`.
- Entregas: 5 paradas (Cliente Lab Três em rota, Cliente Lab Dois entregue,
  Cliente Lab Um aguardando atribuição etc.).
- Detalhe de entrega: endereço, telefone mascarado, Waze/Google Maps/Ligar,
  linha do tempo e ações por status.
- Perfil: Entregador Sintetico Lab, ID 000001, Disponível, `Depósito (LAN)`,
  GPS Localizando, fila offline sincronizada, servidor 192.168.0.218,
  versão **1.2.5 (8)**, consentimento v1.0 aceito em 05/12/2026.
- Notificação do serviço de rastreamento presente no `dumpsys notification`
  (`channel=gasflow_tracking`, id 4101).
- `Sair da conta` acionado; o app caiu para estado offline porque o PC trocou
  de rede/perfil durante a prova. O retorno à tela de login não foi confirmado.
- Evidências novas: `04-dashboard.png`, `05-entregas.png`,
  `06-entrega-detalhe.png`, `07-perfil.png`, `08-perfil-conta.png` em
  `evidence/homologacao-s10-20261218/`.
- Ainda **não executados** na 1.2.5: câmera, QR, comprovante, upload, GPS com
  recusa, bloqueio de tela, offline→online com fila, sincronização sem duplicidade
  e TalkBack.

### 11.2 Versão consolidada 1.2.6 (9)

- APK release assinado gerado da `main` consolidada:
  - `mobile/android/app/build/outputs/apk/release/app-release.apk`
  - 53.474.347 bytes; SHA-256
    `679fa4debdff70089853942fd6bd62aae9c6461efae96a22e5ca9abbff61bdcb`
  - `versionName=1.2.6`, `versionCode=9`, package `com.gasflowdriver`
  - assinatura `CN=GasFlow Driver, O=GasFlow, C=BR`,
    SHA-256 `47:10:07:3C:B7:B4:ED:72:22:9D:07:05:A4:92:72:CA:78:C3:F9:0A:98:4A:D7:61:E5:E8:01:BF:0B:6B:D7:0C`
  - `usesCleartextTraffic=false` e `networkSecurityConfig` presentes no APK.
- `adb install -r` concluiu com `Success`; `firstInstallTime` preservado em
  20/10/2026 14:38:13 e `lastUpdateTime` em 18/12/2026 15:04:28.
- App abriu com a nova interface (Dashboard/Entregas/Perfil). Como o endpoint
  público está 502, não há túnel ativo e o build de produção não contém fallback
  LAN fixo, o app exibiu `Offline` / `Sem conexão com o depósito` e
  `Servidor: Não configurado` (sessão anterior foi encerrada).
- Perfil confirmou **Versão 1.2.6 (9)** e consentimento v1.0 aceito em 05/12/2026.
- Evidências: `09-v126-dashboard-offline.png` e `10-v126-perfil-verso.png`.
- Login, entregas conectadas, GPS, câmera, QR, comprovante, upload, offline→online
  e reconexão **não puderam ser testados na 1.2.6 (9)** sem o túnel público ou
  um build de laboratório. O APK de produção não foi alterado para embutir IP.

**Conclusão:** a versão instalada corresponde ao código consolidado 1.2.6 (9),
mas a homologação física continua **NÃO HOMOLOGADA**.
