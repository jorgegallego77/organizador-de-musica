# -*- coding: utf-8 -*-
# Creado por Jorge Mario Gallego Cadavid con ayuda de Claude (Anthropic). Puede contener errores: verifique la información importante.
"""Análisis por carpeta, cálculo de cambios, aplicar y deshacer."""
import json
import os
import shutil
import time
from datetime import datetime
from nucleo import (
    AUDIO_EXT, MAX_PATH, clean_name, data_dir, fit_name, generic_title, image_mime, is_va,
    most_common, norm, parse_folder, parse_num, render, similar, split_disc, year_of)
from etiquetas import (
    Track, embed_cover, find_local_cover, get_embedded_cover, prepare_cover, remove_embedded_cover,
    restore_tags, write_tags)
from internet import (
    GnudbError, _gn_logged, _net_down, choose_release, download_cover, gnudb_lookup, gnudb_ready,
    is_offline_error, mb_release, mb_search, set_contact)


# --------------------------------------------------------------------------
# Plan por carpeta
# --------------------------------------------------------------------------
class AlbumPlan:
    def __init__(self, folder):
        self.folder = folder
        self.tracks = []
        self.mixed = False
        self.va = False
        self.base = {"artist": "", "album": "", "year": "", "genre": ""}
        self.user = {}            # cambios a mano a nivel de álbum
        self.artist = self.album = self.year = self.genre = ""
        self.disc = None          # número de CD si la carpeta es un CD de un álbum de varios
        self.disc_total = None
        self.new_folder_name = os.path.basename(folder)
        self.source = "etiquetas"
        self.cover_kind = ""      # local | incrustada | internet | internet? | manual | ""
        self.cover_path = None
        self.cover_data = None
        self.cover_tried = False
        self.force_cover = False
        self.mb = None
        self.cover_mb = None      # edición de MusicBrainz de la que se baja la carátula
        self.forced = False       # edición elegida a mano
        self.candidates = None
        self.search_artist = self.search_album = ""
        self.notes = []
        self.node = None
        self.partial = False      # solo se eligieron algunas canciones de la carpeta

    def good(self):
        return [t for t in self.tracks if t.ok]


def _went_offline(e, log):
    if is_offline_error(e) and not _net_down[0]:
        _net_down[0] = "sin conexión a internet"
        log("  Sin conexión a internet (%s): el resto del análisis sigue sin buscar en internet." % e)
        return True
    return bool(_net_down[0])


