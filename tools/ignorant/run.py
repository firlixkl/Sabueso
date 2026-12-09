import os
import re
import sys

import phonenumbers

sys.path.insert(0, "/app")
from sabueso_out import argumentos, consultada, ejecutar, emitir, item, no_consultada  # noqa: E402

H = "Ignorant"
tipo, valor = argumentos(["telefono"])
try:
    num = phonenumbers.parse(valor, os.environ.get("REGION_TELEFONO", "ES"))
except phonenumbers.NumberParseException as e:
    emitir(H, error=f"Número no válido: {e}")
    sys.exit(0)
prefijo, nacional = str(num.country_code), str(num.national_number)

def comprobar(numero):
    codigo, out, err = ejecutar(["ignorant", prefijo, numero, "--no-color", "--no-clear"], timeout=300)
    if "websites checked" not in out:
        return None, f"Ignorant no terminó (código {codigo}). {(out + err)[-300:]}"
    return re.findall(r"^\[([+x-])\]\s+(\S+\.\S+)\s*$", out, re.M), None


resultado, error = comprobar(nacional)
if error:
    emitir(H, error=error)
    sys.exit(0)

# Control: un número casi seguro inexistente. Si un servicio también dice que
# está "usado", ese servicio da falsos positivos y su resultado no vale.
control = nacional[0] + "0" * (len(nacional) - 2) + "1"
if control == nacional:
    control = control[:-1] + "2"
res_control, _ = comprobar(control)
poco_fiables = {d for m, d in (res_control or []) if m == "+"}
# Servicios cuyo control no se pudo hacer: su «sí» no se ha podido contrastar.
sin_control = {d for m, d in resultado} - {d for m, d in (res_control or []) if m in "+-"}

items, limitados = [], []
avisos_extra = []
for marca, dominio in resultado:
    if marca == "x":
        limitados.append(dominio)
        no_consultada(dominio, "límite de consultas")
        continue
    consultada()
    if marca != "+":
        continue
    if dominio in poco_fiables:
        avisos_extra.append(f"{dominio} dice que cualquier número tiene cuenta (también un número de control "
                            f"inventado), así que su resultado se ha descartado por no ser fiable.")
        continue
    url = f"https://{dominio}"
    items.append(item(
        "registro", f"Teléfono asociado a una cuenta en {dominio}",
        "El servicio indica que este número está vinculado a una cuenta."
        + (" No se pudo contrastar con el número de control: tómalo con cautela." if dominio in sin_control else ""),
        url=url, publicado_por=f"Respuesta automática de {dominio} (no es información publicada por la persona)",
        confianza=45 if dominio in sin_control else 65,
        datos={"dominio": dominio, "contrastado": dominio not in sin_control},
    ))
avisos = [f"+{prefijo} {nacional}: comprobados los servicios que soporta Ignorant (pocos, sobre todo Instagram, Snapchat y Amazon)."]
if limitados:
    avisos.append("Con límite de consultas: " + ", ".join(limitados))
avisos += avisos_extra
emitir(H, items, avisos)
