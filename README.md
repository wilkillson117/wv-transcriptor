# WV Transcriptor

Convierte audio y video en transcripciones **.txt** en español, listas para pasarlas a un modelo de IA (resúmenes, temas, consultoría). Todo corre en tu computadora: después de instalar no necesita internet.

Se usa con **clic derecho** sobre uno o varios archivos:

- **Transcribir**: texto en párrafos con marca de tiempo.
- **Transcribir con hablantes**: además identifica quién habla («Hablante 1», «Hablante 2»...).

Si seleccionas varios archivos, se procesan uno tras otro en **una sola ventana**, cargando los modelos una sola vez.

| Componente | Detalle |
|---|---|
| Transcripción | [faster-whisper](https://github.com/SYSTRAN/faster-whisper) + `large-v3-turbo` (int8 en CPU, float16 en GPU NVIDIA) con VAD |
| Hablantes | [pyannote.audio](https://github.com/pyannote/pyannote-audio) `speaker-diarization-community-1` |
| Formatos | .mp3 .m4a .wav .ogg .opus .flac .aac .wma .aiff .amr .mka · .mp4 .mkv .mov .avi .webm .m4v .mpeg .ts .3gp .wmv |
| Requisitos | Windows 10/11, ~6 GB libres. No necesita FFmpeg ni permisos de administrador |

## Instalar en una computadora nueva

1. Instala **git** y **uv** (en PowerShell):
   ```powershell
   winget install Git.Git astral-sh.uv
   ```
   Después cierra la terminal y abre otra.
2. Consigue un **token de Hugging Face**. Es gratis y solo se usa una vez, para descargar el modelo de hablantes:
   1. Crea una cuenta en <https://huggingface.co>.
   2. Acepta las condiciones en <https://huggingface.co/pyannote/speaker-diarization-community-1>.
   3. Crea un token de tipo *Read* en <https://huggingface.co/settings/tokens>.
3. Descarga el proyecto e instálalo:
   ```powershell
   git clone https://github.com/wilkillson117/wv-transcriptor.git C:\dev\wv-transcriptor
   cd C:\dev\wv-transcriptor
   powershell -ExecutionPolicy Bypass -File .\instalar.ps1
   ```

El instalador hace lo siguiente:
- Detecta si hay una GPU NVIDIA; si no, instala la versión para CPU.
- Crea un Python aislado en `.venv`.
- Descarga los modelos (~1,6 GB) en `models\`. Te pide pegar el token, que no se muestra en pantalla ni se guarda.
- Agrega el menú contextual y los accesos en «Enviar a».

Puedes volver a ejecutarlo cuando quieras, por ejemplo después de un `git pull` o para añadir el modelo de hablantes más tarde.

> Si mueves la carpeta a otro lugar, ejecuta `instalar.ps1` de nuevo: el menú guarda la ruta absoluta.

## Uso

- **Clic derecho** sobre uno o varios archivos → *Mostrar más opciones* (o Shift + clic derecho) → **WV Transcriptor** → *Transcribir* o *Transcribir con hablantes*.
- También puedes usar *Enviar a* → **WV Transcriptor - Transcribir** o **WV Transcriptor - Transcribir con hablantes**.
- Por línea de comandos:
  ```powershell
  .venv\Scripts\python.exe transcriptor.py audio.m4a video.mp4 --modo hablantes
  ```

El `.txt` se guarda junto al archivo original:
- `nombre.txt` para *Transcribir*.
- `nombre (hablantes).txt` para *Transcribir con hablantes*.

Nunca se sobrescribe un archivo existente: si ya existe, se crea `nombre (2).txt`. Al terminar aparece una notificación de Windows.

## Formato del .txt

```
# Transcripción con hablantes: Reunión cliente
Archivo: Reunión cliente.m4a
Duración: 00:48:45
Idioma: español
Hablantes detectados: 3
Transcrito: 2026-11-21 13:05
Motor: faster-whisper large-v3-turbo (int8) + pyannote community-1
Formato: [hh:mm:ss] Hablante N: texto (un párrafo por turno de palabra)
---

[00:00:05] Hablante 1: Buenos días, gracias por recibirnos.

[00:00:09] Hablante 2: Un gusto. Les cuento cómo funciona...
```

Sin hablantes, el formato es el mismo, sin etiquetas, y los párrafos se separan por las pausas.

## Rendimiento

Medido en un i9-13900H, solo CPU, 16 GB de RAM:

| Modo | Velocidad aproximada | 1 hora de audio |
|---|---|---|
| Transcribir | ~3,8× tiempo real | ~16 min |
| Con hablantes | ~1,6× tiempo real | ~38 min |

Con una GPU NVIDIA es varias veces más rápido.

## Decisiones técnicas

- **Precisión antes que velocidad:** se usa `beam 5`. Con `beam 1` va un 40 % más rápido, pero inventa bucles de repetición.
- **Limpieza de errores típicos de Whisper:** se eliminan frases fantasma («Suscríbete», «Gracias por ver el video»...) y repeticiones en bucle.
- **Asignación de hablantes:** se hace palabra por palabra, según cuánto coincide cada palabra con cada turno de habla.
  - Si un hablante cubre el 70 % o más de una oración, se le asigna la oración entera. Así se corrigen palabras sueltas mal asignadas en los cambios de turno.
  - Una palabra que no cae en ningún turno solo toma el hablante más cercano si está a menos de 2 s; si no, no se inventa uno.
- **Ahorro de energía desactivado durante el trabajo:** Windows 11 manda a los núcleos de eficiencia los procesos cuya ventana no está en primer plano. Sin esto, la transcripción iba hasta 3 veces más lenta.
- **Lanzador sin `pythonw.exe`:** Smart App Control lo bloquea. Se usa `conhost --headless` para el lanzamiento invisible y una ventana `conhost` clásica para mostrar el progreso con el logo.
- **Una sola ventana para varios archivos:** cada clic deja su trabajo en una cola (`%LOCALAPPDATA%\WVTranscriptor\cola`) y una única ventana la procesa. Un mutex de Windows garantiza que nunca haya dos procesos trabajando a la vez.
- **Hablantes más rápido:** pyannote analiza ventanas de 10 s cada 2 s, en vez de cada 1 s. Es el doble de rápido y los turnos casi no cambian: coinciden en un 97,8 % (`DIAR_STEP` en `wvt/config.py`).
- **Límite de hilos:** CTranslate2 4.9 se cae en Windows si hilos × lote supera ~80, así que la configuración lo limita.

## Estructura

```
transcriptor.py           punto de entrada (CLI y menú contextual)
wvt/config.py             rutas, formatos y parámetros de rendimiento
wvt/engine.py             Whisper y pyannote (CPU/GPU automático)
wvt/text.py               párrafos, limpieza y asignación de hablantes
wvt/app.py                cola, ventana de progreso y escritura del .txt
wvt/winutil.py            menú/consola/notificaciones/mutex de Windows
tools/descargar_modelos.py descarga de modelos (token de Hugging Face)
tools/make_icon.py        genera assets/logo.ico y logo.png desde logo.svg
instalar.ps1 / desinstalar.ps1
```

## Desinstalar

```powershell
powershell -ExecutionPolicy Bypass -File .\desinstalar.ps1
```

Después borra la carpeta.

## Licencia

MIT. Los modelos tienen sus propias licencias: Whisper es MIT y pyannote community-1 es CC-BY-4.0.

La versión 1, con interfaz gráfica, está en la etiqueta [`v1`](https://github.com/wilkillson117/wv-transcriptor/tree/v1).
