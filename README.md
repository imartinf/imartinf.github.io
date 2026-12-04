# imartinf.github.io

Sitio personal de Iván Martín-Fernández. Sin framework: un generador de noventa
líneas (`build.py`) que convierte markdown en HTML con el sistema visual IMF.

## Trabajar en local

```bash
uv sync
uv run python build.py --serve      # http://localhost:8000
```

O sin uv: `pip install markdown pymdown-extensions pyyaml && python3 build.py --serve`.

## Publicar

`git push` a `main`. La acción de `.github/workflows/deploy.yml` construye y publica.

> La primera vez hay que ir a **Settings → Pages** del repo y poner *Source: GitHub Actions*.
> La rama `gh-pages` que quedó de mkdocs se puede borrar después.

## Publicaciones

`datos/publicaciones.yaml` es la **única fuente de verdad**. De ahí salen la página
Research, las secciones de revistas de los dos CV y todos sus contadores (nº de artículos,
Q1, primer o segundo autor, en revisión). En los `.md` solo hay marcadores `{{pub:…}}`;
la lista está en `publicaciones.py`.

Cada lunes, `.github/workflows/publicaciones.yml` ejecuta `herramientas/detectar.py`, que
consulta OpenAlex, ORCID y Crossref. Si aparece algo que no está en el YAML ni en
`datos/ignorados.yaml`, abre un PR con:

- la entrada añadida como `borrador: true` (no se publica hasta quitarlo), con autores,
  revista, abstract y BibTeX ya puestos;
- lo que falta por rellenar a mano (cuartil JCR, resumen…);
- qué hacer en ORCID, en el editor CVN (con el `.bib` en `datos/bibtex/`) y un borrador
  para LinkedIn;
- las publicaciones de la web que ORCID todavía no tiene.

Para probarlo en local sin tocar nada: `python3 herramientas/detectar.py --en-seco`.

> Para que la acción pueda abrir PR: **Settings → Actions → General → Workflow permissions**
> → marcar *Allow GitHub Actions to create and approve pull requests*.

## Estructura

```
contenido/       las páginas, en markdown. Añadir un .md = añadir una página.
tema/base.html   la plantilla. Cinco marcadores: {{titulo}}, {{nav}}, {{cabecera}}…
tema/estilos.css el sistema visual entero. Nada lo sobrescribe.
estatico/        se copia tal cual a la raíz del sitio (imágenes, la hoja de la ACB)
datos/           publicaciones.yaml (fuente de verdad), ignorados.yaml, bibtex/
publicaciones.py convierte el YAML en markdown y cuenta lo que pide el CV
herramientas/    detectar.py, el buscador de publicaciones nuevas
build.py         el generador
```

## Cómo se escribe una página

```markdown
---
titulo: Research                 el <h1>
antetitulo: Publicaciones        el rótulo en mono sobre el título
entradilla: Una línea de qué es  el párrafo grande de debajo
nav: Research                    cómo aparece en la navegación
orden: 2                         posición en la navegación
foto: assets/retrato.jpg         opcional: la foto como fondo de la entrada
---

## Una sección
```

Las secciones se numeran solas (`01`, `02`…): el número lo pone `build.py`, no se escribe.

Bloques disponibles:

```markdown
::: idea
La frase que quieres destacar.
:::

::: tarjetas
- **Título** texto de la tarjeta
- **Otro** otra tarjeta
:::

??? note "Abstract"
    Texto plegado.
```

Y clases sueltas: `{ .lede }` en un párrafo de entrada, `{ .boton }` o
`{ .boton .primario }` en un enlace, `class="retrato"` en una imagen.

El párrafo que va justo detrás de un `###` se compone solo como ficha —autores, venue y
DOI— sin tener que marcarlo.

## El sistema visual

Colores, tipografía, radios y trazos salen de `identidad-imf/tokens.json` (Sistema IMF
v1.2, «laboratorio vivo»). Llegan al sitio en `tema/tokens.css`, copia literal de
`identidad-imf/dist/tokens.css`: si el repo del sistema está al lado, `build.py` la
refresca solo; si no, se usa la que está commiteada. `tema/estilos.css` no define
colores, solo decide cómo se usan.

- **Formas redondas**: tarjetas, ideas y desplegables a `--radius-panel`; la barra,
  los botones, el antetítulo y los números de sección en píldora (el número, de brote);
  el pie es un panel bosque a `--radius-divider`.
- **Portada con foto** (`foto:` en el front matter, hoy solo en Home): la foto es el fondo
  de un panel bosque que abarca cabecera y presentación, y se corta antes de la primera
  sección numerada. Se funde en bosque hacia la derecha y abajo, y un hueco flotante
  impide que el texto pase por encima de la persona: está pensado para una foto con la
  persona en la mitad izquierda. En móvil, la foto va arriba y el texto debajo.
- **Anillos de crecimiento**: el único adorno, en la portada y en el pie. Los dibuja
  `anillos()` en `build.py`, con la página como semilla: cada página tiene los suyos y
  salen igual en cada build. Se ocultan en móvil y nunca van detrás de texto.
- **Movimiento**: los anillos se trazan al cargar y se mecen muy despacio, el retrato
  «respira», la raya de la marca crece, las secciones suben al entrar en pantalla y las
  tarjetas se levantan al pasar por encima. Todo se apaga con *reducir movimiento* y al
  imprimir, y sin JS no se oculta nada.
