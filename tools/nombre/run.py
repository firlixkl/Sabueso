"""Búsqueda por nombre y apellidos a través del buscador local (SearXNG).

Uso: run.py nombre "<Nombre Apellido1 Apellido2>" '<json con los campos>'
La fuente llega en SABUESO_FUENTE: web, linkedin, oficial, documentos o redes.

Solo crea una ficha cuando el nombre (o una de sus variantes) aparece de verdad en el
título o el extracto del resultado. Si además aparecen la ciudad, la empresa o la
profesión indicadas, sube la confianza.
"""
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, "/app")
from sabueso_out import EMAIL_RE, consultada, emitir, item, log, no_consultada, partes_linkedin  # noqa: E402
from variantes import aparece, buscar_en, diminutivos_de, formas, normal, variantes  # noqa: E402

FUENTES = {
    "web": "Web general",
    "linkedin": "LinkedIn",
    "oficial": "Boletines y BORME",
    "documentos": "Documentos",
    "redes": "Redes sociales",
}
FUENTE = os.environ.get("SABUESO_FUENTE", "web")
H = FUENTES.get(FUENTE, "Nombre")
SEARXNG = os.environ.get("SEARXNG_URL", "http://sabueso-searxng:8080").rstrip("/")
MAX_FICHAS = 40

REDES = {
    "facebook.com": "Facebook", "instagram.com": "Instagram", "x.com": "X (Twitter)",
    "twitter.com": "X (Twitter)", "tiktok.com": "TikTok", "youtube.com": "YouTube",
    "linkedin.com": "LinkedIn", "github.com": "GitHub",
}
# Boletines oficiales: BOE, boletines autonómicos y provinciales, sedes de la Administración.
OFICIALES = ("boe.es", "gob.es", "bocm.es", "juntadeandalucia.es", "gva.es", "xunta.gal", "gencat.cat",
             "euskadi.eus", "navarra.es", "aragon.es", "jcyl.es", "castillalamancha.es", "carm.es", "caib.es",
             "gobiernodecanarias.org", "larioja.org", "cantabria.es", "asturias.es", "juntaex.es",
             "dip-badajoz.es", "dipucadiz.es", "dipgra.es", "dipusevilla.es", "diba.cat")
# Webs que publican los cargos del BORME (administradores, apoderados, socios únicos).
MERCANTILES = ("empresia.es", "infocif.es", "axesor.es", "librebor.me", "einforma.com", "infoempresa.com",
               "datoscif.es", "boe.es")
NO_ALIAS = {"p", "reel", "reels", "explore", "stories", "accounts", "search", "hashtag", "i", "intent", "home",
            "profile.php", "people", "pages", "groups", "public", "watch", "events", "story.php", "photo",
            "photo.php", "permalink.php", "share", "sharer", "login", "signup", "tags", "discover", "channel",
            "c", "user", "results", "status", "posts", "videos", "about", "in", "company", "pub", "dir"}


# ---------- entrada ----------
if len(sys.argv) < 3 or sys.argv[1] != "nombre":
    emitir(H, error="Uso: run.py nombre <nombre completo> [json]")
    sys.exit(2)
try:
    datos = json.loads(sys.argv[3]) if len(sys.argv) > 3 else {}
except ValueError:
    datos = {}
if not datos.get("nombre"):  # sin campos: se interpreta «Nombre Apellido1 [Apellido2]»
    p = sys.argv[2].split()
    if len(p) < 2:
        emitir(H, error="Hacen falta al menos el nombre y el primer apellido.")
        sys.exit(0)
    datos = {"nombre": " ".join(p[:-2]) or p[0], "apellido1": p[-2] if len(p) > 2 else p[1],
             "apellido2": p[-1] if len(p) > 2 else ""}
CONTEXTO = {k: (datos.get(k) or "").strip() for k in ("ciudad", "empresa", "profesion")}
CONTEXTO = {k: v for k, v in CONTEXTO.items() if v}
F = formas(datos)
ESTRICTA = bool(datos.get("estricta"))
NUCLEO = normal(f'{datos["nombre"]} {datos["apellido1"]}')
VARIANTES = variantes(datos, bool(datos.get("diminutivos")), ESTRICTA)
completo, corto, invertido = f'"{F["completo"]}"', f'"{F["corto"]}"', f'"{F["invertido"]}"'
if ESTRICTA:  # estricta: se busca solo el nombre tal cual, nunca recortado ni con diminutivos
    corto = completo
