import glob
import json
import os
import re
import sys

sys.path.insert(0, "/app")
from sabueso_out import EMAIL_RE, argumentos, consultada, ejecutar, emitir, item, no_consultada  # noqa: E402

H = "Maigret"
tipo, alias = argumentos(["alias"])
top = os.environ.get("MAIGRET_TOP_SITES", "500")
out = "/tmp/maigret"
os.makedirs(out, exist_ok=True)

# --no-recursion: Maigret NO debe seguir por su cuenta otros alias que encuentre.
# Esos alias se devuelven como pistas para que el usuario decida.
# --print-not-found y --print-errors: así se sabe qué sitios dijeron «no existe» y cuáles no
# se pudieron comprobar (bloqueos, captchas, caídas), que no son lo mismo.
codigo, salida, err = ejecutar([
    "maigret", alias, "--top-sites", top, "--timeout", "15", "--retries", "1",
    "--no-progressbar", "--no-color", "--no-recursion", "--print-not-found", "--print-errors",
    "-J", "simple", "-fo", out,
], timeout=900)
no_existe, fallos = 0, {}
for marca, sitio, texto in re.findall(r"^\[([-?])\] ([^:\n]+): (.*)$", salida, re.M):
    if marca == "-":
        no_existe += 1
    elif not texto.startswith("http"):  # «[?] sitio: https://…» es una cuenta parecida, no un error
        fallos[sitio.strip()] = texto.strip() or "respuesta no concluyente"

ficheros = glob.glob(f"{out}/*.json")
if not ficheros:
    emitir(H, error=f"Maigret no generó resultados (código {codigo}). {err[-300:]}")
    sys.exit(0)

with open(ficheros[0], encoding="utf-8") as f:
    datos = json.load(f)

consultada(no_existe + len(datos))
for sitio, motivo in fallos.items():
    no_consultada(sitio, motivo)
items = []
for sitio, r in datos.items():
    st = r.get("status") or {}
    if st.get("status") != "Claimed":
        continue
    ids = {k: v for k, v in (st.get("ids") or {}).items() if not k.startswith("_")}
    url = r.get("url_user") or st.get("url")
    pistas = []
    for otro in (r.get("ids_usernames") or {}):
        if otro.lower() != alias.lower():
            pistas.append({"tipo": "alias", "valor": otro, "motivo": f"Alias extraído del perfil de {sitio}"})
    for v in ids.values():
        for correo in EMAIL_RE.findall(str(v)):
            pistas.append({"tipo": "correo", "valor": correo, "motivo": f"Correo visible en el perfil de {sitio}"})
    similar = bool(r.get("is_similar"))
    confianza = 40 if similar else (85 if ids else 65)
    detalle_partes = []
    if ids.get("fullname") or ids.get("name"):
        detalle_partes.append(f"Nombre mostrado: {ids.get('fullname') or ids.get('name')}")
    if ids.get("bio"):
        detalle_partes.append(f"Bio: {str(ids['bio'])[:160]}")
    for k in ("location", "created_at", "follower_count"):
        if ids.get(k):
            detalle_partes.append(f"{k}: {ids[k]}")
    if not detalle_partes:
        tags = ", ".join((r.get("site") or {}).get("tags") or [])
        detalle_partes.append(f"Perfil existente{(' · categorías: ' + tags) if tags else ''}")
    items.append(item(
        "cuenta",
        f"Cuenta «{alias}» en {sitio}",
        " · ".join(detalle_partes),
        url=url,
        fuentes=[url, r.get("url_probe")] if r.get("url_probe") != url else [url],
        publicado_por=f"Titular de la cuenta en {sitio} (perfil público)",
        confianza=confianza,
        pistas=pistas,
        datos={"sitio": sitio, "http": r.get("http_status"), "ids": ids, "similar": similar},
    ))

emitir(H, items, avisos=[f"Comprobados los {top} sitios más populares de la base de Maigret"
                         + (f" ({len(fallos)} no se pudieron comprobar)." if fallos else ".")])
