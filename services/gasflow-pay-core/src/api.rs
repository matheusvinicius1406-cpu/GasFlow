//! API interna versionada (`/internal/v1`) — nunca exposta à internet.
//! Autenticação de serviço obrigatória via `X-Internal-Token`.

use crate::brcode::{
    build_br_code, parse_amount_cents, sanitize_txid, validate_br_code, validate_pix_key,
    ParsedBrCode,
};
use crate::domain::{DomainError, Payment, PaymentStatus};
use crate::state::{now_unix, AppState};
use crate::webhook::{
    validate_against_payment, validate_event, verify_signature, PixWebhookEvent,
    MAX_WEBHOOK_BODY_BYTES,
};
use axum::body::Bytes;
use axum::extract::{Path, State};
use axum::http::{HeaderMap, StatusCode};
use axum::response::{IntoResponse, Response};
use axum::routing::{get, post};
use axum::{Json, Router};
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};

#[derive(Debug)]
pub struct ApiError {
    status: StatusCode,
    code: &'static str,
    message: String,
}

impl ApiError {
    fn new(status: StatusCode, code: &'static str, message: impl Into<String>) -> Self {
        Self {
            status,
            code,
            message: message.into(),
        }
    }
    fn bad_request(msg: impl Into<String>) -> Self {
        Self::new(StatusCode::BAD_REQUEST, "BAD_REQUEST", msg)
    }
    fn not_found(msg: impl Into<String>) -> Self {
        Self::new(StatusCode::NOT_FOUND, "NOT_FOUND", msg)
    }
    fn conflict(code: &'static str, msg: impl Into<String>) -> Self {
        Self::new(StatusCode::CONFLICT, code, msg)
    }
    fn internal(msg: impl Into<String>) -> Self {
        Self::new(StatusCode::INTERNAL_SERVER_ERROR, "INTERNAL", msg)
    }
}

impl IntoResponse for ApiError {
    fn into_response(self) -> Response {
        (
            self.status,
            Json(json!({ "error": self.code, "message": self.message })),
        )
            .into_response()
    }
}

impl From<DomainError> for ApiError {
    fn from(err: DomainError) -> Self {
        match err {
            DomainError::RefundRequiresProviderConfirmation => {
                ApiError::conflict("REFUND_REQUIRES_PROVIDER", err.to_string())
            }
            DomainError::InvalidTransition { .. } => {
                ApiError::conflict("INVALID_TRANSITION", err.to_string())
            }
            other => ApiError::bad_request(other.to_string()),
        }
    }
}

fn constant_time_eq(a: &[u8], b: &[u8]) -> bool {
    if a.len() != b.len() {
        return false;
    }
    let mut diff = 0u8;
    for (x, y) in a.iter().zip(b.iter()) {
        diff |= x ^ y;
    }
    diff == 0
}

fn require_token(headers: &HeaderMap, state: &AppState) -> Result<(), ApiError> {
    let expected = &state.inner.internal_token;
    if expected.is_empty() {
        return Err(ApiError::new(
            StatusCode::SERVICE_UNAVAILABLE,
            "NOT_CONFIGURED",
            "PAY_CORE_INTERNAL_TOKEN não configurado",
        ));
    }
    let got = headers
        .get("x-internal-token")
        .and_then(|v| v.to_str().ok())
        .unwrap_or("");
    if !constant_time_eq(got.as_bytes(), expected.as_bytes()) {
        return Err(ApiError::new(
            StatusCode::UNAUTHORIZED,
            "UNAUTHORIZED",
            "token de serviço inválido",
        ));
    }
    Ok(())
}

pub fn router(state: AppState) -> Router {
    Router::new()
        .route("/internal/v1/health", get(health))
        .route("/internal/v1/brcode", post(build_brcode_handler))
        .route(
            "/internal/v1/brcode/validate",
            post(validate_brcode_handler),
        )
        .route("/internal/v1/payments", post(create_payment))
        .route("/internal/v1/payments/{id}", get(get_payment))
        .route("/internal/v1/payments/{id}/confirm", post(confirm_payment))
        .route("/internal/v1/payments/{id}/cancel", post(cancel_payment))
        .route("/internal/v1/payments/{id}/refund", post(refund_payment))
        .route("/internal/v1/webhooks/pix", post(pix_webhook))
        .with_state(state)
}

async fn health() -> Json<Value> {
    Json(json!({
        "status": "ok",
        "service": "gasflow-pay-core",
        "version": env!("CARGO_PKG_VERSION"),
        "contract": "internal/v1",
    }))
}

