//! Webhook PIX: assinatura HMAC-SHA256, janela de timestamp, validação de
//! evento (event_id, valor, moeda, recebedor, tenant) e idempotência.

use crate::brcode::parse_amount_cents;
use hmac::{Hmac, Mac};
use serde::{Deserialize, Serialize};
use sha2::Sha256;
use std::fmt;

type HmacSha256 = Hmac<Sha256>;

pub const MAX_WEBHOOK_BODY_BYTES: usize = 64 * 1024;
pub const DEFAULT_MAX_AGE_SECONDS: i64 = 300;

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct WebhookError(pub &'static str);

impl fmt::Display for WebhookError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "{}", self.0)
    }
}
impl std::error::Error for WebhookError {}

#[derive(Debug, Clone, Deserialize, Serialize)]
pub struct PixWebhookEvent {
    pub event_id: String,
    pub timestamp: i64,
    pub txid: String,
    pub status: String,
    /// Valor decimal como string (ex.: "150.00") — mesma notação do BR Code.
    pub amount: String,
    pub currency: String,
    pub recipient_key: String,
    #[serde(default)]
    pub tenant_id: Option<String>,
}

pub fn compute_signature(body: &[u8], secret: &str) -> String {
    let mut mac =
        HmacSha256::new_from_slice(secret.as_bytes()).expect("hmac aceita qualquer chave");
    mac.update(body);
    hex::encode(mac.finalize().into_bytes())
}

pub fn verify_signature(body: &[u8], signature_hex: &str, secret: &str) -> bool {
    if secret.is_empty() || signature_hex.is_empty() {
        return false;
    }
    let Ok(sig_bytes) = hex::decode(signature_hex.trim()) else {
        return false;
    };
    let Ok(mut mac) = HmacSha256::new_from_slice(secret.as_bytes()) else {
        return false;
    };
    mac.update(body);
    mac.verify_slice(&sig_bytes).is_ok()
}

pub fn validate_event_id(event_id: &str) -> Result<(), WebhookError> {
    if event_id.is_empty() || event_id.len() > 128 {
        return Err(WebhookError("event_id inválido"));
    }
    if !event_id
        .chars()
        .all(|c| c.is_ascii_alphanumeric() || matches!(c, '_' | '.' | ':' | '-'))
    {
        return Err(WebhookError("event_id inválido"));
    }
    Ok(())
}

/// Valida campos intrínsecos do evento (sem depender do pagamento).
pub fn validate_event(
    event: &PixWebhookEvent,
    now_unix: i64,
    max_age: i64,
) -> Result<i64, WebhookError> {
    validate_event_id(&event.event_id)?;
    if (now_unix - event.timestamp).abs() > max_age {
        return Err(WebhookError("timestamp fora da janela permitida"));
    }
    if event.txid.is_empty() || event.txid.len() > 100 {
        return Err(WebhookError("txid inválido"));
    }
    if event.status.trim().is_empty() {
        return Err(WebhookError("status obrigatório"));
    }
    if event.currency != "BRL" {
        return Err(WebhookError("currency deve ser BRL"));
    }
    if event.recipient_key.trim().is_empty() {
        return Err(WebhookError("recipient_key obrigatório"));
    }
    parse_amount_cents(event.amount.trim()).map_err(|_| WebhookError("amount inválido"))
}

/// Valida o evento contra o pagamento encontrado.
pub fn validate_against_payment(
    event: &PixWebhookEvent,
    amount_cents: i64,
    payment_tenant: &str,
    payment_amount_cents: i64,
    payment_recipient_key: &str,
) -> Result<(), WebhookError> {
    if let Some(tenant) = &event.tenant_id {
        if tenant != payment_tenant {
            return Err(WebhookError("tenant_id divergente"));
        }
    }
    if payment_recipient_key.is_empty()
        || event.recipient_key.trim() != payment_recipient_key.trim()
    {
        return Err(WebhookError("recipient_key divergente"));
    }
    if amount_cents != payment_amount_cents {
        return Err(WebhookError("amount divergente"));
    }
    Ok(())
}
