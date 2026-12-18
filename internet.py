# -*- coding: utf-8 -*-
# Creado por Jorge Mario Gallego Cadavid con ayuda de Claude (Anthropic). Puede contener errores: verifique la información importante.
"""MusicBrainz, Cover Art Archive y gnudb, con memoria (caché) de respuestas."""
import json
import os
import re
import socket
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from version import (UA, VERSION)
from nucleo import (VA_MBID, data_dir, is_va, norm, year_of)


# --------------------------------------------------------------------------
# MusicBrainz / Cover Art Archive
# --------------------------------------------------------------------------
_mb_lock = threading.Lock()
_mb_last = [0.0]


_contact = [""]          # correo de contacto para MusicBrainz (si el usuario lo permite)
_net_down = [""]         # motivo si se perdió la conexión: no se vuelve a intentar en este análisis


def set_contact(st):
    mail = (st.get("gnudb_email") or "").strip()
    _contact[0] = mail if (st.get("mb_contact", True) and gnudb_ready(st)) else ""


def user_agent():
    return UA if not _contact[0] else "OrganizadorDeMusica/%s ( %s )" % (VERSION, _contact[0])


def is_offline_error(e):
    """¿El error es por falta de conexión (y no una respuesta del servidor)?"""
    if isinstance(e, urllib.error.HTTPError):
        return False
    return isinstance(e, (urllib.error.URLError, socket.timeout, TimeoutError, ConnectionError, OSError))


