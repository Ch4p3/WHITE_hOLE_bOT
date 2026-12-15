"""Conserva solo métricas numéricas de la lectura más cercana a 48 horas por publicación."""
import datetime as dt
import json
from pathlib import Path


def medir(datos, cache):
    ahora = dt.datetime.strptime(datos["generado"], "%Y-%m-%d %H:%M UTC").replace(tzinfo=dt.timezone.utc)
    for red, clave in (("youtube", "yt"), ("facebook", "fb"), ("instagram", "ig")):
        for v in datos.get(red, []):
            if clave == "yt" and v.get("estado") != "public":
                continue
            try:
                fecha = dt.datetime.fromisoformat(v["fecha"].replace("Z", "+00:00"))
                edad = round((ahora-fecha).total_seconds()/60)
            except (KeyError, TypeError, ValueError, AttributeError):
                continue
            if not 36*60 <= edad <= 60*60 or not v.get("id"):
                continue
            ident = clave + ":" + str(v["id"])
            m = v.get("metricas") or {}
            if clave == "fb":
                vistas = next((m[k] for k in ("fb_reels_total_plays", "blue_reels_play_count", "total_video_views")
                               if m.get(k) is not None), None)
                accion = m.get("post_video_followers")
            elif clave == "ig":
                vistas = m.get("views")
                accion = sum((m["saved"], m["shares"])) if all(isinstance(m.get(k), int) for k in ("saved","shares")) else None
            else:
                vistas, accion = v.get("vistas"), v.get("likes")
            if not isinstance(vistas, (int, float)) or vistas < 0:
                continue
            viejo = cache.get(ident)
            if viejo and abs(viejo["min"]-2880) <= abs(edad-2880):
                continue
            cache[ident] = {"min": edad, "v": vistas, "a": accion if isinstance(accion, (int,float)) else None,
                            "dia": fecha.date().isoformat()}
    limite = (ahora.date()-dt.timedelta(days=32)).isoformat()
    return {k:v for k,v in cache.items() if v["dia"] >= limite}


def compilar(carpeta):
    destino = carpeta/"corte48.json"
    cache = json.loads(destino.read_bytes()) if destino.exists() else {}
    archivos = sorted(carpeta.glob("2*.json")) if not destino.exists() else []
    for f in archivos + [carpeta/"ultimo.json"]:
        cache = medir(json.loads(f.read_bytes()), cache)
    destino.write_text(json.dumps(cache, separators=(",", ":")), encoding="utf8")


if __name__ == "__main__":
    compilar(Path("stats"))
