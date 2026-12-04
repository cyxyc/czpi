@echo off
rem Builds a standalone Windows app (no Python needed on the target PC).
rem Run on ANY Windows PC with Python (build machine) - the result runs without installation.
rem Output: dist\eshopshot\eshopshot.exe  and  dist\eshopshot.zip  (copy/unzip anywhere, e.g. Desktop).
python -m pip install -e .[build] || exit /b 1
python -m PyInstaller --noconfirm --clean --noconsole --onedir --name eshopshot ^
  --collect-all playwright --collect-all mss --collect-all docx --hidden-import tkinter run_eshopshot.py || exit /b 1
powershell -NoProfile -Command "Compress-Archive -Force -Path dist\eshopshot -DestinationPath dist\eshopshot.zip" || exit /b 1
echo Done: dist\eshopshot.zip
