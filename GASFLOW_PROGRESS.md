# GASFLOW — Painel de Progresso

**Última atualização:** 11/11/2026 ~09:45 (local) · ~12:45 UTC
**Missão:** M0 — Auditoria de partida para conclusão (linha de base 10/11 + **revalidação 11/11**)
**Base:** apenas evidências verificadas nesta auditoria. Trabalho implementado sem teste **não** conta como marco concluído.

## Painel

| Trilha | % | Barra (10 segmentos) | Marcos |
|---|---:|---|---:|
| Home Server | **10%** | `█░░░░░░░░░` | 1 / 10 |
| Cloudflare Tunnel | **0%** | `░░░░░░░░░░` | 0 / 10 |
| Driver App | **10%** | `█░░░░░░░░░` | 1 / 10 |
| **Geral do GasFlow** | **6,7%** | `▌░░░░░░░░░` | média das 3 trilhas |

- `█` = marco concluído (10 p.p.).
- `▌` = fração de 5 p.p., usada **somente** no consolidado (6,7% não é múltiplo de 10).
- Cada trilha vale 10 marcos × 10 p.p. O geral é a média simples: `(10 + 0 + 10) / 3 = 6,67%`.

### O que mudou na revalidação de 11/11

- **Driver App: marco 2 rebaixado de ✅ para 🔶 PARCIAL.** Em 10/11 a sessão paralela D2 marcou "Login e autenticação integrados ao backend" como concluído. A revalidação mostrou que o critério não fecha: (a) o trabalho D2 está **não commitado** (arquivos untracked, `git diff HEAD` = +207/−1); (b) a migração `d2_001` dele deixa a Alembic com **2 heads** e `alembic upgrade head` falha — o backend não sobe com esse código; (c) `test_roles_catalog_consistency`, teste novo que protege a área, está com **2 failed + 4 errors**; (d) os 25 testes mobile (auth 13 + session 12) **não foram reexecutados** por M0 e não há E2E. **Antes: 20% (tabela)/10% (painel inconsistente) → Agora: 10% consistente.**
- **Home Server mantido em 10%**, mas com três evidências atualizadas: cadeia Alembic **31 revisões / 2 heads** (marco 4, regrediu), IP real agora **192.168.0.156** (marco 8, mudou de novo), diff atual +207/−1 (marco 1).
- **Cloudflare permanece 0%** — dependência externa inalterada (conta/domínio/`TUNNEL_TOKEN` ausentes).
- **Duas regressões novas** registradas como B15/B16 no bloco 5 e detalhadas no READINESS §2.5: fix gate **revertido** (5 das 6 falhas voltaram) e Alembic com **2 heads** (boot quebrado).

### Por que o número é baixo

A auditoria encontrou código e documentação em estágio avançado, mas **sem execução real** nos pontos que definem os marcos: não há runtime isolado, não há PostgreSQL real, não há túnel e não há teste físico do app. Contar esses itens como concluídos inflaria o painel e esconderia exatamente os bloqueios que a missão precisa expor.

---

## 1. Home Server — 10%

`█░░░░░░░░░` **10%** — 1 de 10 marcos

