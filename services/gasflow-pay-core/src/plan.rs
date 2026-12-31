//! Regras puras do plano de pagamento (paridade com Python `plan_pricing`).
//!
//! Valores em centavos inteiros (`i64`), sem float. Este módulo é somente
//! cálculo: não acessa banco, não confirma, não baixa e não altera estado.
//! O backend Python continua sendo a autoridade financeira enquanto o núcleo
//! Rust não estiver homologado para escrita.

use std::fmt;

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum PlanError {
    InvalidInstallments,
    InvalidAmount,
    PixMustBeGreaterThanZero,
    PixMustBeLessThanTotal,
    AllocationSumMismatch { expected: i64, got: i64 },
}

impl fmt::Display for PlanError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            PlanError::InvalidInstallments => write!(f, "número de parcelas inválido"),
            PlanError::InvalidAmount => write!(f, "valor deve ser maior que zero"),
            PlanError::PixMustBeGreaterThanZero => {
                write!(f, "valor de PIX deve ser maior que zero")
            }
            PlanError::PixMustBeLessThanTotal => {
                write!(f, "valor de PIX deve ser menor que o total")
            }
            PlanError::AllocationSumMismatch { expected, got } => write!(
                f,
                "soma das alocações ({got}) difere do total devido ({expected})"
            ),
        }
    }
}

impl std::error::Error for PlanError {}

/// Divide `total_cents` em `installments` parcelas iguais; o resto fica na 1ª.
pub fn split_installments_cents(
    total_cents: i64,
    installments: u32,
) -> Result<Vec<i64>, PlanError> {
    if installments == 0 {
        return Err(PlanError::InvalidInstallments);
    }
    if total_cents < 0 {
        return Err(PlanError::InvalidAmount);
    }
    let count = i64::from(installments);
    let base = total_cents / count;
    let remainder = total_cents - base * count;
    let mut parts = Vec::with_capacity(installments as usize);
    for index in 0..installments {
        parts.push(base + if index == 0 { remainder } else { 0 });
    }
    Ok(parts)
}

/// Invariante: soma das alocações == total devido; nenhuma alocação negativa.
pub fn validate_allocation_sum(total_due_cents: i64, allocations: &[i64]) -> Result<(), PlanError> {
    if total_due_cents <= 0 {
        return Err(PlanError::InvalidAmount);
    }
    if allocations.iter().any(|a| *a < 0) {
        return Err(PlanError::AllocationSumMismatch {
            expected: total_due_cents,
            got: -1,
        });
    }
    let got: i64 = allocations.iter().copied().sum();
    if got != total_due_cents {
        return Err(PlanError::AllocationSumMismatch {
            expected: total_due_cents,
            got,
        });
    }
    Ok(())
}

/// Divide total em (PIX, restante); PIX deve ser > 0 e < total.
pub fn split_pix_allocation(total_due_cents: i64, pix_cents: i64) -> Result<(i64, i64), PlanError> {
    if total_due_cents <= 0 {
        return Err(PlanError::InvalidAmount);
    }
    if pix_cents <= 0 {
        return Err(PlanError::PixMustBeGreaterThanZero);
    }
    if pix_cents >= total_due_cents {
        return Err(PlanError::PixMustBeLessThanTotal);
    }
    Ok((pix_cents, total_due_cents - pix_cents))
}
