@echo off
title ORION setup
cd /d "%~dp0"
echo.
echo  Setting up ORION. It installs only what is missing and needs the internet.
echo  Do NOT close this window until it says All done.
echo.
python --version || goto nopython
if not exist ".venv\Scripts\python.exe" python -m venv .venv || goto failed
if not exist models mkdir models
if not exist "models\kokoro-v1.0.onnx" curl.exe -fL -o "models\kokoro-v1.0.onnx.part" https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/kokoro-v1.0.onnx && move /y "models\kokoro-v1.0.onnx.part" "models\kokoro-v1.0.onnx" >nul
if not exist "models\kokoro-v1.0.onnx" goto failed
if not exist "models\voices-v1.0.bin" curl.exe -fL -o "models\voices-v1.0.bin.part" https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/voices-v1.0.bin && move /y "models\voices-v1.0.bin.part" "models\voices-v1.0.bin" >nul
if not exist "models\voices-v1.0.bin" goto failed
if not exist "vosk-model-small-en-us-0.15" curl.exe -fL -o vosk.zip https://alphacephei.com/vosk/models/vosk-model-small-en-us-0.15.zip && tar -xf vosk.zip && del vosk.zip
if not exist "vosk-model-small-en-us-0.15" goto failed
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements.txt || goto failed
".venv\Scripts\python.exe" -c "import openai, numpy, sounddevice, faster_whisper, vosk, kokoro_onnx, PySide6.QtWidgets" || goto failed
powershell -NoProfile -Command "$s=(New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Desktop')+'\ORION.lnk'); $s.TargetPath='%~dp0.venv\Scripts\pythonw.exe'; $s.Arguments='buddy.py'; $s.WorkingDirectory='%~dp0'; $s.IconLocation='%~dp0ui\buddy.ico'; $s.Save()" || goto failed
echo done> ".venv\ready.txt"
echo.
echo  All done. Use the gold ORION icon on your Desktop from now on.
start "" ".venv\Scripts\pythonw.exe" buddy.py
timeout /t 6 >nul
exit /b 0
:nopython
echo  Python was not found. Install it from python.org and tick "Add Python to PATH".
pause
exit /b 1
:failed
echo.
echo  Setup did not finish. Review the error above and retry.
pause
exit /b 1

