"""Filtraciones de un correo con fuentes gratuitas y sin clave: XposedOrNot y LeakCheck.

Nunca se descargan ni se muestran contraseñas: solo si se filtraron y cómo estaban guardadas.
"""
import sys
import time

import requests
from urllib.parse import quote

sys.path.insert(0, "/app")
from sabueso_out import argumentos, consultada, emitir, item, log, no_consultada  # noqa: E402

H = "Filtraciones"
tipo, correo = argumentos(["correo"])
S = requests.Session()
S.headers["User-Agent"] = "Sabueso-OSINT/1.0"

RIESGO = {"plaintext": "en texto plano (muy grave)", "easytocrack": "con un cifrado débil, fácil de descifrar",
          "hardtocrack": "cifradas de forma robusta", "unknown": "desconocido"}
MAX_FICHAS = 40
Q = quote(correo)
# Servicios donde el analista puede consultar por su cuenta (con registro y, a menudo, de pago)
# el detalle de una filtración, incluida la contraseña. Sabueso no la descarga ni la guarda.
CONSULTAR = [
    {"nombre": "DeHashed", "url": f"https://dehashed.com/search?query={Q}",
     "nota": "De pago. Muestra los registros completos de cada filtración."},
    {"nombre": "Intelligence X", "url": f"https://intelx.io/?s={Q}",
     "nota": "Cuenta gratuita con resultados limitados; el detalle completo es de pago."},
    {"nombre": "LeakCheck", "url": "https://leakcheck.io/",
     "nota": "De pago. Pega el correo en su buscador."},
    {"nombre": "Snusbase", "url": "https://snusbase.com/search",
     "nota": "De pago. Pega el correo en su buscador."},
    {"nombre": "Leak-Lookup", "url": "https://leak-lookup.com/search",
     "nota": "Cuenta gratuita: nombres de filtraciones; el contenido es de pago."},
]
items, avisos = [], []


def json_de(r):
    try:
        return r.json()
    except ValueError:
        return None


def pedir(url, **kw):
    """Devuelve la respuesta (también un 429 si persiste) o None si el servicio no respondió."""
    ultima = None
    for intento in range(3):
        try:
            ultima = S.get(url, timeout=25, **kw)
        except requests.RequestException as e:
            log(f"{url}: {e}")
            time.sleep(2)
            continue
        if ultima.status_code == 429:
            time.sleep(3 + intento * 3)
            continue
        return ultima
    return ultima


# ---------- XposedOrNot ----------
r = pedir("https://api.xposedornot.com/v1/breach-analytics", params={"email": correo})
d = json_de(r) if r is not None and r.ok else None
if r is None:
    no_consultada("XposedOrNot", "no respondió")
elif isinstance(d, dict) and d.get("Error") and "not found" not in str(d["Error"]).lower():
    no_consultada("XposedOrNot", str(d["Error"]))
elif r.status_code == 404 or (isinstance(d, dict) and not d.get("ExposedBreaches")):
    consultada()
    avisos.append("XposedOrNot: el correo no aparece en ninguna filtración conocida.")
elif r.ok and not isinstance(d, dict):
    no_consultada("XposedOrNot", "respuesta no válida")
