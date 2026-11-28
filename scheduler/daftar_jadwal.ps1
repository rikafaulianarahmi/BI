# ==================================================================
#  Mendaftarkan pipeline MyPit ke Windows Task Scheduler (cukup SEKALI).
#
#  Cara menjalankan (PowerShell biasa, tidak perlu Administrator):
#     powershell -ExecutionPolicy Bypass -File scheduler\daftar_jadwal.ps1
#
#  Hasil:
#   - Tugas "\MyPit\ETL_Mingguan": setiap Senin 02:00 menjalankan run_pipeline.bat
#   - File bukti konfigurasi: scheduler\bukti_task_scheduler.xml (lampirkan di laporan/GitHub)
#
#  Pengaturan dan alasannya:
#   - StartWhenAvailable : bila laptop mati/tidur pukul 02:00, tugas dijalankan begitu laptop menyala
#   - ExecutionTimeLimit : 1 jam, batas aman. Normalnya pipeline hanya beberapa detik; batas ini menampung
#                          coba ulang (maks 3 x 5 menit per tahap) dan menghentikan proses yang macet
#   - MultipleInstances  : IgnoreNew, agar tidak ada dua pipeline berjalan bersamaan
#   - Coba ulang TIDAK diatur di sini, karena fitur restart Task Scheduler hanya bereaksi bila tugas gagal
#     dimulai, bukan bila skrip gagal. Coba ulang ditangani run_pipeline.py.
# ==================================================================
$Proyek = Split-Path -Parent $PSScriptRoot
$Bat    = Join-Path $Proyek "run_pipeline.bat"
if (-not (Test-Path $Bat)) { throw "run_pipeline.bat tidak ditemukan di $Proyek" }

$Aksi       = New-ScheduledTaskAction -Execute ('"{0}"' -f $Bat) -WorkingDirectory $Proyek
$Pemicu     = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Monday -At "02:00"
$Pengaturan = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
                -ExecutionTimeLimit (New-TimeSpan -Hours 1) -MultipleInstances IgnoreNew

Register-ScheduledTask -TaskPath "\MyPit\" -TaskName "ETL_Mingguan" -Action $Aksi -Trigger $Pemicu `
    -Settings $Pengaturan -Force `
    -Description "MyPit: backup database mypit_dw (PostgreSQL) lalu ETL data F1 2021-2025 (berbasis dependensi). Log: logs\" | Out-Null

$Bukti = Join-Path $PSScriptRoot "bukti_task_scheduler.xml"
Export-ScheduledTask -TaskPath "\MyPit\" -TaskName "ETL_Mingguan" | Out-File -FilePath $Bukti -Encoding utf8

Write-Host "Tugas \MyPit\ETL_Mingguan terdaftar (Senin 02:00)."
Write-Host "Bukti konfigurasi: $Bukti"
Write-Host "Uji sekarang tanpa menunggu Senin:  Start-ScheduledTask -TaskPath '\MyPit\' -TaskName 'ETL_Mingguan'"
