from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable


VIDEO_EXTENSIONS = {".mp4", ".mkv", ".mov", ".avi", ".webm", ".m4v", ".mpeg", ".mpg", ".ts"}
AUDIO_EXTENSIONS = {
    ".mp3",
    ".wav",
    ".m4a",
    ".flac",
    ".aac",
    ".ogg",
    ".opus",
    ".wma",
    ".aiff",
    ".aif",
    ".mka",
}
MEDIA_EXTENSIONS = VIDEO_EXTENSIONS | AUDIO_EXTENSIONS


@dataclass(frozen=True)
class AppConfig:
    source_dir: Path
    output_dir: Path
    extract_frames: bool = False
    frame_interval: float = 60.0
    language: str = "es"
    model: str = "auto"
    device: str = "auto"
    existing_result: str = "ask"
    write_jsonl: bool = False
    recursive: bool = False
    diarize: bool = True

    def validate(self) -> None:
        if not self.source_dir.is_dir():
            raise ValueError("La carpeta de videos y audios no existe o no es una carpeta.")
        if self.frame_interval < 1 or self.frame_interval > 3600:
            raise ValueError("El intervalo de capturas debe estar entre 1 y 3600 segundos.")
        if self.language not in {"es", "en", "auto"}:
            raise ValueError("Idioma no válido.")
        if self.model not in {"auto", "tiny", "base", "small", "medium", "turbo"}:
            raise ValueError("Modelo Whisper no válido.")
        if self.device not in {"auto", "cpu", "cuda"}:
            raise ValueError("Dispositivo no válido.")
        if self.existing_result not in {"ask", "skip", "replace", "copy"}:
            raise ValueError("Política para resultados existentes no válida.")


@dataclass(frozen=True)
class DiarizationTurn:
    start: float
    end: float
    raw_speaker: str


@dataclass
class TranscriptWord:
    start: float
    end: float
    text: str
    probability: float | None = None
    speaker: str = "SPEAKER_UNKNOWN"


@dataclass
class TranscriptSegment:
    start: float
    end: float
    speaker: str
    text: str
    words: list[TranscriptWord] = field(default_factory=list)


def format_timestamp(seconds: float, filename_safe: bool = False) -> str:
    milliseconds = max(0, round(seconds * 1000))
    hours, remainder = divmod(milliseconds, 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    secs, millis = divmod(remainder, 1000)
    separator = "-" if filename_safe else ":"
    return f"{hours:02d}{separator}{minutes:02d}{separator}{secs:02d}.{millis:03d}"


def format_frame_timestamp(seconds: float) -> str:
    milliseconds = max(0, round(seconds * 1000))
    hours, remainder = divmod(milliseconds, 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    secs, millis = divmod(remainder, 1000)
    return f"{hours:02d}h_{minutes:02d}m_{secs:02d}s_{millis:03d}ms"


def safe_name(value: str) -> str:
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", value).strip(" .")
    return cleaned[:120] or "archivo"


def canonicalize_turns(turns: Iterable[DiarizationTurn]) -> tuple[list[DiarizationTurn], dict[str, str]]:
    ordered = sorted(turns, key=lambda item: (item.start, item.end))
    speaker_map: dict[str, str] = {}
    canonical: list[DiarizationTurn] = []
    for turn in ordered:
        if turn.raw_speaker not in speaker_map:
            speaker_map[turn.raw_speaker] = f"SPEAKER_{len(speaker_map) + 1:02d}"
        canonical.append(DiarizationTurn(turn.start, turn.end, speaker_map[turn.raw_speaker]))
    return canonical, speaker_map


def _speaker_for_word(word: TranscriptWord, turns: list[DiarizationTurn]) -> str:
    if not turns:
        return "SPEAKER_UNKNOWN"

    best_speaker = "SPEAKER_UNKNOWN"
    best_overlap = 0.0
    for turn in turns:
        overlap = max(0.0, min(word.end, turn.end) - max(word.start, turn.start))
        if overlap > best_overlap:
            best_overlap = overlap
            best_speaker = turn.raw_speaker
    if best_overlap > 0:
        return best_speaker

    midpoint = (word.start + word.end) / 2
    nearest = min(
        turns,
        key=lambda turn: 0.0
        if turn.start <= midpoint <= turn.end
        else min(abs(midpoint - turn.start), abs(midpoint - turn.end)),
    )
    return nearest.raw_speaker


def _speaker_for_word_sweep(word: TranscriptWord, turns: list[DiarizationTurn], start_index: int) -> tuple[str, int]:
    """Assign a word using a temporal sweep instead of scanning every turn."""
    if not turns:
        return "SPEAKER_UNKNOWN", 0
    index = min(max(start_index, 0), len(turns) - 1)
    while index + 1 < len(turns) and turns[index].end < word.start:
        index += 1
    candidates = [turns[index]]
    if index + 1 < len(turns):
        candidates.append(turns[index + 1])
    best = max(candidates, key=lambda turn: max(0.0, min(word.end, turn.end) - max(word.start, turn.start)))
    overlap = max(0.0, min(word.end, best.end) - max(word.start, best.start))
    if overlap > 0:
        return best.raw_speaker, index
    midpoint = (word.start + word.end) / 2
    nearest = min(candidates, key=lambda turn: min(abs(midpoint - turn.start), abs(midpoint - turn.end)))
    # Do not invent a speaker for words that are far from diarization evidence.
    distance = 0.0 if nearest.start <= midpoint <= nearest.end else min(abs(midpoint - nearest.start), abs(midpoint - nearest.end))
    return (nearest.raw_speaker if distance <= 2.0 else "SPEAKER_UNKNOWN"), index


def assign_speakers_and_group(
    words: Iterable[TranscriptWord],
    turns: Iterable[DiarizationTurn],
    pause_threshold: float = 1.5,
    max_segment_duration: float = 30.0,
) -> tuple[list[TranscriptSegment], dict[str, str]]:
    canonical_turns, speaker_map = canonicalize_turns(turns)
    ordered_words = sorted(words, key=lambda item: (item.start, item.end))
    groups: list[list[TranscriptWord]] = []

    turn_index = 0
    for word in ordered_words:
        word.speaker, turn_index = _speaker_for_word_sweep(word, canonical_turns, turn_index)
        if not groups:
            groups.append([word])
            continue
        current = groups[-1]
        previous = current[-1]
        must_split = (
            word.speaker != previous.speaker
            or word.start - previous.end > pause_threshold
            or word.end - current[0].start > max_segment_duration
        )
        if must_split:
            groups.append([word])
        else:
            current.append(word)

    segments: list[TranscriptSegment] = []
    for group in groups:
        text = "".join(word.text for word in group).strip()
        if not text:
            text = " ".join(word.text.strip() for word in group if word.text.strip())
        segments.append(
            TranscriptSegment(
                start=group[0].start,
                end=group[-1].end,
                speaker=group[0].speaker,
                text=text,
                words=group,
            )
        )
    return segments, speaker_map
