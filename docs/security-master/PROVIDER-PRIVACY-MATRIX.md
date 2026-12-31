# MATRIZ DE PROVEDORES E PRIVACIDADE — GasFlow

**Data:** 30/12/2026 · **Base:** `d5fb51c4` + working tree local de voz/IA (sem
commit). **Escopo:** tenant único `COMPANY_TENANT_ID` (default), P13 e água 20 L.
**Aviso:** esta matriz é técnica e baseada em código/configuração; **não** é
parecer jurídico e **não** confirma contratos, DPA, suboperadores, região ou
política de treinamento. Nenhum contrato/DPA foi verificado nesta missão.
O proprietário deve validar com apoio jurídico antes de enviar dados reais a
qualquer provedor externo.

## 1. Critério de classificação

- **Local:** processamento no host do GasFlow/Home Server/desktop; sem saída de
  dados para terceiro.
- **Externo:** dados saem do ambiente controlado e chegam a terceiro; exige
  avaliação de base legal, contrato/DPA, suboperadores, transferência
  internacional, retenção, treinamento e segurança.
- **Bloqueado para dados reais:** configuração default impede uso real ou gate
  exige aprovação humana formal antes de habilitar.
- **Não verificado:** não há evidência suficiente nesta auditoria para afirmar
  conformidade, segurança ou ausência de treinamento.

## 2. Provedores de IA e voz

| Provedor/recurso | Uso no GasFlow | Dados que podem sair | Controle/default no código | Privacidade / contrato | Status para dados reais |
|---|---|---|---|---|---|
| **Gemini Live / Google Gemini API** (`gemini-live-1`, `gemini-4-live`, `gemini-live-duplex-1`, `gemini-transcribe-live-1`) | Voz em tempo real/STT experimental; function calling de ferramentas allowlistadas | áudio, transcrição, prompt/contexto, resultados de ferramentas | `GEMINI_LIVE_ENABLED=false` e `GEMINI_LIVE_ALLOW_SANDBOX=false` por padrão; `FREE_SANDBOX_ONLY`; sem fallback pago; chave só via ambiente | Termos/DPA, região, treinamento e retenção **não verificados**; documentação de homologação cobre apenas bench sintético (`gemini-live-1` funcional mas não homologado; `gemini-4-live` com timeout/auto; `gemini-live-duplex-1` rejeitado em BidiGenerateContent; `gemini-transcribe-live-1` não implementado) | **BLOQUEADO** (Gate A) |
| **Faster-Whisper local** | STT do pipeline de voz local | áudio/transcrição ficam no host | Provider local; homologado como componente em bancada sintética (WER médio ~0,233 no teste, latência ~2,3 s) | Dados não saem do host; licença/modelo e atualização devem ser acompanhados; ainda assim há risco de memória/log/arquivo temporário | **BLOQUEADO para dados reais até Gate B**; permitido em testes sintéticos |
| **Piper local** | TTS do pipeline local | texto da resposta/áudio gerado no host | Provider local; voz `pt_BR-faber-medium` homologada como componente em teste sintético (RTF médio ~0,132) | Dados ficam no host; verificar licença de voz/modelo e uso comercial | **BLOQUEADO para dados reais até Gate B**; permitido em testes sintéticos |
| **Kokoro local** | TTS local alternativo | texto/áudio no host | Provider local; benchmark indicou RTF ~1,613 (lento para produção) | Sem envio externo; viabilidade de CPU/GPU e licença a confirmar | Não homologado para produção |
| **Vosk local** | STT local alternativo | áudio no host | Falha de build no Python 3.14 neste ambiente | Não aplicável até build estável | Não homologado / indisponível |
| **Fish (hospedado pago ou local)** | Voz alternativa | áudio/texto se hospedado | Sem chave e sem GPU/licença favorável no ambiente local; hospedado é pago | Provedor pago e termos não verificados | **Não usar** (custo/licença não aprovados) |
| **Ollama / inferência local de LLM** | Removido do caminho de IA | prompts/contexto | Factory sem Ollama; política de custo zero | — | **Proibido** no escopo atual |
| **OpenRouter (`:free` allowlist)** | LLM multi-provedor de custo zero | prompt/mensagem e contexto necessário; possivelmente dados de cliente | Provider existe com allowlist `:free` e validação de preço; `AI_ZERO_COST_ONLY` bloqueia pagos; chave via ambiente | Termos/DPA, região, uso para treinamento e suboperadores **não verificados**; modelos gratuitos podem ter políticas distintas | Condicionado: **não enviar dados reais de clientes** sem aprovação/avaliação contratual e gate de IA |
| **Groq** | Provider de catálogo de custo zero/trial | prompt/contexto | Catálogo/política de custo zero; chave via ambiente | Termos/DPA/treinamento/região **não verificados** | Condicionado: somente após aprovação e avaliação de privacidade |
| **Z.AI** | Provider de catálogo | prompt/contexto | Catálogo/política de custo zero; chave via ambiente | Termos/DPA/treinamento/região **não verificados** | Condicionado: somente após aprovação e avaliação de privacidade |
| **SambaNova** | Provider de catálogo | prompt/contexto | Catálogo/política de custo zero; chave via ambiente | Termos/DPA/treinamento/região **não verificados** | Condicionado: somente após aprovação e avaliação de privacidade |
| **Cohere (trial/condicionado)** | Provider de catálogo | prompt/contexto | Catálogo/política de custo zero/trial; chave via ambiente | Termos/DPA/treinamento/região **não verificados** | Condicionado: somente após aprovação e avaliação de privacidade |
| **Hugging Face** | Provider explícito (potencialmente faturável/inferência) | prompt/contexto | Bloqueado por `AI_ZERO_COST_ONLY`/`AI_ALLOW_PAID_MODELS`; exige autorização explícita dupla | Termos/DPA/treinamento/região **não verificados** | **Bloqueado** por padrão; somente decisão explícita do proprietário |
| **OpenAI** | Provider explícito (potencialmente pago) | prompt/contexto | Idem Hugging Face; sem fallback pago automático | Termos/DPA/treinamento/região **não verificados** | **Bloqueado** por padrão; somente decisão explícita do proprietário |
| **NullProvider / MockProvider** | IA desligada ou testes | nenhum dado sai | Default seguro quando IA desabilitada não configurada; mock somente testes | — | Seguro para produção sem IA externa |

