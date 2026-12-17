# Puts the TPN Control Center on the streaming PC and opens it. Run the same line again any time to update it.
# In PowerShell:  irm https://www.thepuppet.network/control/install.ps1 | iex
$ErrorActionPreference = "Stop"
$Dir = Join-Path $HOME "tpn-control"
$Py = @((Join-Path $HOME "yourweather-voice\.venv\Scripts\pythonw.exe"), "D:\yourweather-voice\.venv\Scripts\pythonw.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $Py) { throw "Couldn't find Weather's Python on this PC, so nothing was changed. Send Claude a screenshot of this window." }
$Zip = Join-Path $env:TEMP "tpn-control.zip"
Invoke-WebRequest "https://www.thepuppet.network/control/tpn-control.zip?$(Get-Date -Format yyyyMMddHHmmss)" -OutFile $Zip -UseBasicParsing
# close the copy that's open now (the shows and OBS keep running)
Get-NetTCPConnection -LocalPort 8020 -State Listen -ErrorAction SilentlyContinue | Select-Object -ExpandProperty OwningProcess -Unique | ForEach-Object { Stop-Process -Id $_ -Force }
New-Item -ItemType Directory -Force -Path $Dir | Out-Null
Expand-Archive -Path $Zip -DestinationPath $Dir -Force
$Link = Join-Path ([Environment]::GetFolderPath("Desktop")) "TPN Control Center.lnk"
$s = (New-Object -ComObject WScript.Shell).CreateShortcut($Link)
$s.TargetPath = $Py; $s.Arguments = '"' + (Join-Path $Dir "control.py") + '"'; $s.WorkingDirectory = $Dir; $s.IconLocation = (Join-Path $Dir "tpn.ico"); $s.Save()
Start-Sleep -Seconds 1
Start-Process $Link
Write-Host ""; Write-Host "Done. TPN Control Center is on your desktop and opening in your browser now." -ForegroundColor Green
