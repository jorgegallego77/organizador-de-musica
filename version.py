# -*- coding: utf-8 -*-
# Creado por JORGE MARIO GALLEGO CADAVID con asistencia de Claude (Anthropic).
# © 2026 Jorge Mario Gallego Cadavid. Todos los derechos reservados.
# Versión 5.2 — creada el 18/12/2026.
# Mejoras respecto de la versión 5.1:
#   • Nuevo botón «Limpiar lista» (y Archivo > Limpiar lista, Ctrl+L): vacía la lista y la pantalla
#     para trabajar con otras carpetas. No borra ni cambia nada en el disco.
#   • Créditos completos con fecha y mejoras en Ayuda > Acerca de.
# Puede contener errores: verifique la información importante.
"""Número de versión y créditos (el único lugar donde se cambia la versión)."""


APP = "Organizador de Música"
VERSION = "5.2"
FECHA_VERSION = "18/12/2026"
ANIO = FECHA_VERSION[-4:]
VERSION_ANTERIOR = "5.1"
MEJORAS = [
    "Nuevo botón «Limpiar lista» (también en Archivo > Limpiar lista, Ctrl+L): vacía la lista y la pantalla "
    "para empezar con otras carpetas. No borra ni cambia nada en el disco.",
    "Créditos completos con fecha y mejoras en Ayuda > Acerca de.",
]
AVISO = "Puede contener errores: verifique la información importante."
# versión corta, siempre visible en el pie de la ventana
CREDITS = ("Creado por Jorge Mario Gallego Cadavid con asistencia de Claude · © %s Derechos reservados · "
           "v%s (%s)" % (ANIO, VERSION, FECHA_VERSION))
# bloque completo, para «Acerca de»
CREDITS_FULL = ("Creado por JORGE MARIO GALLEGO CADAVID con asistencia de Claude (Anthropic).\n"
                "© %s Jorge Mario Gallego Cadavid. Todos los derechos reservados.\n"
                "Versión %s — creada el %s.\n"
                "Mejoras respecto de la versión %s:\n%s\n%s"
                % (ANIO, VERSION, FECHA_VERSION, VERSION_ANTERIOR,
                   "\n".join("• " + m for m in MEJORAS), AVISO))
UA = "OrganizadorDeMusica/%s (aplicacion de escritorio para Windows)" % VERSION