#[derive(Debug, Deserialize)]
struct BuildBrcodeRequest {
    amount_cents: i64,
    key: String,
    key_type: String,
    #[serde(default)]
    merchant_name: Option<String>,
    #[serde(default)]
    merchant_city: Option<String>,
    #[serde(default)]
    description: String,
    #[serde(default)]
    txid: Option<String>,
}

#[derive(Debug, Serialize)]
struct BuildBrcodeResponse {
    br_code: String,
    amount_cents: i64,
    txid: String,
    key_type: String,
    merchant_name: String,
    merchant_city: String,
}

async fn build_brcode_handler(
    State(state): State<AppState>,
    headers: HeaderMap,
    Json(req): Json<BuildBrcodeRequest>,
) -> Result<Json<BuildBrcodeResponse>, ApiError> {
    require_token(&headers, &state)?;
    let name = req.merchant_name.unwrap_or_else(|| "GasFlow".to_string());
    let city = req.merchant_city.unwrap_or_else(|| "SAO PAULO".to_string());
    let txid_raw = req.txid.as_deref().unwrap_or("***");
    let br_code = build_br_code(
        &req.key,
        &req.key_type,
        &name,
        &city,
        Some(req.amount_cents),
        &req.description,
        Some(txid_raw),
    )
    .map_err(|e| ApiError::bad_request(e.to_string()))?;
    let txid = if txid_raw == "***" {
        "***".to_string()
    } else {
        let s = sanitize_txid(txid_raw);
        if s.is_empty() {
            "***".to_string()
        } else {
            s
        }
    };
    Ok(Json(BuildBrcodeResponse {
        br_code,
        amount_cents: req.amount_cents,
        txid,
        key_type: req.key_type.to_ascii_uppercase(),
        merchant_name: name,
        merchant_city: city,
    }))
}

#[derive(Debug, Deserialize)]
struct ValidateBrcodeRequest {
    payload: String,
}

async fn validate_brcode_handler(
    State(state): State<AppState>,
    headers: HeaderMap,
    Json(req): Json<ValidateBrcodeRequest>,
) -> Result<Json<ParsedBrCode>, ApiError> {
    require_token(&headers, &state)?;
    validate_br_code(&req.payload)
        .map(Json)
        .map_err(|e| ApiError::bad_request(e.to_string()))
}

#[derive(Debug, Deserialize)]
struct CreatePaymentRequest {
    tenant_id: String,
    order_id: String,
    amount_cents: i64,
    method: String,
    #[serde(default)]
    pix_key: String,
    #[serde(default)]
    pix_txid: String,
    #[serde(default)]
    pix_br_code: String,
    #[serde(default)]
    provider: String,
    #[serde(default)]
    idempotency_key: String,
    #[serde(default)]
    merchant_name: Option<String>,
    #[serde(default)]
    merchant_city: Option<String>,
    #[serde(default)]
    description: String,
}

