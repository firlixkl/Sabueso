"""Lectura de los PDF de la Sección Primera del BORME (actos inscritos).

Cada PDF es una provincia y un día. Cada asiento tiene esta forma:

    123456 - EJEMPLO SERVICIOS SL.
    Constitución. Comienzo de operaciones: 1.03.21. Objeto social: … Domicilio: C/ MAYOR 1 (MADRID).
    Capital: 3.000,00 Euros. Nombramientos. Adm. Unico: PEREZ GARCIA JUAN. Datos registrales.
    T 41000 , F 1, S 8, H M 726000, I/A 1 (5.03.21).

Aquí se separan los asientos, se busca el de la empresa y se reparten sus actos
(nombramientos, ceses, cambio de domicilio…) en datos estructurados.
"""
import io
import re
import unicodedata

# Formas jurídicas: se normalizan para comparar «Acme, S.L.» con «ACME SL».
FORMAS = {
    "SOCIEDAD LIMITADA UNIPERSONAL": "SLU", "SOCIEDAD ANONIMA UNIPERSONAL": "SAU",
    "SOCIEDAD LIMITADA NUEVA EMPRESA": "SLNE", "SOCIEDAD LIMITADA LABORAL": "SLL",
    "SOCIEDAD ANONIMA LABORAL": "SAL", "SOCIEDAD DE RESPONSABILIDAD LIMITADA": "SL",
    "SOCIEDAD LIMITADA": "SL", "SOCIEDAD ANONIMA": "SA", "SOCIEDAD COOPERATIVA": "SCOOP",
    "SOCIEDAD CIVIL": "SC", "COMUNIDAD DE BIENES": "CB",
}
SIGLAS = {"SL", "SA", "SLU", "SAU", "SLL", "SAL", "SLNE", "SLP", "SAP", "SCOOP", "COOP", "SC", "SCP", "CB",
          "SRL", "SCL", "SCA", "SAT", "AIE", "SICAV", "FI", "SGR", "SOCIMI", "EN", "LIQUIDACION"}

# Encabezados de actos de la Sección Primera (de más largo a más corto al buscarlos).
ACTOS = [
    "Constitución", "Nombramientos", "Ceses/Dimisiones", "Revocaciones", "Reelecciones",
    "Cancelaciones de oficio de nombramientos", "Cambio de domicilio social", "Cambio de objeto social",
    "Cambio de denominación social", "Ampliación de capital", "Reducción de capital", "Modificaciones estatutarias",
    "Ampliacion del objeto social", "Ampliación del objeto social", "Disolución", "Extinción",
    "Declaración de unipersonalidad", "Pérdida del caracter de unipersonalidad",
    "Pérdida del carácter de unipersonalidad", "Sociedad unipersonal", "Socio único", "Fusión por absorción",
    "Fusión por unión", "Escisión total", "Escisión parcial", "Segregación", "Transformación de sociedad",
    "Situación concursal", "Otros conceptos", "Datos registrales", "Depósito de libros", "Emisión de obligaciones",
    "Cierre provisional hoja registral por baja en el índice de Entidades Jurídicas",
    "Cierre provisional de la hoja registral por revocación del NIF",
    "Cierre provisional hoja registral art. 137.2 Ley 43/1995 Impuesto de Sociedades",
    "Reapertura hoja registral", "Página web de la sociedad", "Desembolso de dividendos pasivos",
    "Primera inscripción", "Adaptación Ley 2/95", "Adaptación Ley 44/2015", "Adaptada segun D.T. 2 apartado 2 Ley 2/95",
    "Anotación preventiva", "Crédito incobrable", "Fe de erratas", "Acuerdo de ampliación de capital social sin ejecutar",
    "Empresario Individual", "Modificación de poderes", "Unipersonalidad", "Sucursal", "Apertura de sucursal",
    "Cierre de sucursal", "Reactivación de la sociedad", "Revocación", "Cese de liquidador",
]
_ACTOS_RE = re.compile(r"(?:(?<=\.\s)|^)(" + "|".join(re.escape(a) for a in sorted(ACTOS, key=len, reverse=True))
                       + r")[.:](?=\s|$)")
