"""Sabueso · API y web local."""
import json
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import ajustes, analisis, db, evidencias, grafo, imagenes, informe, runner

ESTATICOS = Path(__file__).resolve().parent.parent / "static"


@asynccontextmanager
async def _ciclo(_app):
    # Al arrancar: base de datos lista, búsquedas interrumpidas marcadas y restos borrados.
    # (Sustituye a @app.on_event("startup"), que FastAPI ya da por obsoleto.)
    db.con()
    runner.recuperar_interrumpidas()
    imagenes.limpiar_huerfanas()
    yield


app = FastAPI(title="Sabueso", docs_url="/api/docs", redoc_url=None, lifespan=_ciclo)


@app.middleware("http")
async def sin_cache(request, call_next):
    r = await call_next(request)
    if request.url.path.startswith("/api/"):
        r.headers["Cache-Control"] = "no-store"
    return r


# ---------- Modelos ----------
class CasoNuevo(BaseModel):
    nombre: str


class CasoCambio(BaseModel):
    nombre: str | None = None
    notas: str | None = None


class BusquedaNueva(BaseModel):
    tipo: str
    valor: str = ""
    datos: dict | None = None  # búsqueda por nombre: nombre, apellido1, apellido2, ciudad, empresa…
    herramientas: list[str] | None = None
    origen_hallazgo_id: int | None = None
    contexto: dict | None = None  # al seguir una pista: qué es respecto a lo buscado, cargo, empresa, fuente…


class HallazgoCambio(BaseModel):
    estado: str | None = None
    nota: str | None = None


class Confirmacion(BaseModel):
    confirmar: str


# ---------- Utilidades ----------
def _caso(caso_id):
    c = db.una("SELECT * FROM casos WHERE id=?", caso_id)
    if not c:
        raise HTTPException(404, "El caso no existe.")
    return c


def _resumen(caso_id):
    r = db.una("SELECT COUNT(*) total, SUM(estado='valido') validos, SUM(estado='descartado') descartados, "
               "SUM(estado='pendiente') pendientes FROM hallazgos WHERE caso_id=? AND tipo!='tecnica'", caso_id)
    r["busquedas"] = db.una("SELECT COUNT(*) n FROM busquedas WHERE caso_id=?", caso_id)["n"]
    r["en_curso"] = db.una("SELECT COUNT(*) n FROM ejecuciones e JOIN busquedas b ON b.id=e.busqueda_id "
                           "WHERE b.caso_id=? AND e.estado IN ('pendiente','ejecutando')", caso_id)["n"]
    r["capturando"] = db.una("SELECT COUNT(*) n FROM evidencias v JOIN hallazgos h ON h.id=v.hallazgo_id "
                             "WHERE h.caso_id=? AND v.estado IN ('pendiente','capturando')", caso_id)["n"]
    return {k: v or 0 for k, v in r.items()}


def _hallazgos(caso_id, busqueda_id=None):
    sql = ("SELECT h.*, b.id busqueda_id, b.tipo busqueda_tipo, b.valor busqueda_valor FROM hallazgos h "
           "JOIN ejecuciones e ON e.id=h.ejecucion_id JOIN busquedas b ON b.id=e.busqueda_id WHERE h.caso_id=?")
    args = [caso_id]
    if busqueda_id:
        sql += " AND b.id=?"
        args.append(busqueda_id)
    hs = _integras(db.todas(sql + " ORDER BY h.orden", *args))
    todas = db.todas("SELECT tipo, valor FROM busquedas WHERE caso_id=?", caso_id)
    if busqueda_id:  # la corroboración se calcula siempre con todo el caso
        completo = _con_evidencia(analisis.enriquecer(_integras(db.todas(sql + " ORDER BY h.orden", caso_id)), todas))
        por_id = {h["id"]: h for h in completo}
        return [por_id[h["id"]] for h in hs]
    return _con_evidencia(analisis.enriquecer(hs, todas))


def _integras(hs):
    """Comprueba la huella de cada ficha con su contenido TAL COMO ESTÁ GUARDADO, antes de enriquecerla:
    enriquecer() cambia las pistas (contexto, «ya buscado»…) y la huella dejaría de coincidir."""
    for h in hs:
        h["integra"] = evidencias.integra(h)
    return hs


