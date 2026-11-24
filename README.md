# WV Transcriptor

Convierte audio y video en transcripciones **.txt** en español, listas para pasarlas a un modelo de IA (resúmenes, temas, consultoría). Todo corre en tu computadora: después de instalar no necesita internet.

Se usa con **clic derecho** sobre uno o varios archivos:

- **Transcribir**: texto en párrafos con marca de tiempo.
- **Transcribir con hablantes**: además identifica quién habla («Hablante 1», «Hablante 2»...).
- **Transcribir con máxima precisión**: texto en la CPU con `beam 5`. Es más lento, pero algo más preciso que la GPU Intel.

Si seleccionas varios archivos, se procesan uno tras otro en **una sola ventana**, cargando los modelos una sola vez.

| Componente | Detalle |
|---|---|
| Transcripción | Whisper `large-v3-turbo` con VAD: en GPU Intel (Iris Xe, Arc) con [OpenVINO](https://github.com/openvinotoolkit/openvino.genai), en GPU NVIDIA o en CPU con [faster-whisper](https://github.com/SYSTRAN/faster-whisper). Se elige solo |
| Hablantes | [pyannote.audio](https://github.com/pyannote/pyannote-audio) `speaker-diarization-community-1`; la huella de voz corre en la GPU Intel o NVIDIA si hay |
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
- Detecta la GPU: NVIDIA (CUDA), Intel (OpenVINO) o ninguna (CPU).
- Crea un Python aislado en `.venv`.
- Descarga los modelos en `models\` (~1,6 GB, más ~0,8 GB si hay GPU Intel). Te pide pegar el token, que no se muestra en pantalla ni se guarda.
- Agrega el menú contextual y los accesos en «Enviar a».

Puedes volver a ejecutarlo cuando quieras, por ejemplo después de un `git pull` o para añadir el modelo de hablantes más tarde.

> Si mueves la carpeta a otro lugar, ejecuta `instalar.ps1` de nuevo: el menú guarda la ruta absoluta.

## Uso

- **Clic derecho** sobre uno o varios archivos → *Mostrar más opciones* (o Shift + clic derecho) → **WV Transcriptor** → *Transcribir*, *Transcribir con hablantes* o *Transcribir con máxima precisión*.
- También puedes usar *Enviar a* → **WV Transcriptor - …** con cualquiera de los tres modos.
- Por línea de comandos:
  ```powershell
  .venv\Scripts\python.exe transcriptor.py audio.m4a video.mp4 --modo hablantes
  ```

El `.txt` se guarda junto al archivo original:
- `nombre.txt` para *Transcribir* y *Transcribir con máxima precisión*.
- `nombre (hablantes).txt` para *Transcribir con hablantes*.

Nunca se sobrescribe un archivo existente: si ya existe, se crea `nombre (2).txt`. Al terminar aparece una notificación de Windows.

Mientras trabaja, el programa pone el modo de energía de Windows en **Máximo rendimiento** y evita que el equipo se suspenda; al terminar vuelve al modo que tenías. La ventana muestra la hora de inicio y fin de cada archivo y, al terminar, un resumen con la hora de inicio, fin y duración total. Se cierra con cualquier tecla. El botón de la ventana en la barra de tareas se llena en verde con el progreso, y se pone en rojo si algún archivo falló. Durante los primeros 3 minutos mantiene los modelos cargados: si mandas otro archivo en ese tiempo, empieza al instante. Después los libera y la ventana queda abierta con el resumen hasta que presiones una tecla.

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

Medido con 10 minutos de una reunión real en un i9-13900H con Iris Xe y 16 GB de RAM, enchufado:

| Modo | GPU Intel Iris Xe (por defecto) | Solo CPU (`WVT_MOTOR=cpu`) |
|---|---|---|
| Transcribir | ~7,7× tiempo real (1 h en ~8 min) | ~3,8× (1 h en ~16 min) |
| Con hablantes | ~3,9× tiempo real (1 h en ~15 min) | ~1,6× (1 h en ~38 min) |

Con una GPU NVIDIA es varias veces más rápido. Para forzar la CPU, define la variable de entorno de usuario `WVT_MOTOR=cpu`.

Cerrar el navegador ayuda: la Iris Xe no tiene memoria propia y usa la RAM del equipo. Si hay menos de 3 GB libres, la ventana lo avisa.

## Decisiones técnicas

- **GPU Intel con OpenVINO:** Whisper `large-v3-turbo` ya convertido a INT8 (`OpenVINO/whisper-large-v3-turbo-int8-ov`), que pesa la mitad y lee menos de la RAM compartida. El audio se corta por silencios en ventanas de hasta 29 s; sin ese corte el texto salía peor.
  - La GPU solo admite búsqueda simple, no `beam 5`. El texto difiere del de CPU con `beam 5` en ~12 % de las palabras, casi lo mismo que faster-whisper con búsqueda simple (~10 %). A cambio va 2–2,5 veces más rápido. Para la máxima precisión está la opción *Transcribir con máxima precisión* del menú (o `WVT_MOTOR=cpu` para usar siempre la CPU).
  - Con el prompt en español, a veces el modelo lo repetía como texto; esas repeticiones se quitan solas.
  - Cada ventana de audio empieza con mayúscula aunque siga la frase anterior. Si lo anterior no terminó en punto, la primera palabra pasa a minúscula, pero solo si esa palabra aparece en minúscula en otra parte del texto, para no tocar nombres propios.
- **Huella de voz de pyannote en la GPU Intel:** la red WeSpeaker ResNet34 (el 95 % del tiempo de identificar hablantes) se convierte a OpenVINO la primera vez y corre en FP16. Es ~4 veces más rápida y da el mismo resultado (similitud de 0,9999). Los turnos coinciden en un 96 % segundo a segundo con los de la CPU.
- **Sin paralelo texto/hablantes en la GPU Intel:** se probó correr pyannote en la CPU a la vez que Whisper en la GPU, pero la mejora fue pequeña (de 4:22 a 3:51 para 10 min). Con la huella de voz en la GPU, en secuencia es más rápido (2:33).
- **Precisión en CPU:** se usa `beam 5`. Con `beam 1` va un 40 % más rápido, pero inventa bucles de repetición.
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
wvt/engine.py             Whisper y pyannote (CPU, GPU NVIDIA o GPU Intel, automático)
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
