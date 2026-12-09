"""Búsqueda de empresas: registro mercantil (BORME), directorios de empresas y OpenCorporates.

Uso: run.py empresa "<denominación o CIF>" ['<json>']
La fuente llega en SABUESO_FUENTE:
  borme          Busca los BORME donde sale la empresa (buscador local SearXNG), descarga los PDF de
                 boe.es y lee sus asientos: constitución, domicilio, objeto, capital, nombramientos y ceses.
  directorios    Fichas de la empresa en directorios (infocif, empresia, librebor…): CIF, nombre y web
                 oficial. Comprueba el CIF con su dígito de control y en VIES (censo de IVA europeo).
  opencorporates La API de OpenCorporates (necesita token): datos registrales y cargos.

Cada ficha lleva en datos.entidades y datos.relaciones los nodos y aristas para el grafo:
empresa, persona, dominio y sus relaciones (administrador_de, apoderado_de, socio_unico_de, web_de…).
"""
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter

sys.path.insert(0, "/app")
from sabueso_out import consultada, emitir, entidad, item, log, no_consultada, relacion  # noqa: E402
import borme  # noqa: E402

FUENTES = {"borme": "Registro mercantil (BORME)", "directorios": "Directorios de empresas",
           "opencorporates": "OpenCorporates", "redes": "Redes sociales de la empresa",
           "sanciones": "Listas de sanciones (UE, ONU, OFAC)"}
FUENTE = os.environ.get("SABUESO_FUENTE", "borme")
H = FUENTES.get(FUENTE, "Empresa")
SEARXNG = os.environ.get("SEARXNG_URL", "http://sabueso-searxng:8080").rstrip("/")
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
MAX_PDF = 15
DIRECTORIOS = ("infocif.es", "empresia.es", "librebor.me", "datoscif.es", "einforma.com", "axesor.es",
               "infoempresa.com", "iberinform.es", "eleconomista.es", "expansion.com", "guiaempresas.universia.es",
               "empresite.eleconomista.es", "paginasamarillas.es", "infonif.economia3.com")
# Webs que nunca son la web oficial de una empresa
NO_OFICIAL = DIRECTORIOS + ("boe.es", "linkedin.com", "facebook.com", "instagram.com", "x.com", "twitter.com",
                            "youtube.com", "wikipedia.org", "google.com", "bing.com", "tiktok.com", "gob.es",
                            "europa.eu", "opencorporates.com", "dnb.com", "kompass.com", "glassdoor.es",
                            "indeed.com", "infojobs.net", "trustpilot.com", "yelp.es", "tripadvisor.es")

# ---------- entrada ----------
# Las listas de sanciones también se consultan desde la búsqueda por nombre (personas).
TIPO = sys.argv[1] if len(sys.argv) > 1 else ""
if len(sys.argv) < 3 or TIPO not in ("empresa", "nombre") or (TIPO == "nombre" and FUENTE != "sanciones"):
    emitir(H, error="Uso: run.py empresa <denominación o CIF> [json]")
    sys.exit(2)
ENTRADA = " ".join(sys.argv[2].split())
CIF_RE = re.compile(r"\b([ABCDEFGHJNPQRSUVW])[-\s.]?(\d{7})[-\s.]?([0-9A-J])\b")


def cif_valido(cif):
    """Dígito o letra de control del CIF español."""
    m = re.fullmatch(r"([ABCDEFGHJNPQRSUVW])(\d{7})([0-9A-J])", cif or "")
    if not m:
        return False
    d = m.group(2)
    suma = sum(int(d[i]) for i in (1, 3, 5))
    for i in (0, 2, 4, 6):
        x = int(d[i]) * 2
        suma += x // 10 + x % 10
    digito = (10 - suma % 10) % 10
    letra = "JABCDEFGHI"[digito]
    ctrl, tipo = m.group(3), m.group(1)
    if tipo in "PQRSNW":
        return ctrl == letra
    if tipo in "ABEH":
        return ctrl == str(digito)
    return ctrl in (str(digito), letra)


m = CIF_RE.fullmatch(ENTRADA.upper().replace(" ", "")) if len(ENTRADA) <= 12 and TIPO == "empresa" else None
CIF = "".join(m.groups()) if m else None
NOMBRE = None if CIF else ENTRADA
avisos = []


# ---------- utilidades de red ----------
def pedir(url, timeout=40, accept="*/*", cabeceras=None):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": accept, **(cabeceras or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def searxng(q):
    url = f"{SEARXNG}/search?" + urllib.parse.urlencode(
        {"q": q, "format": "json", "language": "es-ES", "safesearch": 0})
    return json.loads(pedir(url, accept="application/json"))


