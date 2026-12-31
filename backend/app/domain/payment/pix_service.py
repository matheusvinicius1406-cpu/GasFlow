"""
PIX Service — geração e validação de BR Code (copia-e-cola) e QR Code.

Implementa o payload EMV® QR Code / BR Code do PIX (BACEN) de forma
determinística, sem depender de biblioteca externa não verificada:

    Payload Format Indicator       00 "01"
    Merchant Account Information   26 [ GUI(00)="br.gov.bcb.pix" + Key(01) ]
    Merchant Category Code         52 "0000"
    Transaction Currency           53 "986" (BRL)
    Transaction Amount             54 "150.00" (somente quando informado)
    Country Code                   58 "BR"
    Merchant Name                  59 (máx 25)
    Merchant City                  60 (máx 15)
    Additional Data Field          62 [ TXID(05) máx 25 alfanumérico ]
    CRC16-CCITT                    63 (4 hex, polinômio 0x1021, init 0xFFFF)

Notas de conformidade (corrigidas na auditoria PIX):
- O campo 54 usa PONTO como separador decimal (notação EMV/BR Code). A versão
  anterior emitia vírgula, que é rejeitada por leitores reais do PIX.
- A validação não se limita ao CRC: TLV, campos obrigatórios, moeda, país,
  limites de tamanho, caracteres ASCII imprimíveis, formato do valor e TXID
  são verificados por ``validate_br_code``/``parse_br_code``.

O BR Code gerado é o "copia e cola" exibido ao cliente; o QR Code é a
representação visual do mesmo payload.
"""

import base64
import re
import unicodedata
from decimal import Decimal, InvalidOperation
from io import BytesIO
from typing import Dict, List, Optional, Tuple

import qrcode

from app.domain.money import money, money_to_json_number

_MAX_FIELD_VALUE = 99
_GUI_BRCODE = "br.gov.bcb.pix"
_AMOUNT_RE = re.compile(r"^(?:0|[1-9]\d{0,9})\.\d{2}$")
_TXID_RE = re.compile(r"^[A-Za-z0-9]{1,25}$")


def _normalize(value: str) -> str:
    """Remove acentos e mantém apenas caracteres ASCII imprimíveis."""
    value = unicodedata.normalize("NFKD", value or "")
    value = "".join(c for c in value if not unicodedata.combining(c))
    return re.sub(r"[^\x20-\x7E]", " ", value).strip()


def _sanitize_txid(txid: str) -> str:
    """TXID: máx 25 caracteres alfanuméricos maiúsculos."""
    clean = re.sub(r"[^A-Za-z0-9]", "", txid or "").upper()
    return clean[:25]


def _crc16_ccitt(data: str) -> int:
    """CRC16-CCITT (polinômio 0x1021, init 0xFFFF) sobre bytes ASCII."""
    crc = 0xFFFF
    for char in data.encode("ascii", errors="replace"):
        crc ^= char << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) if crc & 0x8000 else (crc << 1)
            crc &= 0xFFFF
    return crc


def _field(field_id: str, value: str) -> str:
    """Campo EMV: ID (2) + tamanho (2) + valor."""
    if len(value) > _MAX_FIELD_VALUE:
        raise ValueError(f"Campo {field_id} excede {_MAX_FIELD_VALUE} caracteres")
    return f"{field_id}{len(value):02d}{value}"


def parse_tlv(payload: str) -> List[Tuple[str, str]]:
    """Faz parse estrito de uma sequência TLV (ID 2 + tamanho 2 + valor)."""
    if not isinstance(payload, str) or not payload:
        raise ValueError("Payload BR Code vazio")
    try:
        payload.encode("ascii")
    except UnicodeEncodeError as exc:
        raise ValueError("Payload BR Code contém caracteres não ASCII") from exc
    if any(ord(c) < 0x20 or ord(c) == 0x7F for c in payload):
        raise ValueError("Payload BR Code contém caracteres de controle")

    fields: List[Tuple[str, str]] = []
    idx = 0
    total = len(payload)
    while idx < total:
        if idx + 4 > total:
            raise ValueError("TLV truncado (cabeçalho incompleto)")
        field_id = payload[idx : idx + 2]
        length_raw = payload[idx + 2 : idx + 4]
        if not field_id.isdigit() or not length_raw.isdigit():
            raise ValueError(f"TLV inválido na posição {idx}")
        length = int(length_raw)
        start = idx + 4
        end = start + length
        if end > total:
            raise ValueError(f"Campo {field_id} excede o tamanho do payload")
        fields.append((field_id, payload[start:end]))
        idx = end
    return fields


