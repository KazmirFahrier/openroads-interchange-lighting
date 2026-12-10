# Reads C:\Users\Public\ORD\orun.txt: line 1 = dgn to open (or "-" to keep the running session), rest = key-ins.
# Runs as user "a" (scheduled task). OpenRoads Designer is driven over COM (MicroStationDGN.Application).
$H = 'C:\Users\Public\ORD'
$log = "$H\orun.log"
$exe = 'C:\Program Files\Bentley\OpenRoads Designer 2026.00\OpenRoadsDesigner\OpenRoadsDesigner.exe'
Set-Content $log "start $(Get-Date -f s)"
$lines = @(Get-Content "$H\orun.txt" | ? { $_.Trim() })
$dgn = $lines[0]
function Get-App {
  try { $a = [Runtime.InteropServices.Marshal]::GetActiveObject('MicroStationDGN.Application'); if ($a.ActiveDesignFile.FullName) { return $a } } catch { }
  return $null
}
try {
  if ($dgn -ne '-') {
    Get-Process OpenRoadsDesigner -EA 0 | Stop-Process -Force
    Start-Sleep 3
    $argl = @()
    if (Test-Path "$H\ordargs.txt") { $argl += Get-Content "$H\ordargs.txt" | ? { $_.Trim() } }
    $argl += ('"' + $dgn + '"')
    Add-Content $log "launch: $($argl -join ' ')"
    Start-Process $exe ($argl -join ' ')
    $ms = $null
    for ($i = 0; $i -lt 200 -and -not $ms; $i++) { Start-Sleep 3; $ms = Get-App }
    Add-Content $log "waited $($i*3)s"
    Start-Sleep 20
  }
  $ms = $null
  for ($i = 0; $i -lt 60 -and -not $ms; $i++) { $ms = Get-App; if (-not $ms) { Start-Sleep 2 } }
  if (-not $ms) { throw "OpenRoads Designer did not answer over COM" }
  Add-Content $log "app ready: $($ms.ActiveDesignFile.FullName)"
  $rest = if ($lines.Count -gt 1) { $lines[1..($lines.Count - 1)] } else { @() }
  foreach ($k in $rest) {
    for ($t = 0; $t -lt 5; $t++) {
      try {
        if ($k -like 'OPEN *') { $null = $ms.OpenDesignFile($k.Substring(5).Trim(), $false); Add-Content $log "opened: $($k.Substring(5))" }
        else { $ms.CadInputQueue.SendKeyin($k); Add-Content $log "sent: $k" }
        break
      }
      catch { Add-Content $log "retry $t ($k): $_"; Start-Sleep 3; $ms = Get-App }
    }
  }
} catch { Add-Content $log "ERR: $_" }
Add-Content $log "done"
