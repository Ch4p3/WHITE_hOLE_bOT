"""Pruebas locales de White Hole. No se consultan redes ni se publican videos."""
from contextlib import chdir, redirect_stdout
import datetime as dt
import io
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import ModuleType
import unittest
from unittest.mock import patch, Mock

import requests
import yaml

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path[:0] = [str(ROOT / "engine"), str(ROOT / "scripts")]
sys.modules.update({n: ModuleType(n) for n in ("instagram", "tiktok")})
import daily
import stats
import corte48
import youtube
import monitos
from make_short import VISUALS


def guion(**extra):
    return dict({"titulo": "Test", "fuentes": ["fuente"],
                 "escenas": [{"texto": "Example", "visual": {"tipo": "monito", "pose": "plancha"}}]}, **extra)


class Reloj(dt.datetime):
    @classmethod
    def utcnow(cls):
        return cls.hora


class Local(unittest.TestCase):
    def setUp(self):
        self.tmp = self.enterContext(TemporaryDirectory())
        self.enterContext(chdir(self.tmp))
        self.enterContext(patch.dict(os.environ, {"EXTRA_EN": "", "SOLO_ES": ""}))
        self.enterContext(patch.object(requests.Session, "request", side_effect=AssertionError("Red bloqueada")))
        self.enterContext(patch.object(daily.datetime, "datetime", Reloj))
        Reloj.hora = Reloj(2026, 12, 15, 18, 15)
        self.enterContext(patch.object(stats, "OUT", dict(generado="2026-12-15 18:15 UTC", facebook=[],
                                                          instagram=[], youtube=[], errores=[])))

    def guardar(self, nombre, d):
        p = Path(nombre)
        p.parent.mkdir(exist_ok=True, parents=True)
        p.write_text(json.dumps(d), encoding="utf-8")
        return str(p)

    def test_cola(self):
        turnos = set()
        rutas = sorted(f for carpeta in (daily.PEND, daily.PEND_ES) for f in Path(carpeta).glob("*.json"))
        self.assertTrue(rutas)
        for f in rutas:
            es = "es" in f.parts
            with self.subTest(guion=f.name):
                self.assertEqual(daily.verificar(f, es), ([], []))
                g = json.loads(f.read_bytes())
                if g.get("turno"):
                    clave = (es, g["fecha"], g["turno"])
                    self.assertNotIn(clave, turnos)
                    turnos.add(clave)
                for e in g["escenas"]:
                    v = e["visual"]
                    self.assertIn(v["tipo"], VISUALS)
                    if v["tipo"] == "monito":
                        p = monitos.pose(v.get("pose", "parado"), .8, v)
                        anclas = monitos.anchors(p)
                        for parte in v.get("brillo", []) + [x["parte"] for x in v.get("etiquetas", [])]:
                            self.assertIn(parte, anclas)


    def test_calendario_completo(self):
        for es, carpeta in [(True, daily.PEND_ES), (False, daily.PEND)]:
            cola = sorted(Path(carpeta).glob("*.json"))
            agenda = {f: json.loads(f.read_bytes()) for f in cola}
            reservas = sorted((g["fecha"],g["turno"],f) for f,g in agenda.items() if g.get("fecha") and g.get("turno"))
            for fecha, turno, esperado in reservas:
                Reloj.hora = Reloj.fromisoformat(fecha+"T"+turno) + dt.timedelta(hours=5)
                os.environ["EXTRA_EN"] = "1" if turno=="16:15" and not es else ""
                self.assertEqual(daily.elegir(cola, es), esperado)
                cola.remove(esperado)

    def test_cortes(self):
        post = dict(id="1", fecha="2026-12-12T10:00:00-05:00", metricas=dict(views=0,saved=2,shares=3))
        datos = dict(generado="2026-12-14 03:00 UTC",instagram=[post],
                     youtube=[dict(post,estado="private",vistas=70)],
                     facebook=[dict(post,metricas={"total_video_views":10,"post_video_followers":0})])
        c = corte48.medir(datos,{})
        self.assertEqual(set(c),{"ig:1","fb:1"})
        self.assertEqual((c["ig:1"]["v"],c["ig:1"]["a"],c["fb:1"]["a"]),(0,5,0))
        for hora,vistas in ((14,78),(17,89),(19,101)):
            post["metricas"]["views"] = vistas
            datos["generado"] = f"2026-12-14 {hora}:00 UTC"
            c = corte48.medir(datos,c)
        self.assertEqual(c["ig:1"]["v"],78)
        datos["generado"]="2026-12-15 15:00 UTC"
        self.assertEqual(corte48.medir(datos,{}),{})

    def test_apoyos(self):
        lenta = {"ritmo":4,"bajada":3}
        self.assertEqual(monitos.pose("sentadilla",3,lenta)["baja"],1)
        self.assertAlmostEqual(monitos.pose("sentadilla",3.5,lenta)["baja"],.5)
        inicio,fin=[monitos.pose("flexion_pared",t,{"ritmo":2.8}) for t in (0,1.4)]
        self.assertEqual(inicio["hand"],fin["hand"])
        self.assertEqual(inicio["foot"],fin["foot"])
        self.assertLess(inicio["head"][0],fin["head"][0])
        self.assertLess(fin["head"][0]+90,145)
        self.assertEqual(monitos.pose("plancha_rodillas",1,{})["knee"][1],-32)

    def test_eleccion(self):
        def crear(n, fecha, turno=None):
            return self.guardar(n, guion(fecha=fecha, turno=turno))
        ayer = crear("a.json", "2026-12-14", "13:15")
        hoy = crear("b.json", "2026-12-15", "13:15")
        primero = crear("c.json", "2026-12-13", "13:15")
        extra = crear("d.json", "2026-12-15", "16:15")
        futuro = crear("e.json", "2026-12-16")
        self.assertEqual(daily.elegir([ayer, hoy, primero], False), hoy)
        self.assertEqual(daily.elegir([ayer, primero], False), primero)
        self.assertIsNone(daily.elegir([extra, futuro], False))
        os.environ["EXTRA_EN"] = "1"
        self.assertEqual(daily.elegir([hoy, extra], False), extra)
        self.assertEqual(daily.turno_actual(True), "13:15")

    def test_bloqueos(self):
        for cambio in ({"fecha": 1220}, {"fecha": "2026-02-29"}, {"turno": "10:15"}, {"fuentes": []},
                       {"titulo": "x"*101}, {"titulo": "10%"}, {"escenas": []},
                       {"titulo": "Abs without crunches", "escenas": [
                           {"texto": "Move", "visual": {"tipo": "monito", "pose": "abdominal"}}]}):
            self.assertTrue(daily.verificar(self.guardar("test.json", guion(**cambio)), False)[0], cambio)

    def test_prueba_no_mueve_ni_envia(self):
        malo = self.guardar("pendientes/a.json", guion(fuentes=[]))
        bueno = self.guardar("pendientes/b.json", guion())
        self.guardar("config.json", {k: {"subir": True} for k in ("facebook", "youtube", "tiktok")})
        with (patch.multiple(daily, PEND="pendientes", ROOT=self.tmp, OUT="out"),
              patch.object(sys, "argv", ["daily.py", "--prueba"]),
              patch.object(daily, "telegram") as msg, patch.object(daily, "render") as render,
              patch.object(daily.youtube, "creds_disponibles") as creds, redirect_stdout(io.StringIO())):
            daily.main()
        msg.assert_not_called()
        creds.assert_not_called()
        self.assertEqual(render.call_args.args[0], bueno)
        self.assertTrue(Path(malo).is_file() and Path(bueno).is_file())
        self.assertFalse(Path("revisar").exists())

    def test_variantes(self):
        for k in monitos.VARIANTES:
            p = {"ritmo": 3}
            base = monitos.pose(k, 0, p)
            cambio = monitos.pose(k, 1.5, p)
            llaves = ("S", "hip", "head", "knee", "knee2", "foot", "foot2", "hand", "hand2")
            self.assertEqual(all(base[x] == cambio[x] for x in llaves), k == "plancha_lateral")
            for i in range(31):
                pose = monitos.pose(k, i/10, p)
                for x in llaves:
                    a, b = pose[x]
                    self.assertTrue(-410 <= a <= 410 and -660 < b < 0, (k, x, a, b))
                self.assertTrue(any(pose[x] == base[x] for x in ("foot", "foot2")))

    def test_privacidad(self):
        datos = [{"data": [{"id": "f", "title": "Reel"}]}, {"error": "dato_sensible"},
                 {"comments": {"summary": {"total_count": 9}, "data": [{"message": "dato_sensible"}]}},
                 {"data": []}, {"followers_count": 4},
                 {"instagram_business_account": {"id": "i", "username": "canal"}},
                 {"data": [{"id": "r", "caption": "Post", "comments_count": 8}]},
                 {"data": [{"name": "views", "values": [{"value": 14}]}]}]
        yt = [{"items": [{"contentDetails": {"relatedPlaylists": {"uploads": "u"}}}]},
              {"items": [{"contentDetails": {"videoId": str(i)}} for i in range(3)]},
              {"items": [{"status": {"privacyStatus": s, "publishAt": "dato_sensible"}, "id": str(i),
                          "snippet": {"title": s, "publishedAt": "2026"}, "contentDetails": {"duration": "PT23S"}}
                         for i, s in enumerate(("public", "private", "unlisted"))]}]
        respuestas = [Mock(**{"json.return_value": x}) for x in yt]
        with (patch.object(stats, "_ids", return_value=("page", "dato_sensible")),
              patch.object(stats, "g", side_effect=datos) as graph,
              patch.object(youtube, "access_token", return_value="dato_sensible"),
              patch.object(requests, "get", side_effect=respuestas), redirect_stdout(io.StringIO())):
            stats.main()
        for call in graph.call_args_list:
            self.assertNotIn("/comments", call.args[0])
        txt = Path("out/stats.json").read_text(encoding="utf-8")
        self.assertNotIn("dato_sensible", txt)
        d = json.loads(txt)
        self.assertEqual(d["facebook"][0]["comentarios"], 9)
        self.assertEqual(d["instagram"][0]["comentarios"], 8)
        self.assertEqual([v["titulo"] for v in d["youtube"]], ["public"])
        self.assertIsNone(d["youtube"][0]["vistas"])

    def test_sin_datos(self):
        self.guardar("out/stats.json", {"anterior": True})
        with (patch.object(stats, "_ids", side_effect=RuntimeError("dato_sensible")),
              patch.object(youtube, "access_token", side_effect=RuntimeError("dato_sensible")),
              self.assertRaises(SystemExit)):
            stats.main()
        self.assertNotIn("dato_sensible", str(stats.OUT))
        self.assertEqual(json.loads(Path("out/stats.json").read_bytes()), {"anterior": True})

    def test_historial(self):
        wf = ROOT / ".github/workflows"
        self.assertIn("jobs", yaml.safe_load((wf/"short_diario.yml").read_bytes()))
        run = yaml.safe_load((wf/"stats.yml").read_bytes())["jobs"]["stats"]["steps"][-1]["run"]
        programa = run.split("<<'PY'\n")[1].split("\nPY")[0]
        d = stats.OUT
        d.update(facebook=[{"metricas": {"blue_reels_play_count": 9}},
                           {"metricas": {"total_video_views": 7}},
                           {"metricas": {"fb_reels_total_plays": 0, "total_video_views": 5}}],
                 instagram=[{"metricas": {"views": 0}}], youtube_canal={"subscriberCount": "0"})
        for errores in ([], ["fb_videos"]):
            d["errores"] = errores
            self.guardar("stats/ultimo.json", d)
            exec(compile(programa, "stats.yml", "exec"), {})
            h = json.loads(Path("stats/historial.json").read_bytes())[-1]
            self.assertEqual(h["fb_vistas"], None if errores else 16)
            self.assertIsNone(h["yt_vistas"])
            self.assertIsNone(h["fb_likes"])
            self.assertEqual((h["yt_subs"], h["ig_vistas"]), (0, 0))

    def test_distribucion(self):
        from collections import Counter
        for red,conteos in [("youtube",[10,5,4,1]),("instagram",[11,5,3,1]),("facebook",[7,5,4,4])]:
            turnos=["07:15","13:15","16:15","19:15"]
            if red!="youtube": turnos.insert(1,"10:15")
            total=Counter(daily.objetivo(red,dt.date(2026,12,16)+dt.timedelta(days=i),t)
                          for i in range(20//len(turnos)) for t in turnos)
            self.assertEqual([total[k] for k in ("cuerpo","dinero","tech","historia")],conteos)

    def test_pareja(self):
        Reloj.hora = Reloj(2026,12,16,21,15)
        with patch.object(daily,"PEND_ES","cola"):
            cfg=guion(pilar="cuerpo",idioma="es")
            ig=self.guardar("cola/ig.json",cfg)
            self.guardar("cola/reservado.json",guion(pilar="tech",idioma="es",fecha="2026-12-22"))
            self.assertIsNone(daily.pareja_meta(ig,cfg))
            fb=self.guardar("cola/tec.json",guion(pilar="tech",idioma="es"))
            self.assertEqual(daily.pareja_meta(ig,cfg),fb)
            self.assertIsNone(daily.pareja_meta(ig,dict(cfg,redes=["instagram"])))
            self.assertIsNone(daily.pareja_meta(ig,dict(cfg,turno="16:15")))

    def test_panel(self):
        subprocess.run(["node", str(HERE/"prueba_panel.js")], check=True)


if __name__ == "__main__":
    unittest.main(verbosity=2, warnings="ignore")
