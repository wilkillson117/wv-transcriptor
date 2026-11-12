# WV Transcriptor — local speech-to-text with speaker diarization

Portable Windows app that transcribes audio and video **fully offline**, labels who said what (speaker diarization) and produces timestamped transcripts ready to be indexed by a knowledge base / RAG pipeline.

Built to turn hours of meetings, classes and interviews into searchable text **without sending recordings to the cloud**.

> 🇪🇸 Aplicación portable para Windows que transcribe audio y video de forma local, identifica a los hablantes y genera transcripciones con marcas de tiempo listas para indexar en una base de conocimiento.

## Highlights

- **Offline by design** – models are read only from a local `models/` folder; the app never downloads weights, never asks for a token and sets Hugging Face offline flags at runtime.
- **Speech-to-text** with [faster-whisper](https://github.com/SYSTRAN/faster-whisper) (CTranslate2): `turbo` in float16 on NVIDIA GPUs, `small` in INT8 on CPU, selected automatically.
- **Speaker diarization** with [pyannote.audio](https://github.com/pyannote/pyannote-audio) (`speaker-diarization-community-1`) over the full recording, so speaker identities stay consistent.
- **Efficient word-to-speaker alignment** – a single temporal sweep instead of comparing every word against every turn; words without nearby evidence are marked `SPEAKER_UNKNOWN` rather than guessed.
- **RAG-ready output** – TXT with millisecond timestamps and speakers, plus an optional compact **JSONL** (`write_jsonl`) designed for chunking, embedding and retrieval.
- **Two ways to use it** – right-click any media file in Windows Explorer (*Transcribir con TranscriptorWV*) or process whole folders in batch from the desktop UI (CustomTkinter).
- **Safe file handling** – atomic writes in the output folder, and a skip / replace / numbered-copy policy for existing results.

## Architecture

```
audio / video ──► FFmpeg (16 kHz mono PCM) ──┬─► faster-whisper ──► words + timestamps ─┐
                                             └─► pyannote ───────► speaker turns ───────┤
                                                                                         ▼
                                              temporal alignment (word → speaker)
                                                                                         ▼
                                       transcript.txt  (+ optional transcript.jsonl for RAG)
```

| Module | Responsibility |
|---|---|
| `transcriptor_batch/core.py` | Configuration, validation, data models and word-to-speaker alignment |
| `transcriptor_batch/media.py` | Media discovery and FFmpeg / FFprobe handling |
| `transcriptor_batch/processor.py` | Model loading (offline), transcription, diarization and batch orchestration with cancellation |
| `transcriptor_batch/single.py` | Single-file flow used by the Explorer context menu |
| `transcriptor_batch/context_menu.py` | Per-user Windows context-menu registration |
| `transcriptor_batch/ui.py` | Desktop batch UI |
| `build_portable.py` | PyInstaller build of the portable distribution |

## Run from source

```powershell
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
# place the local models as described in MODELOS.md, and FFmpeg/FFprobe on PATH
python app.py                     # batch UI
python app.py --transcribe file.mp4
```

Folder transcription from the command line (Whisper only, resumable):

```powershell
python transcribir_tesis.py --entrada "C:\path\to\videos" --salida "C:\path\to\output" --listar
python transcribir_tesis.py --entrada "C:\path\to\videos" --salida "C:\path\to\output"
```

## Tests

```bash
python -m unittest discover -s tests -v
```

Unit tests cover configuration, alignment and PCM loading; the integration test generates a synthetic video with FFmpeg and mocks the models.

## Build the portable app

```powershell
pip install -r requirements-build.txt
python build_portable.py   # output: dist/TranscriptorWV/
```

## Models and licenses

Model weights are **not** included in this repository. See [MODELOS.md](MODELOS.md) for the expected folder layout. Whisper and pyannote weights are subject to their own licenses and terms; do not redistribute them without authorization.

## Author

**Wilson David Villamar Tandazo** – [wilsonvillamar.com](https://wilsonvillamar.com)
