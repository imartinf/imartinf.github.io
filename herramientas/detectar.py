#!/usr/bin/env python3
"""
Detector de publicaciones nuevas.

Consulta OpenAlex, ORCID y Crossref por el ORCID de Iván, compara con
datos/publicaciones.yaml (y con datos/ignorados.yaml) y, por cada trabajo que no está:

  - añade al YAML una entrada `borrador: true` con lo que dan las APIs (build.py no
    publica borradores);
  - guarda su BibTeX en datos/bibtex/<clave>.bib, listo para importar en el editor CVN;
  - escribe en $SALIDA_PR (por defecto pr.md) el cuerpo del PR: qué hay que completar
    y qué hacer en ORCID, CVN y LinkedIn.

Además avisa de las publicaciones del YAML que ORCID no tiene.

    python3 herramientas/detectar.py              # modifica el YAML y escribe pr.md
    python3 herramientas/detectar.py --en-seco    # solo informa

Sale con código 0 siempre; si no hay nada nuevo no escribe pr.md.
"""

import argparse
import json
import os
import pathlib
import re
import sys
import unicodedata
import urllib.parse
import urllib.request

RAIZ = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
import publicaciones  # noqa: E402

ORCID = "0009-0004-2769-9752"
CORREO = "ivan.martinf@upm.es"  # OpenAlex y Crossref piden un contacto para el «polite pool»
YAML = RAIZ / "datos" / "publicaciones.yaml"
IGNORADOS = RAIZ / "datos" / "ignorados.yaml"
BIBTEX = RAIZ / "datos" / "bibtex"
UA = f"imartinf.github.io-detector (mailto:{CORREO})"

# Tipos que no son publicaciones propias: no se proponen.
TIPOS_FUERA = {"dataset", "peer-review", "paratext", "erratum", "retraction", "grant", "component",
               "editorial", "letter", "other"}


# ------------------------------------------------------------------ red

def pedir(url, accept="application/json"):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": accept})
    with urllib.request.urlopen(req, timeout=30) as r:
        datos = r.read().decode("utf-8")
    return json.loads(datos) if "json" in accept else datos


def intentar(f, *a, **k):
    try:
        return f(*a, **k)
    except Exception as e:  # una fuente caída no debe tumbar el resto
        print(f"  aviso: {e}", file=sys.stderr)
        return None


# ---------------------------------------------------------- normalizar

def norm_doi(doi):
    if not doi:
        return None
    doi = doi.strip().lower()
    return re.sub(r"^https?://(dx\.)?doi\.org/", "", doi)


def norm_titulo(t):
    t = unicodedata.normalize("NFKD", t or "").encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]", "", t.lower())


def es_preprint_de(doi):
    return bool(doi) and (doi.startswith("10.2139/ssrn") or doi.startswith("10.48550/arxiv"))


# --------------------------------------------------------------- fuentes

def openalex():
    url = ("https://api.openalex.org/works?per-page=200&mailto=" + CORREO +
           f"&filter=author.orcid:{ORCID}")
    r = pedir(url)
    out = []
    for w in r["results"]:
        abstract = None
        if w.get("abstract_inverted_index"):
            pos = {}
            for palabra, idx in w["abstract_inverted_index"].items():
                for i in idx:
                    pos[i] = palabra
            abstract = " ".join(pos[i] for i in sorted(pos))
        src = (w.get("primary_location") or {}).get("source") or {}
        bib = w.get("biblio") or {}
        out.append({
            "fuente": "OpenAlex",
            "titulo": w.get("title") or "",
            "doi": norm_doi(w.get("doi")),
            "anio": w.get("publication_year"),
            "tipo_api": w.get("type"),
            "autores": [a["author"]["display_name"] for a in w.get("authorships", [])],
            "contenedor": src.get("display_name"),
            "volumen": bib.get("volume"), "numero": bib.get("issue"),
            "pag": "–".join(x for x in (bib.get("first_page"), bib.get("last_page")) if x) or None,
            "abstract": abstract,
            "url": (w.get("primary_location") or {}).get("landing_page_url"),
        })
    return out


