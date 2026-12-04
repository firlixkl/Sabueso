import csv
import glob
import os
import sys

sys.path.insert(0, "/app")
from sabueso_out import argumentos, ejecutar, emitir, item  # noqa: E402

H = "Sherlock"
tipo, alias = argumentos(["alias"])
out = "/tmp/sherlock"
os.makedirs(out, exist_ok=True)

codigo, _, err = ejecutar([
    "sherlock", alias, "--csv", "--print-found", "--no-color",
    "--timeout", "15", "--folderoutput", out,
], timeout=900)

ficheros = glob.glob(f"{out}/*.csv")
if not ficheros:
    emitir(H, error=f"Sherlock no generó resultados (código {codigo}). {err[-300:]}")
    sys.exit(0)

items = []
with open(ficheros[0], encoding="utf-8") as f:
    for fila in csv.DictReader(f):
        if fila.get("exists") != "Claimed":
            continue
        sitio, url = fila.get("name"), fila.get("url_user")
        items.append(item(
            "cuenta",
            f"Cuenta «{alias}» en {sitio}",
            f"El sitio responde que el usuario existe (HTTP {fila.get('http_status')}).",
            url=url,
            fuentes=[url, fila.get("url_main")],
            publicado_por=f"Titular de la cuenta en {sitio} (perfil público)",
            confianza=60,
            datos={"sitio": sitio, "http": fila.get("http_status")},
        ))

emitir(H, items)