def analyze_folder(folder, files, opts, st, log, partial=False):
    set_contact(st)
    plan = AlbumPlan(folder)
    plan.partial = partial
    plan.tracks = [Track(p) for p in sorted(files, key=lambda s: s.lower())]
    for t in plan.tracks:
        if not t.ok:
            log("  No se pudo leer %s: %s" % (os.path.basename(t.path), t.error))
    good = plan.good()

    fd_artist, fd_year, fd_album, fd_disc = parse_folder(folder)

    tagged_albums = [t.tag["album"] for t in good if t.tag["album"]]
    album, share = most_common([split_disc(a)[0] or a for a in tagged_albums])
    if tagged_albums and share < 0.6:
        plan.mixed = True

    # ¿la carpeta es un CD de un álbum de varios?
    tag_discs = {t.disc for t in good if t.disc}
    dt, _ = most_common([str(t.disc_total) for t in good if t.disc_total])
    plan.disc_total = int(dt) if dt else None
    ad, _ = most_common([str(split_disc(a)[1]) for a in tagged_albums if split_disc(a)[1]])
    album_disc = int(ad) if ad else None
    if len(tag_discs) <= 1 and not plan.mixed:
        cand = fd_disc or album_disc or (next(iter(tag_discs)) if tag_discs else None)
        if cand and (fd_disc or album_disc or (plan.disc_total or 0) > 1 or cand > 1):
            plan.disc = cand
    if plan.disc:
        for t in good:
            t.disc = t.disc or plan.disc
    if len(tag_discs) > 1 and not plan.disc_total:
        plan.disc_total = max(tag_discs)

    # canciones sueltas: ninguna dice su álbum, son de artistas distintos y la carpeta
    # no se llama «Varios Artistas - ...»: no se trata como un álbum (p. ej. «Descargas»)
    # (si todas tienen número de pista se asume que sí es un álbum, p. ej. una recopilación)
    if not tagged_albums and not plan.mixed and len(good) > 1 and not is_va(fd_artist) \
            and not all(t.track for t in good):
        arts = {norm(t.tag["artist"] or t.f_artist) for t in good} - {""}
        if len(arts) > 1:
            plan.mixed = True
            plan.loose = True

    if plan.mixed:
        plan.notes.append("canciones sueltas de varios artistas: no se renombra la carpeta"
                          if getattr(plan, "loose", False) else
                          "carpeta mixta: varios álbumes, no se renombra la carpeta")
    else:
        aa, _ = most_common([t.tag["albumartist"] for t in good])
        if aa and is_va(aa):
            plan.va = True
        elif not aa:
            arts = [t.tag["artist"] or t.f_artist for t in good]
            aa, _ = most_common(arts, 0.6)
            if not aa and len({norm(a) for a in arts if a}) > 1:
                plan.va = True
        if any(t.tag["compilation"] in ("1", "true", "True") for t in good) and not aa:
            plan.va = True
        if not plan.va and is_va(fd_artist):
            plan.va = True
        plan.base["artist"] = st["va_name"] if plan.va else (aa or fd_artist)
        plan.base["album"] = album or fd_album
        yr, _ = most_common([year_of(t.tag["date"]) for t in good])
        plan.base["year"] = yr or fd_year
        g, _ = most_common([t.tag["genre"] for t in good])
        plan.base["genre"] = g

        lc = find_local_cover(folder)
        if lc:
            plan.cover_kind, plan.cover_path = "local", lc
        else:
            for t in good:
                if t.has_cover:
                    plan.cover_kind, plan.cover_path = "incrustada", t.path
                    break

        plan.search_artist = "Various Artists" if plan.va else plan.base["artist"]
        plan.search_album = plan.base["album"]
        missing = (not plan.base["year"] or not plan.base["artist"] or not plan.base["album"]
                   or any(not t.tag["title"] or not t.track or not t.tag["artist"] for t in good)
                   or (st["write_genre"] and not plan.base["genre"])
                   or (st["write_mbids"] and any(not t.tag["musicbrainz_albumid"] for t in good)))
        need = opts["online"] and not _net_down[0] and plan.base["artist"] and plan.base["album"] and (
            opts["overwrite"] or missing or (opts["covers"] and not plan.cover_kind))
        if need:
            try:
                plan.candidates = mb_search(plan.search_artist, plan.search_album)
                best = choose_release(plan.candidates, plan.search_artist, plan.search_album,
                                      len(good), plan.disc, st)
                if best:
                    set_release(plan, mb_release(best["id"], st), opts, st)
                else:
                    plan.notes.append("no encontrado en MusicBrainz")
            except Exception as e:
                if not _went_offline(e, log):
                    log("  MusicBrainz no respondió: %s" % e)
                plan.notes.append("MusicBrainz no respondió")
            # gnudb como segunda fuente
            if (not plan.mb or not any(t.mbe for t in good)) and st.get("gnudb_auto") and gnudb_ready(st) \
                    and not _net_down[0]:
                try:
                    info = gnudb_lookup(plan, st, log)
                    if info:
                        prev = plan.mb
                        set_release(plan, info, opts, st)
                        if (plan.mb is None or not any(t.mbe for t in good)) and prev:
                            set_release(plan, prev, opts, st)   # gnudb tampoco coincide
                except GnudbError as e:
                    if str(e) not in _gn_logged:
                        _gn_logged.add(str(e))
                        log("  " + str(e))
                except Exception as e:
                    if not _went_offline(e, log):
                        log("  gnudb no respondió: %s" % e)
    finalize(plan, opts, st)
    return plan


def _net_note(n):
    return "MusicBrainz" in n or n.startswith("internet:")


