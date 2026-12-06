@echo off
REM Pipeline MyPit (backup lalu ETL), dijalankan Task Scheduler setiap Senin 02.00.
REM Ganti FOLDER_BACKUP ke disk eksternal bila tersedia.
cd /d "%~dp0"
set PYTHONUTF8=1
set FOLDER_BACKUP=%~dp0backup
if not exist "logs" mkdir "logs"

REM output layar ikut dicatat ke log
python run_pipeline.py --backup "%FOLDER_BACKUP%" >> "logs\task_scheduler_output.log" 2>&1
set KODE=%ERRORLEVEL%
echo %date% %time% kode keluar=%KODE% >> "logs\task_scheduler_output.log"
exit /b %KODE%
