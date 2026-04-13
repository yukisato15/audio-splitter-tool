"""
speech_noise_classifier.py

音声チャンクが「人の声らしいか / 明確なノイズか」を保守的に判定する。
曖昧な場合は削除せず残す方針を前提とする。
"""

from __future__ import annotations

from typing import Dict

import numpy as np
import webrtcvad
from pydub import AudioSegment

from vad_processor import convert_to_vad_format, frame_generator

def _spectral_flatness(frame: np.ndarray) -> float:
    spectrum = np.abs(np.fft.rfft(frame * np.hanning(len(frame)))) + 1e-12
    geo = float(np.exp(np.mean(np.log(spectrum))))
    arith = float(np.mean(spectrum))
    return geo / arith


def analyze_speech_likeness(audio: AudioSegment) -> Dict[str, float | bool | str]:
    """
    音響特徴から人声らしさを評価する。

    Returns:
        {
            "keep": bool,
            "reason": str,
            "duration_sec": float,
            "voiced_ratio": float,
            "speech_band_ratio": float,
            "spectral_flatness": float,
            "zcr": float,
        }
    """
    pcm = convert_to_vad_format(audio)
    samples = np.frombuffer(pcm.raw_data, dtype=np.int16).astype(np.float64)
    duration_sec = len(samples) / float(pcm.frame_rate) if len(samples) else 0.0

    if duration_sec <= 0.0 or len(samples) < 320:
        return {
            "keep": False,
            "reason": "too_short",
            "duration_sec": duration_sec,
            "voiced_ratio": 0.0,
            "speech_band_ratio": 0.0,
            "spectral_flatness": 1.0,
            "zcr": 0.0,
        }

    vad = webrtcvad.Vad(1)
    voiced_flags = []
    flatness_values = []
    for frame_bytes, _ in frame_generator(20, pcm.raw_data):
        try:
            is_voiced = bool(vad.is_speech(frame_bytes, 16000))
        except Exception:
            is_voiced = False
        voiced_flags.append(is_voiced)

        frame = np.frombuffer(frame_bytes, dtype=np.int16).astype(np.float64)
        if len(frame):
            flatness_values.append(_spectral_flatness(frame))

    voiced_ratio = float(np.mean(voiced_flags)) if voiced_flags else 0.0
    spectral_flatness = float(np.mean(flatness_values)) if flatness_values else 1.0

    spectrum = np.abs(np.fft.rfft(samples * np.hanning(len(samples)))) ** 2
    freqs = np.fft.rfftfreq(len(samples), d=1.0 / pcm.frame_rate)
    total_power = float(np.sum(spectrum)) + 1e-12
    speech_band = (freqs >= 250) & (freqs <= 4000)
    speech_band_ratio = float(np.sum(spectrum[speech_band]) / total_power)

    zcr = float(np.mean(np.abs(np.diff(np.signbit(samples))))) if len(samples) > 1 else 0.0

    obvious_noise = (
        voiced_ratio < 0.08
        and speech_band_ratio < 0.72
        and spectral_flatness > 0.55
        and zcr > 0.09
    )

    if obvious_noise:
        keep = False
        reason = "obvious_noise"
    else:
        keep = True
        reason = "keep_or_ambiguous"

    return {
        "keep": keep,
        "reason": reason,
        "duration_sec": duration_sec,
        "voiced_ratio": round(voiced_ratio, 4),
        "speech_band_ratio": round(speech_band_ratio, 4),
        "spectral_flatness": round(spectral_flatness, 4),
        "zcr": round(zcr, 4),
    }