def set_release(plan, mb, opts, st, forced=False):
    """Asocia una edición de MusicBrainz al álbum (None = no usar MusicBrainz)."""
    plan.mb, plan.forced = mb, forced
    plan.notes = [n for n in plan.notes if not _net_note(n)]
    good = plan.good()
    for t in good:
        t.mbe = None
    if plan.cover_kind.startswith("internet") and (not mb or mb.get("source", "MusicBrainz") == "MusicBrainz"):
        plan.cover_kind, plan.cover_data, plan.cover_tried = "", None, False
    if not mb:
        plan.source = "etiquetas"
        return
    mb_map = {}
    if all(t.track for t in good):
        for t in good:
            key = (t.disc or 1, t.track)
            if mb["ndiscs"] == 1 and t.disc and t.disc != 1:
                key = (1, t.track)
            if key in mb["tracks"]:
                mb_map[t.path] = mb["tracks"][key]
    else:
        order = mb["order"]
        if plan.disc:
            order = [e for e in order if e["disc"] == plan.disc]
        if len(good) == len(order):
            for t, e in zip(good, order):
                mb_map[t.path] = e
    if not forced:  # comprobar que los títulos de internet corresponden a las canciones
        bad = [t.path for t in good if t.path in mb_map
               and not generic_title(t.tag["title"] or t.f_title)
               and not similar(t.tag["title"] or t.f_title, mb_map[t.path]["title"])]
        if bad and len(bad) * 2 >= len(mb_map):
            # Es otro disco: no se usa NADA de él (ni año, género, carátula o identificadores)
            plan.mb, plan.source = None, "etiquetas"
            plan.notes.append("internet: el disco encontrado tiene otros títulos y no se usa "
                              "(puedes elegir la edición a mano)")
            return
        for pth in bad:
            del mb_map[pth]
    plan.source = mb.get("source", "MusicBrainz") + (" (elegida)" if forced else "")
    if mb["va"]:
        plan.va = True
    if mb["ndiscs"] > 1 and (plan.disc or len({t.disc for t in good if t.disc}) > 1):
        plan.disc_total = mb["ndiscs"]
    if opts["covers"] and not plan.cover_kind and (mb["has_front"] or mb.get("rgid")):
        plan.cover_kind = "internet" if mb["has_front"] else "internet?"
        plan.cover_mb = mb
    for t in good:
        t.mbe = mb_map.get(t.path)


