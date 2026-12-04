#!/usr/bin/env python3
"""
Generador del sitio de Iván Martín-Fernández.

No hay framework: unas noventa líneas que convierten `contenido/*.md` en HTML con
la plantilla de `tema/`. Se ejecuta con

    python3 build.py          # escribe site/
    python3 build.py --serve  # además, lo sirve en http://localhost:8000

Convenciones del markdown (todas opcionales):

    ---                       front matter
    titulo: Research          el <h1>
    antetitulo: publicaciones el rótulo en mono sobre el título
    entradilla: una línea     el párrafo grande bajo el título
    nav: Research             cómo aparece en la navegación
    orden: 2                  posición en la navegación
    foto: assets/retrato.jpg  portada con foto de fondo (sin anillos)
    ---

    ## Sección            → rótulo pequeño en mayúsculas, con filete y número
    Párrafo { .lede }     → párrafo de entrada de sección
    ??? note "Título"     → desplegable

    ::: tarjetas          → rejilla de tarjetas (una por elemento de la lista)
    - **Título** texto
    :::

    ::: idea              → bloque de savia
    La frase que importa.
    :::

    {{figura:nombre}}     → tema/figuras/nombre.svg, pegado en línea
    {{pub:...}}           → publicaciones, desde datos/publicaciones.yaml (ver publicaciones.py)

Los tokens llegan en tema/tokens.css, copia literal de identidad-imf/dist/tokens.css.
Si el repo del sistema está al lado (../identidad-imf), se refresca solo al construir.
"""

import argparse
import math
import pathlib
import random
import re
import shutil

import markdown
import yaml

import publicaciones

RAIZ = pathlib.Path(__file__).parent
CONTENIDO = RAIZ / "contenido"
TEMA = RAIZ / "tema"
ESTATICO = RAIZ / "estatico"
SALIDA = RAIZ / "site"
TOKENS_SISTEMA = RAIZ.parent / "identidad-imf" / "dist" / "tokens.css"

EXTENSIONES = [
    "attr_list", "tables", "footnotes", "md_in_html", "sane_lists",
    "pymdownx.details", "pymdownx.superfences", "pymdownx.highlight",
    "pymdownx.smartsymbols",
]


def leer(ruta):
    """Separa el front matter YAML del cuerpo markdown."""
    texto = ruta.read_text(encoding="utf-8")
    meta = {}
    if texto.startswith("---"):
        _, bruto, texto = texto.split("---", 2)
        meta = yaml.safe_load(bruto) or {}
    return meta, texto.lstrip("\n")


def bloques(texto):
    """::: nombre ... :::  →  <div class="nombre" markdown="1"> ... </div>"""
    def envolver(m):
        return f'<div class="{m.group(1)}" markdown="1">\n\n{m.group(2).strip()}\n\n</div>'
    return re.sub(r"(?ms)^::: +(\w[\w -]*)\n(.*?)^:::\s*$", envolver, texto)


def figuras(html):
    """<p>{{figura:nombre}}</p>  →  el SVG de tema/figuras/nombre.svg, en línea.

    En línea y no <img src>: así el SVG hereda las variables de estilos.css y
    cambia solo si cambia un token. Un <img> no las ve y sale en negro.
    """
    def pegar(m):
        return (TEMA / "figuras" / f"{m.group(1)}.svg").read_text(encoding="utf-8").strip()
    return re.sub(r"<p>\{\{figura:([\w-]+)\}\}</p>", pegar, html)


def anillos(semilla, n=7):
    """Anillos de crecimiento: el único adorno del sistema.

    Curvas cerradas, excéntricas (la médula no está en el centro y cada anillo
    se desplaza un poco más) y algo irregulares. Todas comparten la misma
    ondulación de fondo, así que nunca se cruzan. La semilla fija el dibujo:
    cada build sale igual. El color y la animación los pone estilos.css.
    """
    rnd = random.Random(semilla)
    ondas = [(m, rnd.uniform(.018, .04), rnd.uniform(0, 2 * math.pi)) for m in (2, 3, 5)]
    cx, cy = 118, 124
    trazos = [f'<circle cx="{cx}" cy="{cy}" r="4.5"/>']
    for k in range(n):
        r = 13 + k * 14.5
        ox, oy = cx + k * 1.7, cy - k * 1.2
        ruido = [(m, rnd.uniform(0, .006), rnd.uniform(0, 2 * math.pi)) for m in (4, 7)]
        puntos = []
        for i in range(120):
            t = 2 * math.pi * i / 120
            rr = r * (1 + sum(a * math.sin(m * t + f) for m, a, f in ondas + ruido))
            puntos.append(f"{ox + rr * math.cos(t):.1f} {oy + rr * math.sin(t):.1f}")
        trazos.append(f'<path pathLength="1" style="--i:{k}" d="M{" L".join(puntos)}Z"/>')
    return ('<svg class="anillos" viewBox="0 0 240 240" aria-hidden="true" focusable="false">'
            f'<g>{"".join(trazos)}</g></svg>')


