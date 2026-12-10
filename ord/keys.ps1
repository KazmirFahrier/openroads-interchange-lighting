param([string]$f)
$w = New-Object -ComObject WScript.Shell
foreach ($k in Get-Content $f) { if ($k -like 'SLEEP *') { Start-Sleep -Milliseconds ([int]$k.Substring(6)) } else { $w.SendKeys($k); Start-Sleep -Milliseconds 300 } }