def finalize(plan, opts, st):
    """Calcula valores finales, cambios de etiquetas y nombres nuevos (sin consultar internet)."""
    good = plan.good()
    mb = plan.mb
    ow = bool(opts["overwrite"] or plan.forced)
    va_name = st["va_name"] or "Varios Artistas"

    if not plan.mixed:
        base = dict(plan.base)
        if plan.va:
            base["artist"] = va_name
        if mb:
            if (ow or not base["artist"]) and mb["artist"] and not plan.va:
                base["artist"] = mb["artist"]
            if (ow or not base["album"]) and mb["album"]:
                base["album"] = mb["album"]
            if (ow or not base["year"]) and mb["year"]:
                base["year"] = mb["year"]
            if st["write_genre"] and (ow or not base["genre"]) and mb["genre"]:
                base["genre"] = mb["genre"]
        base["album"] = split_disc(base["album"])[0] or base["album"]
        base.update({k: v for k, v in plan.user.items() if v is not None})
        plan.artist, plan.album, plan.year, plan.genre = base["artist"], base["album"], base["year"], base["genre"]
        va = plan.va or is_va(plan.artist)
    else:
        va = False

    # valores de cada pista
    for t in good:
        e = t.mbe
        u = t.user

        def pick(field, tagval, mbval, parsed=""):
            if field in u:
                return u[field]
            if ow and mbval:
                return mbval
            return tagval or mbval or parsed

        F = {}
        F["title"] = pick("title", t.tag["title"], e and e["title"], t.f_title)
        art = pick("artist", t.tag["artist"], e and e["artist"], t.f_artist)
        if not art and "artist" not in u and plan.artist and not va:
            art = plan.artist
        F["artist"] = art
        F["track"] = u.get("track") or (e and e["track"]) or t.track
        F["disc"] = u.get("disc") or (e and e["disc"]) or t.disc
        if plan.mixed:
            F["album"] = u.get("album", t.tag["album"])
            F["albumartist"] = u.get("albumartist", t.tag["albumartist"])
            F["year"] = u.get("year", year_of(t.tag["date"]))
            F["genre"] = u.get("genre", t.tag["genre"])
        else:
            F["album"] = u.get("album", plan.album)
            F["albumartist"] = u.get("albumartist", plan.artist)
            F["year"] = u.get("year", plan.year)
            if "genre" in u:
                F["genre"] = u["genre"]
            elif "genre" in plan.user or ow or not t.tag["genre"]:
                F["genre"] = plan.genre or t.tag["genre"]
            else:
                F["genre"] = t.tag["genre"]
        F["composer"] = u.get("composer", t.tag["composer"])
        F["comment"] = u.get("comment", t.tag["comment"])
        t.final = F

    discs_here = {t.final["disc"] or 1 for t in good}
    prefix_disc = len(discs_here) > 1
    disc_total = plan.disc_total
    if prefix_disc and not disc_total:
        disc_total = max(discs_here)
    album_multi = bool(plan.disc or prefix_disc or (disc_total or 0) > 1)
    ntracks = len(good)
    digits = max(1, int(st.get("track_digits") or 2))
    tpl = st["tpl_file_va"] if va else st["tpl_file"]

    plan.notes = [n for n in plan.notes if n != "pistas sin número"]
    for t in good:
        F, e = t.final, t.mbe
        ch = {}

        def setf(key, new, old):
            new = "" if new is None else str(new)
            if new != (old or ""):
                ch[key] = new if new else None

        setf("title", F["title"], t.tag["title"])
        setf("artist", F["artist"], t.tag["artist"])
        if F["album"] or t.tag["album"]:
            setf("album", F["album"], t.tag["album"])
        if F["albumartist"] or t.tag["albumartist"]:
            setf("albumartist", F["albumartist"], t.tag["albumartist"])
        if F["year"] and year_of(t.tag["date"]) != F["year"]:
            ch["date"] = F["year"]
        elif not F["year"] and t.tag["date"] and "year" in t.user:
            ch["date"] = None
        setf("genre", F["genre"], t.tag["genre"])
        setf("composer", F["composer"], t.tag["composer"])
        setf("comment", F["comment"], t.tag["comment"])
        num, disc = F["track"], F["disc"]
        if num and parse_num(t.tag["tracknumber"]) != num:
            total = mb["disc_totals"].get(disc or 1) if (mb and e) else None
            ch["tracknumber"] = "%d/%d" % (num, total) if total else str(num)
        if album_multi and disc:
            want = "%d/%d" % (disc, disc_total) if disc_total else str(disc)
            if parse_num(t.tag["discnumber"]) != disc or (disc_total and t.disc_total != disc_total):
                ch["discnumber"] = want
        if va and st["va_compilation"] and t.tag["compilation"] not in ("1",):
            ch["compilation"] = "1"
        if mb and st["write_mbids"] and mb.get("source", "MusicBrainz") == "MusicBrainz":
            ids = {"musicbrainz_albumid": mb["id"], "musicbrainz_releasegroupid": mb["rgid"],
                   "musicbrainz_albumartistid": "/".join(mb["artist_ids"])}
            if e:
                ids.update({"musicbrainz_trackid": e["recording_id"], "musicbrainz_releasetrackid": e["track_id"],
                            "musicbrainz_artistid": "/".join(e["artist_ids"])})
            if mb.get("originaldate"):
                ids["originaldate"] = mb["originaldate"]
            for k, v in ids.items():
                if v and v != t.tag.get(k, ""):
                    ch[k] = v
        for k, v in t.extra.items():          # etiquetas extendidas
            if (v or "") != (t.tag.get(k) or "") or k not in t.tag:
                ch[k] = v if v else None
        if t.strip:                            # reescribir todo desde cero
            full = {"title": F["title"], "artist": F["artist"], "album": F["album"],
                    "albumartist": F["albumartist"], "date": F["year"], "genre": F["genre"],
                    "composer": F["composer"], "comment": F["comment"]}
            if num:
                full["tracknumber"] = ch.get("tracknumber") or t.tag["tracknumber"] or str(num)
            if disc and (album_multi or t.tag["discnumber"]):
                full["discnumber"] = ch.get("discnumber") or t.tag["discnumber"] or str(disc)
            full.update({k: v for k, v in ch.items() if v})
            ch = {k: v for k, v in full.items() if v}
        t.changes = ch

        if opts["ren_files"] or t.name_tpl:
            if num:
                trk = ("%d-%0*d" % (disc, digits, num)) if (prefix_disc and disc and st["disc_in_track"]) \
                    else "%0*d" % (digits, num)
            else:
                trk = ""
            vals = {"artist": F["artist"], "albumartist": F["albumartist"], "album": F["album"],
                    "title": F["title"], "track": trk, "disc": disc or "", "discs": disc_total or "",
                    "cd": plan.disc or "", "year": F["year"], "genre": F["genre"], "composer": F["composer"],
                    "tracks": ntracks}
            vals.update({"filename": os.path.splitext(os.path.basename(t.path))[0], "comment": F["comment"],
                         "bitrate": t.bitrate, "codec": t.codec})
            name = render(t.name_tpl or tpl, vals) or os.path.splitext(os.path.basename(t.path))[0]
            t.new_name = name + t.ext
        else:
            t.new_name = os.path.basename(t.path)
        if not num and "pistas sin número" not in plan.notes:
            plan.notes.append("pistas sin número")

    plan.new_folder_name = os.path.basename(plan.folder)
    plan.notes = [n for n in plan.notes if not n.startswith(("solo algunas canciones", "nombres acortados"))]
    if plan.partial:
        plan.notes.append("solo algunas canciones de la carpeta: no se renombra la carpeta")
    if not plan.mixed and not plan.partial and opts["ren_dirs"] and plan.artist and plan.album:
        vals = {"albumartist": plan.artist, "artist": plan.artist, "album": plan.album, "year": plan.year,
                "genre": plan.genre, "cd": plan.disc or "", "disc": plan.disc or "",
                "discs": disc_total or "", "tracks": ntracks}
        name = render(st["tpl_folder"], vals, 200)
        if name:
            plan.new_folder_name = name
    # rutas largas: Windows no deja pasar de 260 caracteres
    parent = os.path.dirname(plan.folder)
    shortened = False
    fit = fit_name(parent, plan.new_folder_name, limit=MAX_PATH - 60, minlen=30)
    if fit != plan.new_folder_name:
        plan.new_folder_name, shortened = fit, True
    dest = os.path.join(parent, plan.new_folder_name)
    for t in good:
        if t.new_name != os.path.basename(t.path):
            stem = os.path.splitext(t.new_name)[0]
            fit = fit_name(dest, stem, t.ext)
            if fit != stem:
                t.new_name, shortened = fit + t.ext, True
    if shortened:
        plan.notes.append("nombres acortados: la ruta superaba el límite de Windows")
    plan.is_va = va


