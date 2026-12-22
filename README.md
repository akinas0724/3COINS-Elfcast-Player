# 3COINS Elfcast Player

3COINSのiPhone用サブディスプレイに、Windowsから動画やデスクトップをUSBで表示する非公式プレイヤーです。ファームウェアの書き換えは不要です。

- MP4などの動画を再生。一時停止、シーク、ループ、90度単位の回転に対応
- モニター全体またはマウスで選択した範囲をミラーリング
- 240 × 296ピクセル、目標30fps、映像のみ

## 動作確認環境

Windows 64ビット、Python 3.12、FFmpeg 9.0.2、USB製品名 Elfcast（05AC:12AD）。USB送信にはlibusbからアクセスできるドライバー構成が必要です。他のUSB機器のドライバーを変更しないでください。

## Windows用EXEを自分のPCで作る

[リリース一覧](https://github.com/akinas0724/3COINS-Elfcast-Player/releases) から Source code (zip) を展開し、Python 3.12（64ビット）を使って次のコマンドを実行します。

    python build_windows.py

依存関係とFFmpegの取得、ビルド、再生テストが自動で進みます。完了後は dist/ElfcastPlayer/ElfcastPlayer.exe を起動してください。[詳細](BUILD.md)

## Pythonから直接起動する

このリポジトリはソース版です。libx264とgdigrabに対応したFFmpegを用意し、ffmpeg.exe にPATHを通すかプロジェクト直下に置きます。次にプロジェクトのフォルダーでPowerShellを開きます。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -c "import libusb_package,shutil;shutil.copyfile(libusb_package.get_library_path(),'libusb-1.0.dll')"
.\.venv\Scripts\python.exe player.py
```

「USB ディスプレイに送信」をオフにするとPCだけでプレビューできます。起動時のサンプルは生成した6秒のテスト動画です。

[操作ガイド](Guide.md) · [Windows用EXEのビルド手順](BUILD.md)

## 注意事項

デスクトップ表示は画面の複製です。選択範囲に重なる通知や他のウィンドウも映ります。Windowsの拡張ディスプレイには対応していません。

本プロジェクトはメーカー公式のソフトウェアではありません。純正ファームウェア、USBドライバー、ビルド済みEXEは含みません。licenses ディレクトリの文書は各第三者コンポーネントに関するものです。

## ライセンス

自作部分は [MIT License](LICENSE) で公開しています。Copyright (c) 2026 akinas0724。第三者のライブラリやツールにはそれぞれのライセンスが適用されます。[依存関係一覧](THIRD_PARTY_NOTICES.txt)
