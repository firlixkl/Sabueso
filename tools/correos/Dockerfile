FROM python:3.14-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 \
    UV_PYTHON_DOWNLOADS=never UV_PYTHON=/usr/local/bin/python3 UV_LINK_MODE=copy
RUN apt-get update && apt-get install -y --no-install-recommends git ca-certificates \
    && rm -rf /var/lib/apt/lists/*
# theHarvester (se instala con uv, como indica su autor). Si fallara, la imagen se construye igual
# y la herramienta avisa de que theHarvester no está: la búsqueda web y Hunter.io siguen funcionando.
RUN pip install uv \
    && (git clone --depth 1 https://github.com/laramies/theHarvester.git /opt/theHarvester \
        && cd /opt/theHarvester && uv sync --no-dev \
        && ln -s /opt/theHarvester/.venv/bin/theHarvester /usr/local/bin/theHarvester \
        || echo "AVISO: no se pudo instalar theHarvester")
WORKDIR /app
COPY common/sabueso_out.py /app/
COPY correos/run.py /app/
ENTRYPOINT ["python", "/app/run.py"]
