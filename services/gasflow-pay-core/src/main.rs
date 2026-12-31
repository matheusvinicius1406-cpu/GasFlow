//! Binário interno do GasFlow Pay Core.
//!
//! Bind padrão: 127.0.0.1:8091 (NUNCA expor em 0.0.0.0/proxy público).
//! `PAY_CORE_INTERNAL_TOKEN` é obrigatório (fail-closed).
//! `PAY_CORE_WEBHOOK_SECRET` vazio desliga o webhook (503).

use gasflow_pay_core::{router, AppState};
use std::net::SocketAddr;

#[tokio::main]
async fn main() {
    let bind = std::env::var("PAY_CORE_BIND").unwrap_or_else(|_| "127.0.0.1:8091".to_string());
    let token = std::env::var("PAY_CORE_INTERNAL_TOKEN").unwrap_or_default();
    if token.trim().is_empty() {
        eprintln!("PAY_CORE_INTERNAL_TOKEN é obrigatório (serviço interno fail-closed)");
        std::process::exit(2);
    }
    let webhook_secret = std::env::var("PAY_CORE_WEBHOOK_SECRET").unwrap_or_default();
    let max_age: i64 = std::env::var("PAY_CORE_WEBHOOK_MAX_AGE_SECONDS")
        .ok()
        .and_then(|v| v.parse().ok())
        .unwrap_or(300);

    let state = AppState::new(token, webhook_secret, max_age);
    let app = router(state);
    let addr: SocketAddr = bind.parse().expect("PAY_CORE_BIND inválido");
    if !addr.ip().is_loopback() {
        eprintln!(
            "AVISO: bind não-loopback ({addr}); o núcleo deve ficar em rede interna autenticada"
        );
    }
    let listener = tokio::net::TcpListener::bind(addr)
        .await
        .expect("falha ao abrir socket interno");
    eprintln!("gasflow-pay-core ouvindo em {addr} (contrato internal/v1)");
    axum::serve(listener, app).await.expect("erro no servidor");
}