tiene_a2 = bool(datos.get("apellido2"))


# ---------- consultas de cada fuente ----------
def consultas():
    ciudad, empresa, prof = CONTEXTO.get("ciudad"), CONTEXTO.get("empresa"), CONTEXTO.get("profesion")
    if FUENTE == "linkedin":
        qs = [f"{corto} site:linkedin.com"]
        if tiene_a2:
            qs.append(f"{completo} site:linkedin.com")
        if empresa:
            qs.append(f'{corto} "{empresa}" site:linkedin.com')
        elif prof:
            qs.append(f"{corto} {prof} site:linkedin.com")
        return qs
    if FUENTE == "oficial":
        return [f"{invertido} site:boe.es", f"{completo} site:boe.es", invertido,
                f'"{F["mercantil"]}" BORME', f"{completo} administrador OR apoderado OR consejero"]
    if FUENTE == "documentos":
        qs = [f"{completo} filetype:pdf", f"{invertido} filetype:pdf"]
        if ciudad:
            qs.append(f"{completo} {ciudad} filetype:pdf")
        return qs
    if FUENTE == "redes":
        return [f"{corto} site:{s}" for s in ("facebook.com", "instagram.com", "x.com", "tiktok.com")]
    # web general
    qs = [completo] + [f'{completo} "{v}"' for v in CONTEXTO.values()]
    if tiene_a2 and ciudad and not ESTRICTA:
        qs.append(f'{corto} "{ciudad}"')
    if not tiene_a2 and not CONTEXTO:
        qs.append(f"{completo} España")
    if datos.get("diminutivos") and not ESTRICTA:
        a = " ".join(x for x in (datos["apellido1"], datos.get("apellido2")) if x)
        qs += [f'"{d.title()} {a}"' for d in diminutivos_de(datos["nombre"])[:3]]
    return qs


