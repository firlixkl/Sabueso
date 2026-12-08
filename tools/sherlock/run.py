import csv
import glob
import os
import sys

sys.path.insert(0, "/app")
from sabueso_out import argumentos, consultada, ejecutar, emitir, item, no_consultada  # noqa: E402

H = "Sherlock"
tipo, alias = argumentos(["alias"])
out = "/tmp/sherlock"
os.makedirs(out, exist_ok=True)

codigo, _, err = ejecutar([
    # --print-all: el CSV incluye también los sitios que dijeron «no existe» y los que fallaron.
    "sherlock", alias, "--csv", "--print-all", "--no-color",
    "--timeout", "15", "--folderoutput", out,
], timeout=900)

ficheros = glob.glob(f"{out}/*.csv")
if not ficheros:
    emitir(H, error=f"Sherlock no generó resultados (código {codigo}). {err[-300:]}")
    sys.exit(0)

items = []
with open(ficheros[0], encoding="utf-8") as f:
    for fila in csv.DictReader(f):
        estado = fila.get("exists")
        if estado in ("Unknown", "WAF"):
            no_consultada(fila.get("name"), "bloqueado por un cortafuegos (WAF)" if estado == "WAF"
                          else "error al consultar el sitio")
            continue
        consultada()
        if estado != "Claimed":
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
