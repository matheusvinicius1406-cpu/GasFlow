# M2.0 — Inventário e Snapshot de Segurança

**Campanha:** `campaign/m2-global-50pct` — Operação de Avanço Global
**Data:** 11/11/2026
**Área de trabalho:** `C:\Users\mathe\OneDrive\Desktop\automação zap\GasFlow-m2-global`
**Base:** `599e2d377465703e6871084c092104d90bba3707`

---

## 1. Base de implementação — justificativa

`599e2d3` foi escolhido como base porque:

1. É o HEAD mais novo entre **todas** as branches (`git log --all`), confirmado na M0.
2. É o mesmo commit de três worktrees (`GasFlow-integration`, `GasFlow-d2-qr-implementation`, e das duas aninhadas).
3. É a base efetiva sobre a qual o trabalho D2 (não commitado) foi produzido — os diffs preservados
   (`diff_src_tests.patch`, `auth.py`, `auth_model.py`) foram gerados contra ela.
4. Nenhuma branch contém correção posterior que a supere; as demais branches
   (`sec-02-whatsapp-gateway` `bc41c68`, `fix/security-body-parser-cve` `3247952`,
   `parallel/freebuff-mobile-p0` `92e3d50`, `parallel/opencode-data` `d256ac6`) são linhas paralelas,
   não descendentes desta.

**Proveniência:** a base é idêntica ao HEAD da branch de integração `feature/d2-qr-device-binding-v2`,
sem nenhum `reset`, `checkout` ou alteração nas worktrees originais.

---

## 2. Worktrees — estado no momento do snapshot

| # | Worktree | HEAD | Branch | Modificados | Untracked | Observação |
|---|---|---|---:|---:|---|
| 1 | `GasFlow` | `bc41c68` | `sec-02-whatsapp-gateway` | 0 | 0 | limpo |
| 2 | `GasFlow-cve-fix` | `3247952` | `fix/security-body-parser-cve` | 0 | 0 | limpo |
| 3 | `GasFlow-d2-qr-implementation` | `599e2d3` | `GasFlow-d2-qr-implementation` | 0 | 11 | checkout parcial (top-level) |
| 4 | `GasFlow-freebuff` | `92e3d50` | `parallel/freebuff-mobile-p0` | 0 | 0 | limpo |
| 5 | `GasFlow-integration` | `599e2d3` | `feature/d2-qr-device-binding-v2` | 2 | 14 | **fonte do D2 e do B15** |
| 6 | `GasFlow-integration/GasFlow-d2-qr-binding` | `599e2d3` | *(detached)* | 0 | 11 | aninhada, incompleta |
| 7 | `GasFlow-integration/mobile-worktree` | `599e2d3` | *(detached)* | 0 | 11 | aninhada, incompleta |
| 8 | `GasFlow-opencode` | `d256ac6` | `parallel/opencode-data` | 0 | 0 | limpo |
| 9 | **`GasFlow-m2-global`** | `599e2d3` | **`campaign/m2-global-50pct`** | 0 (inicial) | 1 (`docs/m2-campaign/`) | **área da campanha** |

### 2.1 Modificados na worktree 5 (`GasFlow-integration`)

```
 M backend/app/infrastructure/repositories/auth_model.py   (+36 D2)
 M backend/app/presentation/api/core/auth.py               (+172 D2)
```

### 2.2 Untracked na worktree 5

```
?? D1_1_DRIVER_AUTH_INTEGRATION_REPORT.md
?? D1_DRIVER_APP_MILESTONE_REPORT.md
?? GASFLOW_FINALIZATION_READINESS_2026-11-10.md
?? GASFLOW_PROGRESS.md
?? GasFlow-d2-qr-binding/                 (worktree aninhada)
?? M1_INTEGRATION_CLOSURE_REPORT.md
?? M2_2_RUNTIME_RECOVERY_REPORT.md
?? M2_RUNTIME_ISOLATION_REPORT.md
?? backend/app/application/qr/
?? backend/app/infrastructure/repositories/qr_challenge_repository.py
?? backend/migrations/versions/d2_001_auth_qr_challenges.py
?? backend/tests/test_roles_catalog_consistency.py
?? mobile-worktree/                       (worktree aninhada)
?? mobile/src/components/QRCodeScanner/
```

Nenhum arquivo das worktrees 1–8 foi criado, alterado ou removido nesta etapa.

---

## 3. Artefatos — hashes SHA-256

Origem: `GasFlow-integration` (worktree 5), exceto quando indicado.

