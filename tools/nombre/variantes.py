"""Formas en que puede aparecer escrito un nombre español y cómo reconocerlas en un texto.

Se escribe siempre nombre + apellidos. La forma «Apellidos, Nombre» solo se usa por
dentro, porque así aparecen las personas en el BOE, el BORME y las listas oficiales.
"""
import re
import unicodedata

# Diminutivos e hipocorísticos habituales en España (en minúsculas y sin tildes).
# Se buscan en los dos sentidos: Francisco → Paco y Paco → Francisco.
DIMINUTIVOS = {
    "alejandro": ["alex", "alejo"], "alejandra": ["alex"], "antonio": ["toni", "tono"],
    "antonia": ["toni", "tonia"], "asuncion": ["asun"], "beatriz": ["bea"], "concepcion": ["concha", "conchi"],
    "consuelo": ["chelo"], "cristina": ["cris"], "daniel": ["dani"], "dolores": ["lola", "loli"],
    "eduardo": ["edu"], "encarnacion": ["encarna"], "enrique": ["quique"], "esperanza": ["espe"],
    "federico": ["fede"], "fernando": ["nando", "fer"], "francisco": ["paco", "curro", "fran", "quico"],
    "francisca": ["paca", "paqui"], "guadalupe": ["lupe"], "guillermo": ["guille"], "ignacio": ["nacho"],
    "inmaculada": ["inma"], "isabel": ["isa", "chabela"], "javier": ["javi"], "jesus": ["chus", "chuchi"],
    "joaquin": ["quino"], "jose": ["pepe"], "josefa": ["pepa", "fina"], "manuel": ["manolo", "manu"],
    "manuela": ["manoli"], "mercedes": ["merche"], "miguel": ["migue"], "montserrat": ["montse"],
    "nicolas": ["nico"], "patricia": ["patri"], "pilar": ["pili"], "purificacion": ["puri"],
    "rafael": ["rafa"], "ramon": ["moncho"], "remedios": ["reme"], "roberto": ["rober"],
    "rosario": ["charo"], "salvador": ["salva"], "santiago": ["santi"], "sebastian": ["sebas"],
    "teresa": ["tere"], "jose maria": ["chema", "josema"], "jose luis": ["joselu"],
    "jose antonio": ["josean"], "juan jose": ["juanjo"], "juan antonio": ["juanan"],
    "juan carlos": ["juancar"], "maria jose": ["marijose"], "maria del carmen": ["maricarmen", "mari carmen"],
    "maria dolores": ["loli", "mariloli"], "maria isabel": ["maribel"], "maria luisa": ["marisa"],
    "maria teresa": ["maite"], "maria jesus": ["chus", "marichu"], "maria victoria": ["marivi"],
}
_INVERSO = {}
for _formal, _dims in DIMINUTIVOS.items():
    for _d in _dims:
        _INVERSO.setdefault(_d, []).append(_formal)


def normal(texto: str) -> str:
    """Minúsculas, sin tildes y sin signos: «PÉREZ García, José» → «perez garcia jose»."""
    t = unicodedata.normalize("NFKD", texto or "")
    t = "".join(c for c in t if not unicodedata.combining(c)).lower()
    t = re.sub(r"[^a-z0-9]+", " ", t)
    return " ".join(t.split())


def diminutivos_de(nombre: str) -> list[str]:
    n = normal(nombre)
    return DIMINUTIVOS.get(n, []) + _INVERSO.get(n, [])


def formas(d: dict) -> dict:
    """Las formas escritas del nombre, listas para usarlas en una consulta."""
    n, a1, a2 = d["nombre"], d["apellido1"], d.get("apellido2") or ""
    completo = " ".join(x for x in (n, a1, a2) if x)
    return {
        "completo": completo,
        "corto": f"{n} {a1}",
        "invertido": f"{a1} {a2}, {n}" if a2 else f"{a1}, {n}",
        "mercantil": " ".join(x for x in (a1, a2, n) if x),  # BORME: APELLIDO1 APELLIDO2 NOMBRE
    }


def variantes(d: dict, con_diminutivos=False, estricta=False) -> list[dict]:
    """Variantes que se dan por válidas al leer un resultado, con el peso que aportan a la confianza.

    texto: cómo se muestra; patron: forma normalizada que debe aparecer entera en el texto.
    """
    n, a1, a2 = d["nombre"], d["apellido1"], d.get("apellido2") or ""
    vs = []

    def añadir(texto, etiqueta, peso, forma="completa"):
        """forma: completa (nombre y todos los apellidos), corta (falta el 2.º apellido) o invertida."""
        if estricta and forma in ("aproximada", "corta"):
            return  # estricta: solo el nombre tal cual lo escribiste (y su forma «Apellidos, Nombre»)
        p = normal(texto)
        if p and all(v["patron"] != p for v in vs):
            vs.append({"texto": texto, "patron": p, "etiqueta": etiqueta, "peso": peso, "forma": forma})

    if a2:
        añadir(f"{n} {a1} {a2}", "nombre completo", 55)
        añadir(f"{a1} {a2}, {n}", "apellidos, nombre (formato oficial)", 55, "invertida")
        añadir(f"{n} {a1}", "nombre y primer apellido", 35, "corta")
        añadir(f"{n[0]}. {a1} {a2}", "inicial y apellidos", 30, "aproximada")
        palabras = n.split()
        if len(palabras) > 1:  # nombre compuesto: «María José» → «María Pérez García»
            añadir(f"{palabras[0]} {a1} {a2}", "primer nombre y apellidos", 35, "aproximada")
    else:
        añadir(f"{n} {a1}", "nombre y apellido", 45)
        añadir(f"{a1}, {n}", "apellido, nombre (formato oficial)", 45, "invertida")
    if con_diminutivos and not estricta:
        for dim in diminutivos_de(n):
            añadir(f"{dim.title()} {a1} {a2}".strip(), f"diminutivo «{dim.title()}»", 30)
            if a2:
                añadir(f"{dim.title()} {a1}", f"diminutivo «{dim.title()}» y primer apellido", 22, "corta")
    return vs


