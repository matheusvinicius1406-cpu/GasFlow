//! BR Code PIX (EMV® QR / BACEN): geração e validação estrita.
//!
//! Conformidade:
//! - Campo 54 usa PONTO decimal (ex.: `150.00`), nunca vírgula.
//! - TLV: ID (2 dígitos) + tamanho (2 dígitos) + valor; sem lixo/truncamento.
//! - Campos obrigatórios: 00, 26 (GUI `br.gov.bcb.pix` + chave), 52, 53=986,
//!   58=BR, 59 (1..25), 60 (1..15), 62/05 (TXID), 63 (CRC16).
//! - Limites de tamanho, ASCII imprimível, valor, moeda e TXID validados.
//! - CRC16-CCITT (polinômio 0x1021, init 0xFFFF) é necessário, mas não
//!   suficiente: a validação cobre a estrutura inteira.

use std::fmt;

pub const GUI_PIX: &str = "br.gov.bcb.pix";
pub const MAX_FIELD_LEN: usize = 99;
pub const MAX_AMOUNT_CENTS: i64 = 999_999_999_999; // R$ 9.999.999.999,99

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct BrCodeError(pub String);

impl fmt::Display for BrCodeError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "{}", self.0)
    }
}

impl std::error::Error for BrCodeError {}

fn err<T>(msg: impl Into<String>) -> Result<T, BrCodeError> {
    Err(BrCodeError(msg.into()))
}

/// Remove acentos comuns do português e caracteres não imprimíveis.
pub fn normalize_ascii(value: &str) -> String {
    let mut out = String::with_capacity(value.len());
    for ch in value.chars() {
        let mapped = match ch {
            'á' | 'à' | 'â' | 'ã' | 'ä' | 'Á' | 'À' | 'Â' | 'Ã' | 'Ä' => 'a',
            'é' | 'è' | 'ê' | 'ë' | 'É' | 'È' | 'Ê' | 'Ë' => 'e',
            'í' | 'ì' | 'î' | 'ï' | 'Í' | 'Ì' | 'Î' | 'Ï' => 'i',
            'ó' | 'ò' | 'ô' | 'õ' | 'ö' | 'Ó' | 'Ò' | 'Ô' | 'Õ' | 'Ö' => 'o',
            'ú' | 'ù' | 'û' | 'ü' | 'Ú' | 'Ù' | 'Û' | 'Ü' => 'u',
            'ç' | 'Ç' => 'c',
            'ñ' | 'Ñ' => 'n',
            'ý' | 'ÿ' | 'Ý' => 'y',
            c if c.is_ascii() && (c as u32) >= 0x20 && (c as u32) != 0x7F => c,
            _ => ' ',
        };
        out.push(mapped);
    }
    out.trim().to_string()
}

pub fn sanitize_txid(txid: &str) -> String {
    let clean: String = txid
        .chars()
        .filter(|c| c.is_ascii_alphanumeric())
        .map(|c| c.to_ascii_uppercase())
        .take(25)
        .collect();
    clean
}

fn normalize_txid(txid: Option<&str>) -> String {
    match txid {
        None => "***".to_string(),
        Some("***") => "***".to_string(),
        Some(t) => {
            let clean = sanitize_txid(t);
            if clean.is_empty() {
                "***".to_string()
            } else {
                clean
            }
        }
    }
}

/// CRC16-CCITT (0x1021, init 0xFFFF) sobre bytes ASCII.
pub fn crc16_ccitt(data: &str) -> u16 {
    let mut crc: u16 = 0xFFFF;
    for b in data.as_bytes() {
        crc ^= (*b as u16) << 8;
        for _ in 0..8 {
            crc = if crc & 0x8000 != 0 {
                (crc << 1) ^ 0x1021
            } else {
                crc << 1
            };
        }
    }
    crc
}

fn field(id: &str, value: &str) -> Result<String, BrCodeError> {
    if value.len() > MAX_FIELD_LEN {
        return err(format!("campo {id} excede {MAX_FIELD_LEN} caracteres"));
    }
    Ok(format!("{id}{:02}{value}", value.len()))
}

