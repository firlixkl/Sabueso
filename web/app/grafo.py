"""Grafo de relaciones de un caso: une todo lo que han encontrado las herramientas.

Nodos: cada búsqueda del caso, las entidades que las fuentes marcan en
datos.entidades y lo que se deduce de las fichas que no las marcan (cuentas,
servicios en los que está registrado un correo, filtraciones, páginas que lo
mencionan) más sus pistas.

Solo entran las fichas que se han dado por VÁLIDAS: lo pendiente y lo descartado
no aparece. Las búsquedas del caso solo salen si tienen algo validado colgando. Aristas: datos.relaciones, la búsqueda → lo que ha
encontrado y la pista seguida → la búsqueda que salió de ella.

Los nodos iguales se unen aunque vengan de búsquedas distintas (mismo tipo y
mismo valor normalizado), así se ve qué tienen en común. Cada nodo y cada arista recuerdan qué fichas los respaldan.
"""
import re
from urllib.parse import urlparse

from . import analisis

# Tipo de búsqueda → tipo de nodo
NODO_DE_BUSQUEDA = {"nombre": "persona", "alias": "alias", "correo": "correo", "telefono": "telefono",
                    "imagen": "imagen", "empresa": "empresa", "dominio": "dominio"}
# Tipo de pista → tipo de nodo
NODO_DE_PISTA = {**NODO_DE_BUSQUEDA, "nombre": "persona"}
CIF = re.compile(r"^[A-Z]\d{7}[0-9A-J]$")


def _clave(tipo, valor):
    v = str(valor or "").strip()
    if tipo == "persona":
        return analisis.clave_valor("nombre", v)
    if tipo == "empresa":
        return v.upper() if CIF.match(v.upper()) else analisis.nucleo_empresa(v)
    if tipo in ("correo", "dominio", "subdominio", "alias", "telefono"):
        return analisis.clave_valor(tipo, v)
    if tipo == "web":
        return v.lower().rstrip("/").removeprefix("https://").removeprefix("http://").removeprefix("www.")
    if tipo in ("imagen", "ip"):
        return v.lower()
    return " ".join(v.lower().split())


def _partir(ident):
    tipo, _, valor = str(ident).partition(":")
    return tipo, valor


def _sitio(url):
    try:
        return (urlparse(url).hostname or "").removeprefix("www.")
    except ValueError:
        return ""


class _Grafo:
    def __init__(self):
        self.nodos, self.aristas = {}, {}
        self._n = 0  # contador de aristas: el id no se repite aunque se borren aristas al fundir nodos

    def nodo(self, tipo, valor, ficha=None, raiz=None, **props):
        if not valor:
            return None
        nid = f"{tipo}:{_clave(tipo, valor)}"
        n = self.nodos.get(nid)
        if n is None:
            n = self.nodos[nid] = {"id": nid, "tipo": tipo, "valor": str(valor), "props": {}, "fichas": {},
                                   "busquedas": []}
        for k, v in props.items():
            if v not in (None, "", [], {}) and k not in ("id", "tipo", "valor"):
                n["props"].setdefault(k, v)
        if ficha:
            n["fichas"][ficha["id"]] = ficha
        if raiz is not None and raiz not in n["busquedas"]:
            n["busquedas"].append(raiz)
        return nid

    def id_de(self, ident, ficha=None):
        tipo, valor = _partir(ident)
        return self.nodo(tipo, valor, ficha)

    def arista(self, origen, destino, tipo, ficha=None, **props):
        if not origen or not destino or origen == destino:
            return
        clave = (origen, destino, tipo)
        a = self.aristas.get(clave)
        if a is None:
            self._n += 1
            a = self.aristas[clave] = {"id": f"e{self._n}", "origen": origen, "destino": destino,
                                       "tipo": tipo, "props": {}, "fichas": {}}
        for k, v in props.items():
            if v not in (None, "", [], {}):
                a["props"].setdefault(k, v)
        if ficha:
            a["fichas"][ficha["id"]] = ficha

    def unido(self, a, b):
        return any({x["origen"], x["destino"]} == {a, b} for x in self.aristas.values())


def _resumen_ficha(h):
    return {"id": h["id"], "orden": h["orden"], "herramienta": h["herramienta"], "estado": h["estado"],
            "titulo": h["titulo"], "confianza": h.get("confianza_final", h.get("confianza")),
            "busqueda_id": h["busqueda_id"]}


