"""Correos y empleados de un dominio, y el patrón de sus correos.

Uso: run.py dominio <dominio>

Fuentes (cada una apunta si se pudo consultar):
  theHarvester   Correos publicados que encuentran sus fuentes gratuitas (buscadores, archivos web…).
  Búsqueda web   Correos «@dominio» en páginas y documentos (buscador local SearXNG) y empleados con
                 perfil de LinkedIn que nombran a la empresa.
  Hunter.io      Si hay clave (la misma de h8mail en Conexiones): correos, cargos y el patrón del dominio.

Con los correos y los nombres se deduce el patrón (nombre.apellido@, inicial+apellido@…) y se proponen
los correos probables de los empleados encontrados, como pistas para comprobarlos con Holehe o
Filtraciones. Un correo deducido NO está comprobado: lo dice en la pista.

Cada ficha guarda en datos.entidades y datos.relaciones los nodos y aristas del grafo:
correo —de_dominio→ dominio, persona —trabaja_en→ dominio, correo —posible_correo_de→ persona.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter

sys.path.insert(0, "/app")
from sabueso_out import EMAIL_RE, consultada, emitir, entidad, item, log, no_consultada, partes_linkedin, relacion  # noqa: E402

H = "Correos y empleados"
SEARXNG = os.environ.get("SEARXNG_URL", "http://sabueso-searxng:8080").rstrip("/")
HUNTER = os.environ.get("H8_HUNTERIO", "").strip()

if len(sys.argv) < 3 or sys.argv[1] != "dominio":
    emitir(H, error="Uso: run.py dominio <dominio>")
    sys.exit(2)
DOMINIO = sys.argv[2].strip().lower().removeprefix("www.")
BASE = DOMINIO.split(".")[-2] if DOMINIO.count(".") >= 1 else DOMINIO  # «airbnb» de airbnb.es
ID = f"dominio:{DOMINIO}"
avisos = []
GENERICOS = re.compile(r"^(info|informacion|contact[oa]?|hola|hello|hi|admin|administracion|administrator|webmaster|"
                       r"postmaster|hostmaster|abuse|soporte|support|help|ayuda|ventas|sales|comercial|marketing|"
                       r"prensa|press|comunicacion|media|rrhh|hr|jobs|empleo|careers|trabajo|cv|curriculum|"
                       r"facturacion|billing|invoices?|facturas|contabilidad|legal|privacy|privacidad|dpo|lopd|rgpd|gdpr|"
                       r"protecciondedatos|noreply|no-reply|donotreply|newsletter|news|reservas|booking|pedidos|orders|"
                       r"clientes|customers?|atencion\w*|secretaria|direccion|recepcion|office|oficina|tienda|shop|"
                       r"compras|proveedores|calidad|seguridad|security|it|sistemas|ti|admisiones|estudiantes|alumni)"
                       r"([._-].*)?$", re.I)


def sin_tildes(t):
    return "".join(c for c in unicodedata.normalize("NFKD", t or "") if not unicodedata.combining(c))


def limpio(t):
    return re.sub(r"[^a-z]", "", sin_tildes(t).lower())


def del_dominio(c):
    c = c.lower().strip(".")
    return c.endswith("@" + DOMINIO) or c.endswith("." + DOMINIO)


# ---------- theHarvester ----------
def harvester():
    if not shutil.which("theHarvester"):
        no_consultada("theHarvester", "no está instalado en la imagen (falló al construirla): ./sabueso.sh construir correos (sabueso.bat construir correos en Windows)")
        return set()
    salida = "/tmp/th"
    os.makedirs(salida, exist_ok=True)
    for fuentes in ("emails", "duckduckgo,yahoo,baidu,mojeek,commoncrawl,waybackarchive,urlscan,otx,crtsh"):
        cmd = ["theHarvester", "-d", DOMINIO, "-b", fuentes, "-l", "300", "-f", f"{salida}/res"]
        log("$ " + " ".join(cmd))
        try:
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=420, errors="replace", cwd=salida)
        except subprocess.TimeoutExpired as e:
            texto = e.stdout if isinstance(e.stdout, str) else (e.stdout or b"").decode(errors="replace")
            log("theHarvester: tiempo agotado")
            p = None
        else:
            texto = (p.stdout or "") + "\n" + (p.stderr or "")
        log(texto[-6000:])
        if p is not None and p.returncode != 0 and re.search(r"invalid|not a valid|unrecognized|unknown source", texto, re.I):
            continue  # la versión instalada no entiende «emails»: se prueba con la lista de fuentes
        for nombre in os.listdir(salida):
            try:
                with open(os.path.join(salida, nombre), encoding="utf-8", errors="replace") as f:
                    texto += "\n" + f.read()
            except OSError:
                pass
        correos = {c.lower() for c in EMAIL_RE.findall(texto) if del_dominio(c)}
        if p is None and not correos:
            no_consultada("theHarvester", "tardó demasiado")
        else:
            consultada()
        return correos
    no_consultada("theHarvester", "no aceptó ninguna lista de fuentes")
    return set()


# ---------- buscador local ----------
def searxng(q):
    url = f"{SEARXNG}/search?" + urllib.parse.urlencode({"q": q, "format": "json", "language": "es-ES", "safesearch": 0})
    req = urllib.request.Request(url, headers={"User-Agent": "Sabueso", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=40) as r:
        return json.load(r)


def buscar(consultas):
    res = {}
    for q in consultas:
        try:
            r = searxng(q)
            for x in r.get("results", []):
                u = x.get("url") or ""
                if u.startswith("http") and u not in res:
                    res[u] = {**x, "consulta": q}
            caidos = {e[0] for e in r.get("unresponsive_engines", []) if e}
            if not r.get("results") and caidos:
                no_consultada(f"Búsqueda {q}", "no respondieron " + ", ".join(sorted(caidos)))
            else:
                consultada()
        except urllib.error.URLError as e:
            if isinstance(getattr(e, "reason", None), ConnectionRefusedError) or re.search(
                    r"Name or service|name resolution|No address associated", str(e)):
                no_consultada("Buscador local (SearXNG)", "no responde: arráncalo con ./sabueso.sh arrancar (sabueso.bat arrancar en Windows)")
                return res
            no_consultada(f"Búsqueda {q}", str(e)[:120])
        except Exception as e:  # noqa: BLE001
            no_consultada(f"Búsqueda {q}", str(e)[:120])
        time.sleep(1.2)
    return res


def nombre_linkedin(titulo):
    """«Juan Pérez García - Director - Airbnb | LinkedIn» → («Juan Pérez García», «Director», «Airbnb»)."""
    partes = partes_linkedin(titulo)
    if not partes:
        return None, None, None
    nombre = re.sub(r"\(.*?\)|,.*$", "", partes[0]).strip()
    if not re.fullmatch(r"[^\W\d_]+(?:[ '’.\-][^\W\d_]+){1,4}", nombre):
        return None, None, None
    return nombre, (partes[1] if len(partes) > 1 else None), (partes[2] if len(partes) > 2 else None)


# ---------- patrón de correo ----------
def separaciones(nombre):
    """Posibles (nombre, apellido1, apellido2) de un nombre completo: «María José López Ruiz» es ambiguo."""
    p = [limpio(x) for x in nombre.split() if limpio(x) and limpio(x) not in ("de", "del", "la", "las", "los", "y")]
    if len(p) < 2:
        return []
    opciones = [(p[0], p[1], p[2] if len(p) > 2 else "")]
    if len(p) >= 3:
        opciones.append((p[0] + p[1], p[2], p[3] if len(p) > 3 else ""))
    return opciones


PATRONES = {
    "nombre.apellido": lambda n, a, b: f"{n}.{a}",
    "nombreapellido": lambda n, a, b: f"{n}{a}",
    "inicialapellido": lambda n, a, b: f"{n[0]}{a}",
    "inicial.apellido": lambda n, a, b: f"{n[0]}.{a}",
    "nombre_apellido": lambda n, a, b: f"{n}_{a}",
    "nombre-apellido": lambda n, a, b: f"{n}-{a}",
    "apellido.nombre": lambda n, a, b: f"{a}.{n}",
    "apellidonombre": lambda n, a, b: f"{a}{n}",
    "nombre.inicialapellido": lambda n, a, b: f"{n}.{a[0]}",
    "nombreinicialapellido": lambda n, a, b: f"{n}{a[0]}",
    "nombre": lambda n, a, b: n,
    "inicialapellidoinicial2": lambda n, a, b: f"{n[0]}{a}{b[0]}" if b else None,
    "nombre.apellido1.apellido2": lambda n, a, b: f"{n}.{a}.{b}" if b else None,
    "nombre.apellido1apellido2": lambda n, a, b: f"{n}.{a}{b}" if b else None,
    "inicialapellido1apellido2": lambda n, a, b: f"{n[0]}{a}{b}" if b else None,
}
LEGIBLE = {"nombre.apellido": "nombre.apellido", "nombreapellido": "nombreapellido", "inicialapellido": "napellido (inicial + apellido)",
           "inicial.apellido": "n.apellido", "nombre_apellido": "nombre_apellido", "nombre-apellido": "nombre-apellido",
           "apellido.nombre": "apellido.nombre", "apellidonombre": "apellidonombre", "nombre.inicialapellido": "nombre.a",
           "nombreinicialapellido": "nombrea", "nombre": "nombre", "inicialapellidoinicial2": "napellidoa (inicial, 1.er apellido, inicial del 2.º)",
           "nombre.apellido1.apellido2": "nombre.apellido1.apellido2", "nombre.apellido1apellido2": "nombre.apellido1apellido2",
           "inicialapellido1apellido2": "napellido1apellido2"}


def patron_de(local, nombre):
    """Qué patrón convierte este nombre en esta parte local del correo (o None)."""
    local = limpio_local(local)
    for n, a, b in separaciones(nombre):
        for k, f in PATRONES.items():
            try:
                if f(n, a, b) == local:
                    return k
            except IndexError:
                continue
    return None


def limpio_local(local):
    return sin_tildes(local.lower().split("+")[0])


def estructura(local):
    """Sin nombres: la forma del correo (dos palabras con punto, guion bajo…)."""
    if re.fullmatch(r"[a-z]{2,}\.[a-z]{2,}", local):
        return "nombre.apellido"
    if re.fullmatch(r"[a-z]{2,}_[a-z]{2,}", local):
        return "nombre_apellido"
    if re.fullmatch(r"[a-z]\.[a-z]{3,}", local):
        return "inicial.apellido"
    return None


# ---------- Hunter.io ----------
def hunter():
    if not HUNTER:
        return None
    try:
        req = urllib.request.Request("https://api.hunter.io/v2/domain-search?" + urllib.parse.urlencode(
            {"domain": DOMINIO, "api_key": HUNTER, "limit": 100}), headers={"User-Agent": "Sabueso"})
        with urllib.request.urlopen(req, timeout=40) as r:
            d = json.load(r).get("data") or {}
        consultada()
        return d
    except urllib.error.HTTPError as e:
        no_consultada("Hunter.io", {401: "clave no válida", 429: "límite de consultas del mes agotado"}.get(e.code, f"error {e.code}"))
    except Exception as e:  # noqa: BLE001
        no_consultada("Hunter.io", str(e)[:120])
    return None


# ---------- todo junto ----------
def principal():
    correos = {}  # correo → {"fuentes": set, "urls": [], "nombre": str|None, "cargo": str|None}

    def anota(c, fuente, url=None, nombre=None, cargo=None):
        c = c.lower().strip(".")
        if not del_dominio(c) or len(c) > 80:
            return
        e = correos.setdefault(c, {"fuentes": set(), "urls": [], "nombre": None, "cargo": None})
        e["fuentes"].add(fuente)
        if url and url not in e["urls"]:
            e["urls"].append(url)
        e["nombre"] = e["nombre"] or nombre
        e["cargo"] = e["cargo"] or cargo

    for c in harvester():
        anota(c, "theHarvester")
    web = buscar([f'"@{DOMINIO}"', f'"@{DOMINIO}" email OR correo OR contacto', f'"@{DOMINIO}" filetype:pdf',
                  f'site:{DOMINIO} "@{DOMINIO}"'])
    for u, r in web.items():
        for c in EMAIL_RE.findall(f"{r.get('title') or ''} {r.get('content') or ''}"):
            anota(c, "Búsqueda web", url=u)
    # Empleados: perfiles de LinkedIn que nombran a la empresa
    empleados = {}
    # Los buscadores fallan a ratos con «site:» (bloqueos temporales): si no sale ningún perfil, se
    # reintenta con otras formas de la consulta y, si sigue sin salir nada, se avisa en vez de dar «0 empleados».
    perfiles = {}
    tandas = [[f'site:linkedin.com/in "{BASE}"', f'site:linkedin.com/in "{DOMINIO}"'],
              [f'"{BASE}" linkedin.com/in', f'site:es.linkedin.com/in "{BASE}"', f'"{BASE}" LinkedIn perfil profesional']]
    for n, tanda in enumerate(tandas):
        if n:
            log("LinkedIn: ningún perfil en la primera tanda; se reintenta con otras consultas")
            time.sleep(5)
        perfiles.update(buscar(tanda))
        if any("linkedin.com/in/" in u for u in perfiles):
            break
    else:
        no_consultada("Empleados en LinkedIn", "el buscador no devolvió ningún perfil esta vez (suele ser un bloqueo "
                      "temporal de los buscadores): vuelve a lanzar «Correos y empleados» más tarde")
        avisos.append("Empleados: el buscador no devolvió perfiles de LinkedIn esta vez. No significa que no haya: "
                      "suele ser un bloqueo temporal; vuelve a lanzar la búsqueda más tarde.")
    for u, r in perfiles.items():
        if "linkedin.com/in/" not in u:
            continue
        nombre, cargo, empresa = nombre_linkedin(r.get("title"))
        texto = f"{r.get('title') or ''} {r.get('content') or ''}"
        if not nombre or limpio(BASE) not in limpio(texto):
            continue
        k = limpio(nombre)
        if k not in empleados:
            empleados[k] = {"nombre": nombre, "cargo": cargo, "empresa": empresa, "url": u, "texto": (r.get("content") or "")[:400],
                            "fuente": "LinkedIn (buscador)"}
    h = hunter()
    patron_hunter = None
    if h:
        patron_hunter = h.get("pattern")
        for e in h.get("emails") or []:
            nombre = " ".join(x for x in (e.get("first_name"), e.get("last_name")) if x) or None
            anota(e.get("value", ""), "Hunter.io", url=next((s.get("uri") for s in e.get("sources") or [] if s.get("uri")), None),
                  nombre=nombre, cargo=e.get("position"))
            if nombre and limpio(nombre) not in empleados and len(nombre.split()) >= 2:
                empleados[limpio(nombre)] = {"nombre": nombre, "cargo": e.get("position"), "url": None, "fuente": "Hunter.io",
                                             "correo": e.get("value", "").lower()}
    # Patrón: con nombres conocidos (empleados y nombres que da Hunter) y, si no, por la forma de los correos
    personales = {c: e for c, e in correos.items() if not GENERICOS.match(c.split("@")[0])}
    votos, ejemplos = Counter(), {}
    for c, e in personales.items():
        local = c.split("@")[0]
        candidatos = [e["nombre"]] if e.get("nombre") else []
        candidatos += [x["nombre"] for x in empleados.values()]
        for nombre in candidatos:
            p = patron_de(local, nombre) if nombre else None
            if p:
                votos[p] += 1
                ejemplos.setdefault(p, []).append(c)
                e["nombre"] = e["nombre"] or nombre
                break
    base = "nombres"
    if not votos:
        base = "forma"
        for c in personales:
            p = estructura(limpio_local(c.split("@")[0]))
            if p:
                votos[p] += 1
                ejemplos.setdefault(p, []).append(c)
    patron, apoyo = (votos.most_common(1)[0] if votos else (None, 0))
    if patron_hunter and not patron:
        patron, apoyo, base = "hunter", 1, "hunter"
    fiable = (base == "nombres" and apoyo >= 2) or (base == "forma" and apoyo >= 3) or base == "hunter"

    def deducir(nombre):
        if not patron or not fiable:
            return None
        if patron == "hunter":
            sep = separaciones(nombre)
            if not sep:
                return None
            n, a, _ = sep[0]
            local = patron_hunter.replace("{first}", n).replace("{last}", a).replace("{f}", n[0]).replace("{l}", a[0])
            return None if "{" in local else f"{local}@{DOMINIO}"
        sep = separaciones(nombre)
        if not sep:
            return None
        try:
            local = PATRONES[patron](*sep[0])
        except IndexError:
            return None
        return f"{local}@{DOMINIO}" if local else None

    items = []
    # 1) Resumen: correos y patrón
    txt = [f"{len(correos)} correos del dominio ({len(personales)} personales, {len(correos) - len(personales)} genéricos) "
           f"y {len(empleados)} empleados encontrados."]
    if patron:
        legible = patron_hunter if patron == "hunter" else LEGIBLE.get(patron, patron)
        if base == "nombres":
            txt.append(f"Patrón de correo: {legible}@{DOMINIO} (cuadra con {apoyo} correos y sus nombres: "
                       f"{', '.join(ejemplos.get(patron, [])[:4])})" + ("" if fiable else ". Solo 1 ejemplo: poco fiable."))
        elif base == "forma":
            txt.append(f"Patrón probable: {legible}@{DOMINIO} (por la forma de {apoyo} correos; sin nombres para confirmarlo)"
                       + ("" if fiable else ". Pocos ejemplos: poco fiable."))
        else:
            txt.append(f"Patrón según Hunter.io: {patron_hunter}@{DOMINIO}")
        otros = [f"{LEGIBLE.get(k, k)} ({n})" for k, n in votos.most_common()[1:4]]
        if otros:
            txt.append("Otros patrones vistos: " + ", ".join(otros))
    else:
        txt.append("No se ha podido deducir el patrón de los correos.")
    if correos:
        txt.append("\nCorreos encontrados:")
        for c, e in sorted(correos.items(), key=lambda kv: (GENERICOS.match(kv[0].split("@")[0]) is not None, kv[0])):
            extra = " · ".join(x for x in (e.get("nombre"), e.get("cargo")) if x)
            txt.append(f"  · {c} ({', '.join(sorted(e['fuentes']))})" + (f" · {extra}" if extra else ""))
    ents, rels, pistas = [entidad("dominio", DOMINIO)], [], []
    for c, e in correos.items():
        ents.append(entidad("correo", c, generico=bool(GENERICOS.match(c.split("@")[0])) or None))
        rels.append(relacion(f"correo:{c}", ID, "de_dominio", fuentes=sorted(e["fuentes"])))
        if e.get("nombre"):
            ents.append(entidad("persona", e["nombre"]))
            rels.append(relacion(f"correo:{c}", f"persona:{e['nombre']}", "correo_de"))
        if len(pistas) < 40:
            pistas.append({"tipo": "correo", "valor": c, "motivo": "Correo publicado del dominio (" + ", ".join(sorted(e["fuentes"])) + ")",
                           "relacion": (f"Correo de {e['nombre']}" if e.get("nombre") else
                                        "Correo genérico de la empresa" if GENERICOS.match(c.split("@")[0]) else
                                        "Correo publicado del dominio"),
                           "cargo": e.get("cargo"), "organizacion": DOMINIO,
                           "fuente": (e.get("urls") or [None])[0]})
    items.append(item("dato", f"{DOMINIO} · correos" + (f" · patrón {LEGIBLE.get(patron, patron_hunter)}" if patron and fiable else ""),
                      "\n".join(txt), confianza=80 if correos else 50, pistas=pistas,
                      publicado_por="Fuentes públicas (theHarvester, buscadores" + (", Hunter.io" if h else "") + ")",
                      datos={"resumen": True, "patron": patron if patron != "hunter" else patron_hunter, "patron_base": base,
                             "patron_apoyo": apoyo, "patron_fiable": fiable, "correos": {c: {**e, "fuentes": sorted(e["fuentes"])}
                                                                                         for c, e in correos.items()},
                             "entidades": ents, "relaciones": rels}))
    # 2) Cada página donde se publica un correo (con captura como evidencia)
    por_url = {}
    for c, e in correos.items():
        for u in e["urls"][:2]:
            por_url.setdefault(u, []).append(c)
    for u, cs in list(por_url.items())[:25]:
        r = web.get(u) or {}
        items.append(item("dato", f"Correos de {DOMINIO} publicados en {urllib.parse.urlparse(u).netloc}: {', '.join(cs[:4])}",
                          (r.get("content") or "")[:500], url=u, fuentes=[u] + ([f"Búsqueda: {r['consulta']}"] if r.get("consulta") else []),
                          confianza=70, publicado_por=f"Autor o administrador de {urllib.parse.urlparse(u).netloc}",
                          pistas=[{"tipo": "correo", "valor": c, "motivo": "Publicado en esta página", "fuente": u,
                                   "relacion": (f"Correo de {correos[c]['nombre']}" if correos[c].get("nombre")
                                                else "Correo publicado del dominio"),
                                   "cargo": correos[c].get("cargo"), "organizacion": DOMINIO} for c in cs],
                          datos={"correos": cs, "entidades": [entidad("correo", c) for c in cs],
                                 "relaciones": [relacion(f"correo:{c}", f"web:{u}", "publicado_en") for c in cs]}))
    # 3) Empleados, con su correo encontrado o deducido
    conocidos = {limpio(e["nombre"]): c for c, e in correos.items() if e.get("nombre")}
    deducidos = 0
    for k, emp in list(empleados.items())[:40]:
        nombre = emp["nombre"]
        pistas = [{"tipo": "nombre", "valor": nombre, "motivo": f"Empleado de {DOMINIO} según {emp['fuente']}",
                   "relacion": emp.get("cargo") and f"Empleado ({emp['cargo']})" or "Empleado",
                   "cargo": emp.get("cargo"), "organizacion": emp.get("empresa") or DOMINIO,
                   "fuente": emp.get("url"), "segun": emp["fuente"]}]
        ents = [entidad("persona", nombre, cargo=emp.get("cargo"))]
        rels = [relacion(f"persona:{nombre}", ID, "trabaja_en", cargo=emp.get("cargo"), segun=emp["fuente"])]
        correo = emp.get("correo") or conocidos.get(k)
        detalle = [f"Cargo: {emp['cargo']}" if emp.get("cargo") else None,
                   f"Empresa en el perfil: {emp['empresa']}" if emp.get("empresa") else None, emp.get("texto")]
        if correo:
            detalle.append(f"Correo encontrado: {correo}")
            pistas.append({"tipo": "correo", "valor": correo, "motivo": "Correo publicado de esta persona",
                           "relacion": f"Correo de {nombre}", "cargo": emp.get("cargo"), "organizacion": DOMINIO,
                           "fuente": ((correos.get(correo) or {}).get("urls") or [emp.get("url")])[0]})
            rels.append(relacion(f"correo:{correo}", f"persona:{nombre}", "correo_de"))
        else:
            d = deducir(nombre)
            if d:
                deducidos += 1
                detalle.append(f"Correo probable: {d} (deducido del patrón; SIN COMPROBAR)")
                pistas.append({"tipo": "correo", "valor": d, "motivo": "Deducido del patrón del dominio: sin comprobar",
                               "relacion": f"Posible correo de {nombre} (deducido, sin comprobar)",
                               "cargo": emp.get("cargo"), "organizacion": DOMINIO})
                ents.append(entidad("correo", d, deducido=True))
                rels.append(relacion(f"correo:{d}", f"persona:{nombre}", "posible_correo_de", deducido=True))
        items.append(item("perfil", f"Empleado: {nombre}" + (f" · {emp['cargo']}" if emp.get("cargo") else ""),
                          "\n".join(x for x in detalle if x), url=emp.get("url"), confianza=55 if emp.get("url") else 50,
                          publicado_por="Titular del perfil de LinkedIn" if emp.get("url") else "Hunter.io",
                          pistas=pistas, datos={"persona": {"nombre": nombre, "cargo": emp.get("cargo")}, "nombre": nombre,
                                                "entidades": ents, "relaciones": rels}))
    avisos.append(f"{len(correos)} correos, {len(empleados)} empleados, {deducidos} correos deducidos del patrón.")
    if not HUNTER:
        avisos.append("Hunter.io no se usa: añade su clave en Conexiones (h8mail) para tener también su lista de correos y patrón.")
    if empleados and not fiable:
        avisos.append("No se proponen correos para los empleados: hacen falta al menos 2 correos que confirmen el patrón.")
    if len(empleados) > 40:
        avisos.append(f"Se muestran 40 empleados de {len(empleados)}.")
    return items


try:
    emitir(H, principal(), avisos)
except Exception as e:  # noqa: BLE001
    log(f"Error: {e!r}")
    emitir(H, avisos=avisos, error=f"Fallo inesperado: {e}"[:400])