def parse_br_code(payload: str) -> Dict[str, object]:  # noqa: C901
    """Decodifica e valida um BR Code, devolvendo os campos relevantes."""
    fields = parse_tlv(payload)
    seen: Dict[str, str] = {}
    order: List[str] = []
    for field_id, value in fields:
        if field_id in seen:
            raise ValueError(f"Campo TLV duplicado: {field_id}")
        seen[field_id] = value
        order.append(field_id)

    def require(field_id: str) -> str:
        if field_id not in seen:
            raise ValueError(f"Campo obrigatório ausente: {field_id}")
        return seen[field_id]

    if require("00") != "01":
        raise ValueError("Payload Format Indicator deve ser 01")
    if seen.get("52") is None or not re.fullmatch(r"\d{4}", seen["52"]):
        raise ValueError("Merchant Category Code inválido")
    if require("53") != "986":
        raise ValueError("Moeda deve ser 986 (BRL)")
    if require("58") != "BR":
        raise ValueError("País deve ser BR")
    name = require("59")
    if not name or len(name) > 25:
        raise ValueError("Merchant Name deve ter 1..25 caracteres")
    city = require("60")
    if not city or len(city) > 15:
        raise ValueError("Merchant City deve ter 1..15 caracteres")

    amount: Optional[Decimal] = None
    if "54" in seen:
        raw_amount = seen["54"]
        if not _AMOUNT_RE.fullmatch(raw_amount):
            raise ValueError("Campo 54 deve usar ponto decimal e duas casas (ex.: 150.00)")
        try:
            amount = Decimal(raw_amount)
        except InvalidOperation as exc:
            raise ValueError("Campo 54 inválido") from exc
        if amount <= 0:
            raise ValueError("Valor do PIX deve ser maior que zero")

    merchant = parse_tlv(require("26"))
    merchant_map = {fid: val for fid, val in merchant}
    if len(merchant_map) != len(merchant):
        raise ValueError("Subcampo duplicado no campo 26")
    if merchant_map.get("00") != _GUI_BRCODE:
        raise ValueError("GUI PIX deve ser br.gov.bcb.pix")
    key = merchant_map.get("01", "")
    if not key:
        raise ValueError("Chave PIX ausente no campo 26/01")
    if len(key) > 77:
        raise ValueError("Chave PIX excede 77 caracteres")
    if "02" in merchant_map and len(merchant_map["02"]) > 72:
        raise ValueError("Informação adicional do PIX excede 72 caracteres")

    if "62" not in seen:
        raise ValueError("Campo 62 (Additional Data) ausente")
    additional = dict(parse_tlv(seen["62"]))
    txid = additional.get("05")
    if txid is None:
        raise ValueError("TXID ausente no campo 62/05")
    if txid != "***" and not _TXID_RE.fullmatch(txid):
        raise ValueError("TXID deve ser alfanumérico (1..25) ou ***")

    if require("63") and not re.fullmatch(r"[0-9A-Fa-f]{4}", seen["63"]):
        raise ValueError("CRC deve ter 4 dígitos hexadecimais")
    if "6304" not in payload:
        raise ValueError("Campo CRC ausente")
    expected = _crc16_ccitt(payload[:-4])
    actual = int(seen["63"], 16)
    if expected != actual:
        raise ValueError("CRC16 inválido")

    currency_field = seen["53"]
    if amount is not None and "54" in seen and float(amount) > 9999999999.99:  # pragma: no cover - regex limita
        raise ValueError("Valor excede o limite do campo 54")

    return {
        "fields": seen,
        "order": order,
        "amount": amount,
        "currency": currency_field,
        "country": seen["58"],
        "merchant_name": name,
        "merchant_city": city,
        "pix_key": key,
        "description": merchant_map.get("02", ""),
        "txid": txid,
    }


def validate_br_code(payload: str) -> bool:
    """Valida TLV/CRC/limites/Unicode de um BR Code. Levanta ValueError."""
    parse_br_code(payload)
    return True


def validate_pix_key(key: str, key_type: str) -> None:  # noqa: C901
    """Valida a chave PIX conforme o tipo. Levanta ValueError se inválida."""
    key = (key or "").strip()
    if not key:
        raise ValueError("Chave PIX é obrigatória")
    if any(ord(c) < 0x20 or ord(c) > 0x7E for c in key):
        raise ValueError("Chave PIX contém caracteres inválidos")
    if len(key) > 77:
        raise ValueError("Chave PIX excede 77 caracteres")
    kt = (key_type or "").upper()
    if kt not in ("CPF", "CNPJ", "EMAIL", "PHONE", "RANDOM", "EVP", "OTHER"):
        raise ValueError(f"Tipo de chave PIX inválido: {key_type}")
    digits = re.sub(r"\D", "", key)
    if kt == "CPF":
        if len(digits) != 11 or re.sub(r"[.\-\s]", "", key) != digits:
            raise ValueError("Chave CPF deve ter 11 dígitos")
    elif kt == "CNPJ":
        if len(digits) != 14 or re.sub(r"[.\-/\s]", "", key) != digits:
            raise ValueError("Chave CNPJ deve ter 14 dígitos")
    elif kt == "EMAIL":
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", key):
            raise ValueError("Chave EMAIL inválida")
    elif kt == "PHONE":
        if not re.fullmatch(r"\+?[0-9]{10,15}", key):
            raise ValueError("Chave PHONE deve conter apenas dígitos (10..15)")
    elif kt in ("RANDOM", "EVP"):
        if not re.fullmatch(
            r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}|[0-9a-fA-F]{32}",
            key,
        ):
            raise ValueError("Chave RANDOM inválida")