def searxng(q, pagina=1):
    url = f"{SEARXNG}/search?" + urllib.parse.urlencode(
        {"q": q, "format": "json", "language": "es-ES", "safesearch": 0, "pageno": pagina})
    req = urllib.request.Request(url, headers={"User-Agent": "Sabueso", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=40) as r:
        return json.load(r)


# ---------- clasificación ----------
def dominio_de(url):
    return urllib.parse.urlparse(url).netloc.lower().split(":")[0].removeprefix("www.").removeprefix("m.")


def termina(dominio, lista):
    return any(dominio == d or dominio.endswith("." + d) for d in lista)


def es_oficial(dominio):
    return termina(dominio, OFICIALES) or dominio.startswith(("bop", "bo.")) or ".bop" in dominio


def es_documento(url):
    ruta = urllib.parse.urlparse(url).path.lower()
    return ruta.endswith((".pdf", ".doc", ".docx", ".odt", ".xls", ".xlsx", ".ppt", ".pptx"))


def red_de(dominio):
    return next((n for d, n in REDES.items() if dominio == d or dominio.endswith("." + d)), None)


def alias_de(url, red):
    """Alias de la cuenta a partir de la URL del perfil (no de una publicación)."""
    partes = [p for p in urllib.parse.urlparse(url).path.split("/") if p]
    if not partes:
        return None
    a = partes[0]
    if red in ("TikTok", "YouTube"):
        if not a.startswith("@"):
            return None
        a = a[1:]
    if red == "LinkedIn" or a.lower() in NO_ALIAS or not re.fullmatch(r"[A-Za-z0-9._\-]{2,64}", a):
        return None
    if red == "Facebook" and a.isdigit():
        return None
    return a


def linkedin_datos(titulo, texto):
    """«José Pérez - Ingeniero - Acme | LinkedIn» → cargo y empresa."""
    partes = partes_linkedin(titulo)
    d = {}
    if len(partes) == 2 and re.search(r"\b(?:S\.?L\.?U?|S\.?A\.?U?|SLL|SLP|S\.?COOP|GmbH|Ltd|Inc|LLC)\.?$", partes[1], re.I):
        d["empresa"] = partes[1]  # «Nombre – Acme Servicios SL | LinkedIn»: lo segundo es la empresa, no el cargo
    elif len(partes) >= 2:
        d["cargo"] = partes[1]
    if len(partes) >= 3:
        d["empresa"] = partes[2]
    m = re.search(r"(?:Ubicación|Location):\s*([^·.\n]{2,60})", texto or "")
    if m:
        d["ciudad"] = m.group(1).strip()
    return d


def categoria(url, dominio):
    red = red_de(dominio)
    if red == "LinkedIn":
        return "perfil", "Perfil de LinkedIn", red
    if red:
        return "perfil", f"Cuenta de {red}", red
    if "borme" in url.lower():
        return "boletin", "BORME (registro mercantil)", None
    if termina(dominio, MERCANTILES) and not es_oficial(dominio):
        return "registro_mercantil", "Cargos en empresas", None
    if es_oficial(dominio):
        return "boletin", "Boletín o sede oficial", None
    if es_documento(url):
        return "documento", "Documento", None
    return "mencion", "Mencionado", None


# Fuentes elegidas en esta misma búsqueda: cada resultado lo presenta solo la fuente a la que
# pertenece, para no repetir la misma página en varias fichas. Si esa fuente no se eligió,
# lo recoge la web general.
ACTIVAS = set(filter(None, os.environ.get("SABUESO_FUENTES_ACTIVAS", FUENTE).split(","))) | {FUENTE}


def dueña(url, dominio):
    red = red_de(dominio)
    if red == "LinkedIn":
        return "linkedin"
    if red and red not in ("GitHub", "YouTube"):
        return "redes"
    if es_oficial(dominio) or termina(dominio, MERCANTILES) or "borme" in url.lower():
        return "oficial"
    if es_documento(url):
        return "documentos"
    return "web"


def admitido(url, dominio):
    d = dueña(url, dominio)
    if FUENTE == "web":
        return d == "web" or d not in ACTIVAS
    return d == FUENTE


# ---------- búsqueda ----------
avisos, resultados, caidos, rotos = [], {}, set(), {}


def url_real(u):
    p = urllib.parse.urlparse(u)
    return p.scheme in ("http", "https") and "." in p.netloc
qs = consultas()
for q in qs:
    for intento in range(2):
        try:
            r = searxng(q)
            for x in r.get("results", []):
                u = x.get("url")
                if u and not url_real(u):
                    # Algunos buscadores devuelven enlaces internos cifrados (p. ej. «/go/v1/…») que no
                    # llevan a ningún sitio fuera de ellos: se descartan y se anota quién los dio.
                    for m in x.get("engines") or [x.get("engine")]:
                        rotos[m or "?"] = rotos.get(m or "?", 0) + 1
                    log(f"Enlace no válido de {x.get('engines') or x.get('engine')}: {u[:120]}")
                    continue
                if u and u not in resultados:
                    resultados[u] = {**x, "consulta": q}
            sin_respuesta = {e[0] for e in r.get("unresponsive_engines", []) if e}
            caidos |= sin_respuesta
            if not r.get("results") and sin_respuesta:
                # Vacío porque los buscadores fallaron (límites, captchas), no porque no haya nada.
                no_consultada(f"Búsqueda {q}", "no respondieron " + ", ".join(sorted(sin_respuesta)))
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
            if intento == 0:
                time.sleep(3)
            else:
                no_consultada(f"Búsqueda {q}", str(e)[:120] or "sin respuesta")
        except Exception as e:  # noqa: BLE001
            log(f"{q}: {e}")
            if intento == 0:
                time.sleep(3)
            else:
                no_consultada(f"Búsqueda {q}", str(e)[:120] or "sin respuesta")
    time.sleep(1.5)

items, descartados, fuera = [], 0, 0
for url, r in resultados.items():
    dominio = dominio_de(url)
    if not admitido(url, dominio):
        fuera += 1
        continue
    titulo, extracto = r.get("title") or "", r.get("content") or ""
    texto = f"{titulo} {extracto}"
    v = buscar_en(texto, VARIANTES, ESTRICTA, NUCLEO)
    if not v:
        descartados += 1
        continue
    if len(items) >= MAX_FICHAS:
        break
    tipo, rotulo, red = categoria(url, dominio)
    coinciden = [k for k, val in CONTEXTO.items() if aparece(texto, val)]
    confianza = v["peso"] + 15 * len(coinciden) + (10 if tipo == "boletin" else 0)
    persona = {"nombre": v["texto"]}
    if red == "LinkedIn":
        persona.update(linkedin_datos(titulo, extracto))
    for k in coinciden:
        persona.setdefault(k if k != "profesion" else "cargo", CONTEXTO[k])
    pistas = []
    alias = alias_de(url, red) if red else None
    if alias:
        pistas.append({"tipo": "alias", "valor": alias, "motivo": f"Usuario de la cuenta de {red}",
                       "relacion": f"Posible cuenta de {v['texto']} en {red}", "fuente": url})
    if red == "LinkedIn" and persona.get("empresa") and 1 < len(persona["empresa"]) < 80 \
            and not re.search(r"linkedin", persona["empresa"], re.I):
        pistas.append({"tipo": "empresa", "valor": persona["empresa"], "motivo": "Empresa que figura en su perfil de LinkedIn",
                       "relacion": f"Donde trabaja {v['texto']}" + (f" como {persona['cargo']}" if persona.get("cargo") else ""),
                       "cargo": persona.get("cargo"), "fuente": url})
    pistas += [{"tipo": "correo", "valor": m, "motivo": f"Aparece junto al nombre en {dominio}",
                "relacion": f"Correo que aparece junto a «{v['texto']}» en {dominio}", "fuente": url,
                "cargo": persona.get("cargo"), "organizacion": persona.get("empresa")}
               for m in sorted(set(EMAIL_RE.findall(texto)))]
    if red:
        publica = f"Titular de la cuenta de {red} (o quien la creó)"
    elif tipo == "boletin":
        publica = f"Administración pública ({dominio})"
    else:
        publica = f"Autor o administrador de {dominio}"
    detalle = extracto[:600]
    if coinciden:
        detalle += ("\n" if detalle else "") + "También aparece: " + ", ".join(
            f"{k} «{CONTEXTO[k]}»" for k in coinciden) + "."
    items.append(item(
        tipo, f"{rotulo} en {dominio}: {titulo[:140]}", detalle,
        url=url, fuentes=[url, f"Búsqueda: {r['consulta']}"], publicado_por=publica,
        confianza=min(95, confianza), pistas=pistas,
        datos={"fuente": FUENTE, "categoria": rotulo, "dominio": dominio, "consulta": r["consulta"],
               "variante": v["etiqueta"], "contexto_coincide": coinciden, "persona": persona,
               **({"sitio": red, "alias": alias} if red else {}),
               "motores": r.get("engines") or [r.get("engine")]},
    ))

resumen = (f"{len(qs)} búsquedas: {', '.join(qs)}. {len(resultados)} resultados, "
           f"{len(items)} contienen el nombre")
if descartados:
    resumen += (f" ({descartados} descartados por no contener ese nombre exacto: búsqueda estricta)" if ESTRICTA
                else f" ({descartados} descartados por no contenerlo)")
avisos.insert(0, resumen + ".")
if fuera:
    avisos.append(f"{fuera} resultados se dejan a las otras fuentes elegidas, para no repetir fichas.")
if rotos:
    avisos.append(f"Se descartaron {sum(rotos.values())} enlaces que no llevan a ninguna web (enlaces internos de "
                  + ", ".join(sorted(rotos)) + ").")
if caidos:
    avisos.append("Buscadores que no respondieron esta vez: " + ", ".join(sorted(caidos)) + ".")
if not resultados:
    avisos.append("El buscador no devolvió nada. Si se repite, los buscadores pueden estar limitando las "
                  "consultas: espera un rato o usa las búsquedas preparadas.")
emitir(H, items, avisos)