def _con_evidencia(hs):
    """Añade a cada ficha su captura (archivo, fecha, SHA-256) y si su contenido sigue íntegro."""
    if not hs:
        return hs
    ids = [h["id"] for h in hs]
    marcas = ",".join("?" * len(ids))
    evs = {v["hallazgo_id"]: v for v in db.todas(
        f"SELECT hallazgo_id, estado, url_final, titulo, http, archivo, sha256, html, html_sha256, tipo, fecha, error "
        f"FROM evidencias WHERE hallazgo_id IN ({marcas})", *ids)}
    for h in hs:
        v = evs.get(h["id"])
        if v:
            v["archivo"], v["html"] = bool(v["archivo"]), bool(v["html"])  # la ruta no sale de la web
        h["evidencia"] = v
    return hs


# ---------- Herramientas ----------
def _conectadas():
    """Qué herramientas que necesitan configuración están listas."""
    datos = ajustes.cargar()
    return {
        "h8mail": any(k.startswith("H8_") and v for k, v in datos.items()),
        "ghunt": bool(runner.ghunt_estado().get("conectado")),
        "empresa_opencorporates": bool(datos.get("OPENCORPORATES_API_TOKEN")),
    }


@app.get("/api/herramientas")
def herramientas():
    disp = runner.disponibles()
    con = _conectadas()
    return [{"id": k, **{x: h[x] for x in ("nombre", "tipos", "descripcion")}, "disponible": disp.get(k, False),
             "conectada": con.get(k, True), "requiere": h.get("requiere"),
             "desmarcada": h.get("desmarcada", False), "aviso": h.get("aviso")}
            for k, h in runner.HERRAMIENTAS.items()]


# ---------- Conexiones ----------
class CambioAjustes(BaseModel):
    valores: dict[str, str]


class TextoGHunt(BaseModel):
    texto: str


@app.get("/api/ajustes")
def ver_ajustes():
    v = ajustes.vista()
    v["ghunt"] = runner.ghunt_estado()
    return v


@app.put("/api/ajustes")
def cambiar_ajustes(d: CambioAjustes):
    for k, val in d.valores.items():
        p = next((p for p in ajustes.PREFERENCIAS if p["clave"] == k), None)
        if p and p["tipo"] == "numero" and val.strip():
            try:
                n = int(val)
            except ValueError:
                raise HTTPException(422, f"«{p['nombre']}» tiene que ser un número.")
            if not p["min"] <= n <= p["max"]:
                raise HTTPException(422, f"«{p['nombre']}» tiene que estar entre {p['min']} y {p['max']}.")
        if k == "REGION_TELEFONO" and val.strip() and not (len(val.strip()) == 2 and val.strip().isalpha()):
            raise HTTPException(422, "El país tiene que ser un código de dos letras, por ejemplo ES.")
    ajustes.guardar({k: (v.upper() if k == "REGION_TELEFONO" else v) for k, v in d.valores.items()})
    return ver_ajustes()


@app.post("/api/ajustes/ghunt")
def conectar_ghunt(d: TextoGHunt):
    if len(d.texto.strip()) < 20:
        raise HTTPException(422, "Ese texto es demasiado corto: copia el texto completo que da la extensión.")
    ok, salida = runner.ghunt_conectar(d.texto)
    if not ok:
        raise HTTPException(422, salida[-600:] or "No se pudo iniciar sesión en GHunt.")
    return {"mensaje": salida, **runner.ghunt_estado()}


@app.delete("/api/ajustes/ghunt", status_code=204)
def desconectar_ghunt():
    runner.ghunt_desconectar()
    return Response(status_code=204)


# ---------- Casos ----------
@app.get("/api/casos")
def casos():
    return [{**c, "resumen": _resumen(c["id"])} for c in db.todas("SELECT * FROM casos ORDER BY id DESC")]


@app.post("/api/casos", status_code=201)
def crear_caso(d: CasoNuevo):
    nombre = d.nombre.strip()
    if not nombre:
        raise HTTPException(422, "El caso necesita un nombre.")
    with db.tx() as c:
        cid = c.execute("INSERT INTO casos (numero, nombre, creado) VALUES ('', ?, ?)",
                        (nombre[:120], db.ahora())).lastrowid
        c.execute("UPDATE casos SET numero=? WHERE id=?", (f"{datetime.now().year}-{cid:03d}", cid))
    return _caso(cid)


