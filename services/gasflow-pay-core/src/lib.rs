//! GasFlow Pay Core — núcleo interno de pagamentos PIX em Rust.
//!
//! Escopo atual:
//! - BR Code PIX (geração/validação estrita, campo 54 com ponto decimal)
//! - Máquina de estados de pagamento (sem float; centavos inteiros)
//! - Webhook PIX com HMAC-SHA256, timestamp, event_id, valor/moeda/recebedor
//! - API interna versionada `/internal/v1` com autenticação de serviço
//! - Provider mock (sem rede) para testes/homologação
//!
//! Produção permanece DESLIGADA: nenhum PSP real está integrado.

pub mod api;
pub mod brcode;
pub mod domain;
pub mod plan;
pub mod state;
pub mod webhook;

pub use api::router;
pub use brcode::{
    build_br_code, crc16_ccitt, normalize_ascii, parse_amount_cents, parse_tlv, sanitize_txid,
    validate_br_code, validate_pix_key, BrCodeError, ParsedBrCode,
};
pub use domain::{DomainError, Payment, PaymentStatus};
pub use plan::{
    split_installments_cents, split_pix_allocation, validate_allocation_sum, PlanError,
};
pub use state::AppState;
pub use webhook::{
    compute_signature, validate_event, verify_signature, PixWebhookEvent, WebhookError,
};
