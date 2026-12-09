"""Perfiles enlazados: relaciona correos y alias con fuentes públicas y gratuitas.

- Desde un correo: alias de la parte local, Gravatar, GitHub (commits y perfiles), Duolingo.
- Desde un alias: GitHub (perfil y correos de sus commits), GitLab, Keybase (cuentas
  verificadas), Gravatar y Duolingo.
"""
import hashlib
import os
import re
import sys
from urllib.parse import quote, urlparse

import requests

sys.path.insert(0, "/app")
from sabueso_out import EMAIL_RE, argumentos, consultada, emitir, item, log, no_consultada  # noqa: E402

H = "Perfiles enlazados"
tipo, valor = argumentos(["correo", "alias"])
S = requests.Session()
S.headers["User-Agent"] = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
                           "Chrome/131.0 Safari/537.36")
ALIAS_OK = re.compile(r"^[A-Za-z0-9._\-]{2,64}$")
CORREO_RUIDO = re.compile(r"noreply|no-reply|users\.noreply\.github\.com|localhost|example\.(com|org)", re.I)
items, avisos = [], []
GH = {"Accept": "application/vnd.github+json"}
if os.environ.get("GITHUB_TOKEN"):
    GH["Authorization"] = f"Bearer {os.environ['GITHUB_TOKEN']}"


def alias_de_url(url):
    """Saca el nombre de usuario de una URL de perfil (x.com/paco → paco)."""
    try:
        p = urlparse(url)
    except ValueError:
        return None
    partes = [x for x in p.path.split("/") if x]
    if p.netloc.count(".") >= 2 and not partes and not p.netloc.startswith("www."):
        candidato = p.netloc.split(".")[0]  # paco.tumblr.com
    elif partes and partes[0] in ("in", "user", "u", "users", "people", "profile", "@"):
        candidato = partes[1] if len(partes) > 1 else None
    else:
        candidato = partes[0] if partes else None
    if candidato:
        candidato = candidato.lstrip("@")
    return candidato if candidato and ALIAS_OK.match(candidato) else None


def get(url, **kw):
    try:
        return S.get(url, timeout=20, **kw)
    except requests.RequestException as e:
        log(f"{url}: {e}")
        return None


def pista(tipo_p, v, motivo):
    return {"tipo": tipo_p, "valor": v, "motivo": motivo}


def anotar(r, fuente):
    """Apunta si la fuente respondió (también un «no existe») o si no se pudo consultar."""
    if r is None:
        no_consultada(fuente, "no respondió")
        return False
    if r.status_code in (403, 429):
        no_consultada(fuente, "ha limitado las consultas"
                      + (": añade un token de GitHub en Conexiones" if fuente.startswith("GitHub") else ""))
        return False
    if not r.ok and r.status_code not in (404, 410, 422):
        no_consultada(fuente, f"error HTTP {r.status_code}")
        return False
    consultada()
    return True


def aviso_github(r, que):
    return anotar(r, f"GitHub ({que})")


# ---------- Gravatar (por hash del correo o por nombre de usuario) ----------
def gravatar(identificador, como):
    r = get(f"https://api.gravatar.com/v3/profiles/{quote(identificador)}")
    if not anotar(r, "Gravatar"):
        return
    if r.status_code == 404:
        avisos.append(f"Gravatar: no hay perfil público para {como}.")
        return
    g = r.json()
    perfil = g.get("profile_url") or f"https://gravatar.com/{identificador}"
    partes = [f"{rot}: {g[c]}" for c, rot in (("display_name", "Nombre"), ("location", "Ubicación"),
              ("job_title", "Puesto"), ("company", "Empresa"), ("pronouns", "Pronombres")) if g.get(c)]
    if g.get("description"):
        partes.append(f"Bio: {g['description'][:300]}")
    cuentas = [c for c in g.get("verified_accounts") or [] if not c.get("is_hidden") and c.get("url")]
    pistas_g = []
    slug = alias_de_url(perfil)
    if slug and slug.lower() != valor.lower() and not re.fullmatch(r"[0-9a-f]{32,64}", slug):
        pistas_g.append(pista("alias", slug, "Nombre de usuario en Gravatar"))
    for c in cuentas:
        a = alias_de_url(c["url"])
        if a and a.lower() != valor.lower() and a not in [p["valor"] for p in pistas_g]:
            pistas_g.append(pista("alias", a, f"Usuario en {c.get('service_label')}"))
    items.append(item(
        "perfil", f"Perfil público de Gravatar: {g.get('display_name') or 'sin nombre'}",
        " · ".join(partes) or "Perfil existente.", url=perfil, fuentes=[perfil, g.get("avatar_url")],
        publicado_por="El titular, en su perfil público de Gravatar", confianza=90 if tipo == "correo" else 60,
        pistas=pistas_g, datos={"nombre": g.get("display_name"), "sitio": "Gravatar",
                                "ubicacion": g.get("location"), "empresa": g.get("company")},
    ))
    for c in cuentas:
        a = alias_de_url(c["url"])
        items.append(item(
            "cuenta", f"Cuenta de {c.get('service_label')} verificada en Gravatar",
            "El titular la ha enlazado y verificado en su perfil de Gravatar." + (f" Usuario: {a}." if a else ""),
            url=c["url"], fuentes=[c["url"], perfil],
            publicado_por="El titular, en su perfil público de Gravatar", confianza=88 if tipo == "correo" else 60,
            pistas=[pista("alias", a, f"Usuario en {c.get('service_label')}")] if a and a.lower() != valor.lower() else [],
            datos={"sitio": c.get("service_label"), "via": "Gravatar", "usuario": a},
        ))


