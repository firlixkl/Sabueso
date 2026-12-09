"""Validación de entradas, pistas sugeridas y nivel de confianza."""
import re
import unicodedata
from collections import defaultdict
from urllib.parse import quote_plus, urlparse

TIPOS = {"nombre": "Nombre", "alias": "Alias", "correo": "Correo", "telefono": "Teléfono", "imagen": "Imagen",
         "empresa": "Empresa", "dominio": "Dominio"}

_VALIDOS = {
    "alias": re.compile(r"^[A-Za-z0-9._\-]{1,64}$"),
    "correo": re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$"),
    "telefono": re.compile(r"^\+?[0-9][0-9 ()\-.]{5,22}$"),
    # Letras (con tildes), espacios, guion, apóstrofo y punto: «María José», «O'Neill», «de la Fuente»
    "nombre": re.compile(r"^[^\W\d_]+(?:[ '’.\-]+[^\W\d_]+)*\.?$"),
    # Denominación social («Acme Servicios, S.L.», «L'Àvia 2000 SA») o CIF
    "empresa": re.compile(r"^[^<>\"{}\\|;]{2,120}$"),
    "dominio": re.compile(r"^(?:[a-z0-9](?:[a-z0-9\-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$"),
}
CIF = re.compile(r"^[ABCDEFGHJNPQRSUVW]\d{7}[0-9A-J]$")
EMAIL = re.compile(r"(?<![\w*])[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}(?![\w*])")
# Correos de sistema que aparecen en perfiles pero no pertenecen a nadie.
CORREO_SISTEMA = re.compile(r"^(no-?reply|yes-?reply|reply|donotreply|support|soporte|info|contact|contacto|admin|"
                            r"privacy|abuse|help|ayuda|notifications?|mailer-daemon|postmaster|webmaster)([+.\-].*)?@", re.I)
TELEFONO = re.compile(r"(?<![\w*])\+\d[\d \-]{7,16}\d(?![\w*])")
# Nombres de plataformas que a veces se cuelan como «empresa» (p. ej. «José Pérez - Ingeniero - LinkedIn»).
PLATAFORMAS = re.compile(r"^(?:linkedin|facebook|instagram|twitter|x|tiktok|youtube|github|google|meta)"
                         r"(?:\s+(?:espana|spain|españa|es|com))?$", re.I)


def es_plataforma(valor):
    return bool(PLATAFORMAS.match(" ".join(sin_tildes(str(valor or "")).lower().replace(".", " ").split())))


def normalizar(tipo, valor):
    valor = (valor or "").strip()
    if tipo == "alias":
        valor = valor.lstrip("@")
    elif tipo == "correo":
        valor = valor.lower()
    elif tipo == "telefono":
        valor = re.sub(r"[ ()\-.]", "", valor)
    elif tipo == "nombre":
        valor = " ".join(valor.split())
    elif tipo == "empresa":
        valor = " ".join(valor.split())
        cif = re.sub(r"[\s.\-]", "", valor).upper()
        if CIF.match(cif):
            valor = cif
    elif tipo == "dominio":
        # Acepta una URL entera: «https://www.acme.es/contacto» → «acme.es»
        valor = re.sub(r"^[a-z]+://", "", valor.lower()).split("/")[0].split("?")[0].split(":")[0]
        valor = valor.strip(".").removeprefix("www.")
    return valor


def validar(tipo, valor):
    if tipo not in _VALIDOS:
        return "Tipo de búsqueda desconocido."
    if not _VALIDOS[tipo].match(valor or ""):
        return {"alias": "El alias solo puede tener letras, números, punto, guion y guion bajo.",
                "correo": "El correo no parece válido.",
                "telefono": "El teléfono debe tener solo números (con prefijo +34 si es extranjero).",
                "nombre": "El nombre solo puede tener letras, espacios, guiones y apóstrofos.",
                "empresa": "Escribe la denominación de la empresa (2 a 120 caracteres) o su CIF.",
                "dominio": "El dominio no parece válido. Escríbelo así: empresa.es"}[tipo]
    if tipo == "nombre" and len(valor.split()) < 2:
        return "Escribe al menos el nombre y el primer apellido."
    return None


def sin_tildes(texto):
    t = unicodedata.normalize("NFKD", texto or "")
    return "".join(c for c in t if not unicodedata.combining(c))


