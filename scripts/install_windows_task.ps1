# Registra a Agência de Marketing Comparadois para iniciar automaticamente com o Windows
$TaskName = "AgenciaComparadoisMarketing"
$ProjectDir = "d:\Projetos\marketing"
$PythonExe = Join-Path $ProjectDir ".venv\Scripts\python.exe"
$ScriptPath = Join-Path $ProjectDir "agency.py"

$Action = New-ScheduledTaskAction -Execute $PythonExe -Argument "`"$ScriptPath`" start" -WorkingDirectory $ProjectDir
$Trigger = New-ScheduledTaskTrigger -AtLogOn
$Settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 5)

Register-ScheduledTask -TaskName $TaskName -Action $Action -Trigger $Trigger -Settings $Settings -Description "Agencia de Marketing Autonoma - Comparadois" -Force
Write-Host "Tarefa '$TaskName' registrada com sucesso! A agencia iniciara automaticamente no login do Windows." -ForegroundColor Green
