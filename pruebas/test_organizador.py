# -*- coding: utf-8 -*-
# Creado por Jorge Mario Gallego Cadavid con ayuda de Claude (Anthropic). Puede contener errores: verifique la información importante.
"""Pruebas automáticas de las partes delicadas: lectura de nombres, plantillas, análisis,
renombrado y deshacer. Se ejecutan con PROBAR.bat (o: python -m unittest discover -s pruebas)."""
import os
import shutil
import sys
import tempfile
import unittest

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(AQUI))
_TMP_DATA = tempfile.mkdtemp(prefix="om_datos_")
os.environ["APPDATA"] = _TMP_DATA          # no tocar la configuración real

import nucleo  # noqa: E402
import etiquetas  # noqa: E402
import organizador  # noqa: E402
from mutagen.easyid3 import EasyID3  # noqa: E402

OPTS = dict(online=False, overwrite=False, ren_files=True, ren_dirs=True, covers=False,
            replace_covers=False, save_folderjpg=False)
LOG = lambda m: None  # noqa: E731


def mp3_vacio(path, **tags):
    """Crea un MP3 mínimo válido (1 segundo de silencio) sin necesitar programas externos."""
    frame = b"\xff\xfb\x90\x00" + b"\x00" * 413          # MPEG-1 capa III, 128 kbps, 44,1 kHz
    with open(path, "wb") as fh:
        fh.write(frame * 40)
    if tags:
        t = EasyID3()
        for k, v in tags.items():
            t[k] = str(v)
        t.save(path)
    return path


class Nombres(unittest.TestCase):
    def test_parse_filename(self):
        self.assertEqual(nucleo.parse_filename("01 - Soda Stereo - Persiana Americana"),
                         ("Soda Stereo", None, 1, "Persiana Americana"))
        self.assertEqual(nucleo.parse_filename("Soda Stereo - 03 - Té para tres"),
                         ("Soda Stereo", None, 3, "Té para tres"))
        self.assertEqual(nucleo.parse_filename("2-05 Canción"), ("", 2, 5, "Canción"))
        self.assertEqual(nucleo.parse_filename("Shakira - Ojos Así"), ("Shakira", None, None, "Ojos Así"))

    def test_split_disc(self):
        self.assertEqual(nucleo.split_disc("Álbum (CD 2)"), ("Álbum", 2))
        self.assertEqual(nucleo.split_disc("CD1"), ("", 1))
        self.assertEqual(nucleo.split_disc("Álbum"), ("Álbum", None))

    def test_clean_name_y_reservados(self):
        self.assertEqual(nucleo.clean_name('AC/DC: "Back" <in> Black?'), "AC-DC - 'Back' (in) Black")
        self.assertEqual(nucleo.clean_name("CON"), "CON_")
        self.assertEqual(nucleo.safe_reserved("nul.mp3"), "nul_.mp3")
        self.assertEqual(nucleo.clean_name("Console"), "Console")

    def test_fit_name(self):
        carpeta = "C:\\" + "a" * 200
        corto = nucleo.fit_name(carpeta, "b" * 100, ".mp3")
        self.assertLessEqual(len(os.path.join(carpeta, corto + ".mp3")), nucleo.MAX_PATH)
        self.assertEqual(nucleo.fit_name("C:\\Música", "Canción", ".mp3"), "Canción")

    def test_similar(self):
        self.assertTrue(nucleo.similar("De Música Ligera", "De musica ligera (Remastered)"))
        self.assertFalse(nucleo.similar("De Música Ligera", "Persiana Americana"))


class Plantillas(unittest.TestCase):
    V = {"artist": "Soda Stereo", "title": "Signos", "track": "07", "year": "", "album": "Signos"}

    def test_campos_y_opcionales(self):
        self.assertEqual(nucleo.render("%artist% - [(%year%) - ]%album%", self.V), "Soda Stereo - Signos")
        v = dict(self.V, year="1986")
        self.assertEqual(nucleo.render("%artist% - [(%year%) - ]%album%", v), "Soda Stereo - (1986) - Signos")

    def test_funciones(self):
        self.assertEqual(nucleo.render("$num(%track%,3) $upper(%title%)", self.V), "007 SIGNOS")
        self.assertEqual(nucleo.render("$if(%year%,con año,sin año)", self.V), "sin año")
        self.assertEqual(nucleo.render("$replace(%artist%,Stereo,Estéreo)", self.V), "Soda Estéreo")


def leer(path):
    with open(path, "rb") as fh:
        return fh.read()


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="om_musica_")
        self.st = nucleo.load_settings()

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def carpeta(self, nombre):
        d = os.path.join(self.dir, nombre)
        os.makedirs(d)
        return d

    def plan(self, d, partial=False, files=None):
        files = files or [os.path.join(d, f) for f in os.listdir(d)]
        return organizador.analyze_folder(d, files, OPTS, self.st, LOG, partial)


