FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN pip install ghunt
# Parche: Google a veces no envía "metadata.container" y GHunt 2.3.4 se cae con
# KeyError: 'container' (ver mxrch/GHunt PR #592/#593). Se usa .get() con "PROFILE" por defecto.
RUN python - <<'PY'
import pathlib, re, ghunt
p = pathlib.Path(ghunt.__file__).parent / "parsers" / "people.py"
s = p.read_text()
s = re.sub(r'(\w+)\["metadata"\]\["container"\]', r'\1.get("metadata", {}).get("container", "PROFILE")', s)
s = s.replace('source_ids_data["container"]', 'source_ids_data.get("container", "PROFILE")')
p.write_text(s)
# Parche 2: si Google bloquea la consulta de Maps, GHunt se cae antes de escribir el JSON,
# y además usa las variables photos/reviews sin definirlas.
e = pathlib.Path(ghunt.__file__).parent / "modules" / "email.py"
s = e.read_text()
viejo = "    err, stats = await gmaps.get_reviews(as_client, target.personId)\n"
nuevo = ("    photos, reviews = None, None\n"
         "    try:\n"
         "        err, stats = await gmaps.get_reviews(as_client, target.personId)\n"
         "    except Exception:\n"
         "        err, stats = \"failed\", {}\n")
assert viejo in s, "GHunt cambió: revisar parche de email.py"
e.write_text(s.replace(viejo, nuevo))
PY
WORKDIR /app
COPY common/sabueso_out.py /app/
COPY ghunt/run.py /app/
ENTRYPOINT ["python", "/app/run.py"]
