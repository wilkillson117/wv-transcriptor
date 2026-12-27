"""Limpieza de texto, párrafos y asignación de hablantes (sin dependencias pesadas)."""

from __future__ import annotations

import re
from dataclasses import dataclass

from . import configuracion as C


@dataclass
class Word:
    start: float
    end: float
    text: str  # incluye el espacio inicial, como lo entrega faster-whisper
    speaker: str | None = None


@dataclass
class Turn:
    start: float
    end: float
    speaker: str


def fmt_ts(seconds: float) -> str:
    s = int(seconds)
    return f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}"


# ---------------------------------------------------------------- limpieza

_LOOP_RE = re.compile(r"((?:\S+[\s,.;]+){1,4}?)\1{3,}", re.IGNORECASE)

# Frases "fantasma" que Whisper inventa en ruido/silencio (herencia de subtítulos de YouTube).
_HALLUCINATION_RE = re.compile(
    r"[¡¿]?[^.!?¡¿]*(?:suscr[ií]b[ea]te|activa la campanita|dale (?:a )?like|"
    r"gracias por ver(?: el v[ií]deo)?|subt[ií]tulos (?:realizados|por)|amara\.org|"
    r"nos vemos en el pr[oó]ximo v[ií]deo)[^.!?]*[.!?]*\s*",
    re.IGNORECASE,
)


def collapse_loops(text: str) -> str:
    """Reduce frases cortas repetidas 4+ veces seguidas (alucinación típica) a 2."""
    return _LOOP_RE.sub(lambda m: m.group(1) * 2, text + " ").strip()


def remove_hallucinations(text: str) -> str:
    return re.sub(r"\s{2,}", " ", _HALLUCINATION_RE.sub(" ", text)).strip()


def clean(text: str) -> str:
    return collapse_loops(remove_hallucinations(text))


# ---------------------------------------------------------------- sin hablantes

def build_paragraphs(segments: list[tuple[float, float, str]]) -> list[tuple[float, str]]:
    """Agrupa segmentos (inicio, fin, texto) en párrafos por pausas y longitud."""
    paragraphs: list[tuple[float, str]] = []
    cur_start: float | None = None
    cur_text = ""
    last_end = 0.0
    last_seg = None
    for start, end, text in segments:
        text = remove_hallucinations(text.strip())
        if not text or text == last_seg:  # descarta repeticiones exactas consecutivas
            continue
        last_seg = text
        if cur_start is not None and _should_break(cur_text, start - last_end, C.PARAGRAPH_PAUSE_S):
            paragraphs.append((cur_start, cur_text))
            cur_start, cur_text = None, ""
        if cur_start is None:
            cur_start, cur_text = start, text
        else:
            cur_text += " " + text
        last_end = end
    if cur_start is not None:
        paragraphs.append((cur_start, cur_text))
    return [(s, collapse_loops(t)) for s, t in paragraphs]


def _should_break(cur_text: str, gap: float, pause: float) -> bool:
    ends_sentence = cur_text.rstrip()[-1:] in ".?!…"
    return (
        gap >= pause
        or (len(cur_text) >= C.PARAGRAPH_SOFT_CHARS and ends_sentence)
        or len(cur_text) >= C.PARAGRAPH_HARD_CHARS
    )


# ---------------------------------------------------------------- con hablantes

def assign_speakers(words: list[Word], turns: list[Turn]) -> None:
    """Asigna a cada palabra el turno con mayor solapamiento (barrido lineal).

    Si no solapa con ningún turno, toma el más cercano solo si está a menos de
    NEAREST_SPEAKER_MAX_GAP_S; si no, queda en None (no se inventa hablante).
    """
    turns = sorted(turns, key=lambda t: (t.start, t.end))
    j = 0
    for w in words:
        while j < len(turns) and turns[j].end <= w.start:
            j += 1
        best, best_ov = None, 0.0
        k = j
        while k < len(turns) and turns[k].start < w.end:
            ov = min(w.end, turns[k].end) - max(w.start, turns[k].start)
            if ov > best_ov:
                best, best_ov = turns[k].speaker, ov
            k += 1
        if best is None:
            mid = (w.start + w.end) / 2
            cands = [t for t in turns[max(0, j - 1): j + 1]]
            if cands:
                near = min(cands, key=lambda t: _distance(mid, t))
                if _distance(mid, near) <= C.NEAREST_SPEAKER_MAX_GAP_S:
                    best = near.speaker
        w.speaker = best


def _distance(t: float, turn: Turn) -> float:
    if turn.start <= t <= turn.end:
        return 0.0
    return min(abs(t - turn.start), abs(t - turn.end))


def smooth_by_sentence(words: list[Word]) -> None:
    """Si un hablante domina >=70 % de una oración, se le asigna entera.

    Corrige palabras sueltas mal asignadas en los bordes de turno, sin fusionar
    oraciones donde de verdad hablan dos personas.
    """
    start = 0
    for i, w in enumerate(words):
        if w.text.rstrip()[-1:] in ".?!…" or i == len(words) - 1:
            sent = words[start: i + 1]
            dur: dict[str, float] = {}
            for x in sent:
                if x.speaker:
                    dur[x.speaker] = dur.get(x.speaker, 0.0) + max(x.end - x.start, 0.01)
            total = sum(dur.values())
            if total:
                top = max(dur, key=dur.get)
                if dur[top] / total >= C.SENTENCE_MAJORITY:
                    for x in sent:
                        x.speaker = top
            start = i + 1


def build_speaker_paragraphs(words: list[Word]) -> tuple[list[tuple[float, str, str]], int]:
    """Párrafos (inicio, etiqueta, texto): uno por turno de hablante.

    Las palabras sin hablante heredan el hablante anterior (o el primero conocido
    si están al inicio). Etiquetas por orden de aparición: "Hablante 1", "Hablante 2"...
    """
    first_known = next((w.speaker for w in words if w.speaker), None)
    prev = first_known
    for w in words:
        if w.speaker is None:
            w.speaker = prev
        prev = w.speaker

    labels: dict[str | None, str] = {}
    paragraphs: list[list] = []  # [inicio, speaker, texto, fin]
    for w in words:
        if w.speaker not in labels:
            labels[w.speaker] = f"Hablante {len(labels) + 1}" if w.speaker else "Hablante ?"
        if paragraphs:
            p = paragraphs[-1]
            if p[1] == w.speaker and not _should_break(p[2], w.start - p[3], C.SPEAKER_PARAGRAPH_PAUSE_S):
                p[2] += w.text
                p[3] = w.end
                continue
        paragraphs.append([w.start, w.speaker, w.text, w.end])

    out: list[tuple[float, str, str]] = []
    for start, spk, text, _ in paragraphs:
        text = clean(text.strip())
        if text:
            out.append((start, labels[spk], text))
    return out, sum(1 for k in labels if k)