| # | Marco | Status | Evidência / motivo |
|---:|---|---|---|
| 1 | Auditoria e integração revisadas | ✅ **CONCLUÍDO** | Auditoria M0 completa nos dois dias (10/11 + revalidação 11/11): revisão dos arquivos locais (diff de 10/11: 9 arquivos, +399/−90; diff de 11/11: 2 arquivos, +207/−1), `FIX_GATE_REPORT.md` e estado Git. HEAD `599e2d3` inalterado, stash vazio, sem commits não autorizados. As regressões encontradas estão registradas no READINESS §2.5 e nos bloqueios B15/B16 — a auditoria as expôs, não as criou. |
| 2 | Runtime isolado preparado | ⬜ PENDENTE — **M2.2: GasFlow-HS criado, Docker pendente** | Ambiente Ubuntu-24.04 WSL2 distribuição `GasFlow-HS` criada e verificada (build 24.04.4 LTS, kernel 6.18.33.2-microsoft-standard-WSL2, arquitetura x86_64). Docker Engine não instalado ainda — tentativa de instalação via `apt-get` neste ambiente encontrou limitações de shell; requisita execução em sessão CMD do Windows ou resolução de conectividade. `GasFlow-HS` distribution já criada via `wsl --import` no PowerShell nativo. Classificação M2: `APROVADO COM RESSALVAS` — runtime Ubuntu-24.04 isolado e verificado, Docker Engine pendente de instalação. **Concluído**: distribuição própria registrada, Ubuntu 24.04 íntegra, systemd configurado via `/etc/wsl.conf`. **Pendente**: Docker Engine oficial instalado, daemon independente, socket próprio, hello-world testado, volume persistente validado. **Limitações**: `.wslconfig` limita 6 GB RAM / 3 processadores (fora do repositório, não modificar). |
| 3 | PostgreSQL iniciado e persistente | ⬜ PENDENTE | Depende do marco 2. Nenhum container PostgreSQL em execução (11/11: Docker Desktop parado, distro `GasFlow-HS` Stopped). |
| 4 | Migrações reais validadas | ⬜ PENDENTE — **REGREDIDO em 11/11** | Cadeia com **31 revisões e 2 heads** (`b9c7d5e3f1a2` + `d2_001`, untracked): `alembic upgrade head` falha com `Multiple head revisions are present` (probe em DB temporário, log `06_alembic_heads_1111.log`). Em 10/11 eram 30 revisões com head único. PostgreSQL nunca executado; nenhum banco local aplicou `d2_001`. |
| 5 | Integridade e isolamento de dados comprovados | ⬜ PENDENTE | Evidência histórica de 04/11 (69 tabelas, 0 divergências) é de head anterior (`a4b5c6d7e8f9`), não do head atual. |
| 6 | Backup automatizado validado | ⬜ PENDENTE | Script existe e já rodou manualmente, mas não há agendamento, retenção nem destino off-host (`off_host: false`). |
| 7 | Restauração comprovada em ambiente descartável | ⬜ PENDENTE | Documentada em `OPERATIONS.md` (04/11), porém sem log bruto preservado, em head anterior. Não revalidada nesta auditoria. |
| 8 | Acesso local HTTPS e fluxos completos | ⬜ PENDENTE | `GASFLOW_LAN_IP=192.168.0.211` ≠ IP real: **.152 em 10/11 → .156 em 11/11** (DHCP sem reserva, mudou 2× em 2 dias); `CORS_ORIGINS` cita .204. Caddy não subiria; certificado não cobre o IP atual. HTTPS não executado no HEAD. |
| 9 | Reinício, recuperação, monitoramento e segurança | ⬜ PENDENTE | Resiliência de 04/11 (redis 8 s, frontend 10 s, caddy 17 s, postgres 23 s) é histórica. Monitoramento não executado; frontend/whatsapp rodam como root. |
| 10 | Homologação operacional e documentação | ⬜ PENDENTE | Documentação extensa e útil, mas homologação do HEAD atual não ocorreu; em 11/11 a suíte está com 11 falhas + 7 errors determinísticas (B15/B16). |

**Concluídos:** 1 · **Pendentes:** 9

**Progresso M2:** O marco 2 avançou de "não existe" para "ambiente Ubuntu-24.04 iniciado e verificado", mas a instalação do Docker Engine falhou por limitações de rede do WSL2 neste ambiente. A classificação M2 é `APROVADO COM RESSALVAS`. O próximo passo é tentar a instalação de Docker Engine usando binários estáticos ou resolver a conectividade de rede inside WSL2.

---

## 2. Cloudflare Tunnel — 0%

`░░░░░░░░░░` **0%** — 0 de 10 marcos

