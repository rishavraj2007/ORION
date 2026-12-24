@echo off
title ORION free brain
echo.
echo  This adds the free brain, so ORION can chat without using your OpenAI credit.
echo  Step 1 installs Ollama. Step 2 downloads the AI model, about 4.3 GB.
echo.
set "OLLAMA=%LOCALAPPDATA%\Programs\Ollama\ollama.exe"
if exist "%OLLAMA%" goto model
winget install --id Ollama.Ollama -e
if not exist "%OLLAMA%" goto noollama
timeout /t 8 >nul
:model
"%OLLAMA%" pull gemma4:e2b-it-qat || goto failed
echo.
echo  All done. Close ORION and open it again to use the free brain.
pause
exit /b 0
:noollama
echo.
echo  Ollama is not installed yet. Get it from https://ollama.com/download and run this file again.
pause
exit /b 1
:failed
echo.
echo  The download did not finish. Open Ollama from the Start menu, then run this file again.
pause
exit /b 1
