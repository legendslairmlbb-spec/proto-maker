@echo off
rem Menyiapkan lalu menyalakan Proto Maker. Aman dijalankan berulang kali.
setlocal
cd /d "%~dp0"
title Proto Maker
set "PY=.venv\Scripts\python.exe"
set "PYTHONUTF8=1"
if exist "%PY%" goto cek

echo Menyiapkan Proto Maker untuk pertama kali. Butuh internet, sekitar 3 sampai 10 menit.
uv --version >nul 2>nul
if not "%errorlevel%"=="0" goto tanpauv
uv venv --python 3.12 .venv
if not "%errorlevel%"=="0" goto gagal
goto cek

:tanpauv
py -3.13 -c "import venv" >nul 2>nul
if not "%errorlevel%"=="0" goto coba12
py -3.13 -m venv .venv
if not "%errorlevel%"=="0" goto gagal
goto cek

:coba12
py -3.12 -c "import venv" >nul 2>nul
if not "%errorlevel%"=="0" goto cobapython
py -3.12 -m venv .venv
if not "%errorlevel%"=="0" goto gagal
goto cek

:cobapython
python -c "import sys; sys.exit(0 if sys.version_info[:2] in ((3,12),(3,13)) else 1)" >nul 2>nul
if not "%errorlevel%"=="0" goto belumada
python -m venv .venv
if not "%errorlevel%"=="0" goto gagal
goto cek

:belumada
echo.
echo Python 3.12 atau 3.13 belum ada di komputer ini. Pilih salah satu:
echo   1. Pasang dari https://www.python.org/downloads/ lalu centang "Add python.exe to PATH"
echo   2. Atau ketik di PowerShell: winget install astral-sh.uv
echo Setelah itu tutup jendela ini dan jalankan berkas ini lagi.
pause
exit /b 1

:cek
if not exist ".venv\terpasang.txt" goto pasang
fc /b requirements.txt .venv\terpasang.txt >nul 2>nul
if "%errorlevel%"=="0" goto jalan

:pasang
echo Memasang pustaka...
uv --version >nul 2>nul
if not "%errorlevel%"=="0" goto pakaipip
uv pip install --python "%PY%" -r requirements.txt
if not "%errorlevel%"=="0" goto gagal
goto catat

:pakaipip
"%PY%" -m pip install --disable-pip-version-check -r requirements.txt
if not "%errorlevel%"=="0" goto gagal

:catat
copy /y requirements.txt .venv\terpasang.txt >nul

:jalan
"%PY%" -m protomaker %*
if not "%errorlevel%"=="0" pause
exit /b

:gagal
echo.
echo Pemasangan gagal. Periksa koneksi internet, lalu jalankan lagi. Kalau tetap gagal, hapus folder .venv dan ulangi.
pause
exit /b 1
