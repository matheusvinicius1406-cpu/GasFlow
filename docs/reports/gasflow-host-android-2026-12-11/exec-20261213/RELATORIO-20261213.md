# GasFlow — Host + Homologação Android — execução de 2026-12-13

> Execução real no Windows, com o Samsung Galaxy S10 físico (`RX8M90CBTXK`).
> Nada foi commitado, enviado ao remoto, apagado do Docker ou reiniciado.
> Senhas e tokens não aparecem neste relatório.

## Resumo

| Item | Resultado |
|---|---|
| Testes do app | **297/297** (3 execuções) |
| Typecheck do app | **exit 0** |
| Backend `test_mobile_version.py` | **7/7** |
| APK | **1.2.5 (versionCode 8)**, `com.gasflowdriver`, mesma assinatura |
| Ciclo no S10 (iniciar → chegar → concluir) | **APROVADO** com conferência no banco |
| Estoque | 1 movimento `SALE` (−1 cheio / +1 vazio), sem duplicidade |
| Idempotência / replay | **APROVADO** (replay recusado, sem segunda baixa) |
| Timeline `PENDING` | **APROVADO** no aparelho |
| Offline → sincronização | **APROVADO** (servidor mudou uma única vez) |
| Home Server | Containers **saudáveis**, dentro do WSL `GasFlow-HS` |

---

## A. Otimização do PC

**Estado inicial (13/12 08:46)**

| Métrica | Valor |
|---|---|
| RAM livre / total | 2,58 GB / 11,82 GB |
| CPU total | 21 % (i3-10110U) |
| Disco (fila média, 5 s) | 0 |
| Uptime | 1 h 14 min |
| Uso de C: | 312 GB usados, 618 GB livres |

Maiores consumidores: `vmmemWSL` 3,5 GB, `Code` (~5 processos), `brave` (4 processos),
`copilotapp` (9 processos), `OneDrive.Sync.Service` 107 MB com 319 s de CPU e
`FileCoAuth` 22 MB com 46 s de CPU.

**Ações executadas (seguras e reversíveis)**

- `OneDrive.Sync.Service` e `FileCoAuth` encerrados (o projeto está dentro do OneDrive
  e o sync consumia CPU/disco). Retomar: abrir o OneDrive novamente.
- 2 cópias ociosas de `copilotapp` encerradas.
- Nenhum arquivo apagado. Nenhum serviço do Windows, Docker, WSL ou do Home Server tocado.

**Como o PC foi mantido leve durante os testes**

- Um único build por vez; nenhum pull de imagem; nenhum emulador Android criado.
- Os testes rodaram em sequência, nunca em paralelo com o build.
- Medição durante o build: 0,98 GB livre → 1,79 GB livre ao final do bundle.

**Preservado:** Windows Defender, Firewall, Windows Update, Hyper-V/WSL2, Docker,
PostgreSQL, Redis, Caddy, ADB, rede LAN. Nenhum ajuste de registro aplicado.

**Limitação registrada:** durante o build o PC ficou com menos de 1 GB de RAM livre;
um comando de diagnóstico (`Get-CimInstance`) chegou a estourar 60 s. Não houve travamento
definitivo nem perda de trabalho.

## B. Ambiente

| Componente | Estado |
|---|---|
| Windows 11 | OK, sem reinício |
| WSL2 `Ubuntu-24.04` | Parado |
| WSL2 `docker-desktop` | Parado |
| WSL2 `GasFlow-HS` | **Rodando** |
| Docker Desktop (Windows) | **Parado** (`npipe` ausente) — não foi iniciado |
| Docker Engine dentro de `GasFlow-HS` | Ativo, **11 containers `Up (healthy)`** |
| Home Server | Backend, frontend, Caddy, Postgres, Redis, Prometheus, Grafana, Alertmanager, WhatsApp, exporters |
| Porta 8090 no Windows | **Sem listener** antes desta execução |
| IP LAN atual do PC | **192.168.0.218** (Wi-Fi); o endereço anterior `.190` não existe mais |
| ADB | OK, S10 autorizado (`device`) |
| Rede do S10 | Wi-Fi `CLARO_5GA4FFB2`, ping para 192.168.0.218 com 0 % de perda |