# ---------- Duolingo (API pública) ----------
def duolingo(param, v):
    r = get("https://www.duolingo.com/2017-06-30/users",
            params={param: v, "fields": "users{id,username,name,creationDate,courses{title}}"})
    if not anotar(r, "Duolingo") or not r.ok:
        return
    for u in (r.json().get("users") or [])[:3]:
        usuario = u.get("username")
        url = f"https://www.duolingo.com/profile/{usuario}"
        cursos = ", ".join(c.get("title", "") for c in (u.get("courses") or [])[:8])
        detalle = []
        if u.get("name"):
            detalle.append(f"Nombre: {u['name']}")
        if u.get("creationDate"):
            import datetime
            detalle.append("Cuenta creada: " + datetime.datetime.fromtimestamp(
                int(u["creationDate"]), datetime.timezone.utc).strftime("%d/%m/%Y"))
        if cursos:
            detalle.append(f"Idiomas: {cursos}")
        items.append(item(
            "cuenta", f"Cuenta de Duolingo «{usuario}»" + (" (vinculada a este correo)" if param == "email" else ""),
            " · ".join(detalle) or "Perfil existente.", url=url, fuentes=[url, "API pública de Duolingo"],
            publicado_por="El titular, en su perfil público de Duolingo",
            confianza=90 if param == "email" else 65,
            pistas=[pista("alias", usuario, "Usuario de Duolingo vinculado al correo")]
            if param == "email" and usuario and usuario.lower() != valor.lower() else [],
            datos={"sitio": "Duolingo", "usuario": usuario, "nombre": u.get("name")},
        ))
    if not r.json().get("users"):
        avisos.append("Duolingo: ninguna cuenta " + ("con este correo." if param == "email" else "con este alias."))


