@echo off
rem usage: run_as_a.bat <TaskName> <ps1 path> [args]   (runs in user a's desktop session, no console window)
powershell -NoProfile -ExecutionPolicy Bypass -Command "$a=New-ScheduledTaskAction -Execute 'conhost.exe' -Argument '--headless powershell.exe -NoProfile -ExecutionPolicy Bypass -File %2 %3'; $p=New-ScheduledTaskPrincipal -UserId 'a' -LogonType Interactive; Register-ScheduledTask -TaskName '%1' -Action $a -Principal $p -Force | Out-Null; Start-ScheduledTask -TaskName '%1'; 'started %1'"
