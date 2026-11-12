# Modelos locales para la distribución portable

La aplicación nunca descarga pesos ni usa token. Antes de crear un paquete portable, el responsable autorizado debe colocar los modelos ya obtenidos en esta estructura:

```text
models/
  pyannote/
    config.yaml
    ...archivos a los que haga referencia la configuración...
  whisper/
    small/
    turbo/
```

`models/pyannote/` debe contener una copia local completa y funcional del repositorio autorizado `pyannote/speaker-diarization-community-1`, incluida su configuración. Cada carpeta de Whisper debe ser un modelo CTranslate2 ya convertido, compatible con Faster-Whisper.

Incluye `small` para CPU y `turbo` para GPU si la interfaz se entregará con ambos modos disponibles. Los pesos están sujetos a sus licencias y condiciones originales; no se deben redistribuir sin autorización.