CAMPOS_NOMBRE = {"nombre": ("Nombre", True), "apellido1": ("Primer apellido", True),
                 "apellido2": ("Segundo apellido", False), "ciudad": ("Ciudad o provincia", False),
                 "empresa": ("Empresa o centro", False), "profesion": ("Profesión", False),
                 "pais": ("País", False)}
_CONTEXTO = re.compile(r"^[^<>\"{}\\]{1,80}$")


def separar_nombre(valor):
    """«Nombre Apellido1 Apellido2» → campos. Para pistas y llamadas sin campos (los dos últimos son apellidos)."""
    p = valor.split()
    if len(p) == 2:
        return {"nombre": p[0], "apellido1": p[1], "apellido2": ""}
    # Agrupa partículas con su apellido: «de la Fuente», «del Río», «San Martín»
    particulas = {"de", "del", "la", "las", "los", "y", "san", "santa"}
    grupos = []
    for w in reversed(p):
        if grupos and w.lower() in particulas and len(grupos) <= 2 and len(p) - sum(len(g) for g in grupos) > 1:
            grupos[-1].insert(0, w)
        else:
            grupos.append([w])
    grupos = [" ".join(g) for g in reversed(grupos)]
    if len(grupos) == 2:
        return {"nombre": grupos[0], "apellido1": grupos[1], "apellido2": ""}
    return {"nombre": " ".join(grupos[:-2]), "apellido1": grupos[-2], "apellido2": grupos[-1]}


def datos_nombre(d):
    """Valida los campos de una búsqueda por nombre. Devuelve (error, campos limpios, nombre completo)."""
    limpio = {}
    for k, (rotulo, obligatorio) in CAMPOS_NOMBRE.items():
        v = " ".join(str(d.get(k) or "").split())
        if not v:
            if obligatorio:
                return f"Falta el campo «{rotulo}».", None, None
            continue
        if k in ("nombre", "apellido1", "apellido2"):
            if len(v) > 60 or not _VALIDOS["nombre"].match(v):
                return f"«{rotulo}» solo puede tener letras, espacios, guiones y apóstrofos.", None, None
        elif not _CONTEXTO.match(v):
            return f"«{rotulo}» es demasiado largo o tiene caracteres no permitidos.", None, None
        limpio[k] = v
    limpio.setdefault("pais", "España")
    limpio["diminutivos"] = bool(d.get("diminutivos"))
    limpio["estricta"] = bool(d.get("estricta"))
    valor = " ".join(limpio[k] for k in ("nombre", "apellido1", "apellido2") if limpio.get(k))
    return None, limpio, valor


def clave_valor(tipo, valor):
    """Forma comparable de un valor (para no sugerir lo que ya se ha buscado)."""
    valor = str(valor or "").lower()
    if tipo == "telefono":
        return re.sub(r"\D", "", valor)[-9:]
    if tipo == "nombre":
        return " ".join(re.sub(r"[^a-z0-9ñ ]", " ", sin_tildes(valor)).split())
    if tipo == "empresa":
        return nucleo_empresa(valor)
    if tipo == "dominio":
        return valor.removeprefix("www.")
    return valor


_FORMAS = (("sociedad limitada unipersonal", "slu"), ("sociedad anonima unipersonal", "sau"),
           ("sociedad limitada", "sl"), ("sociedad anonima", "sa"), ("sociedad cooperativa", "scoop"))
_SIGLAS = {"sl", "sa", "slu", "sau", "sll", "sal", "slne", "slp", "sap", "scoop", "coop", "sc", "scp", "cb", "srl"}


def nucleo_empresa(valor):
    """«Acme Servicios, S.L.» y «ACME SERVICIOS SL» → «acme servicios» (para no repetir búsquedas)."""
    t = sin_tildes(str(valor or "")).lower()
    t = re.sub(r"\b([a-z])\.\s?(?=[a-z]\b\.?)", r"\1", t)
    t = " ".join(re.sub(r"[^a-z0-9ñ ]+", " ", t).split())
    for largo, corto in _FORMAS:
        t = t.replace(largo, corto)
    p = t.split()
    while len(p) > 1 and p[-1] in _SIGLAS:
        p.pop()
    return " ".join(p)


def etiqueta_confianza(c):
    return "alta" if c >= 75 else "media" if c >= 45 else "baja"


