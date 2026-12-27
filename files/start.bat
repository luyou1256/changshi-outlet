@echo off
setlocal
cd /d "%~dp0"

rem Prefer the bundled Python runtime (runtime\pythonw.exe), no install needed.
if exist "%~dp0runtime\pythonw.exe" (
  start "" "%~dp0runtime\pythonw.exe" "%~dp0data\launch.py"
  exit /b 0
)
if exist "%~dp0runtime\python.exe" (
  start "" "%~dp0runtime\python.exe" "%~dp0data\launch.py"
  exit /b 0
)

rem Fallback: use system Python (3.12+ recommended).
where pythonw >nul 2>nul
if not errorlevel 1 (
  start "" pythonw "%~dp0data\launch.py"
  exit /b 0
)
where python >nul 2>nul
if not errorlevel 1 (
  start "" python "%~dp0data\launch.py"
  exit /b 0
)

echo [ERROR] Python not found. Keep the runtime folder, or install Python 3.12+ first.
pause
exit /b 1
