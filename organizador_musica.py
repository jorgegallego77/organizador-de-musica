# -*- coding: utf-8 -*-
# Creado por JORGE MARIO GALLEGO CADAVID con asistencia de Claude (Anthropic).
# © 2026 Jorge Mario Gallego Cadavid. Todos los derechos reservados.
# Versión 5.2 — creada el 18/12/2026.
# Mejoras respecto de la versión 5.1:
#   • Nuevo botón «Limpiar lista» (y Archivo > Limpiar lista, Ctrl+L): vacía la lista y la pantalla
#     para trabajar con otras carpetas. No borra ni cambia nada en el disco.
#   • Créditos completos con fecha y mejoras en Ayuda > Acerca de.
# Puede contener errores: verifique la información importante.
"""
Organizador de Música
Revisa carpetas de música, corrige etiquetas (ID3/Vorbis/MP4), incrusta la
carátula y renombra archivos y carpetas con plantillas configurables (estilo
Mp3tag). Completa los datos con MusicBrainz y Cover Art Archive (estilo
MusicBrainz Picard): elección de edición, géneros, identificadores, etc.
"""
import csv
import io
import json
import os
import queue
import re
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk
import mutagen
try:
    from tkinterdnd2 import DND_FILES, TkinterDnD
    BaseTk = TkinterDnD.Tk
except Exception:  # sin arrastrar y soltar si falta la librería
    DND_FILES = None
    BaseTk = tk.Tk

try:
    from PIL import Image, ImageTk
except Exception:
    Image = ImageTk = None

try:
    import sv_ttk  # tema moderno al estilo Windows 11
except Exception:
    sv_ttk = None

from version import (APP, CREDITS, CREDITS_FULL, VERSION)
from nucleo import (
    AUDIO_EXT, DEFAULTS, TEMPLATE_FUNCS, TEMPLATE_VARS, change_case, image_mime, is_va,
    load_settings, norm, pattern_regex, render, resource, save_settings)
from etiquetas import get_embedded_cover
from internet import (
    CACHE_DAYS, cache_clear, cache_prune, _gn_blocked, _gn_logged, _net_down, gnudb_query_lengths, gnudb_read, gnudb_ready, gnudb_search,
    mb_release, mb_search, set_contact)
from organizador import (
    AlbumPlan, analyze_folder, apply_album, cleanup_old_data, finalize, get_cover_bytes, last_undo,
    new_undo_path, save_undo, scan, set_release, undo_actions)
from windows import (
    CTX_LABEL, context_menu_installed, install_context_menu, send_to_running, set_dpi_aware,
    start_ipc_server, uninstall_context_menu, winreg)


# --------------------------------------------------------------------------
# Interfaz
# --------------------------------------------------------------------------
COVER_LABELS = {"local": "imagen de la carpeta", "incrustada": "ya incrustada", "internet": "se descargará",
                "internet?": "se intentará descargar", "manual": "elegida a mano", "": "ninguna"}
PREVIEW = 240
EDIT_FIELDS = [("title", "Título"), ("artist", "Artista"), ("album", "Álbum"),
               ("albumartist", "Artista del álbum"), ("year", "Año"), ("track", "Pista"),
               ("disc", "Disco"), ("genre", "Género"), ("composer", "Compositor"), ("comment", "Comentario")]
ALBUM_LEVEL = {"album": "album", "albumartist": "artist", "year": "year", "genre": "genre"}
FLAT_COLS = [("archivo", "Archivo", 230, "w"), ("titulo", "Título", 200, "w"), ("artista", "Artista", 150, "w"),
             ("album", "Álbum", 160, "w"), ("albumartist", "Artista del álbum", 130, "w"), ("anio", "Año", 50, "center"),
             ("pista", "Pista", 45, "center"), ("disco", "Disco", 45, "center"), ("genero", "Género", 90, "w"),
             ("duracion", "Duración", 65, "e"), ("kbps", "kbps", 50, "e"), ("formato", "Formato", 60, "w"),
             ("caratula", "Carát.", 50, "center"), ("nuevo", "Nombre nuevo", 260, "w"), ("carpeta", "Carpeta", 200, "w")]
FILTER_KEYS = {"titulo": "title", "título": "title", "title": "title", "artista": "artist", "artist": "artist",
               "album": "album", "álbum": "album", "año": "year", "anio": "year", "year": "year",
               "genero": "genre", "género": "genre", "genre": "genre", "compositor": "composer",
               "comentario": "comment", "artistadelalbum": "albumartist", "albumartist": "albumartist"}
TAG_FIELD_CHOICES = [("title", "Título"), ("artist", "Artista"), ("album", "Álbum"), ("albumartist", "Artista del álbum"),
                     ("year", "Año"), ("track", "Pista"), ("disc", "Disco"), ("genre", "Género"),
                     ("composer", "Compositor"), ("comment", "Comentario")]