async fn create_payment(
    State(state): State<AppState>,
    headers: HeaderMap,
    Json(req): Json<CreatePaymentRequest>,
) -> Result<Json<Value>, ApiError> {
    require_token(&headers, &state)?;
    if req.amount_cents <= 0 {
        return Err(ApiError::bad_request("amount_cents deve ser > 0"));
    }
    let mut idem = state
        .inner
        .idempotency
        .lock()
        .map_err(|_| ApiError::internal("lock poisoned"))?;
    if !req.idempotency_key.is_empty() {
        if let Some(existing_id) = idem.get(&req.idempotency_key) {
            let payments = state
                .inner
                .payments
                .lock()
                .map_err(|_| ApiError::internal("lock poisoned"))?;
            if let Some(payment) = payments.get(existing_id) {
                return Ok(Json(json!({ "payment": payment, "duplicate": true })));
            }
        }
    }

    let method = req.method.to_ascii_uppercase();
    let is_pix = method == "PIX" || method == "PIX_DYNAMIC";
    let mut pix_txid = req.pix_txid.clone();
    let mut pix_br_code = req.pix_br_code.clone();
    let mut pix_key = req.pix_key.trim().to_string();
    if is_pix {
        if pix_txid.is_empty() {
            let derived = sanitize_txid(&format!("GAS{}", req.order_id));
            pix_txid = if derived.is_empty() {
                "***".to_string()
            } else {
                derived
            };
        }
        if pix_br_code.is_empty() {
            if pix_key.is_empty() {
                return Err(ApiError::bad_request("PIX exige pix_key ou pix_br_code"));
            }
            let key_type = infer_key_type(&pix_key);
            validate_pix_key(&pix_key, key_type)
                .map_err(|e| ApiError::bad_request(e.to_string()))?;
            let name = req
                .merchant_name
                .clone()
                .unwrap_or_else(|| "GasFlow".to_string());
            let city = req
                .merchant_city
                .clone()
                .unwrap_or_else(|| "SAO PAULO".to_string());
            pix_br_code = build_br_code(
                &pix_key,
                key_type,
                &name,
                &city,
                Some(req.amount_cents),
                &req.description,
                Some(&pix_txid),
            )
            .map_err(|e| ApiError::bad_request(e.to_string()))?;
            let parsed =
                validate_br_code(&pix_br_code).map_err(|e| ApiError::bad_request(e.to_string()))?;
            pix_key = parsed.pix_key;
        } else {
            let parsed =
                validate_br_code(&pix_br_code).map_err(|e| ApiError::bad_request(e.to_string()))?;
            if pix_key.is_empty() {
                pix_key = parsed.pix_key;
            }
        }
    }

    let now = now_unix();
    let id = state.next_payment_id();
    let mut payment = Payment::new(
        id.clone(),
        req.tenant_id,
        req.order_id,
        req.amount_cents,
        method,
        pix_key,
        pix_txid,
        pix_br_code,
        req.idempotency_key.clone(),
        now,
    )
    .map_err(ApiError::from)?;
    payment.provider = req.provider;
    state
        .inner
        .payments
        .lock()
        .map_err(|_| ApiError::internal("lock poisoned"))?
        .insert(id.clone(), payment.clone());
    if !req.idempotency_key.is_empty() {
        idem.insert(req.idempotency_key.clone(), id);
    }
    Ok(Json(json!({ "payment": payment, "duplicate": false })))
}

async fn get_payment(
    State(state): State<AppState>,
    headers: HeaderMap,
    Path(id): Path<String>,
) -> Result<Json<Value>, ApiError> {
    require_token(&headers, &state)?;
    let payments = state
        .inner
        .payments
        .lock()
        .map_err(|_| ApiError::internal("lock poisoned"))?;
    let payment = payments
        .get(&id)
        .ok_or_else(|| ApiError::not_found("pagamento não encontrado"))?;
    Ok(Json(json!({ "payment": payment })))
}

#[derive(Debug, Deserialize, Default)]
struct ConfirmRequest {
    #[serde(default)]
    confirmed_by: String,
    #[serde(default)]
    notes: String,
}

async fn confirm_payment(
    State(state): State<AppState>,
    headers: HeaderMap,
    Path(id): Path<String>,
    Json(req): Json<ConfirmRequest>,
) -> Result<Json<Value>, ApiError> {
    require_token(&headers, &state)?;
    let mut payments = state
        .inner
        .payments
        .lock()
        .map_err(|_| ApiError::internal("lock poisoned"))?;
    let payment = payments
        .get_mut(&id)
        .ok_or_else(|| ApiError::not_found("pagamento não encontrado"))?;
    payment.confirm(&req.confirmed_by, &req.notes, now_unix())?;
    Ok(Json(json!({ "payment": payment })))
}

async fn cancel_payment(
    State(state): State<AppState>,
    headers: HeaderMap,
    Path(id): Path<String>,
) -> Result<Json<Value>, ApiError> {
    require_token(&headers, &state)?;
    let mut payments = state
        .inner
        .payments
        .lock()
        .map_err(|_| ApiError::internal("lock poisoned"))?;
    let payment = payments
        .get_mut(&id)
        .ok_or_else(|| ApiError::not_found("pagamento não encontrado"))?;
    payment.cancel(now_unix())?;
    Ok(Json(json!({ "payment": payment })))
}

#[derive(Debug, Deserialize, Default)]
struct RefundRequest {
    #[serde(default)]
    reason: String,
    #[serde(default)]
    provider_confirmed: bool,
}

async fn refund_payment(
    State(state): State<AppState>,
    headers: HeaderMap,
    Path(id): Path<String>,
    Json(req): Json<RefundRequest>,
) -> Result<Json<Value>, ApiError> {
    require_token(&headers, &state)?;
    let mut payments = state
        .inner
        .payments
        .lock()
        .map_err(|_| ApiError::internal("lock poisoned"))?;
    let payment = payments
        .get_mut(&id)
        .ok_or_else(|| ApiError::not_found("pagamento não encontrado"))?;
    payment.refund(&req.reason, req.provider_confirmed, now_unix())?;
    Ok(Json(json!({ "payment": payment })))
}

