"""
gui.py

音声自動分割ツール メイン GUI モジュール。
- 複数ファイル選択 / ドラッグ＆ドロップ対応
- 設定はポップアップパネルに集約（右上の設定ボタン）
- ファイルごとにサブフォルダを自動作成
"""

import os
import re
import threading
import traceback
from typing import List, Optional

import customtkinter as ctk
from tkinter import filedialog, messagebox

from ffmpeg_utils import locate_ffmpeg

try:
    from tkinterdnd2 import TkinterDnD, DND_FILES
    HAS_DND = True
except ImportError:
    HAS_DND = False


# ──────────────────────────────────────────────
# D&D 対応ウィンドウ
# ──────────────────────────────────────────────

def _make_root() -> ctk.CTk:
    if HAS_DND:
        class DnDCTk(ctk.CTk, TkinterDnD.DnDWrapper):
            def __init__(self):
                super().__init__()
                self.TkdndVersion = TkinterDnD._require(self)
        return DnDCTk()
    return ctk.CTk()


def _parse_drop_paths(data: str) -> List[str]:
    paths = []
    for match in re.finditer(r'\{([^}]+)\}|([^\s{}]+)', data):
        path = match.group(1) or match.group(2)
        if path:
            paths.append(path)
    return paths


# ──────────────────────────────────────────────
# 設定パネル（トップレベルウィンドウ）
# ──────────────────────────────────────────────

class SettingsPanel(ctk.CTkToplevel):
    """設定項目をまとめたポップアップウィンドウ。"""

    def __init__(self, parent, vars_: dict):
        super().__init__(parent)
        self.title("設定")
        self.geometry("480x480")
        self.resizable(False, False)
        self.grab_set()  # モーダル

        self._vars = vars_
        self._build()

    def _build(self) -> None:
        pad = {"padx": 20, "pady": 7}

        frame = ctk.CTkFrame(self, fg_color="transparent")
        frame.pack(fill="both", expand=True, padx=8, pady=8)
        frame.columnconfigure(2, weight=1)

        def row(r, label, var, hint="", width=100):
            ctk.CTkLabel(frame, text=label, anchor="w").grid(
                row=r, column=0, sticky="w", **pad
            )
            e = ctk.CTkEntry(frame, textvariable=var, width=width)
            e.grid(row=r, column=1, sticky="w", **pad)
            if hint:
                ctk.CTkLabel(
                    frame, text=hint, text_color="gray",
                    anchor="w", wraplength=200, font=ctk.CTkFont(size=11)
                ).grid(row=r, column=2, sticky="w", **pad)
            return e

        v = self._vars
        row(0, "無音秒数 (秒)",      v["silence_sec"],       "この秒数以上の無音で分割")
        row(1, "イン余白 (秒)",       v["in_margin"],         "発話開始前の余白")
        row(2, "アウト余白 (秒)",     v["out_margin"],        "発話終了後の余白")
        row(3, "無音しきい値 (dBFS)", v["silence_threshold"], "-40: 環境音あり  -45: 標準  -50: 厳しめ")
        row(4, "VADモード (0〜3)",    v["vad_mode"],          "0: 緩め  1: 標準  3: 厳しめ")
        row(5, "最小発話長 (秒)",     v["min_utterance"],     "これ未満はノイズとして除外")
        row(6, "フェード時間 (ms)",   v["fade_ms"],           "先頭/末尾のフェード長（0で無効）")

        # 区切り線
        ctk.CTkFrame(frame, height=1, fg_color=("gray70", "gray40")).grid(
            row=7, column=0, columnspan=3, sticky="ew", padx=20, pady=6
        )

        # 文字起こしラベル
        ctk.CTkLabel(frame, text="ファイル名ラベル", anchor="w").grid(
            row=8, column=0, sticky="w", **pad
        )
        ctk.CTkCheckBox(
            frame,
            text="先頭音声から自動生成（既定 ON）",
            variable=v["labeling"],
        ).grid(row=8, column=1, columnspan=2, sticky="w", **pad)

        ctk.CTkLabel(frame, text="ラベル精度", anchor="w").grid(
            row=9, column=0, sticky="w", **pad
        )
        ctk.CTkComboBox(
            frame,
            variable=v["label_quality"],
            values=["精度重視", "速度重視"],
            width=120,
            state="readonly",
        ).grid(row=9, column=1, sticky="w", **pad)

        # ノーマライズ
        ctk.CTkLabel(frame, text="自動ノーマライズ", anchor="w").grid(
            row=10, column=0, sticky="w", **pad
        )
        self._norm_cb = ctk.CTkCheckBox(
            frame, text="有効（RMS ベース）",
            variable=v["normalize"],
            command=self._on_normalize_toggle,
        )
        self._norm_cb.grid(row=10, column=1, columnspan=2, sticky="w", **pad)

        self._target_entry = row(11, "目標音量 (dBFS)", v["target_dbfs"], "ノーマライズ時の目標音量")
        self._on_normalize_toggle()  # 初期状態を反映

        # 閉じるボタン
        ctk.CTkButton(self, text="閉じる", command=self.destroy).pack(pady=(0, 12))

    def _on_normalize_toggle(self) -> None:
        state = "normal" if self._vars["normalize"].get() else "disabled"
        self._target_entry.configure(state=state)


