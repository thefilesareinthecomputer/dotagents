@echo off
rem nuke - the Windows launcher. It runs nuke.ps1, which finds a working Python for nuke.py
rem and falls back to a PowerShell stop. When PowerShell itself cannot start, a plain `nuke`
rem ends every listed program with taskkill /F /T; nothing else runs in that mode.
setlocal
set "NUKE_DIR=%~dp0"
set "NUKE_PS=%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe"
if not exist "%NUKE_PS%" goto lastresort
"%NUKE_PS%" -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "%NUKE_DIR%nuke.ps1" %*
exit /b %ERRORLEVEL%

:lastresort
if "%~1"=="" goto argsok
if /i "%~1"=="all" (shift & goto lastresort)
if /i "%~1"=="--no-input" (shift & goto lastresort)
if /i "%~1"=="--freeze" (shift & goto lastresort)
echo nuke: PowerShell could not start, and the last-resort stop runs only a plain "nuke" (got %~1); nothing was signaled 1>&2
exit /b 4

:argsok
set NUKE_EXES=
rem BEGIN GENERATED EXE LIST
set NUKE_EXES=%NUKE_EXES% agy.exe aider.exe antigravity.exe claude.exe claude-mem.exe codex.exe copilot.exe copilot-language-server.exe
set NUKE_EXES=%NUKE_EXES% crush.exe cursor.exe cursor-agent.exe deepagents.exe deepagents-cli.exe gemini.exe goosed.exe kimi.exe
set NUKE_EXES=%NUKE_EXES% langgraph.exe litellm.exe llamafile.exe lms.exe local-ai.exe mistralrs.exe mistralrs-server.exe ollama.exe
set NUKE_EXES=%NUKE_EXES% ollama-runner.exe ollama_llama_server.exe open-webui.exe opencode.exe qwen.exe vllm.exe whisper-cli.exe whisper-server.exe
rem END GENERATED EXE LIST
echo nuke: PowerShell could not start; ending every listed program and its children with taskkill /F /T 1>&2
for %%E in (%NUKE_EXES%) do "%SystemRoot%\System32\taskkill.exe" /F /T /IM %%E >nul 2>nul
echo nuke: taskkill was sent for each listed program; this mode cannot check what survived 1>&2
exit /b 1
