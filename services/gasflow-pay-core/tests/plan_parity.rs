//! Testes de paridade Python/Rust para regras puras do plano de pagamento.
//! Vetores compartilhados: `contracts/payment-plan-vectors.json`.

use gasflow_pay_core::plan::{
    split_installments_cents, split_pix_allocation, validate_allocation_sum,
};
use serde_json::Value;

fn vectors() -> Value {
    let raw = include_str!("../contracts/payment-plan-vectors.json");
    serde_json::from_str(raw).unwrap()
}

#[test]
fn installments_match_shared_vectors() {
    let v = vectors();
    for case in v["installments"].as_array().unwrap() {
        let total = case["total_cents"].as_i64().unwrap();
        let n = case["installments"].as_u64().unwrap() as u32;
        let expected: Vec<i64> = case["parts"]
            .as_array()
            .unwrap()
            .iter()
            .map(|p| p.as_i64().unwrap())
            .collect();
        let got = split_installments_cents(total, n).unwrap();
        assert_eq!(
            got, expected,
            "parcelas divergentes para total={total} n={n}"
        );
    }
    for case in v["invalid_installments"].as_array().unwrap() {
        let total = case["total_cents"].as_i64().unwrap();
        let n = case["installments"].as_u64().unwrap() as u32;
        assert!(split_installments_cents(total, n).is_err());
    }
}

#[test]
fn allocations_match_shared_vectors() {
    let v = vectors();
    for case in v["allocations"].as_array().unwrap() {
        let total = case["total_due_cents"].as_i64().unwrap();
        let amounts: Vec<i64> = case["amounts"]
            .as_array()
            .unwrap()
            .iter()
            .map(|a| a.as_i64().unwrap())
            .collect();
        let expected_valid = case["valid"].as_bool().unwrap();
        assert_eq!(
            validate_allocation_sum(total, &amounts).is_ok(),
            expected_valid,
            "vetor de alocação divergente: total={total} amounts={amounts:?}"
        );
    }
}

#[test]
fn pix_split_matches_shared_vectors() {
    let v = vectors();
    for case in v["pix_splits"].as_array().unwrap() {
        let total = case["total_due_cents"].as_i64().unwrap();
        let pix = case["pix_cents"].as_i64().unwrap();
        let expected_ok = case["ok"].as_bool().unwrap();
        let result = split_pix_allocation(total, pix);
        assert_eq!(
            result.is_ok(),
            expected_ok,
            "vetor de split PIX divergente: total={total} pix={pix}"
        );
        if expected_ok {
            let (got_pix, got_rest) = result.unwrap();
            assert_eq!(got_pix, case["pix"].as_i64().unwrap());
            assert_eq!(got_rest, case["remainder"].as_i64().unwrap());
        }
    }
}