def orcid():
    r = pedir(f"https://pub.orcid.org/v3.0/{ORCID}/works")
    out = []
    for g in r.get("group", []):
        s = g["work-summary"][0]
        dois = [e["external-id-value"] for e in s.get("external-ids", {}).get("external-id", [])
                if e["external-id-type"] == "doi"]
        fecha = s.get("publication-date") or {}
        out.append({
            "fuente": "ORCID",
            "titulo": s["title"]["title"]["value"],
            "doi": norm_doi(dois[0]) if dois else None,
            "anio": int(fecha["year"]["value"]) if fecha.get("year") else None,
            "tipo_api": s.get("type"),
        })
    return out


def crossref():
    r = pedir(f"https://api.crossref.org/works?filter=orcid:{ORCID}&rows=200&mailto={CORREO}")
    out = []
    for w in r["message"]["items"]:
        partes = (w.get("issued") or {}).get("date-parts") or [[None]]
        out.append({
            "fuente": "Crossref",
            "titulo": (w.get("title") or [""])[0],
            "doi": norm_doi(w.get("DOI")),
            "anio": partes[0][0],
            "tipo_api": w.get("type"),
            "autores": [f"{a.get('given', '')} {a.get('family', '')}".strip() for a in w.get("author", [])],
            "contenedor": (w.get("container-title") or [None])[0],
            "volumen": w.get("volume"), "numero": w.get("issue"), "pag": w.get("page"),
        })
    return out


def bibtex(doi):
    """BibTeX de doi.org, con un campo por línea (doi.org lo da todo en una)."""
    bib = intentar(pedir, f"https://doi.org/{doi}", accept="application/x-bibtex; charset=utf-8")
    if not bib:
        return None
    bib = bib.strip()
    m = re.match(r"(@\w+\{[^,]+,)\s*(.*)\}\s*$", bib, re.S)
    if not m:
        return bib
    campos = re.split(r"(?<=\}),\s*(?=[\w-]+=)", m.group(2).strip())
    return m.group(1) + "\n" + ",\n".join("    " + c.strip() for c in campos) + "\n}"


# ------------------------------------------------------------- comparar

def conocidos(pubs, ignorados):
    dois, titulos = set(), set()
    for p in pubs + ignorados:
        if p.get("doi"):
            dois.add(norm_doi(p["doi"]))
        if p.get("titulo"):
            titulos.add(norm_titulo(p["titulo"]))
    return dois, titulos


def fusionar(listas):
    """Un registro por trabajo (clave DOI o título), quedándose con el campo más completo."""
    por_clave = {}
    for item in (i for lista in listas if lista for i in lista):
        clave = item["doi"] or norm_titulo(item["titulo"])
        r = por_clave.setdefault(clave, {"fuentes": set()})
        r["fuentes"].add(item["fuente"])
        for k, v in item.items():
            if k != "fuente" and v and not r.get(k):
                r[k] = v
    # mismo título con y sin DOI → uno solo
    por_titulo = {}
    for clave, r in list(por_clave.items()):
        t = norm_titulo(r.get("titulo"))
        if t in por_titulo and t:
            otro = por_titulo[t]
            otro["fuentes"] |= r["fuentes"]
            for k, v in r.items():
                if v and not otro.get(k):
                    otro[k] = v
            del por_clave[clave]
        else:
            por_titulo[t] = r
    return list(por_clave.values())


TIPOS = {"journal-article": "revista", "article": "revista", "data-paper": "revista",
         "proceedings-article": "congreso", "conference-paper": "congreso", "book-chapter": "congreso",
         "posted-content": "preprint", "preprint": "preprint",
         "dissertation": "tesis", "dissertation-thesis": "tesis"}


def clave_bib(r):
    primero = (r.get("autores") or ["anon"])[0].split()[-1]
    primero = norm_titulo(primero) or "anon"
    palabra = next((w for w in re.findall(r"[A-Za-z]+", r.get("titulo", "")) if len(w) > 3), "x").lower()
    return f"{primero}{r.get('anio') or ''}{palabra}"


