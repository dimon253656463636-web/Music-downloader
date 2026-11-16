# Регистрирует задачу Планировщика Windows: бот запускается без окна при входе пользователя в систему (SR-NF-14).
# Запуск: powershell -ExecutionPolicy Bypass -File scripts\install_autostart.ps1
param([string]$TaskName = "MusicBot")
$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $PSScriptRoot
$pythonw = Join-Path $root ".venv\Scripts\pythonw.exe"
if (-not (Test-Path $pythonw)) { throw "Не найден $pythonw. Сначала создайте .venv (см. README)." }
if (-not (Test-Path (Join-Path $root ".env"))) { throw "Не найден .env с BOT_TOKEN (см. README)." }

$user = "$env:USERDOMAIN\$env:USERNAME"
$action = New-ScheduledTaskAction -Execute $pythonw -Argument "-m musicbot" -WorkingDirectory $root
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $user
# Ноутбук: не останавливать на батарее; без ограничения времени работы (по умолчанию 72 часа).
# Перезапуск после сбоев и ожидание сети выполняет сам бот (musicbot/__main__.py).
$settings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -ExecutionTimeLimit ([TimeSpan]::Zero) `
    -MultipleInstances IgnoreNew `
    -StartWhenAvailable
$principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited

Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Settings $settings `
    -Principal $principal -Description "Telegram-бот MusicBot ($root)" -Force | Out-Null
Write-Host "Задача '$TaskName' зарегистрирована: бот будет запускаться при входе $user в Windows."
Write-Host "Запустить сейчас: Start-ScheduledTask -TaskName $TaskName"
