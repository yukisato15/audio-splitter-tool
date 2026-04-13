# 音声自動分割ツール

`wav / mp3 / m4a` を読み込み、無音検出と VAD を使って発話ごとに `wav` へ分割する GUI ツールです。

## 推奨運用

- ソース管理と同期: GitHub
- mac 配布物: mac 上で `.app` をビルド
- Windows 配布物: Windows 上で `.exe` をビルド

理由:
- PyInstaller の成果物は OS 依存です
- mac で作った `.app` は Windows では動きません
- Windows 用の `.exe` は Windows 上で作るのが最も安定します

## GitHub で管理する理由

- 修正履歴を残せる
- Windows 側で clone / pull するだけで同期できる
- Zip の手配布より更新管理が明確

## mac でのビルド

前提:
- Python 3.11
- `ffmpeg`
- 依存インストール済み

実行:

```bash
zsh build_macos_app.sh
```

出力:

```text
dist/音声自動分割ツール.app
```

## Windows でのビルド

前提:
- Windows 10/11
- Python 3.11
- `ffmpeg` をインストールして PATH を通す
- Visual C++ 再頒布可能パッケージが必要になる場合あり

### 0. 先に入れておくもの

Python 3.11:
- 公式インストーラで `Add python.exe to PATH` を有効にする
- もしくは `py` ランチャーが使える状態にする

`ffmpeg`:
- `winget` が使えるならこれが最短です

```bat
winget install Gyan.FFmpeg
```

インストール後の確認:

```bat
ffmpeg -version
ffprobe -version
```

どちらも通らない場合は、Windows を再起動するか、新しいターミナルを開き直してください。

### 1. ソース取得

GitHub を使う場合:

```bat
git clone https://github.com/yukisato15/audio-splitter-tool.git
cd audio-splitter-tool
```

Zip を使う場合:
- プロジェクト一式を Windows に展開

### 2. 依存インストール

```bat
py -3.11 -m pip install -r requirements.txt
py -3.11 -m pip install pyinstaller
```

`py -3.11` が使えない場合:

```bat
python -m pip install -r requirements.txt
python -m pip install pyinstaller
```

### 3. ビルド

```bat
build_windows.bat
```

出力:

```text
dist\音声自動分割ツール\音声自動分割ツール.exe
```

## Windows でまず動作確認だけしたい場合

配布物を作る前に、ソースのまま起動して確認できます。

```bat
py -3.11 app.py
```

`py -3.11` が使えない場合:

```bat
python app.py
```

## Windows 初回確認の順番

1. `ffmpeg -version` と `ffprobe -version` が通ることを確認
2. `py -3.11 app.py` でソース起動確認
3. 問題なければ `build_windows.bat`
4. `dist\音声自動分割ツール\音声自動分割ツール.exe` を起動

## ffmpeg について

`mp3 / m4a` の処理には `ffmpeg` と `ffprobe` が必要です。

mac:

```bash
brew install ffmpeg
```

Windows:
- `ffmpeg` をインストールし、`ffmpeg.exe` と `ffprobe.exe` が PATH に入るよう設定

## ビルド関連ファイル

- mac 用 spec: [音声自動分割ツール.spec](/Users/yukisato/PythonProjects.pdf/無音探知＆カットツール/音声自動分割ツール.spec)
- Windows 用 spec: [音声自動分割ツール_windows.spec](/Users/yukisato/PythonProjects.pdf/無音探知＆カットツール/音声自動分割ツール_windows.spec)
- mac 用ビルドスクリプト: [build_macos_app.sh](/Users/yukisato/PythonProjects.pdf/無音探知＆カットツール/build_macos_app.sh)
- Windows 用ビルドスクリプト: [build_windows.bat](/Users/yukisato/PythonProjects.pdf/無音探知＆カットツール/build_windows.bat)
