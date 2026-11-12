from __future__ import annotations

import tempfile
import unittest
import wave
from pathlib import Path

from transcriptor_batch.processor import load_pcm_waveform


class PcmLoaderTests(unittest.TestCase):
    def test_loads_expected_mono_tensor_without_torchcodec(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "audio.wav"
            with wave.open(str(path), "wb") as wav_file:
                wav_file.setnchannels(1)
                wav_file.setsampwidth(2)
                wav_file.setframerate(16000)
                wav_file.writeframes((b"\x00\x00\xff\x7f\x00\x80"))
            result = load_pcm_waveform(path)
            self.assertEqual(tuple(result["waveform"].shape), (1, 3))
            self.assertEqual(result["sample_rate"], 16000)
            self.assertAlmostEqual(float(result["waveform"][0, 1]), 32767 / 32768, places=5)
            self.assertEqual(float(result["waveform"][0, 2]), -1.0)


if __name__ == "__main__":
    unittest.main()