# Palabras con mayúscula que pueden ir pegadas a un nombre sin ser otro nombre o apellido
NO_NOMBRE = {"d", "don", "dona", "sr", "sra", "srta", "dr", "dra", "el", "la", "los", "las", "de", "del", "y", "e",
             "con", "por", "para", "a", "en", "segun", "ver", "perfil", "foto", "fotos", "hoy", "ayer", "y", "que",
             "profesor", "profesora", "abogado", "abogada", "doctor", "doctora", "ingeniero", "ingeniera"}


def _palabras(texto):
    """[(palabra sin tildes, empieza en mayúscula, texto entre la anterior y esta)]"""
    t = unicodedata.normalize("NFKD", texto or "")
    t = "".join(c for c in t if not unicodedata.combining(c))
    res, fin = [], 0
    for m in re.finditer(r"[A-Za-z0-9]+", t):
        res.append((m.group().lower(), m.group()[0].isupper(), t[fin:m.start()]))
        fin = m.end()
    return res


def _pegada(p):
    """¿Es otra palabra de nombre o apellido unida al nombre buscado (solo separada por espacios)?"""
    palabra, mayuscula, separador = p
    return mayuscula and separador.strip() == "" and len(palabra) > 1 and palabra not in NO_NOMBRE


def _limpia(palabras, i, k):
    """La aparición palabras[i:i+k] no tiene otro nombre delante ni otro apellido detrás."""
    antes = palabras[i - 1] if i > 0 else None
    despues = palabras[i + k] if i + k < len(palabras) else None
    return not (antes and _pegada(antes)) and not (despues and _pegada(despues))


def _apariciones(palabras, objetivo):
    k = len(objetivo)
    return [i for i in range(len(palabras) - k + 1) if [w for w, _, _ in palabras[i:i + k]] == objetivo]


def _exacta(palabras, vs, nucleo):
    """Modo estricto: el nombre aparece exactamente como se escribió, y ninguna otra persona con
    ese nombre y apellido aparece en el mismo resultado.

    Buscando «Paco Pérez Gómez» descarta «Juan José Paco Pérez Gómez», «Paco Pérez Gómez Tolosa» y
    también una página que diga «Paco Pérez» y en otro sitio «Paco Pérez Sánchez» (puede ser otro).
    Buscando «Paco Pérez» descarta «Paco Pérez Gómez»: sin segundo apellido es exactamente «Paco Pérez».
    """
    # 1. Ninguna aparición de «nombre apellido1» puede llevar pegado otro nombre u otro apellido,
    #    salvo cuando lo que lleva detrás es justo el segundo apellido buscado.
    completos = {tuple(v["patron"].split()) for v in vs if v["forma"] == "completa"}
    for i in _apariciones(palabras, nucleo):
        if any(tuple(w for w, _, _ in palabras[i:i + len(c)]) == c for c in completos):
            continue  # es una aparición del nombre completo: se comprueba en el paso 2
        antes = palabras[i - 1] if i > 0 else None
        despues = palabras[i + len(nucleo)] if i + len(nucleo) < len(palabras) else None
        if (antes and _pegada(antes)) or (despues and _pegada(despues)):
            return None
    # 2. Debe aparecer al menos una forma válida, limpia, y ninguna sucia.
    hallada = None
    for v in vs:
        obj = v["patron"].split()
        for i in _apariciones(palabras, obj):
            if not _limpia(palabras, i, len(obj)):
                return None
            if not hallada or v["peso"] > hallada["peso"]:
                hallada = v
    return hallada


def buscar_en(texto: str, vs: list[dict], estricta=False, nucleo=None):
    """Devuelve la variante de más peso que aparece entera en el texto, o None.

    nucleo: «nombre apellido1» normalizado, para el modo estricto.
    """
    if estricta:
        return _exacta(_palabras(texto), vs, (nucleo or "").split())
    t = f" {normal(texto)} "
    hallada = [v for v in vs if f" {v['patron']} " in t]
    return max(hallada, key=lambda v: v["peso"]) if hallada else None


def aparece(texto: str, dato: str) -> bool:
    d = normal(dato)
    return bool(d) and f" {d} " in f" {normal(texto)} "
