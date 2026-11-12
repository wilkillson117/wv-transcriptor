from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from transcriptor_batch.core import AppConfig, DiarizationTurn, TranscriptWord
from transcriptor_batch.processor import BatchProcessor, ModelBundle


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg no disponible")
class ProcessorIntegrationTests(unittest.TestCase):
    def _create_video(self, path: Path) -> None:
        subprocess.run(
            [
                shutil.which("ffmpeg") or "ffmpeg",
                "-hide_banner",
                "-loglevel",
                "error",
                "-f",
                "lavfi",
                "-i",
                "testsrc2=size=160x120:rate=10:duration=2.2",
                "-f",
                "lavfi",
                "-i",
                "sine=frequency=440:sample_rate=16000:duration=2.2",
                "-c:v",
                "libx264",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                "-shortest",
                str(path),
            ],
            check=True,
        )

    def _create_audio(self, path: Path) -> None:
        subprocess.run(
            [
                shutil.which("ffmpeg") or "ffmpeg",
                "-hide_banner",
                "-loglevel",
                "error",
                "-f",
                "lavfi",
                "-i",
                "sine=frequency=660:sample_rate=16000:duration=2.2",
                str(path),
            ],
            check=True,
        )

    @staticmethod
    def _fake_load(bundle: ModelBundle) -> None:
        bundle.device = "cpu"
        bundle.model_name = "small"
        bundle.compute_type = "int8"

    @staticmethod
    def _fake_diarize(bundle: ModelBundle, audio: Path) -> list[DiarizationTurn]:
        return [DiarizationTurn(0.0, 1.0, "B"), DiarizationTurn(1.0, 2.2, "A")]

    @staticmethod
    def _fake_transcribe(
        bundle: ModelBundle,
        audio: Path,
        language: str,
        duration: float,
        progress: object,
        cancel_event: threading.Event,
    ) -> tuple[list[TranscriptWord], str]:
        progress(1.0)  # type: ignore[operator]
        return [
            TranscriptWord(0.1, 0.5, " Hola"),
            TranscriptWord(1.2, 1.8, " mundo"),
        ], "es"

    def test_creates_txt_and_sibling_capture_folder(self) -> None:
        with tempfile.TemporaryDirectory(prefix="transcriptor integración ") as directory:
            root = Path(directory)
            source = root / "videos con espacios"
            output = root / "salida"
            source.mkdir()
            video = source / "prueba áé.mp4"
            self._create_video(video)
            config = AppConfig(source, output, extract_frames=True, frame_interval=1.0, language="es", existing_result="replace")
            events: list[dict] = []

            with (
                patch.object(ModelBundle, "load", self._fake_load),
                patch.object(ModelBundle, "diarize", self._fake_diarize),
                patch.object(ModelBundle, "transcribe", self._fake_transcribe),
            ):
                first = BatchProcessor(config, events.append, threading.Event()).run()

            self.assertEqual(first.completed, 1)
            self.assertEqual(first.failed, 0)
            result = output / "prueba áé.txt"
            frames = sorted((output / "prueba áé_capturas").glob("frame_*.jpg"))
            self.assertTrue(result.is_file())
            self.assertEqual(len(frames), 3)
            self.assertEqual(frames[0].name, "frame_000001__00h_00m_00s_000ms.jpg")
            self.assertIn("[00:00:00.100 --> 00:00:00.500] SPEAKER_01", result.read_text(encoding="utf-8"))
            self.assertEqual(sorted(path.name for path in output.iterdir()), ["prueba áé.txt", "prueba áé_capturas"])

    def test_audio_creates_transcripts_without_frames(self) -> None:
        with tempfile.TemporaryDirectory(prefix="transcriptor audio ") as directory:
            root = Path(directory)
            source = root / "medios"
            output = root / "salida"
            source.mkdir()
            audio = source / "entrevista áé.mp3"
            self._create_audio(audio)
            config = AppConfig(source, output, frame_interval=1.0, language="es", existing_result="replace")
            events: list[dict] = []

            with (
                patch.object(ModelBundle, "load", self._fake_load),
                patch.object(ModelBundle, "diarize", self._fake_diarize),
                patch.object(ModelBundle, "transcribe", self._fake_transcribe),
            ):
                summary = BatchProcessor(config, events.append, threading.Event()).run()

            self.assertEqual(summary.completed, 1)
            self.assertEqual(summary.failed, 0)
            result = output / "entrevista áé.txt"
            self.assertTrue(result.is_file())
            self.assertEqual(sorted(path.name for path in output.iterdir()), ["entrevista áé.txt"])
            self.assertTrue(any(event.get("type") == "frames" and event.get("applicable") is False for event in events))

    def test_recursive_ts_preserves_folders_and_resumes_without_loading_models(self) -> None:
        with tempfile.TemporaryDirectory(prefix="tesis recursiva ") as directory:
            root = Path(directory)
            source, output = root / "curso", root / "textos"
            for folder in ("BONO 1", "MÓDULO 2"):
                (source / folder).mkdir(parents=True)
                self._create_video(source / folder / "clase 1.ts")
            (source / "recurso.png").write_bytes(b"imagen")
            config = AppConfig(source, output, recursive=True, existing_result="skip")
            with (
                patch.object(ModelBundle, "load", autospec=True, side_effect=self._fake_load) as load,
                patch.object(ModelBundle, "diarize", self._fake_diarize),
                patch.object(ModelBundle, "transcribe", self._fake_transcribe),
            ):
                result = BatchProcessor(config, lambda event: None, threading.Event()).run()
                self.assertEqual((result.completed, result.failed), (2, 0))
                self.assertEqual(load.call_count, 1)
            self.assertEqual(len(list(output.rglob("*.txt"))), 2)
            for folder in ("BONO 1", "MÓDULO 2"):
                self.assertIn("Hola", (output / folder / "clase 1.txt").read_text(encoding="utf-8"))
            with patch.object(ModelBundle, "load") as load:
                resumed = BatchProcessor(config, lambda event: None, threading.Event()).run()
                self.assertEqual((resumed.skipped, resumed.completed), (2, 0))
                load.assert_not_called()

    def test_transcription_only_skips_diarization_and_frames(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, output = root / "curso", root / "textos"
            source.mkdir()
            self._create_video(source / "clase 1.ts")
            config = AppConfig(source, output, diarize=False, existing_result="skip")
            with (
                patch.object(ModelBundle, "load", self._fake_load),
                patch.object(ModelBundle, "diarize") as diarize,
                patch("transcriptor_batch.processor.extract_frames") as frames,
                patch.object(ModelBundle, "transcribe", self._fake_transcribe),
            ):
                result = BatchProcessor(config, lambda event: None, threading.Event()).run()
                self.assertEqual((result.completed, result.failed), (1, 0))
                diarize.assert_not_called()
                frames.assert_not_called()
            text = (output / "clase 1.txt").read_text(encoding="utf-8")
            self.assertIn("Hola", text)
            self.assertNotIn("SPEAKER", text)
            self.assertNotIn("DIARIZACIÓN", text)
            self.assertEqual([path.name for path in output.iterdir()], ["clase 1.txt"])


if __name__ == "__main__":
    unittest.main()