@app.get("/api/casos/{caso_id}")
def ver_caso(caso_id: int):
    c = _caso(caso_id)
    bs = db.todas("SELECT * FROM busquedas WHERE caso_id=? ORDER BY id DESC", caso_id)
    for b in bs:
        b["ejecuciones"] = db.todas(
            "SELECT id, herramienta, estado, resultado, cobertura, inicio, fin, error, avisos, comando, salida_sha256,"
            " (SELECT COUNT(*) FROM hallazgos h WHERE h.ejecucion_id=e.id) n_hallazgos "
            "FROM ejecuciones e WHERE busqueda_id=? ORDER BY id", b["id"])
        for e in b["ejecuciones"]:
            # Una herramienta que ya no existe (búsquedas de versiones antiguas) no rompe el caso.
            e["nombre"] = runner.HERRAMIENTAS.get(e["herramienta"], {}).get("nombre", e["herramienta"])
            e["resultado_texto"] = RESULTADOS.get(e["resultado"] or _resultado_antiguo(e), "")
        b["n_hallazgos"] = db.una("SELECT COUNT(*) n FROM hallazgos h JOIN ejecuciones e ON e.id=h.ejecucion_id "
                                  "WHERE e.busqueda_id=? AND h.tipo!='tecnica'", b["id"])["n"]
        if b["origen_hallazgo_id"]:
            o = db.una("SELECT orden, titulo, url FROM hallazgos WHERE id=?", b["origen_hallazgo_id"])
            if o and (b.get("extra") or {}).get("contexto"):
                o["contexto"] = b["extra"]["contexto"]
            b["origen"] = o
        b["enlaces"] = analisis.enlaces_preparados(b)
        if b["tipo"] == "imagen":
            b["imagen_url"] = f"/api/busquedas/{b['id']}/imagen" if imagenes.de_busqueda(b) else None
    _vinculos_imagenes(caso_id, bs)
    return {**c, "resumen": _resumen(caso_id), "busquedas": bs}


# Lo que significa cada resultado. «No encontrado» solo si todas las fuentes respondieron.
RESULTADOS = {
    "encontrado": "Encontrado",
    "no_encontrado": "No encontrado",
    "incompleto": "No encontrado en lo consultado (algunas fuentes no respondieron)",
    "no_consultado": "No se pudo consultar",
    "sin_cobertura": "Sin resultados (versión antigua de la herramienta: no indica si todas las fuentes respondieron)",
}


def _resultado_antiguo(e):
    """Búsquedas guardadas antes de distinguir los resultados."""
    if e["estado"] == "error":
        return "no_consultado"
    if e["estado"] != "ok":
        return None
    return "encontrado" if e.get("n_hallazgos") else "sin_cobertura"


@app.patch("/api/casos/{caso_id}")
def cambiar_caso(caso_id: int, d: CasoCambio):
    _caso(caso_id)
    if d.nombre is not None and d.nombre.strip():
        db.ejecutar("UPDATE casos SET nombre=? WHERE id=?", d.nombre.strip()[:120], caso_id)
    if d.notas is not None:
        db.ejecutar("UPDATE casos SET notas=? WHERE id=?", d.notas[:20000], caso_id)
    return _caso(caso_id)


@app.delete("/api/casos/{caso_id}", status_code=204)
def borrar_caso(caso_id: int):
    _caso(caso_id)
    db.ejecutar("DELETE FROM casos WHERE id=?", caso_id)
    evidencias.borrar_caso(caso_id)
    db.compactar()
    imagenes.borrar_caso(caso_id)
    return Response(status_code=204)


@app.post("/api/borrar-todo", status_code=204)
def borrar_todo(d: Confirmacion):
    if d.confirmar != "BORRAR":
        raise HTTPException(422, "Escribe BORRAR para confirmar.")
    db.ejecutar("DELETE FROM casos")
    evidencias.borrar_todo()
    db.compactar()
    imagenes.borrar_todo()
    return Response(status_code=204)


@app.post("/api/restablecer", status_code=204)
def restablecer(d: Confirmacion):
    """Borra toda la información: casos, claves, sesión de GHunt y preferencias."""
    if d.confirmar != "BORRAR":
        raise HTTPException(422, "Escribe BORRAR para confirmar.")
    db.ejecutar("DELETE FROM casos")
    evidencias.borrar_todo()
    db.compactar()
    imagenes.borrar_todo()
    ajustes.restablecer()
    try:
        runner.ghunt_desconectar()
    except Exception:  # noqa: BLE001 (si la imagen no existe, no hay sesión que borrar)
        pass
    runner.recuperar_interrumpidas()  # elimina contenedores de búsquedas que quedaran
    return Response(status_code=204)