> **Regra de ouro:** “custo zero” não significa “privacidade garantida”. Um
> modelo gratuito pode usar dados para treinamento ou ter retenção diferente.
> Portanto, dados reais de clientes em prompt/áudio/transcrição externa só após
> avaliação e aprovação do proprietário.

## 3. Serviços operacionais e terceiros

| Provedor/serviço | Função | Dados que podem sair/transitar | Controle observado | Privacidade / contrato | Status/ação |
|---|---|---|---|---|---|
| **Meta WhatsApp Cloud API** | Canal oficial de mensagens WhatsApp | telefone, nome, conteúdo de mensagens, mídia, status | Webhook valida `X-Hub-Signature-256` (`WHATSAPP_CLOUD_API_APP_SECRET`) e falha fechado; segredo/verify token lidos por request e corpo limitado a 256 KiB (GFS-SEC-016 corrigido); tenant resolvido pela conta `primary`; gateway interno com chave em tempo constante | Termos/DPA da Meta, região, retenção e suboperadores **não verificados** | Em operação se configurado; revisar contrato/opt-in antes de ampliar |
| **PSP PIX / instituição financeira** | Cobrança PIX / webhook / liquidação / estorno | txid, valor, status, chave PIX, dados do pagador (conforme PSP) | **Nenhum PSP real integrado**; PIX atual é BR Code estático + webhook HMAC genérico endurecido (`event_id`, timestamp, valor, moeda, recebedor, tenant, 64 KiB, inbox `pix_webhook_events`); `MockPixProvider`/HTTP genérico/aliases não homologados | Provedor/contrato/região/custos **desconhecidos**; não presumir gratuidade; DPA/LGPD não verificado | **Bloqueado por Gate P** (PIX real); manter segredo forte/rotacionado e núcleo Rust desligado |
| **GasFlow Pay Core (Rust, interno)** | Núcleo interno de BR Code/estado/webhook (experimental) | metadados de pagamento/BR Code em memória local | Bind loopback default `127.0.0.1:8091`; `PAY_CORE_INTERNAL_TOKEN` obrigatório; `PAY_CORE_ENABLED=false` no cliente Python; um único escritor por tabelas (ainda sem persistência própria) | Serviço interno, não é terceiro; logs/métricas devem evitar PII/segredo | **Experimental / não produção**; Gate P e GFS-SEC-019 |
| **Zrok** | Túnel público para o Home Server | tráfego HTTP/WebSocket público (TLS na borda) | Caddy sobrescreve IP confiável e filtra logs; Compose de produção não publica Postgres/Redis | Termos/DPA, região e disponibilidade do túnel **não verificados**; tráfego é cifrado ponto a ponto? confirmar configuração real | Revisar contrato/privacidade e monitorar exposição pública; não é armazenamento de dados por si |
| **GitHub Actions / GHCR** | CI/CD, imagens de container | código-fonte, logs de build, imagens, metadados de execução | Actions fixadas por SHA; permissões mínimas adicionadas em `ci.yml`, `e2e.yml`, `build-push.yml`; segredos devem ficar em GitHub Secrets | Termos/DPA, região e retenção de logs **não verificados**; segredos não devem ir para logs/artefatos | Revisar permissões por job, usar environments protegidos e OIDC quando possível; nunca logar segredos |
| **Google Fonts no HTML do SPA** | Fonte tipográfica | IP, user-agent e cabeçalhos do navegador do usuário para o Google | Referência no HTML do SPA | Pode configurar transferência/rastreamento de metadados; termos/consentimento LGPD **não verificados** | Preferir self-host das fontes ou avaliar consentimento/aviso de privacidade |
| **ViaCEP / Entre Ruas (opcionais)** | Consulta de CEP/rotas quando habilitados | CEP/endereço/coordenadas | Configuração opcional no backend (`viacep_enabled`/provider); não foram exercitados nesta auditoria | Termos/DPA/região **não verificados** | Confirmar se estão ativos no ambiente real e registrar na política de privacidade |
| **Destino de backup externo configurado no Home Server** | Cópia de backup do banco/arquivos | backup completo (PII, pedidos, segredos cifrados quando aplicável) | Scripts usam identidade fora do repositório; não acessados nesta auditoria | Provedor, região, criptografia em repouso/trânsito, retenção e contrato **não verificados** | Gate de infraestrutura/backup: confirmar criptografia, acesso mínimo, teste de restore e expurgo |
| **Serviços internos GasFlow (backend, WhatsApp local, relay, agente, impressão)** | Processamento local/LAN | dados operacionais conforme fluxo | Credenciais de escopo restrito, tenant pela credencial, criptografia AES-GCM de credenciais de integração | Não são terceiros, mas são superfícies de confiança; logs/segredos e atualizações precisam de controle | Manter inventário e revisão de acesso; ver `docs/security/SERVICE_CREDENTIALS.md` |

