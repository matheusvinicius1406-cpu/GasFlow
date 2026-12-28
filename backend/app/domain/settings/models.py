"""Settings domain — defaults do quadro de configurações (seed inicial)."""

DEFAULT_SETTINGS = [
    # (key, category, value, description)
    ("site_name", "general", "GasFlow", "Nome da plataforma"),
    ("timezone", "general", "America/Belem", "Fuso horário padrão"),
    ("currency", "general", "BRL", "Moeda principal"),
    ("whatsapp_auto_reply", "whatsapp", True, "Resposta automática no WhatsApp"),
    ("whatsapp_agent_enabled", "whatsapp", True, "IA do WhatsApp ativa"),
    ("whatsapp_reactivate_enabled", "whatsapp", False, "Reativação de clientes inativos (WhatsApp)"),
    ("whatsapp_reactivate_days", "whatsapp", 90, "Dias de inatividade para reativar"),
    (
        "whatsapp_reactivate_template",
        "whatsapp",
        "Olá {{nome}}! Faz tempo que não falamos. Para manter seus dados atualizados, confirme seu endereço:\nRua: {{rua}} Nº{{numero}}\nComplemento: {{complemento}}\nBairro: {{bairro}}\nSe algum dado estiver errado, responda com a correção. \U0001f60a",
        "Template da mensagem de reativação",
    ),
    (
        "whatsapp.community_invite_link",
        "whatsapp",
        "",
        "Link de convite do WhatsApp Community (chat.whatsapp.com/...). Vazio = desabilitado.",
    ),
    # ── Indicação (F10.2): URL base da página pública de cadastro ─────
    # O admin copia o link do convite apontando para a página web (Vercel):
    # {base}/cadastro?token=GF-INV-... Vazio = mantém o link wa.me (legado).
    (
        "referral.signup_base_url",
        "operations",
        "",
        "URL base da página de cadastro por convite (ex.: https://gasflow.vercel.app). Vazio = link wa.me legado.",
    ),
    ("notify_order_created", "notifications", True, "Notificar admin quando pedido chega"),
    (
        "notify_driver_webhook",
        "notifications",
        "",
        "Webhook para notificar motoristas",
    ),
    ("pix_enabled", "integrations", True, "Habilitar PIX"),
    (
        "payment_methods",
        "integrations",
        ["PIX", "DINHEIRO", "CARTAO"],
        "Métodos de pagamento disponíveis",
    ),
    ("delivery_estimation_mode", "operations", "heuristic", "heuristic ou osrm"),
    # ── Operação comercial do site (tenant default) ──────────
    # Nenhum valor comercial real é presumido: null/lista vazia = não
    # configurado, e a API pública bloqueia pedidos até o responsável
    # preencher e ativar. Ver app/application/commerce/config.py.
    ("commerce.orders_enabled", "operations", False, "Aceitar pedidos pelo site público"),
    ("commerce.delivery_fee", "operations", None, "Taxa fixa de entrega (R$) ou null se não configurada"),
    ("commerce.minimum_order", "operations", None, "Pedido mínimo (R$) ou null se não configurado"),
    (
        "commerce.opening_hours",
        "operations",
        {"start": "", "end": ""},
        "Horário de funcionamento (HH:MM início/fim); vazio = não configurado",
    ),
    (
        "commerce.working_days",
        "operations",
        [],
        "Dias de funcionamento (0=segunda ... 6=domingo); vazio = não configurado",
    ),
    (
        "commerce.delivery_neighborhoods",
        "operations",
        [
            "Cruzeiro",
            "Ponta Grossa",
            "Maracuera",
            "Agulha",
            "Paracuri",
            "Campina de Icoaraci",
            "Águas Negras",
            "Conjunto Eduardo Angelim",
            "Conjunto do Riso",
            "Conjunto Fé em Deus",
        ],
        "Bairros atendidos (lista inicial editável); vazio = não configurado",
    ),
    (
        "commerce.weekly_schedule",
        "operations",
        {},
        "Horário por dia da semana (0=seg..6=dom: {start,end} ou null fechado); vazio usa o formato legado",
    ),
    (
        "commerce.depot_latitude",
        "operations",
        None,
        "Latitude oficial do depósito (pendente de confirmação; sem valor bloqueia regras de distância)",
    ),
    (
        "commerce.depot_longitude",
        "operations",
        None,
        "Longitude oficial do depósito (pendente de confirmação)",
    ),
    (
        "commerce.blocked_product_terms",
        "operations",
        ["P45"],
        "Termos adicionais de produto bloqueados para novas vendas; P45 é bloqueio obrigatório e não pode ser removido",
    ),
    (
        "commerce.cancellation_policy",
        "operations",
        "",
        "Texto informativo da política de cancelamento exibido no site",
    ),
    # ── IA (Item 3) ─────────────────────────────────────────
    # Toggle admin da IA. O provider_factory lê esta chave em runtime;
    # desligar aqui derruba TODA a IA (Copilot, WhatsApp agent) de imediato,
    # sem restart. Fallback externo não existe (Fase 4.2, cenário B).
    ("ai.enabled", "ai", True, "Ativar Inteligência (IA)"),
    # ── App do Entregador (LGPD) ────────────────────────────
    # Janela de trabalho do motorista: localização só é aceita dentro dela
    # (driver_location_service). "HH:MM"; suporta travessia de meia-noite.
    ("driver.work_hours.start", "operations", "06:00", "Início do horário de trabalho (rastreamento)"),
    ("driver.work_hours.end", "operations", "22:00", "Fim do horário de trabalho (rastreamento)"),
    (
        "driver.tracking.interval_seconds",
        "operations",
        120,
        "Intervalo de envio de posição pelo app do entregador (segundos)",
    ),
    # ── Estoque do entregador (F7, §3.3.1) ──────────────────
    # Divergência de reconciliação acima disto (cheios ou vazios) bloqueia
    # novas cargas até reconciliação manual.
    (
        "driver.stock.tolerance",
        "operations",
        2,
        "Tolerância de divergência na reconciliação de estoque do entregador",
    ),
    # ── Geocoding de contatos (.vcf) — D11 ──────────────────
    # Cidade/UF default do renomeador: os .vcf do cliente raramente trazem o
    # município, e sem ele nem o ViaCEP nem a chave do cache de rua fecham.
    # São fato do negócio (uma revenda atende uma cidade), por isso vivem no
    # quadro de configurações e não em env.
    # Valor do seed = cidade do cliente (REV. 7 §17.1 do prompt da Fase 2);
    # editável no quadro de configurações se o atendimento mudar de cidade.
    (
        "contacts.default_city",
        "operations",
        "Belém",
        "Cidade padrão dos contatos importados (.vcf) — usada no geocoding",
    ),
    (
        "contacts.default_uf",
        "operations",
        "PA",
        "UF padrão dos contatos importados (.vcf) — ex.: PA",
    ),
    ("dark_mode", "appearance", False, "Tema escuro no frontend"),
    ("brand_color", "appearance", "#E30613", "Cor primária do GasFlow"),
    # ── Impressão em tempo real (F3) ────────────────────────
    # Auto-print só dispara para pedidos nestes status (lista separada
    # por vírgula). Default "PAID,CONFIRMED": pedido novo sem filtro
    # imprimiria lixo (itens em draft, cancelados, etc.).
    (
        "printer.auto_print.min_status",
        "operations",
        "PAID,CONFIRMED",
        "Status que disparam auto-print (lista separada por vírgula)",
    ),
]

SETTING_CATEGORIES = ("general", "whatsapp", "notifications", "integrations", "operations", "appearance", "ai")
