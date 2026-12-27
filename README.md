# WV Transcriptor

Convierte audio y video en un archivo de texto en español, con **clic derecho**. Todo ocurre en tu computadora: después de instalar no necesita internet y tus audios no salen de ella.

| Opción del menú | Qué hace | Archivo que crea |
|---|---|---|
| **Transcribir** | Texto en párrafos con la hora de cada uno. Usa el modelo más preciso. | `nombre.txt` |
| **Transcribir con hablantes** | Además indica quién habla («Hablante 1», «Hablante 2»...). | `nombre (hablantes).txt` |

¿Eres nuevo en esto? Lee la **[guía sencilla](GUIDE.md)**: explica cada carpeta, los modelos y GitHub sin tecnicismos.

## Usar

Clic derecho sobre uno o varios audios o videos → *Mostrar más opciones* → **WV Transcriptor**. También está en *Enviar a*. El `.txt` aparece junto al archivo original y nunca reemplaza uno existente.

Formatos: .mp3 .m4a .wav .ogg .opus .flac .aac .wma .aiff .amr .mka · .mp4 .mkv .mov .avi .webm .m4v .mpeg .ts .3gp .wmv

## Instalar en otra computadora

Necesita Windows 10 u 11 de 64 bits y unos 8 GB libres. No pide permisos de administrador.

1. En GitHub: botón verde **Code** → **Download ZIP**. Descomprímelo donde quieras dejarlo.
2. Si guardaste tu carpeta `models`, cópiala dentro. **Así no hay que descargar nada de eso ni usar el token.**
3. Abre PowerShell en esa carpeta y ejecuta:
   ```powershell
   powershell -ExecutionPolicy Bypass -File .\install.ps1
   ```

Si no tienes la carpeta `models`, el instalador la descarga y te pide un token gratuito de Hugging Face para el modelo de hablantes. Antes hay que aceptar sus condiciones en <https://huggingface.co/pyannote/speaker-diarization-community-1> y crear un token *Read* en <https://huggingface.co/settings/tokens>.

> Si mueves la carpeta a otro lugar, borra `.venv` y vuelve a ejecutar `install.ps1`.

Para quitarlo: ejecuta `uninstall.ps1` igual que el instalador y borra la carpeta.

## Rendimiento

Intel Core Ultra 7 258V con GPU Arc 140V y 32 GB de RAM, enchufado, con una reunión real:

| | Velocidad |
|---|---|
| Transcribir (`large-v3` fp16) | ~6,6× tiempo real (14:30 de audio en 2:11, con todo incluido) |
| Con hablantes (`large-v3` fp16 + pyannote) | ~4,5× tiempo real (14:30 de audio en 3:12, con todo incluido) |

## Detalles técnicos

- **Motores:** Whisper con [OpenVINO](https://github.com/openvinotoolkit/openvino.genai) en GPU Intel o CPU, y con [faster-whisper](https://github.com/SYSTRAN/faster-whisper) en GPU NVIDIA. Hablantes con [pyannote.audio](https://github.com/pyannote/pyannote-audio) `community-1`. Se elige solo; `WVT_MOTOR=cpu` fuerza la CPU.
- **Un solo modelo, `large-v3` fp16, para las dos opciones:** la versión 2.1 usaba el turbo en CPU con `beam 5` como «máxima precisión». En una reunión real iba a 3,6–4,0× y omitió un pasaje que los modelos de GPU sí captaron.
- **Por qué fp16 y no int8:** `large-v3` int8 pesa la mitad (1,6 GB) y fue ~13 % más rápido, pero en un tramo con voces cruzadas cambió el 5 % de las palabras y omitió algunas frases cortas.
- **Tiempos por palabra solo con hablantes:** sin ellos, «Transcribir» da el mismo texto y tarda ~10–20 % menos. Dos transcripciones simultáneas en la GPU no aceleran nada: ya está al límite.
- **Por qué no se usa la NPU:** repartir el trabajo entre GPU y NPU ahorró un 11–24 % del tiempo, pero exige 4,9 GB más de caché y más de 4 minutos de preparación inicial, y la NPU no admite el texto guía (`initial_prompt`), así que el texto cambia.
- **Ventanas de audio:** el audio se corta en los silencios, en tramos de hasta 29 s. La GPU Intel solo admite búsqueda simple (`beam 1`).
- **Huella de voz en la GPU:** la red WeSpeaker se convierte a OpenVINO la primera vez y se compila con tamaños fijos (lote de 32). Con tamaños variables, la Arc 140V tardaba ~20 s por lote en vez de 0,1 s.
- **Carga en segundo plano:** pyannote tarda ~11 s en cargar; lo hace mientras Whisper ya transcribe.
- **Caché compacta:** `CACHE_MODE=OPTIMIZE_SIZE` evita que la caché de la GPU duplique los modelos.
- **Limpieza del texto:** se quitan frases que Whisper inventa en silencios («Suscríbete»...), repeticiones en bucle y el eco del texto guía.
- **Hablantes:** se asignan palabra por palabra; si alguien cubre el 70 % de una oración, se le asigna entera. pyannote analiza ventanas de 10 s cada 2 s.
- **Windows:** mientras trabaja activa «Máximo rendimiento», evita la suspensión y desactiva el ahorro de energía del proceso; al terminar lo restaura. Se lanza con `conhost --headless` porque Smart App Control bloquea `pythonw.exe`.
- **Una sola ventana:** los archivos entran a una cola (`%LOCALAPPDATA%\WVTranscriptor\cola`) y los modelos siguen cargados 3 minutos por si envías más.
- **Sin telemetría:** pyannote trae activado un envío de métricas de uso; la app lo desactiva.

Por línea de comandos: `.venv\Scripts\python.exe transcriptor.py audio.m4a --modo hablantes`

## Licencia

MIT. Los modelos tienen las suyas: Whisper es MIT y pyannote community-1 es CC-BY-4.0. La versión 1, con interfaz gráfica, está en la etiqueta [`v1`](https://github.com/wilkillson117/wv-transcriptor/tree/v1).