## 4. Dados por categoria e minimização

| Categoria | Onde é necessário | Cuidados antes de enviar a terceiro |
|---|---|---|
| Nome, telefone, endereço | pedido, entrega, WhatsApp | Não enviar a provedor de IA se a tarefa não exigir; mascarar em logs/testes; base legal e aviso de privacidade |
| CPF/CNPJ, dados financeiros | pedido/fiscal/PIX | Evitar em prompt de LLM; restringir a fluxo financeiro; nunca em teste/arquivo de exemplo |
| Áudio e transcrição de voz | atendimento por voz | Dados sensíveis pelo conteúdo; áudio não deve ser gravado por padrão; voz remota exige Gate A; voz local exige Gate B |
| Localização e prova de entrega | logística | Acesso mínimo por motorista/entrega; não usar em prompts externos; retenção definida |
| Conversas WhatsApp | atendimento | DPA Meta/opt-in; conteúdo pode conter dados sensíveis; cuidado com retenção e logs |
| Metadados de auditoria/IA | segurança | Guardar somente metadados necessários; evitar prompt/resposta completos; limitar acesso por `ai.use`/admin |
| Segredos e credenciais | autenticação/integração | Nunca saem para provedor de IA; cifrados em repouso quando aplicável; rotação e cofre |

## 5. Checklist obrigatório para novo provedor (gate de privacidade)

Antes de habilitar qualquer provedor/recurso externo para dados reais:

1. Inventariar dados enviados, finalidade, base legal e necessidade (minimização).
2. Obter e arquivar contrato/DPA, lista de suboperadores, região e mecanismo de
   transferência internacional; confirmar se há uso para treinamento e retenção.
3. Definir flag/segredo fora do repositório, limite de custo, kill switch e
   monitoramento de uso; não usar fallback pago automático.
4. Revisar logs/auditoria para não persistir conteúdo sensível e garantir
   redaction; definir retenção e expurgo.
5. Executar testes apenas com fixtures sintéticas e registrar evidências.
6. Aprovação formal do proprietário (e apoio jurídico quando aplicável) antes de
   ligar em produção; registrar decisão em `SECURITY-GATES.md`.

**Conclusão:** não há evidência para afirmar que qualquer provedor externo
lista acima garante “não treinamento”, anonimização ou conformidade LGPD. O
estado seguro atual é manter voz remota e provedores pagos bloqueados, usar
dados sintéticos em testes e obter aprovação formal antes de expandir.
