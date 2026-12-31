use crate::domain::Payment;
use std::collections::{HashMap, HashSet};
use std::sync::atomic::AtomicU64;
use std::sync::{Arc, Mutex};
use std::time::{SystemTime, UNIX_EPOCH};

pub fn now_unix() -> i64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_secs() as i64)
        .unwrap_or(0)
}

#[derive(Clone)]
pub struct AppState {
    pub inner: Arc<Inner>,
}

pub struct Inner {
    pub internal_token: String,
    pub webhook_secret: String,
    pub webhook_max_age_secs: i64,
    pub payments: Mutex<HashMap<String, Payment>>,
    pub idempotency: Mutex<HashMap<String, String>>,
    pub processed_events: Mutex<HashSet<String>>,
    pub next_id: AtomicU64,
}

impl AppState {
    pub fn new(internal_token: String, webhook_secret: String, webhook_max_age_secs: i64) -> Self {
        Self {
            inner: Arc::new(Inner {
                internal_token,
                webhook_secret,
                webhook_max_age_secs,
                payments: Mutex::new(HashMap::new()),
                idempotency: Mutex::new(HashMap::new()),
                processed_events: Mutex::new(HashSet::new()),
                next_id: AtomicU64::new(1),
            }),
        }
    }

    pub fn next_payment_id(&self) -> String {
        let n = self
            .inner
            .next_id
            .fetch_add(1, std::sync::atomic::Ordering::SeqCst);
        format!("pay-{n:08}")
    }
}