def build_pix_copy_paste(
    key: str,
    key_type: str = "RANDOM",
    merchant_name: str = "GasFlow",
    merchant_city: str = "SAO PAULO",
    amount=None,
    description: str = "",
    txid: str = "***",
) -> str:
    """Gera o BR Code (copia-e-cola PIX) válido conforme notação EMV."""
    validate_pix_key(key, key_type)

    merchant_account_info = _field("00", _GUI_BRCODE) + _field("01", key.strip())
    if description:
        desc = _normalize(description)
        if len(desc) > 72:
            raise ValueError("Descrição do PIX excede 72 caracteres")
        merchant_account_info += _field("02", desc)

    payload = "000201"
    payload += _field("26", merchant_account_info)
    payload += _field("52", "0000")
    payload += _field("53", "986")
    if amount is not None:
        # Quantiza HALF_UP antes de formatar. O BR Code usa PONTO decimal
        # (ISO 4217 / EMV), nunca vírgula. Valor <= 0 não entra no payload.
        amount = money(amount)
        if amount <= 0:
            raise ValueError("Valor do PIX deve ser maior que zero")
        if amount > Decimal("9999999999.99"):
            raise ValueError("Valor do PIX excede o limite permitido")
        payload += _field("54", f"{amount:.2f}")

    name = _normalize(merchant_name)[:25]
    city = _normalize(merchant_city)[:15]
    if not name:
        raise ValueError("Merchant Name é obrigatório")
    if not city:
        raise ValueError("Merchant City é obrigatório")
    payload += _field("58", "BR")
    payload += _field("59", name)
    payload += _field("60", city)

    # TXID: '***' é o valor literal do PIX estático (não sanitizar).
    if txid == "***":
        clean_txid = "***"
    else:
        clean_txid = _sanitize_txid(txid)
        if not clean_txid:
            clean_txid = "***"
    payload += _field("62", _field("05", clean_txid))
    payload += "6304"
    result = payload + f"{_crc16_ccitt(payload):04X}"
    # Autoverificação: nunca devolver payload fora da notação.
    validate_br_code(result)
    return result


def _qr_code_base64(payload: str) -> str:
    """Gera imagem PNG do QR Code e retorna como data URI base64."""
    qr = qrcode.QRCode(
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=10,
        border=4,
    )
    qr.add_data(payload)
    qr.make(fit=True)
    image = qr.make_image(fill_color="black", back_color="white")

    buffer = BytesIO()
    image.save(buffer, format="PNG")
    b64 = base64.b64encode(buffer.getvalue()).decode("ascii")
    return f"data:image/png;base64,{b64}"


class PixService:
    """Geração de payload PIX (BR Code + QR Code)."""

    def generate_payload(
        self,
        amount,
        description: str = "",
        key: Optional[str] = None,
        key_type: str = "RANDOM",
        merchant_name: str = "GasFlow",
        merchant_city: str = "SAO PAULO",
        txid: Optional[str] = None,
    ) -> dict:
        """Gera BR Code + QR para um valor. Lança ValueError se inválido."""
        amount = money(amount)
        if amount <= 0:
            raise ValueError("Valor do PIX deve ser maior que zero")
        if not key:
            raise ValueError("Chave PIX é obrigatória")

        br_code = build_pix_copy_paste(
            key=key,
            key_type=key_type,
            merchant_name=merchant_name,
            merchant_city=merchant_city,
            amount=amount,
            description=description,
            txid=txid or "***",
        )
        return {
            "br_code": br_code,
            "qr_code": _qr_code_base64(br_code),
            "txid": _sanitize_txid(txid) if txid and txid != "***" else "***",
            "amount": money_to_json_number(amount),
            "description": description,
            "key": key.strip(),
            "key_type": key_type.upper(),
            "merchant_name": _normalize(merchant_name)[:25],
            "merchant_city": _normalize(merchant_city)[:15],
        }
