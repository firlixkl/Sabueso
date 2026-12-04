FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN pip install ignorant phonenumbers
WORKDIR /app
COPY common/sabueso_out.py /app/
COPY ignorant/run.py /app/
ENTRYPOINT ["python", "/app/run.py"]