def borrador(r):
    tipo = TIPOS.get(r.get("tipo_api"), "congreso")
    ref = ""
    if r.get("volumen"):
        ref = r["volumen"] + (f"({r['numero']})" if r.get("numero") else "")
        if r.get("pag"):
            ref += f":{r['pag']}"
    e = {
        "titulo": r["titulo"],
        "borrador": True,
        "tipo": tipo,
        "estado": "publicado",
        "anio": r.get("anio"),
    }
    if r.get("doi"):
        e["doi"] = r["doi"]
    elif r.get("url"):
        e["enlace"] = {"texto": "PDF", "url": r["url"]}
    e["autores"] = r.get("autores") or []
    if r.get("contenedor"):
        e["venue"] = f"*{r['contenedor']}*" + (f" {ref}" if ref else "")
    if tipo == "revista":
        e["revista"] = r.get("contenedor")
        if ref:
            e["referencia"] = ref
        e["autores_cv"] = "PENDIENTE"
        e["jcr"] = {"factor": None, "cuartil": None, "top25": None}
        e["correspondencia"] = None
    e["research"] = False
    if r.get("abstract"):
        e["abstract"] = r["abstract"]
    e["_fuentes"] = sorted(r["fuentes"])
    return e


# -------------------------------------------------------------- informe