def buscar(consultas):
    """Lanza las consultas en SearXNG. Devuelve {url: resultado} y apunta la cobertura."""
    res = {}
    for q in consultas:
        for intento in range(2):
            try:
                r = searxng(q)
                for x in r.get("results", []):
                    u = x.get("url") or ""
                    p = urllib.parse.urlparse(u)
                    if p.scheme in ("http", "https") and "." in p.netloc and u not in res:
                        res[u] = {**x, "consulta": q}
                caidos = {e[0] for e in r.get("unresponsive_engines", []) if e}
                if not r.get("results") and caidos:
                    no_consultada(f"Búsqueda {q}", "no respondieron " + ", ".join(sorted(caidos)))
                else:
                    consultada()
                break
            except urllib.error.URLError as e:
                log(f"{q}: {e}")
                if isinstance(getattr(e, "reason", None), ConnectionRefusedError) or re.search(
                    r"Name or service|name resolution|No address associated", str(e)):
                    emitir(H, error="El buscador local (SearXNG) no responde. Arráncalo con ./sabueso.sh arrancar (sabueso.bat arrancar en Windows) "
                                    "y vuelve a intentarlo.")
                    sys.exit(0)
                if intento:
                    no_consultada(f"Búsqueda {q}", str(e)[:120])
                time.sleep(3)
            except Exception as e:  # noqa: BLE001
                log(f"{q}: {e}")
                if intento:
                    no_consultada(f"Búsqueda {q}", str(e)[:120])
                time.sleep(3)
        time.sleep(1.2)
    return res


def dominio_de(url):
    return urllib.parse.urlparse(url).netloc.lower().split(":")[0].removeprefix("www.")


def termina(d, lista):
    return any(d == x or d.endswith("." + x) for x in lista)


def menciona(texto, nombre):
    """¿Aparece la empresa en el texto? Compara sin tildes, puntos ni forma jurídica."""
    n = borme.nucleo(nombre)
    return bool(n) and re.search(rf"(?<![A-Z0-9]){re.escape(n)}(?![A-Z0-9])", borme.normal(texto)) is not None


def cifs_en(texto):
    return [c for c in ("".join(m.groups()) for m in CIF_RE.finditer((texto or "").upper())) if cif_valido(c)]


def id_empresa(nombre):
    return f"empresa:{borme.normal(nombre)}"


def ent_empresa(nombre, **props):
    return entidad("empresa", borme.normal(nombre), nombre=nombre, **props)


def tipo_relacion(cargo):
    c = borme.sin_tildes(cargo).lower()
    if "socio" in c:
        return "socio_unico_de"
    if c.startswith(("apo", "apod")):
        return "apoderado_de"
    if "liquid" in c:
        return "liquidador_de"
    if "aud" in c:
        return "auditor_de"
    if c.startswith(("adm", "adm.")):
        return "administrador_de"
    if any(x in c for x in ("cons", "presid", "secre", "vice", "miem", "mie.")):
        return "consejero_de"
    return "cargo_en"


# Abreviaturas de cargos del BORME → texto legible para las pistas
CARGOS_LEGIBLES = [
    (r"adm\.?\s*unic", "Administrador único"), (r"adm\.?\s*solid", "Administrador solidario"),
    (r"adm\.?\s*manc", "Administrador mancomunado"), (r"cons\.?\s*del", "Consejero delegado"),
    (r"presid", "Presidente"), (r"vicepres", "Vicepresidente"), (r"secre", "Secretario"),
    (r"vsecr|vicesecr", "Vicesecretario"), (r"consej|^cons\b|miem", "Consejero"), (r"apo", "Apoderado"),
    (r"liquid", "Liquidador"), (r"aud", "Auditor"), (r"socio", "Socio único"), (r"^adm", "Administrador"),
]


def cargo_legible(cargo):
    c = borme.sin_tildes(cargo or "").lower().strip()
    for patron, texto in CARGOS_LEGIBLES:
        if re.search(patron, c):
            return texto
    return (cargo or "").strip() or "Cargo"


def persona_o_empresa(nombre_borme, cargo=None, empresa=None, url=None, fecha=None, hasta=None, segun="BORME"):
    """Un cargo puede ser una persona o otra sociedad (administrador persona jurídica).

    La pista lleva su contexto: qué cargo tiene, en qué empresa, desde cuándo y dónde se publicó."""
    ctx = {"relacion": cargo_legible(cargo) if cargo else None, "cargo": cargo_legible(cargo) if cargo else None,
           "organizacion": empresa,
           "fuente": url, "fecha": fecha, "hasta": hasta, "segun": segun}
    ctx = {k: v for k, v in ctx.items() if v}
    if cargo and hasta:
        ctx["relacion"] += " (cesado)"
    if borme.es_sociedad(nombre_borme):
        return ent_empresa(nombre_borme), {"tipo": "empresa", "valor": nombre_borme,
                                           "motivo": f"Sociedad con cargo en la empresa ({segun})", **ctx}
    legible = borme.nombre_persona(nombre_borme)
    return (entidad("persona", legible, borme=nombre_borme),
            {"tipo": "nombre", "valor": legible,
             "motivo": f"Cargo en el {segun} como «{nombre_borme}» (revisa nombre y apellidos)", **ctx})


# ---------- Fuente: BORME ----------
PDF_RE = re.compile(r"boe\.es/borme/dias/(\d{4})/(\d{2})/(\d{2})/pdfs/(BORME-([ABC])-\d{4}-\d+-\d+)\.pdf", re.I)
HTML_RE = re.compile(r"boe\.es/(?:diario_borme/txt\.php\?id=|borme/dias/.+?/)(BORME-([ABC])-\d{4}-\d+-\d+)", re.I)