# ---------- Búsquedas ----------
@app.post("/api/casos/{caso_id}/busquedas", status_code=201)
def buscar(caso_id: int, d: BusquedaNueva):
    _caso(caso_id)
    extra = {}
    if d.tipo == "imagen":
        raise HTTPException(422, "La búsqueda por imagen se lanza desde la pestaña Imagen.")
    if d.tipo == "nombre":
        campos = d.datos
        if not campos:  # sin campos (p. ej. desde una pista): «Nombre Apellido1 Apellido2»
            v = analisis.normalizar("nombre", d.valor)
            error = analisis.validar("nombre", v)
            if error:
                raise HTTPException(422, error)
            campos = analisis.separar_nombre(v)
        if d.contexto:  # una persona que sale de una pista: su empresa y su cargo ayudan a afinar
            campos = {**campos}
            if not campos.get("empresa") and d.contexto.get("organizacion"):
                campos["empresa"] = str(d.contexto["organizacion"])[:80]
            if not campos.get("profesion") and d.contexto.get("cargo"):
                campos["profesion"] = str(d.contexto["cargo"])[:80]
        error, extra, valor = analisis.datos_nombre(campos)
        if error and d.contexto and not d.datos:  # si el contexto no pasa la validación, se busca sin él
            error, extra, valor = analisis.datos_nombre(analisis.separar_nombre(analisis.normalizar("nombre", d.valor)))
    else:
        valor = analisis.normalizar(d.tipo, d.valor)
        error = analisis.validar(d.tipo, valor)
    if error:
        raise HTTPException(422, error)
    contexto = analisis.limpiar_contexto(d.contexto) if d.origen_hallazgo_id else None
    if contexto:
        extra = {**(extra or {}), "contexto": contexto}
    return _crear_busqueda(caso_id, d.tipo, valor, extra, d.herramientas, d.origen_hallazgo_id)


def _crear_busqueda(caso_id, tipo, valor, extra, herramientas, origen_hallazgo_id):
    posibles = [k for k, h in runner.HERRAMIENTAS.items() if tipo in h["tipos"]]
    # Por defecto (p. ej. al seguir una pista): ni las desmarcadas ni las que necesitan una conexión que falta.
    con = _conectadas() if any(runner.HERRAMIENTAS[k].get("requiere") for k in posibles) else {}
    por_defecto = [k for k in posibles if not runner.HERRAMIENTAS[k].get("desmarcada") and con.get(k, True)]
    elegidas = [k for k in (herramientas if herramientas is not None else por_defecto) if k in posibles]
    if not elegidas:
        raise HTTPException(422, "Elige al menos una herramienta.")
    if origen_hallazgo_id and not db.una("SELECT id FROM hallazgos WHERE id=? AND caso_id=?",
                                         origen_hallazgo_id, caso_id):
        raise HTTPException(422, "La pista de origen no pertenece a este caso.")
    with db.tx() as c:
        bid = c.execute("INSERT INTO busquedas (caso_id, tipo, valor, extra, origen_hallazgo_id, creado) "
                        "VALUES (?,?,?,?,?,?)",
                        (caso_id, tipo, valor, json.dumps(extra, ensure_ascii=False), origen_hallazgo_id,
                         db.ahora())).lastrowid
        ids = [c.execute("INSERT INTO ejecuciones (busqueda_id, herramienta) VALUES (?,?)", (bid, k)).lastrowid
               for k in elegidas]
    for i in ids:
        runner.lanzar(i)
    return {"id": bid, "tipo": tipo, "valor": valor, "herramientas": elegidas}


