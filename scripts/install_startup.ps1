# Creates a silent startup launcher (RusTone minimized + RemindXi bot hidden)
# and launches it immediately. Paths come from the repo location.
$RepoDir = Split-Path -Parent $PSScriptRoot
$PyExe = (Get-Command python.exe | Where-Object { $_.Source -notlike "*WindowsApps*" } | Select-Object -First 1).Source
$StartupDir = [Environment]::GetFolderPath("Startup")
$vbsPath = "$StartupDir\RemindXi_SilentStart.vbs"

$vbsCode = @"
Set WshShell = CreateObject("WScript.Shell")
WshShell.CurrentDirectory = "$RepoDir"
WshShell.Run """$env:LOCALAPPDATA\RusTone\rustone.exe""", 7, False
WScript.Sleep 4000
WshShell.Run """$PyExe"" ""$RepoDir\bot_listener.py""", 0, False
"@

[System.IO.File]::WriteAllText($vbsPath, $vbsCode, [System.Text.Encoding]::ASCII)
wscript.exe "$vbsPath"
Start-Sleep -Seconds 5

Get-CimInstance Win32_Process -Filter "Name='rustone.exe' OR CommandLine LIKE '%bot_listener.py%'" |
    Select-Object ProcessId, Name, CommandLine
