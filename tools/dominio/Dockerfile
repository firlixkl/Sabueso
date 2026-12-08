FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
# whois para los dominios sin RDAP; dnspython para los registros DNS
RUN apt-get update && apt-get install -y --no-install-recommends whois \
    && rm -rf /var/lib/apt/lists/*
RUN pip install "dnspython>=2.6"
WORKDIR /app
COPY common/sabueso_out.py /app/
COPY dominio/run.py /app/
ENTRYPOINT ["python", "/app/run.py"]