pub fn validate_pix_key(key: &str, key_type: &str) -> Result<(), BrCodeError> {
    let key = key.trim();
    if key.is_empty() {
        return err("chave PIX é obrigatória");
    }
    if key.len() > 77 {
        return err("chave PIX excede 77 caracteres");
    }
    if !key.chars().all(|c| (0x20..=0x7E).contains(&(c as u32))) {
        return err("chave PIX contém caracteres inválidos");
    }
    let kt = key_type.to_ascii_uppercase();
    let digits = |keep: fn(char) -> bool| -> String { key.chars().filter(|c| keep(*c)).collect() };
    match kt.as_str() {
        "CPF" => {
            let d = digits(|c| c.is_ascii_digit());
            if d.len() != 11 {
                return err("chave CPF deve ter 11 dígitos");
            }
            if !key
                .chars()
                .all(|c| c.is_ascii_digit() || matches!(c, '.' | '-' | ' '))
            {
                return err("chave CPF inválida");
            }
        }
        "CNPJ" => {
            let d = digits(|c| c.is_ascii_digit());
            if d.len() != 14 {
                return err("chave CNPJ deve ter 14 dígitos");
            }
            if !key
                .chars()
                .all(|c| c.is_ascii_digit() || matches!(c, '.' | '-' | '/' | ' '))
            {
                return err("chave CNPJ inválida");
            }
        }
        "EMAIL" => {
            let parts: Vec<&str> = key.split('@').collect();
            if parts.len() != 2 || parts[0].is_empty() || !parts[1].contains('.') {
                return err("chave EMAIL inválida");
            }
            if key.chars().any(|c| c.is_whitespace()) {
                return err("chave EMAIL inválida");
            }
        }
        "PHONE" => {
            let body = key.strip_prefix('+').unwrap_or(key);
            if !(10..=15).contains(&body.len()) || !body.chars().all(|c| c.is_ascii_digit()) {
                return err("chave PHONE deve conter apenas dígitos (10..15)");
            }
        }
        "RANDOM" | "EVP" => {
            let compact: String = key.chars().filter(|c| *c != '-').collect();
            if !(compact.len() == 32 && compact.chars().all(|c| c.is_ascii_hexdigit())) {
                return err("chave RANDOM inválida (UUID ou 32 hex)");
            }
        }
        "OTHER" => {}
        _ => return err(format!("tipo de chave PIX inválido: {key_type}")),
    }
    Ok(())
}

pub fn format_amount_cents(amount_cents: i64) -> Result<String, BrCodeError> {
    if amount_cents <= 0 {
        return err("valor do PIX deve ser maior que zero");
    }
    if amount_cents > MAX_AMOUNT_CENTS {
        return err("valor do PIX excede o limite permitido");
    }
    Ok(format!("{}.{:02}", amount_cents / 100, amount_cents % 100))
}

pub fn parse_amount_cents(raw: &str) -> Result<i64, BrCodeError> {
    let mut parts = raw.split('.');
    let int_part = parts.next().unwrap_or("");
    let frac_part = parts.next();
    if parts.next().is_some() {
        return err("valor deve ter no máximo um separador decimal");
    }
    if int_part.is_empty() || !int_part.chars().all(|c| c.is_ascii_digit()) {
        return err("valor inválido");
    }
    if int_part.len() > 1 && int_part.starts_with('0') {
        return err("valor inválido (zero à esquerda)");
    }
    let frac = match frac_part {
        None => "00".to_string(),
        Some(f) => {
            if f.is_empty() || f.len() > 2 || !f.chars().all(|c| c.is_ascii_digit()) {
                return err("valor deve ter até duas casas decimais");
            }
            if f.len() == 1 {
                format!("{f}0")
            } else {
                f.to_string()
            }
        }
    };
    let int_val: i64 = int_part
        .parse()
        .map_err(|_| BrCodeError("valor inválido".into()))?;
    let frac_val: i64 = frac
        .parse()
        .map_err(|_| BrCodeError("valor inválido".into()))?;
    let cents = int_val
        .checked_mul(100)
        .and_then(|v| v.checked_add(frac_val))
        .ok_or_else(|| BrCodeError("valor excede o limite".into()))?;
    if cents <= 0 {
        return err("valor do PIX deve ser maior que zero");
    }
    if cents > MAX_AMOUNT_CENTS {
        return err("valor do PIX excede o limite permitido");
    }
    Ok(cents)
}

