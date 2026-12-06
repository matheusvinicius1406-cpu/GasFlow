# Logs e Monitoramento

## Logs

- Logging estruturado configurado em `core/logging.py` (`setup_logging`).
- `LoggingMiddleware` injeta request id e duração.
- `LOG_LEVEL` por ambiente.
- Desktop usa `electron-log`; serviço WhatsApp tem `whatsapp/src/log.ts`.
- Scripts do Home Server gravam evidências em `deploy/home-server/`.

## Métricas

`GET /metrics` expõe Prometheus (`prometheus-client`), alimentado por
`MetricsMiddleware`. Configuração: `monitoring/prometheus.yml` e
`monitoring/prometheus.lab.yml`.

## Dashboards e alertas

| Arquivo | Função |
|---|---|
| `monitoring/grafana/dashboards/gasflow.json` | dashboard principal |
| `monitoring/grafana/provisioning/*` | datasource e provisionamento |
| `monitoring/rules.yml` | regras de alerta |
| `monitoring/alertmanager.yml` | roteamento |
| `presentation/api/alerts_webhook.py` | receiver no backend (Bearer secret) |

O receiver responde **503 fail-closed** se `ALERTS_WEBHOOK_SECRET` não estiver
definido em produção.

## Health

`presentation/api/core/health.py` expõe o health check usado por Docker,
Desktop, Mobile (`7d9a524` ajustou retry/cap) e scripts de operação.

## Guardian

`application/guardian` + `infrastructure/guardian` implementam autorregulação
determinística do Home Server (pressão de recursos, saúde), com endpoint em
`core/guardian.py`.

## Lacunas (P2/P3)

1. Sem tracing distribuído (OpenTelemetry).
2. Sem agregação centralizada de logs entre Desktop/telefones e servidor.
3. Dashboard único; falta painel por domínio (entregas, financeiro, WhatsApp).
4. Para o Marketing: serão necessárias métricas de **fila de publicação**,
   **falha de token**, **gasto diário** e **latência de API de anúncios** —
   propor no M2 (ver [marketing/ROADMAP.md](../marketing/ROADMAP.md)).