# =====================================================================
if tipo == "correo":
    correo = valor.lower()
    # Alias deducido del correo
    local = correo.split("@")[0]
    candidatos = [local] + ([re.sub(r"\d+$", "", local)] if re.search(r"\d+$", local)
                            and len(re.sub(r"\d+$", "", local)) >= 3 else [])
    pistas_l = [pista("alias", c, "Parte del correo antes de la @") for c in candidatos if ALIAS_OK.match(c)]
    if pistas_l:
        items.append(item(
            "dato", f"Posible alias: «{local}»",
            "Mucha gente usa el mismo nombre de usuario en su correo y en sus redes. Búscalo como alias, "
            "pero comprueba que las cuentas sean de la misma persona.",
            fuentes=[f"mailto:{correo}"], publicado_por="Deducido del propio correo (no está publicado)",
            confianza=35, pistas=pistas_l,
        ))

    gravatar(hashlib.sha256(correo.encode()).hexdigest(), "este correo")
    duolingo("email", correo)

    # GitHub: commits firmados con el correo y perfiles que lo muestran
    logins = {}
    r = get("https://api.github.com/search/commits", params={"q": f"author-email:{correo}", "per_page": 30}, headers=GH)
    if r is not None and r.ok:
        for c in r.json().get("items", []):
            a = c.get("author") or {}
            nombre = ((c.get("commit") or {}).get("author") or {}).get("name")
            clave = a.get("login") or f"(sin cuenta) {nombre}"
            info = logins.setdefault(clave, {"url": a.get("html_url") or c.get("html_url"), "commits": 0,
                                             "repos": set(), "nombre": None, "cuenta": bool(a.get("login"))})
            info["commits"] += 1
            info["repos"].add((c.get("repository") or {}).get("full_name"))
            info["nombre"] = info["nombre"] or nombre
    gh_ok = aviso_github(r, "commits")
    r = get("https://api.github.com/search/users", params={"q": f"{correo} in:email"}, headers=GH)
    if r is not None and r.ok:
        for u in r.json().get("items", []):
            logins.setdefault(u["login"], {"url": u.get("html_url"), "commits": 0, "repos": set(),
                                           "nombre": None, "cuenta": True})["perfil"] = True
    gh_ok = aviso_github(r, "usuarios") and gh_ok
    for login, info in logins.items():
        repos = sorted(x for x in info["repos"] if x)
        detalle = []
        if info["commits"]:
            detalle.append(f"{info['commits']} commits firmados con este correo"
                           + (f" en {', '.join(repos[:5])}" if repos else "") + ".")
        elif info.get("perfil"):
            detalle.append("GitHub devuelve esta cuenta al buscar el correo entre los perfiles; puede ser "
                           "una coincidencia parcial, compruébalo abriendo el perfil.")
        if info.get("nombre"):
            detalle.append(f"Nombre en los commits: {info['nombre']}.")
        items.append(item(
            "cuenta" if info["cuenta"] else "dato",
            f"Cuenta de GitHub «{login}»" if info["cuenta"] else f"Commits en GitHub firmados como «{info['nombre']}»",
            " ".join(detalle), url=info["url"], fuentes=[info["url"]],
            publicado_por="El titular, al firmar commits públicos en GitHub" if info["commits"] else "Perfil público de GitHub",
            confianza=(88 if info["commits"] else 45) if info["cuenta"] else 70,
            pistas=[pista("alias", login, "Usuario de GitHub")] if info["cuenta"] else [],
            datos={"sitio": "GitHub", "usuario": login if info["cuenta"] else None, "nombre": info.get("nombre"),
                   "repos": repos},
        ))
    if not logins and gh_ok:
        avisos.append("GitHub: ningún commit ni perfil público con este correo.")