pub fn build_br_code(
    key: &str,
    key_type: &str,
    merchant_name: &str,
    merchant_city: &str,
    amount_cents: Option<i64>,
    description: &str,
    txid: Option<&str>,
) -> Result<String, BrCodeError> {
    validate_pix_key(key, key_type)?;
    let mut account = field("00", GUI_PIX)? + &field("01", key.trim())?;
    if !description.is_empty() {
        let desc = normalize_ascii(description);
        if desc.len() > 72 {
            return err("descrição do PIX excede 72 caracteres");
        }
        account += &field("02", &desc)?;
    }
    if account.len() > MAX_FIELD_LEN {
        return err("Merchant Account Information excede 99 caracteres");
    }

    let mut payload = String::from("000201");
    payload += &field("26", &account)?;
    payload += &field("52", "0000")?;
    payload += &field("53", "986")?;
    if let Some(cents) = amount_cents {
        payload += &field("54", &format_amount_cents(cents)?)?;
    }
    let name: String = normalize_ascii(merchant_name).chars().take(25).collect();
    let city: String = normalize_ascii(merchant_city).chars().take(15).collect();
    if name.is_empty() {
        return err("Merchant Name é obrigatório");
    }
    if city.is_empty() {
        return err("Merchant City é obrigatório");
    }
    payload += &field("58", "BR")?;
    payload += &field("59", &name)?;
    payload += &field("60", &city)?;
    let txid_clean = normalize_txid(txid);
    payload += &field("62", &field("05", &txid_clean)?)?;
    payload += "6304";
    let crc = crc16_ccitt(&payload);
    let result = format!("{payload}{crc:04X}");
    validate_br_code(&result)?;
    Ok(result)
}

/// Parse TLV estrito. Retorna pares (id, valor) na ordem original.
pub fn parse_tlv(payload: &str) -> Result<Vec<(String, String)>, BrCodeError> {
    if payload.is_empty() {
        return err("payload BR Code vazio");
    }
    if !payload.chars().all(|c| (0x20..=0x7E).contains(&(c as u32))) {
        return err("payload BR Code contém caracteres não ASCII ou de controle");
    }
    let bytes = payload.as_bytes();
    let mut fields = Vec::new();
    let mut idx = 0usize;
    while idx < bytes.len() {
        if idx + 4 > bytes.len() {
            return err("TLV truncado (cabeçalho incompleto)");
        }
        let id = &payload[idx..idx + 2];
        let len_raw = &payload[idx + 2..idx + 4];
        if !id.chars().all(|c| c.is_ascii_digit()) || !len_raw.chars().all(|c| c.is_ascii_digit()) {
            return err(format!("TLV inválido na posição {idx}"));
        }
        let len: usize = len_raw
            .parse()
            .map_err(|_| BrCodeError("tamanho TLV inválido".into()))?;
        let start = idx + 4;
        let end = start
            .checked_add(len)
            .filter(|e| *e <= bytes.len())
            .ok_or_else(|| BrCodeError(format!("campo {id} excede o tamanho do payload")))?;
        fields.push((id.to_string(), payload[start..end].to_string()));
        idx = end;
    }
    Ok(fields)
}

#[derive(Debug, Clone, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
pub struct ParsedBrCode {
    pub amount_cents: Option<i64>,
    pub currency: String,
    pub country: String,
    pub pix_key: String,
    pub key_type_hint: String,
    pub merchant_name: String,
    pub merchant_city: String,
    pub description: String,
    pub txid: String,
}

fn is_valid_txid(txid: &str) -> bool {
    txid == "***"
        || ((1..=25).contains(&txid.len()) && txid.chars().all(|c| c.is_ascii_alphanumeric()))
}

