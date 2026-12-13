# GASFLOW — FASE H: Desktop

Data: 2026-12-13

## H.1 Situação atual (verificada)

- Aplicação **Electron** (`gasflow-desktop` 1.2.1), entry em `dist/main`.
- Scripts: `typecheck`, `test` (tsx --test), `build`, `build:win`/`dist`
  (electron-builder), empacotando desktop + agent + whatsapp + frontend.
- Testes em `desktop/tests` (agent-bridge, ai-service, ai-setup, ipc-permissions,
  orchestrator, preload, config…).

## H.2 Resultado dos testes

```
npm run typecheck  → exit 0
npm run build      → exit 0
npm test           → 200 testes, 200 passam, 0 falham
```

Observação: sem `npm run build` antes, `tests/ai-setup.test.ts` falha porque
importa `dist/main/ai-setup.js`. É requisito de ordem, não defeito.

## H.3 Migração para Tauri 2

**Não recomendada agora, sem medição.** Não há número de RAM nem de tempo de
abertura do Electron atual nesta máquina. Migrar sem essa medição contraria a
regra da missão (não trocar tecnologia sem prova de benefício).

Se o usuário quiser avaliar, o caminho é: medir RAM/tamanho do pacote atual,
montar um protótipo mínimo em Tauri 2 e comparar impressão, acesso a arquivos e
atualização antes de decidir.

## Estado da fase

| Item | Estado |
|---|---|
| Desktop inicia/builda/testa | TESTADO (200/200, build OK) |
| Migração Tauri | NÃO EXECUTADA (sem medição que justifique) |
| Atualização do Desktop | Não alterada nesta janela |
