@echo off
setlocal
cd /d "%~dp0"
echo SafeBite - Windows setup
if exist ".venv\Scripts\python.exe" goto check
python -c "import sys,struct; sys.exit(0 if sys.version_info[:2]==(3,14) and struct.calcsize('P')==8 else 1)"
if errorlevel 1 goto missing
python -m venv .venv
if errorlevel 1 goto failed
:check
".venv\Scripts\python.exe" -c "import sys,struct; print(sys.executable,sys.version); sys.exit(0 if sys.version_info[:2]==(3,14) and struct.calcsize('P')==8 else 1)"
if errorlevel 1 goto missing
".venv\Scripts\python.exe" -m pip install --upgrade pip
if errorlevel 1 goto failed
".venv\Scripts\python.exe" -m pip install --only-binary=:all: -r requirements.txt
if errorlevel 1 goto failed
".venv\Scripts\python.exe" -m pip check
if errorlevel 1 goto failed
".venv\Scripts\python.exe" -m unittest -v
if errorlevel 1 goto failed
echo SafeBite ready. Select .venv\Scripts\python.exe in PyCharm and run app.py.
exit /b 0
:missing
echo Python 3.14 x64 needed. See START_HERE.md for installation and interpreter instructions.
exit /b 1
:failed
echo Setup stopped. Read the error above and see START_HERE.md before retrying.
exit /b 1
