use axum::body::Body;
use axum::http::{Method, Request, StatusCode};
use gasflow_pay_core::brcode::{build_br_code, parse_amount_cents, validate_br_code};
use gasflow_pay_core::webhook::compute_signature;
use gasflow_pay_core::{router, AppState};
use http_body_util::BodyExt;
use serde_json::{json, Value};
use std::time::{SystemTime, UNIX_EPOCH};
use tower::ServiceExt;

fn now_unix() -> i64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap()
        .as_secs() as i64
}

fn test_state() -> AppState {
    AppState::new("tok-servico".into(), "segredo-webhook".into(), 300)
}

async fn call(
    app: &axum::Router,
    method: Method,
    uri: &str,
    token: Option<&str>,
    headers: &[(&str, &str)],
    body: Option<Value>,
) -> (StatusCode, Value) {
    let mut builder = Request::builder().method(method).uri(uri);
    if let Some(t) = token {
        builder = builder.header("x-internal-token", t);
    }
    for (k, v) in headers {
        builder = builder.header(*k, *v);
    }
    let req = match body {
        Some(v) => builder
            .header("content-type", "application/json")
            .body(Body::from(v.to_string()))
            .unwrap(),
        None => builder.body(Body::empty()).unwrap(),
    };
    let resp = app.clone().oneshot(req).await.unwrap();
    let status = resp.status();
    let bytes = resp.into_body().collect().await.unwrap().to_bytes();
    let parsed = if bytes.is_empty() {
        json!(null)
    } else {
        serde_json::from_slice(&bytes)
            .unwrap_or_else(|_| json!({"raw": String::from_utf8_lossy(&bytes)}))
    };
    (status, parsed)
}

#[test]
fn brcode_vectors_valid_match_python_reference() {
    let raw = include_str!("../contracts/pix-brcode-vectors.json");
    let vectors: Value = serde_json::from_str(raw).unwrap();
    let valid = vectors["valid"].as_array().unwrap();
    assert!(!valid.is_empty());
    for v in valid {
        let key = v["key"].as_str().unwrap();
        let key_type = v["key_type"].as_str().unwrap();
        let name = v["merchant_name"].as_str().unwrap();
        let city = v["merchant_city"].as_str().unwrap();
        let amount_cents = v["amount_cents"].as_i64();
        let txid = v["txid"].as_str().unwrap();
        let description = v["description"].as_str().unwrap();
        let expected = v["payload"].as_str().unwrap();
        let built = build_br_code(
            key,
            key_type,
            name,
            city,
            amount_cents,
            description,
            Some(txid),
        )
        .unwrap();
        assert_eq!(built, expected, "payload divergente para {key}");
        let parsed = validate_br_code(expected).unwrap();
        assert_eq!(parsed.pix_key, key);
        assert_eq!(parsed.amount_cents, amount_cents);
        if txid == "***" {
            assert_eq!(parsed.txid, "***");
        }
        assert_eq!(parsed.currency, "986");
        assert_eq!(parsed.country, "BR");
    }
}

#[test]
fn brcode_vectors_invalid_are_rejected() {
    let raw = include_str!("../contracts/pix-brcode-vectors.json");
    let vectors: Value = serde_json::from_str(raw).unwrap();
    for v in vectors["invalid"].as_array().unwrap() {
        let name = v["name"].as_str().unwrap();
        let payload = v["payload"].as_str().unwrap();
        assert!(
            validate_br_code(payload).is_err(),
            "payload inválido aceito: {name}"
        );
    }
}

#[test]
fn amount_parsing_is_exact_and_rejects_weird_formats() {
    assert_eq!(parse_amount_cents("150.00").unwrap(), 15000);
    assert_eq!(parse_amount_cents("150.5").unwrap(), 15050);
    assert_eq!(parse_amount_cents("150").unwrap(), 15000);
    for bad in ["150,00", "150.000", "abc", "", "-1.00", "015.00", "1.2.3"] {
        assert!(parse_amount_cents(bad).is_err(), "aceitou {bad}");
    }
}

#[tokio::test]
async fn api_requires_service_token_except_health() {
    let app = router(test_state());
    let (status, body) = call(&app, Method::GET, "/internal/v1/health", None, &[], None).await;
    assert_eq!(status, StatusCode::OK);
    assert_eq!(body["status"], "ok");

    let (status, _) = call(
        &app,
        Method::POST,
        "/internal/v1/brcode",
        None,
        &[],
        Some(json!({"amount_cents": 1000, "key": "loja@teste.com", "key_type": "EMAIL"})),
    )
    .await;
    assert_eq!(status, StatusCode::UNAUTHORIZED);
}