| Artefato | Bytes | SHA-256 |
|---|---:|---|
| `backend/migrations/versions/d2_001_auth_qr_challenges.py` | 2.151 | `1A3E0CF8998A6D48D01328B43B76324EB461C53F4A81A2E71F0B5BD40491283C` |
| `backend/app/application/qr/challenge_service.py` | 6.711 | `80F04EDB1C67B8C75CED656BA0F605A720410D5AE5E3C6341958BCC5F1CDB53F` |
| `backend/app/infrastructure/repositories/qr_challenge_repository.py` | 4.338 | `D4A7F899C5E6044E2798CF8A0AF0F79CB6FA775B111D1DA5A5B0FC029F9ECD15` |
| `backend/app/presentation/api/core/auth.py` (D2) | 19.467 | `7589BED5B429D0E028ECE35F17D1EDD297D1D69D511D350862667BE0CA078C91` |
| `backend/app/infrastructure/repositories/auth_model.py` (D2) | 11.139 | `EE6E0F029B993309147288FF16F7ED18D5E6B6CB34E21EFC5A72A2B5DACD52CA` |
| `backend/tests/test_roles_catalog_consistency.py` | 11.286 | `BC43F26EEB8186ED2BB876D16E910CE170315CF6D184E9224FE6931F04AC32F0` |
| `mobile/src/components/QRCodeScanner/QRCodeScanner.tsx` | 3.389 | `03D1C0A2BBC0CD6F2E8EC95FAC161C62AC6266F6A15A64FE6BC2D5B1F73D5E0C` |
| `deploy/home-server/Caddyfile` | 4.861 | `E76D27E37DA02C5F64936C44E3CC7157B339686553E08A699E2A6BC9E71A1C9F` |
| `deploy/home-server/.env.lab.example` | 3.422 | `0D82135BEE44AF0D523A55B53C75B5667EF1BE4344AC2ED75AE9B7BCBB31F98E` |
| `deploy/home-server/README.md` | 15.309 | `BA8D05721F4CC7ABA61704EEAC69FA99AE55F6CC8BD88DF73DA21E31A6A7D0E6` |
| `deploy/home-server/verify-static.sh` | 10.161 | `A5C6C78D960BCC2183EAC15E6E6BD931A47ADB773C74B7A60347DE4278F167CD` |
| `GASFLOW_PROGRESS.md` (M0) | 14.482 | `9C2013C7AE99C1900628F04C6F6746FBE3D3642460654D985C172DCFB17924E2` |
| `GASFLOW_FINALIZATION_READINESS_2026-11-10.md` (M0) | 63.368 | `7B91DF6928CE5A6355DAE51E86BEDEF608A3390D64C90EA1504C7EB5D47E781F` |
| `diff_src_tests.patch` (B15, original) | 31.599 | `02EE8AB6FFDA43E24AA5926AF9A1731DF788447D3CCFB95D75B28E2EBC13776F` |
| `diff_src_tests.repaired.patch` (B15, aplicável) | — | ver `docs/m2-campaign/artifacts/` |

> `deploy/home-server/.env.lab` existe (5.632 bytes) e **não** foi copiado nem lido: contém segredos.
> Apenas o exemplo (`.env.lab.example`) é versionável.

### 3.1 Evidências M0 preservadas

`%TEMP%\opencode\gasflow-m0-audit-2026-11-10\`
`01_reconciliacao_contagens.txt`, `05_fixgate_regress_1111.log`, `06_alembic_heads_1111.log`,
`07_roles_catalog_1111.log`, `08_boot_alembic_1111.log`, `09_p0_regression_1111.log`,
`10_schema_alignment_1111.log`. Nenhum foi alterado.

---

## 4. B15 — diagnóstico do patch

### 4.1 Sintoma

`git apply --check` falhava em 4 de 7 arquivos na base `599e2d3`, apesar de os blobs
pré-imagem do patch (`index`) coincidirem **exatamente** com os blobs do HEAD:

| Arquivo | Blob pré-imagem | Igual ao HEAD? |
|---|---|---|
| `backend/app/application/security/auth_service.py` | `140aaed` | sim |
| `backend/app/presentation/api/core/admin.py` | `22b25a3` | sim |
| `backend/tests/test_persistence_validation.py` | `2ce162e` | sim |
| `backend/tests/test_security.py` | `61241e5` | sim |
| `backend/tests/test_sync_batch_auth.py` | `d7c8afe` | sim |
| `desktop/src/main/config.ts` | `1ed094f` | sim |
| `desktop/tests/config.test.ts` | `204493c` | sim |

### 4.2 Causa raiz

O patch foi capturado no Windows com **dupla codificação**: os bytes UTF-8 do diff foram
interpretados como **CP850** e re-gravados como UTF-8. Resultado: `—` virou `ÔÇö`, `ã` virou `├ú`,
`═` virou `ÔòÉ`, etc. Os bytes ASCII casavam; qualquer linha com acento não casava.

Exemplo real:

```
esperado no patch : "Auth Matrix ÔÇö endpoint de m├íquina-para-m├íquina."
real no HEAD      : "Auth Matrix — endpoint de máquina-para-máquina."
```

Também havia CRLF no arquivo de patch (artefato de `Out-File`/`Tee-Object`).

### 4.3 Correção aplicada (reversível, sem tocar no original)

1. O original foi preservado em `docs/m2-campaign/artifacts/diff_src_tests.patch`
   (hash `02EE8AB6…376F`, idêntico ao artefato de `%TEMP%`).
2. Foi gerado `docs/m2-campaign/artifacts/diff_src_tests.repaired.patch` com:
   - normalização CRLF→LF;
   - inversão do mojibake linha a linha (`cp850` → `utf-8`, com fallback `cp437`/`cp1252`),
     aceita **somente** quando o round-trip é exato e invertível.
3. `git apply --check` passou a retornar **0**.

Nenhum conteúdo semântico foi inventado: a reparação é uma transformação de codificação
estritamente invertível, validada contra os blobs do HEAD.

### 4.4 Resultado da aplicação

```
 backend/app/application/security/auth_service.py |  25 +++
 backend/app/presentation/api/core/admin.py       |  17 +-
 backend/tests/test_persistence_validation.py     |  86 +++++++-
 backend/tests/test_security.py                   |  18 +-
 backend/tests/test_sync_batch_auth.py            | 238 ++++++++++++++++-------
 desktop/src/main/config.ts                       |  24 ++-
 desktop/tests/config.test.ts                     |  56 ++++++
 7 files changed, 378 insertions(+), 86 deletions(-)
