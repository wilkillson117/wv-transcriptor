# WV Transcriptor - instalador (no requiere administrador). Se puede volver a ejecutar sin problema.
# Uso: powershell -ExecutionPolicy Bypass -File .\instalar.ps1 [-OmitirModelos]
param([switch]$OmitirModelos)
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
Set-Location $root

# uv es la herramienta que instala Python y las librerías. Todo queda dentro de la carpeta .uv,
# sin tocar el resto de la computadora. Si no está, se descarga de su página oficial.
$uvDir = Join-Path $root '.uv'
$uv = Join-Path $uvDir 'uv.exe'
$env:UV_CACHE_DIR = Join-Path $uvDir 'cache'
$env:UV_PYTHON_INSTALL_DIR = Join-Path $uvDir 'python'
$env:UV_PYTHON_PREFERENCE = 'only-managed'
if (-not (Test-Path $uv)) {
    Write-Host "Descargando uv..." -ForegroundColor Cyan
    New-Item -ItemType Directory -Path $uvDir -Force | Out-Null
    $zip = Join-Path $uvDir 'uv.zip'
    $url = 'https://github.com/astral-sh/uv/releases/latest/download/uv-x86_64-pc-windows-msvc.zip'
    $ProgressPreference = 'SilentlyContinue'
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    Invoke-WebRequest $url -OutFile $zip -UseBasicParsing
    Invoke-WebRequest "$url.sha256" -OutFile "$zip.sha256" -UseBasicParsing
    $esperado = ((Get-Content "$zip.sha256" -Raw).Trim() -split '\s+')[0]
    if ((Get-FileHash $zip -Algorithm SHA256).Hash -ne $esperado) { throw 'La descarga de uv llegó dañada. Vuelve a ejecutar.' }
    Expand-Archive $zip -DestinationPath $uvDir -Force
    Remove-Item $zip, "$zip.sha256"
}

# 1. Entorno Python: GPU NVIDIA si existe, si no CPU
$hasNvidia = [bool](Get-CimInstance Win32_VideoController -ErrorAction SilentlyContinue | Where-Object { $_.Name -match 'NVIDIA' })
$extra = if ($hasNvidia) { 'gpu' } else { 'cpu' }
$hasIntel = [bool](Get-CimInstance Win32_VideoController -ErrorAction SilentlyContinue | Where-Object { $_.Name -match 'Intel.*(Iris|Arc|UHD)' })
$gpuTxt = if ($hasNvidia) { 'GPU NVIDIA detectada' } elseif ($hasIntel) { 'GPU Intel detectada: se usará con OpenVINO' } else { 'solo CPU' }
Write-Host "1/4 Instalando entorno Python ($gpuTxt)..." -ForegroundColor Cyan
& $uv sync --python 3.12 --extra $extra
if ($LASTEXITCODE -ne 0) { throw "uv sync falló" }
& $uv cache clean --quiet   # los instaladores descargados ya no hacen falta (~1,4 GB)

$python  = Join-Path $root '.venv\Scripts\python.exe'
# Se lanza con conhost --headless (sin ventana). No se usa pythonw.exe: Smart App Control lo bloquea.
$conhost = Join-Path $env:SystemRoot 'System32\conhost.exe'
$script  = Join-Path $root 'transcriptor.py'
$icon    = Join-Path $root 'recursos\logo.ico'

# 2. Modelos (Whisper público + pyannote con token de Hugging Face)
Write-Host "2/4 Modelos (solo la primera vez)..." -ForegroundColor Cyan
if ($OmitirModelos) {
    Write-Host "   Omitido (-OmitirModelos)."
} else {
    & $python (Join-Path $root 'herramientas\descargar_modelos.py')
}
if (-not $OmitirModelos -and $LASTEXITCODE -ne 0) {
    Write-Host "   Sin modelo de hablantes: 'Transcribir' funciona; para 'con hablantes' vuelve a ejecutar este instalador con tu token." -ForegroundColor Yellow
}

# 3. Menú contextual: submenú "WV Transcriptor" en cada formato compatible
Write-Host "3/4 Registrando el menú contextual..." -ForegroundColor Cyan
$exts = (& $python -c "from codigo.configuracion import AUDIO_EXTS; print(' '.join(sorted(AUDIO_EXTS)))").Trim() -split ' '
$verbs = @(
    @{ Key = '01texto';     Name = 'Transcribir';               Mode = 'texto' },
    @{ Key = '02hablantes'; Name = 'Transcribir con hablantes'; Mode = 'hablantes' }
)
foreach ($ext in $exts) {
    $base = "HKCU:\Software\Classes\SystemFileAssociations\$ext\shell\WVTranscriptor"
    Remove-Item -Path $base -Recurse -Force -ErrorAction SilentlyContinue
    New-Item -Path $base -Force | Out-Null
    Set-ItemProperty -Path $base -Name 'MUIVerb' -Value 'WV Transcriptor'
    Set-ItemProperty -Path $base -Name 'Icon' -Value "`"$icon`""
    Set-ItemProperty -Path $base -Name 'SubCommands' -Value ''
    foreach ($v in $verbs) {
        $k = "$base\shell\$($v.Key)"
        New-Item -Path "$k\command" -Force | Out-Null
        Set-ItemProperty -Path $k -Name 'MUIVerb' -Value $v.Name
        Set-ItemProperty -Path $k -Name 'Icon' -Value "`"$icon`""
        Set-ItemProperty -Path $k -Name 'MultiSelectModel' -Value 'Player'   # permite más de 15 archivos
        Set-ItemProperty -Path "$k\command" -Name '(default)' -Value "`"$conhost`" --headless `"$python`" `"$script`" --cola --modo $($v.Mode) `"%1`""
    }
}
# Identidad para notificaciones (nombre + logo)
$aumid = 'HKCU:\Software\Classes\AppUserModelId\WVTranscriptor'
New-Item -Path $aumid -Force | Out-Null
Set-ItemProperty -Path $aumid -Name 'DisplayName' -Value 'WV Transcriptor'
Set-ItemProperty -Path $aumid -Name 'IconUri' -Value (Join-Path $root 'recursos\logo.png')

# 4. "Enviar a": un acceso por modo
Write-Host "4/4 Accesos en 'Enviar a'..." -ForegroundColor Cyan
$sendTo = [Environment]::GetFolderPath('SendTo')
Remove-Item -Path (Join-Path $sendTo 'Transcribir a texto.lnk') -Force -ErrorAction SilentlyContinue  # versión anterior
Get-ChildItem $sendTo -Filter 'WV Transcriptor - *.lnk' -ErrorAction SilentlyContinue | Remove-Item -Force  # accesos de versiones anteriores
$wsh = New-Object -ComObject WScript.Shell
foreach ($v in $verbs) {
    $lnk = $wsh.CreateShortcut((Join-Path $sendTo "WV Transcriptor - $($v.Name).lnk"))
    $lnk.TargetPath = $conhost
    $lnk.Arguments = "--headless `"$python`" `"$script`" --cola --modo $($v.Mode)"
    $lnk.WorkingDirectory = $root
    $lnk.IconLocation = "$icon,0"
    $lnk.Description = "WV Transcriptor: $($v.Name)"
    $lnk.Save()
}

Write-Host "`nListo. Clic derecho sobre audio/video -> 'Mostrar más opciones' -> 'WV Transcriptor'." -ForegroundColor Green
Write-Host "Puedes seleccionar varios archivos: se procesan en una sola ventana, uno tras otro." -ForegroundColor Green
