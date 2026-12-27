# WV Transcriptor - quita el menú contextual, los accesos de "Enviar a" y la cola
$root = $PSScriptRoot
$python = Join-Path $root '.venv\Scripts\python.exe'
$exts = @('.mp3', '.m4a', '.mp4')
if (Test-Path $python) {
    $exts += (& $python -c "from codigo.configuracion import AUDIO_EXTS; print(' '.join(sorted(AUDIO_EXTS)))").Trim() -split ' '
}
foreach ($ext in ($exts | Sort-Object -Unique)) {
    Remove-Item -Path "HKCU:\Software\Classes\SystemFileAssociations\$ext\shell\WVTranscriptor" -Recurse -Force -ErrorAction SilentlyContinue
}
Remove-Item -Path 'HKCU:\Software\Classes\AppUserModelId\WVTranscriptor' -Recurse -Force -ErrorAction SilentlyContinue
$sendTo = [Environment]::GetFolderPath('SendTo')
Get-ChildItem $sendTo -Filter 'WV Transcriptor - *.lnk' -ErrorAction SilentlyContinue | Remove-Item -Force
Remove-Item -Path (Join-Path $sendTo 'Transcribir a texto.lnk') -Force -ErrorAction SilentlyContinue
Remove-Item -Path (Join-Path $env:LOCALAPPDATA 'WVTranscriptor') -Recurse -Force -ErrorAction SilentlyContinue
Write-Host "Menú contextual eliminado. Puedes borrar la carpeta para quitar el programa y los modelos."
