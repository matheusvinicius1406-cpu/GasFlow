"""Descoberta do servidor GasFlow — endpoint público, sem autenticação.

O app do entregador consulta este documento para aprender os endpoints atuais
(IP LAN muda com DHCP/Wi-Fi) e para confirmar a identidade do servidor pelo
``server_id``/``fingerprint``. Não expõe segredo algum: só o que já é público na
rede e no QR de pareamento.

    GET /.well-known/gasflow-server.json
    GET /api/v1/.well-known/gasflow-server.json
"""

from fastapi import APIRouter, Response

from app.application.security.server_identity import public_identity

router = APIRouter(tags=["Discovery"])

#: O documento muda quando o IP muda; cache curto evita consultar a cada boot,
#: mas não pode servir um IP velho por minutos.
_CACHE_CONTROL = "public, max-age=30"


@router.get("/.well-known/gasflow-server.json")
def well_known_server() -> Response:
    import json

    body = json.dumps(public_identity(), separators=(",", ":"))
    return Response(content=body, media_type="application/json", headers={"Cache-Control": _CACHE_CONTROL})