pub fn validate_br_code(payload: &str) -> Result<ParsedBrCode, BrCodeError> {
    let fields = parse_tlv(payload)?;
    let mut map: std::collections::BTreeMap<String, String> = std::collections::BTreeMap::new();
    for (id, value) in fields {
        if map.insert(id.clone(), value).is_some() {
            return err(format!("campo TLV duplicado: {id}"));
        }
    }
    let get = |id: &str| -> Result<&str, BrCodeError> {
        map.get(id)
            .map(|s| s.as_str())
            .ok_or_else(|| BrCodeError(format!("campo obrigatório ausente: {id}")))
    };

    if get("00")? != "01" {
        return err("Payload Format Indicator deve ser 01");
    }
    let mcc = get("52")?;
    if mcc.len() != 4 || !mcc.chars().all(|c| c.is_ascii_digit()) {
        return err("Merchant Category Code inválido");
    }
    if get("53")? != "986" {
        return err("Moeda deve ser 986 (BRL)");
    }
    if get("58")? != "BR" {
        return err("País deve ser BR");
    }
    let name = get("59")?;
    if name.is_empty() || name.len() > 25 {
        return err("Merchant Name deve ter 1..25 caracteres");
    }
    let city = get("60")?;
    if city.is_empty() || city.len() > 15 {
        return err("Merchant City deve ter 1..15 caracteres");
    }

    let amount_cents = match map.get("54") {
        None => None,
        Some(raw) => {
            if !raw.contains('.') {
                return err("campo 54 deve usar ponto decimal e duas casas (ex.: 150.00)");
            }
            let cents = parse_amount_cents(raw).map_err(|_| {
                BrCodeError("campo 54 deve usar ponto decimal e duas casas (ex.: 150.00)".into())
            })?;
            Some(cents)
        }
    };

    let merchant_fields = parse_tlv(get("26")?)?;
    let mut merchant: std::collections::BTreeMap<String, String> =
        std::collections::BTreeMap::new();
    for (id, value) in merchant_fields {
        if merchant.insert(id.clone(), value).is_some() {
            return err("subcampo duplicado no campo 26");
        }
    }
    if merchant.get("00").map(|s| s.as_str()) != Some(GUI_PIX) {
        return err("GUI PIX deve ser br.gov.bcb.pix");
    }
    let pix_key = merchant.get("01").cloned().unwrap_or_default();
    if pix_key.is_empty() {
        return err("chave PIX ausente no campo 26/01");
    }
    if pix_key.len() > 77 {
        return err("chave PIX excede 77 caracteres");
    }
    let description = merchant.get("02").cloned().unwrap_or_default();
    if description.len() > 72 {
        return err("informação adicional do PIX excede 72 caracteres");
    }

    let additional_raw = get("62")?;
    let mut additional: std::collections::BTreeMap<String, String> =
        std::collections::BTreeMap::new();
    for (id, value) in parse_tlv(additional_raw)? {
        if additional.insert(id.clone(), value).is_some() {
            return err("subcampo duplicado no campo 62");
        }
    }
    let txid = additional
        .get("05")
        .cloned()
        .ok_or_else(|| BrCodeError("TXID ausente no campo 62/05".into()))?;
    if !is_valid_txid(&txid) {
        return err("TXID deve ser alfanumérico (1..25) ou ***");
    }

    let crc_raw = get("63")?;
    if crc_raw.len() != 4 || !crc_raw.chars().all(|c| c.is_ascii_hexdigit()) {
        return err("CRC deve ter 4 dígitos hexadecimais");
    }
    if payload.len() < 4 || !payload.ends_with(crc_raw) {
        return err("CRC deve ser o último campo do payload");
    }
    let body = &payload[..payload.len() - 4];
    let expected = crc16_ccitt(body);
    let actual =
        u16::from_str_radix(crc_raw, 16).map_err(|_| BrCodeError("CRC inválido".into()))?;
    if expected != actual {
        return err("CRC16 inválido");
    }

    let key_type_hint = if pix_key.contains('@') {
        "EMAIL"
    } else if pix_key.starts_with('+') || pix_key.chars().all(|c| c.is_ascii_digit()) {
        "PHONE"
    } else if pix_key.contains('-') || pix_key.len() == 32 {
        "RANDOM"
    } else {
        "OTHER"
    };

    Ok(ParsedBrCode {
        amount_cents,
        currency: "986".to_string(),
        country: "BR".to_string(),
        pix_key,
        key_type_hint: key_type_hint.to_string(),
        merchant_name: name.to_string(),
        merchant_city: city.to_string(),
        description,
        txid,
    })
}