# =====================================================================
else:
    alias = valor
    # GitHub: perfil y correos con los que firma sus commits públicos
    r = get(f"https://api.github.com/users/{quote(alias)}", headers=GH)
    aviso_github(r, "perfil")
    if r is not None and r.ok:
        u = r.json()
        pistas_u, partes = [], []
        for campo, rot in (("name", "Nombre"), ("company", "Empresa"), ("location", "Ubicación"),
                           ("blog", "Web"), ("bio", "Bio")):
            if u.get(campo):
                partes.append(f"{rot}: {str(u[campo])[:200]}")
        if u.get("email"):
            partes.append(f"Correo público: {u['email']}")
            pistas_u.append(pista("correo", u["email"], "Correo público del perfil de GitHub"))
        if u.get("twitter_username"):
            partes.append(f"X/Twitter: @{u['twitter_username']}")
            pistas_u.append(pista("alias", u["twitter_username"], "Usuario de X enlazado en GitHub"))
        partes.append(f"Creada: {str(u.get('created_at', ''))[:10]} · {u.get('public_repos', 0)} repositorios")
        items.append(item(
            "perfil", f"Perfil de GitHub «{u.get('login')}»", " · ".join(partes),
            url=u.get("html_url"), fuentes=[u.get("html_url"), f"https://api.github.com/users/{alias}"],
            publicado_por="El titular, en su perfil público de GitHub", confianza=80, pistas=pistas_u,
            datos={"sitio": "GitHub", "usuario": u.get("login"), "nombre": u.get("name")},
        ))
        r2 = get(f"https://api.github.com/users/{quote(alias)}/events/public", params={"per_page": 100}, headers=GH)
        correos = {}
        eventos_ok = aviso_github(r2, "commits recientes")
        if r2 is not None and r2.ok:
            for ev in r2.json():
                for c in ((ev.get("payload") or {}).get("commits") or []):
                    a = c.get("author") or {}
                    e = (a.get("email") or "").lower()
                    if e and not CORREO_RUIDO.search(e):
                        d = correos.setdefault(e, {"nombre": a.get("name"), "n": 0, "repo": (ev.get("repo") or {}).get("name")})
                        d["n"] += 1
        for e, d in correos.items():
            url = f"https://github.com/{d['repo']}/commits?author={quote(alias)}" if d.get("repo") else u.get("html_url")
            items.append(item(
                "dato", f"Correo usado en sus commits de GitHub: {e}",
                f"{d['n']} commits recientes firmados con este correo y el nombre «{d['nombre']}»"
                + (f", en {d['repo']}." if d.get("repo") else "."),
                url=url, fuentes=[url, f"https://api.github.com/users/{alias}/events/public"],
                publicado_por="El titular, al firmar commits públicos en GitHub", confianza=85,
                pistas=[pista("correo", e, "Correo de sus commits en GitHub")],
                datos={"sitio": "GitHub", "nombre": d["nombre"], "correo": e},
            ))
        if not correos and eventos_ok:
            avisos.append("GitHub: sus commits recientes no muestran ningún correo (o usa el correo privado de GitHub).")
    elif r is not None and r.status_code == 404:
        avisos.append("GitHub: no existe ese usuario.")

    # GitLab
    r = get("https://gitlab.com/api/v4/users", params={"username": alias})
    if anotar(r, "GitLab") and r.ok and r.json():
        u = r.json()[0]
        r3 = get(f"https://gitlab.com/api/v4/users/{u['id']}")
        det = r3.json() if r3 is not None and r3.ok else {}
        pistas_gl, partes = [], []
        for campo, rot in (("name", "Nombre"), ("location", "Ubicación"), ("organization", "Organización"),
                           ("bio", "Bio"), ("website_url", "Web")):
            if det.get(campo) or u.get(campo):
                partes.append(f"{rot}: {str(det.get(campo) or u.get(campo))[:200]}")
        if det.get("public_email"):
            partes.append(f"Correo público: {det['public_email']}")
            pistas_gl.append(pista("correo", det["public_email"], "Correo público de GitLab"))
        for red in ("twitter", "linkedin", "github", "discord", "mastodon"):
            if det.get(red):
                partes.append(f"{red}: {det[red]}")
                a = alias_de_url(det[red]) if "/" in str(det[red]) else str(det[red]).lstrip("@")
                if a and ALIAS_OK.match(a) and a.lower() != alias.lower():
                    pistas_gl.append(pista("alias", a, f"Usuario de {red} enlazado en GitLab"))
        items.append(item(
            "perfil", f"Perfil de GitLab «{u.get('username')}»", " · ".join(partes) or "Perfil existente.",
            url=u.get("web_url"), fuentes=[u.get("web_url")],
            publicado_por="El titular, en su perfil público de GitLab", confianza=70, pistas=pistas_gl,
            datos={"sitio": "GitLab", "usuario": u.get("username"), "nombre": det.get("name") or u.get("name")},
        ))

    # Keybase: cuentas que el titular ha demostrado que son suyas (pruebas criptográficas)
    r = get("https://keybase.io/_/api/1.0/user/lookup.json",
            params={"usernames": alias, "fields": "proofs_summary,profile"})
    if anotar(r, "Keybase") and r.ok and (r.json().get("them") or [None])[0]:
        k = r.json()["them"][0]
        perfil = (k.get("profile") or {})
        url = f"https://keybase.io/{alias}"
        pruebas = (k.get("proofs_summary") or {}).get("all") or []
        pistas_k = []
        lineas = []
        for p in pruebas:
            lineas.append(f"{p.get('proof_type')}: {p.get('nametag')}")
            if p.get("proof_type") in ("twitter", "github", "reddit", "hackernews", "mastodon", "facebook"):
                n = str(p.get("nametag", "")).lstrip("@")
                if ALIAS_OK.match(n) and n.lower() != alias.lower():
                    pistas_k.append(pista("alias", n, f"Cuenta de {p.get('proof_type')} verificada en Keybase"))
        items.append(item(
            "perfil", f"Perfil de Keybase «{alias}»",
            " · ".join(x for x in [f"Nombre: {perfil.get('full_name')}" if perfil.get("full_name") else "",
                                   f"Ubicación: {perfil.get('location')}" if perfil.get("location") else "",
                                   ("Cuentas verificadas: " + ", ".join(lineas)) if lineas else ""] if x)
            or "Perfil existente.",
            url=url, fuentes=[url] + [p.get("service_url") for p in pruebas if p.get("service_url")],
            publicado_por="El titular, con pruebas criptográficas en Keybase", confianza=85, pistas=pistas_k,
            datos={"sitio": "Keybase", "usuario": alias, "nombre": perfil.get("full_name")},
        ))

    gravatar(alias, "este alias")
    duolingo("username", alias)

emitir(H, items, avisos)
