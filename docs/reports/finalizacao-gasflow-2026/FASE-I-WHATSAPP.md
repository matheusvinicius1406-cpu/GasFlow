# GASFLOW — FASE I: WhatsApp (Baileys)

Data: 2026-12-13

## I.1 Estado verificado

- Provedor: `@whiskeysockets/baileys` `^7.0.0-rc14` — **Baileys exclusivamente**.
  Não há uso da Meta Cloud API na integração atual.
- Engine: `whatsapp/src/provider/baileys-engine.ts`, com
  `provider-manager.ts` e `types.ts`.
- Rotas relevantes (todas com `requireAuth`): contas, start/stop/logout, QR,
  health por conta, envio de mensagens, mídia, status global, contatos e CRM.
- Serviço no Home Server: container `gasflow-hs-lab-whatsapp`
  `Up (healthy)`.

## I.2 Evidência executada

```
GET http://127.0.0.1:3000/api/health (dentro do container)
→ HTTP 200 {"ok":true,"uptimeSeconds":17963}
```

O healthcheck do Docker usa exatamente essa rota (intervalo 15 s, retries 3).

## I.3 O que NÃO foi executado

- Pareamento por QR e envio real: exigem conta autorizada. A missão proíbe
  envio em massa e não há número de teste autorizado nesta janela.
- Estado de sessão Baileys (conectado/desconectado) não foi consultado: as
  rotas exigem a chave de serviço e a sessão é de laboratório.
- Fila, idempotência e rate limit de envio: não exercitados de ponta a ponta.

**Não declaro envio funcional.** O serviço está de pé e saudável; o fluxo de
mensagem real não foi provado hoje.

## Estado da fase

| Item | Estado |
|---|---|
| Serviço Baileys no Home Server | SAUDÁVEL (health 200) |
| Rotas de conta/QR/envio | Presentes no código, com autenticação |
| Pareamento por QR | NÃO EXECUTADO |
| Envio real / fila / idempotência | NÃO EXECUTADO |
| Cloud API da Meta | Não usada (correto) |
