@echo off
rem Finds a Python that pygame supports, installs pygame if needed and starts the spider.
setlocal
cd /d "%~dp0"
set "PY="
for %%V in (3.13 3.12 3.11 3.10) do if not defined PY (
    py -%%V -c "import sys" >nul 2>nul && set "PY=py -%%V"
)
if not defined PY (
    python -c "import sys; sys.exit(not (3, 10) <= sys.version_info[:2] <= (3, 13))" >nul 2>nul && set "PY=python"
)
if not defined PY (
    echo The spider needs Python 3.10 - 3.13. pygame does not support Python 3.14 yet.
    echo Get Python 3.13 from https://www.python.org/downloads/ and run this file again.
    pause
    exit /b 1
)
%PY% -c "import pygame" >nul 2>nul || %PY% -m pip install -r requirements.txt
%PY% spider.py %*
if errorlevel 1 pause
