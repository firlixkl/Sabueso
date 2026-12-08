FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
# exiftool lee EXIF, XMP, IPTC y los metadatos propios de cada marca de cámara
RUN apt-get update && apt-get install -y --no-install-recommends libimage-exiftool-perl \
    && rm -rf /var/lib/apt/lists/*
# Pillow (+ HEIC de iPhone) para la huella perceptual; PicImageSearch para la búsqueda inversa
RUN pip install "pillow>=11" "pillow-heif>=0.20" "PicImageSearch==3.12.11"
# La web copia aquí la imagen antes de arrancar el contenedor
RUN mkdir -p /entrada
WORKDIR /app
COPY common/sabueso_out.py /app/
COPY imagen/run.py /app/
ENTRYPOINT ["python", "/app/run.py"]