CARGOS_ACTOS = {"Nombramientos": "nombramiento", "Reelecciones": "nombramiento", "Ceses/Dimisiones": "cese",
                "Revocaciones": "cese", "Revocación": "cese", "Cancelaciones de oficio de nombramientos": "cese",
                "Cese de liquidador": "cese"}
# «Adm. Unico: …», «Apoderado: …», «Cons.Del.Man: …»
# El cargo empieza por mayúscula seguida de minúscula: así nunca se confunde con un nombre (todo en mayúsculas).
_CARGO_RE = re.compile(r"\s([A-ZÁÉÍÓÚ][a-záéíóúñ][A-Za-zÁÉÍÓÚáéíóúñÑ.\s/]{0,38}?):\s+")
# Líneas de cabecera y pie de cada página del PDF
_RUIDO = re.compile(
    r"BOLET[ÍI]N OFICIAL DEL REGISTRO MERCANTIL|^N[úu]m\. \d+|P[áa]g\. \d+|^cve: BORME|Verificable en|ISSN|"
    r"^D\.L\.:|^SECCI[ÓO]N PRIMERA|^Empresarios$|^Actos inscritos$|https?://www\.boe\.es", re.I)


def sin_tildes(t):
    return "".join(c for c in unicodedata.normalize("NFKD", t or "") if not unicodedata.combining(c))


def normal(nombre):
    """«Acme Servicios, S.L.» → «ACME SERVICIOS SL»."""
    t = sin_tildes(nombre).upper()
    t = re.sub(r"\b([A-Z])\.\s?(?=[A-Z]\b\.?)", r"\1", t)  # S.L. / S. L. → SL
    t = re.sub(r"[^A-Z0-9Ñ ]+", " ", t)
    t = " ".join(t.split())
    for largo, corto in FORMAS.items():
        t = re.sub(rf"\b{largo}\b", corto, t)
    return t


def nucleo(nombre):
    """El nombre sin la forma jurídica final: «ACME SERVICIOS SL» → «ACME SERVICIOS»."""
    p = normal(nombre).split()
    while p and p[-1] in SIGLAS:
        p.pop()
    return " ".join(p)


def es_sociedad(nombre):
    p = normal(nombre).split()
    return bool(p) and p[-1] in SIGLAS - {"EN", "LIQUIDACION"}


def texto_pdf(contenido):
    from pypdf import PdfReader
    r = PdfReader(io.BytesIO(contenido))
    lineas = []
    for pag in r.pages:
        for l in (pag.extract_text() or "").splitlines():
            l = l.strip()
            if l and not _RUIDO.search(l):
                lineas.append(l)
    return lineas


_INICIO = re.compile(r"^(\d{3,7}) - (.+)$")


def asientos(lineas):
    """Separa los asientos: cada uno empieza con «número - NOMBRE.» al principio de línea."""
    actual = None
    for l in lineas:
        m = _INICIO.match(l)
        if m:
            if actual:
                yield actual
            actual = {"numero": m.group(1), "texto": m.group(2)}
        elif actual:
            actual["texto"] += (" " if not actual["texto"].endswith("-") else "") + l
    if actual:
        yield actual


def partir(asiento):
    """Nombre de la empresa y lista de actos [(acto, texto)] de un asiento."""
    t = " ".join(asiento["texto"].split())
    m = re.match(r"^(.+?)\.\s+(?=[A-ZÁÉÍÓÚ][a-záéíóúñ])", t)
    nombre = (m.group(1) if m else t.split(".")[0]).strip()
    cuerpo = t[m.end():] if m else ""
    actos, trozos = [], list(_ACTOS_RE.finditer(cuerpo))
    for i, a in enumerate(trozos):
        fin = trozos[i + 1].start() if i + 1 < len(trozos) else len(cuerpo)
        actos.append((a.group(1), cuerpo[a.end():fin].strip(" .")))
    return nombre, actos


def cargos(texto):
    """«Adm. Solid.: PEREZ GARCIA JUAN;LOPEZ RUIZ ANA. Apoderado: X SL» → [(cargo, persona)]."""
    partes = _CARGO_RE.split(" " + texto)
    res = []
    for i in range(1, len(partes) - 1, 2):
        cargo = " ".join(partes[i].split()).strip(" .")
        valor = partes[i + 1].strip(" .")
        for p in re.split(r"\s*;\s*", valor):
            p = " ".join(p.split()).strip(" .,")
            if p and len(p) > 2 and not re.search(r"[a-z]{3}", p):  # los nombres van en mayúsculas
                res.append((cargo, p))
    return res