def _derivados(g, h, raiz, f):
    """Lo que dice una ficha sin entidades marcadas: cuenta, registro, filtración o mención."""
    d = h.get("datos") or {}
    url, tipo, b_tipo = h.get("url"), h["tipo"], h.get("busqueda_tipo")
    if tipo in ("cuenta", "perfil") and (url or d.get("sitio")):
        sitio = d.get("sitio") or _sitio(url)
        usuario = d.get("usuario") or d.get("alias") or (h.get("busqueda_valor") if b_tipo == "alias" else "")
        valor = f"{sitio}/{usuario}" if usuario else (url or sitio)
        n = g.nodo("cuenta", valor, f, red=sitio, alias=usuario, url=url, titulo=h["titulo"])
        # Buscando por nombre, un perfil es un candidato: puede ser de otra persona que se llame igual.
        g.arista(raiz, n, "posible_perfil" if b_tipo == "nombre" else "tiene_cuenta", f, deducido=b_tipo == "nombre")
        return n
    if tipo == "registro" and h["herramienta"] in ("Holehe", "Ignorant") or (tipo == "registro" and d.get("metodo")):
        n = g.nodo("servicio", d.get("dominio") or _sitio(url) or h["titulo"], f, url=url)
        g.arista(raiz, n, "registrado_en", f)
        return n
    if tipo == "filtracion":
        n = g.nodo("filtracion", d.get("brecha") or h["titulo"], f, fecha=d.get("fecha"), registros=d.get("registros"))
        g.arista(raiz, n, "aparece_en_filtracion", f)
        return n
    if url:
        n = g.nodo("web", url, f, sitio=_sitio(url), titulo=h["titulo"])
        g.arista(raiz, n, "mencionado_en", f, deducido=b_tipo == "nombre")
        return n
    return None


