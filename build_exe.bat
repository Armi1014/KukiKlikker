@echo off
setlocal
cd /d "%~dp0"

REM One-click EXE build wrapper
python build_exe.py %*
if errorlevel 1 (
  echo.
  echo Build failed.
  pause
  exit /b 1
)

echo.
echo Build finished successfully.
pause
endlocal
