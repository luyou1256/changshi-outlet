@echo off
setlocal
cd /d "%~dp0"

rem First-time setup: create a desktop shortcut for this copy of the project.
if exist "%~dp0runtime\python.exe" (
  "%~dp0runtime\python.exe" "%~dp0data\make_shortcut.py"
  goto :done
)

where python >nul 2>nul
if errorlevel 1 (
  echo [ERROR] Python not found. Keep the runtime folder, or install Python 3.12+ first.
  pause
  exit /b 1
)
python -m pip install -r "%~dp0requirements.txt"
python "%~dp0data\make_shortcut.py"

:done
if errorlevel 1 (
  echo [ERROR] Setup failed.
  pause
  exit /b 1
)
echo.
echo Done. Use the desktop shortcut, or double-click start.bat.
pause
