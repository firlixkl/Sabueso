"""Utilidades comunes para los adaptadores de herramientas de Sabueso.

Contrato: cada contenedor recibe `<tipo> <valor>` y escribe en stdout UNA línea
que empieza por MARCA seguida de un JSON:

    {"herramienta": str, "items": [...], "avisos": [...], "error": str|null,
     "resultado": "encontrado|no_encontrado|incompleto|no_consultado",
     "cobertura": {"consultadas": int, "fallidas": [{"fuente": str, "motivo": str}]}}

«No encontrado» y «no se pudo consultar» son cosas distintas: cada herramienta
apunta con consultada() las fuentes que respondieron y con no_consultada() las
que no (caídas, límites de consultas, bloqueos, errores). Así, cero fichas solo
significa «no encontrado» cuando todas las fuentes respondieron de verdad.

Todo lo demás (salida de la propia herramienta) va a stderr y se guarda como
registro técnico de la ejecución.
"""
import json
import re
import subprocess
import sys

MARCA = "@@SABUESO@@"
ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]|\x1b\]8;;.*?\x1b\\|\r")


def limpiar(texto: str) -> str:
    return ANSI.sub("", texto or "")


def log(*partes):
    print(*partes, file=sys.stderr, flush=True)


def ejecutar(cmd, timeout=600, cwd=None):
    """Ejecuta la herramienta y devuelve (codigo, stdout, stderr) ya limpios."""
    log("$ " + " ".join(cmd))
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                           cwd=cwd, errors="replace")
    except subprocess.TimeoutExpired as e:
        out = limpiar(e.stdout if isinstance(e.stdout, str) else (e.stdout or b"").decode(errors="replace"))
        log(out[-4000:])
        return 124, out, "timeout"
    out, err = limpiar(p.stdout), limpiar(p.stderr)
    log(out[-6000:])
    if err.strip():
        log(err[-4000:])
    return p.returncode, out, err


def item(tipo, titulo, detalle="", url=None, fuentes=None, publicado_por="",
         confianza=50, pistas=None, datos=None):
    """Un hallazgo normalizado.

    tipo: cuenta | registro | filtracion | perfil | dato | busqueda_manual
    pistas: [{"tipo": "alias|correo|telefono", "valor": str, "motivo": str}]
    """
    return {
        "tipo": tipo,
        "titulo": titulo,
        "detalle": detalle,
        "url": url,
        "fuentes": [f for f in (fuentes or ([url] if url else [])) if f],
        "publicado_por": publicado_por,
        "confianza": max(0, min(100, int(confianza))),
        "pistas": pistas or [],
        "datos": datos or {},
    }


# ---------- Cobertura: qué fuentes se pudieron consultar ----------
_consultadas = 0
_fallidas = []


def consultada(n=1):
    """Apunta n fuentes (sitios, servicios o consultas) que respondieron bien."""
    global _consultadas
    _consultadas += n


def no_consultada(fuente, motivo):
    """Apunta una fuente que NO se pudo consultar: su silencio no significa «no encontrado»."""
    _fallidas.append({"fuente": str(fuente), "motivo": str(motivo)[:200]})


def resultado(items, error, consultadas, fallidas):
    if error:
        return "no_consultado"
    if items:
        return "encontrado"
    if fallidas and not consultadas:
        return "no_consultado"
    return "incompleto" if fallidas else "no_encontrado"


def entidad(tipo, valor, **props):
    """Un nodo para el grafo de relaciones: se identifica por «tipo:valor».

    tipo: imagen | dispositivo | lugar | persona | web | cuenta | correo | alias | telefono |
          empresa | dominio | subdominio | ip | organizacion | servicio
    """
    return {"id": f"{tipo}:{valor}", "tipo": tipo, "valor": valor, **{k: v for k, v in props.items() if v}}


def relacion(origen, destino, tipo, **props):
    """Una arista del grafo entre dos entidades (por su id): «imagen:… —hecha_con→ dispositivo:…»."""
    return {"origen": origen, "destino": destino, "tipo": tipo, **{k: v for k, v in props.items() if v}}


def emitir(herramienta, items=None, avisos=None, error=None):
    items = items or []
    if not error and not items and _fallidas and not _consultadas:
        # Ninguna fuente respondió: no es «no encontrado», es que no se pudo consultar.
        error = "No se pudo consultar ninguna fuente: " + "; ".join(
            f"{f['fuente']} ({f['motivo']})" for f in _fallidas[:6])
    sys.stdout.write(MARCA + json.dumps({
        "herramienta": herramienta,
        "items": items,
        "avisos": avisos or [],
        "error": error,
        "resultado": resultado(items, error, _consultadas, _fallidas),
        "cobertura": {"consultadas": _consultadas, "fallidas": _fallidas},
    }, ensure_ascii=False, default=str) + "\n")
    sys.stdout.flush()


def argumentos(tipos_validos):
    if len(sys.argv) < 3 or sys.argv[1] not in tipos_validos:
        emitir("?", error=f"Uso: run.py <{'|'.join(tipos_validos)}> <valor>")
        sys.exit(2)
    return sys.argv[1], sys.argv[2].strip()


EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


# ---------- Títulos de perfiles de LinkedIn ----------
# Lo que LinkedIn (o el buscador) añade al título y no es ni el cargo ni la empresa.
_NO_EMPRESA_LINKEDIN = re.compile(
    r"^(?:linkedin(?:\s+\w+)?|perfil(?:\s+profesional)?(?:\s+de\s+linkedin)?|.*\bperfil profesional\b.*|"
    r"(?:ver|view)\s.*perfil.*|.*\bprofile\b.*|\d+\+?\s*(?:contactos|seguidores|connections|followers).*)$", re.I)


def partes_linkedin(titulo):
    """«José Pérez - Ingeniero - Acme | LinkedIn» → ["José Pérez", "Ingeniero", "Acme"].

    Quita lo que añade LinkedIn («| LinkedIn», «- LinkedIn», «LinkedIn España», «Perfil profesional…»)
    para que «LinkedIn» nunca salga como cargo ni como empresa."""
    t = re.sub(r"\s*(?:[|·•:]|\s[-–—])\s*(?:linkedin|perfil profesional)\b.*$", "", titulo or "", flags=re.I)
    t = re.sub(r"\s*\.{3}\s*$|\s*…\s*$", "", t)
    partes = [p.strip(" ,|·") for p in re.split(r"\s+[-–—|·]\s+", t)]
    return [p for p in partes if p and not _NO_EMPRESA_LINKEDIN.match(p)]
