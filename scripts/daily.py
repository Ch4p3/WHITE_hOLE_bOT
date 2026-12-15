"""
Tarea diaria: toma el próximo guion pendiente, genera el Short y te lo manda a Telegram
con el título, la descripción y los hashtags listos para copiar. Luego mueve el guion
a guiones/publicados/ para no repetirlo.

Uso local de prueba (sin Telegram y sin mover nada):  python scripts/daily.py --prueba
"""
import os, sys, json, glob, shutil, datetime, argparse
import requests

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "engine"))
from make_short import render  # noqa: E402
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import youtube  # noqa: E402
import facebook  # noqa: E402
import tiktok  # noqa: E402
import instagram  # noqa: E402

PEND = os.path.join(ROOT, "guiones", "pendientes")
PUB = os.path.join(ROOT, "guiones", "publicados")
PEND_ES = os.path.join(ROOT, "guiones", "es", "pendientes")
PUB_ES = os.path.join(ROOT, "guiones", "es", "publicados")
VOZ = os.path.join(ROOT, "voices", "en-us-ryan-high.onnx")
OUT = os.path.join(ROOT, "out")

class TelegramError(Exception):
    pass

def telegram(method, token, **kw):
    r = requests.post(f"https://api.telegram.org/bot{token}/{method}", timeout=120, **kw)
    if not r.ok:
        raise TelegramError(f"Telegram respondió {r.status_code}: {r.text[:300]}")
    return r.json()

def diagnose_chat(token):
    """Si el chat_id no sirve, mira quién le ha escrito al bot y propone el ID correcto."""
    me = telegram("getMe", token)["result"]
    print(f"Bot conectado: @{me.get('username')} ({me.get('first_name')})")
    ups = telegram("getUpdates", token)["result"]
    chats = {}
    for u in ups:
        m = u.get("message") or u.get("edited_message") or {}
        c = m.get("chat", {})
        if c.get("type") == "private":
            chats[c["id"]] = c.get("first_name", "")
    for cid, name in chats.items():
        print(f"  Chat privado encontrado: ...{str(cid)[-3:]}")
    return list(chats)


# ------------------------------------------------------------------ pilares y turnos
# Cada guion pertenece a un pilar (campo "pilar" o, si falta, se deduce del nombre del archivo).
# Cada turno prefiere ciertos pilares; si no hay ninguno en cola, sale el primero de la cola (FIFO).
import re
PILAR_PALABRAS = [
    ("mercado", r"0000_mercado"),
    ("cuerpo", r"qps|whatif|plancha|sentadilla|squat|puente|bridge|plank|pasos|steps|caminar|walking|ejercicio|exercise|fitness|medicin|medication|gluteo|glute|crunch|push"),
    ("historia", r"roma|rome|espana|spain|hungria|hungary|imperio|empire|historia|history"),
    ("dinero", r"mercado|market|magnific|google|nvidia|samsung|dinero|money|pago|payment|compound|liquidity|vwap|moving_average|economia|credit|cvv|recompensas|rewards|debt"),
    ("tech", r"tech|_ia_|_ai_|what_is_ai|rsa|primo|prime|luhn|euclid|noticia|news|airplane|battery|phone|celular|gps|qr|spam|webcam|incognito|divide|quadratic|neutron|voyager|sunlight"),
]

def pilar(ruta):
    try:
        p = json.load(open(ruta, encoding="utf-8")).get("pilar")
        if p:
            return p
    except Exception:
        pass
    nombre = os.path.basename(ruta).lower()
    for pil, rx in PILAR_PALABRAS:
        if re.search(rx, nombre):
            return pil
    return "otro"

def turno_bogota():
    ahora = datetime.datetime.utcnow() - datetime.timedelta(hours=5)
    return ahora.hour, ahora.weekday()