@app.post("/api/casos/{caso_id}/imagen", status_code=201)
async def buscar_imagen(caso_id: int, request: Request, nombre: str = "", url: str = "", herramientas: str = ""):
    """Búsqueda por imagen: el cuerpo es el archivo tal cual (o vacío si se da una URL)."""
    _caso(caso_id)
    cuerpo = await request.body()
    if len(cuerpo) > imagenes.MAX_BYTES:
        raise HTTPException(413, "La imagen pesa más de 25 MB.")
    url = url.strip()
    elegidas = [x for x in herramientas.split(",") if x] or None

    def crear():
        contenido, nombre_url = (cuerpo, None) if cuerpo else imagenes.descargar(url)
        extra = imagenes.guardar(caso_id, contenido, nombre or nombre_url or "", url=url or None)
        return _crear_busqueda(caso_id, "imagen", extra["sha256"], extra, elegidas, None)

    if not cuerpo and not url:
        raise HTTPException(422, "Elige una imagen o pega su URL.")
    try:
        return await run_in_threadpool(crear)
    except ValueError as e:
        imagenes.limpiar_huerfanas()
        raise HTTPException(422, str(e)) from e
    except HTTPException:
        imagenes.limpiar_huerfanas()
        raise


def _distancia(a, b):
    try:
        return bin(int(a, 16) ^ int(b, 16)).count("1")
    except (TypeError, ValueError):
        return 99


def _vinculos_imagenes(caso_id, busquedas):
    """Relaciones entre las imágenes del caso: misma foto (hash perceptual), misma cámara (nº de serie), mismo sitio."""
    tecnicas = {t["busqueda_id"]: t for t in db.todas(
        "SELECT h.datos, e.busqueda_id FROM hallazgos h JOIN ejecuciones e ON e.id=h.ejecucion_id "
        "WHERE h.caso_id=? AND h.tipo='tecnica'", caso_id)}
    imgs = [b for b in busquedas if b["tipo"] == "imagen"]
    for b in imgs:
        b["vinculos"] = []
        d = (tecnicas.get(b["id"]) or {}).get("datos") or {}
        for o in imgs:
            if o is b:
                continue
            od = (tecnicas.get(o["id"]) or {}).get("datos") or {}
            nombre = (o.get("extra") or {}).get("nombre") or o["valor"][:12]
            motivos = []
            if o["valor"] == b["valor"]:
                motivos.append("es exactamente el mismo archivo (mismo SHA-256)")
            elif min(_distancia(d.get("phash"), od.get("phash")), _distancia(d.get("dhash"), od.get("dhash"))) <= 10:
                motivos.append("es la misma foto (recomprimida, reducida o retocada)")
            if d.get("serie") and d.get("serie") == od.get("serie"):
                motivos.append(f"se hizo con la misma cámara (nº de serie {d['serie']})")
            if d.get("lat") is not None and od.get("lat") is not None and \
                    abs(d["lat"] - od["lat"]) < 0.002 and abs(d["lon"] - od["lon"]) < 0.002:
                motivos.append("se hizo en el mismo sitio (menos de ~200 m)")
            if motivos:
                b["vinculos"].append({"busqueda_id": o["id"], "nombre": nombre, "motivos": motivos})


@app.post("/api/busquedas/{busqueda_id}/inversa", status_code=201)
def lanzar_inversa(busqueda_id: int):
    """Lanza después la búsqueda inversa de una imagen ya analizada."""
    b = db.una("SELECT * FROM busquedas WHERE id=?", busqueda_id)
    if not b or b["tipo"] != "imagen":
        raise HTTPException(404, "La búsqueda de imagen no existe.")
    if not imagenes.de_busqueda(b):
        raise HTTPException(422, "La imagen ya no está guardada en este equipo.")
    if db.una("SELECT id FROM ejecuciones WHERE busqueda_id=? AND herramienta='imagen_inversa' "
              "AND estado IN ('pendiente','ejecutando')", busqueda_id):
        raise HTTPException(422, "La búsqueda inversa ya está en marcha.")
    eid = db.ejecutar("INSERT INTO ejecuciones (busqueda_id, herramienta) VALUES (?, 'imagen_inversa')", busqueda_id)
    runner.lanzar(eid)
    return {"id": eid}


@app.get("/api/hallazgos/{hallazgo_id}/miniatura")
def miniatura_coincidencia(hallazgo_id: int):
    h = db.una("SELECT datos FROM hallazgos WHERE id=?", hallazgo_id)
    p = imagenes.ruta_miniatura(((h or {}).get("datos") or {}).get("miniatura"))
    if not p:
        raise HTTPException(404, "Sin miniatura.")
    return FileResponse(p, media_type="image/jpeg",
                        headers={"Content-Security-Policy": "default-src 'none'", "X-Content-Type-Options": "nosniff"})


