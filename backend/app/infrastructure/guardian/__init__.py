"""Guardian — coletores de infraestrutura (Missão C).

Tudo aqui é dependência leve e determinística.

* ``system_metrics``: lê ``/proc`` e o SO com a stdlib (sem psutil). Sem
  leitura possível (ex.: Windows sem ``/proc``), devolve ``None`` — o
  Guardian classifica só o que existe, nunca inventa número.
* ``probes``: sonda database/Redis/WhatsApp/HTTP extra com timeout curto;
  falha vira dicionário, nunca exceção.
"""
