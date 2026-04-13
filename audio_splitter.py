"""
audio_splitter.py

音声分割メインモジュール。

処理フロー:
    1. 音声ファイルを読み込み（wav / mp3 / m4a 対応）
    2. モノラル変換
    3. VAD で音声フレーム区間を検出
    4. 指定秒数以上の無音を境界として発話単位にマージ
    5. 最小発話長未満のセグメントをノイズとして除外
    6. イン / アウト余白を付加
    7. 元音質のまま各区間を切り出し
    8. フェードイン / フェードアウトを適用
    9. ノーマライズ（ONの場合）
    10. wavで保存
"""

import json
import os
from typing import Callable, List, Optional, Tuple

from pydub import AudioSegment

from normalizer import normalize_audio
from speech_noise_classifier import analyze_speech_likeness
from transcription_labeler import build_transcription_label
from vad_processor import detect_speech_segments


# ──────────────────────────────────────────────
# 音声読み込み
# ──────────────────────────────────────────────

def load_audio(file_path: str) -> AudioSegment:
    """
    音声ファイルを読み込んで AudioSegment として返す。
    対応フォーマット: wav, mp3, m4a（mp3/m4a は ffmpeg が必要）。
    """
    ext = os.path.splitext(file_path)[1].lower()

    if ext == ".wav":
        return AudioSegment.from_wav(file_path)
    elif ext == ".mp3":
        return AudioSegment.from_mp3(file_path)
    elif ext in (".m4a", ".aac"):
        return AudioSegment.from_file(file_path, format="m4a")
    else:
        return AudioSegment.from_file(file_path)


# ──────────────────────────────────────────────
# 発話区間のマージ・ノイズ除外・余白付加
# ──────────────────────────────────────────────

def merge_and_pad_segments(
    speech_segments: List[Tuple[float, float]],
    min_silence_sec: float,
    in_margin_sec: float,
    out_margin_sec: float,
    audio_duration_sec: float,
    min_utterance_sec: float = 0.4,
) -> List[Tuple[float, float]]:
    """
    VAD が検出した音声区間を発話単位にまとめ、ノイズ除外・余白付加を行う。

    手順:
        1. 隣接する区間の間隔が min_silence_sec 未満 → マージ（同一発話）
        2. 間隔が min_silence_sec 以上 → 分割点として確定
        3. 合計長が min_utterance_sec 未満のセグメントをノイズとして除外
        4. 各区間に in_margin_sec / out_margin_sec の余白を付加
        5. 余白が隣接区間または音声端と重ならないようクランプ

    Args:
        speech_segments   : VAD が返した [(start_sec, end_sec), ...] リスト。
        min_silence_sec   : この秒数以上の無音で発話を分割する。
        in_margin_sec     : 発話開始前に追加する余白（秒）。
        out_margin_sec    : 発話終了後に追加する余白（秒）。
        audio_duration_sec: 元音声の総再生時間（秒）。
        min_utterance_sec : これ未満の発話長はノイズとして除外（秒）。

    Returns:
        余白付き発話区間のリスト [(start_sec, end_sec), ...]。
    """
    if not speech_segments:
        return []

    # ── Step 1: 無音が短い区間をマージ ──
    merged: List[List[float]] = [[speech_segments[0][0], speech_segments[0][1]]]

    for start, end in speech_segments[1:]:
        gap = start - merged[-1][1]
        if gap < min_silence_sec:
            merged[-1][1] = end  # 同一発話として結合
        else:
            merged.append([start, end])

    # ── Step 2: 最小発話長未満をノイズとして除外 ──
    filtered = [
        (s, e) for s, e in merged
        if (e - s) >= min_utterance_sec
    ]

    if not filtered:
        return []

    # ── Step 3: 余白を付加し境界をクランプ ──
    result: List[Tuple[float, float]] = []

    for start, end in filtered:
        new_start = max(0.0, start - in_margin_sec)
        new_end = min(audio_duration_sec, end + out_margin_sec)

        # 前区間のアウト余白と重なる場合は押し出す
        if result:
            new_start = max(new_start, result[-1][1])

        result.append((new_start, new_end))

    return result


# ──────────────────────────────────────────────
# フェードイン / フェードアウト
# ──────────────────────────────────────────────

