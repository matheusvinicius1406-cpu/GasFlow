"""Metadados geográficos da Central de Despacho (Onda 6).

Fonte única para o estado de roteamento, atribuição do mapa e coordenada
oficial do depósito. Nunca inventa rota nem coordenada:

- rota real somente com `ROUTING_PROVIDER=osrm` e `OSRM_BASE_URL` definido;
- caso contrário, declara explicitamente que é estimativa em linha reta;
- o depósito só aparece quando configurado (env ou `system_settings`), com
  origem e metadados de verificação.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, Optional

from sqlalchemy.orm import Session

from app.application.commerce.rules import resolve_depot_coordinates
from app.core.config import settings
from app.infrastructure.repositories.settings_model import SystemSettingModel

OSM_ATTRIBUTION = "© OpenStreetMap contributors"
# Viés de viewport da região operacional (Icoaraci, Belém-PA). Não é marcador
# de depósito nem coordenada de cliente: apenas enquadramento inicial do mapa.
ICOARACI_VIEWPORT = {"latitude": -1.299, "longitude": -48.48, "zoom": 13}


def build_geo_status(db: Session, tenant_id: str) -> Dict[str, Any]:
    provider = (settings.routing_provider or "haversine").strip().lower()
    osrm_configured = bool((settings.osrm_base_url or "").strip())
    real_routing = provider == "osrm" and osrm_configured

    depot: Optional[Dict[str, Any]] = None
    env_depot = resolve_depot_coordinates()
    if env_depot is not None:
        depot = {
            "latitude": env_depot[0],
            "longitude": env_depot[1],
            "source": "env",
            "label": None,
            "address": None,
            "precision_m": None,
            "responsible": None,
            "verified_at": None,
        }
    else:
        def _val(key: str) -> Any:
            row = db.get(SystemSettingModel, key)
            return row.value if row is not None else None

        lat = _val("commerce.depot_latitude")
        lng = _val("commerce.depot_longitude")
        if lat is not None and lng is not None:
            depot = {
                "latitude": float(lat),
                "longitude": float(lng),
                "source": "settings",
                "label": _val("commerce.depot_label"),
                "address": _val("commerce.depot_address"),
                "precision_m": _val("commerce.depot_precision_m"),
                "responsible": _val("commerce.depot_responsible"),
                "verified_at": _val("commerce.depot_verified_at"),
            }

    return {
        "routing": {
            "provider": provider,
            "real_routing": real_routing,
            "osrm_configured": osrm_configured,
            "estimated_only": not real_routing,
            "label": (
                "OSRM (rota viária real)"
                if real_routing
                else "Estimativa em linha reta (Haversine) — sem rota viária real"
            ),
            "reason": (
                None
                if real_routing
                else (
                    "OSRM_BASE_URL não configurado."
                    if provider == "osrm"
                    else "ROUTING_PROVIDER não está definido como osrm."
                )
            ),
        },
        "map": {
            "tiles": "OpenStreetMap",
            "attribution": OSM_ATTRIBUTION,
            "viewport": dict(ICOARACI_VIEWPORT),
            "tile_policy": (
                "Tiles públicos do OSM sujeitos à política de uso; "
                "não usar como backend massivo."
            ),
        },
        "depot": depot,
        "depot_configured": depot is not None,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "tenant_id": tenant_id,
    }
