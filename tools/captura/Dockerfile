FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright
# Chromium sin interfaz (con sus librerías y fuentes) para capturar las páginas de las fichas.
# libatomic1: la necesita el motor de Playwright y no viene en la imagen slim.
RUN apt-get update && apt-get install -y --no-install-recommends libatomic1 fonts-noto-color-emoji fonts-liberation \
    && pip install playwright \
    && playwright install --with-deps --only-shell chromium \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY common/sabueso_out.py /app/
COPY captura/run.py /app/
ENTRYPOINT ["python", "/app/run.py"]
