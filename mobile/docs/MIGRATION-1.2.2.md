# Primeira migração — 1.2.1 → 1.2.2

## Por que existe

Os aparelhos em circulação podem estar na **1.2.1** (`versionCode` 4), cujo
atualizador antigo dependia do Home Server e só abria o navegador. A 1.2.2 é a
**versão de transição** que instala o novo atualizador independente.

## O que a 1.2.2 preserva

| Item | Valor |
|---|---|
| `applicationId` | `com.gasflowdriver` (inalterado) |
| Certificado | mesmo SHA-256 `47:10:...:0C` |
| `versionCode` | **5** (> 4) |
| `versionName` | 1.2.2 |
| Runtime | `gasflow-rn076-1` |

Como o `applicationId` e a assinatura são os mesmos e o `versionCode` é maior,
o Android aceita a instalação **por cima** da 1.2.1, preservando dados, sessão,
URL do servidor, consentimento LGPD e fila offline.

## Pré-condições

- Keystore de produção disponível (a mesma da 1.2.1).
- APK de referência 1.2.1 disponível para teste (Release antiga / cópia local).
- Aparelho de teste com ADB.

## Procedimento de validação (aparelho de teste)

1. Instalar a 1.2.1 de referência e fazer login.
2. Confirmar `versionCode` 4 e assinatura:
   ```bash
   adb shell dumpsys package com.gasflowdriver | grep versionCode
   ```
3. Publicar a 1.2.2 (Release + manifesto) — **somente após autorização**.
4. No aparelho, abrir o app e aguardar a checagem (1,5 s após o boot).
5. Confirmar que a UI mostra `v1.2.1 → v1.2.2` com changelog e tamanho.
6. Baixar, acompanhar o progresso e confirmar a instalação no Android.
7. Reabrir o app: login, URL do servidor e sessão devem continuar válidos.
8. Confirmar `versionCode` 5 e a mesma assinatura.
9. Repetir testando: cancelamento, modo avião, atualização opcional adiada,
   atualização obrigatória (manifesto com `minimum_supported_version_code` 5),
   permissão de "apps desconhecidos" negada e depois concedida.
10. Só liberar para a frota depois de todos os passos acima.

## Riscos conhecidos

- **Assinatura dos aparelhos em campo não foi comprovada pela auditoria M0.**
  O APK público 1.2.1 coincide com a keystore, mas não há evidência de que
  todos os aparelhos instalados usem esse certificado. Se algum aparelho tiver
  sido instalado com outra chave, a atualização será recusada pelo Android —
  ele **não** deve ser desinstalado; o caso exige análise individual.
- Aparelhos que não são 1.2.1 (versões anteriores) também recebem a 1.2.2,
  pois `minimum_supported_version_code` é 4 e o `versionCode` 5 é maior.
- A validação física é obrigatória antes da distribuição geral.

## Reversão

Ver `ROLLBACK.md`. A 1.2.1 continua disponível na Release antiga; nunca reduzir
`versionCode` nem republicar a 1.2.1 por cima da 1.2.2.
