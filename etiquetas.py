# -*- coding: utf-8 -*-
# Creado por Jorge Mario Gallego Cadavid con ayuda de Claude (Anthropic). Puede contener errores: verifique la información importante.
"""Lectura y escritura de etiquetas y carátulas (mutagen)."""
import base64
import io
import os
import re
import mutagen
from mutagen.easyid3 import EasyID3
from mutagen.easymp4 import EasyMP4Tags
from mutagen.flac import FLAC, Picture
from mutagen.id3 import APIC, COMM, ID3, ID3NoHeaderError
from mutagen.mp4 import MP4, MP4Cover
try:
    from PIL import Image, ImageTk
except Exception:
    Image = ImageTk = None
from nucleo import (COVER_NAMES, IMG_EXT, NOT_COVER, TAG_FIELDS, first, image_mime, parse_filename, parse_num)


# Campos que mutagen no trae registrados en todos los formatos
# Solo el comentario normal (sin descripción). Los comentarios internos de iTunes
# (iTunNORM, iTunSMPB...) guardan el volumen y la reproducción sin pausas: no se tocan.
def _plain_comms(id3):
    return [f for f in id3.getall("COMM") if not (f.desc or "").strip()]


def _comm_get(id3, key):
    vals = [t for f in _plain_comms(id3) for t in f.text]
    if not vals:
        raise KeyError(key)
    return vals


def _comm_del(id3, key):
    keep = [f for f in id3.getall("COMM") if (f.desc or "").strip()]
    id3.delall("COMM")
    for f in keep:
        id3.add(f)


def _comm_set(id3, key, value):
    _comm_del(id3, key)
    id3.add(COMM(encoding=3, lang="spa", desc="", text=value))


EasyID3.RegisterKey("comment", _comm_get, _comm_set, _comm_del)
EasyMP4Tags.RegisterTextKey("composer", "\xa9wrt")
EasyMP4Tags.RegisterFreeformKey("musicbrainz_releasegroupid", "MusicBrainz Release Group Id")
EasyMP4Tags.RegisterFreeformKey("musicbrainz_releasetrackid", "MusicBrainz Release Track Id")
EasyMP4Tags.RegisterFreeformKey("originaldate", "originaldate")

# --------------------------------------------------------------------------
# Lectura y escritura de etiquetas
# --------------------------------------------------------------------------
class Track:
    def __init__(self, path):
        self.path = path
        self.ext = os.path.splitext(path)[1].lower()
        self.ok = True
        self.error = ""
        self.tag = {k: "" for k in TAG_FIELDS}
        self.has_cover = False
        self.length = 0.0
        self.bitrate = self.samplerate = self.channels = 0
        self.codec = ""
        self.extra = {}          # etiquetas extendidas editadas a mano (None = borrar)
        self.strip = False       # borrar todas las etiquetas y reescribir
        self.remove_cover = False
        self.name_tpl = None     # plantilla de nombre propia (Etiqueta -> Nombre)
        self.fiid = None
        try:
            f = mutagen.File(path, easy=True)
            if f is None:
                raise ValueError("formato no reconocido")
            for k in TAG_FIELDS:
                self.tag[k] = first(f.tags, k)
            raw = _raw_tags(f)
            if self.ext == ".m4a" and not self.tag["compilation"]:
                try:
                    if raw is not None and raw.get("cpil"):
                        self.tag["compilation"] = "1"
                except Exception:
                    pass
            self.has_cover = _cover_from(f, raw) is not None   # sin volver a abrir el archivo
            info = getattr(f, "info", None)
            self.length = float(getattr(info, "length", 0) or 0)
            self.bitrate = int((getattr(info, "bitrate", 0) or 0) / 1000)
            self.samplerate = int(getattr(info, "sample_rate", 0) or 0)
            self.channels = int(getattr(info, "channels", 0) or 0)
            name = type(f).__name__.replace("Easy", "")
            codec = getattr(info, "codec", "") or ""
            self.codec = {"MP3": "MP3", "FLAC": "FLAC", "OggVorbis": "Vorbis", "OggOpus": "Opus",
                          "OggFLAC": "FLAC (Ogg)"}.get(name, "ALAC" if "alac" in codec else
                                                       ("AAC" if name == "MP4" else name))
        except Exception as e:  # archivo dañado o no soportado
            self.ok = False
            self.error = str(e)
        try:
            self.size = os.path.getsize(path)
        except OSError:
            self.size = 0
        stem = os.path.splitext(os.path.basename(path))[0]
        self.f_artist, self.f_disc, self.f_track, self.f_title = parse_filename(stem)
        self.track = parse_num(self.tag["tracknumber"]) or self.f_track
        self.disc = parse_num(self.tag["discnumber"]) or self.f_disc
        m = re.match(r"\s*\d+\s*/\s*(\d+)", self.tag["discnumber"])
        self.disc_total = int(m.group(1)) if m else None
        self.mbe = None          # pista correspondiente en MusicBrainz
        self.user = {}           # cambios hechos a mano
        self.final = {}
        self.new_name = os.path.basename(path)
        self.changes = {}
        self.iid = None


