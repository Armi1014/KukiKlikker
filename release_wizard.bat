@echo off
setlocal EnableExtensions EnableDelayedExpansion
cd /d "%~dp0"

set "PS_SCRIPT=%~dp0release.ps1"
if not exist "%PS_SCRIPT%" (
  echo Missing release.ps1 next to this file.
  pause
  exit /b 1
)

set "PS_BIN="
if exist "%ProgramFiles%\PowerShell\7\pwsh.exe" (
  set "PS_BIN=%ProgramFiles%\PowerShell\7\pwsh.exe"
) else if exist "%WINDIR%\System32\WindowsPowerShell\v1.0\powershell.exe" (
  set "PS_BIN=%WINDIR%\System32\WindowsPowerShell\v1.0\powershell.exe"
) else (
  set "PS_BIN=powershell"
)

set "DEFAULT_REPO=Armi1014/KukiKlikker-Releases"
if defined KUKIKLIKKER_RELEASE_REPO set "DEFAULT_REPO=%KUKIKLIKKER_RELEASE_REPO%"
if defined COOKIE_RELEASE_REPO set "DEFAULT_REPO=%COOKIE_RELEASE_REPO%"

goto main

:ask_yes_no
set "PROMPT_TEXT=%~1"
set "PROMPT_DEFAULT=%~2"
set "PROMPT_ANSWER="

:ask_yes_no_loop
if /I "!PROMPT_DEFAULT!"=="Y" (
  set /p PROMPT_ANSWER=!PROMPT_TEXT! [Y/n]:
) else (
  set /p PROMPT_ANSWER=!PROMPT_TEXT! [y/N]:
)
if not defined PROMPT_ANSWER set "PROMPT_ANSWER=!PROMPT_DEFAULT!"
call :trim_value PROMPT_ANSWER
set "PROMPT_ANSWER=!PROMPT_ANSWER:~0,1!"
if /I "!PROMPT_ANSWER!"=="Y" (
  set "%~3=1"
  goto :eof
)
if /I "!PROMPT_ANSWER!"=="N" (
  set "%~3=0"
  goto :eof
)
echo Please enter Y or N.
goto ask_yes_no_loop

:trim_value
set "TMPVAL=!%~1!"
if not defined TMPVAL goto :eof
for /f "tokens=* delims= " %%A in ("!TMPVAL!") do set "TMPVAL=%%A"
:trim_value_tail
if defined TMPVAL if "!TMPVAL:~-1!"==" " (
  set "TMPVAL=!TMPVAL:~0,-1!"
  goto trim_value_tail
)
set "%~1=!TMPVAL!"
goto :eof

:main
echo.
echo === Kuki Klikker Release Wizard ===
echo This launches release.ps1 with prompted values.
echo.

:ask_version
set "VERSION="
set /p VERSION=Release version tag (example: v1.6.0):
call :trim_value VERSION
if not defined VERSION (
  echo Version is required.
  goto ask_version
)

set "REPO="
set /p REPO=GitHub release repo [!DEFAULT_REPO!]:
call :trim_value REPO
if not defined REPO set "REPO=!DEFAULT_REPO!"

call :ask_yes_no "Mark as prerelease?" N IS_PRERELEASE
call :ask_yes_no "Create as draft?" N IS_DRAFT
call :ask_yes_no "Skip tests?" N IS_SKIP_TESTS
call :ask_yes_no "Skip build?" N IS_SKIP_BUILD
call :ask_yes_no "Skip upload to GitHub?" N IS_SKIP_UPLOAD
call :ask_yes_no "Allow version mismatch?" N IS_ALLOW_MISMATCH
call :ask_yes_no "Build with --skip-deps?" N IS_BUILD_SKIP_DEPS
call :ask_yes_no "Build with --no-clean?" N IS_BUILD_NO_CLEAN

set "SWITCHES="
if "!IS_PRERELEASE!"=="1" set "SWITCHES=!SWITCHES! -Prerelease"
if "!IS_DRAFT!"=="1" set "SWITCHES=!SWITCHES! -Draft"
if "!IS_SKIP_TESTS!"=="1" set "SWITCHES=!SWITCHES! -SkipTests"
if "!IS_SKIP_BUILD!"=="1" set "SWITCHES=!SWITCHES! -SkipBuild"
if "!IS_SKIP_UPLOAD!"=="1" set "SWITCHES=!SWITCHES! -SkipUpload"
if "!IS_ALLOW_MISMATCH!"=="1" set "SWITCHES=!SWITCHES! -AllowVersionMismatch"
if "!IS_BUILD_SKIP_DEPS!"=="1" set "SWITCHES=!SWITCHES! -BuildSkipDeps"
if "!IS_BUILD_NO_CLEAN!"=="1" set "SWITCHES=!SWITCHES! -BuildNoClean"

echo.
echo Running release command...
echo   "%PS_BIN%" -NoProfile -ExecutionPolicy Bypass -File "%PS_SCRIPT%" -Version "%VERSION%" -Repo "%REPO%"!SWITCHES!
echo.

"%PS_BIN%" -NoProfile -ExecutionPolicy Bypass -File "%PS_SCRIPT%" -Version "%VERSION%" -Repo "%REPO%"!SWITCHES!
set "EXIT_CODE=%ERRORLEVEL%"

echo.
if not "%EXIT_CODE%"=="0" (
  echo Release failed with exit code %EXIT_CODE%.
) else (
  echo Release finished successfully.
)
pause
exit /b %EXIT_CODE%