TEMAS = dict(C="cuerpo", D="dinero", T="tech", H="historia")
# Un ciclo por red. Las reservas tienen prioridad y el extra de mercado va aparte.
CICLOS = {
    "youtube":   ("CDCT", "DCTC", "CHCD", "TCDC", "CTCD"),
    "instagram": ("CCHCD", "CTCDC", "DCCTD", "CCTCD"),
    "facebook":  ("CCHTD", "HTCDC", "DCHTD", "CHTCD"),
}


def objetivo(red, fecha, turno):
    ciclo = CICLOS[red]
    horas = ("07:15","13:15","16:15","19:15") if red=="youtube" else ("07:15","10:15","13:15","16:15","19:15")
    dia = (fecha-datetime.date(2026,12,16)).days
    return TEMAS[ciclo[dia % len(ciclo)][horas.index(turno)]]


def preferencias(es):
    fecha = (datetime.datetime.utcnow() - datetime.timedelta(hours=5)).date()
    turno = turno_actual(es)
    if not es:
        return [objetivo("youtube", fecha, turno), "tech", "dinero", "historia", "cuerpo"]
    extra = ["mercado"] if turno=="07:15" and fecha.weekday()<5 else []
    return extra + [objetivo("instagram", fecha, turno), objetivo("facebook", fecha, turno),
                    "tech", "dinero", "historia", "cuerpo"]

def turno_actual(es):
    h, _ = turno_bogota()
    if not es and os.environ.get("EXTRA_EN") == "1":
        return "16:15"
    if es:
        return "07:15" if h < 9 else "10:15" if h < 12 else "13:15" if h < 15 else "16:15" if h < 18 else "19:15"
    return "07:15" if h < 11 else "13:15" if h < 17 else "19:15"

def calendario(g, es):
    if g.get("fecha") is not None:
        try:
            if datetime.date.fromisoformat(g["fecha"]).isoformat() != g["fecha"]:
                return "fecha fuera del formato AAAA-MM-DD"
        except (ValueError, TypeError):
            return "fecha inválida"
    turnos = ("07:15", "13:15", "16:15", "19:15") + (("10:15",) if es else ())
    if g.get("turno") is not None and g["turno"] not in turnos:
        return "turno desconocido para este idioma"


def elegir(pendientes, es):
    """Primero un guion fijado a este turno (campos "fecha" AAAA-MM-DD y "turno" HH:MM); luego por pilar; luego FIFO."""
    if not pendientes:
        return None
    hoy = (datetime.datetime.utcnow() - datetime.timedelta(hours=5)).date().isoformat()
    t = turno_actual(es)
    libres, atrasados = [], []
    for g in pendientes:
        try:
            with open(g, encoding="utf-8") as f:
                c = json.load(f)
        except (OSError, ValueError):
            libres.append(g)  # verificar() informa el error antes de publicar
            continue
        if not isinstance(c, dict) or calendario(c, es):
            libres.append(g)
            continue
        fecha = c.get("fecha") or hoy
        if fecha > hoy:
            continue
        if c.get("turno"):
            if c["turno"] != t:
                continue
            if fecha == hoy:
                return g
            atrasados.append((fecha, g))
        else:
            libres.append(g)
    if atrasados:
        return min(atrasados)[1]
    if not libres:
        return None
    pendientes = libres
    for pref in preferencias(es):
        for g in pendientes:
            if pilar(g) == pref:
                return g
    return pendientes[0]

