# Lanzador del programa web "Nodo" (Analisis de Sistemas de Potencia).
#
# - Crea un entorno virtual (.venv_web) la primera vez.
# - Instala las dependencias de api/requirements.txt.
# - Levanta el API y la interfaz web en un solo proceso (FastAPI sirve web/dist).
# - Busca un puerto libre y abre el navegador.
#
# Uso:
#   .\iniciar_nodo.ps1                  # entorno virtual + navegador
#   .\iniciar_nodo.ps1 -SinNavegador    # no abre el navegador
#   .\iniciar_nodo.ps1 -Puerto 8010     # puerto inicial distinto
#
# NOTA: los mensajes se mantienen sin tildes para ser compatibles con
# Windows PowerShell 5.1 (que no lee UTF-8 sin BOM).

[CmdletBinding()]
param(
    [int]$Puerto = 8000,
    [switch]$SinNavegador
)

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

function Escribir([string]$mensaje, [string]$color = "Cyan") {
    Write-Host $mensaje -ForegroundColor $color
}

# --- 1. Python --------------------------------------------------------------
$existePython = Get-Command python -ErrorAction SilentlyContinue
$existePy = Get-Command py -ErrorAction SilentlyContinue
if ($existePython) {
    $comando = "python"
    $previos = @()
} elseif ($existePy) {
    $comando = "py"
    $previos = @("-3")
} else {
    Escribir "No se encontro Python. Instala Python 3.12 desde python.org y marca 'Add python.exe to PATH'." "Red"
    exit 1
}

$version = (& $comando @previos -c "import sys; print(str(sys.version_info.major) + ' ' + str(sys.version_info.minor))" 2>&1 | Out-String).Trim()
if ($LASTEXITCODE -ne 0 -or -not $version) {
    Escribir "No se pudo ejecutar Python. Instala Python 3.12 desde python.org." "Red"
    exit 1
}
$partes = $version.Split(" ")
$mayor = [int]$partes[0]
$menor = [int]$partes[1]
Escribir ("Python: " + $mayor + "." + $menor)
if ($mayor -lt 3 -or ($mayor -eq 3 -and $menor -lt 10)) {
    Escribir ("Se requiere Python 3.10 o superior (detectado: " + $mayor + "." + $menor + ").") "Red"
    exit 1
}

# --- 2. Entorno virtual -----------------------------------------------------
$venvDir = Join-Path $PSScriptRoot ".venv_web"
$venvPy = Join-Path $venvDir "Scripts\python.exe"
if (-not (Test-Path $venvPy)) {
    Escribir "Creando entorno virtual (.venv_web)..."
    & $comando @previos -m venv $venvDir
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path $venvPy)) {
        Escribir "No se pudo crear el entorno virtual; se usara el Python global." "Yellow"
        $venvPy = $null
    }
}

# --- 3. Dependencias --------------------------------------------------------
$marcador = Join-Path $venvDir ".deps_ok"
if ($venvPy) {
    if (-not (Test-Path $marcador)) {
        Escribir "Instalando dependencias (solo la primera vez; puede tardar unos minutos)..."
        & $venvPy -m pip install --upgrade pip | Out-Null
        & $venvPy -m pip install -r (Join-Path $PSScriptRoot "api\requirements.txt")
        if ($LASTEXITCODE -ne 0) {
            Escribir "Fallo la instalacion de dependencias. Revisa tu conexion a internet." "Red"
            exit 1
        }
        New-Item -ItemType File -Path $marcador -Force | Out-Null
    }
    $py = $venvPy
    $pyArgs = @()
} else {
    & $comando @previos -c "import fastapi, uvicorn, pydantic, reportlab" 2>$null
    if ($LASTEXITCODE -ne 0) {
        Escribir "Faltan dependencias. Ejecuta: python -m pip install -r api\requirements.txt" "Red"
        exit 1
    }
    $py = $comando
    $pyArgs = $previos
}

# --- 4. Motor C++ y web compilada ------------------------------------------
$motor = Join-Path $PSScriptRoot "motor\build\motor_cli.exe"
if (-not (Test-Path $motor)) {
    Escribir "Falta el motor de calculo (motor\build\motor_cli.exe)." "Red"
    Escribir "Recompilalo con: python -m pip install ziglang ; python motor\build.py" "Yellow"
    exit 1
}
if (-not (Test-Path (Join-Path $PSScriptRoot "web\dist\index.html"))) {
    Escribir "Falta la interfaz compilada (web\dist\index.html)." "Red"
    Escribir "En este PC: cd web ; npm install ; npm run build" "Yellow"
    exit 1
}

# Prepara el servicio local y el modelo que usa la API para leer ejercicios.
& $py @pyArgs (Join-Path $PSScriptRoot "api\preparar_ia.py")
if ($LASTEXITCODE -ne 0) {
    Escribir "Nodo abrira sin la IA preparada. Revisa el mensaje anterior y vuelve a abrir iniciar_nodo.bat para reintentar." "Yellow"
}

# --- 5. Puerto libre --------------------------------------------------------
function Puerto-Libre([int]$p) {
    $cliente = New-Object System.Net.Sockets.TcpClient
    try {
        $cliente.Connect("127.0.0.1", $p)
        return $false
    } catch {
        return $true
    } finally {
        $cliente.Dispose()
    }
}

$puertoFinal = $Puerto
$intentos = 0
while (-not (Puerto-Libre $puertoFinal) -and $intentos -lt 50) {
    $puertoFinal++
    $intentos++
}
if (-not (Puerto-Libre $puertoFinal)) {
    Escribir ("No se encontro un puerto libre entre " + $Puerto + " y " + ($Puerto + 50) + ".") "Red"
    exit 1
}

# --- 6. Arranque ------------------------------------------------------------
Escribir ""
Escribir "=====================================================" "Green"
Escribir ("  Nodo - Analisis de Sistemas de Potencia") "Green"
Escribir ("  Abre: http://127.0.0.1:" + $puertoFinal) "Green"
Escribir "  Ctrl+C para detener" "Green"
Escribir "=====================================================" "Green"
Escribir ""

if (-not $SinNavegador) {
    Start-Job -ArgumentList $puertoFinal -ScriptBlock {
        param($p)
        Start-Sleep -Seconds 3
        Start-Process ("http://127.0.0.1:" + $p)
    } | Out-Null
}

& $py @pyArgs -m uvicorn main:app --app-dir (Join-Path $PSScriptRoot "api") --host 127.0.0.1 --port $puertoFinal
exit $LASTEXITCODE