def _clave(h):
    """Identifica "el mismo hallazgo" para detectar coincidencias entre herramientas.

    Solo compara dentro del mismo dato buscado: la cuenta de Discord de «paco» no
    corrobora la de «paco84».
    """
    datos = h.get("datos") or {}
    base = f'{h.get("busqueda_tipo")}:{clave_valor(h.get("busqueda_tipo"), h.get("busqueda_valor"))}|'
    if h["tipo"] == "cuenta":
        sitio = re.sub(r"[^a-z0-9]", "", str(datos.get("sitio", "")).lower())
        if sitio:
            return base + "cuenta:" + sitio
        if h.get("url"):
            u = urlparse(h["url"].lower())
            return base + "cuenta:" + (u.netloc.removeprefix("www.") + u.path.rstrip("/"))
        return None
    if h.get("busqueda_tipo") == "nombre" and h.get("url"):
        # La misma página encontrada desde dos fuentes (p. ej. web general y LinkedIn)
        u = urlparse(h["url"].lower())
        return base + "pagina:" + u.netloc.removeprefix("www.") + u.path.rstrip("/")
    if h["tipo"] == "registro":
        return base + "registro:" + str(datos.get("dominio", h.get("url", ""))).lower().removeprefix("www.")
    return None


CAMPOS_CONTEXTO = ("relacion", "cargo", "organizacion", "fuente", "fecha", "hasta", "segun")


def _url_valida(u):
    return isinstance(u, str) and u.lower().startswith(("http://", "https://")) and len(u) < 2000


def contexto_pista(p, h):
    """Contexto de una pista: qué es respecto a lo buscado, su cargo, en qué organización y de dónde sale.

    Si la herramienta no lo da, se completa con lo que se sabe de la ficha (su enlace, su fecha y su autor)."""
    c = {k: str(p[k])[:300] for k in CAMPOS_CONTEXTO if p.get(k) and not isinstance(p.get(k), (dict, list))}
    if not _url_valida(c.get("fuente")):
        c.pop("fuente", None)
        if _url_valida(h.get("url")):
            c["fuente"] = h["url"]
    c.setdefault("relacion", p.get("motivo") or "")
    c["sobre"] = h.get("busqueda_valor")
    c["ficha"] = h.get("orden")
    c["herramienta"] = h.get("herramienta")
    if h.get("publicado_por"):
        c.setdefault("segun", h["publicado_por"])
    return {**p, **{k: v for k, v in c.items() if v not in (None, "")}}


def limpiar_contexto(c):
    """Contexto que llega del navegador al seguir una pista: solo campos conocidos, texto corto y enlaces http."""
    if not isinstance(c, dict):
        return None
    limpio = {}
    for k in (*CAMPOS_CONTEXTO, "sobre", "motivo", "herramienta"):
        v = c.get(k)
        if isinstance(v, (str, int, float)) and str(v).strip():
            limpio[k] = " ".join(str(v).split())[:300]
    if isinstance(c.get("ficha"), int):
        limpio["ficha"] = c["ficha"]
    if limpio.get("fuente") and not _url_valida(limpio["fuente"]):
        limpio.pop("fuente")
    return limpio or None


def enriquecer(hallazgos, busquedas):
    """Añade confianza final (con corroboración), etiqueta y pistas sugeridas."""
    por_clave = defaultdict(set)
    for h in hallazgos:
        k = _clave(h)
        if k:
            por_clave[k].add(h["herramienta"])
    buscados = {(b["tipo"], clave_valor(b["tipo"], b["valor"])) for b in busquedas}

    for h in hallazgos:
        k = _clave(h)
        otras = sorted(por_clave.get(k, set()) - {h["herramienta"]}) if k else []
        c = h["confianza"]
        if otras:
            c = min(98, c + 15 * len(otras))
        h["corroborado_por"] = otras
        h["confianza_final"] = c
        h["confianza_texto"] = etiqueta_confianza(c)

        pistas, vistos = [], set()
        candidatas = list(h.get("pistas") or [])
        texto = " ".join([h.get("titulo", ""), h.get("detalle", "")])
        candidatas += [{"tipo": "correo", "valor": m, "motivo": "Correo que aparece en el hallazgo"}
                       for m in EMAIL.findall(texto)]
        candidatas += [{"tipo": "telefono", "valor": m, "motivo": "Teléfono que aparece en el hallazgo"}
                       for m in TELEFONO.findall(texto)]
        for p in candidatas:
            if p.get("tipo") not in TIPOS:
                continue
            v = normalizar(p["tipo"], p.get("valor", ""))
            clave = (p["tipo"], clave_valor(p["tipo"], v))
            propia = (h.get("busqueda_tipo"), clave_valor(h.get("busqueda_tipo"), h.get("busqueda_valor")))
            if p["tipo"] == "correo" and CORREO_SISTEMA.match(v):
                continue
            if p["tipo"] == "empresa" and es_plataforma(v):
                continue
            if es_plataforma(p.get("organizacion")):
                p = {k: x for k, x in p.items() if k != "organizacion"}
            if validar(p["tipo"], v) or clave == propia or clave in vistos:
                continue
            vistos.add(clave)
            pistas.append({**contexto_pista(p, h), "valor": v, "ya_buscado": clave in buscados})
        h["pistas"] = pistas
    return hallazgos