# ------------------------------------------------------------------ verificación antes de publicar
def verificar(ruta, es):
    """Devuelve (errores, avisos). Un error bloquea la publicación de ese guion."""
    errores, avisos = [], []
    try:
        g = json.load(open(ruta, encoding="utf-8"))
    except Exception as e:
        return [f"JSON inválido: {e}"], []
    if not isinstance(g, dict) or not isinstance(g.get("escenas"), list) or not g["escenas"]:
        return ["falta una lista de escenas"], []
    if any(not isinstance(e, dict) or not isinstance(e.get("visual"), dict)
           or not e["visual"].get("tipo") or not isinstance(e.get("texto"), str)
           or not e["texto"].strip() for e in g["escenas"]):
        return ["escena sin narración o visual válido"], []
    if not isinstance(g.get("titulo"), str) or not g["titulo"].strip():
        return ["falta el título"], []
    problema = calendario(g, es)
    if problema:
        errores.append(problema)
    idioma = g.get("idioma", "en")
    if es and idioma != "es":
        errores.append(f"guion en '{idioma}' dentro de la cola en español")
    if not es and idioma == "es":
        errores.append("guion en español dentro de la cola en inglés")
    voz = (g.get("kokoro") or {}).get("lang", "")
    if voz and es != voz.startswith("es"):
        errores.append(f"la voz ({voz}) no coincide con el idioma de la cola")
    texto_visual = json.dumps([e.get("visual", {}) for e in g.get("escenas", [])], ensure_ascii=False)
    texto_voz = " ".join(e.get("texto", "") for e in g.get("escenas", []))
    norm = lambda x: x.replace("−", "-").replace("\u00a0", " ").replace(" %", "%")
    extra = []
    for e in g.get("escenas", []):      # contadores: el número sale animado (to + suffix)
        v = e.get("visual", {})
        if v.get("tipo") == "counter" and "to" in v:
            extra.append(f"{v['to']}{v.get('suffix', '')}")
        if v.get("tipo") == "equation" and isinstance(v.get("result"), dict):
            r = v["result"]
            extra.append(f"{r.get('value', '')}{r.get('suffix', '')}")
    tv = norm(texto_visual + " " + " ".join(extra))
    for n in re.findall(r"[-−]?\d[\d.,]*\s?%", g.get("titulo", "")):
        if norm(n) not in tv:
            errores.append(f"el número del título '{n}' no aparece en el video")
    if (not isinstance(g.get("fuentes"), list) or not g["fuentes"]
            or not all(isinstance(f, str) and f.strip() for f in g["fuentes"])):
        errores.append("no tiene fuentes")
    if not es and len(g.get("titulo", "")) > 100:
        errores.append("el publicador de YouTube recortaría el título")
    if (re.search(r"\b(?:sin|no|without)(?: un solo| a single| hacer un solo)? crunch(?:es)?\b", g.get("titulo", ""), re.I)
            and any(e["visual"].get("pose") in ("abdominal", "abdominal_mcgill") for e in g["escenas"])):
        errores.append("la rutina promete evitar los crunches pero incluye un abdominal corto")
    n_pal = len(texto_voz.split())
    if es and n_pal > 245:
        avisos.append(f"texto largo ({n_pal} palabras): puede pasar de 90 s")
    if not es and n_pal > 135:      # YouTube: los Shorts de más de ~55 s casi no se ven (mediana 50 vistas vs 459)
        errores.append(f"Short de YouTube muy largo ({n_pal} palabras ≈ {n_pal * 0.41:.0f} s): recortar a ≤ 125 palabras o partirlo")
    elif not es and n_pal > 125:
        avisos.append(f"Short de YouTube algo largo ({n_pal} palabras ≈ {n_pal * 0.41:.0f} s)")
    return errores, avisos

