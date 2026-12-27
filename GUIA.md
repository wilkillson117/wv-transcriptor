# Guía sencilla de WV Transcriptor

Para entender qué hay en esta carpeta sin saber programar.

## La idea en una frase

La app es como una cocina: el **código** es la receta, los **modelos** son los cocineros expertos, las **librerías** son los utensilios y **Python** es la cocina donde todo ocurre.

## Qué hay en cada carpeta

| Carpeta o archivo | Qué es | ¿Está en GitHub? | ¿Puedo borrarlo? |
|---|---|---|---|
| `codigo\` | La receta: las instrucciones de la app | Sí | No |
| `herramientas\` | Ayudantes que se usan rara vez: descargar modelos y crear el ícono | Sí | No |
| `recursos\` | El logo | Sí | No |
| **`modelos\`** | **Los modelos de inteligencia artificial (~4 GB). Es lo que conviene respaldar** | No, pesan demasiado | No |
| `.venv\` | «Entorno virtual»: las librerías, que son código hecho por otros y que la app usa (~1,4 GB) | No | Sí; el instalador la rehace |
| `.uv\` | `uv`, el programa que instala todo, y dentro el Python 3.12 que usa la app | No | Sí, junto con `.venv`; el instalador las rehace |
| `cache-gpu\` | (~0,6 GB) Notas que la tarjeta gráfica guarda para arrancar más rápido | No | Sí; se rehace sola |
| `.git\` | El historial de versiones. Está oculta | Es la conexión con GitHub | No |
| `transcriptor.py` | La puerta de entrada: lo que se abre con el clic derecho | Sí | No |
| `instalar.ps1` / `desinstalar.ps1` | Instala o quita la app y su menú | Sí | No |
| `pyproject.toml` | Lista de librerías que necesita la app | Sí | No |
| `uv.lock` | La versión exacta de cada librería, para que en otra PC quede igual | Sí | No |
| `.gitignore` | Lista de lo que **no** se sube a GitHub | Sí | No |

El punto al inicio de un nombre (`.venv`, `.git`) es una costumbre para decir «esto es interno, no hace falta tocarlo».

### Dentro de `codigo\`

| Archivo | Para qué sirve |
|---|---|
| `programa.py` | El director: recibe los archivos, muestra el progreso y guarda el `.txt` |
| `motor.py` | Usa los modelos: convierte la voz en texto y separa a los hablantes |
| `texto.py` | Arma los párrafos y limpia errores |
| `ventana.py` | Lo propio de Windows: notificaciones, barra de tareas, energía |
| `configuracion.py` | Los ajustes. Si quieres cambiar algo, casi siempre es aquí |

## Los modelos

| Carpeta en `modelos\` | Trabajo | Peso |
|---|---|---|
| `ov-large-v3-fp16` | Voz a texto, el más preciso. Lo usa «Transcribir» | 3,1 GB |
| `ov-large-v3-turbo-int8` | Voz a texto, el más rápido. Lo usa «con hablantes» | 0,8 GB |
| `pyannote-community-1` | Reconoce quién habla. Es el que pidió el token | 0,03 GB |

### Cambiar de computadora sin volver a usar el token

1. Copia la carpeta `modelos` completa a un disco externo o a tu nube.
2. En la computadora nueva, descarga la app desde GitHub y pega `modelos` dentro.
3. Ejecuta `instalar.ps1`. Verá que los modelos ya están y no pedirá el token.

El token solo sirve para **descargar**. Una vez descargado el modelo, no se usa más. No vale la pena comprimir `modelos` en un ZIP: ese tipo de archivo casi no se reduce.

No copies `.venv` ni `.uv`: guardan rutas de esta computadora y no funcionan en otra.

## GitHub en cinco palabras

- **Repositorio (repo):** la carpeta del proyecto con todo su historial.
- **Git:** el programa que lleva ese historial en tu computadora.
- **GitHub:** la página donde se guarda una copia en internet.
- **Commit:** una foto del proyecto con una nota de lo que cambió. Puedes volver a cualquiera.
- **Push:** subir tus commits a GitHub. (**Pull** es lo contrario: bajar los cambios.)

Tu repo es **público**: cualquiera puede ver el código. Los modelos, tus audios y tus transcripciones no se suben, porque están en la lista de `.gitignore`.