async fn pix_webhook(
    State(state): State<AppState>,
    headers: HeaderMap,
    body: Bytes,
) -> Result<Json<Value>, ApiError> {
    let secret = &state.inner.webhook_secret;
    if secret.is_empty() {
        return Err(ApiError::new(
            StatusCode::SERVICE_UNAVAILABLE,
            "NOT_CONFIGURED",
            "webhook PIX não configurado",
        ));
    }
    if body.len() > MAX_WEBHOOK_BODY_BYTES {
        return Err(ApiError::new(
            StatusCode::PAYLOAD_TOO_LARGE,
            "PAYLOAD_TOO_LARGE",
            "corpo do webhook excede o limite",
        ));
    }
    let signature = headers
        .get("x-pix-signature")
        .and_then(|v| v.to_str().ok())
        .unwrap_or("");
    if !verify_signature(&body, signature, secret) {
        return Err(ApiError::new(
            StatusCode::UNAUTHORIZED,
            "INVALID_SIGNATURE",
            "assinatura inválida",
        ));
    }
    let event: PixWebhookEvent =
        serde_json::from_slice(&body).map_err(|_| ApiError::bad_request("JSON inválido"))?;
    let max_age = state.inner.webhook_max_age_secs.max(1);
    let amount_cents = validate_event(&event, now_unix(), max_age)
        .map_err(|e| ApiError::bad_request(e.to_string()))?;

    let mut payments = state
        .inner
        .payments
        .lock()
        .map_err(|_| ApiError::internal("lock poisoned"))?;

    {
        let mut events = state
            .inner
            .processed_events
            .lock()
            .map_err(|_| ApiError::internal("lock poisoned"))?;
        if events.contains(&event.event_id) {
            return Ok(Json(json!({
                "success": true,
                "duplicate": true,
                "txid": event.txid,
            })));
        }
        // Encontra pagamento por txid (campo dedicado ou BR Code).
        let payment_id = payments
            .values()
            .find(|p| {
                p.pix_txid == event.txid
                    || (!p.pix_br_code.is_empty() && p.pix_br_code.contains(&event.txid))
            })
            .map(|p| p.id.clone());
        let Some(payment_id) = payment_id else {
            events.insert(event.event_id.clone());
            return Ok(Json(json!({
                "success": false,
                "reason": "NOT_FOUND",
                "txid": event.txid,
            })));
        };
        let payment = payments
            .get_mut(&payment_id)
            .ok_or_else(|| ApiError::internal("pagamento inconsistente"))?;
        validate_against_payment(
            &event,
            amount_cents,
            &payment.tenant_id,
            payment.amount_cents,
            &payment.pix_key,
        )
        .map_err(|e| ApiError::bad_request(e.to_string()))?;

        let status = event.status.trim().to_ascii_uppercase();
        if status == "CONFIRMED" && payment.status == PaymentStatus::Pending {
            payment.confirm(
                "psp-webhook",
                &format!("Confirmado via webhook PIX (txid {})", event.txid),
                now_unix(),
            )?;
            events.insert(event.event_id.clone());
            return Ok(Json(json!({
                "success": true,
                "txid": event.txid,
                "payment_id": payment.id,
            })));
        }
        events.insert(event.event_id.clone());
        Ok(Json(json!({
            "success": false,
            "reason": format!("UNPROCESSED status={status}"),
            "txid": event.txid,
            "payment_id": payment.id,
        })))
    }
}

fn infer_key_type(key: &str) -> &'static str {
    let key = key.trim();
    if key.contains('@') {
        "EMAIL"
    } else if key.starts_with('+') {
        "PHONE"
    } else if key.contains('-') || key.len() == 32 {
        "RANDOM"
    } else if key.chars().all(|c| c.is_ascii_digit()) {
        match key.len() {
            11 => "CPF",
            14 => "CNPJ",
            10..=15 => "PHONE",
            _ => "OTHER",
        }
    } else {
        "OTHER"
    }
}

#[allow(dead_code)]
fn _parse_amount(raw: &str) -> Result<i64, ApiError> {
    parse_amount_cents(raw).map_err(|e| ApiError::bad_request(e.to_string()))
}

#[allow(dead_code)]
fn _internal_only_note() -> &'static str {
    "Este serviço escuta em bind interno; não expor via proxy público."
}
