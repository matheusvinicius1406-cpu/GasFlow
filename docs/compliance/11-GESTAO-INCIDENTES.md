# 11 — Gestão de Incidentes de Segurança e Vazamento

**Data:** 2026-12-17
**Base:** LGPD art. 48; Resolução CD/ANPD 15/2024 (consulta 2026-12-17:
comunicação em **3 dias úteis** contados do conhecimento; registro de
incidentes guardado por **pelo menos 5 anos**).

> Nenhuma comunicação oficial, petição ou notificação pode ser enviada em nome
> do controlador sem autorização do representante legal.

## 1. O que é incidente (classificação)

| Tipo | Exemplo | Gravidade inicial |
|---|---|---|
| Acesso indevido | conta de operador comprometida, acesso cross-tenant | Alta |
| Vazamento/exposição pública | banco em pasta pública, backup aberto, rota sem auth | Alta |
| Roubo de credenciais | token/refresh/chave de serviço exposta | Alta |
| Perda de dispositivo | celular do entregador ou notebook sem bloqueio | Média/Alta |
| Malware/ransomware | host comprometido | Alta |
| Alteração indevida | pedido/preço/estoque alterado sem autorização | Média |
| Destruição/indisponibilidade | perda de banco, falha de backup | Média/Alta |
| Exfiltração | envio de dados a destinatário não autorizado (ex.: IA/log) | Alta |

Critérios de risco/dano relevante (Res. 15/2024): dados sensíveis, de
crianças/adolescentes, financeiros, de autenticação, protegidos por sigilo,
tratados em larga escala, ou risco de discriminação/fraude/roubo de identidade.
Avaliar sempre. **Não comunicar todo erro técnico à ANPD.**

## 2. Papéis

| Papel | Responsabilidade |
|---|---|
| Detector (qualquer pessoa/serviço) | Registrar imediatamente no canal interno e não apagar evidências |
| Responsável técnico `[DEFINIR NOME/CONTATO]` | Contenção, preservação, análise técnica |
| Responsável jurídico/DPO `[DEFINIR — PENDENTE]` | Avaliação de obrigação de comunicação e texto |
| Representante legal `[DEFINIR]` | Autoriza comunicação oficial e manifestação |

## 3. Fluxo (detectar → conter → avaliar → comunicar → recuperar → registrar)

1. **Detecção e registro** — data/hora UTC, quem detectou, sistemas afetados.
   Abrir ficha mesmo se não confirmado.
2. **Contenção imediata** — revogar tokens/refresh/chaves, bloquear conta,
   isolar host, remover exposição pública, trocar segredo. Preservar logs
   (copiar, não sobrescrever).
3. **Preservação de evidências** — coletar logs, `auth_audit_log`, configs,
   hashes, sem copiar segredos para canais abertos.
4. **Avaliação** — quais dados, titulares, volume, risco/dano relevante,
   causa, alcance, terceiros envolvidos.
5. **Comunicação** — se houver risco/dano relevante: comunicar ANPD e
   titulares em até **3 dias úteis** do conhecimento (ou prazo legal específico
   menor). Usar canal oficial (formulário ANPD) e modelo em `internal/modelos/`.
6. **Recuperação** — corrigir causa, restaurar serviço com backup verificado,
   validar integridade.
7. **Pós-incidente** — relatório, lições, ações, atualização de risco/ROPA;
   **manter registro por no mínimo 5 anos**.

## 4. Evidências técnicas que o sistema já oferece

- `auth_audit_log` (ações administrativas e sensíveis, com IP/user agent).
- `ai_audit_log`/`ai_usage_events` (metadados de IA).
- Logs estruturados com `request_id` e redação de segredos.
- Rotinas de backup/verify (`/ops/backup/*`, scripts do host).
- Testes de isolamento/auth que comprovam o desenho.

## 5. Contatos e canais

- Canal interno de incidentes: `[PENDENTE DE CONFIRMAÇÃO PELO RESPONSÁVEL]`
- Encarregado/canal de titulares: `[PENDENTE DE CONFIRMAÇÃO PELO RESPONSÁVEL]`
- Formulário ANPD: https://www.gov.br/anpd/pt-br/anpd/canais_atendimento/agente-de-tratamento/comunicado-de-incidente-de-seguranca-cis

## 6. Modelos

- Relatório preliminar: `internal/modelos/incidente-relatorio-preliminar.md`
- Comunicação ao titular/ANPD: usar modelo preliminar como base e revisar com
  o jurídico antes de enviar.
