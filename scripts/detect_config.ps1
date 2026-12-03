# Prints the three values needed for config.json:
# python_exe, rustone_exe, cable_input_device_id (VB-CABLE MME device)
$pyPath = (Get-Command python.exe | Where-Object { $_.Source -notlike "*WindowsApps*" } | Select-Object -First 1).Source
$rusPath = "$env:LOCALAPPDATA\RusTone\rustone.exe"
$cableId = python -c "import sounddevice as sd; devs=sd.query_devices(); hostapis=sd.query_hostapis(); mme=[i for i,h in enumerate(hostapis) if 'MME' in h['name']]; print([i for i,d in enumerate(devs) if 'CABLE Input' in d['name'] and d['max_output_channels']>0 and d['hostapi'] in mme][0])"

Write-Host "python_exe            : $pyPath"
Write-Host "rustone_exe           : $rusPath"
Write-Host "cable_input_device_id : $cableId"
