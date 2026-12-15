"""Experimento independiente del publicador. Imágenes del motor de White Hole, música sintetizada aquí."""
from functools import lru_cache
from pathlib import Path
import math
import subprocess
import sys
import tempfile
import wave
import imageio_ffmpeg as ff
import numpy as np
from PIL import Image, ImageDraw, ImageOps

from muestra import DIR, motor as M, monitos as m

FPS, DUR, START = 30, 18, 2
W, H = 1080, 1920
AZUL, ROSA, MARFIL, GRIS = (101, 191, 255), (255, 137, 177), (244, 248, 255), (175, 195, 223)
NARANJA, TINTA, VERDE = (255, 170, 85), (8, 14, 28), (133, 242, 195)
FONDO = M.make_background()


def texto(d, x, y, s, size, color=MARFIL, width=960, weight="black"):
    f = M.font(size, weight)
    if d.textlength(s, font=f) > width:
        f = M.font(int(size*width/d.textlength(s, font=f)), weight)
    d.text((x, y), s, font=f, fill=color, anchor="mm")


def pill(d, x, y, w, h, color):
    d.rounded_rectangle((x-w/2, y-h/2, x+w/2, y+h/2), radius=h/2, fill=color)


@lru_cache(maxsize=260)
def personaje(chica, fase, parpadea=False):
    # Desaceleración al llegar a cada extremo. Los dos vuelven a la misma altura.
    k = (1 - math.cos(math.pi*fase/90))/2
    p = m.pose("sentadilla", 0, {"fija": k})
    p["head"] = m._add(p["head"], (0, -20*k))
    p["hand"] = m._add(p["hand"], (0, 36*k))
    p["E"] = m._add(p["E"], (0, 18*k))
    m._set_personaje("monita" if chica else "monito")
    pen = m._Pen(540, 805, .83)
    pen.chica = chica
    m._draw_side(pen, p, "sentadilla", "esfuerzo" if k > .76 else "feliz", 0 if parpadea else .25+fase/30)
    fig = pen.im.crop(tuple(i*m.SS for i in (310, 188, 770, 813))).reduce(m.SS)
    return ImageOps.mirror(fig) if chica else fig


def dibujar(frame, es):
    im = FONDO.copy()
    d = ImageDraw.Draw(im)
    t = frame/FPS
    seg = max(0, t-START)
    fin = seg >= 12
    antes = t < START
    # Marca orbital
    d.ellipse((338, 112, 394, 168), fill=MARFIL)
    d.ellipse((347, 121, 385, 159), fill=TINTA)
    d.line((320, 153, 412, 127), fill=NARANJA, width=5)
    texto(d, 589, 141, "WHITE HOLE", 46)
    label = "3 SENTADILLAS CADA UNO" if es else "3 SQUATS EACH"
    if fin:
        label = "MISMAS REPETICIONES" if es else "SAME REP COUNT"
    texto(d, 540, 257, label, 49, NARANJA)
    if fin:
        texto(d, 540, 369, "6 s de diferencia" if es else "6 seconds apart", 106, VERDE, 910)
    else:
        texto(d, 540, 355, "¿Cuántos segundos" if es else "How many seconds", 92, MARFIL, 915)
        texto(d, 540, 449, "los separan?" if es else "apart?", 96)
    d.line((540, 585, 540, 1290), fill=(47, 61, 90), width=3)
    for i, (x, color) in enumerate(((300, AZUL), (780, ROSA))):
        bajada = 1+2*i
        ciclo = bajada+1
        lapso = min(seg, 3*ciclo)
        completadas = int(lapso/ciclo)
        listo = completadas == 3
        f = lapso % ciclo
        fase = f/bajada if f < bajada else (ciclo-f)
        decimas = math.floor(lapso*10+1e-6)/10
        tiempo = (f"{decimas:.1f}" if not listo else str(int(lapso))) + " s"
        if es:
            tiempo = tiempo.replace(".", ",")
        texto(d, x, 599, tiempo, 99, color, 385)
        for j in range(3):
            px = x-102+102*j
            pill(d, px, 694, 88, 16, color if j < completadas else (48, 63, 91))
            if completadas == j and f > 0:
                n = 88*f/ciclo
                pill(d, px-44+n/2, 694, max(2,n), 16, color)
        d.ellipse((x-167, 1250, x+167, 1279), fill=(6, 10, 24))
        d.line((x-185, 1268, x+185, 1268), fill=color, width=5)
        parpadea = fase < .04 and .8 <= (t+.3*i) % 3.6 < .9
        fig = personaje(bool(i), round(fase*90), parpadea)
        # El centro del apoyo permanece fijo durante toda la repetición.
        im.paste(fig, (x-230+(17 if i else -17), 659), fig)
        if fin:
            copete = f"3 × {ciclo} s"
        elif listo:
            copete = "LISTO" if es else "DONE"
        elif f < bajada:
            copete = ("BAJA" if es else "DOWN") + f" · {bajada} s"
        else:
            copete = "SUBE · 1 s" if es else "UP · 1 s"
        pill(d, x, 1350, 368, 84, color)
        texto(d, x, 1350, copete, 48, TINTA, 335)
    if fin:
        texto(d, 540, 1495, "Cada bajada suma 2 s." if es else "Each descent adds 2 s.", 60, MARFIL, 885)
        texto(d, 540, 1597, "3 × 2 s = 6 s", 73, VERDE)
    else:
        if antes:
            pregunta = "Elige antes de empezar" if es else "Make your guess"
            for i in range(4):
                pill(d, 450+60*i, 521, 40, 9, NARANJA if i <= int(2*t) else (48, 63, 91))
        elif seg < 6:
            pregunta = "Fíjate en la bajada" if es else "Watch the way down"
        else:
            pregunta = "Azul ya terminó" if es else "Blue is done"
        texto(d, 540, 1480, pregunta, 51, GRIS, 880, "bold")
        for j, num in enumerate((2, 4, 6)):
            x = 284+256*j
            pill(d, x, 1591, 219, 100, (36, 50, 80))
            texto(d, x, 1591, f"{num} s", 62)
    return im


