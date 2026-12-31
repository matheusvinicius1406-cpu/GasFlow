//! Benchmark simples e reproduzível (sem dependências extras).
//! Uso: `cargo run --release --bin bench`
//! Mede: geração de BR Code, validação de BR Code e HMAC de webhook.

use gasflow_pay_core::brcode::{build_br_code, validate_br_code};
use gasflow_pay_core::webhook::compute_signature;
use std::hint::black_box;
use std::time::Instant;

fn bench<F: FnMut()>(name: &str, iterations: u32, mut f: F) {
    // aquecimento
    for _ in 0..(iterations / 10).max(1) {
        f();
    }
    let start = Instant::now();
    for _ in 0..iterations {
        f();
    }
    let elapsed = start.elapsed();
    let per_op_us = elapsed.as_secs_f64() * 1_000_000.0 / iterations as f64;
    let ops_per_sec = iterations as f64 / elapsed.as_secs_f64();
    println!("{name}: {per_op_us:.2} us/op | {ops_per_sec:.0} ops/s ({iterations} iterações)");
}

fn main() {
    let iterations: u32 = std::env::var("BENCH_ITERATIONS")
        .ok()
        .and_then(|v| v.parse().ok())
        .unwrap_or(50_000);
    let br_code = build_br_code(
        "loja@teste.com",
        "EMAIL",
        "GasFlow Distribuidora",
        "SAO PAULO",
        Some(15_050),
        "Pedido 123",
        Some("GASORD123"),
    )
    .expect("BR Code de referência deve ser válido");
    println!("BR Code de referência ({} bytes)", br_code.len());

    bench("build_br_code", iterations, || {
        black_box(
            build_br_code(
                "loja@teste.com",
                "EMAIL",
                "GasFlow Distribuidora",
                "SAO PAULO",
                Some(15_050),
                "Pedido 123",
                Some("GASORD123"),
            )
            .unwrap(),
        );
    });
    bench("validate_br_code", iterations, || {
        black_box(validate_br_code(black_box(&br_code)).unwrap());
    });
    let body = br#"{"event_id":"evt-bench","timestamp":1,"txid":"GAS1","status":"CONFIRMED","amount":"150.50","currency":"BRL","recipient_key":"loja@teste.com"}"#;
    bench("webhook_hmac", iterations, || {
        black_box(compute_signature(black_box(body), "segredo"));
    });
}