def get_cover_bytes(plan, st):
    """Carga (y guarda en caché) la carátula del álbum. Puede descargar de internet."""
    if plan.cover_data:
        return plan.cover_data
    data = None
    if plan.cover_kind in ("local", "manual"):
        with open(plan.cover_path, "rb") as fh:
            data = fh.read()
    elif plan.cover_kind == "incrustada":
        data = get_embedded_cover(plan.cover_path)
    elif plan.cover_kind.startswith("internet") and (plan.cover_mb or plan.mb) and not plan.cover_tried:
        plan.cover_tried = True
        data = download_cover(plan.cover_mb or plan.mb, st)
        if not data:
            plan.cover_kind = ""
    plan.cover_data = data
    return data


def _audio_in(folder):
    try:
        return [os.path.join(folder, f) for f in os.listdir(folder)
                if os.path.splitext(f)[1].lower() in AUDIO_EXT and os.path.isfile(os.path.join(folder, f))]
    except OSError:
        return []


def scan(roots, stop=None):
    """Devuelve [(carpeta, archivos, parcial)]. Acepta carpetas y también canciones sueltas
    (por ejemplo, las elegidas con el menú contextual del Explorador)."""
    if isinstance(roots, str):
        roots = [roots]
    found = {}   # carpeta normalizada -> [carpeta, {archivos}, parcial]
    for root in roots:
        if stop is not None and stop.is_set():
            break
        if os.path.isfile(root):
            if os.path.splitext(root)[1].lower() not in AUDIO_EXT:
                continue
            d = os.path.dirname(os.path.abspath(root))
            key = os.path.normcase(d)
            entry = found.setdefault(key, [d, set(), True])
            entry[1].add(os.path.abspath(root))
            continue
        for dirpath, dirnames, filenames in os.walk(root):
            if stop is not None and stop.is_set():
                break
            dirnames[:] = [d for d in dirnames if not d.startswith(".")]
            key = os.path.normcase(os.path.abspath(dirpath))
            audio = [os.path.join(dirpath, f) for f in filenames if os.path.splitext(f)[1].lower() in AUDIO_EXT]
            if audio:
                found[key] = [dirpath, set(audio), False]
    out = []
    for d, files, partial in found.values():
        if partial:
            allf = {os.path.normcase(os.path.abspath(x)) for x in _audio_in(d)}
            partial = {os.path.normcase(x) for x in files} != allf
        out.append((d, sorted(files), partial))
    # las más profundas primero, para poder renombrar carpetas anidadas
    out.sort(key=lambda x: (-os.path.abspath(x[0]).count(os.sep), x[0].lower()))
    return out


