"""
transcription_labeler.py

faster-whisper を使って音声チャンクの短い日本語ラベルを生成する。
失敗時は None を返し、ファイル名は従来の連番のまま残す。
"""

from __future__ import annotations

import os
import re
import tempfile
from functools import lru_cache
from typing import Optional

from pydub import AudioSegment

try:
    from faster_whisper import WhisperModel
except Exception:
    WhisperModel = None


ACCURACY_MODEL_SIZE = os.environ.get("WHISPER_LABEL_ACCURACY_MODEL", "small")
SPEED_FAST_MODEL_SIZE = os.environ.get("WHISPER_LABEL_SPEED_FAST_MODEL", "tiny")
SPEED_FALLBACK_MODEL_SIZE = os.environ.get("WHISPER_LABEL_SPEED_FALLBACK_MODEL", "small")
MAX_LABEL_CHARS = 12
TRANSCRIBE_WINDOWS_MS = (2000, 3500, 5000)


def _sanitize_label(text: str) -> str:
    text = text.strip()
    text = re.sub(r"\s+", "", text)
    text = re.sub(r"[^0-9A-Za-zぁ-んァ-ン一-龯ー]+", "_", text)
    text = text.strip("_")
    return text[:MAX_LABEL_CHARS]


@lru_cache(maxsize=4)
def _get_model(model_size: str) -> Optional["WhisperModel"]:
    if WhisperModel is None:
        return None
    return WhisperModel(model_size, device="cpu", compute_type="int8")


def _is_japanese_like(text: str) -> bool:
    if not text:
        return False

    stripped = text.replace("_", "")
    if len(stripped) < 2:
        return False

    jp_chars = re.findall(r"[ぁ-んァ-ン一-龯ー]", stripped)
    ascii_chars = re.findall(r"[A-Za-z0-9]", stripped)

    # 日本語名として成立しない短すぎる/ASCII 偏重/同字連打を弾く
    if len(jp_chars) < max(2, len(stripped) // 3):
        return False
    if len(ascii_chars) > len(jp_chars):
        return False
    if re.fullmatch(r"(.)\1{2,}", stripped):
        return False
    if len(set(stripped)) == 1:
        return False

    return True


def _transcribe_once(audio: AudioSegment, model_size: str) -> Optional[str]:
    model = _get_model(model_size)
    if model is None:
        return None

    for window_ms in TRANSCRIBE_WINDOWS_MS:
        clip = audio[:window_ms].set_channels(1)
        if len(clip) < 300:
            return None

        temp_path = None
        try:
            with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
                temp_path = tmp.name
            clip.export(temp_path, format="wav")

            segments, info = model.transcribe(
                temp_path,
                language="ja",
                beam_size=1,
                best_of=1,
                vad_filter=False,
                condition_on_previous_text=False,
                temperature=0.0,
                word_timestamps=False,
            )
            texts = [seg.text.strip() for seg in segments if seg.text.strip()]
            if not texts:
                continue

            label = _sanitize_label("".join(texts))
            if not label:
                continue

            if getattr(info, "language", None) not in (None, "ja"):
                continue

            return label
        except Exception:
            return None
        finally:
            if temp_path and os.path.exists(temp_path):
                os.remove(temp_path)

    return None


def build_transcription_label(
    audio: AudioSegment,
    label_model_mode: str = "accuracy",
) -> Optional[str]:
    if label_model_mode == "speed":
        fast_label = _transcribe_once(audio, SPEED_FAST_MODEL_SIZE)
        if fast_label and _is_japanese_like(fast_label):
            return fast_label

        if SPEED_FALLBACK_MODEL_SIZE == SPEED_FAST_MODEL_SIZE:
            return fast_label

        fallback_label = _transcribe_once(audio, SPEED_FALLBACK_MODEL_SIZE)
        if fallback_label:
            return fallback_label

        return fast_label

    return _transcribe_once(audio, ACCURACY_MODEL_SIZE)
