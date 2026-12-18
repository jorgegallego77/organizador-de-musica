# -*- coding: utf-8 -*-
# Creado por Jorge Mario Gallego Cadavid con ayuda de Claude (Anthropic). Puede contener errores: verifique la información importante.
"""Configuración, utilidades de texto, plantillas y lectura de nombres."""
import difflib
import json
import os
import re
import sys
import unicodedata
from collections import Counter
AUDIO_EXT = {".mp3", ".flac", ".m4a", ".ogg", ".opus"}
IMG_EXT = {".jpg", ".jpeg", ".png"}
COVER_NAMES = ("cover", "folder", "front", "caratula", "carátula", "portada", "albumart", "album")
NOT_COVER = ("back", "cd", "disc", "disco", "inlay", "tray", "booklet", "contra", "trasera", "inside")
VA_MBID = "89ad4ac3-39f7-470e-963a-56509c546377"
VA_NORMS = {"variousartists", "variousartist", "variosartistas", "various", "va", "varios", "vvaa",
            "variosinterpretes", "artistasvarios", "interpretesvarios", "variosautores"}

# Campos que se leen de los archivos
TAG_FIELDS = ["title", "artist", "album", "albumartist", "date", "tracknumber", "discnumber", "genre",
              "composer", "comment", "compilation", "originaldate",
              "musicbrainz_albumid", "musicbrainz_releasegroupid", "musicbrainz_albumartistid",
              "musicbrainz_artistid", "musicbrainz_trackid", "musicbrainz_releasetrackid"]

# --------------------------------------------------------------------------
# Configuración
# --------------------------------------------------------------------------
DEFAULTS = {
    # plantillas (Mp3tag): %campo% y [bloques opcionales]
    "tpl_file": "%artist% - %track% - %title%",
    "tpl_file_va": "%track% - %artist% - %title%",
    "tpl_folder": "%albumartist% - [(%year%) - ]%album%[ (CD %cd%)]",
    "track_digits": 2,
    "disc_in_track": True,      # 1-01 cuando hay varios CD en la misma carpeta
    "va_name": "Varios Artistas",
    # etiquetas
    "id3_version": 3,
    "remove_id3v1": False,
    "write_mbids": True,
    "write_genre": True,
    "original_year": True,
    "va_compilation": True,
    # MusicBrainz
    "mb_country": "",
    "mb_format": "",
    # carátulas
    "cover_size": "500",
    "cover_max_px": 0,
    "cover_file": "folder.jpg",
    # otros
    "make_m3u": False,
    "last_pattern": "%track% - %artist% - %title%",
    "last_name_tpl": "%artist% - %track% - %title%",
    "last_tag_tpl": "%title%",
    # fuentes
    "gnudb_email": "",
    "gnudb_auto": True,
    "mb_contact": True,       # enviar el correo a MusicBrainz como contacto (lo piden en sus normas)
    # vista de lista
    "flat_columns": "",
    # apariencia
    "theme": "light",
    "geometry": "",
    # opciones de la ventana principal
    "online": True, "overwrite": False, "ren_files": True, "ren_dirs": True,
    "covers": True, "replace_covers": False, "save_folderjpg": True,
}


def data_dir():
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    d = os.path.join(base, "OrganizadorMusica")
    os.makedirs(d, exist_ok=True)
    return d


def load_settings():
    s = dict(DEFAULTS)
    try:
        with open(os.path.join(data_dir(), "configuracion.json"), encoding="utf-8") as fh:
            saved = json.load(fh)
        s.update({k: v for k, v in saved.items() if k in DEFAULTS})
    except Exception:
        pass
    return s


def save_settings(s):
    try:
        with open(os.path.join(data_dir(), "configuracion.json"), "w", encoding="utf-8") as fh:
            json.dump(s, fh, ensure_ascii=False, indent=1)
    except OSError:
        pass


def resource(name):
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, name)


# --------------------------------------------------------------------------
# Utilidades de texto
# --------------------------------------------------------------------------
def norm(s):
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]", "", s.lower())


def is_va(name):
    return norm(name) in VA_NORMS


def generic_title(s):
    n = norm(s)
    return not n or bool(re.fullmatch(r"(track|pista|audio|untitled|sintitulo|cancion|song)?\d*", n))


def similar(a, b):
    """¿Son el mismo título? Ignora mayúsculas, signos y lo que va entre paréntesis."""
    strip = lambda s: re.sub(r"[\(\[][^\)\]]*[\)\]]", "", s or "")
    return _similar(a, b) or _similar(strip(a), strip(b))


