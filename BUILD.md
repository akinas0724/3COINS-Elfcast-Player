# Windows 64ビット版の作成

Windows x64、Python 3.12（64ビット）、インターネット接続が必要です。ソースZIPを新しいフォルダーに展開し、build_windows.py がある場所で PowerShell を開きます。

    python build_windows.py

初回は仮想環境 .venv を作り、PyPI から依存パッケージを取得します。FFmpeg は [Gyan 9.0.2 full build](https://github.com/GyanD/codexffmpeg/releases/tag/9.0.2) のZIPを取得し、SHA-256を照合して展開します。プロジェクト直下に ffmpeg.exe がある場合はそのファイルを検証せずに使うため、信頼できるものだけを置いてください。

ビルドは libusb-1.0.dll と dist/ElfcastPlayer フォルダーを上書きします。最後に6秒のサンプルをPCだけで再生して、成功すると OK と表示します。

## 起動と確認

dist/ElfcastPlayer/ElfcastPlayer.exe をダブルクリックします。移動するときは _internal を含む ElfcastPlayer フォルダーごとコピーしてください。実行時にPythonを別途インストールする必要はありません。

    .\dist\ElfcastPlayer\ElfcastPlayer.exe --check
    .\dist\ElfcastPlayer\ElfcastPlayer.exe --check-usb

2行目は実機へ180フレーム送信します。いずれも終了コード0が成功です。

## ライブラリの交換と再配布

アプリを終了し、_internal 内の対象DLLをバックアップしてから互換性のある同名のDLLに交換できます。再ビルドには requirements.txt と ElfcastPlayer.spec を利用してください。

この手順は手元で使うためのものです。生成物には第三者のバイナリが含まれます。再配布前に [依存関係一覧](THIRD_PARTY_NOTICES.txt) を参考に、実際の構成に合わせて著作権表示、ライセンス全文、対応ソースやビルド手順の提供などを確認してください。
