# Base fixada por digest para builds reproduzíveis. Atualizações de segurança
# da base entram ao trocar o digest de forma deliberada (e rodar o Trivy).
FROM python:3.14-slim@sha256:38252129834048ebaf378a26f982717f92dc6328708291e8638eb3d9c5940e58

# Security: non-root user
RUN groupadd -r gasflow && useradd -r -g gasflow -d /app -s /sbin/nologin gasflow

WORKDIR /app

# Install system dependencies
#
# A base é fixada por digest acima; o `apt-get upgrade` aplica as correções de
# segurança publicadas no repositório Debian (mesmo padrão de whatsapp/agent)
# para manter o gate Trivy verde sem esperar nova imagem base.
# `gcc` NÃO entra na imagem de runtime: todas as dependências Python têm wheel.
# Se alguma passar a exigir compilação, use um estágio `builder` separado.
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update \
    && apt-get upgrade -y -o Dpkg::Options::="--force-confold" \
    && apt-get install -y --no-install-recommends \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Install Python dependencies (cached layer).
# `constraints.txt` trava as versões exatas extraídas da imagem F3.4.1 em
# execução, para que o build não dependa do resolve do dia.
COPY requirements.txt constraints.txt ./
RUN pip install --no-cache-dir -r requirements.txt -c constraints.txt

# pip fora da imagem de runtime.
#
# O container sobe `alembic` + `uvicorn` (entrypoints diretos, que não usam
# pip). O pip carrega dependências vendorizadas que o Trivy reporta como HIGH
# sem caminho de correção: `pip/_vendor/vendor.txt` declara
# `msgpack==1.1.2` (GHSA-6v7p-g79w-8964) e `setuptools==70.3.0`
# (CVE-2025-47273), versões fixadas dentro do próprio pip — não há como
# atualizá-las sem trocar o pip, e o pip 26.2.1 (mais novo) ainda as traz.
# Remover o pip tira o código vulnerável do que vai para produção e ainda
# enxuga a imagem. O `ensurepip` sai junto: ele guarda os mesmos wheels
# empacotados (setuptools 70.3.0).
RUN rm -rf \
        /usr/local/lib/python3.14/site-packages/pip \
        /usr/local/lib/python3.14/site-packages/pip-*.dist-info \
        /usr/local/lib/python3.14/ensurepip \
        /usr/local/bin/pip /usr/local/bin/pip3 /usr/local/bin/pip3.14 \
        /root/.cache

# Copy application code
#
# `--chown` evita um `chown -R /app` depois do COPY. O chown recursivo em
# overlayfs no WSL2 ficava minutos em estado `D` (bloqueado em I/O) sem
# progresso; atribuir o dono na cópia é equivalente e determinístico.
COPY --chown=gasflow:gasflow . .

# Create necessary directories
#
# `/var/lib/gasflow-secrets` é o ponto de montagem do volume de segredos
# (MOBILE_JWT_SECRET_FILE e companhia). Ele precisa existir NA IMAGEM com dono
# `gasflow`: o Docker inicializa um volume nomeado vazio copiando conteúdo e
# ownership do diretório da imagem. Sem isto o volume nasce root:root e o
# processo não-root não consegue gerar o arquivo (boot aborta de propósito).
RUN mkdir -p /app/backups /app/logs /var/lib/gasflow-secrets && \
    chown gasflow:gasflow /app /app/backups /app/logs /var/lib/gasflow-secrets && \
    chmod 700 /var/lib/gasflow-secrets

# Switch to non-root user
USER gasflow

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD curl -f http://localhost:8000/health || exit 1

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