@app.get("/api/busquedas/{busqueda_id}/imagen")
def ver_imagen(busqueda_id: int, descargar: bool = False):
    b = db.una("SELECT * FROM busquedas WHERE id=?", busqueda_id)
    p = imagenes.de_busqueda(b) if b else None
    if not p:
        raise HTTPException(404, "La imagen no existe.")
    x = b["extra"]
    return FileResponse(p, media_type=x.get("mime") or "application/octet-stream", filename=x.get("nombre"),
                        content_disposition_type="attachment" if descargar else "inline",
                        headers={"Content-Security-Policy": "default-src 'none'", "X-Content-Type-Options": "nosniff"})


@app.delete("/api/busquedas/{busqueda_id}", status_code=204)
def borrar_busqueda(busqueda_id: int):
    b = db.una("SELECT * FROM busquedas WHERE id=?", busqueda_id)
    if not b:
        raise HTTPException(404, "La búsqueda no existe.")
    ejecs = [x["id"] for x in db.todas("SELECT id FROM ejecuciones WHERE busqueda_id=?", busqueda_id)]
    archivos = db.todas("SELECT v.archivo, v.html FROM evidencias v JOIN hallazgos h ON h.id=v.hallazgo_id "
                        "JOIN ejecuciones e ON e.id=h.ejecucion_id WHERE e.busqueda_id=?", busqueda_id)
    db.ejecutar("DELETE FROM busquedas WHERE id=?", busqueda_id)
    evidencias.borrar_archivos(archivos)
    db.compactar()
    imagenes.borrar_si_no_se_usa(b)
    imagenes.borrar_coincidencias(b["caso_id"], ejecs)  # la imagen se borra si ninguna otra búsqueda del caso la usa
    return Response(status_code=204)


@app.get("/api/ejecuciones/{ejecucion_id}/registro")
def registro(ejecucion_id: int):
    e = db.una("SELECT comando, registro, error FROM ejecuciones WHERE id=?", ejecucion_id)
    if not e:
        raise HTTPException(404)
    return e


# ---------- Hallazgos ----------
@app.get("/api/casos/{caso_id}/hallazgos")
def hallazgos(caso_id: int, busqueda_id: int | None = None):
    _caso(caso_id)
    return _hallazgos(caso_id, busqueda_id)


@app.get("/api/casos/{caso_id}/relacionados")
def relacionados(caso_id: int):
    _caso(caso_id)
    return analisis.relacionados(_hallazgos(caso_id), db.todas("SELECT tipo, valor FROM busquedas WHERE caso_id=?", caso_id))


@app.get("/api/casos/{caso_id}/grafo")
def grafo_caso(caso_id: int):
    """Grafo de relaciones de todo el caso: nodos (datos) y aristas (cómo se relacionan)."""
    _caso(caso_id)
    return grafo.construir(db.todas("SELECT * FROM busquedas WHERE caso_id=? ORDER BY id", caso_id), _hallazgos(caso_id),
                           _relaciones(caso_id))


# ---------- Relaciones creadas a mano en el grafo ----------
class RelacionNueva(BaseModel):
    origen: str
    origen_tipo: str
    origen_valor: str
    destino: str
    destino_tipo: str
    destino_valor: str
    tipo: str
    nota: str = ""


class RelacionCambio(BaseModel):
    tipo: str | None = None
    nota: str | None = None


def _relaciones(caso_id):
    return db.todas("SELECT * FROM relaciones WHERE caso_id=? ORDER BY id", caso_id)


def _limpio(v, maximo, campo):
    v = " ".join(str(v or "").split()) if campo != "nota" else str(v or "").strip()
    if len(v) > maximo:
        raise HTTPException(422, f"«{campo}» es demasiado largo (máximo {maximo} caracteres).")
    return v


