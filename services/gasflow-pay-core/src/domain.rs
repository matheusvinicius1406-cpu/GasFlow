//! Domínio do núcleo de pagamentos: estados, transições e erros.
//!
//! Valores monetários são SEMPRE inteiros em centavos (i64): sem float.
//! Nenhuma transição ignora a máquina de estados. Estorno só existe com
//! confirmação explícita do provedor (`provider_confirmed = true`).

use serde::{Deserialize, Serialize};
use std::fmt;

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "SCREAMING_SNAKE_CASE")]
pub enum PaymentStatus {
    Pending,
    Confirmed,
    Cancelled,
    Refunded,
    Expired,
    Failed,
}

impl PaymentStatus {
    pub fn as_str(&self) -> &'static str {
        match self {
            PaymentStatus::Pending => "PENDING",
            PaymentStatus::Confirmed => "CONFIRMED",
            PaymentStatus::Cancelled => "CANCELLED",
            PaymentStatus::Refunded => "REFUNDED",
            PaymentStatus::Expired => "EXPIRED",
            PaymentStatus::Failed => "FAILED",
        }
    }

    /// Transições permitidas pela máquina de estados.
    pub fn can_transition_to(&self, target: PaymentStatus) -> bool {
        use PaymentStatus::*;
        matches!(
            (self, target),
            (Pending, Confirmed)
                | (Pending, Cancelled)
                | (Pending, Expired)
                | (Pending, Failed)
                | (Confirmed, Refunded)
        )
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum DomainError {
    InvalidTransition {
        from: PaymentStatus,
        to: PaymentStatus,
    },
    RefundRequiresProviderConfirmation,
    InvalidAmount,
    EmptyField(&'static str),
}

impl fmt::Display for DomainError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            DomainError::InvalidTransition { from, to } => {
                write!(
                    f,
                    "transição inválida: {} -> {}",
                    from.as_str(),
                    target_str(*to)
                )
            }
            DomainError::RefundRequiresProviderConfirmation => {
                write!(f, "estorno exige confirmação do provedor/PSP")
            }
            DomainError::InvalidAmount => write!(f, "valor deve ser maior que zero"),
            DomainError::EmptyField(field) => write!(f, "campo obrigatório vazio: {field}"),
        }
    }
}

fn target_str(s: PaymentStatus) -> &'static str {
    s.as_str()
}

impl std::error::Error for DomainError {}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Payment {
    pub id: String,
    pub tenant_id: String,
    pub order_id: String,
    /// Valor devido em centavos (autoridade: backend).
    pub amount_cents: i64,
    pub method: String,
    pub status: PaymentStatus,
    pub pix_key: String,
    pub pix_txid: String,
    pub pix_br_code: String,
    pub provider: String,
    pub provider_status: String,
    pub confirmed_by: String,
    pub confirmation_notes: String,
    pub refund_reason: String,
    pub idempotency_key: String,
    pub created_at_unix: i64,
    pub updated_at_unix: i64,
}

impl Payment {
    #[allow(clippy::too_many_arguments)]
    pub fn new(
        id: String,
        tenant_id: String,
        order_id: String,
        amount_cents: i64,
        method: String,
        pix_key: String,
        pix_txid: String,
        pix_br_code: String,
        idempotency_key: String,
        now_unix: i64,
    ) -> Result<Self, DomainError> {
        if amount_cents <= 0 {
            return Err(DomainError::InvalidAmount);
        }
        if tenant_id.trim().is_empty() {
            return Err(DomainError::EmptyField("tenant_id"));
        }
        if order_id.trim().is_empty() {
            return Err(DomainError::EmptyField("order_id"));
        }
        Ok(Self {
            id,
            tenant_id,
            order_id,
            amount_cents,
            method,
            status: PaymentStatus::Pending,
            pix_key,
            pix_txid,
            pix_br_code,
            provider: String::new(),
            provider_status: String::from("PENDING"),
            confirmed_by: String::new(),
            confirmation_notes: String::new(),
            refund_reason: String::new(),
            idempotency_key,
            created_at_unix: now_unix,
            updated_at_unix: now_unix,
        })
    }

    pub fn confirm(&mut self, by: &str, notes: &str, now_unix: i64) -> Result<(), DomainError> {
        if !self.status.can_transition_to(PaymentStatus::Confirmed) {
            return Err(DomainError::InvalidTransition {
                from: self.status,
                to: PaymentStatus::Confirmed,
            });
        }
        self.status = PaymentStatus::Confirmed;
        self.provider_status = "CONFIRMED".to_string();
        self.confirmed_by = by.to_string();
        self.confirmation_notes = notes.to_string();
        self.updated_at_unix = now_unix;
        Ok(())
    }

    pub fn cancel(&mut self, now_unix: i64) -> Result<(), DomainError> {
        if !self.status.can_transition_to(PaymentStatus::Cancelled) {
            return Err(DomainError::InvalidTransition {
                from: self.status,
                to: PaymentStatus::Cancelled,
            });
        }
        self.status = PaymentStatus::Cancelled;
        self.updated_at_unix = now_unix;
        Ok(())
    }

    /// Estorno local de pagamento confirmado. O chamador precisa comprovar
    /// confirmação do provedor. Sem isso, a transição é recusada.
    pub fn refund(
        &mut self,
        reason: &str,
        provider_confirmed: bool,
        now_unix: i64,
    ) -> Result<(), DomainError> {
        if !provider_confirmed {
            return Err(DomainError::RefundRequiresProviderConfirmation);
        }
        if !self.status.can_transition_to(PaymentStatus::Refunded) {
            return Err(DomainError::InvalidTransition {
                from: self.status,
                to: PaymentStatus::Refunded,
            });
        }
        self.status = PaymentStatus::Refunded;
        self.provider_status = "REFUNDED".to_string();
        self.refund_reason = reason.to_string();
        self.updated_at_unix = now_unix;
        Ok(())
    }
}
