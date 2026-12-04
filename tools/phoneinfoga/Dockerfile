# Se reutiliza el binario oficial de PhoneInfoga (Go, estático) dentro de una
# imagen Python Alpine (el binario está enlazado con musl) para poder normalizar su salida.
FROM sundowndev/phoneinfoga:latest AS oficial
FROM python:3.12-alpine
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN pip install phonenumbers
COPY --from=oficial /app/phoneinfoga /usr/local/bin/phoneinfoga
WORKDIR /app
COPY common/sabueso_out.py /app/
COPY phoneinfoga/run.py /app/
ENTRYPOINT ["python", "/app/run.py"]