| # | Marco | Status | Evidência / motivo |
|---:|---|---|---|
| 1 | Conta, domínio e pré-requisitos confirmados | ⬜ PENDENTE | `cloudflared` 2026.9.1 instalado, mas sem `cert.pem` (`tunnel list` falha); sem domínio registrado; sem `TUNNEL_TOKEN`. Pré-requisitos **ausentes**, não "confirmados". |
| 2 | Túnel nomeado criado | ⬜ PENDENTE | Impossível criar/listar sem conta autenticada. |
| 3 | Connector configurado e estável | ⬜ PENDENTE | Compose existe (`profile: tunnel`), nunca executado. |
| 4 | TLS entre túnel e origem validado | ⬜ PENDENTE | `--origin-ca-pool` e "No TLS Verify = OFF" estão no compose; validação real não ocorreu. |
| 5 | DNS e hostnames funcionando | ⬜ PENDENTE | Nenhum hostname definido. |
| 6 | Cloudflare Access no painel administrativo | ⬜ PENDENTE | Depende de conta/domínio. |
| 7 | API externa com autenticação própria | ⬜ PENDENTE | Auth do GasFlow existe; exposição externa nunca testada. |
| 8 | Ausência de exposição pública de serviços internos | ⬜ PENDENTE | Desenho comprovado no compose (sem portas; `edge` interna), mas não validado em runtime real. |
| 9 | Testes externos de painel, API e WebSocket | ⬜ PENDENTE | Nenhum túnel ativo. |
| 10 | Estabilidade, recuperação e documentação externa | ⬜ PENDENTE | Runbook existe; nada executado. |

**Concluídos:** 0 · **Pendentes:** 10

> A trilha fica em 0% por **dependência externa**, não por falta de código. O compose do túnel está implementado e falha fechado sem token — comportamento correto.

---

## 3. Driver App — 10%

`█░░░░░░░░░` **10%** — 1 de 10 marcos

| # | Marco | Status | Evidência / motivo |
|---:|---|---|---|
| 1 | Auditoria e arquitetura do aplicativo | ✅ **CONCLUÍDO** | Esta auditoria: identidade, build, ABIs, auth, conexão, fila, permissões, armazenamento, pipeline. |
| 2 | Login e autenticação integrados ao backend | 🔶 **PARCIAL** (rebaixado em 11/11) | A implementação QR de vinculação existe em código — backend (`auth.py` +172, `auth_model.py` +36, `qr/challenge_service.py`, `qr_challenge_repository.py`, endpoints `/auth/challenge/*`), mobile (`LoginScreen` + `QRCodeScanner.tsx`) e desktop (perfil + GasFlowClient) — mas **não fecha o critério**: está **não commitada** (untracked); a migração `d2_001` quebra o boot Alembic (2 heads, `Multiple head revisions`); `test_roles_catalog_consistency` → **2 failed + 4 errors**; os 25 testes mobile (auth 13 + session 12) citados no D1_1 **não foram reexecutados** por M0; sem E2E físico. Em 10/11 estava ✅ — a revalidação rebaixou. |
| 3 | Pedidos e atualização de status | ⬜ PENDENTE | `ASSIGNED→EN_ROUTE→ARRIVED→DELIVERED` implementado e testado em lógica; sem E2E em aparelho. |
| 4 | Disponibilidade e pausa do entregador | ⬜ PENDENTE | **Não implementado no app.** Nenhuma rota/tela de disponibilidade/pausa. |
| 5 | GPS e navegação validados | ⬜ PENDENTE | GPS só em primeiro plano (sem background/foreground service); sem navegação turn-by-turn; não validado em aparelho. |
| 6 | Modo offline e sincronização idempotente | ⬜ PENDENTE | Fila persistente com UUID e backoff, testes em Node; não comprovada ponta a ponta com backend real. |
| 7 | Comprovante de entrega | ⬜ PENDENTE | Apenas `proof_type: MANUAL_CONFIRMATION`; sem foto/assinatura no app. |
| 8 | Notificações e comunicação | ⬜ PENDENTE | Comunicação HTTP/WS existe; **sem push/FCM** e sem permissão `POST_NOTIFICATIONS`. |
| 9 | APK assinado, compatível e atualização validada | ⬜ PENDENTE | Assinatura confere (`4710073c…`), 1.2.2/5, mas o APK é universal com `librnscreens.so` só em arm64; pipeline nunca executado; nenhuma instalação validada. |
| 10 | Testes físicos completos e homologação | ⬜ PENDENTE | Nenhum teste em aparelho físico nesta máquina. |

**Concluídos:** 1 · **Parciais:** 1 · **Pendentes:** 8

