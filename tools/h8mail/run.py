"""h8mail: busca el correo en bases de filtraciones.

Las claves se leen de variables de entorno (archivo config/credenciales.env).
Sin ninguna clave h8mail apenas devuelve nada.
"""
import json
import os
import sys
from collections import defaultdict

sys.path.insert(0, "/app")
from sabueso_out import argumentos, consultada, ejecutar, emitir, item  # noqa: E402

H = "h8mail"
tipo, correo = argumentos(["correo"])

CLAVES = {  # variable de entorno -> clave del ini de h8mail
    "H8_LEAKLOOKUP_PUB": "leak-lookup_pub",
    "H8_LEAKLOOKUP_PRIV": "leak-lookup_priv",
    "H8_HUNTERIO": "hunterio",
    "H8_EMAILREP": "emailrep",
    "H8_HIBP": "hibp",
    "H8_INTELX_KEY": "intelx_key",
    "H8_SNUSBASE_TOKEN": "snusbase_token",
    "H8_DEHASHED_EMAIL": "dehashed_email",
    "H8_DEHASHED_KEY": "dehashed_key",
    "H8_BREACHDIRECTORY_USER": "breachdirectory_user",
    "H8_BREACHDIRECTORY_PASS": "breachdirectory_pass",
}
lineas = ["[h8mail]"]
activas = []
for env, clave in CLAVES.items():
    v = os.environ.get(env, "").strip()
    if v:
        lineas.append(f"{clave} = {v}")
        activas.append(clave)
with open("/tmp/h8.ini", "w") as f:
    f.write("\n".join(lineas) + "\n")
if not activas:
    # Sin claves h8mail no consulta ninguna base: cero resultados no significaría «no encontrado».
    emitir(H, error="No se ha consultado nada: h8mail no tiene ninguna clave configurada. "
                    "Añádelas en Conexiones.")
    sys.exit(0)

codigo, _, err = ejecutar(["h8mail", "-t", correo, "-c", "/tmp/h8.ini", "-j", "/tmp/h8.json"], timeout=600)
try:
    with open("/tmp/h8.json", encoding="utf-8") as f:
        datos = json.load(f)
except (OSError, ValueError):
    emitir(H, error=f"h8mail no generó resultados (código {codigo}). {err[-300:]}")
    sys.exit(0)

consultada(len(activas))
NOMBRES = {"LEAKLOOKUP_PUB": "Leak-Lookup (API pública)", "LEAKLOOKUP_PRIV": "Leak-Lookup",
           "HUNTER_PUB": "Hunter.io", "HUNTER_RELATED": "Hunter.io", "EMAILREP": "EmailRep",
           "HIBP": "Have I Been Pwned", "SNUSBASE": "Snusbase", "INTELX": "Intelligence X",
           "DEHASHED": "DeHashed", "BREACHDIRECTORY": "BreachDirectory"}
items = []
for t in datos.get("targets", []):
    por_fuente = defaultdict(list)
    for entrada in t.get("data") or []:
        for celda in (entrada if isinstance(entrada, list) else [entrada]):
            fuente, _, valor = str(celda).partition(":")
            por_fuente[fuente].append(valor)
    for fuente, valores in por_fuente.items():
        base = fuente.split("_")[0] if fuente not in NOMBRES else fuente
        nombre = NOMBRES.get(fuente) or NOMBRES.get(base) or fuente
        pistas = [{"tipo": "correo", "valor": v, "motivo": f"Correo relacionado según {nombre}"}
                  for v in valores if "@" in v and v.lower() != correo.lower()][:10]
        items.append(item(
            "filtracion",
            f"Aparece en {len(valores)} filtraciones o fuentes ({nombre})",
            ", ".join(valores[:60]) + (" …" if len(valores) > 60 else ""),
            fuentes=[f"h8mail → {nombre}"],
            publicado_por=f"Bases de datos de filtraciones recopiladas por {nombre}",
            confianza=75 if len(valores) > 0 else 40,
            pistas=pistas,
            datos={"fuente": fuente, "valores": valores},
        ))

avisos = ["Fuentes activas: " + ", ".join(activas)]
emitir(H, items, avisos)