@app.post("/api/casos/{caso_id}/relaciones", status_code=201)
def crear_relacion(caso_id: int, d: RelacionNueva):
    _caso(caso_id)
    v = {k: _limpio(getattr(d, k), 300, k) for k in ("origen", "origen_tipo", "origen_valor", "destino", "destino_tipo", "destino_valor")}
    tipo, nota = _limpio(d.tipo, 60, "tipo"), _limpio(d.nota, 1000, "nota")
    if not all(v.values()) or not tipo:
        raise HTTPException(422, "Faltan los dos datos o el tipo de relación.")
    if v["origen"] == v["destino"]:
        raise HTTPException(422, "Elige dos datos distintos.")
    rid = db.ejecutar("INSERT INTO relaciones (caso_id, origen, origen_tipo, origen_valor, destino, destino_tipo, destino_valor, "
                      "tipo, nota, creado) VALUES (?,?,?,?,?,?,?,?,?,?)", caso_id, v["origen"], v["origen_tipo"], v["origen_valor"],
                      v["destino"], v["destino_tipo"], v["destino_valor"], tipo, nota, db.ahora())
    return db.una("SELECT * FROM relaciones WHERE id=?", rid)


@app.patch("/api/relaciones/{relacion_id}")
def cambiar_relacion(relacion_id: int, d: RelacionCambio):
    if not db.una("SELECT id FROM relaciones WHERE id=?", relacion_id):
        raise HTTPException(404, "La relación no existe.")
    if d.tipo is not None:
        tipo = _limpio(d.tipo, 60, "tipo")
        if not tipo:
            raise HTTPException(422, "Falta el tipo de relación.")
        db.ejecutar("UPDATE relaciones SET tipo=?, editado=? WHERE id=?", tipo, db.ahora(), relacion_id)
    if d.nota is not None:
        db.ejecutar("UPDATE relaciones SET nota=?, editado=? WHERE id=?", _limpio(d.nota, 1000, "nota"), db.ahora(), relacion_id)
    return db.una("SELECT * FROM relaciones WHERE id=?", relacion_id)


@app.delete("/api/relaciones/{relacion_id}", status_code=204)
def borrar_relacion(relacion_id: int):
    db.ejecutar("DELETE FROM relaciones WHERE id=?", relacion_id)


@app.patch("/api/hallazgos/{hallazgo_id}")
def marcar(hallazgo_id: int, d: HallazgoCambio):
    if not db.una("SELECT id FROM hallazgos WHERE id=?", hallazgo_id):
        raise HTTPException(404)
    if d.estado is not None:
        if d.estado not in ("pendiente", "valido", "descartado"):
            raise HTTPException(422, "Estado no válido.")
        db.ejecutar("UPDATE hallazgos SET estado=? WHERE id=?", d.estado, hallazgo_id)
    if d.nota is not None:
        db.ejecutar("UPDATE hallazgos SET nota=? WHERE id=?", d.nota[:4000], hallazgo_id)
    return db.una("SELECT id, estado, nota FROM hallazgos WHERE id=?", hallazgo_id)


# ---------- Evidencias (capturas) ----------
def _evidencia(hallazgo_id):
    v = db.una("SELECT v.*, h.caso_id FROM evidencias v JOIN hallazgos h ON h.id=v.hallazgo_id "
               "WHERE v.hallazgo_id=?", hallazgo_id)
    if not v:
        raise HTTPException(404, "Esta ficha no tiene evidencia.")
    return v


@app.get("/api/hallazgos/{hallazgo_id}/evidencia/{parte}")
def ver_evidencia(hallazgo_id: int, parte: str, descargar: bool = False):
    """La captura (o el documento original) y el HTML de la página, tal como se guardaron."""
    v = _evidencia(hallazgo_id)
    if parte not in ("archivo", "html") or not v.get(parte):
        raise HTTPException(404, "No hay ese archivo.")
    ruta = evidencias.ruta(v[parte])
    if not Path(ruta).is_file():
        raise HTTPException(404, "El archivo de la evidencia ya no está en data/evidencias.")
    nombre = f"ficha_{v['caso_id']:03d}-{hallazgo_id}_{Path(ruta).name}"
    # Solo las imágenes se muestran en el navegador. El HTML y los documentos capturados se descargan
    # (como datos, sin ejecutarse): son páginas de terceros y no deben correr dentro de Sabueso.
    if Path(ruta).suffix.lower() in (".png", ".jpg", ".gif", ".webp") and not descargar:
        return FileResponse(ruta, headers={"X-Content-Type-Options": "nosniff",
                                           "Content-Security-Policy": "default-src 'none'"})
    return FileResponse(ruta, media_type="application/octet-stream", filename=nombre,
                        headers={"X-Content-Type-Options": "nosniff"})


