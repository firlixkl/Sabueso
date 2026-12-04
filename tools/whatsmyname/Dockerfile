FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN pip install aiohttp
WORKDIR /app
# Base de datos de sitios de WhatsMyName (CC BY-SA 4.0). Se actualiza al reconstruir la imagen.
ADD https://raw.githubusercontent.com/WebBreacher/WhatsMyName/main/wmn-data.json /app/wmn-data.json
COPY common/sabueso_out.py /app/
COPY whatsmyname/run.py /app/
ENTRYPOINT ["python", "/app/run.py"]