def _nombres(h):
    d = h.get("datos") or {}
    ids = d.get("ids") or {}
    for v in (d.get("nombre"), ids.get("fullname"), ids.get("name")):
        if v and isinstance(v, str) and 2 < len(v.strip()) < 80:
            yield v.strip()


def _anadir_contexto(e, p):
    """Junta los contextos de un mismo dato (sin repetir la misma relación de la misma fuente)."""
    ctx = {k: p[k] for k in (*CAMPOS_CONTEXTO, "sobre", "ficha", "herramienta", "motivo") if p.get(k)}
    lista = e.setdefault("contextos", [])
    clave = (ctx.get("relacion"), ctx.get("organizacion"), ctx.get("fuente"))
    if all((c.get("relacion"), c.get("organizacion"), c.get("fuente")) != clave for c in lista) and len(lista) < 12:
        lista.append(ctx)


def relacionados(hallazgos, busquedas=()):
    """Identidades relacionadas con cada búsqueda: alias, correos, teléfonos y nombres.

    Se agrupan las pistas de todas las fichas no descartadas, indicando qué
    herramientas y fichas las respaldan.
    """
    res = {}
    buscados = {(b["tipo"], clave_valor(b["tipo"], b["valor"])) for b in busquedas}
    for h in hallazgos:
        if h.get("estado") == "descartado":
            continue
        b = res.setdefault(h["busqueda_id"], {"alias": {}, "correo": {}, "telefono": {}, "nombre": {}, "empresa": {},
                                              "dominio": {}})
        for p in h.get("pistas") or []:
            if p.get("tipo") not in b or not p.get("valor"):
                continue
            e = b[p["tipo"]].setdefault(clave_valor(p["tipo"], p["valor"]),
                                        {"valor": p["valor"], "herramientas": set(), "fichas": [],
                                         "motivos": set(), "ya_buscado": p.get("ya_buscado", False),
                                         "origen_id": h["id"]})
            e["herramientas"].add(h["herramienta"])
            e["fichas"].append(h["orden"])
            if p.get("motivo"):
                e["motivos"].add(p["motivo"])
            _anadir_contexto(e, p)
        for n in _nombres(h):
            e = b["nombre"].setdefault(clave_valor("nombre", n), {
                "valor": n, "herramientas": set(), "fichas": [], "motivos": set(), "origen_id": h["id"],
                "ya_buscado": ("nombre", clave_valor("nombre", n)) in buscados})
            e["herramientas"].add(h["herramienta"])
            e["fichas"].append(h["orden"])
            d = h.get("datos") or {}
            per = d.get("persona") if isinstance(d.get("persona"), dict) else {}
            _anadir_contexto(e, contexto_pista({"motivo": "Nombre que figura en la ficha",
                                                "relacion": per.get("cargo") and f"Persona de la ficha ({per['cargo']})"
                                                or "Nombre que figura en la ficha",
                                                "cargo": per.get("cargo"),
                                                "organizacion": None if es_plataforma(per.get("empresa")) else per.get("empresa")},
                                               h))
    salida = {}
    for bid, grupos in res.items():
        salida[bid] = {t: sorted(({**e, "herramientas": sorted(e["herramientas"]), "motivos": sorted(e["motivos"]),
                                   "fichas": sorted(set(e["fichas"]))} for e in g.values()),
                                 key=lambda e: (-len(e["herramientas"]), -len(e["fichas"]), e["valor"].lower()))
                       for t, g in grupos.items()}
    return salida


