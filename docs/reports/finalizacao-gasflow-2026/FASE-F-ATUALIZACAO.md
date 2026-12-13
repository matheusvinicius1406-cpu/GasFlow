# GASFLOW — FASE F: Atualização coordenada

Data: 2026-12-13

## F.1 O que já existe (auditado)

- `mobile/scripts/sync-version.mjs` — fonte única de versão
  (`mobile/version.json` → `src/generated/version.ts`, `package.json`,
  lockfile e espelhos `mobile_version.json` /
  `backend/app/presentation/api/mobile_version.json`).
- `mobile/scripts/generate-manifest.mjs` — gera o manifesto do app com
  `apk_url`, `apk_size_bytes` e `apk_sha256` calculado do arquivo real.
- `mobile/scripts/validate-manifest.mjs` — valida schema e hashes.
- App: `updateManifest.ts` (schema, canais stable/beta, hosts permitidos,
  faixa de tamanho), `updateService.ts` (rede → cache revalidado),
  `updateCache.ts`, `updateScreen`.
- Backend: `GET /api/v1/mobile/version` (versão mínima, canal, APK).

## F.2 O que mudou nesta missão

`sync-version.mjs` aceita `GASFLOW_LAN_FALLBACK` no build. Assim o laboratório
gera APK com IP LAN sem gravar esse IP no repositório.

## F.3 Lacunas reais (não implementadas)

| Requisito da missão | Situação |
|---|---|
| Manifesto central | Existe (GitHub Pages + Releases) |
| Versão semântica | Existe |
| SHA-256 do pacote | Existe e é validado |
| Assinatura do pacote | **Ausente** |
| Download retomável (Range) | **Ausente** |
| Rollback/histórico de versões | **Ausente** (só aviso de atualização) |
| Canal estável + laboratório | Existe (`releaseChannel`, manifestos separados) |
| Compatibilidade de API | Parcial (`minimumSupportedVersionCode`) |

Assinatura e download retomável exigem trabalho nativo no Android e não foram
feitos nesta janela: anunciar como pronto seria falso.

## F.4 Estado

| Item | Estado |
|---|---|
| Versionamento e manifesto | IMPLEMENTADO e TESTADO (testes de contrato) |
| APK de laboratório sem IP no código | IMPLEMENTADO |
| Assinatura/rollback/Range | NÃO EXECUTADO |
| OTA de ponta a ponta no S10 | NÃO EXECUTADO |
