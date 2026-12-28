"""Compila motor_cli con Zig (compilador C++ sin permisos de administrador).

Uso:
    python build.py

Requiere haber instalado: python -m pip install ziglang
Si prefieres MSVC o MinGW, usa CMakeLists.txt en esta misma carpeta.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
FUENTES = [
    "src/main.cpp",
    "src/ybus.cpp",
    "src/flujo_potencia.cpp",
    "src/falla.cpp",
    "src/temas.cpp",
]
SALIDA = RAIZ / "build" / ("motor_cli.exe" if sys.platform == "win32" else "motor_cli")


def main() -> int:
    SALIDA.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        sys.executable, "-m", "ziglang", "c++",
        "-std=c++17", "-O2",
        f"-I{RAIZ / 'include'}", f"-I{RAIZ / 'third_party'}",
        "-o", str(SALIDA),
        *[str(RAIZ / f) for f in FUENTES],
    ]
    print("Compilando:", " ".join(cmd))
    r = subprocess.run(cmd)
    print("OK:", SALIDA) if r.returncode == 0 else print("Fallo la compilacion")
    return r.returncode


if __name__ == "__main__":
    raise SystemExit(main())