# ──────────────────────────────────────────────
# メイン GUI
# ──────────────────────────────────────────────

class AudioSplitterGUI:
    """音声自動分割ツールのメイン GUI クラス。"""

    SUPPORTED_EXTS = {".wav", ".mp3", ".m4a"}

    def __init__(self) -> None:
        ctk.set_appearance_mode("System")
        ctk.set_default_color_theme("blue")

        self.root = _make_root()
        self.root.title("音声自動分割ツール")
        self.root.geometry("680x820")
        self.root.minsize(560, 680)

        self.selected_files: List[str] = []
        self._file_rows: List[ctk.CTkFrame] = []

        self._init_setting_vars()
        self._build_ui()

    # ──────────────────────────────────────────
    # 設定変数の初期化
    # ──────────────────────────────────────────

    def _init_setting_vars(self) -> None:
        """設定パネルで使う StringVar / BooleanVar をまとめて初期化する。"""
        self.silence_sec_var       = ctk.StringVar(value="3")
        self.in_margin_var         = ctk.StringVar(value="0.5")
        self.out_margin_var        = ctk.StringVar(value="0.5")
        self.silence_threshold_var = ctk.StringVar(value="-45")
        self.vad_mode_var          = ctk.StringVar(value="1")
        self.min_utterance_var     = ctk.StringVar(value="0.4")
        self.fade_ms_var           = ctk.StringVar(value="400")
        self.labeling_var          = ctk.BooleanVar(value=True)
        self.label_quality_var     = ctk.StringVar(value="精度重視")
        self.normalize_var         = ctk.BooleanVar(value=False)   # デフォルト OFF
        self.target_dbfs_var       = ctk.StringVar(value="-20")

    # ──────────────────────────────────────────
    # UI 構築
    # ──────────────────────────────────────────

    def _build_ui(self) -> None:
        self.root.rowconfigure(0, weight=0)  # ヘッダー（固定）
        self.root.rowconfigure(1, weight=3)  # ファイルエリア（スクロール）
        self.root.rowconfigure(2, weight=0)  # 出力フォルダ（固定）
        self.root.rowconfigure(3, weight=0)  # 実行ボタン（固定）
        self.root.rowconfigure(4, weight=2)  # ログ（拡張）
        self.root.columnconfigure(0, weight=1)

        self._build_header()
        self._build_file_area()
        self._build_output_section()
        self._build_run_section()
        self._build_log_section()

    # ── ヘッダー（タイトル + 設定ボタン）──────

    def _build_header(self) -> None:
        header = ctk.CTkFrame(self.root, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", padx=14, pady=(14, 4))
        header.columnconfigure(0, weight=1)

        ctk.CTkLabel(
            header,
            text="音声自動分割ツール",
            font=ctk.CTkFont(size=22, weight="bold"),
            anchor="w",
        ).grid(row=0, column=0, sticky="w")

        ctk.CTkButton(
            header,
            text="⚙  設定",
            width=90,
            height=32,
            command=self._open_settings,
        ).grid(row=0, column=1, sticky="e")

    # ── ファイルエリア ─────────────────────────

    def _build_file_area(self) -> None:
        outer = ctk.CTkFrame(self.root)
        outer.grid(row=1, column=0, sticky="nsew", padx=14, pady=4)
        outer.rowconfigure(1, weight=1)
        outer.columnconfigure(0, weight=1)

        ctk.CTkLabel(
            outer,
            text="入力ファイル（複数可）",
            font=ctk.CTkFont(size=13, weight="bold"),
            anchor="w",
        ).grid(row=0, column=0, sticky="w", padx=10, pady=(8, 2))

        # ドロップゾーン
        dnd_text = "ここにファイルをドラッグ＆ドロップ" if HAS_DND else "クリックしてファイルを選択"
        sub_text = "または クリックして選択（wav / mp3 / m4a、複数可）" if HAS_DND else "wav / mp3 / m4a、複数ファイル選択可"

        self.drop_zone = ctk.CTkFrame(
            outer, height=72, border_width=2,
            border_color=("gray60", "gray40"), corner_radius=8,
        )
        self.drop_zone.grid(row=1, column=0, sticky="ew", padx=8, pady=(0, 4))
        self.drop_zone.pack_propagate(False)
        self.drop_zone.columnconfigure(0, weight=1)

        ctk.CTkLabel(
            self.drop_zone, text=dnd_text,
            font=ctk.CTkFont(size=13, weight="bold"),
        ).pack(expand=True, pady=(14, 2))
        ctk.CTkLabel(
            self.drop_zone, text=sub_text,
            font=ctk.CTkFont(size=11), text_color="gray",
        ).pack(pady=(0, 10))

        self.drop_zone.bind("<Button-1>", lambda e: self._select_files_dialog())
        for child in self.drop_zone.winfo_children():
            child.bind("<Button-1>", lambda e: self._select_files_dialog())

        if HAS_DND:
            self.drop_zone.drop_target_register(DND_FILES)
            self.drop_zone.dnd_bind("<<Drop>>", self._on_drop)

        # ファイル一覧（スクロール）
        self.file_scroll = ctk.CTkScrollableFrame(outer, height=120, fg_color="transparent")
        self.file_scroll.grid(row=2, column=0, sticky="nsew", padx=8, pady=(0, 2))
        self.file_scroll.columnconfigure(0, weight=1)
        outer.rowconfigure(2, weight=1)

        # 「すべて削除」ボタン
        self.clear_button = ctk.CTkButton(
            outer, text="すべて削除", width=100, height=26,
            fg_color="transparent", border_width=1,
            text_color=("gray30", "gray70"), hover_color=("gray85", "gray25"),
            command=self._clear_all_files,
        )
        self.clear_button.grid(row=3, column=0, sticky="e", padx=10, pady=(0, 6))
        self.clear_button.grid_remove()  # 初期は非表示

    # ── 出力フォルダ ──────────────────────────

    def _build_output_section(self) -> None:
        outer = ctk.CTkFrame(self.root)
        outer.grid(row=2, column=0, sticky="ew", padx=14, pady=4)
        outer.columnconfigure(1, weight=1)

        ctk.CTkLabel(
            outer, text="出力フォルダ",
            font=ctk.CTkFont(size=13, weight="bold"), anchor="w",
        ).grid(row=0, column=0, padx=(12, 8), pady=10)

        self.output_entry = ctk.CTkEntry(
            outer, placeholder_text="保存先フォルダを選択..."
        )
        self.output_entry.grid(row=0, column=1, sticky="ew", padx=(0, 4), pady=10)

        ctk.CTkButton(
            outer, text="選択", width=72, command=self._select_output_folder
        ).grid(row=0, column=2, padx=(0, 10), pady=10)

    # ── 実行ボタン・進捗バー ──────────────────

    def _build_run_section(self) -> None:
        outer = ctk.CTkFrame(self.root, fg_color="transparent")
        outer.grid(row=3, column=0, sticky="ew", padx=14, pady=(4, 0))
        outer.columnconfigure(0, weight=1)

        if not locate_ffmpeg():
            warn = ctk.CTkFrame(outer, fg_color=("#FFF3CD", "#4A3800"), corner_radius=6)
            warn.grid(row=0, column=0, sticky="ew", pady=(0, 6))
            ctk.CTkLabel(
                warn,
                text="⚠  ffmpeg が見つかりません。mp3 / m4a の処理には ffmpeg が必要です。",
                text_color=("#7D5A00", "#FFD966"), anchor="w",
                font=ctk.CTkFont(size=12),
            ).pack(padx=12, pady=6)

        self.run_button = ctk.CTkButton(
            outer, text="実  行", height=44,
            font=ctk.CTkFont(size=16, weight="bold"),
            command=self._run_processing,
        )
        self.run_button.grid(row=1, column=0, sticky="ew", pady=(0, 4))

        self.progress_bar = ctk.CTkProgressBar(outer, height=10)
        self.progress_bar.grid(row=2, column=0, sticky="ew", pady=(0, 6))
        self.progress_bar.set(0)

    # ── ログ ──────────────────────────────────

    def _build_log_section(self) -> None:
        log_frame = ctk.CTkFrame(self.root)
        log_frame.grid(row=4, column=0, sticky="nsew", padx=14, pady=(0, 14))
        log_frame.rowconfigure(1, weight=1)
        log_frame.columnconfigure(0, weight=1)

        ctk.CTkLabel(
            log_frame, text="ログ",
            font=ctk.CTkFont(size=13, weight="bold"), anchor="w",
        ).grid(row=0, column=0, sticky="w", padx=10, pady=(6, 2))

        self.log_textbox = ctk.CTkTextbox(
            log_frame,
            font=ctk.CTkFont(family="Courier", size=12),
            state="disabled",
        )
        self.log_textbox.grid(row=1, column=0, sticky="nsew", padx=6, pady=(0, 8))

    # ──────────────────────────────────────────
    # 設定パネルを開く
    # ──────────────────────────────────────────

    def _open_settings(self) -> None:
        vars_ = {
            "silence_sec":       self.silence_sec_var,
            "in_margin":         self.in_margin_var,
            "out_margin":        self.out_margin_var,
            "silence_threshold": self.silence_threshold_var,
            "vad_mode":          self.vad_mode_var,
            "min_utterance":     self.min_utterance_var,
            "fade_ms":           self.fade_ms_var,
            "labeling":          self.labeling_var,
            "label_quality":     self.label_quality_var,
            "normalize":         self.normalize_var,
            "target_dbfs":       self.target_dbfs_var,
        }
        panel = SettingsPanel(self.root, vars_)
        panel.after(10, panel.lift)

    # ──────────────────────────────────────────
    # ファイル管理
    # ──────────────────────────────────────────

    def _add_files(self, paths: List[str]) -> None:
        added = 0
        for path in paths:
            path = path.strip()
            if not path:
                continue
            if os.path.splitext(path)[1].lower() not in self.SUPPORTED_EXTS:
                continue
            if path in self.selected_files or not os.path.isfile(path):
                continue
            self.selected_files.append(path)
            self._add_file_row(path)
            added += 1

        if added:
            self.clear_button.grid()

    def _add_file_row(self, path: str) -> None:
        row = ctk.CTkFrame(self.file_scroll, corner_radius=6)
        row.pack(fill="x", padx=2, pady=2)
        row.columnconfigure(0, weight=1)

        ctk.CTkLabel(row, text=os.path.basename(path), anchor="w").grid(
            row=0, column=0, padx=(10, 4), pady=4, sticky="ew"
        )
        ctk.CTkButton(
            row, text="✕", width=28, height=22,
            fg_color="transparent", hover_color=("gray75", "gray30"),
            text_color=("gray30", "gray70"),
            command=lambda p=path, r=row: self._remove_file(p, r),
        ).grid(row=0, column=1, padx=(0, 6), pady=4)

        self._file_rows.append(row)

    def _remove_file(self, path: str, row_widget: ctk.CTkFrame) -> None:
        if path in self.selected_files:
            self.selected_files.remove(path)
        if row_widget in self._file_rows:
            self._file_rows.remove(row_widget)
        row_widget.destroy()
        if not self.selected_files:
            self.clear_button.grid_remove()

    def _clear_all_files(self) -> None:
        self.selected_files.clear()
        for row in self._file_rows:
            row.destroy()
        self._file_rows.clear()
        self.clear_button.grid_remove()

    # ──────────────────────────────────────────
    # イベントハンドラ
    # ──────────────────────────────────────────

    def _select_files_dialog(self) -> None:
        paths = filedialog.askopenfilenames(
            title="音声ファイルを選択（複数可）",
            filetypes=[
                ("音声ファイル", "*.wav *.mp3 *.m4a"),
                ("WAV", "*.wav"), ("MP3", "*.mp3"), ("M4A", "*.m4a"),
                ("すべてのファイル", "*.*"),
            ],
        )
        if paths:
            self._add_files(list(paths))
            if not self.output_entry.get().strip():
                self.output_entry.insert(0, os.path.dirname(paths[0]))

    def _on_drop(self, event) -> None:
        paths = _parse_drop_paths(event.data)
        self._add_files(paths)
        if paths and not self.output_entry.get().strip():
            valid = [p for p in paths if os.path.isfile(p)]
            if valid:
                self.output_entry.insert(0, os.path.dirname(valid[0]))

    def _select_output_folder(self) -> None:
        path = filedialog.askdirectory(
            title="出力フォルダを選択（新規フォルダ作成も可）",
            mustexist=False,
        )
        if path:
            self.output_entry.delete(0, "end")
            self.output_entry.insert(0, path)

    # ──────────────────────────────────────────
    # 入力検証
    # ──────────────────────────────────────────

    def _validate_inputs(self) -> Optional[str]:
        if not self.selected_files:
            return "入力ファイルを選択してください。"

        if not self.output_entry.get().strip():
            return "出力フォルダを指定してください。"

        need_ffmpeg = any(
            os.path.splitext(p)[1].lower() in (".mp3", ".m4a")
            for p in self.selected_files
        )
        if need_ffmpeg and not locate_ffmpeg():
            return "mp3 / m4a の処理には ffmpeg が必要です。\nbrew install ffmpeg"

        checks = [
            ("無音秒数",   self.silence_sec_var,       float, lambda v: v > 0,  "0 より大きい値を入力してください。"),
            ("イン余白",   self.in_margin_var,          float, lambda v: v >= 0, "0 以上の値を入力してください。"),
            ("アウト余白", self.out_margin_var,         float, lambda v: v >= 0, "0 以上の値を入力してください。"),
            ("無音しきい値", self.silence_threshold_var, float, lambda v: v <= 0, "0 以下の値を入力してください（例: -45）。"),
            ("最小発話長", self.min_utterance_var,      float, lambda v: v >= 0, "0 以上の値を入力してください。"),
            ("フェード時間", self.fade_ms_var,          int,   lambda v: v >= 0, "0 以上の整数を入力してください。"),
        ]
        for name, var, typ, ok, msg in checks:
            try:
                if not ok(typ(var.get())):
                    return f"{name}は{msg}"
            except ValueError:
                return f"{name}に有効な数値を入力してください。"

        try:
            if int(self.vad_mode_var.get()) not in (0, 1, 2, 3):
                return "VADモードは 0〜3 の整数を入力してください。"
        except ValueError:
            return "VADモードに有効な整数（0〜3）を入力してください。"

        if self.normalize_var.get():
            try:
                float(self.target_dbfs_var.get())
            except ValueError:
                return "目標音量に有効な数値を入力してください（例: -20）。"

        return None

    # ──────────────────────────────────────────
    # 処理実行
    # ──────────────────────────────────────────

    def _run_processing(self) -> None:
        error = self._validate_inputs()
        if error:
            messagebox.showerror("入力エラー", error)
            return

        self.run_button.configure(state="disabled", text="処理中...")
        self.progress_bar.set(0)
        self.log_textbox.configure(state="normal")
        self.log_textbox.delete("1.0", "end")
        self.log_textbox.configure(state="disabled")

        params = {
            "files":                list(self.selected_files),
            "output_base":          self.output_entry.get().strip(),
            "min_silence_sec":      float(self.silence_sec_var.get()),
            "in_margin_sec":        float(self.in_margin_var.get()),
            "out_margin_sec":       float(self.out_margin_var.get()),
            "silence_threshold_db": float(self.silence_threshold_var.get()),
            "vad_mode":             int(self.vad_mode_var.get()),
            "enable_labeling":      self.labeling_var.get(),
            "label_model_mode":     "speed" if self.label_quality_var.get() == "速度重視" else "accuracy",
            "normalize":            self.normalize_var.get(),
            "target_dbfs":          float(self.target_dbfs_var.get()) if self.normalize_var.get() else -20.0,
            "min_utterance_sec":    float(self.min_utterance_var.get()),
            "fade_ms":              int(self.fade_ms_var.get()),
        }

        threading.Thread(target=self._worker_thread, kwargs=params, daemon=True).start()

    def _worker_thread(self, files: List[str], output_base: str, **kwargs) -> None:
        from audio_splitter import split_audio

        total_files = len(files)
        total_count = 0
        errors = []

        for idx, file_path in enumerate(files):
            base_name = os.path.splitext(os.path.basename(file_path))[0]
            output_dir = os.path.join(output_base, base_name)
            self.root.after(0, self._log, f"\n── [{idx + 1}/{total_files}] {base_name} ──")

            offset = idx / total_files
            share  = 1.0 / total_files

            def make_cb(off, sh):
                def cb(progress, message):
                    if message  is not None: self.root.after(0, self._log, message)
                    if progress is not None: self.root.after(0, self._set_progress, off + progress * sh)
                return cb

            try:
                count = split_audio(file_path=file_path, output_dir=output_dir,
                                    progress_callback=make_cb(offset, share), **kwargs)
                total_count += count
            except Exception as e:
                errors.append((base_name, str(e)))
                self.root.after(0, self._log, f"  [エラー] {e}\n{traceback.format_exc()}")

        if errors:
            msg = "\n".join(f"・{n}: {e}" for n, e in errors)
            self.root.after(0, self._on_error_multi, msg)
        else:
            self.root.after(0, self._on_success, total_count, total_files)

    # ──────────────────────────────────────────
    # スレッドセーフ UI 更新
    # ──────────────────────────────────────────

    def _log(self, message: str) -> None:
        self.log_textbox.configure(state="normal")
        self.log_textbox.insert("end", message + "\n")
        self.log_textbox.see("end")
        self.log_textbox.configure(state="disabled")

    def _set_progress(self, value: float) -> None:
        self.progress_bar.set(value)

    def _on_success(self, total_count: int, total_files: int) -> None:
        self.run_button.configure(state="normal", text="実  行")
        messagebox.showinfo(
            "処理完了",
            f"処理が完了しました。\n処理ファイル数: {total_files}  /  出力ファイル数: {total_count}",
        )

    def _on_error_multi(self, msg: str) -> None:
        self.run_button.configure(state="normal", text="実  行")
        self._set_progress(0)
        messagebox.showerror("処理エラー", f"一部ファイルでエラーが発生しました:\n{msg}")

    def run(self) -> None:
        self.root.mainloop()
