"""GHunt: información pública de una cuenta de Google a partir del correo.

Necesita una sesión: se conecta desde la web (Conexiones) o con `./sabueso.sh ghunt-login` (`sabueso.bat ghunt-login` en Windows).
Se guarda en el volumen de Docker sabueso_ghunt.
"""
import json
import os
import sys

sys.path.insert(0, "/app")
from sabueso_out import argumentos, consultada, ejecutar, emitir, item  # noqa: E402

H = "GHunt"
CREDS = "/root/.malfrats/ghunt/creds.m"


def iniciar_sesion():
    """Lee por stdin el texto de GHunt Companion (base64), un oauth_token o un master token.

    El modo «escucha» de GHunt no funciona dentro de Docker, así que aquí se
    responde al menú de `ghunt login` con la opción adecuada.
    """
    import subprocess
    dato = os.environ.pop("GHUNT_LOGIN_DATA", "") or sys.stdin.readline()
    dato = dato.strip().strip('"\' ')
    if not dato:
        print("No se ha recibido ningún texto. Pega el texto de GHunt Companion.")
        sys.exit(1)
    if dato.startswith("oauth2_4/"):
        respuestas = f"3\n{dato}\n"
    elif dato.startswith("aas_et/"):
        respuestas = f"4\n{dato}\n"
    else:
        respuestas = f"2\n{dato}\n"
    if os.path.exists(CREDS):
        os.remove(CREDS)  # así GHunt no pregunta si se quiere crear otra sesión
    p = subprocess.run(["ghunt", "login"], input=respuestas, capture_output=True, text=True, timeout=180)
    salida = p.stdout + p.stderr
    # Si GHunt ha guardado el archivo de sesión, el inicio de sesión ha ido bien
    # (según la versión, imprime «Authenticated» o solo «Creds have been saved»).
    if os.path.exists(CREDS):
        cuenta = [l.strip() for l in salida.splitlines() if l.strip().startswith(("Name :", "Email :"))]
        print("Sesión de GHunt iniciada correctamente.")
        for l in cuenta:
            print("  " + l.replace("Name :", "Nombre:").replace("Email :", "Cuenta:"))
        print("La sesión se guarda en el volumen de Docker 'sabueso_ghunt'.")
        sys.exit(0)
    if any(x in salida for x in ("JSONDecodeError", "binascii", "Incorrect padding", "KeyError", "UnicodeDecodeError")):
        print("El texto pegado no es válido. Copia de nuevo el texto completo que da GHunt Companion "
              "con el método 2 (base64), sin añadir ni quitar nada.")
    elif any(x in salida for x in ("403", "BadAuthentication", "invalid", "Invalid")):
        print("Google ha rechazado la sesión. Vuelve a iniciar sesión en Google en el navegador, "
              "genera el texto otra vez con la extensión y pégalo de nuevo.")
    else:
        print("No se pudo iniciar sesión en GHunt. Genera el texto otra vez con la extensión y vuelve a probar.")
        ultima = [l for l in salida.splitlines() if l.strip() and "token" not in l.lower()][-1:]
        if ultima:
            print("Detalle técnico: " + ultima[0].strip()[:200])
    sys.exit(1)


if len(sys.argv) >= 2 and sys.argv[1] == "login":
    iniciar_sesion()
if len(sys.argv) >= 2 and sys.argv[1] == "estado":
    import datetime
    if os.path.exists(CREDS):
        fecha = datetime.datetime.fromtimestamp(os.path.getmtime(CREDS), datetime.timezone.utc).isoformat()
        print(json.dumps({"conectado": True, "desde": fecha}))
    else:
        print(json.dumps({"conectado": False}))
    sys.exit(0)
if len(sys.argv) >= 2 and sys.argv[1] == "salir":
    if os.path.exists(CREDS):
        os.remove(CREDS)
    print("Sesión de GHunt borrada.")
    sys.exit(0)

tipo, correo = argumentos(["correo"])
if not os.path.exists(CREDS):
    emitir(H, error="GHunt no está conectado. Conéctalo en la sección Conexiones (arriba a la derecha).")
    sys.exit(0)

codigo, out, err = ejecutar(["ghunt", "email", correo, "--json", "/tmp/ghunt.json"], timeout=300)
if "GHuntInvalidSession" in out + err:
    emitir(H, error="La sesión de GHunt ha caducado. Vuelve a conectarlo en la sección Conexiones.")
    sys.exit(0)
try:
    with open("/tmp/ghunt.json", encoding="utf-8") as f:
        datos = json.load(f)
except (OSError, ValueError):
    texto = (out + err).lower()
    if "isn't a google account" in texto or "doesn't exist" in texto or "no google account" in texto \
            or "not a google" in texto:
        consultada()
        emitir(H, [], avisos=["Google no tiene una cuenta asociada a este correo."])
    else:
        emitir(H, error=f"GHunt no generó resultados (código {codigo}). {(out + err)[-300:]}")
    sys.exit(0)


def g(d, *ruta):
    for k in ruta:
        if not isinstance(d, dict):
            return None
        d = d.get(k)
    return d


consultada()
cont = datos.get("PROFILE_CONTAINER") or next(iter(datos.values()), {})
perfil = cont.get("profile") or {}
gaia = perfil.get("personId")
nombre = g(perfil, "names", "PROFILE", "fullname")
foto = g(perfil, "profilePhotos", "PROFILE")
editado = g(perfil, "sourceIds", "PROFILE", "lastUpdated")
apps = g(perfil, "inAppReachability", "PROFILE", "apps") or []
url_maps = f"https://www.google.com/maps/contrib/{gaia}" if gaia else None

items = []
detalle = []
if nombre:
    detalle.append(f"Nombre: {nombre}")
if gaia:
    detalle.append(f"Gaia ID: {gaia}")
if editado:
    detalle.append(f"Última edición del perfil: {editado}")
if apps:
    detalle.append("Servicios activos: " + ", ".join(map(str, apps)))
items.append(item(
    "perfil", f"Cuenta de Google asociada a {correo}", " · ".join(detalle) or "Cuenta existente",
    url=url_maps, fuentes=[url_maps, "people-pa.googleapis.com (API interna de Google)"],
    publicado_por="Perfil público de Google del titular", confianza=90,
    datos={"gaia": gaia, "nombre": nombre, "apps": apps},
))
if isinstance(foto, dict) and foto.get("url") and not foto.get("isDefault"):
    items.append(item(
        "dato", "Foto de perfil personalizada de Google", "Imagen subida por el titular de la cuenta.",
        url=foto["url"], publicado_por="Titular de la cuenta de Google", confianza=80,
    ))
stats = g(cont, "maps", "stats") or {}
if stats:
    resumen = ", ".join(f"{k}: {v}" for k, v in stats.items())
    items.append(item(
        "dato", "Actividad pública en Google Maps", resumen, url=url_maps,
        publicado_por="Titular de la cuenta (reseñas y fotos públicas en Maps)", confianza=80,
    ))
pg = cont.get("play_games")
if pg:
    items.append(item(
        "cuenta", "Perfil de Google Play Juegos", json.dumps(pg, ensure_ascii=False)[:300],
        publicado_por="Titular de la cuenta en Play Juegos", confianza=75,
    ))
if cont.get("calendar"):
    items.append(item(
        "dato", "Calendario público de Google", "El calendario de esta cuenta es público.",
        url=f"https://calendar.google.com/calendar/u/0/embed?src={correo}",
        publicado_por="Titular de la cuenta de Google", confianza=85,
    ))
emitir(H, items)