#[tokio::test]
async fn api_brcode_build_and_validate() {
    let app = router(test_state());
    let (status, body) = call(
        &app,
        Method::POST,
        "/internal/v1/brcode",
        Some("tok-servico"),
        &[],
        Some(json!({
            "amount_cents": 15050,
            "key": "loja@teste.com",
            "key_type": "EMAIL",
            "txid": "GASORD1",
            "merchant_name": "GasFlow",
            "merchant_city": "SAO PAULO"
        })),
    )
    .await;
    assert_eq!(status, StatusCode::OK, "{body}");
    let br_code = body["br_code"].as_str().unwrap().to_string();
    assert!(br_code.contains("5406150.50"));
    assert!(!br_code.contains("150,50"));

    let (status, parsed) = call(
        &app,
        Method::POST,
        "/internal/v1/brcode/validate",
        Some("tok-servico"),
        &[],
        Some(json!({"payload": br_code})),
    )
    .await;
    assert_eq!(status, StatusCode::OK);
    assert_eq!(parsed["amount_cents"], 15050);
    assert_eq!(parsed["pix_key"], "loja@teste.com");

    let (status, _) = call(
        &app,
        Method::POST,
        "/internal/v1/brcode/validate",
        Some("tok-servico"),
        &[],
        Some(json!({"payload": br_code.replacen("150.50", "150,50", 1)})),
    )
    .await;
    assert_eq!(status, StatusCode::BAD_REQUEST);
}

async fn create_pix_payment(app: &axum::Router) -> Value {
    let (status, body) = call(
        app,
        Method::POST,
        "/internal/v1/payments",
        Some("tok-servico"),
        &[],
        Some(json!({
            "tenant_id": "t1",
            "order_id": "ORD-1",
            "amount_cents": 15000,
            "method": "PIX",
            "pix_key": "loja@teste.com",
            "pix_txid": "GASORD1",
            "idempotency_key": "idem-1",
            "merchant_name": "GasFlow",
            "merchant_city": "SAO PAULO"
        })),
    )
    .await;
    assert_eq!(status, StatusCode::OK, "{body}");
    body
}

#[tokio::test]
async fn api_payment_lifecycle_and_state_machine() {
    let app = router(test_state());
    let created = create_pix_payment(&app).await;
    assert_eq!(created["payment"]["status"], "PENDING");
    assert_eq!(created["duplicate"], false);
    let id = created["payment"]["id"].as_str().unwrap().to_string();
    let br_code = created["payment"]["pix_br_code"]
        .as_str()
        .unwrap()
        .to_string();
    assert!(br_code.contains("5406150.00"));

    // idempotência por chave
    let again = create_pix_payment(&app).await;
    assert_eq!(again["duplicate"], true);
    assert_eq!(again["payment"]["id"], id);

    // confirmar PENDING -> CONFIRMED
    let (status, body) = call(
        &app,
        Method::POST,
        &format!("/internal/v1/payments/{id}/confirm"),
        Some("tok-servico"),
        &[],
        Some(json!({"confirmed_by": "operador", "notes": "manual"})),
    )
    .await;
    assert_eq!(status, StatusCode::OK, "{body}");
    assert_eq!(body["payment"]["status"], "CONFIRMED");

    // cancelar CONFIRMED -> 409
    let (status, _) = call(
        &app,
        Method::POST,
        &format!("/internal/v1/payments/{id}/cancel"),
        Some("tok-servico"),
        &[],
        None,
    )
    .await;
    assert_eq!(status, StatusCode::CONFLICT);

    // estorno sem confirmação do provedor -> 409 e estado intacto
    let (status, _) = call(
        &app,
        Method::POST,
        &format!("/internal/v1/payments/{id}/refund"),
        Some("tok-servico"),
        &[],
        Some(json!({"reason": "teste", "provider_confirmed": false})),
    )
    .await;
    assert_eq!(status, StatusCode::CONFLICT);

    // estorno com confirmação do provedor -> 200 REFUNDED
    let (status, body) = call(
        &app,
        Method::POST,
        &format!("/internal/v1/payments/{id}/refund"),
        Some("tok-servico"),
        &[],
        Some(json!({"reason": "teste", "provider_confirmed": true})),
    )
    .await;
    assert_eq!(status, StatusCode::OK);
    assert_eq!(body["payment"]["status"], "REFUNDED");

    // refund de refunded -> 409 (estado terminal)
    let (status, _) = call(
        &app,
        Method::POST,
        &format!("/internal/v1/payments/{id}/refund"),
        Some("tok-servico"),
        &[],
        Some(json!({"reason": "again", "provider_confirmed": true})),
    )
    .await;
    assert_eq!(status, StatusCode::CONFLICT);
}

