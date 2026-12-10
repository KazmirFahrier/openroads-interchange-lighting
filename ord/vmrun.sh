#!/bin/zsh
# helpers to drive OpenRoads Designer in the VM (from the Mac): source ord/vmrun.sh
U=/Applications/UTM.app/Contents/MacOS/utmctl; VM="Windows 11 AutoCAD"; H='C:\Users\Public\ORD'
push() { $U file push "$VM" "$H\\$(basename $1)" < $1; }
pull() { $U file pull "$VM" "$1"; }
vexec() { $U exec "$VM" --cmd powershell.exe -NoProfile -Command "$1"; }
asa() { $U exec "$VM" --cmd "$H\\run_as_a.bat" "ORD$1" "$H\\$2" "$3" >/dev/null; }
shot() { vexec "Remove-Item $H\\shot.png -EA 0" >/dev/null; asa Shot shot.ps1; sleep 4; for i in $(seq 1 20); do local s; s=$(vexec "(Get-Item $H\\shot.png -EA 0).Length"); [ -n "${s//[^0-9]/}" ] && break; sleep 2; done; sleep 1; pull "$H\\shot.png" > $1; }
# click x y [wheel]: click (or scroll down) at screen coordinates in the user's session
click() { $U exec "$VM" --cmd powershell.exe -NoProfile -Command "\$a=New-ScheduledTaskAction -Execute 'conhost.exe' -Argument '--headless powershell.exe -NoProfile -ExecutionPolicy Bypass -File $H\\click.ps1 $1 $2 ${3:-click}'; \$p=New-ScheduledTaskPrincipal -UserId 'a' -LogonType Interactive; Register-ScheduledTask -TaskName ORDClick -Action \$a -Principal \$p -Force | Out-Null; Start-ScheduledTask ORDClick" >/dev/null; sleep 2; }
# keys <line>...: SendKeys strings (one per arg; "SLEEP ms" pauses) in the user's session
keys() { printf '%s\r\n' "$@" > /tmp/keys_$$.txt; $U file push "$VM" "$H\\keys.txt" < /tmp/keys_$$.txt; asa Keys keys.ps1 "$H\\keys.txt"; sleep $(( $# / 2 + 2 )); }
# orun <dgn or -> <python file in H> <log name in H>: open the dgn in OpenRoads Designer (or reuse the running
# session), python load the script, wait for a line starting END in the log, print the log
orun() {
  printf '%s\npython load %s\\%s\n' "$1" "$H" "$2" > /tmp/orun_$$.txt
  $U file push "$VM" "$H\\orun.txt" < /tmp/orun_$$.txt
  vexec "Remove-Item '$H\\$3' -EA 0" >/dev/null 2>&1
  asa Run orun.ps1
  local out=""
  for i in $(seq 1 ${4:-150}); do sleep 4; out=$(pull "$H\\$3" 2>/dev/null); [[ "$out" == *$'\n'END* || "$out" == END* ]] && break; done
  printf '%s\n' "$out"
}
# okeyin <key-ins...>: send key-ins to the running OpenRoads Designer
okeyin() { { printf -- '-\n'; printf '%s\n' "$@"; } > /tmp/ok_$$.txt; $U file push "$VM" "$H\\orun.txt" < /tmp/ok_$$.txt; asa Run orun.ps1; sleep 6; }
