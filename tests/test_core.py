from __future__ import annotations

import unittest

from transcriptor_batch.core import (
    AUDIO_EXTENSIONS,
    DiarizationTurn,
    TranscriptWord,
    assign_speakers_and_group,
    format_frame_timestamp,
    format_timestamp,
    safe_name,
)


class CoreTests(unittest.TestCase):
    def test_common_audio_extensions_are_supported(self) -> None:
        self.assertTrue({".mp3", ".wav", ".m4a", ".flac", ".opus"}.issubset(AUDIO_EXTENSIONS))

    def test_timestamp_supports_hours_and_milliseconds(self) -> None:
        self.assertEqual(format_timestamp(3723.456), "01:02:03.456")
        self.assertEqual(format_timestamp(10.0, filename_safe=True), "00-00-10.000")
        self.assertEqual(format_frame_timestamp(3723.456), "01h_02m_03s_456ms")

    def test_safe_name_removes_windows_reserved_characters(self) -> None:
        self.assertEqual(safe_name('video: uno?.mp4'), "video_ uno_.mp4")

    def test_assigns_by_overlap_and_renumbers_by_first_appearance(self) -> None:
        turns = [
            DiarizationTurn(0.0, 2.0, "raw_B"),
            DiarizationTurn(2.0, 5.0, "raw_A"),
        ]
        words = [
            TranscriptWord(0.2, 0.8, " Hola"),
            TranscriptWord(0.9, 1.4, " mundo"),
            TranscriptWord(2.2, 2.8, " Adiós"),
        ]
        segments, speaker_map = assign_speakers_and_group(words, turns)
        self.assertEqual(speaker_map, {"raw_B": "SPEAKER_01", "raw_A": "SPEAKER_02"})
        self.assertEqual([item.speaker for item in segments], ["SPEAKER_01", "SPEAKER_02"])
        self.assertEqual(segments[0].text, "Hola mundo")

    def test_nearest_speaker_is_used_when_word_has_no_overlap(self) -> None:
        turns = [DiarizationTurn(0.0, 1.0, "speaker")]
        words = [TranscriptWord(1.1, 1.2, " texto")]
        segments, _ = assign_speakers_and_group(words, turns)
        self.assertEqual(segments[0].speaker, "SPEAKER_01")

    def test_long_pause_splits_same_speaker(self) -> None:
        turns = [DiarizationTurn(0.0, 10.0, "speaker")]
        words = [TranscriptWord(0.0, 0.5, " Uno"), TranscriptWord(3.0, 3.5, " Dos")]
        segments, _ = assign_speakers_and_group(words, turns)
        self.assertEqual(len(segments), 2)

    def test_no_diarization_uses_unknown(self) -> None:
        segments, speakers = assign_speakers_and_group([TranscriptWord(0, 1, " Texto")], [])
        self.assertEqual(speakers, {})
        self.assertEqual(segments[0].speaker, "SPEAKER_UNKNOWN")


if __name__ == "__main__":
    unittest.main()