def _raw_tags(f):
    """Las etiquetas completas detrás de la vista «fácil» de mutagen (ID3 o MP4)."""
    tags = getattr(f, "tags", None)
    return getattr(tags, "_EasyID3__id3", None) or getattr(tags, "_EasyMP4Tags__mp4", None) or tags


def _cover_from(f, raw=None):
    """Carátula incrustada a partir de un archivo ya abierto (fácil o normal)."""
    try:
        if isinstance(f, FLAC):
            return sorted(f.pictures, key=lambda p: p.type != 3)[0].data if f.pictures else None
        raw = raw if raw is not None else _raw_tags(f)
        if raw is None:
            return None
        if isinstance(raw, ID3):
            pics = raw.getall("APIC")
            return sorted(pics, key=lambda p: p.type != 3)[0].data if pics else None
        if hasattr(raw, "getall"):
            return None
        covr = raw.get("covr") if hasattr(raw, "get") else None
        if covr:
            return bytes(covr[0])
        b = raw.get("metadata_block_picture") if hasattr(raw, "get") else None
        if b:
            return Picture(base64.b64decode(b[0])).data
    except Exception:
        return None
    return None


def get_embedded_cover(path):
    try:
        f = mutagen.File(path)
        if f is None:
            return None
        if isinstance(f, FLAC):
            if f.pictures:
                return sorted(f.pictures, key=lambda p: p.type != 3)[0].data
            return None
        tags = f.tags
        if tags is None:
            return None
        if isinstance(tags, ID3):
            pics = tags.getall("APIC")
            return sorted(pics, key=lambda p: p.type != 3)[0].data if pics else None
        if isinstance(f, MP4):
            covr = tags.get("covr")
            return bytes(covr[0]) if covr else None
        b = tags.get("metadata_block_picture")
        if b:
            return Picture(base64.b64decode(b[0])).data
    except Exception:
        return None
    return None


def save_easy(f, path, st):
    if path.lower().endswith(".mp3"):
        f.save(v1=0 if st["remove_id3v1"] else 1, v2_version=int(st["id3_version"]))
    else:
        f.save()


def remove_embedded_cover(path, st):
    ext = os.path.splitext(path)[1].lower()
    if ext == ".mp3":
        try:
            tags = ID3(path)
        except ID3NoHeaderError:
            return
        if tags.getall("APIC"):
            tags.delall("APIC")
            tags.save(path, v1=0 if st["remove_id3v1"] else 1, v2_version=int(st["id3_version"]))
    elif ext == ".flac":
        f = FLAC(path)
        if f.pictures:
            f.clear_pictures()
            f.save()
    elif ext == ".m4a":
        f = MP4(path)
        if f.tags and "covr" in f.tags:
            del f.tags["covr"]
            f.save()
    else:
        f = mutagen.File(path)
        if f is not None and f.tags is not None and "metadata_block_picture" in f.tags:
            del f.tags["metadata_block_picture"]
            f.save()


def _register_free_key(path, k):
    """Permite campos libres (p. ej. mood, isrc) en MP3 (TXXX) y M4A (----)."""
    ext = os.path.splitext(path)[1].lower()
    if not re.fullmatch(r"[a-z0-9_ ]{1,40}", k or ""):
        return False
    if ext == ".mp3" and k not in EasyID3.valid_keys:
        EasyID3.RegisterTXXXKey(k, k.upper())
        return True
    if ext == ".m4a" and k not in EasyMP4Tags.Get:
        EasyMP4Tags.RegisterFreeformKey(k, k)
        return True
    return False