def http_get(url, timeout=25):
    req = urllib.request.Request(url, headers={"User-Agent": user_agent(), "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


# --- memoria (caché) de respuestas de MusicBrainz, para que volver a analizar sea rápido
CACHE_DAYS = 30
_cache_lock = threading.Lock()


def _cache_db():
    import sqlite3
    db = sqlite3.connect(os.path.join(data_dir(), "memoria_musicbrainz.db"), timeout=10)
    db.execute("CREATE TABLE IF NOT EXISTS mb (url TEXT PRIMARY KEY, ts REAL, data TEXT)")
    return db


def cache_get(url):
    try:
        with _cache_lock:
            db = _cache_db()
            try:
                row = db.execute("SELECT ts, data FROM mb WHERE url=?", (url,)).fetchone()
            finally:
                db.close()
        if row and time.time() - row[0] < CACHE_DAYS * 86400:
            return json.loads(row[1])
    except Exception:
        pass
    return None


def cache_put(url, data):
    try:
        with _cache_lock:
            db = _cache_db()
            try:
                db.execute("INSERT OR REPLACE INTO mb VALUES (?,?,?)", (url, time.time(), json.dumps(data)))
                db.commit()
            finally:
                db.close()
    except Exception:
        pass


def cache_clear():
    with _cache_lock:
        db = _cache_db()
        try:
            n = db.execute("SELECT COUNT(*) FROM mb").fetchone()[0]
            db.execute("DELETE FROM mb")
            db.commit()
            db.execute("VACUUM")
        finally:
            db.close()
    return n


def cache_prune():
    try:
        with _cache_lock:
            db = _cache_db()
            try:
                db.execute("DELETE FROM mb WHERE ts < ?", (time.time() - CACHE_DAYS * 86400,))
                db.commit()
            finally:
                db.close()
    except Exception:
        pass


def mb_get(path, params, use_cache=True):
    url = "https://musicbrainz.org/ws/2/" + path + "?" + urllib.parse.urlencode(dict(params, fmt="json"))
    if use_cache:
        hit = cache_get(url)
        if hit is not None:
            return hit
    if _net_down[0]:
        raise urllib.error.URLError(_net_down[0])
    data = _mb_fetch(url)
    if data and use_cache:
        cache_put(url, data)
    return data


def _mb_fetch(url):
    for intento in range(6):
        with _mb_lock:
            wait = 1.5 - (time.time() - _mb_last[0])
            if wait > 0:
                time.sleep(wait)
            try:
                return json.loads(http_get(url).decode("utf-8"))
            except urllib.error.HTTPError as e:
                if e.code in (503, 429, 502) and intento < 5:
                    time.sleep(2 + intento * 3)  # MusicBrainz saturado: esperar y reintentar
                    continue
                raise
            finally:
                _mb_last[0] = time.time()
    return {}


def credit(ac):
    return "".join(c.get("name", "") + c.get("joinphrase", "") for c in (ac or [])).strip()


def credit_ids(ac):
    return [((c.get("artist") or {}).get("id") or "") for c in (ac or []) if (c.get("artist") or {}).get("id")]


def mb_search(artist, album, limit=15):
    q = lambda s: s.replace("\\", " ").replace('"', " ")
    parts = []
    if album:
        parts.append('release:"%s"' % q(album))
    if artist:
        parts.append('artist:"%s"' % q(artist))
    res = mb_get("release/", {"query": " AND ".join(parts), "limit": limit})
    out = []
    for r in res.get("releases", []):
        media = r.get("media", [])
        out.append({
            "id": r.get("id"),
            "score": int(r.get("score", 0)),
            "title": r.get("title", ""),
            "artist": credit(r.get("artist-credit")),
            "date": r.get("date", ""),
            "country": r.get("country", ""),
            "status": r.get("status", ""),
            "media": media,
            "format": " + ".join(sorted({m.get("format") or "?" for m in media})) if media else "",
            "tracks": r.get("track-count") or sum(m.get("track-count", 0) for m in media),
            "discs": len(media),
        })
    return out


def choose_release(cands, artist, album, ntracks, disc, st):
    best, best_score = None, -1
    for r in cands:
        sc = r["score"]
        if sc < 75:
            continue
        media = r["media"]
        bonus = 0
        if disc:  # la carpeta tiene un solo CD de un álbum de varios
            if len(media) >= disc and media[disc - 1].get("track-count") == ntracks:
                bonus += 20
            elif len(media) > 1:
                bonus += 5
        elif r["tracks"] == ntracks:
            bonus += 20
        elif r["tracks"] and abs(r["tracks"] - ntracks) <= 2:
            bonus += 5
        if not disc and len(media) == 1:
            bonus += 6  # preferir la edición sencilla antes que cajas de varios CD
        if r["status"] == "Official":
            bonus += 3
        if norm(r["title"]) == norm(album):
            bonus += 5
        if norm(r["artist"]) == norm(artist) or (is_va(artist) and r["artist"] == "Various Artists"):
            bonus += 5
        if st.get("mb_country") and r["country"].upper() == st["mb_country"].upper():
            bonus += 4
        if st.get("mb_format") and st["mb_format"].lower() in r["format"].lower():
            bonus += 4
        if sc + bonus > best_score:
            best, best_score = r, sc + bonus
    return best


def mb_release(release_id, st):
    set_contact(st)
    rel = mb_get("release/" + release_id, {"inc": "recordings+artist-credits+release-groups+genres+labels"})
    rg = rel.get("release-group") or {}
    genres = sorted(rel.get("genres") or [], key=lambda g: -g.get("count", 0))
    if not genres and rg.get("id") and st.get("write_genre"):
        try:
            g2 = mb_get("release-group/" + rg["id"], {"inc": "genres"})
            genres = sorted(g2.get("genres") or [], key=lambda g: -g.get("count", 0))
        except Exception:
            genres = []
    ac = rel.get("artist-credit")
    date = rel.get("date") or ""
    orig = rg.get("first-release-date") or date
    info = {
        "source": "MusicBrainz",
        "id": rel.get("id"),
        "rgid": rg.get("id"),
        "artist": credit(ac),
        "artist_ids": credit_ids(ac),
        "va": VA_MBID in credit_ids(ac),
        "album": rel.get("title", ""),
        "year": ((orig if st.get("original_year", True) else date) or orig)[:4],
        "originaldate": orig,
        "genre": genres[0]["name"].title() if genres else "",
        "has_front": bool((rel.get("cover-art-archive") or {}).get("front")),
        "tracks": {},
        "disc_totals": {},
        "ndiscs": len(rel.get("media", [])),
        "order": [],
    }
    for m in rel.get("media", []):
        d = m.get("position", 1)
        tr = m.get("tracks", [])
        info["disc_totals"][d] = len(tr)
        for t in tr:
            rec = t.get("recording") or {}
            tac = t.get("artist-credit") or rec.get("artist-credit")
            entry = {"title": t.get("title") or rec.get("title", ""),
                     "artist": credit(tac) or info["artist"],
                     "artist_ids": credit_ids(tac) or info["artist_ids"],
                     "disc": d, "track": t.get("position"),
                     "recording_id": rec.get("id", ""), "track_id": t.get("id", "")}
            info["tracks"][(d, t.get("position"))] = entry
            info["order"].append(entry)
    return info


def download_cover(mb, st):
    size = str(st.get("cover_size") or "500")
    suffix = "front" if size == "original" else "front-%s" % size
    urls = []
    if mb.get("id"):
        urls.append("https://coverartarchive.org/release/%s/%s" % (mb["id"], suffix))
    if mb.get("rgid"):
        urls.append("https://coverartarchive.org/release-group/%s/%s" % (mb["rgid"], suffix))
    for u in urls:
        try:
            data = http_get(u, timeout=60)
            if data and (data[:3] == b"\xff\xd8\xff" or data[:4] == b"\x89PNG"):
                return data
        except Exception:
            continue
    return None


# --------------------------------------------------------------------------
# gnudb.org (CDDB / freedb)
# --------------------------------------------------------------------------
GNUDB_URL = "https://gnudb.gnudb.org/~cddb/cddb.cgi"
_gn_lock = threading.Lock()
_gn_last = [0.0]
_gn_blocked = [""]
_gn_logged = set()


class GnudbError(Exception):
    pass


def gnudb_ready(st):
    return bool(re.fullmatch(r"[^@\s+]+@[^@\s+]+\.[^@\s+]+", (st.get("gnudb_email") or "").strip()))


def gnudb_get(params, st):
    if _gn_blocked[0]:
        raise GnudbError(_gn_blocked[0])
    if _net_down[0]:
        raise urllib.error.URLError(_net_down[0])
    if not gnudb_ready(st):
        raise GnudbError("Para usar gnudb escribe tu correo en Configuración > Fuentes.")
    user, host = st["gnudb_email"].strip().split("@", 1)
    q = dict(params, hello="%s %s OrganizadorDeMusica %s" % (user, host, VERSION), proto="6")
    url = GNUDB_URL + "?" + urllib.parse.urlencode(q)
    with _gn_lock:
        wait = 1.2 - (time.time() - _gn_last[0])
        if wait > 0:
            time.sleep(wait)
        try:
            text = http_get(url, timeout=30).decode("utf-8", "replace")
        finally:
            _gn_last[0] = time.time()
    if "Unknown application" in text or "developer email" in text:
        _gn_blocked[0] = ("gnudb todavía no reconoce este programa. Envía una vez un correo a info@gnudb.org "
                          "diciendo que usas «OrganizadorDeMusica» con tu correo, y vuelve a intentarlo.")
        raise GnudbError(_gn_blocked[0])
    if text.startswith("429"):
        raise GnudbError("gnudb: demasiadas consultas, intenta más tarde.")
    return text


def _gnudb_list(text):
    lines = [l.strip() for l in text.replace("\r", "").split("\n")]
    if not lines or not lines[0]:
        return []
    code = lines[0][:3]
    rows = []
    if code == "200" and not lines[0].lower().startswith("200 found"):
        rows = [lines[0][4:]]                       # coincidencia única
    elif code in ("200", "210", "211"):
        rows = [l for l in lines[1:] if l and l != "."]
    out = []
    for r in rows:
        parts = r.split(" ", 2)
        if len(parts) < 3 or not re.fullmatch(r"[0-9a-f]{8}", parts[1]):
            continue
        dt = parts[2]
        artist, album = (dt.split(" / ", 1) + [""])[:2] if " / " in dt else (dt, dt)
        out.append({"src": "gnudb", "id": "%s/%s" % (parts[0], parts[1]), "categ": parts[0], "discid": parts[1],
                    "title": album.strip(), "artist": artist.strip(), "date": "", "country": "",
                    "status": parts[0], "format": "CD (gnudb)", "tracks": "", "score": "", "media": [], "discs": 1})
    return out


def gnudb_search(artist, album, st):
    return _gnudb_list(gnudb_get({"cmd": "search", "artist": artist or "", "album": album or ""}, st))


def cddb_discid(lengths):
    """Calcula el disc ID de CDDB a partir de la duración de las pistas (como Mp3tag)."""
    offsets, pos = [], 150
    for L in lengths:
        offsets.append(pos)
        pos += int(round(L * 75))
    digsum = lambda x: sum(int(c) for c in str(x))
    n = sum(digsum(o // 75) for o in offsets)
    t = pos // 75 - offsets[0] // 75
    return "%08x" % (((n % 255) << 24) | (t << 8) | len(lengths)), offsets, pos // 75


def gnudb_query_lengths(lengths, st):
    did, offs, secs = cddb_discid(lengths)
    cmd = "cddb query %s %d %s %d" % (did, len(offs), " ".join(str(o) for o in offs), secs)
    return _gnudb_list(gnudb_get({"cmd": cmd}, st))


def gnudb_read(categ, discid, st):
    text = gnudb_get({"cmd": "cddb read %s %s" % (categ, discid)}, st)
    if not text.startswith("210"):
        raise GnudbError("gnudb no devolvió el disco (%s)" % text.split("\n")[0].strip())
    data = {}
    for line in text.replace("\r", "").split("\n")[1:]:
        if not line or line.startswith("#") or line == "." or "=" not in line:
            continue
        k, v = line.split("=", 1)
        data[k] = data.get(k, "") + v
    dt = data.get("DTITLE", "")
    artist, album = (dt.split(" / ", 1) if " / " in dt else (dt, dt))
    artist, album = artist.strip(), album.strip()
    va = is_va(artist) or artist.lower().startswith("various")
    n = len([k for k in data if re.fullmatch(r"TTITLE\d+", k)])
    info = {"source": "gnudb", "id": "", "rgid": "", "artist": "Various Artists" if va else artist,
            "artist_ids": [], "va": va, "album": album, "year": year_of(data.get("DYEAR", "")),
            "originaldate": "", "genre": data.get("DGENRE", "").strip().title(), "has_front": False,
            "tracks": {}, "disc_totals": {1: n}, "ndiscs": 1, "order": []}
    for i in range(n):
        title = data.get("TTITLE%d" % i, "").strip()
        tart = info["artist"]
        if va and " / " in title:
            tart, title = [x.strip() for x in title.split(" / ", 1)]
        elif va and " - " in title:
            tart, title = [x.strip() for x in title.split(" - ", 1)]
        e = {"title": title, "artist": tart, "artist_ids": [], "disc": 1, "track": i + 1,
             "recording_id": "", "track_id": ""}
        info["tracks"][(1, i + 1)] = e
        info["order"].append(e)
    return info


def gnudb_lookup(plan, st, log):
    """Busca el álbum en gnudb: primero por duración de pistas, luego por texto."""
    good = sorted(plan.good(), key=lambda t: (t.track or 999, os.path.basename(t.path).lower()))
    cands = []
    nums = [t.track for t in good]
    if good and all(t.length for t in good) and nums == list(range(1, len(good) + 1)):
        cands = gnudb_query_lengths([t.length for t in good], st)
    if not cands and plan.search_album:
        cands = gnudb_search("" if plan.va else plan.base["artist"], plan.search_album, st)
        exact = [c for c in cands if norm(c["title"]) == norm(plan.search_album)]
        cands = exact or cands[:1]
    if not cands:
        return None
    return gnudb_read(cands[0]["categ"], cands[0]["discid"], st)