def fuente_borme():
    nombres = [NOMBRE] if NOMBRE else []
    if CIF:  # con CIF, primero se averigua la denominación en los directorios
        res = buscar([f'"{CIF}"', f'"{CIF}" empresa'])
        cuenta = Counter()
        for u, r in res.items():
            texto = f"{r.get('title') or ''} {r.get('content') or ''}"
            if CIF not in texto.upper().replace("-", "").replace(" ", ""):
                continue
            # En los directorios, el título de la ficha empieza por la denominación: «ACME SL - Informe…»
            titulo = re.split(r"\s+[-–|:]\s+", r.get("title") or "")[0].strip()
            if termina(dominio_de(u), DIRECTORIOS) and borme.es_sociedad(titulo):
                cuenta[borme.normal(titulo)] += 2
            for cand in re.findall(r"([A-ZÑ0-9][A-ZÑ0-9 ,.&'-]{2,80}?\b(?:S\.?L\.?U?|S\.?A\.?U?|SLL|SLP))\b",
                                   borme.sin_tildes(texto).upper()):
                if borme.nucleo(cand):
                    cuenta[borme.normal(cand)] += 1
        if not cuenta:
            return [], [f"No se encontró qué empresa tiene el CIF {CIF}. Prueba a buscar por su denominación."]
        nombres = [cuenta.most_common(1)[0][0]]
        avisos.append(f"El CIF {CIF} corresponde (según los directorios) a: {', '.join(nombres)}.")
    nucleos = {borme.nucleo(n) for n in nombres}
    qs = []
    for n in nombres:
        qs += [f'"{n}" site:boe.es borme', f'"{borme.nucleo(n)}" BORME']
    res = buscar(qs)
    pdfs, otros = {}, {}
    for u, r in res.items():
        mp = PDF_RE.search(u)
        if mp:
            pdfs[u] = {"fecha": f"{mp.group(3)}/{mp.group(2)}/{mp.group(1)}", "id": mp.group(4),
                       "seccion": mp.group(5).upper(), "r": r}
        elif HTML_RE.search(u) and any(menciona(f"{r.get('title')} {r.get('content')}", n) for n in nombres):
            otros[u] = r
    a_leer = [x for x in sorted(pdfs.items(), key=lambda kv: kv[1]["id"], reverse=True) if x[1]["seccion"] == "A"]
    # Los PDF de la Sección C (anuncios: juntas, fusiones…) no se leen: se dejan como fichas si los mencionan.
    for u, p in pdfs.items():
        if p["seccion"] != "A" and menciona(f"{p['r'].get('title')} {p['r'].get('content')}", nombres[0]):
            otros[u] = p["r"]
    avisos.append(f"{len(qs)} búsquedas en el buscador local: {len(res)} resultados, {len(a_leer)} PDF de actos "
                  f"inscritos (Sección Primera) y {len(otros)} anuncios.")
    if len(a_leer) > MAX_PDF:
        avisos.append(f"Se leen los {MAX_PDF} BORME más recientes de {len(a_leer)}.")
    asientos = []
    for u, p in a_leer[:MAX_PDF]:
        try:
            lineas = borme.texto_pdf(pedir(u, timeout=60, accept="application/pdf"))
            consultada()
        except Exception as e:  # noqa: BLE001
            no_consultada(f"BORME {p['id']}", str(e)[:150])
            continue
        n_asientos = 0
        for a in borme.asientos(lineas):
            n_asientos += 1
            d = borme.analizar(a)
            if borme.nucleo(d["empresa"]) in nucleos or (d.get("nueva_denominacion")
                                                       and borme.nucleo(d["nueva_denominacion"]) in nucleos):
                asientos.append({**d, "fecha": p["fecha"], "id": p["id"], "url": u})
        log(f"{p['id']}: {n_asientos} asientos leídos")
        time.sleep(0.5)
    items = []
    # Del más antiguo al más reciente: así el último domicilio y los cargos vigentes salen bien.
    asientos.sort(key=lambda a: (a["fecha"][6:] + a["fecha"][3:5] + a["fecha"][:2], int(a["numero"])))
    vistos = set()
    asientos = [a for a in asientos if (a["id"], a["numero"]) not in vistos and not vistos.add((a["id"], a["numero"]))]
    principal = asientos[-1]["empresa"] if asientos else nombres[0]
    id_emp = id_empresa(principal)
    cargos = {}  # (cargo, persona) → {desde, hasta, vigente}
    resumen_datos = {}
    ents_total, rels_total = [ent_empresa(principal)], []
    if CIF:
        ents_total[0]["cif"] = CIF
    for a in asientos:
        ents, rels, pistas = [ent_empresa(a["empresa"])], [], []
        if borme.normal(a["empresa"]) != borme.normal(principal):
            rels.append(relacion(id_empresa(a["empresa"]), id_emp, "antes_llamada", fecha=a["fecha"]))
        lineas = []
        for c in a["cargos"]:
            ent, pista = persona_o_empresa(c["persona"], c["cargo"] if c["tipo"] == "nombramiento" else None,
                                           a["empresa"], a["url"], a["fecha"])
            if c["tipo"] != "nombramiento":
                pista.update(relacion=f"Cese como {cargo_legible(c['cargo']).lower()}", cargo=cargo_legible(c["cargo"]),
                             organizacion=a["empresa"], fuente=a["url"], fecha=a["fecha"])
            ents.append(ent)
            if pista["valor"] not in {p["valor"] for p in pistas}:
                pistas.append(pista)
            tipo = tipo_relacion(c["cargo"])
            rels.append(relacion(ent["id"], id_empresa(a["empresa"]), tipo, cargo=c["cargo"], acto=c["tipo"],
                                 fecha=a["fecha"], fuente=a["id"]))
            k = (c["cargo"], c["persona"])
            if c["tipo"] == "nombramiento":
                cargos[k] = {**cargos.get(k, {}), "cargo": c["cargo"], "persona": c["persona"], "ent": ent["id"],
                             "tipo": tipo, "desde": cargos.get(k, {}).get("desde") or a["fecha"], "hasta": None}
            else:
                cargos[k] = {**cargos.get(k, {"cargo": c["cargo"], "persona": c["persona"], "ent": ent["id"],
                                                  "tipo": tipo}), "hasta": a["fecha"]}
            lineas.append(f"{'Nombramiento' if c['tipo'] == 'nombramiento' else 'Cese'} · {c['cargo']}: {c['persona']}")
        for k in ("domicilio", "objeto", "capital", "hoja", "situacion", "concurso", "web", "comienzo"):
            if a.get(k):
                resumen_datos[k] = a[k]
                resumen_datos[k + "_fecha"] = a["fecha"]
        if a.get("constitucion"):
            resumen_datos["constitucion"] = a["fecha"]
        if a.get("nueva_denominacion"):
            pistas.append({"tipo": "empresa", "valor": a["nueva_denominacion"].title(),
                           "motivo": "Nueva denominación de la empresa (BORME)",
                           "relacion": f"Nuevo nombre de {a['empresa']}", "fuente": a["url"], "fecha": a["fecha"]})
            rels.append(relacion(id_empresa(a["empresa"]), id_empresa(a["nueva_denominacion"]), "ahora_llamada",
                                 fecha=a["fecha"]))
            ents.append(ent_empresa(a["nueva_denominacion"]))
        detalle = [f"Actos: {', '.join(a['actos'])}."]
        if a.get("domicilio"):
            detalle.append(f"Domicilio: {a['domicilio']}")
        if a.get("capital"):
            detalle.append(f"Capital: {a['capital']}")
        if a.get("objeto"):
            detalle.append(f"Objeto social: {a['objeto'][:400]}")
        detalle += lineas
        if a.get("situacion"):
            detalle.append(f"⚠ {a['situacion']}")
        detalle.append(f"\nTexto del asiento nº {a['numero']}: {a['texto'][:1500]}")
        ents_total += ents
        rels_total += rels
        items.append(item("boletin", f"BORME {a['fecha']} · {a['empresa']}: {', '.join(a['actos'][:4])}",
                          "\n".join(detalle), url=a["url"], fuentes=[a["url"]],
                          publicado_por="Registro Mercantil (Boletín Oficial del Registro Mercantil)",
                          confianza=90, pistas=pistas,
                          datos={"fuente": "borme", "borme": a["id"], "fecha": a["fecha"], "asiento": a["numero"],
                                 "empresa": a["empresa"], "actos": a["actos"], "cargos": a["cargos"],
                                 "entidades": ents, "relaciones": rels}))
    if asientos:
        vig = [c for c in cargos.values() if not c.get("hasta")]
        ant = [c for c in cargos.values() if c.get("hasta")]
        txt = [f"Primera publicación encontrada: {asientos[0]['fecha']} · última: {asientos[-1]['fecha']} "
               f"({len(asientos)} asientos en el BORME)."]
        if resumen_datos.get("constitucion"):
            txt.append(f"Constitución publicada el {resumen_datos['constitucion']}.")
        for k, rot in (("domicilio", "Domicilio"), ("objeto", "Objeto social"), ("capital", "Capital"),
                       ("hoja", "Hoja registral"), ("web", "Web declarada"), ("situacion", "Situación"),
                       ("concurso", "Situación concursal")):
            if resumen_datos.get(k):
                txt.append(f"{rot}: {resumen_datos[k][:400]} (BORME {resumen_datos[k + '_fecha']})")
        if vig:
            txt.append("\nCargos vigentes (según lo publicado que se ha encontrado):")
            txt += [f"  · {c['cargo']}: {c['persona']} (desde {c.get('desde') or '?'})" for c in vig]
        if ant:
            txt.append("\nCargos anteriores:")
            txt += [f"  · {c['cargo']}: {c['persona']} ({c.get('desde') or '?'} → {c['hasta']})" for c in ant]
        txt.append("\nOjo: solo se leen los BORME que encuentra el buscador. Puede faltar algún acto; "
                   "contrástalo con las búsquedas preparadas (BOE, librebor).")
        pistas = []
        url_de = {}
        for a in asientos:
            for c in a["cargos"]:
                url_de.setdefault((c["cargo"], c["persona"]), a["url"])
        for c in vig + ant:
            _, p = persona_o_empresa(c["persona"], c["cargo"], principal, url_de.get((c["cargo"], c["persona"])),
                                     c.get("desde"), c.get("hasta"))
            if p["valor"] not in {x["valor"] for x in pistas}:
                pistas.append(p)
        web = resumen_datos.get("web")
        url_de_web = next((x["url"] for x in reversed(asientos) if x.get("web")), None)
        if web:
            d = dominio_de(web if "://" in web else "http://" + web)
            if "." in d:
                pistas.append({"tipo": "dominio", "valor": d, "motivo": "Web declarada en el BORME",
                               "relacion": "Web oficial declarada en el BORME", "organizacion": principal,
                               "fuente": url_de_web, "fecha": resumen_datos.get("web_fecha")})
                ents_total.append(entidad("dominio", d))
                rels_total.append(relacion(id_emp, f"dominio:{d}", "web_de"))
        items.insert(0, item("registro", f"{principal} · registro mercantil", "\n".join(txt), confianza=92,
                             publicado_por="Registro Mercantil (BORME)", pistas=pistas,
                             fuentes=sorted({a["url"] for a in asientos}),
                             datos={"fuente": "borme", "resumen": True, "empresa": principal, "cif": CIF,
                                    **{k: v for k, v in resumen_datos.items() if not k.endswith("_fecha")},
                                    "cargos": [{k: v for k, v in c.items() if k != "ent"} for c in cargos.values()],
                                    "entidades": _unicas(ents_total), "relaciones": rels_total}))
    for u, r in list(otros.items())[:15]:
        items.append(item("boletin", f"Anuncio en el BORME: {(r.get('title') or '')[:150]}", (r.get("content") or "")[:600],
                          url=u, fuentes=[u, f"Búsqueda: {r['consulta']}"], confianza=70,
                          publicado_por="Boletín Oficial del Registro Mercantil",
                          datos={"fuente": "borme", "anuncio": True,
                                 "entidades": [ent_empresa(principal)], "relaciones": []}))
    if pdfs and not asientos:
        avisos.append("Se leyeron los BORME encontrados, pero ninguno tiene un asiento con esa denominación exacta. "
                      "Revisa cómo está escrita (con o sin «SL») o usa las búsquedas preparadas.")
    return items, []


