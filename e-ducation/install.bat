@echo off
rem e-Ducation installer for Windows. Double-click this file, or run it in a terminal: install.bat [options]
cd /d "%~dp0"
set PYCMD=
py -3 --version >nul 2>&1 && set PYCMD=py -3
if "%PYCMD%"=="" python --version >nul 2>&1 && set PYCMD=python
if "%PYCMD%"=="" (
  echo Python is missing. Trying to install it with winget ...
  winget install -e --id Python.Python.3.12 --accept-package-agreements --accept-source-agreements
  echo.
  echo Python was installed. Close this window and double-click install.bat again.
  pause
  exit /b 1
)
%PYCMD% installer.py %*
if errorlevel 1 pause
