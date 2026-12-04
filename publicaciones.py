"""
Publicaciones: datos/publicaciones.yaml es la única fuente de verdad.

build.py llama a `rellenar(texto)` sobre cada página antes de convertir el markdown, y
estos marcadores se sustituyen por lo que sale del YAML:

    {{pub:research}}              la lista de Research, agrupada por año
    {{pub:revistas:en}}           artículos de revista del CV (y el desplegable de «en revisión»)
    {{pub:revistas:es}}           lo mismo, en español
    {{pub:lede-revistas:en|es}}   la frase de resumen de la sección de revistas
    {{pub:top25:en|es}}           «all four in the top 25%» (o «N in the top 25%» si no son todos)
    {{pub:n-revistas}}            nº de artículos de revista publicados
    {{pub:n-q1}}                  cuántos en Q1
    {{pub:n-top25}}               cuántos en el 25% superior de su categoría
    {{pub:n-1o2}}                 cuántos como primer o segundo autor
    {{pub:n-revision}}            manuscritos en revisión

Ningún número del CV se escribe a mano: todos se cuentan aquí.
"""

import pathlib
import re
import textwrap

import yaml

RAIZ = pathlib.Path(__file__).parent
DATOS = RAIZ / "datos" / "publicaciones.yaml"
YO = "Iván Martín-Fernández"

MESES = {
    "en": ["January", "February", "March", "April", "May", "June", "July", "August",
           "September", "October", "November", "December"],
    "es": ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
           "septiembre", "octubre", "noviembre", "diciembre"],
}
NUMEROS = {
    "en": "zero one two three four five six seven eight nine ten eleven twelve thirteen "
          "fourteen fifteen sixteen seventeen eighteen nineteen twenty".split(),
    "es": "cero uno dos tres cuatro cinco seis siete ocho nueve diez once doce trece "
          "catorce quince dieciséis diecisiete dieciocho diecinueve veinte".split(),
}


def cargar(ruta=DATOS, borradores=False):
    """Las entradas con `borrador: true` (las que propone el detector) no se publican."""
    pubs = yaml.safe_load(ruta.read_text(encoding="utf-8")) or []
    return pubs if borradores else [p for p in pubs if not p.get("borrador")]


def palabra(n, idioma, femenino=False, mayuscula=False):
    if n > 20:
        return str(n)
    p = NUMEROS[idioma][n]
    if idioma == "es" and femenino and p == "uno":
        p = "una"
    return p[0].upper() + p[1:] if mayuscula else p


def posicion(pub):
    autores = pub.get("autores") or []
    return autores.index(YO) + 1 if YO in autores else None


def ordenar(pubs):
    """Año descendente; dentro del año, el orden del YAML."""
    return sorted(pubs, key=lambda p: -int(p.get("anio") or 0))


def revistas(pubs, estado="publicado"):
    return [p for p in pubs if p.get("tipo") == "revista" and p.get("estado") == estado]


def cuentas(pubs):
    pub = revistas(pubs)
    return {
        "n-revistas": len(pub),
        "n-q1": sum(1 for p in pub if (p.get("jcr") or {}).get("cuartil") == "Q1"),
        "n-top25": sum(1 for p in pub if (p.get("jcr") or {}).get("top25")),
        "n-1o2": sum(1 for p in pub if posicion(p) in (1, 2)),
        "n-revision": len(revistas(pubs, "en-revision")),
    }


def enlace(pub):
    if pub.get("doi"):
        return f"[{pub['doi']}](https://doi.org/{pub['doi']})"
    if pub.get("enlace"):
        return f"[{pub['enlace']['texto']}]({pub['enlace']['url']})"
    return ""


def sangrar(texto):
    return textwrap.indent(texto.strip("\n"), "    ")


# ----------------------------------------------------------------- Research

def research(pubs):
    trozos, anio = [], None
    for p in ordenar([p for p in pubs if p.get("research")]):
        if p["anio"] != anio:
            anio = p["anio"]
            trozos.append(f"\n## {anio}\n")
        autores = ", ".join(f"**{a}**" if a == YO else a for a in p["autores"])
        e = [f"### {p['titulo']}", "", autores, f"· {p['venue']} · {enlace(p)}", ""]
        if p.get("resumen"):
            e += [p["resumen"].strip(), ""]
        if p.get("abstract"):
            e += ['??? note "Abstract"', "", sangrar(p["abstract"]), ""]
        if p.get("bibtex"):
            e += ['??? quote "BibTeX"', "", sangrar(f"```bibtex\n{p['bibtex'].strip()}\n```"), ""]
        trozos.append("\n".join(e))
    return "\n".join(trozos)


# ----------------------------------------------------------------------- CV