@app.post("/api/hallazgos/{hallazgo_id}/captura", status_code=202)
def recapturar(hallazgo_id: int):
    v = _evidencia(hallazgo_id)
    if v["estado"] == "sin_url":
        raise HTTPException(422, "Esta ficha no tiene una página que capturar.")
    if v["estado"] in ("pendiente", "capturando"):
        return {"estado": v["estado"]}
    if not runner.captura_disponible():
        raise HTTPException(422, "La herramienta de capturas no está construida. Ejecuta ./sabueso.sh construir captura (sabueso.bat construir captura en Windows)")
    # Una nueva captura no borra la anterior hasta que la sustituye.
    db.ejecutar("UPDATE evidencias SET estado='pendiente', error=NULL WHERE hallazgo_id=?", hallazgo_id)
    runner.capturar([hallazgo_id])
    return {"estado": "pendiente"}


@app.post("/api/casos/{caso_id}/capturas", status_code=202)
def capturar_caso(caso_id: int):
    """Captura las fichas del caso que aún no tienen captura (o cuya captura falló)."""
    _caso(caso_id)
    if not runner.captura_disponible():
        raise HTTPException(422, "La herramienta de capturas no está construida. Ejecuta ./sabueso.sh construir captura (sabueso.bat construir captura en Windows)")
    # Fichas anteriores a las capturas: se les crea su registro de evidencia.
    for h in db.todas("SELECT id, url FROM hallazgos WHERE caso_id=? AND id NOT IN (SELECT hallazgo_id FROM evidencias)",
                      caso_id):
        ok = runner._capturable(h["url"])
        db.ejecutar("INSERT INTO evidencias (hallazgo_id, estado, url) VALUES (?,?,?)",
                    h["id"], "pendiente" if ok else "sin_url", h["url"] if ok else None)
    ids = [r["hallazgo_id"] for r in db.todas(
        "SELECT v.hallazgo_id FROM evidencias v JOIN hallazgos h ON h.id=v.hallazgo_id "
        "WHERE h.caso_id=? AND (v.estado='error' OR (v.estado='pendiente' AND v.archivo IS NULL))", caso_id)]
    if ids:
        db.ejecutar(f"UPDATE evidencias SET estado='pendiente', error=NULL WHERE hallazgo_id IN "
                    f"({','.join('?' * len(ids))})", *ids)
    runner.capturar(ids)
    return {"en_cola": len(ids)}


# ---------- Informe ----------
@app.get("/api/casos/{caso_id}/informe.pdf")
def informe_pdf(caso_id: int, pendientes: bool = True, descartados: bool = False):
    caso = ver_caso(caso_id)
    hs = _hallazgos(caso_id)
    for b in caso["busquedas"]:
        if b["tipo"] == "imagen":
            b["miniatura"] = imagenes.miniatura(b)
            b["tecnica"] = next((x for x in hs if x["busqueda_id"] == b["id"] and x["tipo"] == "tecnica"), None)
    for x in hs:
        if (x.get("datos") or {}).get("miniatura"):
            x["miniatura_uri"] = imagenes.miniatura_uri(x["datos"]["miniatura"])
    hs = [x for x in hs if x["tipo"] != "tecnica"]
    for h in hs:  # en el informe sí van la ruta del archivo y una miniatura de la captura
        v = h.get("evidencia")
        if v and v.get("archivo"):
            fila = db.una("SELECT archivo FROM evidencias WHERE hallazgo_id=?", h["id"])
            v["ruta"] = "data/evidencias/" + fila["archivo"]
            incluida = (h["estado"] == "valido" or (h["estado"] == "pendiente" and pendientes)
                        or (h["estado"] == "descartado" and descartados))
            if incluida and v.get("tipo") != "documento":
                v["imagen"] = informe.miniatura(evidencias.ruta(fila["archivo"]))
    pdf = informe.generar(caso, hs, pendientes=pendientes, descartados=descartados,
                          relacionados=analisis.relacionados(hs, caso["busquedas"]), relaciones=_relaciones(caso_id))
    nombre = f"Sabueso_{caso['numero']}.pdf"
    return Response(pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{nombre}"'})


# ---------- Web ----------
app.mount("/static", StaticFiles(directory=ESTATICOS), name="static")


@app.get("/")
def portada():
    return FileResponse(ESTATICOS / "index.html")