def tomar(pend_dir, es, token=None, chat=None, prueba=False):
    """Elige el guion del turno, saltando (y apartando en revisar/) los que no pasen la verificación."""
    revisar = os.path.join(os.path.dirname(pend_dir), "revisar")
    pend = sorted(glob.glob(os.path.join(pend_dir, "*.json")))
    while True:
        g = elegir(pend, es)
        if not g:
            return None
        err, av = verificar(g, es)
        for x in av:
            print("⚠️ Aviso", os.path.basename(g), "→", x)
        if not err:
            print(f"Turno: pilar '{pilar(g)}' → {os.path.basename(g)}")
            return g
        msg = f"⛔ White Hole: aparté {os.path.basename(g)} para revisión:\n- " + "\n- ".join(err)
        pend.remove(g)
        if prueba:
            print("Prueba, se omite sin mover:", os.path.basename(g), err)
            continue
        print(msg)
        os.makedirs(revisar, exist_ok=True)
        shutil.move(g, os.path.join(revisar, os.path.basename(g)))
        if token and chat:
            try:
                telegram("sendMessage", token, data={"chat_id": chat, "text": msg})
            except Exception:
                pass

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--prueba", action="store_true", help="no envía a Telegram ni mueve el guion")
    ap.add_argument("--voz", default=VOZ)
    a = ap.parse_args()

    token = os.environ.get("TELEGRAM_TOKEN", "").strip()
    chat = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not a.prueba and (not token or not chat):
        raise SystemExit("Faltan los secretos TELEGRAM_TOKEN y/o TELEGRAM_CHAT_ID en GitHub "
                         "(Settings → Secrets and variables → Actions).")

    pendientes = sorted(glob.glob(os.path.join(PEND, "*.json")))
    elegido = tomar(PEND, False, token, chat, prueba=a.prueba) if pendientes else None
    pendientes = sorted(glob.glob(os.path.join(PEND, "*.json")))
    if not pendientes or not elegido:
        msg = ("White Hole: no hay guiones en inglés disponibles en este turno." if pendientes
               else "White Hole: la cola en inglés está vacía.")
        print(msg)
        if not a.prueba:
            try:
                telegram("sendMessage", token, data={"chat_id": chat, "text": msg})
            except TelegramError as e:
                raise SystemExit(str(e))
        return

    guion = elegido
    cfg = json.load(open(guion, encoding="utf-8"))
    os.makedirs(OUT, exist_ok=True)
    video = os.path.join(OUT, "short.mp4")
    print("Generando:", os.path.basename(guion))
    render(guion, video, a.voz)

    quedan = len(pendientes) - 1
    yt_line = ""
    conf = json.load(open(os.path.join(ROOT, "config.json"), encoding="utf-8")).get("youtube", {})
    if not a.prueba and conf.get("subir") and youtube.creds_disponibles():
        try:
            tags = [t.lstrip("#") for t in cfg.get("hashtags", "").split()]
            desc = (cfg.get("descripcion", "") + "\n\n" + cfg.get("hashtags", "") +
                    "\n\nSources:\n" + "\n".join(cfg.get("fuentes", [])))
            vid, estado = youtube.subir(video, cfg.get("titulo", "White Hole"), desc, tags,
                                        conf.get("privacidad", "public"))
            yt_line = f"\n\n▶️ YouTube ({estado}): https://youtube.com/shorts/{vid}"
            print("Subido a YouTube:", vid, estado)
        except Exception as e:
            yt_line = f"\n\n⚠️ No se pudo subir a YouTube: {str(e)[:200]}"
            print(yt_line)
    todo = json.load(open(os.path.join(ROOT, "config.json"), encoding="utf-8"))
    fb_conf, tt_conf = todo.get("facebook", {}), todo.get("tiktok", {})
    texto_social = (cfg.get("titulo", "") + "\n\n" + cfg.get("descripcion", "") + "\n\n" +
                    cfg.get("hashtags", ""))
    if not a.prueba and fb_conf.get("subir") and facebook.creds_disponibles():
        try:
            fid, est = facebook.subir_reel(video, texto_social)
            yt_line += f"\n📘 Facebook ({est}): https://www.facebook.com/reel/{fid}"
            print("Subido a Facebook:", fid, est)
        except Exception as e:
            yt_line += f"\n⚠️ No se pudo subir a Facebook: {str(e)[:200]}"
            print("Facebook:", e)
    if not a.prueba and tt_conf.get("subir") and not tt_conf.get("solo_es") and tiktok.creds_disponibles():
        try:
            pid, est = tiktok.subir(video, cfg.get("titulo", "") + " " + cfg.get("hashtags", ""),
                                    tt_conf.get("privacidad", "PUBLIC_TO_EVERYONE"),
                                    tt_conf.get("modo", "bandeja"))
            yt_line += f"\n🎵 TikTok: {est}"
            print("Subido a TikTok:", pid, est)
        except Exception as e:
            yt_line += f"\n⚠️ No se pudo subir a TikTok: {str(e)[:200]}"
            print("TikTok:", e)
    caption = (f"🎬 {cfg.get('titulo', '')}\n\n"
               f"{cfg.get('descripcion', '')}\n\n"
               f"{cfg.get('hashtags', '')}\n\n"
               f"📚 Fuentes:\n" + "\n".join(cfg.get("fuentes", [])) +
               f"{yt_line}\n\n📦 Quedan {quedan} guiones en cola.")[:1024]
    if a.prueba:
        print("---- caption ----\n" + caption)
        print("Video de prueba en:", video)
        return

    def send(cid):
        with open(video, "rb") as f:
            telegram("sendVideo", token, data={"chat_id": cid, "caption": caption, "supports_streaming": "true"},
                     files={"video": ("short.mp4", f, "video/mp4")})
    try:
        send(chat)
    except TelegramError as e:
        if "chat not found" not in str(e):
            raise SystemExit(str(e))
        print("El TELEGRAM_CHAT_ID guardado no funciona. Buscando el chat correcto...")
        found = diagnose_chat(token)
        if len(found) != 1:
            raise SystemExit("No pude deducir el chat. Escríbele /start al bot y vuelve a intentar.")
        send(found[0])
        print("✅ Enviado usando el chat detectado. Revisa el secreto TELEGRAM_CHAT_ID.")
    os.makedirs(PUB, exist_ok=True)
    hoy = datetime.date.today().isoformat()
    shutil.move(guion, os.path.join(PUB, f"{hoy}_{os.path.basename(guion)}"))
    with open(os.path.join(OUT, "ultimo.txt"), "w") as f:      # para que el workflow guarde el video con su nombre real
        f.write(f"{hoy}_{os.path.basename(guion)[:-5]}")
    print("Enviado a Telegram y movido a publicados.")

