param([int]$x, [int]$y, [string]$mode = 'click')
Add-Type @"
using System; using System.Runtime.InteropServices;
public class MC {
  [DllImport("user32.dll")] public static extern bool SetCursorPos(int x, int y);
  [DllImport("user32.dll")] public static extern void mouse_event(uint f, int dx, int dy, int d, UIntPtr e);
}
"@
[MC]::SetCursorPos($x, $y) | Out-Null; Start-Sleep -Milliseconds 150
if ($mode -eq 'wheel') { [MC]::mouse_event(0x0800, 0, 0, -360, [UIntPtr]::Zero) }
else { [MC]::mouse_event(0x0002, 0, 0, 0, [UIntPtr]::Zero); Start-Sleep -Milliseconds 60; [MC]::mouse_event(0x0004, 0, 0, 0, [UIntPtr]::Zero) }
