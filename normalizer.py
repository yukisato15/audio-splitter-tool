"""
normalizer.py

RMS ベースの音量ノーマライズモジュール。
在宅収録でマイクや音量がばらつく場合に、
各チャンクを目標 dBFS へ揃える。
"""

import numpy as np
from pydub import AudioSegment


def calculate_rms_dbfs(audio: AudioSegment) -> float:
    """
    音声全体の RMS エネルギーを dBFS 単位で返す。

    - ステレオの場合は両チャンネルを平均してから RMS を計算。
    - 完全な無音（全ゼロ）の場合は -inf を返す。
    """
    samples = np.array(audio.get_array_of_samples(), dtype=np.float64)

    # ステレオの場合は (N, 2) にリシェイプして平均
    if audio.channels == 2:
        samples = samples.reshape(-1, 2).mean(axis=1)

    if len(samples) == 0:
        return -float("inf")

    rms = np.sqrt(np.mean(samples ** 2))
    if rms == 0.0:
        return -float("inf")

    # sample_width バイト数から最大振幅を算出
    max_amplitude = float(2 ** (audio.sample_width * 8 - 1))
    return 20.0 * np.log10(rms / max_amplitude)


def normalize_audio(
    audio: AudioSegment,
    target_dbfs: float = -20.0,
) -> AudioSegment:
    """
    RMS ベースで音声を目標 dBFS にノーマライズする。

    現在の RMS と目標 dBFS の差分をゲインとして適用する。
    無音クリップは変更しない。

    Args:
        audio      : 入力音声。
        target_dbfs: 目標音量 (dBFS)。デフォルトは -20.0 dBFS。

    Returns:
        ゲイン調整後の AudioSegment。
    """
    current_dbfs = calculate_rms_dbfs(audio)

    # 完全無音はそのまま返す
    if current_dbfs == -float("inf"):
        return audio

    gain_db = target_dbfs - current_dbfs
    return audio.apply_gain(gain_db)