def _unicas(ents):
    vistas = {}
    for e in ents:
        vistas[e["id"]] = {**vistas.get(e["id"], {}), **e}
    return list(vistas.values())


# ---------- Fuente: directorios ----------
def vies(cif):
    """Comprueba en VIES (Comisión Europea) si el CIF está dado de alta en el censo de IVA intracomunitario."""
    try:
        r = json.loads(pedir(f"https://ec.europa.eu/taxation_customs/vies/rest-api/ms/ES/vat/{cif}",
                             timeout=30, accept="application/json"))
        consultada()
        return r
    except Exception as e:  # noqa: BLE001
        no_consultada("VIES (censo de IVA europeo)", str(e)[:150])
        return None


def fuente_directorios():
    items = []
    qs = [f'"{CIF}"', f'"{CIF}" CIF'] if CIF else []
    if NOMBRE:
        qs += [f'"{NOMBRE}" CIF', f'"{borme.nucleo(NOMBRE)}" site:infocif.es', f'"{borme.nucleo(NOMBRE)}" site:empresia.es',
               f'"{borme.nucleo(NOMBRE)}" site:librebor.me', f'"{borme.nucleo(NOMBRE)}" web oficial',
               f'"{borme.nucleo(NOMBRE)}"']
    res = buscar(qs)
    cifs, nombres, webs = Counter(), Counter(), Counter()
    fichas = []
    for u, r in res.items():
        d = dominio_de(u)
        texto = f"{r.get('title') or ''} {r.get('content') or ''}"
        habla = (NOMBRE and menciona(texto, NOMBRE)) or (CIF and CIF in texto.upper().replace("-", ""))
        if not habla:
            continue
        encontrados = cifs_en(texto)
        if termina(d, DIRECTORIOS):
            for c in encontrados:
                cifs[c] += 1
            nombre = re.split(r"\s+[-–|:]\s+", r.get("title") or "")[0].strip()
            if nombre and (not NOMBRE or menciona(nombre, NOMBRE)):
                nombres[nombre] += 1
            fichas.append((u, r, d, encontrados))
        elif not termina(d, NO_OFICIAL) and NOMBRE:
            # ¿Es la web de la empresa? El dominio contiene el nombre (sin espacios ni forma jurídica).
            n = re.sub(r"[^a-z0-9]", "", borme.sin_tildes(borme.nucleo(NOMBRE)).lower())
            base = re.sub(r"[^a-z0-9]", "", d.rsplit(".", 1)[0])
            if n and len(n) >= 4 and (n in base or (len(base) >= 4 and base in n)):
                webs[d] += 1
    for u, r, d, encontrados in fichas[:25]:
        titulo = (r.get("title") or "")[:150]
        pistas = []
        datos = {"fuente": "directorios", "dominio": d, "consulta": r["consulta"], "cifs": encontrados,
                 "entidades": [], "relaciones": []}
        if NOMBRE:
            datos["entidades"].append(ent_empresa(NOMBRE, **({"cif": encontrados[0]} if len(encontrados) == 1 else {})))
        items.append(item("registro_mercantil", f"Ficha en {d}: {titulo}",
                          (r.get("content") or "")[:600] + (f"\nCIF en la ficha: {', '.join(encontrados)}" if encontrados else ""),
                          url=u, fuentes=[u, f"Búsqueda: {r['consulta']}"], confianza=60 + (10 if encontrados else 0),
                          publicado_por=f"Directorio de empresas {d} (copia datos del BORME)", pistas=pistas, datos=datos))
    # Resumen: CIF más repetido, denominación y web probable.
    cif = CIF or (cifs.most_common(1)[0][0] if cifs else None)
    nombre = NOMBRE or (nombres.most_common(1)[0][0] if nombres else None)
    txt, pistas, ents, rels = [], [], [], []
    if cif:
        valido = cif_valido(cif)
        txt.append(f"CIF: {cif}" + ("" if CIF else f" (aparece en {cifs[cif]} fichas de directorios)")
                   + (" · dígito de control correcto" if valido else " · ⚠ el dígito de control NO cuadra"))
        if len(cifs) > 1 and not CIF:
            txt.append("Otros CIF en los resultados: " + ", ".join(f"{c} ({n})" for c, n in cifs.most_common(5)[1:]))
        v = vies(cif) if valido else None
        if v is not None:
            if v.get("isValid") or v.get("valid"):
                txt.append("VIES: CIF dado de alta en el censo de operadores intracomunitarios (IVA europeo).")
            else:
                txt.append("VIES: no está en el censo de operadores intracomunitarios (no significa que no exista: "
                           "muchas empresas no se dan de alta).")
            if (v.get("name") or "---") not in ("---", ""):
                txt.append(f"Nombre en VIES: {v['name']}")
            if (v.get("address") or "---") not in ("---", ""):
                txt.append(f"Dirección en VIES: {v['address']}")
    if nombre:
        txt.insert(0, f"Denominación: {nombre}")
        if CIF:
            pistas.append({"tipo": "empresa", "valor": nombre, "motivo": f"Denominación del CIF {CIF} en directorios",
                           "relacion": f"Nombre de la empresa con CIF {CIF}"})
    for w, n in webs.most_common(3):
        txt.append(f"Posible web oficial: {w} ({n} resultados)")
        pistas.append({"tipo": "dominio", "valor": w, "motivo": "Posible web oficial (el dominio lleva su nombre)",
                       "relacion": "Posible web oficial", "organizacion": nombre or cif})
    if nombre:
        ents.append(ent_empresa(nombre, cif=cif))
        for w, _ in webs.most_common(3):
            ents.append(entidad("dominio", w))
            rels.append(relacion(id_empresa(nombre), f"dominio:{w}", "web_de", segun="buscador"))
    if txt:
        items.insert(0, item("registro", f"{nombre or cif} · identificación", "\n".join(txt), confianza=75,
                             publicado_por="Directorios de empresas y VIES", pistas=pistas,
                             datos={"fuente": "directorios", "resumen": True, "empresa": nombre, "cif": cif,
                                    "webs": [w for w, _ in webs.most_common(3)], "entidades": ents, "relaciones": rels}))
    avisos.insert(0, f"{len(qs)} búsquedas: {len(res)} resultados, {len(fichas)} fichas de directorios que la mencionan.")
    return items, []


