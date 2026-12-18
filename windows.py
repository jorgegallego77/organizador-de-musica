# -*- coding: utf-8 -*-
# Creado por Jorge Mario Gallego Cadavid con ayuda de Claude (Anthropic). Puede contener errores: verifique la información importante.
"""Integración con Windows: menú contextual del Explorador, una sola ventana y nitidez."""
import json
import os
import socket
import sys
import threading
import time
try:
    import winreg  # solo en Windows: menú contextual del Explorador
except Exception:
    winreg = None
from nucleo import (AUDIO_EXT, resource)


# --------------------------------------------------------------------------
# Integración con Windows: menú contextual del Explorador y una sola ventana
# --------------------------------------------------------------------------
CTX_KEY = "OrganizadorMusica"
CTX_LABEL = "Organizar con Organizador de Música"
CTX_TARGETS = ([("Directory\\shell", "%1"), ("Directory\\Background\\shell", "%V"), ("Drive\\shell", "%1")] +
               [("SystemFileAssociations\\%s\\shell" % e, "%1") for e in sorted(AUDIO_EXT)])
IPC_PORT = 47231
IPC_MAGIC = b"ORGMUSICA5\n"


def app_command():
    """Orden para abrir este programa (el .exe, o pythonw + el .py si se ejecuta el código)."""
    if getattr(sys, "frozen", False):
        return '"%s"' % sys.executable, sys.executable
    pyw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    exe = pyw if os.path.exists(pyw) else sys.executable
    main = os.path.join(os.path.dirname(os.path.abspath(__file__)), "organizador_musica.py")
    return '"%s" "%s"' % (exe, main), resource("icono.ico")


def _refresh_shell():
    try:
        import ctypes
        ctypes.windll.shell32.SHChangeNotify(0x08000000, 0, None, None)
    except Exception:
        pass


def context_menu_installed():
    if winreg is None:
        return False
    try:
        k = winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Classes\Directory\shell\%s\command" % CTX_KEY)
        winreg.CloseKey(k)
        return True
    except OSError:
        return False


def install_context_menu():
    """Agrega «Organizar con Organizador de Música» al clic derecho del Explorador (solo este usuario)."""
    if winreg is None:
        raise OSError("solo disponible en Windows")
    cmd, icon = app_command()
    for base, arg in CTX_TARGETS:
        path = r"Software\Classes\%s\%s" % (base, CTX_KEY)
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, path) as k:
            winreg.SetValueEx(k, "", 0, winreg.REG_SZ, CTX_LABEL)
            winreg.SetValueEx(k, "Icon", 0, winreg.REG_SZ, icon)
            if base.startswith("SystemFileAssociations"):
                winreg.SetValueEx(k, "MultiSelectModel", 0, winreg.REG_SZ, "Player")
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, path + r"\command") as k:
            winreg.SetValueEx(k, "", 0, winreg.REG_SZ, '%s "%s"' % (cmd, arg))
    _refresh_shell()


def uninstall_context_menu():
    if winreg is None:
        return
    for base, _ in CTX_TARGETS:
        path = r"Software\Classes\%s\%s" % (base, CTX_KEY)
        for sub in (path + r"\command", path):
            try:
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, sub)
            except OSError:
                pass
    _refresh_shell()


def send_to_running(paths, tries=1):
    """Si el programa ya está abierto, le pasa las rutas y devuelve True."""
    data = IPC_MAGIC + json.dumps(list(paths)).encode("utf-8")
    for i in range(tries):
        try:
            with socket.create_connection(("127.0.0.1", IPC_PORT), timeout=2) as c:
                c.sendall(data)
                c.shutdown(socket.SHUT_WR)
                if c.recv(2) == b"OK":
                    return True
        except OSError:
            pass
        if i < tries - 1:
            time.sleep(0.3)
    return False


def start_ipc_server(on_paths):
    """Escucha a las demás copias del programa (al elegir varias canciones en el Explorador,
    Windows abre una copia por canción: todas se juntan en una sola ventana)."""
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
    srv.bind(("127.0.0.1", IPC_PORT))
    srv.listen(16)

    def loop():
        while True:
            try:
                c, _ = srv.accept()
            except OSError:
                return
            try:
                c.settimeout(3)
                buf = b""
                while len(buf) < 1 << 20:
                    chunk = c.recv(65536)
                    if not chunk:
                        break
                    buf += chunk
                if buf.startswith(IPC_MAGIC):
                    paths = json.loads(buf[len(IPC_MAGIC):].decode("utf-8"))
                    if isinstance(paths, list):
                        on_paths([str(x) for x in paths])
                        c.sendall(b"OK")
            except Exception:
                pass
            finally:
                try:
                    c.close()
                except OSError:
                    pass
    threading.Thread(target=loop, daemon=True).start()
    return srv


def set_dpi_aware():
    """Letra nítida en pantallas con escala (125 %, 150 %...)."""
    try:
        import ctypes
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass


