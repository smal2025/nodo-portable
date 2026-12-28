"""Prepara Ollama y el modelo de visión antes de abrir Nodo en Windows."""

import json
import os
from http.client import HTTPException
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from ia_ejercicio import MODELO_VISION, OLLAMA_URL


def buscar_ollama():
    instalado = Path(os.environ["LOCALAPPDATA"]) / "Programs/Ollama/ollama.exe"
    return shutil.which("ollama.exe") or (str(instalado) if instalado.is_file() else None)


def instalar_ollama():
    print("Descargando el instalador oficial de Ollama...", flush=True)
    with tempfile.TemporaryDirectory(prefix="nodo-ollama-") as carpeta:
        ruta = Path(carpeta) / "OllamaSetup.exe"
        with urlopen("https://ollama.com/download/OllamaSetup.exe", timeout=120) as origen:
            total = int(origen.headers.get("Content-Length") or 0)
            recibido = 0
            siguiente = 10
            with ruta.open("wb") as destino:
                while bloque := origen.read(1024 * 1024):
                    destino.write(bloque)
                    recibido += len(bloque)
                    if total and recibido * 100 >= total * siguiente:
                        print(f"Instalador de Ollama: {recibido * 100 // total}%", flush=True)
                        siguiente = (recibido * 100 // total // 10 + 1) * 10
        verificar = (
            "$ErrorActionPreference = 'Stop'; "
            "Import-Module (Join-Path $PSHOME "
            "'Modules\\Microsoft.PowerShell.Security\\Microsoft.PowerShell.Security.psd1'); "
            "$s = Get-AuthenticodeSignature -LiteralPath '.\\OllamaSetup.exe'; "
            "if ($s.Status -ne 'Valid' -or $s.SignerCertificate.GetNameInfo("
            "[System.Security.Cryptography.X509Certificates.X509NameType]::SimpleName,"
            "$false) -ne 'Ollama Inc.') { exit 1 }"
        )
        firma = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive",
                                "-Command", verificar], cwd=carpeta)
        if firma.returncode:
            raise RuntimeError("Windows no pudo verificar la firma de Ollama Inc. en el instalador.")
        print("Instalando Ollama para este usuario...", flush=True)
        subprocess.run([str(ruta), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/SP-"],
                       check=True)
    ejecutable = buscar_ollama()
    if not ejecutable:
        raise RuntimeError("La instalación terminó pero no se encontró ollama.exe.")
    return ejecutable


def modelos_instalados():
    with urlopen(f"{OLLAMA_URL}/api/tags", timeout=4) as respuesta:
        return {m["name"] for m in json.load(respuesta)["models"]}


def conectar_ollama():
    try:
        return modelos_instalados()
    except HTTPError:
        raise
    except OSError:
        pass
    ejecutable = buscar_ollama() or instalar_ollama()
    print("Iniciando el servicio local de Ollama...", flush=True)
    subprocess.Popen(
        [ejecutable, "serve"], env={**os.environ, "OLLAMA_HOST": OLLAMA_URL},
        creationflags=subprocess.CREATE_NO_WINDOW,
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    # El instalador también puede iniciar Ollama. Cualquiera de los dos sirve.
    for _ in range(30):
        try:
            return modelos_instalados()
        except HTTPError:
            raise
        except OSError:
            time.sleep(1)
    raise RuntimeError(f"Ollama no responde en {OLLAMA_URL}. Revisa %LOCALAPPDATA%\\Ollama.")


def descargar_modelo():
    print(f"Descargando el modelo {MODELO_VISION}. Mantén abierta esta ventana.", flush=True)
    solicitud = Request(
        f"{OLLAMA_URL}/api/pull",
        data=json.dumps({"model": MODELO_VISION, "stream": True}).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urlopen(solicitud, timeout=300) as respuesta:
        anterior = None
        for linea in respuesta:
            evento = json.loads(linea)
            if evento.get("error"):
                raise RuntimeError(evento["error"])
            estado = evento.get("status", "")
            if estado == "success":
                return
            if evento.get("total"):
                porcentaje = 100 * evento.get("completed", 0) // evento["total"]
                estado = f"{estado} ({porcentaje}%)"
            if estado != anterior:
                print(estado, flush=True)
                anterior = estado
    raise RuntimeError("La descarga del modelo se interrumpió.")


def preparar():
    if urlsplit(OLLAMA_URL).hostname not in {"localhost", "127.0.0.1", "::1"}:
        print(f"Nodo usará el servidor Ollama configurado en {OLLAMA_URL}.")
        return
    modelos = conectar_ollama()
    nombre = MODELO_VISION if ":" in MODELO_VISION.rsplit("/", 1)[-1] else MODELO_VISION + ":latest"
    if nombre not in modelos:
        descargar_modelo()
        if nombre not in modelos_instalados():
            raise RuntimeError(f"Ollama no ha registrado el modelo {nombre}.")
    print(f"Resolver con IA listo: {nombre}.")


if __name__ == "__main__":
    try:
        preparar()
    except (OSError, HTTPException, ValueError, KeyError, RuntimeError, subprocess.SubprocessError) as error:
        print(f"No se pudo preparar la IA: {error}", file=sys.stderr)
        sys.exit(1)
