# 14 — Transferência Internacional de Dados

**Data:** 2026-12-17
**Base:** LGPD art. 33 a 36; Resolução CD/ANPD 19/2024 (texto integral a
conferir antes da conclusão jurídica).

> Colocar o servidor no Brasil **não impede** a transferência internacional:
> uma chamada de API ou um recurso carregado pelo navegador em outro país já
> caracteriza transferência.

## 1. Transferências identificadas

| Destino | Dado | Origem | Finalidade | País/região | Mecanismo proposto | Status |
|---|---|---|---|---|---|---|
| OpenRouter e demais provedores de IA (Groq, Gemini, SambaNova, Z.AI, Cohere, Hugging Face, Cloudflare) | prompt/texto (após `AIPrivacyGuard`) | backend | IA | EUA/Canadá/China/global | Cláusulas contratuais-padrão ou normas corporativas, se aplicável; avaliar base do art. 33 | **Pendente** — revisão jurídica |
| OpenStreetMap/Nominatim/Overpass | endereço/rua/CEP | backend | Geocodificação | Reino Unido/UE (Alemanha) | Verificar decisão de adequação/Res. 19 ou cláusulas; alternativa: auto-hospedar Photon/Overpass | **Pendente** |
| `tile.openstreetmap.org` | IP, coordenadas de visualização | navegador do usuário | Mapas | Reino Unido/UE | Informar na política; alternativa: tiles próprios | **Pendente** |
| Google Fonts | IP, user agent | navegador | Tipografia | EUA | Recomendado auto-hospedar e eliminar a transferência | **Ação recomendada** |
| zrok | tráfego HTTPS do servidor | servidor | Túnel público | EUA | Verificar termos; avaliar alternativa (Cloudflare Tunnel/DNS direto) | **Pendente** |
| GitHub Pages | IP do app na atualização | Driver PRO | Manifesto de update | EUA | Sem PII; ainda assim é conexão a terceiro | Documentar |
| Relay | posição do entregador, token | Driver PRO/Desktop | Telemetria | Provavelmente EUA (Fly.io) | Verificar região de deploy; dados de localização = alto risco | **Pendente** |
| WhatsApp/Meta | telefone, mensagens | serviço WhatsApp | Mensageria | EUA/global | Termos Meta; canal não oficial (Baileys) gera risco adicional | Pendente |
| ViaCEP / BrasilAPI / PontoFato | CEP/endereço | backend | Endereço | Brasil | Sem transferência internacional | OK |

## 2. Dados que NÃO devem sair para o exterior

- Senhas, tokens, chaves de API.
- Documentos pessoais (`delivery_drivers.document`, `holder_document`).
- Fotos de comprovante / assinaturas.
- Conversas privadas completas de clientes (enviar apenas o necessário).
- Coordenadas precisas sem necessidade.
- Dados sensíveis (não há coleta atual).

## 3. Regras implementadas no código (IA)

- `AIPrivacyGuard` substitui PII detectável e bloqueia resíduo em modo estrito
  (`strict_privacy`), aplicado no orquestrador multi-provedor e no OpenRouter.
- Provedores com modelo pago bloqueados por padrão (`AI_ZERO_COST_ONLY`).
- `ai_usage_events` guarda metadados de uso, não prompt/resposta.
- `AI_HISTORY_RETENTION_DAYS` configurável (default 30).
- **Verificar:** se todos os caminhos de provider (Gemini/Groq/etc.) passam pelo
  mesmo guard; e se o renomeador HF (opt-in) tem trava de confirmação explícita
  (há comentário em `scripts/renomear_agenda_local.py` sobre confirmação).

## 4. Próximos passos

1. Levantar, para cada fornecedor ativo em produção, a região real de
   processamento e o mecanismo legal aplicável (Res. 19/2024).
2. Firmar cláusulas contratuais-padrão/DPA com operadores.
3. Eliminar transferências desnecessárias (Google Fonts, tiles OSM).
4. Registrar a avaliação no ROPA e atualizar a Política de Privacidade antes
   de publicar.
5. Revisão jurídica obrigatória — este documento não conclui conformidade.