# ---------- Fuente: OpenCorporates ----------
def fuente_opencorporates():
    token = os.environ.get("OPENCORPORATES_API_TOKEN", "").strip()
    if not token:
        return None, ["OpenCorporates necesita un token. Configúralo en Conexiones."]
    base = "https://api.opencorporates.com/v0.4"
    q = CIF or NOMBRE
    try:
        r = json.loads(pedir(f"{base}/companies/search?" + urllib.parse.urlencode(
            {"q": q, "jurisdiction_code": "es", "api_token": token, "per_page": 10}), accept="application/json"))
        consultada()
    except urllib.error.HTTPError as e:
        return None, [f"OpenCorporates respondió {e.code}: " + ("token no válido o sin permiso." if e.code in (401, 403)
                                                                 else "límite de consultas." if e.code == 429 else "error.")]
    except Exception as e:  # noqa: BLE001
        no_consultada("OpenCorporates", str(e)[:150])
        return [], []
    items = []
    for c in [x["company"] for x in r.get("results", {}).get("companies", [])][:5]:
        if NOMBRE and not menciona(c.get("name", ""), NOMBRE):
            continue
        detalle, pistas, ents, rels = [], [], [ent_empresa(c["name"])], []
        try:
            full = json.loads(pedir(f"{base}/companies/{c['jurisdiction_code']}/{urllib.parse.quote(c['company_number'])}?"
                                    + urllib.parse.urlencode({"api_token": token}), accept="application/json"))["results"]["company"]
            consultada()
        except Exception as e:  # noqa: BLE001
            no_consultada(f"OpenCorporates {c['company_number']}", str(e)[:120])
            full = c
        for k, rot in (("company_number", "Número"), ("incorporation_date", "Constitución"), ("dissolution_date", "Disolución"),
                       ("current_status", "Estado"), ("company_type", "Tipo"), ("registered_address_in_full", "Domicilio")):
            if full.get(k):
                detalle.append(f"{rot}: {full[k]}")
        for o in [x["officer"] for x in full.get("officers") or []][:40]:
            fin = f" → {o['end_date']}" if o.get("end_date") else ""
            detalle.append(f"  · {o.get('position', 'cargo')}: {o.get('name')} ({o.get('start_date') or '?'}{fin})")
            if not (o.get("name") or "").strip():
                continue
            ent, p = persona_o_empresa(o["name"].upper(), o.get("position"), c["name"],
                                       c.get("opencorporates_url"), o.get("start_date"), o.get("end_date"),
                                       segun="OpenCorporates")
            ents.append(ent)
            rels.append(relacion(ent["id"], id_empresa(c["name"]), tipo_relacion(o.get("position", "")),
                                 cargo=o.get("position"), desde=o.get("start_date"), hasta=o.get("end_date"),
                                 fuente="OpenCorporates"))
            if p["valor"] not in {x["valor"] for x in pistas}:
                pistas.append(p)
        items.append(item("registro", f"OpenCorporates: {c['name']}", "\n".join(detalle),
                          url=c.get("opencorporates_url"), confianza=80, pistas=pistas,
                          publicado_por="OpenCorporates (copia de registros oficiales)",
                          datos={"fuente": "opencorporates", "empresa": c["name"], "entidades": ents, "relaciones": rels}))
    return items, []