ROL = {
    "en": {1: "First", 2: "Second"},
    "es": {1: "Primer", 2: "Segundo"},
}


def rol(p, idioma):
    pos = posicion(p)
    if pos not in (1, 2):
        return ""
    base = ROL[idioma][pos]
    if idioma == "en":
        return f" {base} and corresponding author." if p.get("correspondencia") else f" {base} author."
    return f" {base} autor y autor de correspondencia." if p.get("correspondencia") else f" {base} autor."


def revista_cv(p, idioma):
    autores = p["autores_cv"].strip()
    if not autores.endswith("."):
        autores += "" if autores.endswith("*et al.*") else "."
    ref = f" {p['referencia']}" if p.get("referencia") else ""
    jcr = p.get("jcr") or {}
    linea_jcr = ""
    if jcr:
        top = (", top 25%" if idioma == "en" else ", primer 25%") if jcr.get("top25") else ""
        linea_jcr = f"\nJCR {jcr['factor']:.1f} — **{jcr['cuartil']}**{top}.{rol(p, idioma)}"
    return (f"### {p['titulo']}\n\n{autores}\n*{p['revista']}*{ref}, {p['anio']}."
            f"{linea_jcr}\n{enlace(p)}\n")


def en_revision(pubs, idioma):
    pend = revistas(pubs, "en-revision")
    if not pend:
        return ""
    cab = "Under review" if idioma == "en" else "En revisión"
    lineas = []
    for p in pend:
        a, m = (int(x) for x in p["enviado"].split("-"))
        cuando = (f"submitted {MESES['en'][m-1]} {a}" if idioma == "en"
                  else f"enviado en {MESES['es'][m-1]} de {a}")
        lineas.append(f"*{p['titulo']}* — {p['revista']}, {cuando}.")
    return f'??? note "{cab}"\n' + "\n\n".join(sangrar(l) for l in lineas) + "\n"


def bloque_revistas(pubs, idioma):
    entradas = [revista_cv(p, idioma) for p in ordenar(revistas(pubs))]
    return "\n".join(entradas) + "\n" + en_revision(pubs, idioma)


def lede_revistas(pubs, idioma):
    c = cuentas(pubs)
    n, q1, top, dos, rev = (c["n-revistas"], c["n-q1"], c["n-top25"], c["n-1o2"], c["n-revision"])
    if idioma == "en":
        s = f"{palabra(n, 'en', mayuscula=True)} articles published, {palabra(dos, 'en')} of them as first or second author."
        if q1:
            s += f" {palabra(q1, 'en', mayuscula=True)} are in the first JCR quartile"
            s += (f", all {palabra(q1, 'en')} within the top 25% of their category." if top == q1
                  else f", {palabra(top, 'en')} of them within the top 25% of their category.")
        if rev:
            s += f" {palabra(rev, 'en', mayuscula=True)} further manuscript{'s' if rev > 1 else ''} under review."
        return s
    s = f"{palabra(n, 'es', mayuscula=True)} artículos publicados, {palabra(dos, 'es')} de ellos como primer o segundo autor."
    if q1:
        s += f" {palabra(q1, 'es', mayuscula=True)} están en el primer cuartil del JCR"
        s += (f", los {palabra(q1, 'es')} dentro del 25% superior de su categoría." if top == q1
              else f", {palabra(top, 'es')} de ellos dentro del 25% superior de su categoría.")
    if rev:
        s += (f" {palabra(rev, 'es', mayuscula=True)} manuscritos más en revisión." if rev > 1
              else " Un manuscrito más en revisión.")
    return s


# ---------------------------------------------------------------- marcadores

def rellenar(texto, pubs=None):
    if "{{pub:" not in texto:
        return texto
    pubs = cargar() if pubs is None else pubs
    c = cuentas(pubs)

    def sustituir(m):
        nombre, idioma = m.group(1), m.group(2) or "en"
        if nombre == "research":
            return research(pubs)
        if nombre == "revistas":
            return bloque_revistas(pubs, idioma)
        if nombre == "lede-revistas":
            return lede_revistas(pubs, idioma)
        if nombre == "top25":
            q1, top = c["n-q1"], c["n-top25"]
            if idioma == "en":
                return (f"all {palabra(q1, 'en')} in the top 25%" if top == q1
                        else f'<span class="dato">{top}</span> in the top 25%')
            return (f"los {palabra(q1, 'es')} en el primer 25%" if top == q1
                    else f'<span class="dato">{top}</span> en el primer 25%')
        if nombre in c:
            return str(c[nombre])
        raise KeyError(f"Marcador desconocido: {m.group(0)}")

    return re.sub(r"\{\{pub:([\w-]+)(?::(en|es))?\}\}", sustituir, texto)
