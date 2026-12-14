@echo off
setlocal

set "ROOT_DIR=%~dp0"
if "%ROOT_DIR:~-1%"=="\" set "ROOT_DIR=%ROOT_DIR:~0,-1%"

where wt.exe >nul 2>&1
if errorlevel 1 goto :fallback

REM Launch Backend and Frontend in a dedicated new Windows Terminal window.
REM To add another tab later (e.g. ComfyUI), append: ; new-tab -d "<dir>" --title "<name>" --suppressApplicationTitle cmd /k "<command>"
start "" wt.exe -w new -d "%ROOT_DIR%" --title "Backend" --suppressApplicationTitle cmd /k "call .venv\Scripts\activate.bat && uvicorn backend.main:app --reload --port 8000" ; new-tab -d "%ROOT_DIR%\frontend" --title "Frontend" --suppressApplicationTitle cmd /k "timeout /t 2 /nobreak >nul && npm run dev -- --open"
exit /b 0

:fallback
start "Backend" /D "%ROOT_DIR%" cmd /k "call .venv\Scripts\activate.bat && uvicorn backend.main:app --reload --port 8000"
start "Frontend" /D "%ROOT_DIR%\frontend" cmd /k "timeout /t 2 /nobreak >nul && npm run dev -- --open"
exit /b 0
