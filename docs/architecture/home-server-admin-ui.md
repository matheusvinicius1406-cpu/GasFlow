# Central de administração do Home Server — proposta

Status: **proposta**. Nada foi instalado. A implementação depende de
compatibilidade com o backend/ frontend atuais e de autorização para
mexer no servidor.

## 1. Pesquisa dos projetos (27/11/2026)

| Projeto | Licença | Manutenção | Observação para o GasFlow |
|---|---|---|---|
| **Arcane** (`getarcaneapp/arcane`) | BSD-3-Clause | ativo — v3.1.1 em 19/11/2026 | gerenciador Docker completo, REST API + OpenAPI, auth/MFA, agente para hosts remotos, scan de imagem. Exige Docker Socket. |
| **Dockge** (`louislam/dockge`) | MIT | **sem release desde 1.5.0 (30/03/2025)**; commits na default branch até 04/2026 | ótimo editor de Compose, mas sem RBAC/OIDC/API. Risco de manutenção. |
| **Uptime Kuma** | MIT | ativo — 2.5.12 em 17/11/2026 | monitor de uptime e status page; sobrepõe parte do Prometheus+Alertmanager. |
| Beszel | confirmar antes de instalar | — | métricas leves de host/container; sobrepõe `node_exporter`. |
| Dozzle | confirmar antes de instalar | — | logs de container em tempo real. |
| Scrutiny | confirmar antes de instalar | — | SMART dos discos (inclui o SSD externo). |
| Backrest | confirmar antes de instalar | — | front-end para restic; nosso backup é script + GPG, não restic. |
| shadcn/ui | MIT | ativo | biblioteca de componentes para a UI GasFlow. |

**Decisão Arcane vs Dockge:** Arcane. Motivo objetivo: Dockge não publica
release há mais de um ano e não oferece API nem autorização por permissão —
dois requisitos nossos. Arcane é BSD-3, tem API documentada e segue ativo.

## 2. O que NÃO fazer

- Não embutir Arcane dentro da UI GasFlow como se fosse nossa tela.
- Não expor o Docker Socket ao navegador (nem via proxy aberto).
- Não publicar o painel administrativo pelo Zrok nem pelo Cloudflare.
- Não duplicar monitoramento: Prometheus + Grafana + Alertmanager já cobrem
  métricas e alertas. Uptime Kuma/Beszel só entram se houver lacuna concreta.
- Não substituir Caddy, PostgreSQL, FastAPI, backups ou Compose.

## 3. Arquitetura recomendada

```text
Navegador (LAN / VPN)
        │  HTTPS + sessão ADMIN
        ▼
Frontend GasFlow (React 19)  ──►  FastAPI /api/admin/*  (RBAC ADMIN + auditoria)
                                        │  rede interna, token de serviço
                                        ▼
                              admin-agent (container privilegiado)
                                        │  único com /var/run/docker.sock
                                        ▼
                              Docker Engine (GasFlow-HS)
```

- O **FastAPI** é o único ponto de entrada da UI. Cada ação administrativa
  exige: permissão ADMIN, confirmação explícita, registro em auditoria e
  lista fechada de operações permitidas (start/stop/restart de serviço
  conhecido, leitura de logs, leitura de métricas). Nada de `exec` arbitrário.
- O **admin-agent** é o único componente com o socket. Ele só aceita comandos
  da allowlist, na rede interna, com token.
- **Arcane** entra como console de operador opcional, na LAN, atrás do Caddy
  com autenticação — útil para debug, não é a UI do produto.

## 4. Seções e fonte de dados real

| Seção | Fonte |
|---|---|
| Dashboard | Prometheus (up, CPU, RAM, disco) + healthchecks Docker |
| Containers | admin-agent (docker API via allowlist) ou Arcane |
| Banco de dados | `postgres_exporter` já em execução |
| Armazenamento | `node_exporter` (`node_filesystem_*`) + SMART (Scrutiny, se aprovado) |
| Backups | status dos timers `gasflow-lab-backup` + últimos dumps + verificação GPG |
| Monitoramento | links/embeds do Grafana já instalado |
| Rede e acesso remoto | Caddy admin API (leitura) + estado do cloudflared/Zrok |
| WhatsApp | healthcheck + métricas do serviço |
| Logs e eventos | Docker logs via agent (filtrado) + `journalctl` selecionado |
| Configurações | `system_settings` existente (SettingsService) |

Dados reais apenas. Se um dado não estiver disponível, a seção mostra
"indisponível", nunca um mock com aparência de real.

## 5. Fases de implementação

1. **Somente leitura** (`/api/admin/overview`, `/containers`, `/metrics`):
   sem socket no navegador, sem ações. É o maior valor com menor risco.
2. **Ações allowlist** de restart/stop por serviço, com auditoria.
3. **Backups**: disparo manual + verificação, reaproveitando os scripts atuais.
4. **Identidade GasFlow**: tema, navegação e estados vazios próprios.

## 6. Riscos

- Socket do Docker = root no host. Qualquer endpoint que aceite comando
  arbitrário anula toda a separação de camadas.
- Publicar o painel no túnel gratuito expõe superfície administrativa.
- Arcane tem auth própria; se for exposto, precisa de Caddy + TLS + senha
  forte + restrição por rede, e mesmo assim só na LAN/VPN.
- Scrutiny/Dozzle/Backrest só entram depois de confirmar licença e necessidade.