def write_tags(path, changes, st, strip=False, failed=None):
    """Escribe los cambios (valor None o "" = borrar). Devuelve los valores anteriores.
    Con strip=True borra antes todas las etiquetas del archivo.
    Los campos que no se pudieron escribir se agregan a la lista «failed»."""
    if not changes and not strip:
        return {}
    for k in changes:
        try:
            _register_free_key(path, k)
        except Exception:
            pass
    f = mutagen.File(path, easy=True)
    if f is None:
        raise ValueError("formato no reconocido")
    if f.tags is None:
        f.add_tags()
    before = {}
    if strip:
        try:
            before = {k: list(v) for k, v in f.tags.items()}
        except Exception:
            before = {}
        for k in changes:
            before.setdefault(k, None)
        raw = mutagen.File(path)
        raw.delete()
        f = mutagen.File(path, easy=True)
        if f.tags is None:
            f.add_tags()
        changes = {k: v for k, v in changes.items() if v}
    mp4_cpil = None
    for k, v in changes.items():
        try:
            old = list(f.tags[k]) if k in f.tags else None
        except Exception:
            old = None
        try:
            if v is None or v == "":
                if k in f.tags:
                    del f.tags[k]
            else:
                f.tags[k] = [str(v)]
            if not strip:
                before[k] = old
        except (KeyError, ValueError):
            if k == "compilation" and path.lower().endswith(".m4a"):
                mp4_cpil = bool(v)
            elif failed is not None:
                failed.append(k)
    save_easy(f, path, st)
    if mp4_cpil is not None:
        m = MP4(path)
        if m.tags is None:
            m.add_tags()
        m.tags["cpil"] = mp4_cpil
        m.save()
    return before


def restore_tags(path, before, st):
    f = mutagen.File(path, easy=True)
    if f is None or f.tags is None:
        return
    for k, v in before.items():
        try:
            if v is None:
                if k in f.tags:
                    del f.tags[k]
            else:
                f.tags[k] = v
        except (KeyError, ValueError):
            pass
    save_easy(f, path, st)


def prepare_cover(data, st):
    """Reduce la carátula si supera el tamaño máximo configurado."""
    mx = int(st.get("cover_max_px") or 0)
    if not mx or Image is None:
        return data
    try:
        img = Image.open(io.BytesIO(data))
        if max(img.size) <= mx:
            return data
        img = img.convert("RGB")
        img.thumbnail((mx, mx), Image.LANCZOS)
        out = io.BytesIO()
        img.save(out, "JPEG", quality=90)
        return out.getvalue()
    except Exception:
        return data


def embed_cover(path, data, st):
    mime = image_mime(data)
    ext = os.path.splitext(path)[1].lower()
    if ext == ".mp3":
        try:
            tags = ID3(path)
        except ID3NoHeaderError:
            tags = ID3()
        tags.delall("APIC")
        tags.add(APIC(encoding=3, mime=mime, type=3, desc="Cover", data=data))
        tags.save(path, v1=0 if st["remove_id3v1"] else 1, v2_version=int(st["id3_version"]))
        return
    if ext == ".flac":
        f = FLAC(path)
        f.clear_pictures()
        pic = Picture()
        pic.type, pic.mime, pic.desc, pic.data = 3, mime, "Cover", data
        f.add_picture(pic)
        f.save()
        return
    if ext == ".m4a":
        f = MP4(path)
        if f.tags is None:
            f.add_tags()
        fmt = MP4Cover.FORMAT_PNG if mime == "image/png" else MP4Cover.FORMAT_JPEG
        f.tags["covr"] = [MP4Cover(data, imageformat=fmt)]
        f.save()
        return
    f = mutagen.File(path)  # Ogg Vorbis / Opus
    if f is None:
        raise ValueError("formato no reconocido")
    if f.tags is None:
        f.add_tags()
    pic = Picture()
    pic.type, pic.mime, pic.desc, pic.data = 3, mime, "Cover", data
    f.tags["metadata_block_picture"] = [base64.b64encode(pic.write()).decode("ascii")]
    for k in ("coverart", "coverartmime"):
        if k in f.tags:
            del f.tags[k]
    f.save()


def find_local_cover(folder):
    try:
        names = os.listdir(folder)
    except OSError:
        return None
    imgs = [n for n in names
            if os.path.splitext(n)[1].lower() in IMG_EXT and os.path.isfile(os.path.join(folder, n))]
    for pref in COVER_NAMES:
        for n in imgs:
            if os.path.splitext(n)[0].lower().startswith(pref):
                return os.path.join(folder, n)
    candidates = [n for n in imgs if not any(w in n.lower() for w in NOT_COVER)]
    if candidates:
        return max((os.path.join(folder, n) for n in candidates), key=os.path.getsize)
    return None