**Ponte criada para o laboratório (sem tocar no Docker):**
`exec-20261213/relay-8090.py` — relay TCP `0.0.0.0:8090 → 127.0.0.1:8010`.
O laboratório USB (`scripts/mobile-lab`) foi iniciado na porta 8010, com banco SQLite
descartável em `%LOCALAPPDATA%\Temp\opencode\gasflow-lab`.

Fato relevante: dois relays disputavam a porta 8090 (um apontando para o frontend do
Home Server, outro para o laboratório), e isso causava `401` no login. Foi corrigido
mantendo um único relay.

## C. Aplicativo

| Campo | Valor |
|---|---|
| Versão / versionCode | **1.2.5 / 8** |
| Package | `com.gasflowdriver` |
| `minSdk` / `targetSdk` | 24 / 34 (instala em Android 12 / API 31) |
| APK | `GasFlow/mobile/android/app/build/outputs/apk/release/app-release.apk` |
| Tamanho | **53.062.631 bytes** |
| SHA-256 | `9de24fe6d93ab312db99ac21144158f8056126861f2e4fd760a420054f57ad44` |
| Assinatura (SHA-256 do cert) | `4710073cb7b4ed72229d0705a49272ca78c3f90a984ad761e5e801bf0b6bd70c` — **igual à 1.2.4** |

**Mudanças desta execução**

- `versionName 1.2.4 → 1.2.5`, `versionCode 7 → 8`: o APK 1.2.4 era de 11/12 15:42 e as
  correções (timeline `PENDING` e falso sucesso do `flush`) foram gravadas em 12/12 10:20+,
  ou seja, **não estavam no APK instalado**. Justificativa da troca de número: distinguir
  o build corrigido do anterior.
- `lanFallbackBaseUrl` apontava para `http://192.168.0.190:8090` (endereço morto). Passou a
  `http://192.168.0.218:8090`, o IP real do PC hoje. Sem isso o app fica offline mesmo com
  o servidor no ar.

**Testes automatizados**

| Suíte | Resultado |
|---|---|
| `tests/deliveryFlow.test.ts` | 9/9 |
| Suíte completa do app (`node --test`) | **297/297** (após bump, após o novo APK) |
| `tsc -p tsconfig.json --noEmit` | exit 0, sem erros |
| `backend/tests/test_mobile_version.py` | **7/7** |

## D. Galaxy S10

| Campo | Valor |
|---|---|
| Modelo | SM-G973F (`beyond1`) |
| Android / API | 12 / 31 |
| Resolução | 1440×3040 física, override 1080×2280, densidade 420 |
| Serial | RX8M90CBTXK |
| Bateria | 18 % no início, 35 % no fim |
| Armazenamento | 68 GB usados, 42 GB livres em `/data` |
| Instalação | `adb install -r` — **dados preservados**, sem desinstalar |
| Versão no aparelho | 1.2.5 (versionCode 8) |

**Homologação na UI**

1. **Login** — usuário de laboratório `motorista-lab-001`, tenant `gasflow_lab`, papel
   `DRIVER`. Tela de login **não** mostra o botão de IA; ele aparece só depois do login.
2. **Servidor** — Home Server LAN `192.168.0.218:8090` aceito; lista carregou 5 entregas
   (2 a sair, 1 em rota, 2 concluídas, 40 %).
3. **Timeline `PENDING`** — Lab 1 aparece como *Pendente*, com o aviso "Aguardando
   atribuição pela operação. As etapas liberam quando a entrega for atribuída a você."
   e **nenhuma etapa ativa**. Correção confirmada.
4. **Ciclo completo (Lab 4, pedido 000004)**
   - UI: Atribuída → Iniciar entrega → A caminho → Cheguei ao destino → Chegou ao endereço
     → Concluir entrega → Entrega confirmada.
   - Servidor: `ASSIGNED v2` → **`DELIVERED v5`**.
   - Estoque do produto `000002`: 199 cheios / 1 vazio → **198 cheios / 2 vazios**.
   - Movimento `SALE` id 7, `quantity_full_delta = -1`, `quantity_empty_delta = +1`,
     `reference_type = DELIVERY`, `reference_id = 340bad56-0212-407d-b518-ebe6acd9b331`.
5. **Idempotência** — duas novas conclusões com a mesma chave retornaram
   `400 INVALID_STATE: current=DELIVERED, cannot complete`; a contagem de movimentos da
   entrega continuou **1** (sem segunda baixa).