def _similar(a, b):
    na, nb = norm(a), norm(b)
    if not na or not nb:
        return False
    short, long_ = sorted((na, nb), key=len)
    if short in long_ and len(short) / len(long_) >= 0.6:
        return True
    return difflib.SequenceMatcher(None, na, nb).ratio() >= 0.75


def clean_name(s, maxlen=120):
    """Convierte un texto en un nombre de archivo válido para Windows."""
    s = str(s or "")
    s = s.replace("/", "-").replace("\\", "-").replace("|", "-")
    s = s.replace(":", " -").replace('"', "'").replace("*", "")
    s = s.replace("?", "").replace("<", "(").replace(">", ")")
    s = re.sub(r"[\x00-\x1f]", "", s)
    s = re.sub(r"\s+", " ", s).strip().rstrip(". ").strip()
    if len(s) > maxlen:
        s = s[:maxlen].rstrip(". ").strip()
    return safe_reserved(s)


WIN_RESERVED = {"con", "prn", "aux", "nul"} | {"com%d" % i for i in range(1, 10)} | {"lpt%d" % i for i in range(1, 10)}


def safe_reserved(name):
    """Windows no permite nombres como CON, NUL, AUX o COM1 (tampoco «CON.mp3»)."""
    stem = name.split(".", 1)[0].strip().lower()
    if stem in WIN_RESERVED:
        i = len(name.split(".", 1)[0])
        return name[:i] + "_" + name[i:]
    return name


MAX_PATH = 250   # Windows: 260 caracteres en total; se deja un margen


def fit_name(folder, name, ext="", limit=MAX_PATH, minlen=20):
    """Acorta «name» para que carpeta + nombre + extensión no pasen del límite de Windows."""
    room = limit - len(os.path.join(folder, "")) - len(ext)
    if len(name) <= room:
        return name
    cut = max(minlen, room)
    return safe_reserved(name[:cut].rstrip(". -").strip() or name[:minlen])


def first(tags, key):
    if tags is None:
        return ""
    try:
        v = tags.get(key)
    except Exception:
        return ""
    if not v:
        return ""
    if isinstance(v, list):
        v = v[0] if v else ""
    return str(v).strip()


def parse_num(s):
    m = re.match(r"\s*(\d+)", str(s or ""))
    return int(m.group(1)) if m else None


def year_of(s):
    m = re.search(r"(?<!\d)(1[89]\d{2}|20\d{2})(?!\d)", str(s or ""))
    return m.group(1) if m else ""


def image_mime(data):
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    return "image/jpeg"


def most_common(values, min_share=0.0):
    vals = [v for v in values if v]
    if not vals:
        return "", 0.0
    groups = {}
    for v in vals:
        groups.setdefault(norm(v) or v, []).append(v)
    key, items = max(groups.items(), key=lambda kv: len(kv[1]))
    share = len(items) / len(vals)
    if share < min_share:
        return "", share
    return Counter(items).most_common(1)[0][0], share


SMALL_WORDS = {"a", "an", "and", "the", "of", "in", "on", "at", "to", "for", "or", "y", "e", "o", "u", "de",
               "del", "la", "las", "el", "los", "en", "con", "por", "para", "un", "una", "al"}


def change_case(s, mode):
    if not s:
        return s
    if mode == "upper":
        return s.upper()
    if mode == "lower":
        return s.lower()
    if mode == "sentence":
        s = s.lower()
        return s[:1].upper() + s[1:]
    words = re.split(r"(\s+)", s.lower())
    out, firstw = [], True
    for w in words:
        if w.strip() and not (not firstw and w in SMALL_WORDS and mode == "title_smart"):
            w = re.sub(r"^([^\w]*)(\w)", lambda m: m.group(1) + m.group(2).upper(), w, count=1)
        if w.strip():
            firstw = False
        out.append(w)
    return "".join(out)


# --------------------------------------------------------------------------
# Plantillas (estilo Mp3tag)
# --------------------------------------------------------------------------
VAR_RE = re.compile(r"%(\w+)%")
OPT_RE = re.compile(r"\[([^\[\]]*)\]")
TEMPLATE_VARS = [
    ("%artist%", "artista de la canción"), ("%albumartist%", "artista del álbum"),
    ("%album%", "álbum"), ("%title%", "título"), ("%track%", "número de pista (01)"),
    ("%disc%", "número de CD"), ("%discs%", "total de CD"), ("%cd%", "CD (solo si la carpeta es un CD de varios)"),
    ("%year%", "año"), ("%genre%", "género"), ("%composer%", "compositor"), ("%tracks%", "total de pistas"),
]


