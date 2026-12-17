# Checklist — Análise de Novo Fornecedor / Terceiro

**Data-base:** 2026-12-17
Aplicar **antes** de ativar qualquer integração (IA, mapas, pagamento,
mensageria, hospedagem, analytics, SDK, e-mail, armazenamento).

## 1. Identificação
- [ ] Nome, país, contato técnico/jurídico.
- [ ] Serviço e funcionalidade que vai usar.

## 2. Dados
- [ ] Quais dados pessoais serão enviados? (listar campos)
- [ ] Há dado sensível, financeiro, de menor ou credencial? (se sim, justificar)
- [ ] Minimização: dá para enviar menos dados ou pseudonimizar/redigir?
- [ ] O fornecedor recebe dados automaticamente (SDK no navegador/app) ou só via backend?

## 3. Finalidade e base legal
- [ ] Finalidade entra no ROPA (`03`) e na matriz de bases (`06`).
- [ ] Base legal definida e revisada.

## 4. Privacidade e segurança do fornecedor
- [ ] Política de privacidade lida: retenção, uso para treinamento, subprocessadores.
- [ ] Localização do processamento e transferência internacional (Res. 19/2024).
- [ ] Segurança: criptografia, controle de acesso, histórico de incidentes.
- [ ] Papel: controlador, operador ou controlador independente (contrato/DPA).

## 5. Contrato
- [ ] Instruções de tratamento, confidencialidade, segurança, incidentes.
- [ ] Eliminação/devolução ao término.
- [ ] Direito de auditoria/evidência.

## 6. Técnico
- [ ] Segredo em env/cofre (nunca no frontend/renderer/log).
- [ ] Limite de custo/uso e rate limit.
- [ ] Controle de fallback/desligamento (kill switch).
- [ ] Dados de teste sintéticos (nunca produção).

## 7. Atualização documental
- [ ] `13-FORNECEDORES-E-OPERADORES.md` atualizado.
- [ ] `14-TRANSFERENCIA-INTERNACIONAL.md` atualizado.
- [ ] `08-INVENTARIO-COOKIES.md` atualizado (se afetar navegador/app).
- [ ] `15-AVALIACAO-RISCOS-RIPD.md` atualizado.

**Aprovado por:** __________ Data: ____/____/____