def audio(path):
    # Pulso propio a 120 bpm, golpes coincidentes con el cronómetro y dos timbres de meta.
    sr = 44100
    salida = np.zeros((sr*DUR, 2), np.float64)
    rng = np.random.default_rng(21)

    def tono(inicio, largo, freq, vol, pan=0, tipo="nota"):
        a = round(inicio*sr)
        n = min(round(largo*sr), len(salida)-a)
        t = np.arange(n)/sr
        ang = 2*np.pi*freq*t
        if tipo == "bombo":
            y = np.sin(ang+12*(1-np.exp(-t*39)))
        elif tipo == "tic":
            y = rng.standard_normal(n)*.4
        else:
            y = np.sin(ang)+.16*np.sin(2*ang)+.06*np.sin(3*ang)
        env = (1-np.exp(-t*340))*np.exp(-5*t/largo)*np.minimum(1,(n/sr-t)*60)
        salida[a:a+n] += (y*vol*env)[:,None]*np.array([1-pan, 1+pan])

    for i in range(36):
        s = i/2
        raiz = (146.83, 116.54, 174.61, 130.81)[i//4 % 4]
        if i % 2 == 0:
            tono(s, .29, 53, .34, tipo="bombo")
            tono(s, .87, raiz/2, .24)
        tono(s+.25, .115, 0, .12, .23*(-1)**i, "tic")
        tono(s, .39, raiz*(2,3,4,3)[i%4], .076, .18*(-1)**i)
    for i in range(4):
        tono(i*.5, .21, 587, .15)
    for minuto in (2,4,6):
        tono(START+minuto, .38, 880, .17, -.4)
    for minuto in (4,8,12):
        tono(START+minuto, .42, 659.25, .19, .4)
    for s, pan in [(8,-.35), (14,.35)]:
        for k, f in enumerate((659.25, 880, 1174.66)):
            tono(s+.12*k, .55, f, .16, pan)
    salida[-sr:] *= np.linspace(1,0,sr)[:,None]
    y = np.tanh(1.8*salida)
    with wave.open(str(path), "wb") as w:
        w.setparams((2,2,sr,0,"NONE","NONE"))
        w.writeframes((y/np.max(np.abs(y))*28500).astype("<i2").tobytes())


def producir():
    with tempfile.TemporaryDirectory() as tmp:
        pista = Path(tmp)/"pulso.wav"
        audio(pista)
        for lang in ("es", "en"):
            archivo = DIR/f"piloto_{lang}.mp4"
            proc = subprocess.Popen([ff.get_ffmpeg_exe(), "-loglevel", "error", "-y", "-f", "rawvideo",
                "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-i", str(pista),
                "-c:v", "libx264", "-threads", "3", "-preset", "veryfast", "-crf", "17", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(archivo)], stdin=subprocess.PIPE)
            try:
                for i in range(FPS*DUR):
                    proc.stdin.write(dibujar(i, lang == "es").tobytes())
            finally:
                proc.stdin.close()
                code = proc.wait()
            assert code == 0
            assert ff.count_frames_and_secs(str(archivo)) == (FPS*DUR, DUR)
            dec = ff.read_frames(str(archivo))
            md = next(dec)
            assert md["size"] == (W,H) and md["audio_codec"] == "aac"
            dec.close()
            print(archivo.name, md["size"], md["audio_codec"], DUR, "s", flush=True)


if __name__ == "__main__":
    if "--video" in sys.argv:
        producir()
    else:
        im = Image.new("RGB", (1440,640))
        for i,s in enumerate((0, 3, 9.5, 15)):
            im.paste(dibujar(int(s*FPS), i != 2).resize((360,640), Image.Resampling.LANCZOS), (360*i,0))
        im.save(DIR/"piloto.jpg", quality=95)
