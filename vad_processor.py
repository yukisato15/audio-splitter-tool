"""
vad_processor.py

VAD（Voice Activity Detection）モジュール。
webrtcvad を使用してフレーム単位に音声/無音を判定し、
エネルギー閾値と組み合わせて音声区間リストを返す。
"""

from typing import Generator, List, Tuple

import numpy as np
import webrtcvad
from pydub import AudioSegment


# ──────────────────────────────────────────────
# フォーマット変換
# ──────────────────────────────────────────────

def convert_to_vad_format(audio: AudioSegment) -> AudioSegment:
    """
    音声を webrtcvad が要求するフォーマットへ変換する。
    - モノラル
    - 16000 Hz サンプリングレート
    - 16bit PCM (sample_width=2)
    """
    audio = audio.set_channels(1)        # モノラル変換
    audio = audio.set_frame_rate(16000)  # 16kHz リサンプリング
    audio = audio.set_sample_width(2)    # 16bit PCM
    return audio


# ──────────────────────────────────────────────
# フレーム分割
# ──────────────────────────────────────────────

def frame_generator(
    frame_duration_ms: int,
    raw_audio: bytes,
    sample_rate: int = 16000,
) -> Generator[Tuple[bytes, float], None, None]:
    """
    生 PCM データをフレームに分割するジェネレータ。

    Args:
        frame_duration_ms: フレーム長 (ms)。webrtcvad は 10 / 20 / 30 ms のみ対応。
        raw_audio        : 16kHz 16bit モノラルの生 PCM バイト列。
        sample_rate      : サンプリングレート（デフォルト 16000）。

    Yields:
        (frame_bytes, timestamp_sec) のタプル。
    """
    bytes_per_sample = 2  # 16bit = 2 bytes
    samples_per_frame = int(sample_rate * frame_duration_ms / 1000)
    frame_size = samples_per_frame * bytes_per_sample

    offset = 0
    timestamp = 0.0
    step = frame_duration_ms / 1000.0

    while offset + frame_size <= len(raw_audio):
        yield raw_audio[offset : offset + frame_size], timestamp
        offset += frame_size
        timestamp += step


# ──────────────────────────────────────────────
# エネルギー計算
# ──────────────────────────────────────────────

def get_frame_energy_dbfs(frame_data: bytes) -> float:
    """
    フレームの RMS エネルギーを dBFS 単位で返す。
    無音（全ゼロ）フレームは -inf を返す。
    """
    samples = np.frombuffer(frame_data, dtype=np.int16).astype(np.float64)
    if len(samples) == 0:
        return -float("inf")

    rms = np.sqrt(np.mean(samples ** 2))
    if rms == 0.0:
        return -float("inf")

    # 16bit の最大振幅 32768 を基準とした dBFS
    return 20.0 * np.log10(rms / 32768.0)


# ──────────────────────────────────────────────
# 音声区間検出（メイン関数）
# ──────────────────────────────────────────────

def detect_speech_segments(
    audio: AudioSegment,
    vad_mode: int = 1,
    silence_threshold_db: float = -45.0,
    frame_duration_ms: int = 20,
) -> List[Tuple[float, float]]:
    """
    VAD とエネルギー閾値を組み合わせて音声区間を検出する。

    判定ルール（AND 条件）:
        - webrtcvad が「音声あり」と判定
        - フレームのエネルギーが silence_threshold_db を超える

    Args:
        audio               : 入力音声（任意フォーマット・サンプリングレート可）。
        vad_mode            : webrtcvad の攻撃性モード（0=緩め 〜 3=厳しめ）。
        silence_threshold_db: これ以下のエネルギーは強制的に無音扱い (dBFS)。
        frame_duration_ms   : フレーム長 (ms)。10 または 20 を推奨。

    Returns:
        [(start_sec, end_sec), ...] 音声区間のリスト（秒単位）。
    """
    # VAD 用フォーマットに変換
    pcm_audio = convert_to_vad_format(audio)
    raw_data = pcm_audio.raw_data

    vad = webrtcvad.Vad(vad_mode)

    # フレームごとに音声 / 無音を判定
    strong_speech_flags: List[bool] = []
    weak_speech_flags: List[bool] = []
    timestamps: List[float] = []

    rescue_threshold_db = silence_threshold_db - 10.0
    weak_run_min_frames = max(1, int(0.30 / (frame_duration_ms / 1000.0)))
    rescue_neighbor_max_frames = max(1, int(0.60 / (frame_duration_ms / 1000.0)))

    for frame, timestamp in frame_generator(frame_duration_ms, raw_data):
        # webrtcvad による音声判定
        try:
            vad_result = vad.is_speech(frame, 16000)
        except Exception:
            vad_result = False

        # エネルギー閾値による追加フィルタ（閾値未満は強制無音）
        energy = get_frame_energy_dbfs(frame)
        strong_speech_flags.append(vad_result and (energy > silence_threshold_db))
        weak_speech_flags.append(vad_result and (energy > rescue_threshold_db))
        timestamps.append(timestamp)

    if not strong_speech_flags:
        return []

    speech_flags = strong_speech_flags[:]

    # 低音量でも、強い発話の近くで連続している区間は静かな発話として救済する
    run_start = None
    for i, is_weak in enumerate(weak_speech_flags + [False]):
        if is_weak and run_start is None:
            run_start = i
        elif not is_weak and run_start is not None:
            left = max(0, run_start - rescue_neighbor_max_frames)
            right = min(len(strong_speech_flags), i + rescue_neighbor_max_frames)
            has_neighboring_strong = any(strong_speech_flags[left:run_start]) or any(
                strong_speech_flags[i:right]
            )
            if (i - run_start) >= weak_run_min_frames and has_neighboring_strong:
                for j in range(run_start, i):
                    speech_flags[j] = True
            run_start = None

    # 連続する音声フレームをまとめて区間 (start, end) に変換
    segments: List[Tuple[float, float]] = []
    in_speech = False
    seg_start = 0.0

    for is_speech, ts in zip(speech_flags, timestamps):
        if is_speech and not in_speech:
            # 音声開始
            in_speech = True
            seg_start = ts
        elif not is_speech and in_speech:
            # 音声終了
            in_speech = False
            segments.append((seg_start, ts))

    # 末尾フレームが音声のまま終わった場合
    if in_speech and timestamps:
        end_ts = timestamps[-1] + frame_duration_ms / 1000.0
        segments.append((seg_start, end_ts))

    return segments