def pareja_meta(guion, cfg):
    """Separar destinos solo con dos guiones libres, válidos y sin redes prescritas."""
    if any(cfg.get(k) for k in ("fecha", "turno", "redes")):
        return None
    fecha = (datetime.datetime.utcnow() - datetime.timedelta(hours=5)).date()
    turno = turno_actual(True)
    ig, fb = (objetivo(red,fecha,turno) for red in ("instagram","facebook"))
    if ig == fb or pilar(guion) != ig:
        return None
    for ruta in sorted(glob.glob(os.path.join(PEND_ES,"*.json"))):
        if pilar(ruta) != fb or verificar(ruta,True)[0]:
            continue
        with open(ruta,encoding="utf-8") as f:
            otro = json.load(f)
        if not any(otro.get(k) for k in ("fecha","turno","redes")):
            return ruta


def reel_es(_otra=True):
    """Reel en español para la Página de Facebook (uno por corrida), si config facebook.reels_es = true.
    Si el guion trae "redes" sin "facebook" (p. ej. el mercado de la mañana: solo Instagram),
    se publica solo en Instagram y se toma el siguiente guion para Facebook + Instagram."""
    conf = json.load(open(os.path.join(ROOT, "config.json"), encoding="utf-8")).get("facebook", {})
    if not conf.get("reels_es") or not facebook.creds_disponibles():
        return
    tok0, chat0 = os.environ.get("TELEGRAM_TOKEN", "").strip(), os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    guion = tomar(PEND_ES, True, tok0, chat0)
    if not guion:
        print("No hay guiones en español disponibles en este turno.")
        return
    cfg = json.load(open(guion, encoding="utf-8"))
    ig_activo = json.load(open(os.path.join(ROOT, "config.json"), encoding="utf-8")).get("instagram", {}).get("reels_es")
    pareja = pareja_meta(guion, cfg) if ig_activo else None
    if pareja:
        publicar_es(pareja, ["facebook"], solo_fb=True)
        publicar_es(guion, ["instagram"])
        return
    redes = cfg.get("redes", ["facebook", "instagram"])
    publicar_es(guion, redes)
    if "facebook" not in redes and _otra and not os.path.exists(guion):
        reel_es(_otra=False)


