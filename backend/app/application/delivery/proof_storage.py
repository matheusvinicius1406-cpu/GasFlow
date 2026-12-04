"""Armazenamento e integridade de comprovantes (foto/assinatura).

Regras de segurança adotadas aqui:

- O conteúdo é **decodificado** com Pillow; o `Content-Type` declarado pelo app
  não é confiado. Arquivo que não é imagem vira `400`.
- A imagem é **re-codificada** antes de ser gravada. Isso remove EXIF (inclusive
  GPS de terceiros) e metadados livres, e impede polyglot/HTML disfarçado.
- Limites de bytes e de dimensões evitam bomba de descompressão.
- O nome em disco é aleatório (`uuid4`), nunca o nome enviado pelo cliente;
  o caminho é resolvido e conferido dentro do diretório raiz.
- O SHA-256 do arquivo final fica no banco para verificação de integridade.

Licença: Pillow é MIT-CMU; nenhuma dependência paga.
"""

from __future__ import annotations

import hashlib
import io
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional

from PIL import Image, ImageOps

MAX_UPLOAD_BYTES = 6 * 1024 * 1024  # 6 MiB (foto de celular já comprimida)
MAX_SOURCE_PIXELS = 24_000_000  # ~24 MP: barra bomba de descompressão
MAX_STORED_EDGE = 2048  # lado maior da imagem final
ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP"}
KINDS = {"PHOTO", "SIGNATURE"}


class ProofValidationError(ValueError):
    """Comprovante inválido — vira 400 no HTTP, sem gravar nada."""


def proof_root() -> Path:
    """Diretório raiz dos comprovantes (configurável por ambiente)."""
    configured = os.environ.get("GASFLOW_PROOF_DIR")
    root = Path(configured) if configured else Path.cwd() / "var" / "proofs"
    return root.resolve()


def _safe_component(value: str) -> str:
    """Só aceita identificadores simples; nada de `..` ou separador."""
    cleaned = "".join(ch for ch in value if ch.isalnum() or ch in "-_")
    if not cleaned or cleaned != value:
        raise ProofValidationError("identificador inválido")
    return cleaned


def _encode_image(kind: str, image: Any) -> tuple[bytes, str, str, tuple[int, int]]:
    """Normaliza e codifica a imagem já aberta; devolve bytes e metadados."""
    image = ImageOps.exif_transpose(image)
    image.thumbnail((MAX_STORED_EDGE, MAX_STORED_EDGE))
    if kind == "SIGNATURE":
        if image.mode not in ("L", "LA", "RGB", "RGBA"):
            image = image.convert("RGB")
        out_format, media_type, extension = "PNG", "image/png", "png"
        image.save if False else None
        buffer = io.BytesIO()
        image.save(buffer, format=out_format, optimize=True)
    else:
        image = image.convert("RGB")
        out_format, media_type, extension = "JPEG", "image/jpeg", "jpg"
        buffer = io.BytesIO()
        image.save(buffer, format=out_format, quality=82, optimize=True)
    return buffer.getvalue(), media_type, extension, image.size


def _encode_image(kind: str, image: Any) -> tuple[bytes, str, str, tuple[int, int]]:
    """Normaliza e codifica a imagem já aberta; devolve bytes e metadados."""
    image = ImageOps.exif_transpose(image)
    image.thumbnail((MAX_STORED_EDGE, MAX_STORED_EDGE))
    if kind == "SIGNATURE":
        if image.mode not in ("L", "LA", "RGB", "RGBA"):
            image = image.convert("RGB")
        out_format, media_type, extension = "PNG", "image/png", "png"
        buffer = io.BytesIO()
        image.save(buffer, format=out_format, optimize=True)
    else:
        image = image.convert("RGB")
        out_format, media_type, extension = "JPEG", "image/jpeg", "jpg"
        buffer = io.BytesIO()
        image.save(buffer, format=out_format, quality=82, optimize=True)
    return buffer.getvalue(), media_type, extension, image.size


def process_image(kind: str, raw: bytes) -> Dict[str, Any]:
    """Valida, normaliza e serializa a imagem. Não grava em disco."""
    if kind not in KINDS:
        raise ProofValidationError("tipo de comprovante inválido")
    if not raw:
        raise ProofValidationError("arquivo vazio")
    if len(raw) > MAX_UPLOAD_BYTES:
        raise ProofValidationError(f"arquivo maior que {MAX_UPLOAD_BYTES} bytes")

    try:
        with Image.open(io.BytesIO(raw)) as probe:
            fmt = (probe.format or "").upper()
            width, height = probe.size
            probe.verify()
    except Exception as exc:  # Pillow levanta tipos variados
        raise ProofValidationError("conteúdo não é uma imagem válida") from exc

    if fmt not in ALLOWED_FORMATS:
        raise ProofValidationError(f"formato não aceito: {fmt or 'desconhecido'}")
    if width <= 0 or height <= 0 or width * height > MAX_SOURCE_PIXELS:
        raise ProofValidationError("dimensões fora do limite")

    try:
        with Image.open(io.BytesIO(raw)) as image:
            stored, media_type, extension, final_size = _encode_image(kind, image)
    except ProofValidationError:
        raise
    except Exception as exc:
        raise ProofValidationError("falha ao normalizar a imagem") from exc

    return {
        "bytes": stored,
        "media_type": media_type,
        "extension": extension,
        "width": final_size[0],
        "height": final_size[1],
        "sha256": hashlib.sha256(stored).hexdigest(),
        "size_bytes": len(stored),
    }


def store_image(*, kind: str, tenant_id: str, delivery_id: str, raw: bytes) -> Dict[str, Any]:
    """Processa e grava o arquivo; devolve o metadado para o banco."""
    processed = process_image(kind, raw)
    tenant = _safe_component(tenant_id)
    delivery = _safe_component(delivery_id)
    proof_id = uuid.uuid4().hex
    relative = f"{tenant}/{delivery}/{proof_id}.{processed['extension']}"
    target = (proof_root() / relative).resolve()
    root = proof_root()
    if root not in target.parents:
        raise ProofValidationError("caminho de armazenamento inválido")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(processed["bytes"])

    return {
        "proof_id": proof_id,
        "kind": kind,
        "stored_name": relative,
        "media_type": processed["media_type"],
        "sha256": processed["sha256"],
        "size_bytes": processed["size_bytes"],
        "width": processed["width"],
        "height": processed["height"],
        "created_at": datetime.now(timezone.utc).isoformat(),
    }


def resolve_stored_path(relative: str) -> Optional[Path]:
    """Resolve um caminho gravado, garantindo que está dentro da raiz."""
    root = proof_root()
    try:
        candidate = (root / relative).resolve()
    except (OSError, ValueError):
        return None
    if root not in candidate.parents:
        return None
    return candidate if candidate.is_file() else None
