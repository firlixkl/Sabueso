"""Validación de entradas, pistas sugeridas y nivel de confianza."""
import re
from collections import defaultdict
from urllib.parse import urlparse

TIPOS = {"alias": "Alias", "correo": "Correo", "telefono": "Teléfono"}

_VALIDOS = {
    "alias": re.compile(r"^[A-Za-z0-9._\-]{1,64}$"),
    "correo": re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$"),
    "telefono": re.compile(r"^\+?[0-9][0-9 ()\-.]{5,22}$"),
}
EMAIL = re.compile(r"(?<![\w*])[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}(?![\w*])")
# Correos de sistema que aparecen en perfiles pero no pertenecen a nadie.
CORREO_SISTEMA = re.compile(r"^(no-?reply|yes-?reply|reply|donotreply|support|soporte|info|contact|contacto|admin|"
                            r"privacy|abuse|help|ayuda|notifications?|mailer-daemon|postmaster|webmaster)([+.\-].*)?@", re.I)
TELEFONO = re.compile(r"(?<![\w*])\+\d[\d \-]{7,16}\d(?![\w*])")


def normalizar(tipo, valor):
    valor = (valor or "").strip()
    if tipo == "alias":
        valor = valor.lstrip("@")
    elif tipo == "correo":
        valor = valor.lower()
    elif tipo == "telefono":
        valor = re.sub(r"[ ()\-.]", "", valor)
    return valor


def validar(tipo, valor):
    if tipo not in TIPOS:
        return "Tipo de búsqueda desconocido."
    if not _VALIDOS[tipo].match(valor or ""):
        return {"alias": "El alias solo puede tener letras, números, punto, guion y guion bajo.",
                "correo": "El correo no parece válido.",
                "telefono": "El teléfono debe tener solo números (con prefijo +34 si es extranjero)."}[tipo]
    return None


def clave_valor(tipo, valor):
    """Forma comparable de un valor (para no sugerir lo que ya se ha buscado)."""
    valor = str(valor or "").lower()
    if tipo == "telefono":
        return re.sub(r"\D", "", valor)[-9:]
    return valor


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
    if h["tipo"] == "registro":
        return base + "registro:" + str(datos.get("dominio", h.get("url", ""))).lower().removeprefix("www.")
    return None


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
            if validar(p["tipo"], v) or clave == propia or clave in vistos:
                continue
            vistos.add(clave)
            pistas.append({**p, "valor": v, "ya_buscado": clave in buscados})
        h["pistas"] = pistas
    return hallazgos


def _nombres(h):
    d = h.get("datos") or {}
    ids = d.get("ids") or {}
    for v in (d.get("nombre"), ids.get("fullname"), ids.get("name")):
        if v and isinstance(v, str) and 2 < len(v.strip()) < 80:
            yield v.strip()


def relacionados(hallazgos):
    """Identidades relacionadas con cada búsqueda: alias, correos, teléfonos y nombres.

    Se agrupan las pistas de todas las fichas no descartadas, indicando qué
    herramientas y fichas las respaldan.
    """
    res = {}
    for h in hallazgos:
        if h.get("estado") == "descartado":
            continue
        b = res.setdefault(h["busqueda_id"], {"alias": {}, "correo": {}, "telefono": {}, "nombre": {}})
        for p in h.get("pistas") or []:
            e = b[p["tipo"]].setdefault(clave_valor(p["tipo"], p["valor"]),
                                        {"valor": p["valor"], "herramientas": set(), "fichas": [],
                                         "motivos": set(), "ya_buscado": p.get("ya_buscado", False),
                                         "origen_id": h["id"]})
            e["herramientas"].add(h["herramienta"])
            e["fichas"].append(h["orden"])
            if p.get("motivo"):
                e["motivos"].add(p["motivo"])
        for n in _nombres(h):
            e = b["nombre"].setdefault(n.lower(), {"valor": n, "herramientas": set(), "fichas": [], "motivos": set()})
            e["herramientas"].add(h["herramienta"])
            e["fichas"].append(h["orden"])
    salida = {}
    for bid, grupos in res.items():
        salida[bid] = {t: sorted(({**e, "herramientas": sorted(e["herramientas"]), "motivos": sorted(e["motivos"]),
                                   "fichas": sorted(set(e["fichas"]))} for e in g.values()),
                                 key=lambda e: (-len(e["herramientas"]), -len(e["fichas"]), e["valor"].lower()))
                       for t, g in grupos.items()}
    return salida