6. **Offline (Lab 3, pedido 000003)** — modo avião ligado, toque em "Cheguei ao destino":
   a UI avançou localmente e o **servidor continuou `EN_ROUTE`** (sem falso sucesso).
   Modo avião desligado: o servidor passou a **`ARRIVED v4`**, uma única vez.
7. **Estabilidade** — `logcat` sem `FATAL`/`AndroidRuntime` exceptions. Só aparecem
   `[ws] ws.error` durante o modo avião, esperado.

## E. Evidências (pasta `exec-20261213/`)

| Arquivo | Conteúdo |
|---|---|
| `host-diag-before.txt` | CPU, RAM, disco, top processos, inicialização |
| `relief-before-after.txt` | antes/depois das ações de alívio |
| `device-info.txt` | modelo, API, tela, bateria, armazenamento |
| `build-1.2.5*.log` | as 3 tentativas de build e o resultado |
| `s10-01-boot.png` … `s10-17-after-sync.png` | capturas do fluxo no aparelho |
| `s10-logcat-final.txt` | logcat da sessão |
| `lab-before.txt`, `lab-after.txt`, `lab-offline.txt`, `lab-after-sync.txt` | retratos de API + banco |
| `idempotency-check.txt` | replays e contagem de movimentos |
| `verify-login.txt` | login e lista pela porta do app |
| `relay-8090.py`, `diag.ps1`, `relief.ps1`, `lab-cycle-check.mjs`, `idempotency-check.mjs` | scripts usados |
| `reset-lab-driver-password.py` | redefinição da senha do laboratório (com backup) |

Nenhuma senha, token ou cookie está nos arquivos de texto. As capturas não mostram senha.

## F. Matriz de aprovação

| Item | Estado | Base |
|---|---|---|
| Testes unitários do app (297) | **APROVADO** | saída de `node --test` |
| Typecheck | **APROVADO** | exit 0 |
| `test_mobile_version.py` | **APROVADO** | 7/7 |
| Build do APK 1.2.5 | **APROVADO** | BUILD SUCCESSFUL + apksigner |
| Instalação preservando dados | **APROVADO** | `adb install -r` = Success |
| Login + tenant + papel DRIVER | **APROVADO** | UI + API 200 |
| Timeline `PENDING` | **APROVADO** | captura `s10-13-pending.png` |
| Ciclo iniciar/chegar/concluir | **APROVADO** | UI + API + SQLite |
| Estoque (movimento único) | **APROVADO** | `stock_movements` id 7 |
| Idempotência / replay | **APROVADO** | 400 nos replays, 1 movimento |
| Offline → sincronização | **APROVADO** | `EN_ROUTE` → `ARRIVED v4` |
| Estabilidade / logcat | **APROVADO** | 0 FATAL |
| Home Server (containers) | **APROVADO** (saúde) | 11 `Up (healthy)` |
| Home Server pela porta 8090 no Windows | **BLOQUEADO** | relay local usado no lugar |
| Docker Desktop no Windows | **BLOQUEADO** | daemon parado; não foi iniciado |
| Suíte completa do backend (pytest) | **NÃO EXECUTADO** | tempo/hardware |
| Estorno / cancelamento de estoque | **NÃO EXECUTADO** | — |
| Concorrência controlada | **NÃO EXECUTADO** | — |
| Rotação de tela | **NÃO EXECUTADO** | — |
| Backend logs do container | **NÃO EXECUTADO** | — |
| OTA / manifesto | **NÃO EXECUTADO** | OTA segue adiado |

## Riscos e pontos de atenção

1. O endereço LAN (`192.168.0.218:8090`) está **gravado no build**; se o IP mudar, o app
   fica offline até um novo build. O app continua tentando o endpoint público primeiro.
2. O relay `8090 → 8010` é um processo Python desta sessão. Se ele parar, o app perde a
   conexão com o laboratório.
3. O build é muito lento neste PC (~50 min por execução com cache quente; 17 min falhou
   no autolinking antes de ajustar o JAVA_HOME para o JDK 17).
4. A senha do motorista de laboratório foi redefinida (backup do banco em
   `gasflow_lab.db.backups/`). É dado descartável de laboratório.

## Pendências para fechar a missão

1. Rodar a suíte completa do backend em um momento com o PC livre.
2. Testar estorno/cancelamento e concorrência no laboratório.
3. Decidir o IP definitivo do Home Server antes de gerar o próximo APK.
4. Revisar e commitar (sem push) os arquivos alterados, quando o usuário autorizar.