# ---------- Búsqueda por nombre: búsquedas preparadas ----------
def _g(q, **extra):
    return "https://www.google.com/search?" + "&".join([f"q={quote_plus(q)}"] + [f"{k}={v}" for k, v in extra.items()])


def enlaces_imagen(d):
    """Búsqueda inversa a mano. Con URL, la imagen va ya cargada; con archivo, se abre el buscador para arrastrarla."""
    u = d.get("url")
    if u:
        q = quote_plus(u)
        enlaces = [
            ("Google Lens", f"https://lens.google.com/uploadbyurl?url={q}", "El que más encuentra, sobre todo caras y lugares."),
            ("Bing Visual Search", f"https://www.bing.com/images/search?view=detailv2&iss=sbi&q=imgurl:{q}", "Páginas que incluyen la imagen."),
            ("Yandex Imágenes", f"https://yandex.com/images/search?rpt=imageview&url={q}", "Muy bueno con caras y con webs de Europa del Este."),
            ("TinEye", f"https://tineye.com/search?url={q}", "Copias exactas, con la fecha en que vio cada una por primera vez."),
        ]
    else:
        enlaces = [
            ("Google Lens", "https://lens.google.com/", "Arrastra la imagen (botón «Descargar» de arriba). El que más encuentra."),
            ("Bing Visual Search", "https://www.bing.com/visualsearch", "Arrastra la imagen: páginas que la incluyen."),
            ("Yandex Imágenes", "https://yandex.com/images/", "Pulsa el icono de la cámara y sube la imagen. Muy bueno con caras."),
            ("TinEye", "https://tineye.com/", "Sube la imagen: copias exactas con la fecha en que las vio."),
        ]
    enlaces.append(("FotoForensics", "https://fotoforensics.com/", "Análisis de nivel de error (ELA) para ver zonas retocadas."))
    return [{"nombre": e[0], "url": e[1], "nota": e[2]} for e in enlaces]


def enlaces_preparados(b):
    """Enlaces listos para abrir a mano: sitios que no dejan buscar a los robots o piden sesión."""
    d = b.get("extra") or {}
    if b.get("tipo") == "imagen":
        return enlaces_imagen(d)
    if b.get("tipo") == "empresa":
        return enlaces_empresa(b["valor"])
    if b.get("tipo") == "dominio":
        return enlaces_dominio(b["valor"])
    if b.get("tipo") != "nombre" or not d.get("nombre"):
        return []
    n, a1, a2 = d["nombre"], d["apellido1"], d.get("apellido2", "")
    completo = " ".join(x for x in (n, a1, a2) if x)
    corto = f"{n} {a1}"
    invertido = f"{a1} {a2}, {n}" if a2 else f"{a1}, {n}"
    ctx = " ".join(f'"{d[k]}"' for k in ("ciudad", "empresa") if d.get(k))
    enlaces = [
        ("Google", _g(f'"{completo}"'), "La búsqueda exacta del nombre completo."),
        ("Google con tus datos", _g(f'"{completo}" {ctx}'), "Nombre más la ciudad y la empresa que indicaste.") if ctx else None,
        ("Google Imágenes", _g(f'"{completo}"', tbm="isch"), "Fotos asociadas al nombre."),
        ("LinkedIn (con tu sesión)", "https://www.linkedin.com/search/results/people/?keywords=" + quote_plus(completo),
         "El buscador de personas de LinkedIn, que muestra más que Google."),
        ("Facebook (con tu sesión)", "https://www.facebook.com/search/people/?q=" + quote_plus(corto), "Personas con ese nombre en Facebook."),
        ("X (Twitter)", "https://x.com/search?f=user&q=" + quote_plus(corto), "Cuentas de X con ese nombre."),
        ("TikTok", "https://www.tiktok.com/search/user?q=" + quote_plus(corto), "Cuentas de TikTok con ese nombre."),
        ("BOE", _g(f'"{invertido}" site:boe.es'), "Nombramientos, oposiciones, sanciones y edictos en el BOE."),
        ("BORME y empresas", _g(f'"{completo}" (site:boe.es/borme OR site:empresia.es OR site:infocif.es OR site:axesor.es)'),
         "Cargos en empresas: administrador, apoderado, socio único…"),
        ("Documentos PDF", _g(f'"{completo}" filetype:pdf'), "Listas de admitidos, actas, currículos y otros PDF."),
        ("Google Académico", "https://scholar.google.es/scholar?q=" + quote_plus(f'"{completo}"'), "Tesis y publicaciones académicas."),
        ("Esquelas", _g(f'"{completo}" esquela OR fallecimiento OR "en paz descanse"'), "Esquelas y obituarios, que suelen nombrar a la familia."),
    ]
    return [{"nombre": e[0], "url": e[1], "nota": e[2]} for e in enlaces if e]


