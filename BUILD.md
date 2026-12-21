# Windows 64-bit / Python 3.12

通常利用には完成した ElfcastPlayer.exe だけが必要です。このソースは再ビルド用です。
FFmpeg 9.0.2（Gyan full build）の ffmpeg.exe と付属 LICENSE をこのフォルダにコピーし、LICENSE を FFmpeg-LICENSE.txt とします。次のコマンドを PowerShell で実行します。

    python -m venv .venv
    .\.venv\Scripts\python.exe -m pip install -r requirements.txt
    .\.venv\Scripts\python.exe -c "import libusb_package,shutil;shutil.copyfile(libusb_package.get_library_path(),'libusb-1.0.dll')"
    .\.venv\Scripts\python.exe -m PyInstaller --noconfirm ElfcastPlayer.spec

dist 内のEXEで --check は内蔵サンプルの再生テスト、--check-usb は内蔵サンプル180フレームの実機送信テストです。終了コード0が成功です。ライブラリやFFmpeg自体のソースはこのアーカイブに含みません。