elif r.ok:
    consultada()
    brechas = (d.get("ExposedBreaches") or {}).get("breaches_details") or []
    brechas.sort(key=lambda b: str(b.get("xposed_date", "")), reverse=True)
    for b in brechas[:MAX_FICHAS]:
        riesgo = str(b.get("password_risk", "unknown")).lower()
        datos_exp = ", ".join(x.strip() for x in (b.get("xposed_data") or "").split(";") if x.strip())
        partes = []
        if datos_exp:
            partes.append(f"Datos expuestos: {datos_exp}.")
        con_contrasena = "password" in datos_exp.lower() or riesgo not in ("unknown", "")
        if con_contrasena:
            partes.append(f"Contraseña filtrada: {RIESGO.get(riesgo, riesgo)}. "
                          "Puedes consultarla en los servicios enlazados abajo.")
        if b.get("details"):
            partes.append(str(b["details"])[:400])
        ref = b.get("references") if str(b.get("references", "")).startswith("http") else None
        dominio = b.get("domain") or ""
        items.append(item(
            "filtracion",
            f"Filtración de {b.get('breach')} ({b.get('xposed_date', 'fecha desconocida')})",
            " ".join(partes),
            url=ref,
            fuentes=[ref, f"https://xposedornot.com/xposed/#{b.get('breach')}",
                     f"https://{dominio}" if dominio else None],
            publicado_por=(f"Datos robados a {dominio or b.get('breach')} y difundidos por terceros; "
                           "catalogado por XposedOrNot"),
            confianza=85 if b.get("verified") == "Yes" else 60,
            datos={"brecha": b.get("breach"), "dominio": dominio, "fecha": b.get("xposed_date"),
                   "registros": b.get("xposed_records"), "riesgo_contrasena": riesgo,
                   "industria": b.get("industry"), "fuente": "XposedOrNot",
                   "contrasena": con_contrasena, "consultar": CONSULTAR if con_contrasena else []},
        ))
    if len(brechas) > MAX_FICHAS:
        resto = brechas[MAX_FICHAS:]
        items.append(item(
            "filtracion", f"Y {len(resto)} filtraciones más (más antiguas)",
            ", ".join(f"{b.get('breach')} ({b.get('xposed_date')})" for b in resto),
            fuentes=["https://xposedornot.com"], publicado_por="Catalogado por XposedOrNot", confianza=70,
            datos={"brechas": [b.get("breach") for b in resto], "fuente": "XposedOrNot"},
        ))
    pw = ((d.get("BreachMetrics") or {}).get("passwords_strength") or [{}])[0]
    riesgo_g = ((d.get("BreachMetrics") or {}).get("risk") or [{}])[0]
    if brechas:
        avisos.append(
            f"XposedOrNot: {len(brechas)} filtraciones · riesgo {riesgo_g.get('risk_label', '?')} "
            f"({riesgo_g.get('risk_score', '?')}/100) · contraseñas en texto plano en {pw.get('PlainText', 0)}, "
            f"fáciles de descifrar en {pw.get('EasyToCrack', 0)}.")
    pastes = (d.get("PastesSummary") or {})
    if pastes and pastes.get("cnt"):
        items.append(item(
            "filtracion", f"Aparece en {pastes.get('cnt')} pastes públicos",
            f"Primer y último registro: {pastes.get('tmpstmp', '')}. Pastes de sitios como Pastebin donde se publican listados.",
            fuentes=["https://xposedornot.com"], publicado_por="Autores anónimos de pastes; catalogado por XposedOrNot",
            confianza=65, datos=pastes,
        ))
else:
    no_consultada("XposedOrNot", f"error HTTP {r.status_code}"
                  + (" (límite de consultas)" if r.status_code == 429 else ""))

# ---------- LeakCheck (API pública) ----------
r = pedir("https://leakcheck.io/api/public", params={"check": correo})
d = json_de(r) if r is not None and r.ok else None
if r is None:
    no_consultada("LeakCheck", "no respondió")
elif r.ok and not isinstance(d, dict):
    no_consultada("LeakCheck", "respuesta no válida")
elif r.ok:
    if d.get("success") and d.get("found"):
        consultada()
        fuentes = d.get("sources") or []
        campos = [c for c in d.get("fields") or [] if c not in ("origin", "id")]
        pw = "password" in campos
        nombres = [f"{s.get('name')}{' (' + s['date'] + ')' if s.get('date') else ''}" for s in fuentes]
        items.append(item(
            "filtracion",
            f"LeakCheck: aparece en {d.get('found')} registros de {len(fuentes)} filtraciones",
            ("Campos filtrados en alguna de ellas: " + ", ".join(campos) + ". " if campos else "")
            + ("Incluye contraseñas: puedes consultarlas en los servicios enlazados abajo. " if pw else "")
            + "Fuentes: " + ", ".join(nombres[:80]) + (" …" if len(nombres) > 80 else ""),
            url=f"https://leakcheck.io",
            fuentes=["https://leakcheck.io/api/public"],
            publicado_por="Bases de datos filtradas recopiladas por LeakCheck",
            confianza=80,
            datos={"campos": campos, "fuentes": fuentes, "fuente": "LeakCheck",
                   "contrasena": pw, "consultar": CONSULTAR if pw else []},
        ))
    elif d.get("success") or "not found" in str(d.get("error", "")).lower():
        consultada()
        avisos.append("LeakCheck: el correo no aparece en sus filtraciones.")
    else:  # p. ej. «Limit reached»: no se ha comprobado nada
        no_consultada("LeakCheck", d.get("error") or "sin datos")
else:
    no_consultada("LeakCheck", f"error HTTP {r.status_code}"
                  + (" (límite de consultas)" if r.status_code == 429 else ""))

emitir(H, items, avisos)