# --------------------------------------------------------------------------
# Aplicar cambios
# --------------------------------------------------------------------------
def unique_path(path):
    if not os.path.exists(path):
        return path
    base, ext = os.path.splitext(path)
    i = 2
    while os.path.exists("%s (%d)%s" % (base, i, ext)):
        i += 1
    return "%s (%d)%s" % (base, i, ext)


def safe_rename(old, new, actions):
    if old == new:
        return old
    if os.path.normcase(old) != os.path.normcase(new):
        new = unique_path(new)
    os.rename(old, new)
    actions.append({"t": "ren", "old": old, "new": new})
    return new


def rename_tracks(plan, opts, actions, log):
    """Renombra las canciones. Si un nombre nuevo es el nombre actual de otra canción de la
    carpeta (p. ej. dos pistas que intercambian número), se renombra en dos pasos: primero a
    un nombre temporal y luego al definitivo, para que no aparezca «(2)»."""
    folder = plan.folder
    todo = [t for t in plan.tracks if t.ok and (opts["ren_files"] or t.name_tpl)
            and t.new_name != os.path.basename(t.path)]
    if not todo:
        return 0
    current = {os.path.normcase(os.path.abspath(t.path)) for t in todo}
    clash = any(os.path.normcase(os.path.abspath(os.path.join(folder, t.new_name))) in current
                and os.path.normcase(os.path.join(folder, t.new_name)) != os.path.normcase(t.path) for t in todo)
    errors = 0
    if clash:
        stamp = datetime.now().strftime("%H%M%S")
        for i, t in enumerate(todo):
            try:
                tmp = os.path.join(folder, "~organizador_%s_%03d%s" % (stamp, i, t.ext))
                t.path = safe_rename(t.path, tmp, actions)
            except Exception as e:
                errors += 1
                log("  Error al renombrar %s: %s" % (os.path.basename(t.path), e))
    for t in todo:
        try:
            t.path = safe_rename(t.path, os.path.join(folder, t.new_name), actions)
        except Exception as e:
            errors += 1
            log("  Error al renombrar %s: %s" % (os.path.basename(t.path), e))
    return errors


def apply_album(plan, opts, st, actions, log):
    errors = 0
    cover = None
    folder = plan.folder
    if opts["covers"] and plan.cover_kind:
        try:
            cover = get_cover_bytes(plan, st)
            if not cover and plan.mb:
                log("  No hay carátula en Cover Art Archive para este álbum")
        except Exception as e:
            log("  Error al obtener la carátula: %s" % e)
        if cover and opts["save_folderjpg"] and plan.cover_kind != "local":
            base = os.path.splitext(st.get("cover_file") or "folder.jpg")[0]
            name = base + (".png" if image_mime(cover) == "image/png" else ".jpg")
            dest = os.path.join(folder, name)
            same = plan.cover_kind == "manual" and \
                os.path.normcase(os.path.abspath(plan.cover_path)) == os.path.normcase(dest)
            existed = os.path.exists(dest)
            if (not existed or plan.force_cover) and not same:
                try:
                    with open(dest, "wb") as fh:
                        fh.write(cover)
                    if not existed:
                        actions.append({"t": "new", "path": dest})
                except OSError as e:
                    log("  No se pudo guardar %s: %s" % (name, e))
        if cover:
            cover = prepare_cover(cover, st)

    for t in plan.tracks:
        if not t.ok:
            continue
        try:
            if t.strip or t.remove_cover:   # cambios que no se pueden revertir campo por campo
                backup_file(t.path, actions)
            if t.changes or t.strip:
                failed = []
                before = write_tags(t.path, t.changes, st, strip=t.strip, failed=failed)
                if before:
                    actions.append({"t": "tags", "path": t.path, "before": before})
                if failed:
                    log("  En %s no se pudieron escribir estos campos: %s" % (
                        os.path.basename(t.path), ", ".join(sorted(set(failed)))))
            if t.remove_cover:
                remove_embedded_cover(t.path, st)
            elif cover and (opts["replace_covers"] or plan.force_cover or not t.has_cover or t.strip):
                embed_cover(t.path, cover, st)
        except Exception as e:
            errors += 1
            log("  Error en %s: %s" % (os.path.basename(t.path), e))

    errors += rename_tracks(plan, opts, actions, log)

    if st.get("make_m3u") and not plan.mixed and not plan.partial:
        try:
            good = sorted(plan.good(), key=lambda t: ((t.final.get("disc") or 1), (t.final.get("track") or 0),
                                                       os.path.basename(t.path).lower()))
            name = (plan.new_folder_name if opts["ren_dirs"] else os.path.basename(folder)) + ".m3u8"
            dest = os.path.join(folder, clean_name(name, 200))
            existed = os.path.exists(dest)
            with open(dest, "w", encoding="utf-8") as fh:
                fh.write("#EXTM3U\n")
                for t in good:
                    fh.write("#EXTINF:-1,%s - %s\n" % (t.final.get("artist", ""), t.final.get("title", "")))
                    fh.write(os.path.basename(t.path) + "\n")
            if not existed:
                actions.append({"t": "new", "path": dest})
        except OSError as e:
            log("  No se pudo crear la lista M3U: %s" % e)

    if opts["ren_dirs"] and not plan.mixed and plan.new_folder_name != os.path.basename(folder):
        dest = os.path.join(os.path.dirname(folder), plan.new_folder_name)
        try:
            plan.folder = safe_rename(folder, dest, actions)
        except Exception as e:
            errors += 1
            log("  No se pudo renombrar la carpeta: %s" % e)
    return errors


