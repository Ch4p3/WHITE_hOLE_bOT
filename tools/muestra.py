"""Muestra sin narración de las ocho variantes, con el motor local del canal."""
from pathlib import Path
import json
import sys
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
DIR = ROOT / "out/pilotos"
DIR.mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(ROOT / "engine"))
import make_short as motor
import monitos

ESCENAS = (("000q17c", 1), ("000q17c", 2), ("000q19a", 1), ("000q19a", 2),
           ("000q18c", 1), ("000q18c", 2), ("000q18c", 3), ("100o_", 3))


def variantes():
    for prefix, idx in ESCENAS:
        archivo = next((ROOT / "guiones").rglob("*" + prefix.rstrip("_") + "_*.json"))
        yield json.loads(archivo.read_bytes())["escenas"][idx]["visual"]


def frame(fondo, v, n, t):
    im = fondo.copy()
    d = ImageDraw.Draw(im)
    motor.VISUALS["monito"](im, d, t, {"words": [], "times": [], "dur": v["ritmo"]}, v)
    motor.text(d, (540, 176), "WHITE HOLE", 50, motor.WHITE)
    motor.text(d, (540, 1488), "PRUEBA DE MOVIMIENTO", 40, motor.ICE, "bold")
    motor.text(d, (540, 1580), f"{n:02}  /  08", 58, motor.WHITE)
    for i in range(8):
        x = 136 + 103*i
        d.rounded_rectangle((x, 1690, x+87, 1703), 6, fill=motor.WARM if i == n-1 else (58, 79, 111))
    return im


def main():
    fondo = motor.make_background()
    vs = list(variantes())
    assert {v["pose"] for v in vs} == set(monitos.VARIANTES)
    grid = Image.new("RGB", (4*368, 2*390), (41, 53, 77))
    for i, v in enumerate(vs):
        im = frame(fondo, v, i+1, v["ritmo"]/2)
        recorte = im.crop((0, 240, 1080, 1392)).resize((360, 384), Image.Resampling.LANCZOS)
        grid.paste(recorte, (4 + 368*(i%4), 3 + 390*(i//4)))
    grid.save(DIR/"movimientos.jpg", quality=95)
    if "--video" not in sys.argv:
        return
    import imageio_ffmpeg as ff
    ruta = str(DIR/"movimientos.mp4")
    fps = 20
    out = ff.write_frames(ruta, (540, 960), fps=fps, codec="libx264", macro_block_size=1,
                          output_params=["-movflags", "+faststart", "-threads", "2", "-crf", "17"], quality=None)
    out.send(None)
    total = 0
    try:
        for i, v in enumerate(vs):
            for j in range(round(fps*v["ritmo"])):
                im = frame(fondo, v, i+1, j/fps)
                out.send(im.resize((540, 960), Image.Resampling.LANCZOS).tobytes())
                total += 1
    finally:
        out.close()
    frames, sec = ff.count_frames_and_secs(ruta)
    assert frames == total and abs(sec - total/fps) < .1
    print(f"MP4 verificado · {frames} fotogramas · {sec} segundos")


if __name__ == "__main__":
    main()
