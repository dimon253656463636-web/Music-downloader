# Останавливает бота и удаляет задачу автозапуска из Планировщика Windows.
# Запуск: powershell -ExecutionPolicy Bypass -File scripts\uninstall_autostart.ps1
param([string]$TaskName = "MusicBot")
$ErrorActionPreference = "Stop"

$task = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
if ($null -eq $task) {
    Write-Host "Задача '$TaskName' не найдена."
    exit 0
}
Stop-ScheduledTask -TaskName $TaskName
Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
Write-Host "Задача '$TaskName' удалена, бот остановлен."