# ---------- Fuente: redes sociales ----------
REDES_EMPRESA = {
    "LinkedIn": ("linkedin.com", re.compile(r"linkedin\.com/(company|school|showcase)/([^/?#]+)", re.I)),
    "Facebook": ("facebook.com", re.compile(r"facebook\.com/(?!sharer|share|groups|events|watch|photo|story|permalink|people/[^/]+/\d)"
                                            r"(?:pg/|pages/[^/]+/)?([A-Za-z0-9.\-]{3,80})", re.I)),
    "Instagram": ("instagram.com", re.compile(r"instagram\.com/(?!p/|reel|explore|stories)([A-Za-z0-9._]{2,30})", re.I)),
    "X (Twitter)": ("x.com", re.compile(r"(?:x|twitter)\.com/(?!intent|share|search|hashtag|i/)([A-Za-z0-9_]{2,15})(?:[/?#]|$)", re.I)),
    "YouTube": ("youtube.com", re.compile(r"youtube\.com/(?:@([A-Za-z0-9._\-]{2,60})|c/([^/?#]+)|channel/([^/?#]+)|user/([^/?#]+))", re.I)),
    "TikTok": ("tiktok.com", re.compile(r"tiktok\.com/@([A-Za-z0-9._]{2,30})(?:[/?#]|$)", re.I)),
}


