FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
# pypdf lee el texto de los PDF del BORME
RUN pip install "pypdf>=5"
WORKDIR /app
COPY common/sabueso_out.py /app/
COPY empresa/borme.py empresa/run.py /app/
ENTRYPOINT ["python", "/app/run.py"]