def checklist(e, en_orcid, ruta_bib):
    doi = e.get("doi")
    falta = []
    if e.get("tipo") == "revista":
        falta.append("`autores_cv`, `jcr` (factor, cuartil, top25) y `correspondencia`")
    falta.append("`resumen` y `research: true` si va en la página de Research")
    lineas = [f"### {e['titulo']}",
              f"{e.get('tipo')} · {e.get('anio')} · " + (f"[{doi}](https://doi.org/{doi})" if doi else "sin DOI")
              + f" · detectado en {', '.join(e['_fuentes'])}", "",
              f"- [ ] Completar en el YAML: {'; '.join(falta)}, y quitar `borrador: true`"]
    if not en_orcid:
        lineas.append("- [ ] **ORCID**: no lo tiene. *Añadir trabajos → Buscar y enlazar* (Crossref) "
                      f"o *Añadir DOI* con `{doi}`" if doi else
                      "- [ ] **ORCID**: no lo tiene y no hay DOI; añadirlo a mano")
    else:
        lineas.append("- [x] ORCID ya lo tiene")
    lineas.append("- [ ] **CVN** (cvn.fecyt.es/editor): bloque 6 → *Importar* desde ORCID"
                  + (f", o desde BibTeX con `{ruta_bib}`" if ruta_bib else ""))
    venue = e.get("revista") or (e.get("venue") or "").strip("*")
    texto = f"Nuevo trabajo publicado: «{e['titulo']}»"
    if venue:
        texto += f", en {venue}"
    texto += "."
    if doi:
        texto += f" https://doi.org/{doi}"
    lineas += ["- [ ] **LinkedIn**: borrador para retocar", "", "  > " + texto, ""]
    return "\n".join(lineas)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--en-seco", action="store_true")
    args = ap.parse_args()

    import yaml
    pubs = publicaciones.cargar(YAML, borradores=True)
    ignorados = yaml.safe_load(IGNORADOS.read_text(encoding="utf-8")) if IGNORADOS.exists() else []
    ignorados = ignorados or []

    print("Consultando OpenAlex, ORCID y Crossref…", file=sys.stderr)
    oa, oc, cr = intentar(openalex), intentar(orcid), intentar(crossref)
    todos = fusionar([oa, oc, cr])
    dois, titulos = conocidos(pubs, ignorados)
    orcid_dois = {i["doi"] for i in (oc or []) if i["doi"]}
    orcid_tit = {norm_titulo(i["titulo"]) for i in (oc or [])}

    nuevos = [r for r in todos
              if r.get("tipo_api") not in TIPOS_FUERA
              and r.get("doi") not in dois
              and norm_titulo(r.get("titulo")) not in titulos]
    nuevos.sort(key=lambda r: -(r.get("anio") or 0))

    # Publicadas en la web que ORCID no tiene
    sin_orcid = [p for p in pubs if p.get("estado") == "publicado" and not p.get("borrador")
                 and norm_doi(p.get("doi")) not in orcid_dois
                 and norm_titulo(p["titulo"]) not in orcid_tit] if oc is not None else []

    # Aceptados (working notes, actas pendientes) que ya aparecen publicados en alguna fuente
    por_titulo = {norm_titulo(r.get("titulo")): r for r in todos}
    ya_salieron = [(p, por_titulo[norm_titulo(p["titulo"])]) for p in pubs
                   if p.get("estado") == "aceptado" and not p.get("aviso_publicado")
                   and norm_titulo(p["titulo"]) in por_titulo]

    print(f"{len(ya_salieron)} aceptados que ya aparecen publicados", file=sys.stderr)
    for p, r in ya_salieron:
        print(f"  ✓ {p['titulo'][:70]} → {r.get('doi') or r.get('url')}", file=sys.stderr)
    print(f"{len(todos)} trabajos en las fuentes · {len(nuevos)} nuevos · "
          f"{len(sin_orcid)} publicados que ORCID no tiene", file=sys.stderr)
    for r in nuevos:
        print(f"  + {r.get('anio')} {r.get('tipo_api')} {r.get('doi')} {r['titulo'][:70]} "
              f"[{', '.join(sorted(r['fuentes']))}]", file=sys.stderr)
    if args.en_seco or not (nuevos or ya_salieron):
        for p in sin_orcid:
            print(f"  ORCID no tiene: {p['titulo'][:70]}", file=sys.stderr)
        return

    # Anotar en el YAML dónde ha salido cada aceptado, para que haya un cambio que revisar
    if ya_salieron:
        texto = YAML.read_text(encoding="utf-8")
        for p, r in ya_salieron:
            destino = f"https://doi.org/{r['doi']}" if r.get("doi") else (r.get("url") or "?")
            i = texto.find(p["titulo"][:60])
            j = texto.find("estado: aceptado", i)
            if i >= 0 and j >= 0 and "aviso_publicado" not in texto[j:j + 200]:
                fin = texto.index("\n", j)
                texto = texto[:fin] + f"\n  aviso_publicado: {destino}  # detector: revisar y pasar a publicado" + texto[fin:]
        YAML.write_text(texto, encoding="utf-8")

    BIBTEX.mkdir(parents=True, exist_ok=True)
    bloques, entradas = [], []
    for r in nuevos:
        e = borrador(r)
        ruta_bib = None
        if r.get("doi"):
            bib = bibtex(r["doi"])
            if bib:
                e["bibtex"] = bib.strip() + "\n"
                ruta_bib = BIBTEX / f"{clave_bib(r)}.bib"
                ruta_bib.write_text(bib.strip() + "\n", encoding="utf-8")
                ruta_bib = ruta_bib.relative_to(RAIZ)
        en_orcid = r.get("doi") in orcid_dois or norm_titulo(r["titulo"]) in orcid_tit
        bloques.append(checklist(e, en_orcid, ruta_bib))
        e.pop("_fuentes")
        entradas.append(e)

    # Añadir al final del YAML sin reescribir lo que ya hay
    import io
    if not entradas:
        entradas = None
    if entradas:
        buf = io.StringIO()
        yaml.dump(entradas, buf, allow_unicode=True, sort_keys=False, width=100)
        with YAML.open("a", encoding="utf-8") as f:
            f.write("\n# --- propuestas por el detector: completar y quitar `borrador: true` ---\n")
            f.write(buf.getvalue())

    cuerpo = []
    if nuevos:
        cuerpo += [f"El detector ha encontrado **{len(nuevos)}** trabajo(s) que no están en "
                   "`datos/publicaciones.yaml`. Están añadidos al final como `borrador: true`, "
                   "así que la web no cambia hasta que los completes.", "",
                   "Si alguno no debe aparecer (un dataset, un preprint ya publicado…), bórralo del YAML "
                   "y añade su DOI o título a `datos/ignorados.yaml` para que no vuelva a salir.", ""]
        cuerpo += bloques
    if ya_salieron:
        cuerpo += ["---", "", "#### Aceptados que ya están publicados", "",
                   "En el YAML siguen como `estado: aceptado`, con una línea `aviso_publicado` donde han "
                   "salido. Cambiar a `publicado`, poner el DOI o el enlace definitivo, borrar el aviso y "
                   "repetir ORCID / CVN / LinkedIn como con un trabajo nuevo.", ""]
        for p, r in ya_salieron:
            destino = (f"[{r['doi']}](https://doi.org/{r['doi']})" if r.get("doi")
                       else (r.get("url") or "sin enlace"))
            cuerpo.append(f"- [ ] {p['titulo']} → {destino} (en {', '.join(sorted(r['fuentes']))})")
        cuerpo.append("")
    if sin_orcid:
        cuerpo += ["---", "", "#### Publicados en la web que ORCID todavía no tiene", ""]
        cuerpo += [f"- [ ] {p['titulo']}" + (f" — `{p['doi']}`" if p.get("doi") else "") for p in sin_orcid]
    pathlib.Path(os.environ.get("SALIDA_PR", "pr.md")).write_text("\n".join(cuerpo) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