def construir(busquedas, hallazgos, manuales=()):
    g = _Grafo()
    raices, por_hallazgo = {}, {}

    for b in busquedas:
        tipo = NODO_DE_BUSQUEDA.get(b["tipo"], b["tipo"])
        valor = (b.get("extra") or {}).get("nombre") if b["tipo"] == "imagen" else None
        nid = g.nodo(tipo, b["valor"], raiz=b["id"], nombre=valor)
        g.nodos[nid]["raiz"] = True
        raices[b["id"]] = nid

    # Una búsqueda por CIF y la empresa con ese CIF son el mismo nodo.
    alias_cif = {}

    for h in hallazgos:
        if h.get("estado") != "valido":
            continue
        raiz = raices.get(h["busqueda_id"])
        if not raiz:
            continue
        f = _resumen_ficha(h)
        d = h.get("datos") or {}
        ents, rels = d.get("entidades") or [], d.get("relaciones") or []
        principal = None
        for e in ents:
            if not isinstance(e, dict) or not e.get("tipo") or not e.get("valor"):
                continue
            props = {k: v for k, v in e.items() if k not in ("id", "tipo", "valor")}
            nid = g.nodo(e["tipo"], e["valor"], f, **props)
            if e.get("id"):
                alias_cif[e["id"]] = nid
            cif = str(e.get("cif") or "").upper()
            if cif and f"empresa:{cif}" in g.nodos and g.nodos[f"empresa:{cif}"].get("raiz"):
                alias_cif[f"empresa:{cif}"] = nid
            principal = principal or nid
        for r in rels:
            if not isinstance(r, dict):
                continue
            o = alias_cif.get(r.get("origen")) or g.id_de(r.get("origen", ""), f)
            de = alias_cif.get(r.get("destino")) or g.id_de(r.get("destino", ""), f)
            props = {k: v for k, v in r.items() if k not in ("origen", "destino", "tipo")}
            g.arista(o, de, r.get("tipo") or "relacionado", f, **props)
        if not ents:
            principal = _derivados(g, h, raiz, f)
        elif principal and principal != raiz and not g.unido(raiz, principal) and raiz not in {
                g.id_de(x.get("id", "")) for x in ents if isinstance(x, dict)}:
            g.arista(raiz, principal, "resultado", f)
        for p in h.get("pistas") or []:
            tipo = NODO_DE_PISTA.get(p.get("tipo"))
            if not tipo or not p.get("valor"):
                continue
            n = g.nodo(tipo, p["valor"], f)
            if not any(n in (a["origen"], a["destino"]) for a in g.aristas.values() if h["id"] in a["fichas"]):
                g.arista(principal or raiz, n, "pista", f, motivo=p.get("motivo"), relacion=p.get("relacion"))
        por_hallazgo[h["id"]] = principal or raiz

    # Búsquedas por CIF: se funden con la empresa que tiene ese CIF.
    for viejo, nuevo in alias_cif.items():
        if viejo in g.nodos and viejo != nuevo and g.nodos[viejo].get("raiz"):
            _fundir(g, viejo, nuevo)
            for bid, r in raices.items():
                if r == viejo:
                    raices[bid] = nuevo

    # Pista seguida: de la ficha de origen a la búsqueda que salió de ella.
    por_id = {h["id"]: h for h in hallazgos}
    for b in busquedas:
        oh = b.get("origen_hallazgo_id")
        if oh and oh in por_id and por_id[oh].get("estado") == "valido":
            origen = por_hallazgo.get(oh) or raices.get(por_id[oh]["busqueda_id"])
            if origen and not g.unido(origen, raices[b["id"]]):
                g.arista(origen, raices[b["id"]], "pista_seguida", _resumen_ficha(por_id[oh]))

    # Relaciones creadas a mano por el investigador: siempre se ven, con sus dos datos.
    for m in manuales:
        o = m["origen"] if m["origen"] in g.nodos else g.nodo(m["origen_tipo"], m["origen_valor"])
        d = m["destino"] if m["destino"] in g.nodos else g.nodo(m["destino_tipo"], m["destino_valor"])
        if o and d and o != d:
            g.aristas[(o, d, f"manual:{m['id']}")] = {
                "id": f"m{m['id']}", "origen": o, "destino": d, "tipo": m["tipo"], "fichas": {}, "manual": True,
                "relacion_id": m["id"], "props": {"nota": m.get("nota") or "", "creado": m["creado"], "editado": m.get("editado")}}

    # Búsquedas sin nada validado: fuera.
    unidos = {x for a in g.aristas.values() for x in (a["origen"], a["destino"])}
    nodos = []
    for n in g.nodos.values():
        if n.get("raiz") and not n["fichas"] and n["id"] not in unidos:
            continue
        fichas = sorted(n["fichas"].values(), key=lambda x: x["orden"])
        estado = ("valido" if any(x["estado"] == "valido" for x in fichas)
                  else "pendiente" if fichas else ("raiz" if n.get("raiz") else "pendiente"))
        nodos.append({"id": n["id"], "tipo": n["tipo"], "valor": n["valor"], "props": n["props"],
                      "raiz": bool(n.get("raiz")), "busquedas": n["busquedas"], "fichas": fichas, "estado": estado})
    aristas = []
    for a in g.aristas.values():
        if a["origen"] not in g.nodos or a["destino"] not in g.nodos:
            continue
        fichas = sorted(a["fichas"].values(), key=lambda x: x["orden"])
        aristas.append({"id": a["id"], "origen": a["origen"], "destino": a["destino"], "tipo": a["tipo"],
                        "props": a["props"], "fichas": fichas, "manual": bool(a.get("manual")),
                        "relacion_id": a.get("relacion_id"),
                        "estado": "valido" if a.get("manual") or any(x["estado"] == "valido" for x in fichas) else "pendiente"})
    return {"nodos": nodos, "aristas": aristas}


def _fundir(g, viejo, nuevo):
    v = g.nodos.pop(viejo)
    n = g.nodos[nuevo]
    n["raiz"] = True
    n["fichas"].update(v["fichas"])
    n["busquedas"] += [x for x in v["busquedas"] if x not in n["busquedas"]]
    for k, val in v["props"].items():
        n["props"].setdefault(k, val)
    n["props"].setdefault("cif", v["valor"])
    for clave in list(g.aristas):
        a = g.aristas[clave]
        if viejo in (a["origen"], a["destino"]):
            del g.aristas[clave]
            o = nuevo if a["origen"] == viejo else a["origen"]
            d = nuevo if a["destino"] == viejo else a["destino"]
            if o != d:
                for f in a["fichas"].values():
                    g.arista(o, d, a["tipo"], f, **a["props"])
