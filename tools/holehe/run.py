import csv
import glob
import os
import sys

sys.path.insert(0, "/app")
from sabueso_out import argumentos, consultada, ejecutar, emitir, item, no_consultada  # noqa: E402

H = "Holehe"
tipo, correo = argumentos(["correo"])
out = "/tmp/holehe"
os.makedirs(out, exist_ok=True)

# Ojo: no usar -T; holehe pasa el valor como texto y todas las consultas fallan.
codigo, _, err = ejecutar(["holehe", correo, "--no-color", "--no-clear", "-C"],
                          timeout=600, cwd=out)
ficheros = glob.glob(f"{out}/*.csv")
if not ficheros:
    emitir(H, error=f"Holehe no generó resultados (código {codigo}). {err[-300:]}")
    sys.exit(0)

METODO = {"register": "formulario de registro", "login": "formulario de inicio de sesión",
          "password recovery": "formulario de recuperación de contraseña", "other": "consulta al servicio"}
items, limitados = [], []
with open(ficheros[0], encoding="utf-8") as f:
    for fila in csv.DictReader(f):
        dominio = fila.get("domain")
        if fila.get("rateLimit") == "True":
            # Holehe marca así tanto los límites de consultas como los errores del servicio.
            limitados.append(dominio)
            no_consultada(dominio, "límite de consultas o error del servicio")
            continue
        consultada()
        if fila.get("exists") != "True":
            continue
        metodo = METODO.get(fila.get("method"), fila.get("method") or "consulta")
        extra = []
        if fila.get("emailrecovery"):
            extra.append(f"correo de recuperación parcial: {fila['emailrecovery']}")
        if fila.get("phoneNumber"):
            extra.append(f"teléfono parcial: {fila['phoneNumber']}")
        if fila.get("others"):
            extra.append(str(fila["others"])[:160])
        url = f"https://{dominio}"
        items.append(item(
            "registro",
            f"Correo registrado en {dominio}",
            f"Detectado mediante el {metodo} del servicio." + (" " + " · ".join(extra) if extra else ""),
            url=url,
            fuentes=[url],
            publicado_por=f"Respuesta automática de {dominio} (no es información publicada por la persona)",
            confianza=70,
            datos={"dominio": dominio, "metodo": fila.get("method"),
                   "recuperacion": fila.get("emailrecovery"), "telefono": fila.get("phoneNumber")},
        ))

avisos = []
if limitados:
    avisos.append(f"{len(limitados)} servicios limitaron las consultas y no se pudieron comprobar: "
                  + ", ".join(limitados[:15]))
emitir(H, items, avisos)