fn signed(event: Value) -> (String, String, String) {
    let body = event.to_string();
    let sig = compute_signature(body.as_bytes(), "segredo-webhook");
    (body, "x-pix-signature".into(), sig)
}

async fn post_webhook(app: &axum::Router, body: &str, sig: &str) -> (StatusCode, Value) {
    let req = Request::builder()
        .method(Method::POST)
        .uri("/internal/v1/webhooks/pix")
        .header("content-type", "application/json")
        .header("x-pix-signature", sig)
        .body(Body::from(body.to_string()))
        .unwrap();
    let resp = app.clone().oneshot(req).await.unwrap();
    let status = resp.status();
    let bytes = resp.into_body().collect().await.unwrap().to_bytes();
    (
        status,
        serde_json::from_slice(&bytes).unwrap_or(json!(null)),
    )
}

fn webhook_event(event_id: &str, amount: &str, ts: i64) -> Value {
    json!({
        "event_id": event_id,
        "timestamp": ts,
        "txid": "GASORD1",
        "status": "CONFIRMED",
        "amount": amount,
        "currency": "BRL",
        "recipient_key": "loja@teste.com"
    })
}

#[tokio::test]
async fn api_webhook_hardening() {
    let app = router(test_state());
    let created = create_pix_payment(&app).await;
    let id = created["payment"]["id"].as_str().unwrap().to_string();

    // assinatura inválida -> 401
    let (body, _, _) = signed(webhook_event("evt-bad-sig", "150.00", now_unix()));
    let (status, _) = post_webhook(&app, &body, "deadbeef").await;
    assert_eq!(status, StatusCode::UNAUTHORIZED);

    // valor divergente -> 400 e continua PENDING
    let (body, _, sig) = signed(webhook_event("evt-amount", "149.99", now_unix()));
    let (status, _) = post_webhook(&app, &body, &sig).await;
    assert_eq!(status, StatusCode::BAD_REQUEST);
    let (_, p) = call(
        &app,
        Method::GET,
        &format!("/internal/v1/payments/{id}"),
        Some("tok-servico"),
        &[],
        None,
    )
    .await;
    assert_eq!(p["payment"]["status"], "PENDING");

    // timestamp expirado -> 400
    let (body, _, sig) = signed(webhook_event("evt-stale", "150.00", now_unix() - 10_000));
    let (status, _) = post_webhook(&app, &body, &sig).await;
    assert_eq!(status, StatusCode::BAD_REQUEST);

    // moeda divergente -> 400
    let mut ev = webhook_event("evt-usd", "150.00", now_unix());
    ev["currency"] = json!("USD");
    let (body, _, sig) = signed(ev);
    let (status, _) = post_webhook(&app, &body, &sig).await;
    assert_eq!(status, StatusCode::BAD_REQUEST);

    // recebedor divergente -> 400
    let mut ev = webhook_event("evt-recip", "150.00", now_unix());
    ev["recipient_key"] = json!("outra@chave.com");
    let (body, _, sig) = signed(ev);
    let (status, _) = post_webhook(&app, &body, &sig).await;
    assert_eq!(status, StatusCode::BAD_REQUEST);

    // válido -> confirma
    let (body, _, sig) = signed(webhook_event("evt-ok", "150.00", now_unix()));
    let (status, resp) = post_webhook(&app, &body, &sig).await;
    assert_eq!(status, StatusCode::OK, "{resp}");
    assert_eq!(resp["success"], true);
    let (_, p) = call(
        &app,
        Method::GET,
        &format!("/internal/v1/payments/{id}"),
        Some("tok-servico"),
        &[],
        None,
    )
    .await;
    assert_eq!(p["payment"]["status"], "CONFIRMED");

    // replay do mesmo event_id -> duplicate true
    let (status, resp) = post_webhook(&app, &body, &sig).await;
    assert_eq!(status, StatusCode::OK);
    assert_eq!(resp["duplicate"], true);
}

#[tokio::test]
async fn api_webhook_secret_missing_is_503_and_large_body_413() {
    let state = AppState::new("tok".into(), String::new(), 300);
    let app = router(state);
    let (status, _) = post_webhook(&app, "{}", "00").await;
    assert_eq!(status, StatusCode::SERVICE_UNAVAILABLE);

    let state = test_state();
    let app = router(state);
    let big = "x".repeat(64 * 1024 + 1);
    let req = Request::builder()
        .method(Method::POST)
        .uri("/internal/v1/webhooks/pix")
        .header("x-pix-signature", "00")
        .body(Body::from(big))
        .unwrap();
    let resp = app.clone().oneshot(req).await.unwrap();
    assert_eq!(resp.status(), StatusCode::PAYLOAD_TOO_LARGE);
}