def cuenta_de(url):
    """(red, usuario) de la URL de un perfil (no de una publicación)."""
    for red, (_, rx) in REDES_EMPRESA.items():
        m = rx.search(url)
        if m:
            usuario = next(g for g in m.groups()[::-1] if g) if red != "LinkedIn" else m.group(2)
            return red, urllib.parse.unquote(usuario).strip("/")
    return None, None


def fuente_redes():
    nombre = NOMBRE or ENTRADA
    nucleo = borme.nucleo(nombre)
    qs = [f'"{nucleo}" site:{dom}' for dom, _ in REDES_EMPRESA.values()] + [f'"{nucleo}" site:twitter.com']
    res = buscar(qs)
    vistas, items = set(), []
    for u, r in res.items():
        red, usuario = cuenta_de(u)
        if not red:
            continue
        texto = f"{r.get('title') or ''} {r.get('content') or ''}"
        if not menciona(texto, nombre):
            continue
        clave = (red, usuario.lower())
        if clave in vistas:
            continue
        vistas.add(clave)
        exacta = borme.normal(nombre) in borme.normal(texto)
        pistas = [] if red == "LinkedIn" else [{"tipo": "alias", "valor": usuario, "motivo": f"Usuario de la empresa en {red}",
                                                    "relacion": f"Cuenta de la empresa en {red}", "organizacion": nombre,
                                                    "fuente": u}]
        items.append(item("perfil", f"{red}: {usuario} · {(r.get('title') or '')[:120]}", (r.get("content") or "")[:500],
                          url=u, fuentes=[u, f"Búsqueda: {r['consulta']}"], confianza=65 if exacta else 50,
                          publicado_por=f"Titular de la cuenta de {red}", pistas=pistas,
                          datos={"sitio": red, "alias": usuario, "empresa": nombre,
                                 "entidades": [ent_empresa(nombre), entidad("cuenta", f"{red}/{usuario}", red=red, alias=usuario)],
                                 "relaciones": [relacion(f"cuenta:{red}/{usuario}", id_empresa(nombre), "cuenta_de",
                                                         segun="buscador")]}))
    avisos.insert(0, f"{len(qs)} búsquedas: {len(res)} resultados, {len(items)} perfiles que nombran a la empresa. "
                     "Para las cuentas que enlaza su propia web, busca el dominio (fuente «Web actual»).")
    return items, []