def publicar_es(guion, redes, solo_fb=False):
    cfg = json.load(open(guion,encoding="utf-8"))
    os.makedirs(OUT, exist_ok=True)
    video = os.path.join(OUT, "reel_es.mp4")
    print("Generando Reel en español:", os.path.basename(guion))
    try:
        render(guion, video, VOZ, "White Hole")
        texto = (cfg.get("titulo", "") + "\n\n" + cfg.get("descripcion", "") + "\n\n" +
                 cfg.get("hashtags", "") + "\n\nFuentes:\n" + "\n".join(cfg.get("fuentes", [])))
        if "facebook" in redes:
            import requests as _rq, time as _t
            for _i in range(3):      # la subida a veces se corta por timeout (pasó el 3 dic): reintentar
                try:
                    fid, est = facebook.publicar(video, texto, cfg.get("titulo"))
                    break
                except (_rq.exceptions.ConnectionError, _rq.exceptions.Timeout) as _e:
                    if _i == 2:
                        raise
                    print(f"⚠️ Facebook: falló la subida ({_e.__class__.__name__}), reintento {_i + 2}/3 en 30 s")
                    _t.sleep(30)
            print("✅ Reel en Facebook:", fid, est)
        else:
            print("Facebook: este guion va solo a", redes)
    except Exception as e:
        print("⚠️ No se pudo publicar el Reel en español:", str(e)[:300])
        return
    if "instagram" in redes and json.load(open(os.path.join(ROOT, "config.json"), encoding="utf-8")).get("instagram", {}).get("reels_es"):
        try:
            ig_txt = cfg.get("titulo", "") + "\n\n" + cfg.get("descripcion", "") + "\n\n" + cfg.get("hashtags", "")
            print("✅ Reel en Instagram:", instagram.reel_local(video, ig_txt))
        except Exception as e:
            print("⚠️ No se pudo publicar en Instagram:", type(e).__name__)
            if "facebook" not in redes:
                return
    tt = json.load(open(os.path.join(ROOT, "config.json"), encoding="utf-8")).get("tiktok", {})
    if not solo_fb and tt.get("subir") and tt.get("solo_es") and tiktok.creds_disponibles():
        try:      # a la bandeja de TikTok: David solo le da Publicar en la app
            cap_tt = (cfg.get("titulo", "") + " " + cfg.get("hashtags", "").replace("#reels", "#fyp #parati"))[:2200]
            pid, est = tiktok.subir(video, cap_tt, tt.get("privacidad", "PUBLIC_TO_EVERYONE"), "bandeja")
            print("✅ TikTok:", est)
        except Exception as e:
            print("⚠️ TikTok:", str(e)[:300])
    tok, chat = os.environ.get("TELEGRAM_TOKEN", "").strip(), os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not solo_fb and tok and chat and tt.get("solo_es"):
        try:
            cap = ("📲 Para TikTok (español)\n\n" + cfg.get("titulo", "") + "\n\n" +
                   cfg.get("hashtags", "").replace("#reels", "#fyp #parati") )[:1024]
            with open(video, "rb") as f:
                telegram("sendVideo", tok, data={"chat_id": chat, "caption": cap, "supports_streaming": "true"},
                         files={"video": ("tiktok_es.mp4", f, "video/mp4")})
            print("✅ Copia para TikTok enviada a Telegram")
        except Exception as e:
            print("⚠️ No se pudo enviar la copia para TikTok:", str(e)[:200])
    os.makedirs(PUB_ES, exist_ok=True)
    shutil.move(guion, os.path.join(PUB_ES, f"{datetime.date.today().isoformat()}_{os.path.basename(guion)}"))

if __name__ == "__main__":
    if "--prueba" in sys.argv:
        main()
    elif os.environ.get("SOLO_ES") == "1":      # turnos extra: el Reel en español (FB + IG)
        reel_es()
        if 16 <= turno_bogota()[0] < 18:      # + a las 16:15, un Short extra de cuerpo para YouTube (canal verificado)
            os.environ["EXTRA_EN"] = "1"
            try:
                main()
            except SystemExit:
                pass
    else:
        main()
        reel_es()