TEMPLATE_FUNCS = ("$if(c,sí,no) $if2(a,b) $ifgreater(a,b,sí,no) $eql(a,b) $neql(a,b) $and(a,b) $or(a,b) "
                  "$not(a) $left(x,n) $right(x,n) $mid(x,inicio,n) $cutleft(x,n) $cutright(x,n) $upper(x) "
                  "$lower(x) $caps(x) $caps2(x) $firstup(x) $replace(x,buscar,cambiar) $regexp(x,patrón,cambio) "
                  "$num(x,cifras) $trim(x) $len(x)   'texto literal'")


class _Template:
    """Intérprete de plantillas al estilo Mp3tag: %campo%, [opcional], $función(...), 'literal'."""
    FUNC_RE = re.compile(r"\$(\w+)\(")

    def __init__(self, vals, for_filename):
        self.vals, self.fn = vals, for_filename

    def run(self, s):
        self.s, self.i = s or "", 0
        return self.seq("")[0]

    def seq(self, stop):
        out, used, empty = [], False, False
        s = self.s
        while self.i < len(s):
            c = s[self.i]
            if c in stop:
                break
            if c == "%":
                j = s.find("%", self.i + 1)
                name = s[self.i + 1:j] if j > 0 else ""
                if re.fullmatch(r"\w+", name or "-"):
                    v = str(self.vals.get(name.lower(), "") or "")
                    if self.fn:
                        v = clean_name(v, 120)
                    used, empty = True, empty or not v.strip()
                    out.append(v)
                    self.i = j + 1
                    continue
            elif c == "$":
                m = self.FUNC_RE.match(s, self.i)
                if m:
                    self.i = m.end()
                    args = []
                    while True:
                        a = self.seq(",)")[0]
                        args.append(a)
                        if self.i >= len(s):
                            break
                        ch = s[self.i]
                        self.i += 1
                        if ch == ")":
                            break
                    v = self.call(m.group(1).lower(), args)
                    used, empty = True, empty or not v.strip()
                    out.append(v)
                    continue
            elif c == "[":
                self.i += 1
                inner, u, e = self.seq("]")
                self.i += 1
                out.append("" if (u and e) else inner)
                continue
            elif c == "'":
                j = s.find("'", self.i + 1)
                if j > self.i + 1:
                    out.append(s[self.i + 1:j])
                    self.i = j + 1
                    continue
            out.append(c)
            self.i += 1
        return "".join(out), used, empty

    @staticmethod
    def call(f, a):
        g = lambda k: a[k] if len(a) > k else ""

        def n(x):
            m = re.match(r"\s*(-?\d+)", x or "")
            return int(m.group(1)) if m else 0
        try:
            if f == "if":
                return g(1) if g(0).strip() else g(2)
            if f == "if2":
                return g(0) if g(0).strip() else g(1)
            if f == "ifgreater":
                return g(2) if n(g(0)) > n(g(1)) else g(3)
            if f == "eql":
                return "1" if g(0) == g(1) else ""
            if f == "neql":
                return "1" if g(0) != g(1) else ""
            if f == "and":
                return "1" if all(x.strip() for x in a) else ""
            if f == "or":
                return "1" if any(x.strip() for x in a) else ""
            if f == "not":
                return "" if g(0).strip() else "1"
            if f == "left":
                return g(0)[:max(0, n(g(1)))]
            if f == "right":
                k = max(0, n(g(1)))
                return g(0)[-k:] if k else ""
            if f == "mid":
                st = max(1, n(g(1))) - 1
                return g(0)[st:st + max(0, n(g(2)))] if len(a) > 2 else g(0)[st:]
            if f == "cutleft":
                return g(0)[max(0, n(g(1))):]
            if f == "cutright":
                k = max(0, n(g(1)))
                return g(0)[:-k] if k else g(0)
            if f == "upper":
                return g(0).upper()
            if f == "lower":
                return g(0).lower()
            if f == "caps":
                return change_case(g(0), "title")
            if f == "caps2":
                return change_case(g(0), "title_smart")
            if f == "firstup":
                return change_case(g(0), "sentence")
            if f == "replace":
                x = g(0)
                for k in range(1, len(a) - 1, 2):
                    x = x.replace(a[k], a[k + 1])
                return x
            if f == "regexp":
                return re.sub(g(1), g(2), g(0))
            if f == "num":
                return str(n(g(0))).zfill(max(1, n(g(1)))) if re.search(r"\d", g(0)) else g(0)
            if f == "trim":
                return g(0).strip()
            if f == "len":
                return str(len(g(0)))
        except Exception:
            return ""
        return ""


def render(tpl, vals, maxlen=180, filename=True):
    s = _Template(vals, filename).run(tpl or "")
    if not filename:
        return s.strip()
    s = clean_name(s, maxlen)
    # ordenar separadores que quedan vacíos (" -  - ", al principio o al final)
    for _ in range(3):
        s = re.sub(r"\s-\s+-\s", " - ", s)
    s = re.sub(r"^[\s\-]+|[\s\-]+$", "", s)
    s = re.sub(r"\(\s*\)|\[\s*\]", "", s)
    return re.sub(r"\s+", " ", s).strip()