```

**7/7 arquivos** aplicados na área M2. Nenhuma worktree original foi tocada.
EOL dos 7 arquivos foi normalizado para CRLF para manter a convenção da worktree.

---

## 5. Alembic — topologia observada (pré-B16)

30 arquivos de migração versionados + `d2_001` (untracked na worktree 5).

Cadeia única:

```
12f8390d5be4 → a7c1e9f2b4d6 → c8d4e2f6a9b1 → d1e5a7c3b2f8 → e4f7a9b1c3d5
→ f2b9d4c6a8e0 → b3a7c9e1d5f4 → c5e8a1f4b7d2 → e9b2c4d6a1f3 → b7d3e9f2a4c8
→ c3f8a1d7e9b2 → d7e4b1a9c6f2 → e1a5c9b3d7f4 → a4c8e2f6b1d3 → c2d8e4f6a1b3
→ e7b1c3d5f9a2 → f3a9c1e7d204
       ├── c4e8a2f6b1d7 → a9c4e1b7d2f5 → b3d7f1a5c9e2 → d4e8b2c6f1a3
       │   → e5c9f3a7b1d2 → 9f4b7e2a6c31 → c1a2b3d4e5f6 → a4b5c6d7e8f9
       │   → b7d3e1f9a2c4 → c9e1f3b5d7a8 → e5a7c9d1f3b6 → a8b6c4d2e9f7 → b9c7d5e3f1a2   (HEAD #1)
       └── d2_001                                                                          (HEAD #2)
```

`d2_001` é um **segundo filho** de `f3a9c1e7d204`. `b9c7d5e3f1a2` não tem filhos.
Os dois ramos alteram objetos distintos (financeiro/relatórios vs. auth/QR), o que permite
resolução por **migração de merge**, preservando ambos os IDs e históricos.

---

## 6. Situação dos bloqueios após M2.0

| Bloqueio | Estado após M2.0 |
|---|---|
| B15 — patch corrompido | **Resolvido na área M2** (mojibake reparado, 7/7 arquivos aplicados) |
| B16 — 2 heads Alembic | Pendente — merge migration a criar (M2.2) |
| D2 espalhado | Pendente — consolidação com proveniência (M2.3) |
| Cloudflare 0% | Túnel conectado, **sem rota pública** (M2.31: falta domínio e e-mail de Access; CA do Caddy ilegível pelo uid 65532 e SNI `caddy` sem SAN) |
| Runtime Docker/WSL | Pendente — revalidar (M2.8) |
| IP LAN `.156` sem DHCP fixo | Pendente — recomendação (M2.11) |
| Galaxy S10 | Pendente — reconfirmar conexão (M2.14) |

---

## 7. Declaração de integridade (M2.0)

- Worktrees originais alteradas: **nenhuma**.
- Arquivos originais alterados: **nenhum**.
- Branches originais alteradas: **nenhuma**.
- Commits criados: **nenhum**.
- Push/PR/tag/release: **nenhum**.
- Operações destrutivas (`reset --hard`, `clean`, `stash`, `restore`, `worktree remove/prune/repair/unlock`): **nenhuma**.
- Banco real utilizado: **não**.
- Segredos lidos ou copiados: **não**.
