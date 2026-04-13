"""
app.py

音声自動分割ツール エントリーポイント。
依存ライブラリ・ffmpeg の存在を確認してから GUI を起動する。
"""

import sys

from ffmpeg_utils import configure_pydub_ffmpeg


# ──────────────────────────────────────────────
# 依存関係チェック
# ──────────────────────────────────────────────

def check_dependencies() -> bool:
    """
    必要な Python ライブラリと ffmpeg の存在を確認する。

    ライブラリが不足している場合はコンソールにエラーを表示して False を返す。
    ffmpeg が見つからない場合は警告のみ表示し True を返す（wav のみ利用可能）。

    Returns:
        True: 必須ライブラリが揃っている。False: 不足ライブラリあり。
    """
    # ── Python ライブラリの確認 ──
    required = {
        "customtkinter": "customtkinter",
        "pydub":         "pydub",
        "webrtcvad":     "webrtcvad  （インストールできない場合は webrtcvad-wheels）",
        "numpy":         "numpy",
        "scipy":         "scipy",
    }

    missing = []
    for module, pkg in required.items():
        try:
            __import__(module)
        except ImportError:
            missing.append(pkg)

    if missing:
        print("=" * 56)
        print("エラー: 以下のライブラリが不足しています")
        print("=" * 56)
        for lib in missing:
            print(f"  - {lib}")
        print()
        print("インストール方法:")
        print("  pip install -r requirements.txt")
        print()
        print("webrtcvad がビルドエラーになる場合:")
        print("  pip install webrtcvad-wheels")
        print("=" * 56)
        return False

    # ── ffmpeg の確認（警告のみ） ──
    if not configure_pydub_ffmpeg():
        print("[警告] ffmpeg が見つかりません。")
        print("       mp3 / m4a ファイルの処理には ffmpeg が必要です。")
        print("       Mac:     brew install ffmpeg")
        print("       Windows: https://ffmpeg.org/download.html")
        print()

    return True


# ──────────────────────────────────────────────
# エントリーポイント
# ──────────────────────────────────────────────

def main() -> None:
    """アプリケーションを起動する。"""
    if not check_dependencies():
        sys.exit(1)

    configure_pydub_ffmpeg()

    from gui import AudioSplitterGUI
    app = AudioSplitterGUI()
    app.run()


if __name__ == "__main__":
    main()