def pattern_regex(pattern):
    """'%track% - %artist% - %title%' -> regex con grupos con nombre."""
    parts, last, used = [], 0, set()
    for m in VAR_RE.finditer(pattern):
        parts.append(re.escape(pattern[last:m.start()]))
        name = m.group(1).lower()
        if name in used:
            parts.append(r".+?")
        elif name in ("track", "disc", "year"):
            parts.append(r"(?P<%s>\d+)" % name)
        else:
            parts.append(r"(?P<%s>.+?)" % name)
        used.add(name)
        last = m.end()
    parts.append(re.escape(pattern[last:]))
    return re.compile("^" + "".join(parts) + "$", re.I)


# --------------------------------------------------------------------------
# Análisis de nombres de archivo y carpeta
# --------------------------------------------------------------------------
JUNK_BRACKETS = re.compile(
    r"[\[\(\{][^\]\)\}]*(flac|mp3|kbps|320|256|192|128|web|cd ?rip|vinyl|24bit|16bit|khz|aac|ogg|opus|lossless)[^\]\)\}]*[\]\)\}]",
    re.I)


def parse_filename(stem):
    """Devuelve (artista, disco, pista, título) deducidos del nombre."""
    name = stem
    if " " not in name and "_" in name:
        name = name.replace("_", " ")
    name = JUNK_BRACKETS.sub("", name).strip()
    parts = [p.strip() for p in re.split(r"\s+-\s+", name) if p.strip()]
    for i, p in enumerate(parts):
        m = re.fullmatch(r"(?:(\d)[-.])?(\d{1,3})\.?", p)
        if m and i < len(parts) - 1:
            disc = int(m.group(1)) if m.group(1) else None
            if i == 0 and len(parts) >= 3:  # "01 - Artista - Título"
                return parts[1], disc, int(m.group(2)), " - ".join(parts[2:])
            return " - ".join(parts[:i]), disc, int(m.group(2)), " - ".join(parts[i + 1:])
    m = re.match(r"^\s*(?:(\d)[-.](?=\d))?(\d{1,3})(?:\s*[-._)\]]\s*|\s+)(.+)$", name)
    if m:
        disc = int(m.group(1)) if m.group(1) else None
        rest = m.group(3).strip()
        artist = ""
        if " - " in rest:
            a, t = rest.split(" - ", 1)
            artist, rest = a.strip(), t.strip()
        return artist, disc, int(m.group(2)), rest
    if len(parts) >= 2:
        return parts[0], None, None, " - ".join(parts[1:])
    return "", None, None, name.strip()


DISC_RE = re.compile(
    r"[\s\-_.]*[\[\(]?\s*(?:cd|disc|disk|disco)\s*[-_.#]?\s*(\d{1,2})(?:\s*(?:of|de|/)\s*\d{1,2})?\s*[\]\)]?\s*$",
    re.I)


def split_disc(name):
    """'Álbum (CD 2)' -> ('Álbum', 2); 'CD1' -> ('', 1); 'Álbum' -> ('Álbum', None)."""
    name = (name or "").strip()
    m = DISC_RE.search(name)
    if not m:
        return name, None
    return name[:m.start()].strip(" -_."), int(m.group(1))


def _parse_folder_name(name, parent):
    year = year_of(name)
    n = JUNK_BRACKETS.sub("", name)
    n = re.sub(r"[\[\(]\s*(1[89]\d{2}|20\d{2})\s*[\]\)]", "", n)
    parts = [p.strip(" -") for p in re.split(r"\s+-\s+", n)]
    parts = [p for p in parts if p and not re.fullmatch(r"(1[89]\d{2}|20\d{2})", p)]
    artist = album = ""
    if len(parts) >= 2:
        artist, album = parts[0], " - ".join(parts[1:])
    elif parts:
        album = parts[0]
        artist = parent or ""
    return artist.strip(), year, album.strip()


def parse_folder(folder):
    """Devuelve (artista, año, álbum, disco) deducidos del nombre de la carpeta."""
    name = os.path.basename(folder)
    parent = os.path.basename(os.path.dirname(folder))
    base, disc = split_disc(name)
    if not base:  # carpeta "CD1" dentro de la carpeta del álbum
        gparent = os.path.basename(os.path.dirname(os.path.dirname(folder)))
        a, y, al = _parse_folder_name(split_disc(parent)[0], gparent)
        return a, y, al, disc
    a, y, al = _parse_folder_name(base, parent)
    return a, y, al, disc


