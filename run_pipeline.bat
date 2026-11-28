@echo off
REM ==================================================================
REM  Pipeline MyPit - dijalankan Windows Task Scheduler (Senin 02:00).
REM  Urutan: backup -> ETL, berbasis dependensi (lihat run_pipeline.py).
REM  Bisa juga dijalankan manual: klik dua kali file ini.
REM
REM  FOLDER_BACKUP: ganti ke disk eksternal bila tersedia, mis.
REM     set FOLDER_BACKUP=E:\MyPit_backup
REM ==================================================================
cd /d "%~dp0"
set PYTHONUTF8=1
set FOLDER_BACKUP=%~dp0backup
if not exist "logs" mkdir "logs"

REM Output layar ikut disimpan, agar error sebelum Python berjalan (mis. python tidak ditemukan) tetap tercatat
python run_pipeline.py --backup "%FOLDER_BACKUP%" >> "logs\task_scheduler_output.log" 2>&1
set KODE=%ERRORLEVEL%
echo %date% %time% kode keluar=%KODE% >> "logs\task_scheduler_output.log"
exit /b %KODE%