def fmt_len(sec):
    sec = int(round(sec or 0))
    return "%d:%02d" % (sec // 60, sec % 60) if sec < 3600 else "%d:%02d:%02d" % (sec // 3600, sec % 3600 // 60, sec % 60)


def track_vals(t, plan=None):
    """Valores de una pista para plantillas (Etiqueta -> Etiqueta, exportar)."""
    F = t.final
    return {"artist": F.get("artist", ""), "albumartist": F.get("albumartist", ""), "album": F.get("album", ""),
            "title": F.get("title", ""), "track": F.get("track") or "", "disc": F.get("disc") or "",
            "year": F.get("year", ""), "genre": F.get("genre", ""), "composer": F.get("composer", ""),
            "comment": F.get("comment", ""), "filename": os.path.splitext(os.path.basename(t.path))[0],
            "bitrate": t.bitrate, "codec": t.codec, "length": fmt_len(t.length),
            "folder": os.path.basename(os.path.dirname(t.path))}
MIXED = "<se mantienen>"


def album_note(p):
    info = []
    if not p.mixed:
        if getattr(p, "is_va", False):
            info.append("Varios Artistas")
        info.append("datos: " + p.source)
        info.append("carátula: " + COVER_LABELS.get(p.cover_kind, p.cover_kind))
    if any(t.user for t in p.tracks) or p.user:
        info.append("editado a mano")
    return " · ".join(info + p.notes)


THEMES = {
    "light": {"muted": "#6b6b6b", "edited": "#1a5fb4", "same": "#8c8c8c", "info": "#1a5fb4",
              "album_bg": "#e8f0fb", "stripe": "#f5f7fa", "log_bg": "#fbfbfb", "log_fg": "#202020",
              "cover_bg": "#2b2b2b", "cover_fg": "#bbbbbb", "drop_fg": "#5a6b80", "warn": "#b54708"},
    "dark": {"muted": "#a0a0a0", "edited": "#79b8ff", "same": "#8a8a8a", "info": "#79b8ff",
             "album_bg": "#243247", "stripe": "#262a30", "log_bg": "#1c1c1c", "log_fg": "#e4e4e4",
             "cover_bg": "#141414", "cover_fg": "#9a9a9a", "drop_fg": "#9fb3cc", "warn": "#f5a35c"},
}


class App(BaseTk):
    def __init__(self, start_paths=None, ipc=None, q=None):
        super().__init__()
        self.title("%s v%s" % (APP, VERSION))
        self.sc = max(1.0, self.winfo_fpixels("1i") / 96.0)   # escala de la pantalla (125 %, 150 %...)
        self.st = load_settings()
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        w, h = min(int(1360 * self.sc), int(sw * 0.94)), min(int(800 * self.sc), int(sh * 0.88))
        try:
            self.geometry(self.st.get("geometry") or "%dx%d" % (w, h))
        except tk.TclError:
            self.geometry("%dx%d" % (w, h))
        self.minsize(min(int(980 * self.sc), w), min(int(620 * self.sc), h))
        try:
            self.iconbitmap(resource("icono.ico"))
        except Exception:
            pass
        self.ipc = ipc
        self.stop_ev = threading.Event()
        self.busy_kind = ""
        self._close_when_done = False
        self._incoming, self._incoming_job, self._pending_paths = [], None, None
        self.q = q or queue.Queue()
        self.plans = []
        self.plan_opts = None
        self.item_plan = {}       # fila del árbol -> (plan, pista o None)
        self.sel_plan = None
        self.sel_tracks = []
        self._photo = None
        self.busy = False

        self.v_folder = tk.StringVar()
        self.optvars = {}
        for k in ("online", "overwrite", "ren_files", "ren_dirs", "covers", "replace_covers", "save_folderjpg"):
            self.optvars[k] = tk.BooleanVar(value=bool(self.st[k]))
        self.v_status = tk.StringVar(value="Elige o arrastra aquí la carpeta de tu música y pulsa «Analizar».")
        self.v_cover_info = tk.StringVar(value="Selecciona un álbum para ver su carátula.")
        self.v_edit_info = tk.StringVar(value="Selecciona una o varias canciones (o un álbum) para editar.")
        self.edit_vars = {k: tk.StringVar() for k, _ in EDIT_FIELDS}
        self.edit_initial = {}
        self.v_audio_info = tk.StringVar()
        self.view_plans = []
        self._flat_dirty = False

        self._build()
        self.apply_theme(self.st.get("theme") or "light")
        self._bind_keys()
        self.views.bind("<<NotebookTabChanged>>", self.on_view_change)
        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self.after(100, self._poll)
        if DND_FILES:
            self.drop_target_register(DND_FILES)
            self.dnd_bind("<<Drop>>", self.on_drop)
        if start_paths:
            self.receive_paths(start_paths)
        threading.Thread(target=lambda: (cleanup_old_data(), cache_prune()), daemon=True).start()

    # ------------------------------------------------------------ rutas que llegan del Explorador
    def receive_paths(self, paths):
        """Rutas del menú contextual. Se juntan durante un momento porque Windows abre una
        copia del programa por cada canción elegida."""
        self._incoming.extend(p for p in paths if p not in self._incoming)
        if self._incoming_job:
            self.after_cancel(self._incoming_job)
        self._incoming_job = self.after(900, self._flush_incoming)

    def _flush_incoming(self):
        self._incoming_job = None
        paths, self._incoming = self._incoming, []
        if not paths:
            return
        try:
            self.deiconify()
            self.lift()
            self.attributes("-topmost", True)
            self.after(400, lambda: self.attributes("-topmost", False))
            self.focus_force()
        except tk.TclError:
            pass
        if self.busy:
            self._pending_paths = (self._pending_paths or []) + paths
            self.v_status.set("Recibido: %d elemento(s). Se analizarán cuando termine el trabajo actual." % len(paths))
            return
        self.set_paths(paths, analyze=True)

    # ------------------------------------------------------------ construcción
    def _build(self):
        S = lambda px: int(px * self.sc)
        self.S = S
        style = ttk.Style(self)
        if sv_ttk is None:
            try:
                style.theme_use("vista")
            except tk.TclError:
                pass
        menu = tk.Menu(self)
        m_file = tk.Menu(menu, tearoff=0)
        m_file.add_command(label="Elegir carpeta…", accelerator="Ctrl+O", command=self.browse)
        m_file.add_command(label="Agregar otra carpeta…", accelerator="Ctrl+Mayús+O",
                           command=lambda: self.browse(add=True))
        m_file.add_command(label="Elegir canciones sueltas…", command=self.browse_files)
        m_file.add_command(label="Limpiar lista (empezar con otras carpetas)", accelerator="Ctrl+L",
                           command=self.clear_loaded)
        m_file.add_separator()
        m_file.add_command(label="Analizar (vista previa)", accelerator="F5", command=self.analyze)
        m_file.add_command(label="Aplicar cambios", accelerator="Ctrl+S", command=self.apply)
        m_file.add_command(label="Detener", accelerator="Esc", command=self.stop)
        m_file.add_command(label="Deshacer última aplicación", command=self.undo)
        m_file.add_separator()
        m_file.add_command(label="Exportar lista (CSV para Excel)…", command=self.export_csv)
        m_file.add_command(label="Exportar lista (HTML)…", command=self.export_html)
        m_file.add_command(label="Crear lista de reproducción con la selección…", command=self.export_m3u)
        m_file.add_separator()
        m_file.add_command(label="Salir", command=self.on_close)
        menu.add_cascade(label="Archivo", menu=m_file)

        m_conv = tk.Menu(menu, tearoff=0)
        m_conv.add_command(label="Etiqueta → Nombre de archivo…", command=self.tool_tag_to_name)
        m_conv.add_command(label="Nombre de archivo → Etiqueta…", command=self.tool_from_filename)
        m_conv.add_command(label="Etiqueta → Etiqueta…", command=self.tool_tag_to_tag)
        m_conv.add_command(label="Texto → Etiquetas (una línea por canción)…", command=self.tool_text_to_tags)
        menu.add_cascade(label="Convertir", menu=m_conv)

        m_tools = tk.Menu(menu, tearoff=0)
        m_tools.add_command(label="Mayúsculas y minúsculas…", command=self.tool_case)
        m_tools.add_command(label="Reemplazar texto (o expresión regular)…", command=self.tool_replace)
        m_tools.add_command(label="Numerar pistas…", command=self.tool_autonumber)
        m_tools.add_command(label="Borrar campos…", command=self.tool_remove_fields)
        m_tools.add_command(label="Etiquetas extendidas (todos los campos)…", command=self.tool_extended)
        m_tools.add_command(label="Marcar como Varios Artistas", command=self.tool_mark_va)
        m_tools.add_separator()
        m_tools.add_command(label="Quitar todas las etiquetas y reescribirlas", command=self.tool_strip)
        m_tools.add_command(label="Quitar la carátula incrustada", command=self.tool_remove_cover)
        m_tools.add_command(label="Exportar la carátula a un archivo…", command=self.tool_export_cover)
        m_tools.add_separator()
        m_tools.add_command(label="Descartar cambios hechos a mano", command=self.tool_reset)
        menu.add_cascade(label="Acciones", menu=m_tools)

        m_mb = tk.Menu(menu, tearoff=0)
        m_mb.add_command(label="Elegir edición del álbum (MusicBrainz o gnudb)…", command=self.choose_release_dialog)
        m_mb.add_command(label="No usar datos de internet en este álbum", command=self.drop_release)
        menu.add_cascade(label="Fuentes", menu=m_mb)

        m_view = tk.Menu(menu, tearoff=0)
        self.v_theme = tk.StringVar(value=self.st.get("theme") or "light")
        m_view.add_radiobutton(label="Tema claro", variable=self.v_theme, value="light",
                               command=lambda: self.apply_theme("light"))
        m_view.add_radiobutton(label="Tema oscuro", variable=self.v_theme, value="dark",
                               command=lambda: self.apply_theme("dark"))
        m_view.add_separator()
        self.v_show_opts = tk.BooleanVar(value=bool(self.st.get("show_opts", True)))
        self.v_show_log = tk.BooleanVar(value=bool(self.st.get("show_log", True)))
        m_view.add_checkbutton(label="Mostrar opciones rápidas", variable=self.v_show_opts,
                               command=self._toggle_opts)
        m_view.add_checkbutton(label="Mostrar registro", variable=self.v_show_log, command=self._toggle_log)
        m_view.add_separator()
        m_view.add_command(label="Vista por carpetas", accelerator="Ctrl+1", command=lambda: self.views.select(0))
        m_view.add_command(label="Lista de archivos", accelerator="Ctrl+2", command=lambda: self.views.select(1))
        m_view.add_command(label="Buscar en la lista", accelerator="Ctrl+F", command=self.focus_filter)
        m_view.add_command(label="Expandir todo", command=lambda: self._expand(True))
        m_view.add_command(label="Contraer todo", command=lambda: self._expand(False))
        menu.add_cascade(label="Ver", menu=m_view)

        m_opt = tk.Menu(menu, tearoff=0)
        m_opt.add_command(label="Configuración (nombres, etiquetas, carátulas)…", command=self.settings_dialog)
        m_opt.add_command(label="Borrar la memoria de MusicBrainz…", command=self.clear_cache)
        m_opt.add_separator()
        self.v_ctxmenu = tk.BooleanVar(value=context_menu_installed())
        m_opt.add_checkbutton(label="Clic derecho del Explorador: «%s»" % CTX_LABEL, variable=self.v_ctxmenu,
                              command=self.toggle_context_menu,
                              state="normal" if winreg is not None else "disabled")
        menu.add_cascade(label="Opciones", menu=m_opt)

        ayuda = tk.Menu(menu, tearoff=0)
        ayuda.add_command(label="Atajos de teclado", accelerator="F1", command=self.show_shortcuts)
        ayuda.add_command(label="Acerca de…", command=self.about)
        menu.add_cascade(label="Ayuda", menu=ayuda)
        self.config(menu=menu)

        # --- encabezado: carpeta y botones principales
        head = ttk.Frame(self, padding=(S(12), S(10), S(12), S(4)))
        head.pack(fill="x")
        row1 = ttk.Frame(head)
        row1.pack(fill="x")
        ttk.Label(row1, text="Música:", style="Head.TLabel").pack(side="left")
        self.e_folder = ttk.Entry(row1, textvariable=self.v_folder)
        self.e_folder.pack(side="left", fill="x", expand=True, padx=S(8))
        self.e_folder.bind("<Return>", lambda e: self.analyze())
        ttk.Button(row1, text="Examinar…", command=self.browse).pack(side="left")
        ttk.Button(row1, text="Agregar otra…", command=lambda: self.browse(add=True)).pack(side="left", padx=(S(6), 0))
        self.b_clear = ttk.Button(row1, text="Limpiar lista", command=self.clear_loaded)
        self.b_clear.pack(side="left", padx=(S(6), 0))

        bar = ttk.Frame(head, padding=(0, S(10), 0, 0))
        bar.pack(fill="x")
        self.b_analyze = ttk.Button(bar, text="①  Analizar (vista previa)", command=self.analyze,
                                    style="Accent.TButton")
        self.b_analyze.pack(side="left")
        self.b_apply = ttk.Button(bar, text="②  Aplicar cambios", command=self.apply, state="disabled",
                                  style="Accent.TButton")
        self.b_apply.pack(side="left", padx=S(8))
        self.b_stop = ttk.Button(bar, text="■  Detener", command=self.stop, state="disabled")
        self.b_stop.pack(side="left")
        self.b_undo = ttk.Button(bar, text="↶  Deshacer última aplicación", command=self.undo)
        self.b_undo.pack(side="left", padx=S(8))
        ttk.Button(bar, text="⚙  Configuración", command=self.settings_dialog).pack(side="right")
        self.b_opts = ttk.Button(bar, text="", command=lambda: (self.v_show_opts.set(not self.v_show_opts.get()),
                                                                 self._toggle_opts()))
        self.b_opts.pack(side="right", padx=S(8))
        self.b_theme = ttk.Button(bar, text="", width=3, command=lambda: self.apply_theme(
            "light" if self.v_theme.get() == "dark" else "dark"))
        self.b_theme.pack(side="right")

        self.opts_frame = ttk.LabelFrame(self, text="Opciones rápidas", padding=(S(10), S(6)))
        items = [
            ("online", "Buscar datos y carátulas en internet"),
            ("overwrite", "Preferir los datos de internet a los míos"),
            ("ren_files", "Renombrar archivos"),
            ("ren_dirs", "Renombrar carpetas"),
            ("covers", "Incrustar la carátula"),
            ("replace_covers", "Reemplazar carátulas ya incrustadas"),
            ("save_folderjpg", "Guardar la carátula como imagen en la carpeta"),
        ]
        for i, (k, text) in enumerate(items):
            ttk.Checkbutton(self.opts_frame, text=text, variable=self.optvars[k],
                            command=self.on_quick_option).grid(row=i // 4, column=i % 4, sticky="w",
                                                               padx=S(6), pady=S(1))
        for c in range(4):
            self.opts_frame.columnconfigure(c, weight=1)
        self.opts_anchor = ttk.Frame(self, height=1)
        self.opts_anchor.pack(fill="x")

        pw = ttk.PanedWindow(self, orient="vertical")
        pw.pack(fill="both", expand=True, padx=S(12), pady=S(4))
        self.pw = pw
        hp = ttk.PanedWindow(pw, orient="horizontal")

        self.views = ttk.Notebook(hp)
        tf = ttk.Frame(self.views)
        self.tree = ttk.Treeview(tf, columns=("nuevo", "nota"), show="tree headings", selectmode="extended")
        self.tree.heading("#0", text="Nombre actual")
        self.tree.heading("nuevo", text="Nombre nuevo")
        self.tree.heading("nota", text="Cambios / notas")
        self.tree.column("#0", width=S(320))
        self.tree.column("nuevo", width=S(360))
        self.tree.column("nota", width=S(260))
        sb = ttk.Scrollbar(tf, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        # pantalla de bienvenida (mientras no hay nada analizado)
        self.empty = ttk.Frame(tf, style="Empty.TFrame")
        ttk.Label(self.empty, text="♪", style="EmptyIcon.TLabel").pack(pady=(0, S(6)))
        ttk.Label(self.empty, text="Arrastra aquí una carpeta de música" if DND_FILES else
                  "Elige la carpeta de tu música", style="EmptyTitle.TLabel").pack()
        ttk.Label(self.empty, style="EmptyText.TLabel", justify="center", text=(
            "o pulsa «Examinar…» y luego «Analizar». No se cambia nada hasta que pulses «Aplicar cambios».\n\n"
            "También puedes hacer clic derecho sobre una carpeta o unas canciones en el Explorador de Windows\n"
            "y elegir «%s»%s." % (CTX_LABEL, "" if self.v_ctxmenu.get() else
                                   " (actívalo en Opciones)"))).pack(pady=(S(6), 0))
        ttk.Button(self.empty, text="Examinar…", style="Accent.TButton", command=self.browse).pack(pady=S(14))
        self._show_empty(True)
        self.tree.bind("<<TreeviewSelect>>", self.on_select)
        self.tree.bind("<Button-3>", self.on_right_click)
        self.views.add(tf, text="Por carpetas")

        # lista de archivos (estilo Mp3tag)
        ff = ttk.Frame(self.views)
        fbar = ttk.Frame(ff, padding=(S(4), S(6)))
        fbar.pack(fill="x")
        ttk.Label(fbar, text="🔍 Buscar:").pack(side="left")
        self.v_filter = tk.StringVar()
        fe = ttk.Entry(fbar, textvariable=self.v_filter, width=40)
        fe.pack(side="left", padx=S(6))
        self.e_filter = fe
        fe.bind("<Return>", lambda e: self.rebuild_flat())
        self.v_filter.trace_add("write", lambda *a: self.after_idle(self.rebuild_flat))
        ttk.Button(fbar, text="Limpiar", command=lambda: self.v_filter.set("")).pack(side="left")
        ttk.Label(fbar, text="  Ej.: soda  ·  artista:shakira  ·  año:1990  ·  genero:rock  ·  sin:carátula  "
                             "·  cambios", style="Muted.TLabel").pack(side="left")
        self.v_flatcount = tk.StringVar()
        ttk.Label(fbar, textvariable=self.v_flatcount, style="Muted.TLabel").pack(side="right")
        inner = ttk.Frame(ff)
        inner.pack(fill="both", expand=True)
        self.flat = ttk.Treeview(inner, columns=[c[0] for c in FLAT_COLS], show="headings", selectmode="extended")
        for key, head, w, anchor in FLAT_COLS:
            self.flat.heading(key, text=head, command=lambda k=key: self.sort_flat(k))
            self.flat.column(key, width=S(w), anchor=anchor, stretch=key in ("archivo", "titulo", "nuevo"))
        fsy = ttk.Scrollbar(inner, orient="vertical", command=self.flat.yview)
        fsx = ttk.Scrollbar(ff, orient="horizontal", command=self.flat.xview)
        self.flat.configure(yscrollcommand=fsy.set, xscrollcommand=fsx.set)
        self.flat.pack(side="left", fill="both", expand=True)
        fsy.pack(side="right", fill="y")
        fsx.pack(fill="x")
        self.flat.bind("<<TreeviewSelect>>", self.on_flat_select)
        self.flat.bind("<Button-3>", self.on_flat_right_click)
        self.flat_map = {}
        self.flat_sort = (None, False)
        self.views.add(ff, text="Lista de archivos")
        hp.add(self.views, weight=4)

        side = ttk.Notebook(hp)
        # pestaña carátula
        cf = ttk.Frame(side, padding=S(10))
        self.preview = S(PREVIEW)
        self.cover_label = tk.Label(cf, width=self.preview, height=self.preview, bg="#2b2b2b", fg="#bbbbbb",
                                    text="Sin selección", compound="center", bd=0, highlightthickness=0,
                                    wraplength=self.preview - S(30))
        self.cover_label.pack()
        self._blank = tk.PhotoImage(width=self.preview, height=self.preview)
        self.cover_label.configure(image=self._blank)
        ttk.Label(cf, textvariable=self.v_cover_info, wraplength=self.preview, justify="center").pack(pady=S(8))
        self.b_cover = ttk.Button(cf, text="Cambiar carátula…", command=self.choose_cover, state="disabled")
        self.b_cover.pack(fill="x")
        self.b_release = ttk.Button(cf, text="Elegir edición en MusicBrainz…", command=self.choose_release_dialog,
                                    state="disabled")
        self.b_release.pack(fill="x", pady=(S(6), 0))
        side.add(cf, text="  Carátula  ")
        # pestaña etiquetas
        ef = ttk.Frame(side, padding=S(10))
        wl = S(270)
        ttk.Label(ef, textvariable=self.v_edit_info, wraplength=wl, style="Muted.TLabel").grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, S(6)))
        self.edit_entries = {}
        for i, (k, lab) in enumerate(EDIT_FIELDS, 1):
            ttk.Label(ef, text=lab + ":").grid(row=i, column=0, sticky="e", padx=(0, S(6)), pady=1)
            e = ttk.Entry(ef, textvariable=self.edit_vars[k], width=28, state="disabled")
            e.grid(row=i, column=1, sticky="we", pady=1)
            e.bind("<Return>", lambda ev: self.save_edits())
            self.edit_entries[k] = e
        ef.columnconfigure(1, weight=1)
        btns = ttk.Frame(ef)
        btns.grid(row=len(EDIT_FIELDS) + 1, column=0, columnspan=2, sticky="we", pady=(S(10), 0))
        self.b_save_edit = ttk.Button(btns, text="Guardar en la vista previa", command=self.save_edits,
                                      state="disabled", style="Accent.TButton")
        self.b_save_edit.pack(side="left")
        ttk.Button(btns, text="Deshacer", command=self.load_editor).pack(side="left", padx=S(6))
        ttk.Button(btns, text="Más campos…", command=self.tool_extended).pack(side="left")
        ttk.Label(ef, textvariable=self.v_audio_info, wraplength=wl, style="Info.TLabel").grid(
            row=len(EDIT_FIELDS) + 3, column=0, columnspan=2, sticky="w", pady=(S(10), 0))
        ttk.Label(ef, text="Los cambios se escriben al pulsar «Aplicar cambios». Los campos con "
                           "«%s» no se tocan. Deja un campo vacío para borrarlo." % MIXED,
                  wraplength=wl, style="Muted.TLabel").grid(row=len(EDIT_FIELDS) + 2, column=0,
                                                            columnspan=2, sticky="w", pady=(S(10), 0))
        side.add(ef, text="  Etiquetas  ")
        self.side = side
        hp.add(side, weight=0)
        pw.add(hp, weight=4)

        lf = ttk.Frame(pw)
        self.logbox = tk.Text(lf, height=5, wrap="word", font=("Consolas", 9), bd=0, highlightthickness=0,
                              padx=S(6), pady=S(4))
        lsb = ttk.Scrollbar(lf, orient="vertical", command=self.logbox.yview)
        self.logbox.configure(yscrollcommand=lsb.set, state="disabled")
        self.logbox.pack(side="left", fill="both", expand=True)
        lsb.pack(side="right", fill="y")
        self.log_frame = lf
        if self.v_show_log.get():
            pw.add(lf, weight=1)

        # --- barra de estado y créditos (siempre visibles)
        bottom = ttk.Frame(self, padding=(S(12), S(4), S(12), S(2)))
        bottom.pack(fill="x", side="bottom", before=self.opts_anchor)
        sline = ttk.Frame(bottom)
        sline.pack(fill="x")
        self.pb = ttk.Progressbar(sline, mode="determinate", length=S(260))
        self.pb.pack(side="right")
        ttk.Label(sline, textvariable=self.v_status).pack(side="left", fill="x", expand=True)
        cred = ttk.Frame(bottom)
        cred.pack(fill="x", pady=(S(2), S(4)))
        ttk.Label(cred, text=CREDITS, style="Small.TLabel").pack(side="left")
        ttk.Label(cred, text="v%s" % VERSION, style="Small.TLabel").pack(side="right")
        pw.pack_configure(after=self.opts_anchor)
        self._toggle_opts(save=False)

        self.ctx = tk.Menu(self, tearoff=0)
        self.ctx.add_command(label="Reproducir", command=self.ctx_play)
        self.ctx.add_command(label="Abrir la carpeta en el Explorador", command=self.ctx_open_folder)
        self.ctx.add_command(label="Copiar la ruta", command=self.ctx_copy_path)
        self.ctx.add_separator()
        self.ctx.add_command(label="Editar etiquetas", command=lambda: self.side.select(1))
        self.ctx.add_command(label="Elegir edición en MusicBrainz…", command=self.choose_release_dialog)
        self.ctx.add_command(label="Cambiar carátula…", command=self.choose_cover)
        self.ctx.add_separator()
        self.ctx.add_command(label="Etiqueta → Nombre de archivo…", command=self.tool_tag_to_name)
        self.ctx.add_command(label="Nombre de archivo → Etiqueta…", command=self.tool_from_filename)
        self.ctx.add_command(label="Etiqueta → Etiqueta…", command=self.tool_tag_to_tag)
        self.ctx.add_command(label="Texto → Etiquetas…", command=self.tool_text_to_tags)
        self.ctx.add_separator()
        self.ctx.add_command(label="Mayúsculas y minúsculas…", command=self.tool_case)
        self.ctx.add_command(label="Reemplazar texto…", command=self.tool_replace)
        self.ctx.add_command(label="Numerar pistas…", command=self.tool_autonumber)
        self.ctx.add_command(label="Borrar campos…", command=self.tool_remove_fields)
        self.ctx.add_command(label="Etiquetas extendidas…", command=self.tool_extended)
        self.ctx.add_command(label="Quitar todas las etiquetas y reescribirlas", command=self.tool_strip)
        self.ctx.add_command(label="Quitar la carátula incrustada", command=self.tool_remove_cover)
        self.ctx.add_separator()
        self.ctx.add_command(label="Descartar cambios hechos a mano", command=self.tool_reset)

    # ------------------------------------------------------------ apariencia
    def apply_theme(self, name):
        name = name if name in THEMES else "light"
        self.v_theme.set(name)
        if sv_ttk is not None:
            try:
                sv_ttk.set_theme(name)
            except Exception:
                pass
        c = THEMES[name]
        S = self.S
        style = ttk.Style(self)
        base = ("Segoe UI", 10) if sys.platform == "win32" else ("TkDefaultFont",)
        fam = base[0]
        style.configure("Treeview", rowheight=S(26))
        style.configure("Muted.TLabel", foreground=c["muted"])
        style.configure("Small.TLabel", foreground=c["muted"], font=(fam, 8))
        style.configure("Info.TLabel", foreground=c["info"])
        style.configure("Head.TLabel", font=(fam, 10, "bold"))
        style.configure("EmptyIcon.TLabel", font=(fam, 40), foreground=c["drop_fg"])
        style.configure("EmptyTitle.TLabel", font=(fam, 15, "bold"), foreground=c["drop_fg"])
        style.configure("EmptyText.TLabel", font=(fam, 10), foreground=c["muted"])
        for tv in (self.tree, self.flat):
            tv.tag_configure("same", foreground=c["same"])
            tv.tag_configure("edited", foreground=c["edited"])
            tv.tag_configure("warn", foreground=c["warn"])
            tv.tag_configure("stripe", background=c["stripe"])
        self.tree.tag_configure("album", font=(fam, 10, "bold"), background=c["album_bg"])
        self.logbox.configure(bg=c["log_bg"], fg=c["log_fg"], insertbackground=c["log_fg"])
        self.cover_label.configure(bg=c["cover_bg"], fg=c["cover_fg"])
        self.b_theme.configure(text="☀" if name == "dark" else "☾")
        if self.st.get("theme") != name:
            self.st["theme"] = name
            save_settings(self.st)

    def _show_empty(self, show):
        if show:
            self.empty.place(relx=0.5, rely=0.45, anchor="center")
        else:
            self.empty.place_forget()

    def _toggle_opts(self, save=True):
        show = self.v_show_opts.get()
        if show:
            self.opts_frame.pack(fill="x", padx=self.S(12), pady=(self.S(4), self.S(2)), after=self.opts_anchor)
        else:
            self.opts_frame.pack_forget()
        self.b_opts.configure(text=("▴  Ocultar opciones" if show else "▾  Opciones rápidas"))
        if save:
            self.st["show_opts"] = show
            save_settings(self.st)

    def _toggle_log(self):
        show = self.v_show_log.get()
        try:
            if show:
                self.pw.add(self.log_frame, weight=1)
            else:
                self.pw.forget(self.log_frame)
        except tk.TclError:
            pass
        self.st["show_log"] = show
        save_settings(self.st)

    def _bind_keys(self):
        def k(seq, fn):
            self.bind(seq, lambda e: (fn(), "break")[1])
        k("<Control-o>", self.browse)
        k("<Control-O>", lambda: self.browse(add=True))
        k("<F5>", self.analyze)
        k("<Control-s>", self.apply)
        k("<Escape>", self.stop)
        k("<Control-f>", self.focus_filter)
        k("<Control-l>", self.clear_loaded)
        k("<Control-L>", self.clear_loaded)
        k("<Control-Key-1>", lambda: self.views.select(0))
        k("<Control-Key-2>", lambda: self.views.select(1))
        k("<Control-e>", lambda: self.side.select(1))
        k("<F1>", self.show_shortcuts)

    def focus_filter(self):
        self.views.select(1)
        self.e_filter.focus_set()
        self.e_filter.select_range(0, "end")

    def show_shortcuts(self):
        messagebox.showinfo("Atajos de teclado", "\n".join([
            "Ctrl+O\tElegir carpeta",
            "Ctrl+Mayús+O\tAgregar otra carpeta",
            "Ctrl+L\tLimpiar (vaciar la lista sin tocar el disco)",
            "F5\tAnalizar (vista previa)",
            "Ctrl+S\tAplicar cambios",
            "Esc\tDetener el trabajo en curso",
            "Ctrl+1 / Ctrl+2\tVista por carpetas / Lista de archivos",
            "Ctrl+F\tBuscar en la lista de archivos",
            "Ctrl+E\tEditor de etiquetas",
            "Intro\tGuardar lo escrito en el editor",
            "Clic derecho\tMás acciones sobre lo seleccionado",
            "F1\tEsta ayuda"]))

    # ------------------------------------------------------------ menú contextual del Explorador
    def toggle_context_menu(self):
        want = self.v_ctxmenu.get()
        try:
            if want:
                install_context_menu()
                messagebox.showinfo(APP, "Listo. En el Explorador de Windows haz clic derecho sobre una carpeta, una "
                                         "unidad o unas canciones y elige «%s».\n\nEn Windows 11 aparece en «Mostrar "
                                         "más opciones» (o con Mayús + clic derecho)." % CTX_LABEL)
            else:
                uninstall_context_menu()
                messagebox.showinfo(APP, "Se quitó la opción del clic derecho del Explorador.")
        except Exception as e:
            messagebox.showwarning(APP, "No se pudo cambiar el menú contextual: %s" % e)
        self.v_ctxmenu.set(context_menu_installed())

    # ------------------------------------------------------------ clic derecho dentro del programa
    def _ctx_track(self):
        if self.sel_tracks:
            return self.sel_tracks[0]
        return None

    def ctx_play(self):
        t = self._ctx_track()
        if not t or not os.path.exists(t.path):
            return
        try:
            if hasattr(os, "startfile"):
                os.startfile(t.path)
        except OSError as e:
            messagebox.showwarning(APP, "No se pudo reproducir: %s" % e)

    def ctx_open_folder(self):
        t = self._ctx_track()
        target = t.path if t else (self.sel_plan.folder if self.sel_plan else None)
        if not target or not os.path.exists(target):
            return
        try:
            if sys.platform == "win32":
                import subprocess
                if os.path.isfile(target):
                    subprocess.Popen(["explorer", "/select,", os.path.normpath(target)])
                else:
                    os.startfile(target)
        except OSError as e:
            messagebox.showwarning(APP, "No se pudo abrir la carpeta: %s" % e)

    def ctx_copy_path(self):
        paths = [t.path for t in self.sel_tracks] or ([self.sel_plan.folder] if self.sel_plan else [])
        if paths:
            self.clipboard_clear()
            self.clipboard_append("\n".join(paths))
            self.v_status.set("Ruta copiada (%d)." % len(paths))

    def clear_cache(self):
        if self.busy:
            return
        if not messagebox.askyesno(APP, "El programa recuerda durante %d días lo que respondió MusicBrainz, para "
                                        "que volver a analizar sea rápido.\n\n¿Borrar esa memoria? (Útil si "
                                        "corrigieron un disco en MusicBrainz y quieres los datos nuevos.)"
                                   % CACHE_DAYS):
            return
        try:
            n = cache_clear()
            self.v_status.set("Memoria de MusicBrainz borrada (%d respuestas)." % n)
        except Exception as e:
            messagebox.showwarning(APP, "No se pudo borrar: %s" % e)

    def stop(self):
        if self.busy and not self.stop_ev.is_set():
            self.stop_ev.set()
            self.v_status.set("Deteniendo… (se termina el álbum actual para no dejar archivos a medias)")
            self.b_stop.configure(state="disabled")

    # ------------------------------------------------------------ utilidades
    def opts(self):
        return {k: v.get() for k, v in self.optvars.items()}

    def on_quick_option(self):
        self.st.update(self.opts())
        save_settings(self.st)
        if self.plans and not self.busy:  # actualizar la vista previa (sin volver a consultar internet)
            self.plan_opts = dict(self.plan_opts or {}, **{k: v for k, v in self.opts().items() if k != "online"})
            for p in self.plans:
                finalize(p, self.plan_opts, self.st)
                self._refresh_plan(p)
            self.load_editor()

    def on_close(self):
        if self.busy and self.busy_kind in ("apply", "undo"):
            if not messagebox.askyesno(APP, "Se están guardando cambios en tus archivos.\n\n¿Detener y cerrar? Se "
                                            "termina primero el álbum actual para no dejar archivos a medias, y lo "
                                            "hecho hasta ahí se podrá deshacer."):
                return
            self._close_when_done = True
            self.stop()
            return
        self.stop_ev.set()
        self.st.update(self.opts())
        try:
            if self.state() == "normal":
                self.st["geometry"] = self.geometry()
        except tk.TclError:
            pass
        save_settings(self.st)
        try:
            if self.ipc:
                self.ipc.close()
        except OSError:
            pass
        self.destroy()

    def roots(self):
        return [p.strip().strip('"') for p in self.v_folder.get().split(";") if p.strip()]

    def set_paths(self, paths, analyze=False, add=False):
        folders = []
        for p in paths:
            p = os.path.normpath(p.strip().strip('"'))
            if os.path.isfile(p) and os.path.splitext(p)[1].lower() not in AUDIO_EXT:
                p = os.path.dirname(p)
            if (os.path.isdir(p) or os.path.isfile(p)) and p not in folders:
                folders.append(p)
        if not folders:
            return
        if add:
            folders = [f for f in self.roots() if f not in folders] + folders
        self.v_folder.set(" ; ".join(folders))
        if analyze and not self.busy:
            self.analyze()

    def on_drop(self, event):
        self.set_paths(self.tk.splitlist(event.data), analyze=True)

    def log(self, msg):
        self.q.put(("log", msg))

    def _log(self, msg):
        self.logbox.configure(state="normal")
        self.logbox.insert("end", msg + "\n")
        self.logbox.see("end")
        self.logbox.configure(state="disabled")

    def _set_busy(self, busy, kind=""):
        self.busy = busy
        self.busy_kind = kind if busy else ""
        if busy:
            self.stop_ev.clear()
        st = "disabled" if busy else "normal"
        self.b_analyze.configure(state=st)
        self.b_undo.configure(state=st)
        self.b_clear.configure(state=st)
        self.b_stop.configure(state="normal" if busy else "disabled")
        self.b_apply.configure(state="disabled" if busy or not self.plans else "normal")
        self.configure(cursor="watch" if busy else "")
        self._update_side_buttons()

    def _update_side_buttons(self):
        can = (not self.busy and self.plans and self.sel_plan is not None)
        album_ok = can and not self.sel_plan.mixed
        self.b_cover.configure(state="normal" if album_ok else "disabled")
        self.b_release.configure(state="normal" if album_ok else "disabled")
        edit_ok = bool(can and self.sel_tracks)
        for e in self.edit_entries.values():
            e.configure(state="normal" if edit_ok else "disabled")
        self.b_save_edit.configure(state="normal" if edit_ok else "disabled")

    def _expand(self, op):
        for i in self.tree.get_children():
            self.tree.item(i, open=op)

    def browse(self, add=False):
        if self.busy:
            return
        d = filedialog.askdirectory(title="Elige la carpeta de tu música")
        if d:
            self.set_paths([d], add=add)

    def browse_files(self):
        if self.busy:
            return
        fs = filedialog.askopenfilenames(title="Elige las canciones", filetypes=[
            ("Música", "*.mp3 *.flac *.m4a *.ogg *.opus"), ("Todos", "*.*")])
        if fs:
            self.set_paths(list(fs))

    def about(self):
        messagebox.showinfo("Acerca de", "%s  v%s\n\nOrganiza etiquetas, carátulas y nombres de tu música.\n"
                            "Datos: MusicBrainz, Cover Art Archive y gnudb.\n\n%s" % (APP, VERSION, CREDITS_FULL))

    def clear_loaded(self):
        """Vacía la lista y la pantalla para empezar con otras carpetas.
        Solo cambia lo que se ve en el programa: no borra ni modifica nada en el disco."""
        if self.busy:
            self.v_status.set("Espera a que termine el trabajo en curso (o pulsa Esc) para limpiar la lista.")
            return
        pending = any(t.changes or t.user or t.extra or t.strip or t.remove_cover or t.name_tpl
                      or t.new_name != os.path.basename(t.path)
                      for p in self.plans for t in p.good()) or any(
            p.new_folder_name != os.path.basename(p.folder) or p.force_cover for p in self.plans)
        if pending and not messagebox.askyesno(
                APP, "Hay cambios sin aplicar.\n\nSi limpias la lista, se descarta la vista previa (tus archivos "
                     "y carpetas no se modifican).\n\n¿Limpiar de todos modos?", default="no"):
            return
        self._pending_paths = None
        if self._incoming_job:
            self.after_cancel(self._incoming_job)
        self._incoming, self._incoming_job = [], None
        self.v_folder.set("")
        self.tree.delete(*self.tree.get_children())
        self.flat.delete(*self.flat.get_children())
        self.item_plan, self.flat_map = {}, {}
        self.plans, self.view_plans, self.plan_opts = [], [], None
        self.sel_plan, self.sel_tracks = None, []
        self._flat_dirty = False
        self.v_filter.set("")
        self.v_flatcount.set("")
        self.load_editor()
        self._show_cover(AlbumPlan(""), None, "Selecciona un álbum para ver su carátula.")
        self.logbox.configure(state="normal")
        self.logbox.delete("1.0", "end")
        self.logbox.configure(state="disabled")
        self.pb.configure(value=0)
        self.views.select(0)
        self._show_empty(True)
        self._set_busy(False)
        self.v_status.set("Lista vaciada. Tus archivos siguen intactos. Elige o arrastra otra carpeta y pulsa «Analizar».")
        self.e_folder.focus_set()

    def _poll(self):
        try:
            while True:
                msg = self.q.get_nowait()
                kind = msg[0]
                if kind == "log":
                    self._log(msg[1])
                elif kind == "status":
                    self.v_status.set(msg[1])
                elif kind == "progress":
                    self.pb.configure(maximum=max(msg[2], 1), value=msg[1])
                elif kind == "plan":
                    self._show_plan(msg[1])
                elif kind == "cover":
                    if msg[1] is self.sel_plan:
                        self._show_cover(msg[1], msg[2])
                    self._refresh_plan(msg[1])
                elif kind == "call":
                    msg[1]()
                elif kind == "paths":
                    self.receive_paths(msg[1])
                elif kind == "done":
                    self._set_busy(False)
                    if self._close_when_done:
                        self.on_close()
                        return
                    if msg[1]:
                        messagebox.showinfo(APP, msg[1])
                    if self._pending_paths:
                        paths, self._pending_paths = self._pending_paths, None
                        self.set_paths(paths, analyze=True)
        except queue.Empty:
            pass
        self.after(100, self._poll)

    # ------------------------------------------------------------ árbol
    def _track_row(self, t):
        base = os.path.basename(t.path)
        if not t.ok:
            return base, "", "no se pudo leer: " + t.error, ("warn",)
        note = ", ".join(sorted(k for k in t.changes if not k.startswith("musicbrainz_") and k != "originaldate"))
        if any(k.startswith("musicbrainz_") for k in t.changes):
            note = (note + ", " if note else "") + "IDs MusicBrainz"
        note = ("etiquetas: " + note) if note else ""
        extra = []
        if t.strip:
            extra.append("se borran todas las etiquetas y se reescriben")
        if t.remove_cover:
            extra.append("se quita la carátula")
        if extra:
            note = " · ".join([note] + extra if note else extra)
        samen = t.new_name == base
        edited = t.user or t.extra or t.strip or t.remove_cover or t.name_tpl
        tags = ("edited",) if edited else (() if (t.changes or not samen) else ("same",))
        return base, ("" if samen else t.new_name), note, tags

    def _show_plan(self, p):
        old = os.path.basename(p.folder)
        same = p.new_folder_name == old
        p.node = self.tree.insert("", "end", text="📁 " + old,
                                  values=("" if same else p.new_folder_name, album_note(p)),
                                  tags=("album",), open=False)
        self.item_plan[p.node] = (p, None)
        for t in p.tracks:
            base, new, note, tags = self._track_row(t)
            t.iid = self.tree.insert(p.node, "end", text=base, values=(new, note), tags=tags)
            self.item_plan[t.iid] = (p, t)
        self.view_plans.append(p)
        if self.views.index(self.views.select()) == 1:
            self.rebuild_flat()
        else:
            self._flat_dirty = True

    def _refresh_plan(self, p):
        if p.node and self.tree.exists(p.node):
            old = os.path.basename(p.folder)
            self.tree.item(p.node, values=("" if p.new_folder_name == old else p.new_folder_name, album_note(p)))
            for t in p.tracks:
                if t.iid and self.tree.exists(t.iid):
                    base, new, note, tags = self._track_row(t)
                    self.tree.item(t.iid, text=base, values=(new, note), tags=tags)
        for t in p.tracks:
            if t.fiid and self.flat.exists(t.fiid):
                stripe = ("stripe",) if self.flat.index(t.fiid) % 2 else ()
                self.flat.item(t.fiid, values=self.flat_values(p, t), tags=self.flat_tags(t) + stripe)

    # ------------------------------------------------------------ lista de archivos
    def flat_values(self, p, t):
        F = t.final if t.ok else {}
        base = os.path.basename(t.path)
        cov = "quitar" if t.remove_cover else ("sí" if (t.has_cover or (not p.mixed and p.cover_kind)) else "no")
        return (base, F.get("title", ""), F.get("artist", ""), F.get("album", ""), F.get("albumartist", ""),
                F.get("year", ""), F.get("track") or "", F.get("disc") or "", F.get("genre", ""),
                fmt_len(t.length) if t.length else "", t.bitrate or "", t.codec, cov,
                "" if t.new_name == base else t.new_name, os.path.basename(p.folder))

    def flat_tags(self, t):
        if t.user or t.extra or t.strip or t.remove_cover or t.name_tpl:
            return ("edited",)
        return ("changed",) if (t.changes or t.new_name != os.path.basename(t.path)) else ("same",)

    def _flat_match(self, p, t, terms):
        F = t.final if t.ok else {}
        for term in terms:
            neg = term.startswith("-")
            term = term[1:] if neg else term
            if ":" in term:
                k, v = term.split(":", 1)
                k = norm(k)
                if k == "sin" and norm(v) in ("caratula", "cover"):
                    ok = not t.has_cover and (p.mixed or not p.cover_kind)
                elif k in ("sin",):
                    ok = not str(F.get(FILTER_KEYS.get(norm(v), norm(v)), "") or "").strip()
                else:
                    field = FILTER_KEYS.get(k, k)
                    ok = norm(v) in norm(str(F.get(field, "") or ""))
            elif norm(term) == "cambios":
                ok = bool(t.changes or t.new_name != os.path.basename(t.path))
            else:
                hay = " ".join(str(x) for x in self.flat_values(p, t))
                ok = norm(term) in norm(hay)
            if ok == neg:
                return False
        return True

    def rebuild_flat(self):
        self._flat_dirty = False
        self.flat.delete(*self.flat.get_children())
        self.flat_map = {}
        terms = self.v_filter.get().split()
        rows = []
        for p in self.view_plans:
            for t in p.tracks:
                t.fiid = None
                if not terms or self._flat_match(p, t, terms):
                    rows.append((p, t))
        key, desc = self.flat_sort
        if key:
            idx = [c[0] for c in FLAT_COLS].index(key)

            def sk(r):
                v = self.flat_values(*r)[idx]
                if key in ("pista", "disco", "kbps", "anio"):
                    return (0, int(v) if str(v).isdigit() else 0, "")
                if key == "duracion":
                    return (0, r[1].length, "")
                return (1, 0, norm(str(v)))
            rows.sort(key=sk, reverse=desc)
        for n, (p, t) in enumerate(rows):
            tags = self.flat_tags(t) + (("stripe",) if n % 2 else ())
            t.fiid = self.flat.insert("", "end", values=self.flat_values(p, t), tags=tags)
            self.flat_map[t.fiid] = (p, t)
        total = sum(len(p.tracks) for p in self.view_plans)
        self.v_flatcount.set("" if not self.view_plans else
                             "%d de %d canciones" % (len(rows), total) if terms else "%d canciones" % total)

    def sort_flat(self, key):
        cur, desc = self.flat_sort
        self.flat_sort = (key, not desc if cur == key else False)
        for k, head, _, _ in FLAT_COLS:
            arrow = (" ▼" if self.flat_sort[1] else " ▲") if k == key else ""
            self.flat.heading(k, text=head + arrow)
        self.rebuild_flat()

    def on_view_change(self, _e=None):
        if self.views.index(self.views.select()) == 1 and self._flat_dirty:
            self.rebuild_flat()

    def on_flat_select(self, _e=None):
        sel = [i for i in self.flat.selection() if i in self.flat_map]
        self.sel_tracks = [self.flat_map[i][1] for i in sel if self.flat_map[i][1].ok]
        if not sel:
            self.sel_plan = None
            self._update_side_buttons()
            return
        p, t = self.flat_map[sel[0]]
        self.sel_plan = p
        self._update_side_buttons()
        self.load_editor()
        self.show_plan_cover(p, t)

    def on_flat_right_click(self, event):
        iid = self.flat.identify_row(event.y)
        if iid and iid not in self.flat.selection():
            self.flat.selection_set(iid)
        if iid:
            self.ctx.tk_popup(event.x_root, event.y_root)

    # ------------------------------------------------------------ selección
    def _selection(self):
        """Devuelve (planes, pistas) de la selección; un álbum seleccionado incluye sus pistas."""
        plans, tracks = [], []
        for iid in self.tree.selection():
            if iid not in self.item_plan:
                continue
            p, t = self.item_plan[iid]
            if p not in plans:
                plans.append(p)
            for x in ([t] if t else p.good()):
                if x and x.ok and x not in tracks:
                    tracks.append(x)
        return plans, tracks

    def _plans_of(self, tracks):
        out = []
        for p in self.plans:
            if any(t in tracks for t in p.tracks) and p not in out:
                out.append(p)
        return out

    def _refinalize(self, plans):
        for p in plans:
            finalize(p, self.plan_opts or self.opts(), self.st)
            self._refresh_plan(p)
        self.load_editor()

    def on_right_click(self, event):
        iid = self.tree.identify_row(event.y)
        if iid and iid not in self.tree.selection():
            self.tree.selection_set(iid)
        if iid:
            self.ctx.tk_popup(event.x_root, event.y_root)

    def on_select(self, _event=None):
        plans, tracks = self._selection()
        sel = self.tree.selection()
        self.sel_tracks = tracks
        if not plans:
            self.sel_plan = None
            self._update_side_buttons()
            return
        p, t = self.item_plan[sel[0]]
        self.sel_plan = p
        self._update_side_buttons()
        self.load_editor()
        self.show_plan_cover(p, t)

    def show_plan_cover(self, p, t=None):
        if p.mixed or (t is not None and t.remove_cover):  # carpeta mixta: carátula de la canción
            data = get_embedded_cover(t.path) if (t and t.ok and not t.remove_cover) else None
            self._show_cover(p, data, "incrustada en la canción" if data else
                             ("se quitará la carátula" if (t and t.remove_cover) else "carpeta mixta: elige una canción"))
            return
        if p.cover_data or p.cover_kind in ("local", "manual", "incrustada"):
            try:
                data = get_cover_bytes(p, self.st)
            except Exception:
                data = None
            self._show_cover(p, data)
        elif p.cover_kind.startswith("internet") and not p.cover_tried:
            self._show_cover(p, None, "Descargando carátula…")
            threading.Thread(target=self._fetch_cover, args=(p,), daemon=True).start()
        else:
            self._show_cover(p, None)

    # ------------------------------------------------------------ carátula
    def _fetch_cover(self, p):
        try:
            data = get_cover_bytes(p, self.st)
        except Exception:
            data = None
        self.q.put(("cover", p, data))

    def _show_cover(self, p, data, text=None):
        if not data:
            self.cover_label.configure(image=self._blank, text=text or "Sin carátula")
            self._photo = None
            self.v_cover_info.set(text or "No se encontró carátula para este álbum.")
            return
        src = COVER_LABELS.get(p.cover_kind, "") if not p.mixed else "incrustada en la canción"
        if ImageTk is None:
            self.cover_label.configure(image=self._blank, text="(vista previa no disponible)")
            self.v_cover_info.set("%s · %d KB" % (src, len(data) // 1024))
            return
        try:
            img = Image.open(io.BytesIO(data))
            w, h = img.size
            img = img.convert("RGB")
            img.thumbnail((self.preview, self.preview))
            self._photo = ImageTk.PhotoImage(img)
            self.cover_label.configure(image=self._photo, text="")
            extra = ""
            mx = int(self.st.get("cover_max_px") or 0)
            if mx and max(w, h) > mx:
                extra = "\nse reducirá a %d px al incrustarla" % mx
            self.v_cover_info.set("%s\n%d × %d px · %d KB%s" % (src, w, h, len(data) // 1024, extra))
        except Exception as e:
            self.cover_label.configure(image=self._blank, text="Imagen dañada")
            self.v_cover_info.set("No se pudo mostrar la imagen: %s" % e)

    def choose_cover(self):
        p = self.sel_plan
        if not p or p.mixed or not self.plans:
            return
        f = filedialog.askopenfilename(title="Elige la carátula", initialdir=p.folder,
                                       filetypes=[("Imágenes", "*.jpg *.jpeg *.png"), ("Todos", "*.*")])
        if not f:
            return
        try:
            with open(f, "rb") as fh:
                data = fh.read()
            if not (data[:3] == b"\xff\xd8\xff" or data[:8] == b"\x89PNG\r\n\x1a\n"):
                raise ValueError("solo se admiten imágenes JPG o PNG")
        except Exception as e:
            messagebox.showwarning(APP, "No se pudo usar esa imagen: %s" % e)
            return
        p.cover_kind, p.cover_path, p.cover_data, p.force_cover = "manual", f, data, True
        self._show_cover(p, data)
        self._refresh_plan(p)

    # ------------------------------------------------------------ editor de etiquetas
    def _final_value(self, t, k):
        v = t.final.get(k, "")
        return "" if v is None else str(v)

    def load_editor(self):
        tracks = [t for t in self.sel_tracks if t.final]
        self.edit_initial = {}
        if not tracks:
            for v in self.edit_vars.values():
                v.set("")
            self.v_edit_info.set("Selecciona una o varias canciones (o un álbum) para editar.")
            self.v_audio_info.set("")
            return
        for k, _ in EDIT_FIELDS:
            vals = {self._final_value(t, k) for t in tracks}
            val = vals.pop() if len(vals) == 1 else MIXED
            self.edit_vars[k].set(val)
            self.edit_initial[k] = val
        n = len(tracks)
        self.v_edit_info.set("Editando 1 canción: %s" % os.path.basename(tracks[0].path) if n == 1
                             else "Editando %d canciones a la vez." % n)
        if n == 1:
            t = tracks[0]
            ch = {1: "mono", 2: "estéreo"}.get(t.channels, "%d canales" % t.channels if t.channels else "")
            self.v_audio_info.set("%s · %s · %s kbps · %s Hz %s · %.1f MB" % (
                t.codec, fmt_len(t.length), t.bitrate or "?", t.samplerate or "?", ch, t.size / 1048576))
        else:
            tot = sum(t.length for t in tracks)
            self.v_audio_info.set("%d canciones · %s en total · %.1f MB" % (
                n, fmt_len(tot), sum(t.size for t in tracks) / 1048576))

    def save_edits(self):
        tracks = [t for t in self.sel_tracks if t.final]
        if not tracks:
            return
        changed = {k: self.edit_vars[k].get().strip() for k, _ in EDIT_FIELDS
                   if self.edit_vars[k].get().strip() != self.edit_initial.get(k, "") and
                   self.edit_vars[k].get().strip() != MIXED}
        if not changed:
            return
        for k in ("track", "disc", "year"):
            if changed.get(k) and not changed[k].isdigit():
                messagebox.showwarning(APP, "«%s» debe ser un número." % dict(EDIT_FIELDS)[k])
                return
        plans = self._plans_of(tracks)
        for p in plans:
            whole = set(p.good()) <= set(tracks) and not p.mixed
            for k, v in changed.items():
                if whole and k in ALBUM_LEVEL:
                    p.user[ALBUM_LEVEL[k]] = v
                    for t in p.good():
                        t.user.pop(k, None)
                    if k == "albumartist":
                        p.va = is_va(v)
                    continue
                for t in tracks:
                    if t in p.tracks:
                        self._set_user(t, k, v)
        self._refinalize(plans)

    @staticmethod
    def _set_user(t, k, v):
        if k in ("track", "disc"):
            v = str(v).strip()
            t.user[k] = int(v) if v.isdigit() else None
        else:
            t.user[k] = v

    # ------------------------------------------------------------ herramientas (estilo Mp3tag)
    def _need_tracks(self):
        if not self.plans:
            messagebox.showinfo(APP, "Primero analiza una carpeta.")
            return None
        if not self.sel_tracks:
            messagebox.showinfo(APP, "Selecciona en la lista las canciones (o álbumes) a modificar.")
            return None
        return list(self.sel_tracks)

    def tool_from_filename(self):
        tracks = self._need_tracks()
        if not tracks:
            return
        pat = simpledialog.askstring(
            "Nombre de archivo → Etiqueta",
            "Patrón del nombre del archivo (sin la extensión).\nCampos: %track% %artist% %title% %album% "
            "%albumartist% %year% %disc% %genre% %composer%\nUsa %dummy% para partes que se ignoran.\n\n"
            "Ejemplo: %track% - %artist% - %title%",
            initialvalue=self.st.get("last_pattern", "%track% - %artist% - %title%"), parent=self)
        if not pat:
            return
        self.st["last_pattern"] = pat
        rx = pattern_regex(pat)
        ok = 0
        for t in tracks:
            m = rx.match(os.path.splitext(os.path.basename(t.path))[0])
            if not m:
                continue
            ok += 1
            for k, v in m.groupdict().items():
                if k in ("title", "artist", "album", "albumartist", "year", "genre", "composer", "track", "disc"):
                    self._set_user(t, k, v.strip())
        self._refinalize(self._plans_of(tracks))
        self.v_status.set("Etiquetas tomadas del nombre en %d de %d canciones." % (ok, len(tracks)))

    def tool_tag_to_name(self):
        tracks = self._need_tracks()
        if not tracks:
            return
        fmt = simpledialog.askstring(
            "Etiqueta → Nombre de archivo",
            "Formato del nombre (sin extensión) para las %d canciones seleccionadas.\n"
            "Campos: %%artist%% %%title%% %%track%% %%album%% %%year%% %%disc%% %%genre%% %%albumartist%%\n"
            "Funciones: $num(%%track%%,2)  $upper(x)  $if(c,a,b)  …   [opcional]\n"
            "Déjalo vacío para volver a la plantilla general." % len(tracks),
            initialvalue=self.st.get("last_name_tpl", "%artist% - %track% - %title%"), parent=self)
        if fmt is None:
            return
        fmt = fmt.strip()
        if fmt:
            self.st["last_name_tpl"] = fmt
        for t in tracks:
            t.name_tpl = fmt or None
        self._refinalize(self._plans_of(tracks))

    def tool_tag_to_tag(self):
        tracks = self._need_tracks()
        if not tracks:
            return
        dlg = FormatDialog(self, "Etiqueta → Etiqueta", "Campo a escribir:", TAG_FIELD_CHOICES,
                           self.st.get("last_tag_tpl", "%title%"),
                           "Formato. Ejemplos:  %title% (%year%)    $caps(%artist%)    %artist% feat. %composer%\n"
                           "Campos: %artist% %title% %album% %albumartist% %track% %disc% %year% %genre% "
                           "%composer% %comment% %filename% %folder%")
        if not dlg.result:
            return
        field, fmt = dlg.result
        self.st["last_tag_tpl"] = fmt
        for t in tracks:
            self._set_user(t, field, render(fmt, track_vals(t), filename=False))
        self._refinalize(self._plans_of(tracks))

    def tool_text_to_tags(self):
        tracks = self._need_tracks()
        if not tracks:
            return
        dlg = TextDialog(self, "Texto → Etiquetas", TAG_FIELD_CHOICES,
                         "Pega una línea por canción, en el mismo orden de la lista (%d canciones seleccionadas)."
                         % len(tracks), [os.path.basename(t.path) for t in tracks])
        if not dlg.result:
            return
        field, lines = dlg.result
        for t, line in zip(tracks, lines):
            self._set_user(t, field, line.strip())
        self._refinalize(self._plans_of(tracks))
        self.v_status.set("Asignadas %d líneas al campo %s." % (min(len(lines), len(tracks)),
                                                               dict(TAG_FIELD_CHOICES)[field]))

    def tool_case(self):
        tracks = self._need_tracks()
        if not tracks:
            return
        dlg = OptionDialog(self, "Mayúsculas y minúsculas",
                           [("Campos", ["Título", "Título y artista", "Título, artista y álbum",
                                        "Todos los campos de texto"]),
                            ("Formato", ["Cada Palabra Con Mayúscula", "Cada palabra, salvo artículos (de, la, the…)",
                                         "Solo la primera letra", "TODO EN MAYÚSCULAS", "todo en minúsculas"])])
        if not dlg.result:
            return
        fields = [["title"], ["title", "artist"], ["title", "artist", "album"],
                  ["title", "artist", "album", "albumartist", "genre", "composer"]][dlg.result[0]]
        mode = ["title", "title_smart", "sentence", "upper", "lower"][dlg.result[1]]
        for t in tracks:
            for k in fields:
                t.user[k] = change_case(self._final_value(t, k), mode)
        self._refinalize(self._plans_of(tracks))

    def tool_replace(self):
        tracks = self._need_tracks()
        if not tracks:
            return
        dlg = ReplaceDialog(self)
        if not dlg.result:
            return
        field, find, repl, regex, icase = dlg.result
        fields = ["title", "artist", "album", "albumartist", "genre", "composer", "comment"] if field == "*" else [field]
        if regex:
            try:
                rx = re.compile(find, re.I if icase else 0)
            except re.error as e:
                messagebox.showwarning(APP, "La expresión regular no es válida: %s" % e)
                return
        n = 0
        for t in tracks:
            for k in fields:
                v = self._final_value(t, k)
                if regex:
                    nv = rx.sub(repl, v)
                elif icase:
                    nv = re.sub(re.escape(find), lambda m: repl, v, flags=re.I)
                else:
                    nv = v.replace(find, repl)
                if nv != v:
                    t.user[k] = nv
                    n += 1
        self._refinalize(self._plans_of(tracks))
        self.v_status.set("Reemplazos hechos: %d." % n)

    def tool_autonumber(self):
        tracks = self._need_tracks()
        if not tracks:
            return
        dlg = AutoNumberDialog(self)
        if not dlg.result:
            return
        start, per_folder = dlg.result
        if per_folder:
            for p in self._plans_of(tracks):
                for i, t in enumerate([t for t in tracks if t in p.tracks], start):
                    t.user["track"] = i
        else:
            for i, t in enumerate(tracks, start):
                t.user["track"] = i
        self._refinalize(self._plans_of(tracks))

    def tool_remove_fields(self):
        tracks = self._need_tracks()
        if not tracks:
            return
        dlg = RemoveFieldsDialog(self)
        if not dlg.result:
            return
        fields, others = dlg.result
        for t in tracks:
            for k in fields:
                self._set_user(t, k, "")
            for k in others:
                t.extra[k] = None
        self._refinalize(self._plans_of(tracks))

    def tool_extended(self):
        tracks = self._need_tracks()
        if not tracks:
            return
        if len(tracks) > 1:
            messagebox.showinfo(APP, "Las etiquetas extendidas se editan de a una canción. Selecciona solo una.")
            return
        t = tracks[0]
        dlg = ExtendedDialog(self, t)
        if dlg.result is None:
            return
        t.extra = dlg.result
        self._refinalize(self._plans_of(tracks))

    def tool_mark_va(self):
        tracks = self._need_tracks()
        if not tracks:
            return
        for p in self._plans_of(tracks):
            if not p.mixed:
                p.va = True
                p.user["artist"] = self.st["va_name"]
        self._refinalize(self._plans_of(tracks))

    def tool_strip(self):
        tracks = self._need_tracks()
        if not tracks:
            return
        if not messagebox.askyesno(APP, "Al aplicar se borrarán TODAS las etiquetas de %d canciones (incluidos "
                                        "letras, ReplayGain, calificaciones, ID3v1 y carátulas) y se volverán a "
                                        "escribir solo los datos de la vista previa y la carátula del álbum.\n\n"
                                        "Antes se guarda una copia de cada archivo para poder deshacerlo.\n¿Marcar?" % len(tracks)):
            return
        for t in tracks:
            t.strip = True
        self._refinalize(self._plans_of(tracks))

    def tool_remove_cover(self):
        tracks = self._need_tracks()
        if not tracks:
            return
        for t in tracks:
            t.remove_cover = True
        self._refinalize(self._plans_of(tracks))

    def tool_export_cover(self):
        p = self.sel_plan
        if not p or not self.plans:
            messagebox.showinfo(APP, "Selecciona un álbum o una canción.")
            return
        t = self.sel_tracks[0] if self.sel_tracks else None
        try:
            data = get_embedded_cover(t.path) if (p.mixed and t) else get_cover_bytes(p, self.st)
        except Exception:
            data = None
        if not data:
            messagebox.showinfo(APP, "Ese álbum no tiene carátula para exportar.")
            return
        ext = ".png" if image_mime(data) == "image/png" else ".jpg"
        f = filedialog.asksaveasfilename(title="Guardar carátula", initialdir=p.folder, defaultextension=ext,
                                         initialfile="cover" + ext, filetypes=[("Imagen", "*" + ext)])
        if f:
            with open(f, "wb") as fh:
                fh.write(data)
            self.v_status.set("Carátula guardada: %s" % f)

    def tool_reset(self):
        tracks = self._need_tracks()
        if not tracks:
            return
        for p in self._plans_of(tracks):
            p.user = {}
            for t in p.tracks:
                if t in tracks:
                    t.user, t.extra, t.strip, t.remove_cover, t.name_tpl = {}, {}, False, False, None
        self._refinalize(self._plans_of(tracks))

    # ------------------------------------------------------------ MusicBrainz manual
    def choose_release_dialog(self):
        p = self.sel_plan
        if not p or p.mixed or not self.plans:
            messagebox.showinfo(APP, "Selecciona un álbum de la lista (después de analizar).")
            return
        ReleaseDialog(self, p)

    def drop_release(self):
        p = self.sel_plan
        if not p or p.mixed or not self.plans:
            return
        set_release(p, None, self.plan_opts, self.st)
        self._refinalize([p])
        self.show_plan_cover(p)

    def use_release(self, p, cand):
        """cand: dict de candidato (MusicBrainz o gnudb) o id de MusicBrainz."""
        if isinstance(cand, str):
            cand = {"src": "mb", "id": cand}
        gn = cand.get("src") == "gnudb"
        self.v_status.set("Descargando la edición elegida de %s…" % ("gnudb" if gn else "MusicBrainz"))

        def work():
            _net_down[0] = ""   # búsqueda a mano: se vuelve a intentar aunque antes no hubiera conexión
            try:
                mb = gnudb_read(cand["categ"], cand["discid"], self.st) if gn else mb_release(cand["id"], self.st)
            except Exception as e:
                msg = str(e)
                self.q.put(("call", lambda: messagebox.showwarning(APP, "No se pudo obtener la edición: %s" % msg)))
                return

            def done():
                if p not in self.plans:   # la lista se limpió o ya se aplicó mientras se descargaba
                    return
                set_release(p, mb, self.plan_opts, self.st, forced=True)
                self._refinalize([p])
                self.v_status.set("Edición aplicada a «%s» (%s)." % (mb["album"], mb.get("source", "")))
                if p is self.sel_plan:
                    self.show_plan_cover(p)
            self.q.put(("call", done))
        threading.Thread(target=work, daemon=True).start()

    # ------------------------------------------------------------ configuración y exportar
    def settings_dialog(self):
        dlg = SettingsDialog(self, self.st)
        if dlg.result:
            self.st.update(dlg.result)
            save_settings(self.st)
            for p in self.plans:
                finalize(p, self.plan_opts or self.opts(), self.st)
                self._refresh_plan(p)
            self.load_editor()

    def export_html(self):
        if not self.view_plans:
            messagebox.showinfo(APP, "Primero analiza una carpeta.")
            return
        f = filedialog.asksaveasfilename(title="Exportar lista HTML", defaultextension=".html",
                                         filetypes=[("Página web", "*.html")], initialfile="lista_musica.html")
        if not f:
            return
        import html as _h
        rows = []
        tot = 0.0
        for p in self.view_plans:
            rows.append('<tr class="alb"><td colspan="7">%s</td></tr>' % _h.escape(
                p.new_folder_name if not p.mixed else os.path.basename(p.folder)))
            for t in p.good():
                F = t.final
                tot += t.length
                rows.append("<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>" % (
                    F.get("track") or "", _h.escape(F.get("artist", "")), _h.escape(F.get("title", "")),
                    _h.escape(F.get("album", "")), F.get("year", ""), _h.escape(F.get("genre", "")),
                    fmt_len(t.length)))
        n = sum(len(p.good()) for p in self.view_plans)
        page = ("<!doctype html><html lang='es'><head><meta charset='utf-8'><title>Lista de música</title><style>"
                "body{font-family:Segoe UI,Arial,sans-serif;margin:24px;color:#222}table{border-collapse:collapse;"
                "width:100%%}td,th{padding:4px 8px;border-bottom:1px solid #ddd;text-align:left}th{background:#205ca8;"
                "color:#fff}tr.alb td{background:#eef3fa;font-weight:600;padding-top:12px}</style></head><body>"
                "<h1>Lista de música</h1><p>%d canciones · %s · generado por %s v%s</p><table><tr><th>#</th>"
                "<th>Artista</th><th>Título</th><th>Álbum</th><th>Año</th><th>Género</th><th>Duración</th></tr>%s"
                "</table></body></html>") % (n, fmt_len(tot), APP, VERSION, "".join(rows))
        with open(f, "w", encoding="utf-8") as fh:
            fh.write(page)
        self.v_status.set("Lista exportada: %s" % f)

    def export_m3u(self):
        tracks = self._need_tracks()
        if not tracks:
            return
        f = filedialog.asksaveasfilename(title="Guardar lista de reproducción", defaultextension=".m3u8",
                                         filetypes=[("Lista M3U", "*.m3u8 *.m3u")], initialfile="lista.m3u8")
        if not f:
            return
        with open(f, "w", encoding="utf-8") as fh:
            fh.write("#EXTM3U\n")
            for t in tracks:
                fh.write("#EXTINF:%d,%s - %s\n%s\n" % (int(t.length), t.final.get("artist", ""),
                                                       t.final.get("title", ""), t.path))
        self.v_status.set("Lista de reproducción guardada (%d canciones). Usa las rutas actuales: créala después "
                          "de aplicar si vas a renombrar." % len(tracks))

    def export_csv(self):
        if not self.plans:
            messagebox.showinfo(APP, "Primero analiza una carpeta.")
            return
        f = filedialog.asksaveasfilename(title="Exportar lista", defaultextension=".csv",
                                         filetypes=[("CSV (Excel)", "*.csv")], initialfile="lista_musica.csv")
        if not f:
            return
        cols = ["Carpeta", "Carpeta nueva", "Archivo", "Archivo nuevo", "Pista", "Disco", "Artista", "Título",
                "Álbum", "Artista del álbum", "Año", "Género", "Compositor", "Origen de datos"]
        with open(f, "w", newline="", encoding="utf-8-sig") as fh:
            w = csv.writer(fh, delimiter=";")
            w.writerow(cols)
            for p in self.plans:
                for t in p.good():
                    F = t.final
                    w.writerow([p.folder, p.new_folder_name, os.path.basename(t.path), t.new_name,
                                F.get("track") or "", F.get("disc") or "", F.get("artist", ""), F.get("title", ""),
                                F.get("album", ""), F.get("albumartist", ""), F.get("year", ""),
                                F.get("genre", ""), F.get("composer", ""), p.source])
        self.v_status.set("Lista exportada: %s" % f)

    # ------------------------------------------------------------ acciones
    def analyze(self):
        if self.busy:
            return
        roots = self.roots()
        bad = [r for r in roots if not (os.path.isdir(r) or os.path.isfile(r))]
        if not roots or bad:
            messagebox.showwarning(APP, "Elige una carpeta válida." + ("\n\nNo existe: " + bad[0] if bad else ""))
            return
        self._show_empty(False)
        self.tree.delete(*self.tree.get_children())
        self.item_plan, self.plans, self.sel_plan, self.sel_tracks = {}, [], None, []
        self.view_plans = []
        self.flat.delete(*self.flat.get_children())
        self.flat_map = {}
        self.v_flatcount.set("")
        _gn_logged.clear()
        _net_down[0] = ""
        self.load_editor()
        self._show_cover(AlbumPlan(""), None, "Selecciona un álbum para ver su carátula.")
        self.st.update(self.opts())
        save_settings(self.st)
        self._set_busy(True, "analyze")
        opts = self.opts()
        threading.Thread(target=self._analyze_worker, args=(roots, opts, dict(self.st)), daemon=True).start()

    def _analyze_worker(self, roots, opts, st):
        try:
            self.q.put(("status", "Buscando archivos de música…"))
            folders = scan(roots, self.stop_ev)
            plans = []
            for i, (folder, files, partial) in enumerate(folders, 1):
                if self.stop_ev.is_set():
                    self.log("Análisis detenido: %d de %d carpetas." % (i - 1, len(folders)))
                    break
                self.q.put(("status", "Analizando %d de %d: %s" % (i, len(folders), os.path.basename(folder))))
                self.q.put(("progress", i - 1, len(folders)))
                try:
                    p = analyze_folder(folder, files, opts, st, self.log, partial)
                    plans.append(p)
                    self.q.put(("plan", p))
                except Exception as e:
                    self.log("Error al analizar %s: %s" % (folder, e))
            self.plans = plans
            self.plan_opts = opts
            ntr = sum(len(p.tracks) for p in plans)
            nch = sum(1 for p in plans for t in p.good()
                      if t.changes or t.new_name != os.path.basename(t.path))
            nbad = sum(1 for p in plans for t in p.tracks if not t.ok)
            nocov = sum(1 for p in plans if not p.mixed and not p.cover_kind)
            self.q.put(("progress", len(folders), len(folders)))
            parts = ["%d carpetas" % len(plans), "%d canciones" % ntr, "%d con cambios" % nch]
            if nocov:
                parts.append("%d álbumes sin carátula" % nocov)
            if nbad:
                parts.append("%d sin leer" % nbad)
            stopped = self.stop_ev.is_set()
            self.q.put(("status", ("Análisis detenido" if stopped else "Análisis listo") + ": " + " · ".join(parts) +
                        ". Revisa, edita si quieres y pulsa «Aplicar cambios»."))
            if not plans:
                self.q.put(("call", lambda: self._show_empty(True)))
            self.q.put(("done", None if plans or stopped else
                        "No se encontraron archivos MP3, FLAC, M4A, OGG u OPUS ahí."))
        except Exception as e:
            self.log("Error: %s" % e)
            self.q.put(("done", "Ocurrió un error: %s" % e))

    def apply(self):
        if not self.plans:
            return
        n = sum(len(p.tracks) for p in self.plans)
        if not messagebox.askyesno(APP, "Se modificarán %d canciones en %d carpetas.\n\n"
                                        "Podrás deshacer los nombres y las etiquetas con «Deshacer última "
                                        "aplicación». «Quitar todas las etiquetas» y «Quitar la carátula» "
                                        "también se pueden deshacer (se guarda una copia de cada archivo). Las "
                                        "carátulas que se incrustan no se quitan al deshacer.\n¿Continuar?"
                                   % (n, len(self.plans))):
            return
        plans, self.plans = self.plans, []
        self.sel_tracks, self.sel_plan = [], None
        self._set_busy(True, "apply")
        threading.Thread(target=self._apply_worker, args=(plans, self.plan_opts, dict(self.st)), daemon=True).start()

    def _apply_worker(self, plans, opts, st):
        actions, errors, done = [], 0, 0
        undo_path = new_undo_path()
        try:
            for i, p in enumerate(plans, 1):
                if self.stop_ev.is_set():
                    self.log("Detenido: quedaron sin aplicar %d carpetas." % (len(plans) - i + 1))
                    break
                self.q.put(("status", "Aplicando %d de %d: %s" % (i, len(plans), os.path.basename(p.folder))))
                self.q.put(("progress", i - 1, len(plans)))
                self.log("» " + os.path.basename(p.folder))
                try:
                    errors += apply_album(p, opts, st, actions, self.log)
                finally:
                    save_undo(actions, undo_path)   # después de cada álbum
                done += 1
        finally:
            save_undo(actions, undo_path)
            nren = sum(1 for a in actions if a["t"] == "ren")
            ntag = sum(1 for a in actions if a["t"] == "tags")
            self.q.put(("progress", len(plans), len(plans)))
            msg = ("%s %d carpetas procesadas, %d canciones con etiquetas nuevas, %d elementos renombrados, "
                   "%d errores." % ("Detenido." if self.stop_ev.is_set() else "Listo.", done, ntag, nren, errors))
            self.q.put(("status", msg))
            self.log(msg)
            self.q.put(("done", msg + ("\n\nRevisa el registro para ver los errores." if errors else "")))

    def undo(self):
        path = last_undo()
        if not path:
            messagebox.showinfo(APP, "No hay nada que deshacer.")
            return
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        acts = data.get("acciones") or [dict(r, t="ren") for r in data.get("renombres", [])]
        if not messagebox.askyesno(APP, "Se deshará lo aplicado el %s (%d acciones: nombres, etiquetas de texto "
                                        "y archivos creados).\nLas carátulas incrustadas no se revierten.\n¿Continuar?"
                                   % (data.get("fecha", "")[:16].replace("T", " "), len(acts))):
            return
        self._set_busy(True, "undo")
        threading.Thread(target=self._undo_worker, args=(path, acts, dict(self.st)), daemon=True).start()

    def _undo_worker(self, path, acts, st):
        ok, bad = undo_actions(acts, st, self.log)
        try:
            os.replace(path, path.replace("deshacer_", "deshecho_"))
        except OSError:
            pass
        msg = "Deshecho: %d acciones revertidas, %d no se pudieron revertir." % (ok, bad)
        self.q.put(("status", msg))
        self.q.put(("done", msg))


# --------------------------------------------------------------------------
# Ventanas auxiliares
# --------------------------------------------------------------------------
class Dialog(tk.Toplevel):
    def __init__(self, parent, title):
        super().__init__(parent)
        self.withdraw()
        self.title(title)
        self.transient(parent)
        self.result = None
        try:
            self.iconbitmap(resource("icono.ico"))
        except Exception:
            pass
        self.body = ttk.Frame(self, padding=12)
        self.body.pack(fill="both", expand=True)

    def run(self, parent):
        self.update_idletasks()
        x = parent.winfo_rootx() + max(0, (parent.winfo_width() - self.winfo_reqwidth()) // 2)
        y = parent.winfo_rooty() + max(0, (parent.winfo_height() - self.winfo_reqheight()) // 3)
        self.geometry("+%d+%d" % (x, y))
        self.deiconify()
        self.grab_set()
        self.bind("<Escape>", lambda e: self.destroy())
        parent.wait_window(self)

    def buttons(self, ok_text="Aceptar"):
        f = ttk.Frame(self, padding=(12, 0, 12, 12))
        f.pack(fill="x")
        ttk.Button(f, text="Cancelar", command=self.destroy).pack(side="right")
        ttk.Button(f, text=ok_text, command=self.ok, style="Accent.TButton").pack(side="right", padx=6)
        return f


class OptionDialog(Dialog):
    def __init__(self, parent, title, groups):
        super().__init__(parent, title)
        self.vars = []
        for r, (label, options) in enumerate(groups):
            ttk.Label(self.body, text=label + ":").grid(row=r, column=0, sticky="e", padx=(0, 6), pady=4)
            cb = ttk.Combobox(self.body, values=options, state="readonly", width=44)
            cb.current(0)
            cb.grid(row=r, column=1, sticky="we", pady=4)
            self.vars.append(cb)
        self.buttons()
        self.run(parent)

    def ok(self):
        self.result = [cb.current() for cb in self.vars]
        self.destroy()


class ReplaceDialog(Dialog):
    FIELDS = [("Todos los campos de texto", "*"), ("Título", "title"), ("Artista", "artist"), ("Álbum", "album"),
              ("Artista del álbum", "albumartist"), ("Género", "genre"), ("Compositor", "composer"),
              ("Comentario", "comment")]

    def __init__(self, parent):
        super().__init__(parent, "Reemplazar texto")
        ttk.Label(self.body, text="Campo:").grid(row=0, column=0, sticky="e", padx=(0, 6), pady=4)
        self.cb = ttk.Combobox(self.body, values=[f[0] for f in self.FIELDS], state="readonly", width=34)
        self.cb.current(0)
        self.cb.grid(row=0, column=1, pady=4, sticky="we")
        self.v_find, self.v_repl = tk.StringVar(), tk.StringVar()
        self.v_regex, self.v_icase = tk.BooleanVar(), tk.BooleanVar()
        ttk.Label(self.body, text="Buscar:").grid(row=1, column=0, sticky="e", padx=(0, 6), pady=4)
        e = ttk.Entry(self.body, textvariable=self.v_find, width=36)
        e.grid(row=1, column=1, pady=4, sticky="we")
        ttk.Label(self.body, text="Reemplazar por:").grid(row=2, column=0, sticky="e", padx=(0, 6), pady=4)
        ttk.Entry(self.body, textvariable=self.v_repl, width=36).grid(row=2, column=1, pady=4, sticky="we")
        ttk.Checkbutton(self.body, text="Usar expresión regular (en el reemplazo, \\1 \\2… son los grupos)",
                        variable=self.v_regex).grid(row=3, column=1, sticky="w")
        ttk.Checkbutton(self.body, text="No distinguir mayúsculas", variable=self.v_icase).grid(
            row=4, column=1, sticky="w")
        self.buttons("Reemplazar")
        e.focus_set()
        self.run(parent)

    def ok(self):
        if not self.v_find.get():
            return
        self.result = (self.FIELDS[self.cb.current()][1], self.v_find.get(), self.v_repl.get(),
                       self.v_regex.get(), self.v_icase.get())
        self.destroy()


class FormatDialog(Dialog):
    def __init__(self, parent, title, field_label, choices, initial, help_text):
        super().__init__(parent, title)
        self.choices = choices
        ttk.Label(self.body, text=field_label).grid(row=0, column=0, sticky="e", padx=(0, 6), pady=4)
        self.cb = ttk.Combobox(self.body, values=[c[1] for c in choices], state="readonly", width=24)
        self.cb.current(0)
        self.cb.grid(row=0, column=1, sticky="w", pady=4)
        ttk.Label(self.body, text="Formato:").grid(row=1, column=0, sticky="e", padx=(0, 6), pady=4)
        self.v = tk.StringVar(value=initial)
        e = ttk.Entry(self.body, textvariable=self.v, width=60)
        e.grid(row=1, column=1, sticky="we", pady=4)
        ttk.Label(self.body, text=help_text + "\nFunciones: " + TEMPLATE_FUNCS, wraplength=560,
                  foreground="#555555", justify="left").grid(row=2, column=0, columnspan=2, sticky="w", pady=(6, 0))
        self.buttons()
        e.focus_set()
        self.run(parent)

    def ok(self):
        self.result = (self.choices[self.cb.current()][0], self.v.get())
        self.destroy()


class TextDialog(Dialog):
    def __init__(self, parent, title, choices, help_text, names):
        super().__init__(parent, title)
        self.choices = choices
        top = ttk.Frame(self.body)
        top.pack(fill="x")
        ttk.Label(top, text="Campo:").pack(side="left")
        self.cb = ttk.Combobox(top, values=[c[1] for c in choices], state="readonly", width=24)
        self.cb.current(0)
        self.cb.pack(side="left", padx=6)
        ttk.Label(self.body, text=help_text, foreground="#555555").pack(fill="x", pady=(6, 2))
        pan = ttk.Frame(self.body)
        pan.pack(fill="both", expand=True)
        ref = tk.Text(pan, width=40, height=16, font=("Consolas", 9), background="#f3f3f3")
        ref.insert("1.0", "\n".join(names))
        ref.configure(state="disabled")
        ref.pack(side="left", fill="both", expand=True)
        self.txt = tk.Text(pan, width=50, height=16, font=("Consolas", 9))
        self.txt.pack(side="left", fill="both", expand=True, padx=(6, 0))
        self.buttons("Asignar")
        self.txt.focus_set()
        self.run(parent)

    def ok(self):
        lines = self.txt.get("1.0", "end").rstrip("\n").split("\n")
        if not any(l.strip() for l in lines):
            return
        self.result = (self.choices[self.cb.current()][0], lines)
        self.destroy()


class AutoNumberDialog(Dialog):
    def __init__(self, parent):
        super().__init__(parent, "Numerar pistas")
        ttk.Label(self.body, text="Empezar en:").grid(row=0, column=0, sticky="e", padx=(0, 6), pady=4)
        self.v_start = tk.StringVar(value="1")
        ttk.Spinbox(self.body, from_=0, to=999, textvariable=self.v_start, width=6).grid(row=0, column=1, sticky="w")
        self.v_per = tk.BooleanVar(value=True)
        ttk.Checkbutton(self.body, text="Volver a empezar en cada carpeta", variable=self.v_per).grid(
            row=1, column=1, sticky="w", pady=4)
        ttk.Label(self.body, text="Se numera en el orden en que aparecen en la lista\n(en «Lista de archivos» "
                                  "puedes ordenar por cualquier columna).", foreground="#555555").grid(
            row=2, column=0, columnspan=2, sticky="w")
        self.buttons("Numerar")
        self.run(parent)

    def ok(self):
        try:
            start = int(self.v_start.get())
        except ValueError:
            start = 1
        self.result = (start, self.v_per.get())
        self.destroy()


class RemoveFieldsDialog(Dialog):
    def __init__(self, parent):
        super().__init__(parent, "Borrar campos")
        ttk.Label(self.body, text="Marca los campos que se borrarán al aplicar:").grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 6))
        self.vars = {}
        for i, (k, lab) in enumerate(TAG_FIELD_CHOICES):
            self.vars[k] = tk.BooleanVar(value=k in ("comment",))
            ttk.Checkbutton(self.body, text=lab, variable=self.vars[k]).grid(row=1 + i // 2, column=i % 2,
                                                                             sticky="w", padx=4)
        r = 2 + len(TAG_FIELD_CHOICES) // 2
        ttk.Label(self.body, text="Otros campos (separados por coma), p. ej.: encodedby, website, lyricist").grid(
            row=r, column=0, columnspan=2, sticky="w", pady=(8, 2))
        self.v_other = tk.StringVar()
        ttk.Entry(self.body, textvariable=self.v_other, width=50).grid(row=r + 1, column=0, columnspan=2, sticky="we")
        self.buttons("Borrar")
        self.run(parent)

    def ok(self):
        fields = [k for k, v in self.vars.items() if v.get()]
        others = [x.strip().lower() for x in self.v_other.get().split(",") if x.strip()]
        if not fields and not others:
            return
        self.result = (fields, others)
        self.destroy()


class ExtendedDialog(Dialog):
    """Todos los campos del archivo, como las «Etiquetas extendidas» de Mp3tag."""
    HIDE = {"metadata_block_picture", "coverart", "coverartmime"}

    def __init__(self, app, track):
        super().__init__(app, "Etiquetas extendidas")
        self.track = track
        self.geometry("640x460")
        ttk.Label(self.body, text=os.path.basename(track.path), font=("Segoe UI", 9, "bold")).pack(anchor="w")
        ttk.Label(self.body, text="Doble clic para editar. Los cambios se escriben al pulsar «Aplicar cambios». "
                                  "Algunos campos no existen en todos los formatos (p. ej. MP3/M4A tienen una lista fija).",
                  foreground="#555555", wraplength=600).pack(anchor="w", pady=(2, 6))
        self.tv = ttk.Treeview(self.body, columns=("campo", "valor"), show="headings", height=14)
        self.tv.heading("campo", text="Campo")
        self.tv.heading("valor", text="Valor")
        self.tv.column("campo", width=200)
        self.tv.column("valor", width=400)
        self.tv.pack(fill="both", expand=True)
        self.tv.bind("<Double-1>", lambda e: self.edit())
        bf = ttk.Frame(self.body)
        bf.pack(fill="x", pady=(6, 0))
        ttk.Button(bf, text="Agregar campo…", command=self.add).pack(side="left")
        ttk.Button(bf, text="Editar…", command=self.edit).pack(side="left", padx=6)
        ttk.Button(bf, text="Borrar", command=self.delete).pack(side="left")
        self.values = {}
        try:
            f = mutagen.File(track.path, easy=True)
            for k in sorted((f.tags or {}).keys()):
                if k in self.HIDE:
                    continue
                try:
                    self.values[k] = "; ".join(str(x) for x in f.tags[k])
                except Exception:
                    pass
        except Exception:
            pass
        self.original = dict(self.values)
        self.changes = dict(track.extra)
        for k, v in self.changes.items():
            if v is None:
                self.values.pop(k, None)
            else:
                self.values[k] = v
        self.fill()
        self.buttons("Guardar en la vista previa")
        self.run(app)

    def fill(self):
        self.tv.delete(*self.tv.get_children())
        for k in sorted(self.values):
            mark = " *" if k in self.changes else ""
            self.tv.insert("", "end", iid=k, values=(k + mark, self.values[k]))

    def _ask(self, key=None):
        k = key or simpledialog.askstring("Agregar campo", "Nombre del campo (p. ej. lyricist, website, mood, "
                                                           "encodedby, isrc, bpm):", parent=self)
        if not k:
            return
        k = k.strip().lower()
        v = simpledialog.askstring("Valor", "Valor de «%s»:" % k, initialvalue=self.values.get(k, ""), parent=self)
        if v is None:
            return
        self.values[k] = v
        self.changes[k] = v
        self.fill()

    def add(self):
        self._ask()

    def edit(self):
        sel = self.tv.selection()
        if sel:
            self._ask(sel[0])

    def delete(self):
        for k in self.tv.selection():
            self.values.pop(k, None)
            if k in self.original:
                self.changes[k] = None
            else:
                self.changes.pop(k, None)
        self.fill()

    def ok(self):
        self.result = {k: v for k, v in self.changes.items() if not (v is None and k not in self.original)}
        self.destroy()


class ReleaseDialog(Dialog):
    SOURCES = ["MusicBrainz", "gnudb (búsqueda por texto)", "gnudb (por duración de las pistas)"]

    def __init__(self, app, plan):
        super().__init__(app, "Elegir edición del álbum")
        self.app, self.plan = app, plan
        self.geometry("900x480")
        top = ttk.Frame(self.body)
        top.pack(fill="x")
        ttk.Label(top, text="Fuente:").pack(side="left")
        self.cb = ttk.Combobox(top, values=self.SOURCES, state="readonly", width=32)
        self.cb.current(0)
        self.cb.pack(side="left", padx=4)
        self.cb.bind("<<ComboboxSelected>>", lambda e: self.search())
        self.v_artist = tk.StringVar(value=plan.search_artist or plan.artist)
        self.v_album = tk.StringVar(value=plan.search_album or plan.album)
        ttk.Label(top, text="Artista:").pack(side="left", padx=(8, 0))
        ttk.Entry(top, textvariable=self.v_artist, width=22).pack(side="left", padx=4)
        ttk.Label(top, text="Álbum:").pack(side="left", padx=(6, 0))
        ttk.Entry(top, textvariable=self.v_album, width=26).pack(side="left", padx=4)
        ttk.Button(top, text="Buscar", command=self.search).pack(side="left", padx=6)
        ttk.Label(self.body, text="Carpeta: %s  (%d canciones)" % (os.path.basename(plan.folder), len(plan.good())),
                  foreground="#555555").pack(fill="x", pady=(6, 2))
        cols = ("titulo", "artista", "fecha", "pais", "formato", "pistas", "estado", "punt")
        self.tv = ttk.Treeview(self.body, columns=cols, show="headings", height=12)
        for c, (h, w) in zip(cols, [("Título", 220), ("Artista", 160), ("Fecha", 80), ("País", 45),
                                    ("Formato", 120), ("Pistas", 50), ("Estado/Categ.", 90), ("Coincid.", 60)]):
            self.tv.heading(c, text=h)
            self.tv.column(c, width=w, anchor="w")
        self.tv.pack(fill="both", expand=True)
        self.tv.bind("<Double-1>", lambda e: self.ok())
        self.v_msg = tk.StringVar()
        ttk.Label(self.body, textvariable=self.v_msg, foreground="#555555", wraplength=860).pack(fill="x", pady=(4, 0))
        self.buttons("Usar esta edición")
        self.cands = []
        if plan.candidates:
            self.fill(plan.candidates)
        else:
            self.after(100, self.search)
        self.run(app)

    def fill(self, cands):
        self.cands = cands
        self.tv.delete(*self.tv.get_children())
        cur = self.plan.mb.get("id") if self.plan.mb else None
        for i, c in enumerate(cands):
            iid = self.tv.insert("", "end", iid=str(i), values=(c["title"], c["artist"], c["date"], c["country"],
                                                                c["format"], c["tracks"], c["status"], c["score"]))
            if cur and c["id"] == cur:
                self.tv.selection_set(iid)
                self.tv.see(iid)
        self.v_msg.set("%d ediciones encontradas." % len(cands) + (" La seleccionada es la que se usa ahora."
                                                                    if cur else ""))

    def search(self):
        src = self.cb.current()
        a, al = self.v_artist.get().strip(), self.v_album.get().strip()
        if src < 2 and not al and not a:
            return
        if src >= 1 and not gnudb_ready(self.app.st):
            self.v_msg.set("Para usar gnudb escribe tu correo en Configuración > Fuentes.")
            return
        self.v_msg.set("Buscando…")
        good = sorted(self.plan.good(), key=lambda t: (t.track or 999, os.path.basename(t.path).lower()))

        def work():
            _net_down[0] = ""
            set_contact(self.app.st)
            try:
                if src == 0:
                    res = mb_search(a, al, 25)
                elif src == 1:
                    res = gnudb_search(a, al, self.app.st)
                else:
                    res = gnudb_query_lengths([t.length for t in good], self.app.st)
                err = None
            except Exception as e:
                res, err = [], e

            def done():
                if not self.winfo_exists():
                    return
                if err:
                    self.v_msg.set("No se pudo consultar: %s" % err)
                    return
                if src == 0:
                    self.plan.candidates = res
                    self.plan.search_artist, self.plan.search_album = a, al
                self.fill(res)
                if src == 2 and not res:
                    self.v_msg.set("gnudb no encontró un CD con esas duraciones. Funciona mejor con el CD completo, "
                                   "en orden y sin pistas extra.")
            self.app.q.put(("call", done))
        threading.Thread(target=work, daemon=True).start()

    def ok(self):
        sel = self.tv.selection()
        if not sel:
            return
        cand = self.cands[int(sel[0])]
        self.destroy()
        self.app.use_release(self.plan, cand if cand.get("src") == "gnudb" else cand["id"])


class SettingsDialog(Dialog):
    def __init__(self, parent, st):
        super().__init__(parent, "Configuración")
        self.st = dict(st)
        self.v = {}
        nb = ttk.Notebook(self.body)
        nb.pack(fill="both", expand=True)

        # --- nombres
        f = ttk.Frame(nb, padding=10)
        rows = [("tpl_file", "Archivos (álbum normal):"), ("tpl_file_va", "Archivos (Varios Artistas):"),
                ("tpl_folder", "Carpetas:")]
        for r, (k, lab) in enumerate(rows):
            ttk.Label(f, text=lab).grid(row=r, column=0, sticky="e", padx=(0, 6), pady=3)
            self.v[k] = tk.StringVar(value=st[k])
            ttk.Entry(f, textvariable=self.v[k], width=58).grid(row=r, column=1, sticky="we", pady=3)
            self.v[k].trace_add("write", lambda *a: self.update_example())
        ttk.Label(f, text="Nombre para Varios Artistas:").grid(row=3, column=0, sticky="e", padx=(0, 6), pady=3)
        self.v["va_name"] = tk.StringVar(value=st["va_name"])
        ttk.Entry(f, textvariable=self.v["va_name"], width=30).grid(row=3, column=1, sticky="w", pady=3)
        ttk.Label(f, text="Cifras del número de pista:").grid(row=4, column=0, sticky="e", padx=(0, 6), pady=3)
        self.v["track_digits"] = tk.StringVar(value=str(st["track_digits"]))
        sp = ttk.Spinbox(f, from_=1, to=3, textvariable=self.v["track_digits"], width=5,
                         command=self.update_example)
        sp.grid(row=4, column=1, sticky="w", pady=3)
        self.v["disc_in_track"] = tk.BooleanVar(value=st["disc_in_track"])
        ttk.Checkbutton(f, text="Si hay varios CD en la misma carpeta, numerar como 1-01, 2-01…",
                        variable=self.v["disc_in_track"], command=self.update_example).grid(
            row=5, column=1, sticky="w", pady=3)
        self.v_example = tk.StringVar()
        ttk.Label(f, textvariable=self.v_example, foreground="#1a5fb4", justify="left").grid(
            row=6, column=0, columnspan=2, sticky="w", pady=(8, 4))
        help_txt = "Campos: " + "   ".join("%s %s" % (a, b) for a, b in TEMPLATE_VARS)
        help_txt += ("\nLo que va entre [corchetes] solo aparece si sus campos tienen valor. "
                     "Ejemplo: [(%year%) - ] desaparece si no hay año.\nFunciones (como Mp3tag): " + TEMPLATE_FUNCS)
        ttk.Label(f, text=help_txt, wraplength=620, foreground="#555555", justify="left").grid(
            row=7, column=0, columnspan=2, sticky="w")
        ttk.Button(f, text="Restablecer plantillas", command=self.reset_templates).grid(
            row=8, column=1, sticky="e", pady=(8, 0))
        f.columnconfigure(1, weight=1)
        nb.add(f, text="Nombres")

        # --- etiquetas
        f = ttk.Frame(nb, padding=10)
        ttk.Label(f, text="Versión de ID3 en MP3:").grid(row=0, column=0, sticky="e", padx=(0, 6), pady=3)
        self.v["id3_version"] = tk.IntVar(value=int(st["id3_version"]))
        rb = ttk.Frame(f)
        rb.grid(row=0, column=1, sticky="w")
        ttk.Radiobutton(rb, text="ID3v2.3 (más compatible: Windows, autos, equipos)", value=3,
                        variable=self.v["id3_version"]).pack(anchor="w")
        ttk.Radiobutton(rb, text="ID3v2.4", value=4, variable=self.v["id3_version"]).pack(anchor="w")
        checks = [("remove_id3v1", "Eliminar las etiquetas antiguas ID3v1 de los MP3"),
                  ("write_genre", "Escribir el género (de MusicBrainz si falta)"),
                  ("original_year", "Usar el año de la primera publicación del álbum (no el de la reedición)"),
                  ("write_mbids", "Guardar los identificadores de MusicBrainz (como Picard)"),
                  ("va_compilation", "Marcar los álbumes de Varios Artistas como recopilación")]
        for r, (k, lab) in enumerate(checks, 1):
            self.v[k] = tk.BooleanVar(value=st[k])
            ttk.Checkbutton(f, text=lab, variable=self.v[k]).grid(row=r, column=0, columnspan=2, sticky="w", pady=2)
        nb.add(f, text="Etiquetas")

        # --- MusicBrainz
        f = ttk.Frame(nb, padding=10)
        ttk.Label(f, text="País preferido de la edición:").grid(row=0, column=0, sticky="e", padx=(0, 6), pady=3)
        self.v["mb_country"] = tk.StringVar(value=st["mb_country"])
        ttk.Combobox(f, textvariable=self.v["mb_country"], width=10,
                     values=["", "CO", "MX", "AR", "ES", "US", "GB", "XW", "XE", "JP", "DE", "BR", "CL", "PE"]).grid(
            row=0, column=1, sticky="w", pady=3)
        ttk.Label(f, text="Formato preferido:").grid(row=1, column=0, sticky="e", padx=(0, 6), pady=3)
        self.v["mb_format"] = tk.StringVar(value=st["mb_format"])
        ttk.Combobox(f, textvariable=self.v["mb_format"], width=18,
                     values=["", "CD", "Digital Media", "Vinyl", "Cassette"]).grid(row=1, column=1, sticky="w", pady=3)
        ttk.Label(f, text="XW = edición mundial (digital). Vacío = sin preferencia.\nSi la edición elegida no es "
                          "la correcta, usa «MusicBrainz > Elegir edición del álbum…».",
                  foreground="#555555", justify="left").grid(row=2, column=0, columnspan=2, sticky="w", pady=(8, 0))
        nb.add(f, text="MusicBrainz")

        # --- fuentes (gnudb)
        f = ttk.Frame(nb, padding=10)
        ttk.Label(f, text="gnudb.org (CDDB / freedb)", font=("Segoe UI", 9, "bold")).grid(
            row=0, column=0, columnspan=2, sticky="w")
        ttk.Label(f, text="Tu correo:").grid(row=1, column=0, sticky="e", padx=(0, 6), pady=4)
        self.v["gnudb_email"] = tk.StringVar(value=st["gnudb_email"])
        ttk.Entry(f, textvariable=self.v["gnudb_email"], width=40).grid(row=1, column=1, sticky="w", pady=4)
        self.v["gnudb_auto"] = tk.BooleanVar(value=st["gnudb_auto"])
        ttk.Checkbutton(f, text="Si MusicBrainz no encuentra el álbum (o sus títulos no coinciden), buscar en gnudb",
                        variable=self.v["gnudb_auto"]).grid(row=2, column=0, columnspan=2, sticky="w", pady=4)
        self.v["mb_contact"] = tk.BooleanVar(value=st.get("mb_contact", True))
        ttk.Checkbutton(f, text="Enviar también este correo a MusicBrainz como contacto (lo piden en sus normas para "
                                "no limitar las consultas)", variable=self.v["mb_contact"]).grid(
            row=4, column=0, columnspan=2, sticky="w", pady=4)
        ttk.Label(f, text=("gnudb exige un correo de contacto en cada consulta: el correo se envía solo a gnudb.org "
                           "(y a MusicBrainz si marcas la casilla de arriba) y se guarda en este equipo. Sin correo, "
                           "gnudb no se usa.\n\n"
                           "Además, gnudb solo acepta programas registrados: envía UNA vez un correo a "
                           "info@gnudb.org contando que usas «OrganizadorDeMusica» y con tu correo de contacto. "
                           "Mientras no lo registren, el programa avisará y seguirá con MusicBrainz.\n\n"
                           "gnudb busca de dos formas: por texto (artista y álbum) y por la duración exacta de "
                           "las pistas del CD (como Mp3tag con freedb); la segunda funciona mejor con el CD "
                           "completo y en orden."), wraplength=600, foreground="#555555", justify="left").grid(
            row=3, column=0, columnspan=2, sticky="w", pady=(8, 0))
        nb.add(f, text="Fuentes")

        # --- carátulas
        f = ttk.Frame(nb, padding=10)
        ttk.Label(f, text="Tamaño a descargar:").grid(row=0, column=0, sticky="e", padx=(0, 6), pady=3)
        self.v["cover_size"] = tk.StringVar(value=str(st["cover_size"]))
        ttk.Combobox(f, textvariable=self.v["cover_size"], state="readonly", width=12,
                     values=["250", "500", "1200", "original"]).grid(row=0, column=1, sticky="w", pady=3)
        ttk.Label(f, text="Tamaño máximo al incrustar (px):").grid(row=1, column=0, sticky="e", padx=(0, 6), pady=3)
        self.v["cover_max_px"] = tk.StringVar(value=str(st["cover_max_px"]))
        ttk.Combobox(f, textvariable=self.v["cover_max_px"], width=12,
                     values=["0", "500", "600", "800", "1000", "1200"]).grid(row=1, column=1, sticky="w", pady=3)
        ttk.Label(f, text="Nombre de la imagen en la carpeta:").grid(row=2, column=0, sticky="e", padx=(0, 6), pady=3)
        self.v["cover_file"] = tk.StringVar(value=st["cover_file"])
        ttk.Combobox(f, textvariable=self.v["cover_file"], width=16,
                     values=["folder.jpg", "cover.jpg", "front.jpg", "AlbumArt.jpg"]).grid(
            row=2, column=1, sticky="w", pady=3)
        ttk.Label(f, text="0 = no cambiar el tamaño. Las imágenes más grandes se reducen (necesita Pillow).",
                  foreground="#555555").grid(row=3, column=0, columnspan=2, sticky="w", pady=(8, 0))
        nb.add(f, text="Carátulas")

        # --- otros
        f = ttk.Frame(nb, padding=10)
        self.v["make_m3u"] = tk.BooleanVar(value=st["make_m3u"])
        ttk.Checkbutton(f, text="Crear una lista de reproducción .m3u8 en cada álbum",
                        variable=self.v["make_m3u"]).pack(anchor="w")
        nb.add(f, text="Otros")

        self.update_example()
        self.buttons("Guardar")
        self.run(parent)

    def reset_templates(self):
        for k in ("tpl_file", "tpl_file_va", "tpl_folder", "va_name"):
            self.v[k].set(DEFAULTS[k])
        self.v["track_digits"].set(str(DEFAULTS["track_digits"]))
        self.v["disc_in_track"].set(DEFAULTS["disc_in_track"])
        self.update_example()

    def update_example(self):
        try:
            d = max(1, int(self.v["track_digits"].get() or 2))
        except ValueError:
            d = 2
        va = self.v["va_name"].get() or "Varios Artistas"
        a = {"artist": "Soda Stereo", "albumartist": "Soda Stereo", "album": "Canción Animal", "title": "Cae el Sol",
             "track": "%0*d" % (d, 3), "year": "1990", "genre": "Rock", "disc": "", "cd": "", "discs": "", "tracks": 10}
        b = dict(a, artist="Shakira", albumartist=va, album="Éxitos Latinos", title="Estoy Aquí", year="1996")
        c = dict(a, album="Me Verás Volver", year="2007", cd=2, disc=2, discs=2)
        try:
            self.v_example.set("Ejemplos:\n   %s.mp3\n   %s.mp3\n   Carpeta: %s\n   Carpeta de un CD: %s" % (
                render(self.v["tpl_file"].get(), a), render(self.v["tpl_file_va"].get(), b),
                render(self.v["tpl_folder"].get(), a), render(self.v["tpl_folder"].get(), c)))
        except Exception:
            pass

    def ok(self):
        r = {}
        for k, var in self.v.items():
            r[k] = var.get()
        for k in ("tpl_file", "tpl_file_va", "tpl_folder"):
            if not r[k].strip():
                r[k] = DEFAULTS[k]
        try:
            r["track_digits"] = max(1, min(3, int(r["track_digits"])))
        except ValueError:
            r["track_digits"] = 2
        try:
            r["cover_max_px"] = max(0, int(r["cover_max_px"] or 0))
        except ValueError:
            r["cover_max_px"] = 0
        r["va_name"] = r["va_name"].strip() or "Varios Artistas"
        r["mb_country"] = r["mb_country"].strip().upper()
        r["gnudb_email"] = r["gnudb_email"].strip()
        if r["gnudb_email"] and not gnudb_ready(r):
            messagebox.showwarning(APP, "El correo para gnudb no parece válido.", parent=self)
            return
        if r["gnudb_email"] != self.st.get("gnudb_email"):
            _gn_blocked[0] = ""
        self.result = r
        self.destroy()


def main():
    args = [a for a in sys.argv[1:] if a.strip()]
    if "--registrar-menu" in args:        # usado por el instalador
        install_context_menu()
        return
    if "--quitar-menu" in args:
        uninstall_context_menu()
        return
    # Si ya hay una ventana abierta, se le pasan las rutas (clic derecho en el Explorador)
    if args and send_to_running(args):
        return
    ipc = None
    q = queue.Queue()
    try:
        ipc = start_ipc_server(lambda paths: q.put(("paths", paths)))
    except OSError:
        # otra copia está arrancando en este mismo instante (varias canciones elegidas a la vez)
        if args and send_to_running(args, tries=15):
            return
    set_dpi_aware()
    app = App(args, ipc, q)
    app.mainloop()


if __name__ == "__main__":
    main()