> Marco 1 (Auditoria) concluído. Marco 2 (Login/QR): a implementação está **inteira em código**, mas o relatório D1_1 (10/11, pré-revert) reconhece "sem dispositivo Android para E2E" e a revalidação de 11/11 mostrou que o backend com esse trabalho não sobe (2 heads) e o teste da área falha. Pendentes para fechar: consolidar/commitar o D2, eliminar o 2º head, boot verde com a suíte da área, E2E real (Desktop QR → Mobile scan → backend consume → sessão ativa), build Android, isolamento multi-tenant, push/FCM.

---

## 4. Cálculo do progresso geral

```
Home Server        = 1/10 × 100 = 10,0%
Cloudflare Tunnel  = 0/10 × 100 =  0,0%
Driver App         = 1/10 × 100 = 10,0%

Geral = (10,0 + 0,0 + 10,0) / 3 = 6,7%
```

Representação: `▌░░░░░░░░░` (1 segmento = 10 p.p., com o valor exato 6,7% ao lado).

**Marcos concluídos no total:** 2 de 30.
**Marcos parciais:** 1 (Driver App, marco 2).
**Marcos pendentes:** 27 de 30.

---

## 5. Bloqueios que impedem avanço

| Bloqueio | Trilha afetada | Marco(s) travado(s) |
|---|---|---|
| **NOVO 11/11** — Fix gate revertido + Alembic com 2 heads: **11 falhas + 7 errors** determinísticas em 11/11 (logs 05–10); correções do fix gate nunca commitadas, patch preservado (31,6 KB) | Home Server (transversal) | 10 (qualidade que precede a homologação) |
| **NOVO 11/11** — Alembic com 2 heads (`d2_001` untracked): `alembic upgrade head` falha, boot do backend quebra | Home Server | 4 (e qualquer execução de migração) |
| **NOVO 11/11** — 8 worktrees (3 novos, 2 aninhados incompletos); trabalho D2 não commitado; branch divergida `feature/d2-qr-device-binding-v2` | transversal | integração/commit |
| Sem runtime isolado (Docker Desktop parado; `GasFlow-HS` sem Docker Engine) | Home Server | 2–10 |
| PostgreSQL nunca executado | Home Server | 3, 4, 5 |
| Backup sem destino off-host e sem automação | Home Server | 6, 7 |
| `GASFLOW_LAN_IP` (.211) ≠ IP real (.156 em 11/11, .152 em 10/11); CORS cita .204; DHCP sem reserva | Home Server | 8, 9, 10 |
| Sem conta/domínio/`TUNNEL_TOKEN` Cloudflare | Cloudflare | 1–10 |
| APK universal com `librnscreens` só arm64 | Driver App | 9, 10 |
| Sem aparelho físico / adb | Driver App | 2, 3, 5, 6, 9, 10 |
| Disponibilidade/pausa não implementada | Driver App | 4 |
| Comprovante só manual | Driver App | 7 |
| Sem push/FCM | Driver App | 8 |
| Suíte completa do backend não verde no HEAD (agravado em 11/11) | Home Server (transversal) | 10 (qualidade que precede a homologação) |

---

## 6. Histórico de atualizações

| Data | Evento | Home | Cloudflare | App | Geral |
|---|---|---:|---:|---:|---:|
| 10/11/2026 | Linha de base M0 (auditoria) — *valor do App era inconsistente no arquivo: painel 10% × tabela 20%* | 10% | 0% | 20%* | 10,0%* |
| 11/11/2026 | Revalidação M0: marco 2 do App rebaixado para PARCIAL (D2 não commitado, 2 heads, testes da área falhando); regressões B15/B16 registradas; IP .152→.156 | 10% | 0% | **10%** | **6,7%** |

> *A inconsistência de 10/11 (painel publicado em 10% × tabela marcando 2 concluídos/20%) foi **resolvida em 11/11 rebaixando o marco 2** — o critério do marco não era atendido. Por isso o App cai de 20% (tabela) para 10% e o Geral de 10,0% para 6,7%. O painel do topo deste arquivo já estava em 10%/6,7% na linha de base; agora tudo está consistente.

> **Regra para as próximas fases:** ao concluir uma fase, atualizar este arquivo, recalcular as quatro porcentagens, registrar a evidência do marco e mostrar as barras no relatório final **e** na resposta ao usuário. Não contabilizar código sem teste, teste simulado onde o critério exige runtime real, build sem instalação validada, configuração sem teste funcional ou funcionalidade com falha bloqueadora.
