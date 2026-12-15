"""Inspección de solo lectura para los guiones de White Hole (Python 3.10+).

python revisar_guiones.py --github
python revisar_guiones.py --carpeta . --publicados

La opción de GitHub abre una copia pública en memoria. Solo lee JSON de guiones.
No importa el código del bot, no publica, no mueve archivos ni usa credenciales.
"""
import argparse
import io
import json
import re
import sys
import zipfile
from collections import Counter, defaultdict
from pathlib import Path
from urllib.request import urlopen


def leer(carpeta, revision, publicados):
    estados = ["pendientes", "publicados"] if publicados else ["pendientes"]
    if carpeta:
        for sub in ("guiones", "guiones/es"):
            for estado in estados:
                ruta = carpeta / sub / estado
                if not ruta.is_dir():
                    raise ValueError(f"No se encontró {ruta}")
                for archivo in sorted(ruta.glob("*.json")):
                    yield archivo.relative_to(carpeta).as_posix(), archivo.read_bytes()
        return
    if revision != "main" and not re.fullmatch("[a-f0-9]{40}", revision):
        raise ValueError("La revisión debe ser main o un identificador Git de 40 caracteres")
    url = "https://codeload.github.com/Ch4p3/WHITE_hOLE_bOT/zip/" + revision
    limite = 100 * 1024**2
    with urlopen(url, timeout=60) as respuesta:
        datos = respuesta.read(limite + 1)
    if len(datos) > limite:
        raise ValueError("El archivo supera los 100 MiB. Usa --carpeta con una copia local.")
    with zipfile.ZipFile(io.BytesIO(datos)) as z:
        for item in z.infolist():
            ruta = item.filename.partition("/")[2]
            m = re.fullmatch(r"guiones/(?:es/)?(pendientes|publicados)/[^/]+\.json", ruta)
            if m and m[1] in estados:
                if item.file_size > 2 * 1024**2:
                    raise ValueError(f"Guion demasiado grande para esta revisión en {ruta}")
                yield ruta, z.read(item)


def revisar(g, idioma):
    """Señales editoriales para revisión humana. No comprueba las fuentes en línea."""
    titulo = str(g.get("titulo") or "").strip()
    if not titulo:
        yield "Falta el título"
    if idioma == "en" and len(titulo) > 100:
        yield f"YouTube recortaría el título de {len(titulo)} caracteres a 100"
    if g.get("idioma", "en") != idioma:
        yield "Idioma distinto al de la carpeta"
    if not g.get("fuentes"):
        yield "Faltan fuentes"
    escenas = g.get("escenas")
    if not isinstance(escenas, list) or not escenas:
        yield "Faltan escenas"
        return
    sin_crunch = re.search(r"\b(?:sin|no|without)(?: un solo| a single| hacer un solo)? crunch(?:es)?\b",
                           titulo, re.I)
    for n, escena in enumerate(escenas, 1):
        if not isinstance(escena, dict) or not isinstance(escena.get("visual"), dict):
            yield f"Escena {n} sin visual válido"
            continue
        v = escena["visual"]
        pose = str(v.get("pose", "")).lower()
        frase = str(escena.get("texto") or "").strip()
        if not frase:
            yield f"Escena {n} sin narración"
        if sin_crunch and pose == "abdominal":
            yield f"Escena {n} con abdominal corto aunque el título promete evitarlo"
        if v.get("tipo") != "monito":
            continue
        indicacion = (frase + " " + str(v.get("titulo") or "")).casefold()
        casos = {
            "plancha": (r"plancha (?:de lado|lateral)|side plank|sube una pierna|plancha \+ pierna"
                        r"|perro[ -]p[áa]jaro|bird[ -]?dog"),
            "sentadilla": r"sentadilla a una pierna|single[ -]leg squat",
            "puente": r"puente a una pierna|(?:one|single)[ -]leg (?:glute )?bridge",
            "zancada": r"peso muerto|deadlift",
        }
        if pose in casos and re.search(casos[pose], indicacion):
            yield f"Escena {n} · verificar si la pose «{pose}» muestra la variante narrada"


def analizar(archivos):
    avisos, turnos, cifras = [], defaultdict(list), Counter()
    for ruta, datos in archivos:
        idioma = "es" if ruta.startswith("guiones/es/") else "en"
        estado = "pendientes" if "/pendientes/" in ruta else "publicados"
        cifras[idioma, estado] += 1
        try:
            g = json.loads(datos)
            if not isinstance(g, dict):
                raise ValueError
        except (ValueError, UnicodeError):
            avisos.append(f"{ruta} · JSON inválido o sin objeto principal")
            continue
        if estado == "pendientes":
            if g.get("pilar") == "cuerpo":
                cifras[idioma, "cuerpo"] += 1
            if g.get("fecha") and g.get("turno"):
                turnos[idioma, str(g["fecha"]), str(g["turno"])].append(Path(ruta).name)
        avisos.extend(f"{ruta} · {a}" for a in revisar(g, idioma))
    for (idioma, fecha, turno), nombres in sorted(turnos.items()):
        if len(nombres) > 1:
            avisos.insert(0, f"{idioma.upper()} · {fecha} {turno} · Coinciden " + " y ".join(sorted(nombres)))
    return cifras, avisos


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    origen = p.add_mutually_exclusive_group(required=True)
    origen.add_argument("--carpeta", type=Path, help="Raíz de una copia local del bot")
    origen.add_argument("--github", action="store_true", help="Leer el repositorio público")
    p.add_argument("--revision", default="main", help="main o un commit de GitHub")
    p.add_argument("--publicados", action="store_true", help="Revisar también los guiones archivados")
    args = p.parse_args()
    try:
        cifras, avisos = analizar(leer(args.carpeta, args.revision, args.publicados))
    except (OSError, ValueError, zipfile.BadZipFile) as e:
        p.exit(2, f"No se pudo completar la revisión. {e}\n")
    if not cifras:
        p.exit(2, "No se encontraron guiones en las carpetas solicitadas.\n")
    print("Origen", args.carpeta or "GitHub · " + args.revision)
    for idioma in ("es", "en"):
        print(f"{idioma.upper()} · {cifras[idioma, 'pendientes']} pendientes · "
              f"{cifras[idioma, 'cuerpo']} con etiqueta cuerpo" +
              (f" · {cifras[idioma, 'publicados']} archivados" if args.publicados else ""))
    print(f"{len(avisos)} avisos para revisar. No se ha modificado la cola.")
    for aviso in avisos:
        print(" -", aviso)


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    main()