class Analisis(Base):
    def test_canciones_sueltas_no_son_album(self):
        d = self.carpeta("Descargas")
        mp3_vacio(os.path.join(d, "Shakira - Ojos Así.mp3"))
        mp3_vacio(os.path.join(d, "Juanes - La Camisa Negra.mp3"))
        p = self.plan(d)
        self.assertTrue(p.mixed)
        self.assertEqual(p.new_folder_name, "Descargas")

    def test_album_normal(self):
        d = self.carpeta("soda")
        mp3_vacio(os.path.join(d, "a.mp3"), artist="Soda Stereo", album="Signos", title="Persiana Americana",
                  tracknumber="1", date="1986")
        mp3_vacio(os.path.join(d, "b.mp3"), artist="Soda Stereo", album="Signos", title="Signos",
                  tracknumber="2", date="1986")
        p = self.plan(d)
        self.assertFalse(p.mixed)
        self.assertEqual(p.new_folder_name, "Soda Stereo - (1986) - Signos")
        self.assertEqual(sorted(t.new_name for t in p.tracks),
                         ["Soda Stereo - 01 - Persiana Americana.mp3", "Soda Stereo - 02 - Signos.mp3"])

    def test_algunas_canciones_no_renombra_carpeta(self):
        d = self.carpeta("soda")
        a = mp3_vacio(os.path.join(d, "a.mp3"), artist="Soda Stereo", album="Signos", title="Uno", tracknumber="1")
        mp3_vacio(os.path.join(d, "b.mp3"), artist="Soda Stereo", album="Signos", title="Dos", tracknumber="2")
        [(folder, files, partial)] = organizador.scan([a])
        self.assertTrue(partial)
        p = self.plan(folder, partial, files)
        self.assertEqual(p.new_folder_name, "soda")

    def test_disco_equivocado_no_se_usa(self):
        d = self.carpeta("soda")
        mp3_vacio(os.path.join(d, "a.mp3"), artist="Soda Stereo", album="Signos", title="Persiana Americana",
                  tracknumber="1")
        mp3_vacio(os.path.join(d, "b.mp3"), artist="Soda Stereo", album="Signos", title="Signos", tracknumber="2")
        p = self.plan(d)
        falso = {"source": "MusicBrainz", "id": "x", "rgid": "y", "artist": "Otro", "artist_ids": [], "va": False,
                 "album": "Otro disco", "year": "1999", "originaldate": "1999", "genre": "Polka", "has_front": True,
                 "ndiscs": 1, "disc_totals": {1: 2}, "order": [],
                 "tracks": {(1, 1): {"title": "Nada que ver", "artist": "Otro", "artist_ids": [], "disc": 1,
                                     "track": 1, "recording_id": "", "track_id": ""},
                            (1, 2): {"title": "Tampoco", "artist": "Otro", "artist_ids": [], "disc": 1,
                                     "track": 2, "recording_id": "", "track_id": ""}}}
        organizador.set_release(p, falso, OPTS, self.st)
        organizador.finalize(p, OPTS, self.st)
        self.assertIsNone(p.mb)
        self.assertNotEqual(p.year, "1999")
        self.assertEqual(p.cover_kind, "")


class AplicarYDeshacer(Base):
    def aplicar(self, p):
        acciones = []
        organizador.apply_album(p, OPTS, self.st, acciones, LOG)
        return acciones

    def test_aplicar_y_deshacer(self):
        d = self.carpeta("soda")
        mp3_vacio(os.path.join(d, "01.mp3"), artist="Soda Stereo", album="Signos", title="Persiana Americana",
                  tracknumber="1", date="1986")
        p = self.plan(d)
        acciones = self.aplicar(p)
        nueva = os.path.join(self.dir, "Soda Stereo - (1986) - Signos")
        self.assertTrue(os.path.isdir(nueva))
        self.assertEqual(os.listdir(nueva), ["Soda Stereo - 01 - Persiana Americana.mp3"])
        ok, bad = organizador.undo_actions(acciones, self.st, LOG)
        self.assertEqual(bad, 0)
        self.assertEqual(os.listdir(d), ["01.mp3"])

    def test_intercambio_sin_sufijo_2(self):
        d = self.carpeta("x")
        mp3_vacio(os.path.join(d, "A - 01 - Dos.mp3"), artist="A", album="X", title="Uno", tracknumber="1")
        mp3_vacio(os.path.join(d, "A - 01 - Uno.mp3"), artist="A", album="X", title="Dos", tracknumber="1")
        p = self.plan(d)
        opts = dict(OPTS, ren_dirs=False)
        acciones = []
        organizador.apply_album(p, opts, self.st, acciones, LOG)
        self.assertEqual(sorted(os.listdir(d)), ["A - 01 - Dos.mp3", "A - 01 - Uno.mp3"])
        self.assertEqual(EasyID3(os.path.join(d, "A - 01 - Uno.mp3"))["title"], ["Uno"])
        organizador.undo_actions(acciones, self.st, LOG)
        self.assertEqual(EasyID3(os.path.join(d, "A - 01 - Uno.mp3"))["title"], ["Dos"])

    def test_quitar_etiquetas_se_puede_deshacer(self):
        d = self.carpeta("soda")
        f = mp3_vacio(os.path.join(d, "01.mp3"), artist="Soda Stereo", album="Signos", title="Uno",
                      tracknumber="1", lyricist="Cerati")
        original = leer(f)
        p = self.plan(d)
        p.tracks[0].strip = True
        organizador.finalize(p, dict(OPTS, ren_files=False, ren_dirs=False), self.st)
        acciones = []
        organizador.apply_album(p, dict(OPTS, ren_files=False, ren_dirs=False), self.st, acciones, LOG)
        self.assertNotIn("lyricist", EasyID3(f))
        organizador.undo_actions(acciones, self.st, LOG)
        self.assertEqual(leer(f), original)

    def test_campo_libre_en_mp3(self):
        d = self.carpeta("x")
        f = mp3_vacio(os.path.join(d, "01.mp3"), title="Uno")
        fallidos = []
        etiquetas.write_tags(f, {"tono": "Do mayor", "campo raro!": "x"}, self.st, failed=fallidos)
        self.assertEqual(fallidos, ["campo raro!"])


if __name__ == "__main__":
    unittest.main()
