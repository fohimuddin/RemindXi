# Removes the startup launcher and stops the bot.
$vbs = Join-Path ([Environment]::GetFolderPath("Startup")) "RemindXi_SilentStart.vbs"
if (Test-Path $vbs) { Remove-Item $vbs -Force; Write-Host "Removed $vbs" }
Get-CimInstance Win32_Process -Filter "CommandLine LIKE '%bot_listener.py%'" |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
