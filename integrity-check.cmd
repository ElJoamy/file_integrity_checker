@echo off
setlocal
rem Without this, cmd would run a `python` planted in the current folder.
set "NoDefaultCurrentDirectoryInExePath=1"
set "PYTHON=%~dp0.venv\Scripts\python.exe"
if not exist "%PYTHON%" set "PYTHON=python"
"%PYTHON%" "%~dp0launcher.py" %*
exit /b %ERRORLEVEL%