def campo(texto, clave, hasta=None):
    """Valor de «Clave: valor» dentro de un acto, hasta «. Siguiente:» o el final."""
    fin = rf"\.\s+(?:{hasta})\s*:" if hasta else r"\.\s+[A-ZÁÉÍÓÚ][a-záéíóú][\w\s]{0,30}:"
    m = re.search(rf"{clave}:\s*(.+?)(?:{fin}|\.?$)", texto)
    return m.group(1).strip(" .") if m else None


def analizar(asiento):
    """Asiento → datos: nombre, actos, cargos (con su tipo), domicilio, objeto, capital, hoja registral."""
    nombre, actos = partir(asiento)
    d = {"numero": asiento["numero"], "empresa": nombre, "actos": [a for a, _ in actos], "cargos": [],
         "texto": " ".join(asiento["texto"].split())}
    for acto, txt in actos:
        if acto in CARGOS_ACTOS:
            for cargo, persona in cargos(txt):
                d["cargos"].append({"acto": acto, "tipo": CARGOS_ACTOS[acto], "cargo": cargo, "persona": persona})
        elif acto == "Socio único":
            persona = txt.strip(" .")
            if persona:
                d["cargos"].append({"acto": acto, "tipo": "nombramiento", "cargo": "Socio único", "persona": persona})
        elif acto == "Constitución":
            d["constitucion"] = True
            d["comienzo"] = campo(txt, "Comienzo de operaciones", "Objeto social|Domicilio|Capital")
            d["objeto"] = campo(txt, "Objeto social", "Domicilio|Capital")
            d["domicilio"] = campo(txt, "Domicilio", "Capital")
            d["capital"] = campo(txt, "Capital")
        elif acto == "Cambio de domicilio social":
            d["domicilio"] = txt
        elif acto in ("Cambio de objeto social", "Ampliacion del objeto social", "Ampliación del objeto social"):
            d["objeto"] = txt
        elif acto in ("Ampliación de capital", "Reducción de capital"):
            d["capital"] = campo(txt, "Resultante Suscrito") or campo(txt, "Capital") or txt
        elif acto == "Cambio de denominación social":
            d["nueva_denominacion"] = txt
        elif acto == "Datos registrales":
            d["registrales"] = txt
            m = re.search(r"\bH\s+([A-Z]{1,3}\s*\d+)", txt)
            if m:
                d["hoja"] = " ".join(m.group(1).split())
            m = re.search(r"\((\d{1,2}\.\d{1,2}\.\d{2})\)", txt)
            if m:
                d["fecha_inscripcion"] = m.group(1)
        elif acto in ("Extinción", "Disolución"):
            d["situacion"] = acto + (f" ({txt})" if txt else "")
        elif acto == "Situación concursal":
            d["concurso"] = txt
        elif acto == "Página web de la sociedad":
            d["web"] = txt
    return d


def nombre_persona(borme):
    """«PEREZ GARCIA JUAN JOSE» → «Juan Jose Perez Garcia». El BORME pone primero los apellidos.

    Con 3 palabras: 2 apellidos + nombre. Con 4 o más: 2 apellidos (con partículas) + el resto.
    Es una suposición: el formulario de nombre deja corregirla antes de buscar.
    """
    p = borme.split()
    particulas = {"DE", "DEL", "LA", "LAS", "LOS", "Y", "SAN", "SANTA"}
    apellidos, i = [], 0
    while i < len(p) and len(apellidos) < 2:
        grupo = [p[i]]
        while p[i] in particulas and i + 1 < len(p):
            i += 1
            grupo.append(p[i])
        apellidos.append(" ".join(grupo))
        i += 1
    nombre = p[i:]
    if not nombre:  # «PEREZ JUAN»: un apellido y el nombre
        if len(apellidos) == 2:
            nombre, apellidos = [apellidos[1]], apellidos[:1]
        else:
            return borme.title()
    return " ".join(nombre + apellidos).title().replace(" De ", " de ").replace(" Del ", " del ") \
        .replace(" La ", " la ").replace(" Y ", " y ")