# ---------- Fuente: listas de sanciones ----------
# Listas oficiales tal como las publica OpenSanctions (mismo formato para las tres, CC BY-NC 4.0).
LISTAS = {"eu_fsf": "Unión Europea (sanciones financieras)", "un_sc_sanctions": "ONU (Consejo de Seguridad)",
          "us_ofac_sdn": "EE. UU. (OFAC, lista SDN)"}
LISTA_URL = "https://data.opensanctions.org/datasets/latest/{}/targets.simple.csv"


def norm_sancion(t, empresa):
    t = borme.nucleo(t) if empresa else " ".join(re.sub(r"[^A-Z0-9 ]+", " ", borme.sin_tildes(t).upper()).split())
    return t


def coincide(buscado, candidato, empresa):
    """«exacta», «exacta (otro orden)», «parcial» o None."""
    if not candidato:
        return None
    c = norm_sancion(candidato, empresa)
    if c == buscado:
        return "exacta"
    tb, tc = set(buscado.split()), set(c.split())
    if not empresa and tb == tc:
        return "exacta (otro orden)"
    if len(tb) >= 2 and tb <= tc and len(tc) - len(tb) <= 2:
        return "parcial"
    return None


def fuente_sanciones():
    import csv
    import io
    csv.field_size_limit(10_000_000)
    empresa = TIPO == "empresa"
    if TIPO == "nombre":  # «Nombre Apellido1 Apellido2» tal cual llega
        nombre = ENTRADA
    else:
        nombre = NOMBRE
    if not nombre:
        return None, ["Con un CIF no se puede buscar en las listas de sanciones: busca por la denominación."]
    buscado = norm_sancion(nombre, empresa)
    esquemas = {"Organization", "Company", "LegalEntity", "PublicBody"} if empresa else {"Person"}
    items, revisadas = [], []
    for ds, rotulo in LISTAS.items():
        try:
            contenido = pedir(LISTA_URL.format(ds), timeout=120, accept="text/csv").decode("utf-8", "replace")
            consultada()
        except Exception as e:  # noqa: BLE001
            no_consultada(rotulo, str(e)[:150])
            continue
        n = 0
        for f in csv.DictReader(io.StringIO(contenido)):
            n += 1
            if f.get("schema") not in esquemas:
                continue
            nombres = [f.get("name") or ""] + [a for a in (f.get("aliases") or "").split(";") if a]
            orden = {"exacta": 0, "exacta (otro orden)": 1, "parcial": 2}
            tipo = min((t for t in (coincide(buscado, x, empresa) for x in nombres) if t), key=orden.get, default=None)
            if not tipo:
                continue
            url = f"https://www.opensanctions.org/entities/{f.get('id')}/"
            detalle = [f"Lista: {rotulo}", f"Nombre en la lista: {f.get('name')}", f"Coincidencia: {tipo}"]
            alias = [a for a in (f.get("aliases") or "").split(";") if a][:8]
            for k, rot in (("birth_date", "Fecha de nacimiento"), ("countries", "Países"), ("addresses", "Direcciones"),
                           ("identifiers", "Identificadores"), ("sanctions", "Sanción"), ("first_seen", "En la lista desde")):
                if f.get(k):
                    detalle.append(f"{rot}: {f[k][:400]}")
            if alias:
                detalle.append("Otros nombres: " + "; ".join(alias))
            detalle.append("Compruébalo: una coincidencia de nombre no prueba que sea la misma " + ("empresa." if empresa else "persona."))
            ent = ent_empresa(nombre) if empresa else entidad("persona", nombre)
            items.append(item("sancion", f"⚠ En la lista de sanciones {rotulo.split(' (')[0]}: {f.get('name')}", "\n".join(detalle),
                              url=url, fuentes=[url, LISTA_URL.format(ds)], confianza=88 if tipo.startswith("exacta") else 40,
                              publicado_por=rotulo + " (vía OpenSanctions)",
                              datos={"lista": ds, "coincidencia": tipo, "id": f.get("id"), "esquema": f.get("schema"),
                                     "entidades": [ent, entidad("organizacion", rotulo, papel="lista de sanciones")],
                                     "relaciones": [relacion(ent["id"], f"organizacion:{rotulo}", "sancionada_en",
                                                             coincidencia=tipo, desde=f.get("first_seen"))]}))
        revisadas.append(f"{rotulo} ({n} entradas)")
    if revisadas:
        avisos.insert(0, f"Listas revisadas el {time.strftime('%d/%m/%Y')}: " + "; ".join(revisadas) + ". "
                         + ("Ninguna coincidencia." if not items else f"{len(items)} coincidencias: revísalas una a una."))
    return items, []


try:
    funcion = {"borme": fuente_borme, "directorios": fuente_directorios, "opencorporates": fuente_opencorporates,
               "redes": fuente_redes, "sanciones": fuente_sanciones}[FUENTE]
    items, mas = funcion()
    if items is None:
        emitir(H, avisos=avisos, error=mas[0])
    else:
        emitir(H, items, avisos + mas)
except Exception as e:  # noqa: BLE001
    log(f"Error: {e!r}")
    emitir(H, avisos=avisos, error=f"Fallo inesperado: {e}"[:400])