def backup_file(path, actions):
    """Copia de seguridad completa del archivo (para deshacer «Quitar etiquetas» y «Quitar carátula»)."""
    d = os.path.join(data_dir(), "respaldos", datetime.now().strftime("%Y%m%d"))
    os.makedirs(d, exist_ok=True)
    dest = unique_path(os.path.join(d, os.path.basename(path)))
    shutil.copy2(path, dest)
    actions.append({"t": "backup", "path": path, "copy": dest})


def new_undo_path():
    return os.path.join(data_dir(), "deshacer_%s.json" % datetime.now().strftime("%Y%m%d_%H%M%S"))


def save_undo(actions, path=None):
    """Guarda el registro para deshacer. Se llama después de cada álbum, así no se pierde
    aunque el programa se cierre de golpe."""
    if not actions:
        return None
    path = path or new_undo_path()
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump({"fecha": datetime.now().isoformat(), "acciones": actions}, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, path)
    return path


def cleanup_old_data(days=90):
    """Borra registros de deshacer y respaldos de más de «days» días."""
    limit = time.time() - days * 86400
    d = data_dir()
    try:
        for f in os.listdir(d):
            fp = os.path.join(d, f)
            if (f.startswith("deshacer_") or f.startswith("deshecho_")) and os.path.getmtime(fp) < limit:
                os.remove(fp)
        rd = os.path.join(d, "respaldos")
        if os.path.isdir(rd):
            for f in os.listdir(rd):
                fp = os.path.join(rd, f)
                if os.path.isdir(fp) and os.path.getmtime(fp) < limit:
                    shutil.rmtree(fp, ignore_errors=True)
    except OSError:
        pass


def last_undo():
    d = data_dir()
    files = sorted(f for f in os.listdir(d) if f.startswith("deshacer_") and f.endswith(".json"))
    return os.path.join(d, files[-1]) if files else None


def undo_actions(actions, st, log):
    ok = bad = 0
    for a in reversed(actions):
        kind = a.get("t", "ren")
        try:
            if kind == "ren":
                if os.path.exists(a["new"]) and not (os.path.exists(a["old"]) and
                                                     os.path.normcase(a["old"]) != os.path.normcase(a["new"])):
                    os.rename(a["new"], a["old"])
                    ok += 1
                else:
                    bad += 1
                    log("No se pudo restaurar: %s" % a["new"])
            elif kind == "tags":
                if os.path.exists(a["path"]):
                    restore_tags(a["path"], a["before"], st)
                    ok += 1
                else:
                    bad += 1
                    log("No se encontró para restaurar etiquetas: %s" % a["path"])
            elif kind == "backup":
                if os.path.exists(a["copy"]) and os.path.exists(a["path"]):
                    shutil.copy2(a["copy"], a["path"])
                    ok += 1
                else:
                    bad += 1
                    log("No se encontró el respaldo de %s" % a["path"])
            elif kind == "new":
                if os.path.exists(a["path"]):
                    os.remove(a["path"])
                ok += 1
        except Exception as e:
            bad += 1
            log("Error al deshacer %s: %s" % (a.get("new") or a.get("path"), e))
    return ok, bad