def apply_fade(segment: AudioSegment, fade_ms: int) -> AudioSegment:
    """
    セグメントの先頭と末尾にリニアフェードを適用する。

    フェード時間がセグメント長の半分を超える場合は自動で短縮する。
    fade_ms が 0 以下の場合は何もしない。

    Args:
        segment : 対象の AudioSegment。
        fade_ms : フェード時間 (ms)。先頭と末尾に同じ長さを適用。

    Returns:
        フェード適用後の AudioSegment。
    """
    if fade_ms <= 0:
        return segment

    # セグメントが短すぎる場合はフェード時間を短縮
    max_fade = max(0, len(segment) // 2)
    actual_fade = min(fade_ms, max_fade)

    if actual_fade <= 0:
        return segment

    return segment.fade_in(actual_fade).fade_out(actual_fade)


# ──────────────────────────────────────────────
# メイン処理
# ──────────────────────────────────────────────

def split_audio(
    file_path: str,
    output_dir: str,
    min_silence_sec: float = 3.0,
    in_margin_sec: float = 0.5,
    out_margin_sec: float = 0.5,
    silence_threshold_db: float = -45.0,
    vad_mode: int = 1,
    normalize: bool = True,
    enable_labeling: bool = True,
    label_model_mode: str = "accuracy",
    target_dbfs: float = -20.0,
    min_utterance_sec: float = 0.4,
    fade_ms: int = 400,
    progress_callback: Optional[Callable[[Optional[float], Optional[str]], None]] = None,
) -> int:
    """
    音声ファイルを無音区間で分割し、連番 WAV として保存する。

    Args:
        file_path           : 入力音声ファイルのパス。
        output_dir          : 出力先フォルダ。存在しない場合は自動作成。
        min_silence_sec     : 分割とみなす無音の最小秒数。
        in_margin_sec       : 発話開始前の余白（秒）。
        out_margin_sec      : 発話終了後の余白（秒）。
        silence_threshold_db: これ以下のエネルギーは強制無音扱い (dBFS)。
        vad_mode            : webrtcvad の攻撃性（0〜3）。
        normalize           : True なら各チャンクを target_dbfs にノーマライズ。
        target_dbfs         : ノーマライズ目標音量 (dBFS)。
        min_utterance_sec   : これ未満のセグメントはノイズとして除外（秒）。
        fade_ms             : フェードイン/アウトの時間 (ms)。0 で無効。
        progress_callback   : (progress: float | None, message: str | None) を受け取る関数。

    Returns:
        出力ファイル数（int）。
    """

    def log(msg: str) -> None:
        manifest_logs.append(msg)
        if progress_callback:
            progress_callback(None, msg)

    def set_progress(val: float) -> None:
        if progress_callback:
            progress_callback(val, None)

    manifest_logs: List[str] = []

    # ── Step 1: 読み込み ──
    log("処理開始")
    set_progress(0.03)
    log(f"読み込み中: {os.path.basename(file_path)}")

    audio = load_audio(file_path)
    duration_sec = len(audio) / 1000.0
    log(
        f"音声長: {duration_sec:.1f} 秒 | "
        f"サンプリングレート: {audio.frame_rate} Hz | "
        f"チャンネル: {audio.channels}"
    )
    set_progress(0.08)

    # ── Step 2: モノラル変換（VAD 処理用） ──
    log("モノラル変換中...")
    audio_mono = audio.set_channels(1)
    set_progress(0.12)

    # ── Step 3: VAD で音声区間検出 ──
    log(
        f"VAD で音声区間を検出中... "
        f"(モード: {vad_mode} | 無音閾値: {silence_threshold_db} dBFS)"
    )
    set_progress(0.18)

    speech_segments = detect_speech_segments(
        audio_mono,
        vad_mode=vad_mode,
        silence_threshold_db=silence_threshold_db,
        frame_duration_ms=20,
    )

    if not speech_segments:
        raise ValueError(
            "音声区間が検出されませんでした。\n"
            "無音しきい値を上げる（例: -45 → -40）か、"
            "VADモードを下げて（例: 1 → 0）みてください。"
        )

    log(f"VAD 検出区間数: {len(speech_segments)}")
    set_progress(0.38)

    # ── Step 4: マージ・ノイズ除外・余白付加 ──
    log(
        f"分割区間を計算中... "
        f"(無音秒数: {min_silence_sec}s | 最小発話長: {min_utterance_sec}s)"
    )
    split_segments = merge_and_pad_segments(
        speech_segments,
        min_silence_sec=min_silence_sec,
        in_margin_sec=in_margin_sec,
        out_margin_sec=out_margin_sec,
        audio_duration_sec=duration_sec,
        min_utterance_sec=min_utterance_sec,
    )

    if not split_segments:
        raise ValueError(
            "有効な発話区間が見つかりませんでした。\n"
            "最小発話長を短くするか、しきい値を調整してください。"
        )

    log(f"検出発話数: {len(split_segments)}")
    set_progress(0.45)

    # ── Step 5〜8: 切り出し・フェード・ノーマライズ・保存 ──
    os.makedirs(output_dir, exist_ok=True)
    # 再実行時に古い連番 WAV が残ると内容確認を誤りやすいため、出力前に掃除する
    for name in os.listdir(output_dir):
        if name.lower().endswith(".wav"):
            os.remove(os.path.join(output_dir, name))

    total = len(split_segments)
    log(f"分割・保存開始 (候補 {total} ファイル)...")
    manifest_segments = []
    saved_count = 0

    for i, (start, end) in enumerate(split_segments):
        set_progress(0.45 + 0.53 * (i / total))

        start_ms = int(start * 1000)
        end_ms = int(end * 1000)

        # 元の音質（サンプリングレート・チャンネル数）で切り出し
        segment = audio[start_ms:end_ms]

        speech_analysis = analyze_speech_likeness(segment)
        if not speech_analysis["keep"]:
            log(
                "  除外: 明確なノイズ候補 "
                f"({start:.2f}s 〜 {end:.2f}s | "
                f"voiced={speech_analysis['voiced_ratio']}, "
                f"band={speech_analysis['speech_band_ratio']}, "
                f"flatness={speech_analysis['spectral_flatness']}, "
                f"zcr={speech_analysis['zcr']})"
            )
            continue

        # フェードイン / フェードアウト
        segment = apply_fade(segment, fade_ms)

        # ノーマライズ
        if normalize:
            segment = normalize_audio(segment, target_dbfs=target_dbfs)

        transcription_label = (
            build_transcription_label(segment, label_model_mode=label_model_mode)
            if enable_labeling
            else None
        )

        # 001.wav, 002_ラベル.wav ... 形式で保存
        saved_count += 1
        filename = f"{saved_count:03d}.wav"
        if transcription_label:
            filename = f"{saved_count:03d}_{transcription_label}.wav"
        output_path = os.path.join(output_dir, filename)
        segment.export(output_path, format="wav")
        manifest_segments.append(
            {
                "index": saved_count,
                "filename": filename,
                "transcription_label": transcription_label,
                "start_sec": round(start, 6),
                "end_sec": round(end, 6),
                "duration_sec": round(end - start, 6),
            }
        )

        log(
            f"  保存: {filename}  "
            f"({start:.2f}s 〜 {end:.2f}s | 長さ: {end - start:.2f}s)"
        )

    manifest = {
        "source_file": os.path.abspath(file_path),
        "output_dir": os.path.abspath(output_dir),
        "parameters": {
            "min_silence_sec": min_silence_sec,
            "in_margin_sec": in_margin_sec,
            "out_margin_sec": out_margin_sec,
            "silence_threshold_db": silence_threshold_db,
            "vad_mode": vad_mode,
            "normalize": normalize,
            "enable_labeling": enable_labeling,
            "label_model_mode": label_model_mode,
            "target_dbfs": target_dbfs,
            "min_utterance_sec": min_utterance_sec,
            "fade_ms": fade_ms,
        },
        "segments": manifest_segments,
    }

    manifest_path = os.path.join(output_dir, "segments.json")
    log_path = os.path.join(output_dir, "process.log")

    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)
    with open(log_path, "w", encoding="utf-8") as f:
        f.write("\n".join(manifest_logs) + "\n")

    set_progress(1.0)
    log(f"出力ファイル数: {saved_count}")
    log(f"区間情報: {os.path.basename(manifest_path)}")
    log(f"ログ: {os.path.basename(log_path)}")
    log("完了")

    return saved_count