def seccionar(html):
    """Envuelve cada <h2> y lo que le sigue en <section>, y lo numera."""
    trozos = re.split(r"(?=<h2)", html)
    salida, n = [], 0
    for i, trozo in enumerate(trozos):
        if not trozo.strip():
            continue
        if trozo.startswith("<h2"):
            n += 1
            trozo = re.sub(
                r"<h2([^>]*)>(.*?)</h2>",
                lambda m: f'<h2{m.group(1)}><span>{m.group(2)}</span>'
                          f'<span class="n">{n:02d}</span></h2>',
                trozo, count=1, flags=re.S,
            )
            salida.append(f"<section>{trozo}</section>")
        else:
            salida.append(f"<section class=\"intro\">{trozo}</section>" if i == 0 else trozo)
    return "\n".join(salida)


def main(serve=False):
    plantilla = (TEMA / "base.html").read_text(encoding="utf-8")
    md = markdown.Markdown(extensions=EXTENSIONES)
    pubs = publicaciones.cargar()

    paginas = []
    for ruta in sorted(CONTENIDO.glob("*.md")):
        meta, cuerpo = leer(ruta)
        md.reset()
        cuerpo = bloques(publicaciones.rellenar(cuerpo, pubs))
        paginas.append({
            "slug": "" if ruta.stem == "index" else ruta.stem,
            "meta": meta,
            "html": seccionar(figuras(md.convert(cuerpo))),
            "orden": meta.get("orden", 99),
            "nav": meta.get("nav", meta.get("titulo", ruta.stem)),
        })
    paginas.sort(key=lambda p: p["orden"])

    if SALIDA.exists():
        shutil.rmtree(SALIDA)
    SALIDA.mkdir()
    shutil.copytree(ESTATICO, SALIDA, dirs_exist_ok=True)
    if TOKENS_SISTEMA.exists() and TOKENS_SISTEMA.read_bytes() != (TEMA / "tokens.css").read_bytes():
        shutil.copy(TOKENS_SISTEMA, TEMA / "tokens.css")
        print("  tema/tokens.css actualizado desde identidad-imf/dist/")
    shutil.copy(TEMA / "tokens.css", SALIDA / "tokens.css")
    shutil.copy(TEMA / "estilos.css", SALIDA / "estilos.css")
    cierre = anillos("cierre", n=9)

    for pag in paginas:
        raiz = "" if pag["slug"] == "" else "../"
        nav = "".join(
            '<a href="{}{}"{}>{}</a>'.format(
                raiz, (p["slug"] + "/") if p["slug"] else "",
                ' class="on" aria-current="page"' if p is pag else "",
                p["nav"])
            for p in paginas
        )
        m = pag["meta"]
        cabecera = ""
        cuerpo = pag["html"]
        if m.get("foto"):
            # La foto es el fondo de toda la escena de entrada: cabecera y texto de
            # presentación. El hueco flota a la izquierda para que el texto rodee a la
            # persona y no la tape; por debajo de ella, el texto ocupa todo el ancho.
            # La escena se corta en la primera sección numerada: de ahí, fondo liso.
            cabecera += (f'<div class="fondo" role="img" aria-label="{m.get("titulo", "")}" '
                         f'style="--foto:url(\'{raiz}{m["foto"]}\')"></div>'
                         '<div class="hueco" aria-hidden="true"></div>')
        if m.get("antetitulo"):
            cabecera += f'<p class="antetitulo">{m["antetitulo"]}</p>'
        if m.get("titulo"):
            cabecera += f'<h1>{m["titulo"]}</h1>'
        if m.get("entradilla"):
            cabecera += f'<p class="entradilla">{m["entradilla"]}</p>'
        if m.get("foto") and cuerpo.startswith('<section class="intro">'):
            intro, _, cuerpo = cuerpo.partition("</section>")
            cabecera += intro.replace('<section class="intro">', '<div class="intro">', 1) + "</div>"

        pagina = (plantilla
                  .replace("{{titulo}}", m.get("titulo", "Iván Martín-Fernández"))
                  .replace("{{descripcion}}", m.get("descripcion", ""))
                  .replace("{{clase_portada}}", " con-foto" if m.get("foto") else "")
                  .replace("{{anillos:portada}}", "" if m.get("foto") else anillos(pag["slug"] or "portada"))
                  .replace("{{anillos:cierre}}", cierre)
                  .replace("{{raiz}}", raiz)
                  .replace("{{nav}}", nav)
                  .replace("{{cabecera}}", cabecera)
                  .replace("{{contenido}}", cuerpo))

        destino = SALIDA if pag["slug"] == "" else SALIDA / pag["slug"]
        destino.mkdir(parents=True, exist_ok=True)
        (destino / "index.html").write_text(pagina, encoding="utf-8")
        print(f"  {destino.relative_to(RAIZ)}/index.html")

    print(f"\n{len(paginas)} páginas en site/")

    if serve:
        import http.server, socketserver, os
        os.chdir(SALIDA)
        with socketserver.TCPServer(("", 8000), http.server.SimpleHTTPRequestHandler) as s:
            print("http://localhost:8000  (ctrl-c para parar)")
            s.serve_forever()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--serve", action="store_true", help="servir en localhost:8000")
    main(**vars(ap.parse_args()))