def enlaces_empresa(valor):
    """Registros y directorios para abrir a mano: muchos no dejan buscar a los robots."""
    q = quote_plus(valor)
    cif = CIF.match(valor or "")
    lista = [
        ("BORME en Google", _g(f'"{valor}" site:boe.es/borme'), "Los BORME (PDF) donde sale la empresa."),
        ("Buscador del BOE", "https://www.boe.es/buscar/", "Búsqueda oficial en el BOE y el BORME."),
        ("LibreBORME", _g(f'"{valor}" site:librebor.me'), "Historial de cargos y actos de la empresa leídos del BORME."),
        ("Infocif", _g(f'"{valor}" site:infocif.es'), "CIF, domicilio, cargos y cuentas resumidas."),
        ("Empresia", _g(f'"{valor}" site:empresia.es'), "Administradores y empresas relacionadas."),
        ("eInforma", _g(f'"{valor}" site:einforma.com'), "Ficha básica gratuita: CIF, domicilio, actividad (CNAE)."),
        ("OpenCorporates", "https://opencorporates.com/companies?jurisdiction_code=es&q=" + q, "Registro mercantil y cargos (también de otros países)."),
        ("Registradores · nota simple", "https://sede.registradores.org/site/mercantil",
         "Nota simple oficial del Registro Mercantil (de pago, unos euros)."),
        ("Google: noticias y sentencias", _g(f'"{valor}" (sentencia OR condena OR concurso OR embargo OR sanción)'),
         "Concursos, sentencias, sanciones y noticias de la empresa."),
        ("Google: CIF y teléfono", _g(f'"{valor}" (CIF OR NIF OR teléfono OR "@")'), "Datos de contacto publicados."),
        ("LinkedIn (con tu sesión)", "https://www.linkedin.com/search/results/companies/?keywords=" + q,
         "Página de la empresa y sus empleados."),
    ]
    if cif:
        lista.insert(1, ("VIES · censo de IVA europeo", "https://ec.europa.eu/taxation_customs/vies/#/vat-validation",
                         "Comprueba el CIF (país ES) en el censo de operadores intracomunitarios."))
    return [{"nombre": e[0], "url": e[1], "nota": e[2]} for e in lista]


def enlaces_dominio(d):
    q = quote_plus(d)
    lista = [
        ("Whois (ICANN)", f"https://lookup.icann.org/en/lookup?name={q}", "Registro oficial del dominio (RDAP)."),
        ("Whois de .es (Red.es)", "https://www.dominios.es/es", "Para .es: titular del dominio (pide resolver un captcha).")
        if d.endswith(".es") else None,
        ("crt.sh", f"https://crt.sh/?q=%25.{q}", "Certificados del dominio y sus subdominios."),
        ("DNSDumpster", "https://dnsdumpster.com/", "Mapa de DNS, subdominios y alojamiento (escribe el dominio)."),
        ("Wayback Machine", f"https://web.archive.org/web/*/{q}", "Cómo era la web antes: textos, nombres y contactos borrados."),
        ("urlscan.io", f"https://urlscan.io/search/#domain:{q}", "Capturas y tecnologías de la web vistas por otros."),
        ("VirusTotal", f"https://www.virustotal.com/gui/domain/{q}/relations", "Subdominios, IP históricas y archivos relacionados."),
        ("SecurityTrails", f"https://securitytrails.com/domain/{q}/history/a", "Histórico de IP y DNS (con cuenta gratuita)."),
        ("Google: site:", _g(f"site:{d}"), "Páginas indexadas del dominio (busca «equipo», «contacto», PDF…)."),
        ("Google: correos", _g(f'"@{d}" -site:{d}'), "Correos del dominio publicados en otras webs."),
    ]
    return [{"nombre": e[0], "url": e[1], "nota": e[2]} for e in lista if e]
