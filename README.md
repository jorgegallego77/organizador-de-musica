# Organizador de Música

Programa de escritorio para Windows que revisa las carpetas de tu música y, automáticamente, corrige las etiquetas, busca los datos que faltan en internet, incrusta las carátulas y renombra archivos y carpetas.

**Versión actual: 5.2** (18/12/2026)

![Organizador de Música](capturas/2_despues_de_limpiar.png)

## Qué hace

- **Corrige y completa las etiquetas** (ID3 en MP3, Vorbis en FLAC/OGG/OPUS, MP4 en M4A): título, artista, álbum, artista del álbum, año, pista, disco, género, compositor, identificadores de MusicBrainz y cualquier otro campo.
- **Busca los datos que faltan** en [MusicBrainz](https://musicbrainz.org) y en [gnudb.org](https://gnudb.org) (CDDB/freedb).
- **Incrusta la carátula** en cada canción (imagen de la carpeta, carátula de otra canción o Cover Art Archive), o la que elijas tú.
- **Renombra archivos y carpetas** con plantillas que puedes cambiar, por ejemplo `Artista - 01 - Título.mp3` y `Artista - (Año) - Álbum`.
- **Vista previa antes de cambiar nada** y botón para **deshacer** la última aplicación.
- Funciones al estilo Mp3tag (lista de archivos con filtros, editor de etiquetas, convertidores, plantillas con funciones) y al estilo MusicBrainz Picard (elegir la edición del álbum).
- Menú contextual del Explorador: clic derecho sobre una carpeta, unidad o canciones > «Organizar con Organizador de Música».
- Tema claro u oscuro al estilo Windows 11.

Formatos: MP3, FLAC, M4A, OGG y OPUS.

## Descargar

Descarga el instalador desde la sección [Releases](../../releases) y ejecútalo. Se desinstala desde Configuración > Aplicaciones.

## Cómo se usa

1. Elige la carpeta con «Examinar...» o arrástrala a la ventana.
2. Pulsa **«1. Analizar (vista previa)»**. Todavía no se cambia nada.
3. Revisa los cambios en la vista «Por carpetas» o «Lista de archivos» y corrige lo que quieras.
4. Pulsa **«2. Aplicar cambios»**.
5. Si algo no te gusta, pulsa **«Deshacer última aplicación»**.

> Recomendación: haz una copia de seguridad de tu música antes de usarlo por primera vez.

El manual completo está en [LEEME.txt](LEEME.txt).

## Crear el programa desde el código

Necesitas [Python 3](https://www.python.org/downloads/) (marca «Add Python to PATH» al instalarlo) e internet.

| Para crear | Haz doble clic en |
|---|---|
| El instalador (recomendado) | `CREAR_INSTALADOR.bat` (ofrece instalar Inno Setup si falta) |
| El ejecutable portable | `CREAR_EJECUTABLE.bat` |
| Solo ejecutar las pruebas | `PROBAR.bat` |

Los `.bat` instalan las dependencias de `requirements.txt` y ejecutan las pruebas automáticas antes de crear el programa.

También puedes ejecutarlo directamente:

```bat
pip install -r requirements.txt
python organizador_musica.py
```

## Archivos del proyecto

| Archivo | Contenido |
|---|---|
| `organizador_musica.py` | Ventana del programa (el que se ejecuta) |
| `version.py` | Número de versión y créditos |
| `nucleo.py` | Configuración, textos, plantillas y nombres |
| `etiquetas.py` | Lectura y escritura de etiquetas y carátulas |
| `internet.py` | MusicBrainz, Cover Art Archive, gnudb y memoria |
| `organizador.py` | Análisis, cambios, aplicar y deshacer |
| `windows.py` | Menú contextual del Explorador y una sola ventana |
| `pruebas/` | Pruebas automáticas |
| `OrganizadorMusica.iss` | Script del instalador (Inno Setup) |

## Licencia

Este programa se distribuye bajo la licencia [PolyForm Noncommercial 1.0.0](LICENSE.md): puedes usarlo, copiarlo y modificarlo libremente **para fines no comerciales** (uso personal, educativo, organizaciones sin ánimo de lucro, etc.). **No está permitido el uso comercial** sin permiso del autor. Para un uso comercial, escribe al autor a través de GitHub.

## Créditos

Creado por **Jorge Mario Gallego Cadavid** con asistencia de Claude (Anthropic).

Puede contener errores: verifica la información importante.
