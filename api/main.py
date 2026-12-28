"""API FastAPI del programa de Analisis de Sistemas de Potencia.

Expone los ejercicios del curso y resuelve cada uno con el motor C++ (motor_cli),
devolviendo los pasos intermedios para explicar la solucion paso a paso.
"""
from __future__ import annotations

import json
import math
import os
import re
import subprocess
import sys
import unicodedata
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, HTTPException, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from psp_export import psp_xml
from ia_ejercicio import ErrorIA, analizar_imagen, estado_ollama

RAIZ = Path(__file__).resolve().parent.parent
MOTOR = Path(os.environ.get("MOTOR_BIN", RAIZ / "motor" / "build" / (
    "motor_cli.exe" if sys.platform == "win32" else "motor_cli")))
DATOS = RAIZ / "Analisis_Sistemas_Potencia" / "datos"
LIBRO = RAIZ / "Analisis_Sistemas_Potencia" / "ejercicios"

app = FastAPI(title="Analisis de Sistemas de Potencia - API", version="0.2.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)


class OpcionesResolucion(BaseModel):
    algoritmo: Literal[
        "newton_raphson", "gauss_seidel", "desacoplado_rapido", "flujo_dc"
    ] = "newton_raphson"
    tol: float = Field(default=1e-10, gt=0)
    max_iter: int = Field(default=50, ge=1, le=5000)


# Catalogo de ejercicios. Para agregar uno nuevo: copiar el JSON a datos/ y
# sumar una entrada aqui.
EJERCICIOS: dict[str, dict[str, Any]] = {
    "caso_3barras": {
        "archivo": "caso_3barras.json",
        "grupo": 1,
        "titulo": "Sistema de 3 barras (ejercicio NR3)",
        "curso": "Flujo de potencia - Newton-Raphson",
        "descripcion": (
            "Red de 3 barras. La barra 1 es slack (|V|=1.02 pu, angulo 0). "
            "Las barras 2 y 3 son de carga con P y Q especificados. Se piden "
            "las tensiones complejas de todas las barras y la potencia de la slack."
        ),
        "temas": ["Ybus", "Newton-Raphson", "Jacobiano", "Flujo de potencia"],
    },
    "ejemplo_9_2": {
        "archivo": "ejemplo_9_2.json",
        "grupo": 1,
        "titulo": "Sistema de 4 barras Abedul-Olmo-Pino-Arce (Stevenson, ejemplo 9.2)",
        "curso": "Flujo de potencia - barra PV",
        "descripcion": (
            "Red de 4 barras con una barra de generacion (PV) en la barra 4: "
            "se fija |V| y P, y se calcula Q. La barra 1 es slack y las barras "
            "2 y 3 son de carga. Sirve para ver como cambia el Jacobiano cuando "
            "hay una barra PV."
        ),
        "temas": ["Ybus", "Barra PV", "Newton-Raphson", "Jacobiano"],
    },
    "ejercicio_5barras": {
        "archivo": "ejercicio_5barras.json",
        "grupo": 1,
        "titulo": "Sistema de 5 barras (Grainger & Stevenson, tablas 8.2 y 8.3)",
        "curso": "Flujo de potencia - 5 barras",
        "descripcion": (
            "Red de 5 barras con lineas sin carga capacitiva (B = 0). La barra 1 "
            "es slack, la barra 3 es PV (P = 1.0 pu, |V| = 1.04) y las barras "
            "2, 4 y 5 son de carga. Ejercicio clasico para practicar Newton-Raphson "
            "a mano."
        ),
        "temas": ["Ybus", "Barra PV", "Newton-Raphson", "Jacobiano"],
    },
    "ieee9": {
        "archivo": "ieee9.json",
        "grupo": 1,
        "titulo": "Sistema IEEE de 9 barras (WSCC)",
        "curso": "Flujo de potencia - sistema de prueba",
        "descripcion": (
            "Sistema de prueba IEEE de 9 barras con 3 generadores (barra 1 slack, "
            "barras 2 y 3 PV) y cargas en las barras 5, 7 y 9. Es el caso tipico "
            "para probar un programa de flujo de potencia."
        ),
        "temas": ["Ybus", "Barras PV", "Newton-Raphson", "Sistema IEEE"],
    },
    # --- Grupo 2: Cuaderno 2, 12 ejercicios de flujo de potencia ---
    "cuaderno2_e01": {
        "archivo": "cuaderno2_e01.json",
        "grupo": 2,
        "titulo": "Ejercicio 01 — Línea con capacitancia en derivación",
        "curso": "Cuaderno 2 · 12 ejercicios de flujo de potencia",
        "descripcion": (
            "Red de 2 barras a 138 kV. La barra 1 es slack (|V| = 1.03 pu) y la barra 2 "
            "es de carga (80 MW, 30 MVAr). La línea se modela con pi y B = 0.03 pu. "
            "Se piden V2, las pérdidas y la reactiva que entrega la barra 1."
        ),
        "temas": ["Cuaderno 2", "Modelo pi", "Ybus", "Flujo de potencia"],
    },
    "cuaderno2_e02": {
        "archivo": "cuaderno2_e02.json",
        "grupo": 2,
        "titulo": "Ejercicio 02 — Generación y consumo en una barra PV",
        "curso": "Cuaderno 2 · 12 ejercicios de flujo de potencia",
        "descripcion": (
            "Red de 3 barras a 138 kV con una barra PV (barra 2: |V| = 1.01 pu, Pg = 65 MW) "
            "y una barra de carga (barra 3: 100 MW, 45 MVAr). Se calcula la inyección neta "
            "de la barra 2 y el sentido del flujo activo por la línea 1–2."
        ),
        "temas": ["Cuaderno 2", "Barra PV", "Ybus", "Flujo de potencia"],
    },
    "cuaderno2_e03": {
        "archivo": "cuaderno2_e03.json",
        "grupo": 2,
        "titulo": "Ejercicio 03 — Transformador con tap de 1,05",
        "curso": "Cuaderno 2 · 12 ejercicios de flujo de potencia",
        "descripcion": (
            "Igual que el ejercicio 02, pero la rama 1–3 lleva un transformador con tap 1.05 "
            "en el extremo de la barra 1. Se compara V3 con el ejercicio 02."
        ),
        "temas": ["Cuaderno 2", "Transformador", "Tap", "Flujo de potencia"],
    },
    "cuaderno2_e04": {
        "archivo": "cuaderno2_e04.json",
        "grupo": 2,
        "titulo": "Ejercicio 04 — Banco de capacitores en la barra 3",
        "curso": "Cuaderno 2 · 12 ejercicios de flujo de potencia",
        "descripcion": (
            "Igual que el ejercicio 02, con un banco de capacitores de 25 MVAr "
            "(susceptancia constante, Bs = 0.25 pu) en la barra 3. Se calcula su aporte "
            "real y las pérdidas."
        ),
        "temas": ["Cuaderno 2", "Banco de capacitores", "Susceptancia", "Flujo de potencia"],
    },
    "cuaderno2_e05": {
        "archivo": "cuaderno2_e05.json",
        "grupo": 2,
        "titulo": "Ejercicio 05 — Dos circuitos en paralelo",
        "curso": "Cuaderno 2 · 12 ejercicios de flujo de potencia",
        "descripcion": (
            "Red de 4 barras a 138 kV con dos circuitos en paralelo entre las barras 1 y 2. "
            "La barra 2 es PV (|V| = 1.01 pu, Pg = 65 MW) y las barras 3 y 4 son de carga. "
            "Se pide la potencia de cada circuito 1–2 y la potencia total que sale de la barra 1."
        ),
        "temas": ["Cuaderno 2", "Ramas en paralelo", "Barra PV", "Flujo de potencia"],
    },
    "cuaderno2_e06": {
        "archivo": "cuaderno2_e06.json",
        "grupo": 2,
        "titulo": "Ejercicio 06 — Límite de reactiva en el generador 4",
        "curso": "Cuaderno 2 · 12 ejercicios de flujo de potencia",
        "descripcion": (
            "Red de 4 barras de MATPOWER case4gs. La barra 4 es de generación limitada: se fija "
            "Qg = 100 MVAr y se resuelve como PQ (Pd = 80 MW, Qd = 49.58 MVAr, Pg = 318 MW). "
            "Se pide la tensión que puede mantener la barra 4 con esa restricción."
        ),
        "temas": ["Cuaderno 2", "Límite de Q", "Barra PQ", "Flujo de potencia"],
    },
    "cuaderno2_e07": {
        "archivo": "cuaderno2_e07.json",
        "grupo": 2,
        "titulo": "Ejercicio 07 — PJM con referencia en la barra 4",
        "curso": "Cuaderno 2 · 12 ejercicios de flujo de potencia",
        "descripcion": (
            "Red PJM de 5 barras de MATPOWER case5 con la referencia en la barra 4 (ángulo 0°). "
            "La barra 1 reúne dos generadores de 40 y 170 MW. Se pide la generación activa "
            "requerida en la barra 4 en AC y en DC."
        ),
        "temas": ["Cuaderno 2", "Barra slack", "PJM", "Flujo de potencia"],
    },
    "cuaderno2_e08": {
        "archivo": "cuaderno2_e08.json",
        "grupo": 2,
        "titulo": "Ejercicio 08 — Seis barras de Wood y Wollenberg",
        "curso": "Cuaderno 2 · 12 ejercicios de flujo de potencia",
        "descripcion": (
            "Red de 6 barras de Wood y Wollenberg (MATPOWER case6ww). Las barras 2 y 3 son PV "
            "(|V| = 1.05 y 1.07 pu) y las barras 4, 5 y 6 tienen igual demanda (70 MW, 70 MVAr). "
            "Se identifica la menor tensión entre las tres barras de carga."
        ),
        "temas": ["Cuaderno 2", "Barras PV", "Pérdidas", "Flujo de potencia"],
    },
    "cuaderno2_e09": {
        "archivo": "cuaderno2_e09.json",
        "grupo": 2,
        "titulo": "Ejercicio 09 — Nueve barras en operación normal",
        "curso": "Cuaderno 2 · 12 ejercicios de flujo de potencia",
        "descripcion": (
            "Sistema IEEE de 9 barras de MATPOWER case9 en operación normal. Se pide la "
            "generación de referencia y el sentido del flujo en la rama 6–7 antes de abrirla."
        ),
        "temas": ["Cuaderno 2", "IEEE 9", "Ybus", "Flujo de potencia"],
    },
    "cuaderno2_e10": {
        "archivo": "cuaderno2_e10.json",
        "grupo": 2,
        "titulo": "Ejercicio 10 — Salida de la línea 6–7",
        "curso": "Cuaderno 2 · 12 ejercicios de flujo de potencia",
        "descripcion": (
            "El mismo sistema de 9 barras del ejercicio 09, sin la rama 6–7. Se compara la "
            "tensión mínima y las pérdidas con el ejercicio 09."
        ),
        "temas": ["Cuaderno 2", "IEEE 9", "Contingencia", "Flujo de potencia"],
    },
    "cuaderno2_e11": {
        "archivo": "cuaderno2_e11.json",
        "grupo": 2,
        "titulo": "Ejercicio 11 — IEEE de 14 barras con tres taps",
        "curso": "Cuaderno 2 · 12 ejercicios de flujo de potencia",
        "descripcion": (
            "Sistema IEEE de 14 barras de MATPOWER case14 con tres taps (ramas 4–7, 4–9 y 5–6), "
            "la carga capacitiva de la barra 4 y el banco de 19 MVAr en la barra 9. Se piden "
            "V14, su ángulo y el balance de potencia activa."
        ),
        "temas": ["Cuaderno 2", "IEEE 14", "Transformador", "Flujo de potencia"],
    },
    "cuaderno2_e12": {
        "archivo": "cuaderno2_e12.json",
        "grupo": 2,
        "titulo": "Ejercicio 12 — IEEE de 30 barras y 41 ramas",
        "curso": "Cuaderno 2 · 12 ejercicios de flujo de potencia",
        "descripcion": (
            "Sistema IEEE de 30 barras y 41 ramas de MATPOWER case_ieee30, con cuatro taps y dos "
            "bancos de compensación (barras 10 y 24). Se pide la tensión mínima y las pérdidas "
            "de las 41 ramas."
        ),
        "temas": ["Cuaderno 2", "IEEE 30", "Ybus", "Flujo de potencia"],
    },
    # --- Grupo 3: PDF 20 ejercicios resueltos (Pumacayo y Romero) ---
    "pdf_e04_gauss_seidel": {
        "archivo": "pdf_e04_gauss_seidel.json",
        "grupo": 3,
        "titulo": "Ejercicio 04 — Gauss-Seidel con dos barras PQ (Pumacayo y Romero, VII·4)",
        "curso": "PDF 20 ejercicios resueltos · Flujo de potencia",
        "descripcion": (
            "Ejercicio 04 del PDF (Pumacayo y Romero, problema VII·4). Red de 3 barras "
            "con base de 50 MVA. La barra 1 es slack (|V| = 1,05 pu). La barra 2 inyecta "
            "0,6 + j1,0 pu (generación) y la barra 3 consume 1,2 + j0,6 pu. Las tres líneas "
            "son iguales: R = 0,021142 pu, X = 0,087483 pu, B = 0,0452 pu. El libro resuelve "
            "con Gauss-Seidel en 6 iteraciones y obtiene V2 = 1,0895∠−0,526° pu y "
            "V3 = 1,0332∠−2,658° pu. El programa da V2 = 1,0893∠−0,585° pu y "
            "V3 = 1,0330∠−2,718° pu (diferencia ≤ 0,03 % y 0,06°)."
        ),
        "temas": ["PDF 20 ejercicios", "Gauss-Seidel", "Barras PQ", "Ybus", "Flujo de potencia"],
    },
    "pdf_e05_gauss_seidel": {
        "archivo": "pdf_e05_gauss_seidel.json",
        "grupo": 3,
        "titulo": "Ejercicio 05 — Gauss-Seidel con control de tensión (Pumacayo y Romero, VII·5)",
        "curso": "PDF 20 ejercicios resueltos · Flujo de potencia",
        "descripcion": (
            "Ejercicio 05 del PDF (VII·5). Es el mismo sistema del ejercicio 04, pero la barra 3 "
            "pasa a ser PV (|V| = 1,05 pu) y la reactiva la suministra un compensador en la "
            "barra 3. El libro usa Gauss-Seidel y se detiene a las 5 iteraciones con "
            "V2 = 1,0974∠−0,6265° pu y V3 = 1,05∠−2,8220° pu. El programa converge a "
            "V2 = 1,0974∠−0,6921° pu y V3 = 1,05∠−2,8862° pu, con Q del compensador = "
            "0,2969 pu (14,85 MVAr), igual que el libro."
        ),
        "temas": ["PDF 20 ejercicios", "Gauss-Seidel", "Barra PV", "Control de tensión", "Flujo de potencia"],
    },
    "pdf_e06_newton_raphson": {
        "archivo": "pdf_e06_newton_raphson.json",
        "grupo": 3,
        "titulo": "Ejercicio 06 — Newton-Raphson en coordenadas polares (Pumacayo y Romero, VII·6)",
        "curso": "PDF 20 ejercicios resueltos · Flujo de potencia",
        "descripcion": (
            "Ejercicio 06 del PDF (VII·6). Es el mismo sistema de 3 barras del ejercicio 04, "
            "resuelto con Newton-Raphson en coordenadas polares. El libro obtiene "
            "V2 = 1,08923∠−0,5830° pu y V3 = 1,03295∠−2,718° pu; el programa obtiene "
            "V2 = 1,089257∠−0,5846° pu y V3 = 1,033017∠−2,7178° pu (coinciden casi exactamente)."
        ),
        "temas": ["PDF 20 ejercicios", "Newton-Raphson", "Coordenadas polares", "Jacobiano", "Flujo de potencia"],
    },
    "pdf_e07_limite_q": {
        "archivo": "pdf_e07_limite_q.json",
        "grupo": 3,
        "titulo": "Ejercicio 07 — Barra PV con límite de potencia reactiva (Pumacayo y Romero, VII·7)",
        "curso": "PDF 20 ejercicios resueltos · Flujo de potencia",
        "descripcion": (
            "Ejercicio 07 del PDF (VII·7). Mismo sistema del ejercicio 05: la barra 3 es PV "
            "(|V| = 1,05 pu) con un generador de reactiva que entrega como máximo 70 MVAr "
            "(1,4 pu). El programa calcula Q neta en la barra 3 = −0,3029 pu (−15,15 MVAr), "
            "así que el generador aporta 0,2969 pu (14,85 MVAr), dentro del límite: la barra "
            "sigue siendo PV. El libro obtiene V2 = 1,0974∠−0,6910° pu y V3 = 1,05∠−2,8850° pu; "
            "el programa obtiene V2 = 1,0974∠−0,6921° pu y V3 = 1,05∠−2,8862° pu."
        ),
        "temas": ["PDF 20 ejercicios", "Barra PV", "Límite de reactiva", "Compensador", "Flujo de potencia"],
    },
}


def _cargar_ejercicios_personalizados() -> None:
    """Registra los ejercicios creados desde la interfaz (archivos personalizado_*.json)."""
    for ruta in sorted(DATOS.glob("personalizado_*.json")):
        try:
            documento = json.loads(ruta.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        meta = documento.get("_meta")
        if not isinstance(meta, dict):
            continue
        eid = str(meta.get("id") or ruta.stem.removeprefix("personalizado_"))
        if not eid or eid in EJERCICIOS:
            continue
        temas = meta.get("temas")
        EJERCICIOS[eid] = {
            "archivo": ruta.name,
            "grupo": int(meta.get("grupo", 4)),
            "titulo": str(meta.get("titulo") or documento.get("nombre") or eid),
            "curso": str(meta.get("curso") or "Mis ejercicios"),
            "descripcion": str(meta.get("descripcion") or ""),
            "temas": [str(t) for t in temas] if isinstance(temas, list) else ["Personalizado"],
        }


_cargar_ejercicios_personalizados()


def cargar_ejercicio(ejercicio_id: str) -> dict[str, Any]:
    meta = EJERCICIOS.get(ejercicio_id)
    if meta is None:
        raise HTTPException(status_code=404, detail="Ejercicio no encontrado.")
    ruta = DATOS / meta["archivo"]
    if not ruta.exists():
        raise HTTPException(status_code=500, detail=f"Falta el archivo de datos {meta['archivo']}.")
    sistema = json.loads(ruta.read_text(encoding="utf-8"))
    sistema.pop("_meta", None)
    return {"id": ejercicio_id, **meta, "sistema": sistema}


def ejecutar_motor(peticion: dict[str, Any]) -> dict[str, Any]:
    if not MOTOR.exists():
        raise HTTPException(
            status_code=500,
            detail=f"No se encuentra el motor C++ en {MOTOR}. Ejecuta: python motor/build.py",
        )
    try:
        proc = subprocess.run(
            [str(MOTOR)],
            input=json.dumps(peticion, ensure_ascii=False).encode("utf-8"),
            capture_output=True,
            timeout=60,
        )
    except subprocess.TimeoutExpired as exc:
        raise HTTPException(status_code=504, detail="El motor tardo demasiado.") from exc
    if proc.returncode != 0:
        raise HTTPException(status_code=500, detail="El motor C++ fallo al ejecutarse.")
    try:
        resp = json.loads(proc.stdout.decode("utf-8"))
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=500, detail="Respuesta invalida del motor.") from exc
    if not resp.get("ok"):
        raise HTTPException(status_code=422, detail=resp.get("error", "Error de calculo."))
    return resp["resultado"]


def redondear(val: Any, nd: int = 6) -> Any:
    """Redondea numeros (y listas anidadas) para la respuesta JSON."""
    if isinstance(val, float):
        if abs(val) < 1e-12:
            return 0.0
        return round(val, nd)
    if isinstance(val, list):
        return [redondear(v, nd) for v in val]
    if isinstance(val, dict):
        return {k: redondear(v, nd) for k, v in val.items()}
    return val


def _paso_ybus(resultado: dict[str, Any]) -> dict[str, Any]:
    ybus = resultado["ybus"]
    n = len(ybus["re"])
    return {
        "id": "ybus",
        "tipo": "ybus",
        "titulo": "Paso 1. Construir la matriz de admitancias Ybus",
        "explicacion": (
            "Cada linea se convierte en su admitancia serie y = 1/(R + jX). Con el modelo pi, "
            "la mitad de la carga capacitiva B/2 va en cada extremo. La diagonal suma y + jB/2 y "
            "los terminos fuera de la diagonal restan y. Para un transformador se divide por el tap. "
            "El resultado es una matriz de " + str(n) + " x " + str(n) + " con la tension de cada "
            "barra en grados de libertad."
        ),
        "datos": {"matriz": redondear(ybus), "n": n},
    }


def _paso_convergencia(pasos: list[dict[str, Any]], paso: dict[str, Any],
                       tolerancia: float) -> dict[str, Any]:
    return {
        "id": f"iter_{paso['numero']}",
        "tipo": "convergencia",
        "titulo": f"Paso {len(pasos) + 1}. Verificar la convergencia",
        "explicacion": (
            "Se recalculan P y Q con las tensiones actuales. El error es el mayor desajuste "
            "entre la potencia especificada y la calculada. Como el error es menor que la "
            "tolerancia, el proceso termina: las tensiones ya son la solucion."
        ),
        "datos": {
            "numero": paso["numero"],
            "error": paso["error"],
            "tolerancia": tolerancia,
            "vm": redondear(paso["vm"]),
            "va_grados": redondear(paso["va_grados"]),
        },
    }


def construir_pasos(resultado: dict[str, Any]) -> list[dict[str, Any]]:
    """Convierte la traza del motor en pasos con titulo y explicacion."""
    pasos: list[dict[str, Any]] = [_paso_ybus(resultado)]
    algoritmo = resultado.get("algoritmo", "newton_raphson")
    variables = resultado.get("variables", [])
    tol = resultado["tolerancia"]

    if algoritmo == "newton_raphson":
        for paso in resultado["traza"]:
            if len(paso["dx"]) == 0:
                pasos.append(_paso_convergencia(pasos, paso, tol))
                continue
            pasos.append({
                "id": f"iter_{paso['numero']}",
                "tipo": "iteracion",
                "titulo": (
                    f"Paso {len(pasos) + 1}. Iteracion {paso['numero']}: "
                    "desajustes, Jacobiano y correccion"
                ),
                "explicacion": (
                    "a) Con las tensiones actuales se calcula la potencia inyectada en cada barra: "
                    "S_i = V_i * conj(sum_j Y_ij * V_j). "
                    "b) Se obtiene el desajuste: dP = P_especificada - P_calculada en las barras PV y PQ, "
                    "y dQ = Q_especificada - Q_calculada en las barras PQ. "
                    "c) Se arma el Jacobiano reducido con las derivadas parciales de P y Q respecto a "
                    "los angulos y magnitudes de tension. "
                    "d) Se resuelve J * dx = [dP, dQ] para hallar la correccion. "
                    "e) Se actualizan los angulos y las magnitudes: x_nuevo = x + dx."
                ),
                "datos": {
                    "numero": paso["numero"],
                    "error": paso["error"],
                    "variables": variables,
                    "dP": redondear(paso["dP"]),
                    "dQ": redondear(paso["dQ"]),
                    "jacobiano": redondear(paso["jacobiano"]),
                    "dx": redondear(paso["dx"]),
                    "vm": redondear(paso["vm"]),
                    "va_grados": redondear(paso["va_grados"]),
                    "P": redondear(paso["P"]),
                    "Q": redondear(paso["Q"]),
                },
            })

    elif algoritmo == "gauss_seidel":
        for paso in resultado["traza_gs"]:
            if paso["error"] < tol:
                pasos.append(_paso_convergencia(pasos, paso, tol))
                continue
            pasos.append({
                "id": f"iter_{paso['numero']}",
                "tipo": "iteracion_gs",
                "titulo": f"Paso {len(pasos) + 1}. Iteracion {paso['numero']} de Gauss-Seidel",
                "explicacion": (
                    "En cada iteracion se recorre barra por barra y se calcula la tension nueva "
                    "con los valores mas recientes: V_i = (1/Y_ii) * (conj(S_i)/conj(V_i) - "
                    "sum_{j!=i} Y_ij * V_j). En una barra PQ se usan P y Q especificados. En una "
                    "barra PV se calcula Q con la tension actual y luego se restaura la magnitud "
                    "|V| especificada. Al terminar la vuelta se calculan P y Q de todas las barras "
                    "y se mide el mayor desajuste."
                ),
                "datos": {
                    "numero": paso["numero"],
                    "error": paso["error"],
                    "vm": redondear(paso["vm"]),
                    "va_grados": redondear(paso["va_grados"]),
                },
            })

    elif algoritmo == "desacoplado_rapido":
        for paso in resultado["traza_desacoplado"]:
            if len(paso["dVa"]) == 0 and len(paso["dVm"]) == 0:
                pasos.append(_paso_convergencia(pasos, paso, tol))
                continue
            pasos.append({
                "id": f"iter_{paso['numero']}",
                "tipo": "iteracion_desacoplado",
                "titulo": (
                    f"Paso {len(pasos) + 1}. Iteracion {paso['numero']} del desacoplado rapido"
                ),
                "explicacion": (
                    "a) Se calculan P y Q con las tensiones actuales y los desajustes "
                    "normalizados: dP/|V| en barras PV y PQ, y dQ/|V| en barras PQ. "
                    "b) Se resuelven dos sistemas lineales mas pequenos y constantes: "
                    "B' * dtheta = dP/|V| y B'' * d|V| = dQ/|V|. B' usa solo la parte serie de la "
                    "Ybus (aprox. 1/X) y B'' usa la Ybus completa; por eso se arman una sola vez. "
                    "c) Se actualizan los angulos (theta += dtheta) y las magnitudes "
                    "(|V| *= 1 + d|V|). El paso acopla P con los angulos y Q con |V|."
                ),
                "datos": {
                    "numero": paso["numero"],
                    "error": paso["error"],
                    "variables": variables,
                    "dP": redondear(paso["dP"]),
                    "dQ": redondear(paso["dQ"]),
                    "dVa": redondear(paso["dVa"]),
                    "dVm": redondear(paso["dVm"]),
                    "vm": redondear(paso["vm"]),
                    "va_grados": redondear(paso["va_grados"]),
                },
            })

    elif algoritmo == "flujo_dc":
        pasos.append({
            "id": "flujo_dc",
            "tipo": "flujo_dc",
            "titulo": f"Paso {len(pasos) + 1}. Resolver el flujo de potencia DC",
            "explicacion": (
                "El flujo DC supone |V| = 1 pu y angulos pequenos. Con eso la potencia entre dos "
                "barras es P_ij = (theta_i - theta_j) / (x_ij * tap). La Ybus se reduce a la matriz "
                "de susceptancias B. Se resuelve el sistema lineal B * theta = P_especificada en "
                "las barras PV y PQ, con el angulo de la slack fijo. Es un calculo directo, sin "
                "iteraciones. En el modelo las perdidas son cero."
            ),
            "datos": {
                "matriz_b": redondear(resultado["matriz_b"]),
                "theta_grados": redondear(resultado["theta_grados"]),
                "P": redondear([b["P_pu"] for b in resultado["barras"]]),
                "pspec": redondear(resultado.get("ps", [])),
            },
        })

    explicacion_resultado = (
        "Con las tensiones finales se calculan las potencias de cada barra. En la barra slack "
        "el generador cubre la potencia que pide la red: Pg = P_calculada + Pd y "
        "Qg = Q_calculada + Qd. En las barras PQ se comprueba que la potencia calculada "
        "coincide con la especificada. Las potencias se muestran en MW y Mvar con la base de "
        "100 MVA del sistema."
    )
    if algoritmo == "flujo_dc":
        explicacion_resultado = (
            "Con los angulos del flujo DC se calcula la potencia activa inyectada en cada barra: "
            "P = B * theta + inyecciones. La magnitud de tension se supone 1.0 pu y Q = 0. "
            "La barra slack cubre el balance del sistema. Las potencias se muestran en MW con "
            "la base del sistema."
        )
    pasos.append({
        "id": "resultado",
        "tipo": "resultado",
        "titulo": f"Paso {len(pasos) + 1}. Resultados finales",
        "explicacion": explicacion_resultado,
        "datos": {
            "convergio": resultado["convergio"],
            "iteraciones": resultado["iteraciones"],
            "error": resultado["error"],
            "barras": redondear(resultado["barras"]),
            "base_mva": resultado["barras"][0]["base_mva"] if resultado["barras"] else 100.0,
        },
    })
    return pasos


class PeticionDiagrama(BaseModel):
    sistema: dict[str, Any]
    opciones: OpcionesResolucion = Field(default_factory=OpcionesResolucion)


class PeticionNuevoEjercicio(BaseModel):
    """Datos para guardar un ejercicio nuevo desde la interfaz."""
    titulo: str
    descripcion: str = ""
    curso: str = "Mis ejercicios"
    temas: list[str] = Field(default_factory=list)
    sistema: dict[str, Any]


class PeticionExportarPsp(BaseModel):
    """Guarda el diagrama del editor unifilar como archivo .psp de PSP-UFU."""
    sistema: dict[str, Any]
    nombre: str = "proyecto"


class PeticionFalla(BaseModel):
    """Falla en derivacion (como Fault de PSP-UFU) sobre el diagrama dibujado."""
    sistema: dict[str, Any]
    barra: int
    tipo: Literal["trifasica", "lg", "ll", "llg"] = "trifasica"
    zf: float = Field(default=0.0, ge=0, description="Impedancia de falla [pu]")
    x_gen: float = Field(default=0.2, gt=0, description="Reactancia de maquina X1 = X2 [pu]")
    x2_gen: float = Field(default=-1.0, description="X2 [pu]; negativo: igual a x_gen")
    x0_gen: float = Field(default=0.05, ge=0, description="Reactancia de secuencia cero X0 [pu]")
    z0_factor: float = Field(default=3.0, gt=0, description="Relacion Z0 / Z1 de las lineas")


_TIPOS_BARRA = {"pq", "pv", "slack", "motor"}
_CAMPOS_BARRA = (
    ("vm", 1.0), ("va", 0.0), ("pd", 0.0), ("qd", 0.0), ("pg", 0.0), ("qg", 0.0),
    ("qmin", -999.0), ("qmax", 999.0), ("gs", 0.0), ("bs", 0.0),
)
_CAMPOS_LINEA = (("r", 0.0), ("x", 0.01), ("b", 0.0), ("tap", 1.0), ("shift", 0.0))


def _numero(valor: Any, mensaje: str) -> float:
    if isinstance(valor, bool) or valor is None:
        raise HTTPException(status_code=422, detail=mensaje)
    try:
        numero = float(valor)
    except (TypeError, ValueError):
        raise HTTPException(status_code=422, detail=mensaje) from None
    if not math.isfinite(numero):
        raise HTTPException(status_code=422, detail=mensaje)
    return numero


def _entero(valor: Any, mensaje: str) -> int:
    return int(round(_numero(valor, mensaje)))


def normalizar_diagrama(datos: dict[str, Any]) -> dict[str, Any]:
    """Valida el diagrama dibujado y lo devuelve como sistema listo para el motor."""
    crudas = datos.get("barras") or []
    if not crudas:
        raise HTTPException(status_code=422, detail="El diagrama está vacío: añade al menos una barra.")
    barras: list[dict[str, Any]] = []
    vistos: set[int] = set()
    for d in crudas:
        bid = _entero(d.get("id"), "Cada barra necesita un id numérico.")
        if bid in vistos:
            raise HTTPException(status_code=422, detail=f"Hay dos barras con el id {bid}.")
        vistos.add(bid)
        tipo = str(d.get("tipo", "pq")).lower()
        if tipo not in _TIPOS_BARRA:
            raise HTTPException(status_code=422, detail=f"La barra {bid} tiene un tipo desconocido: {tipo}.")
        barra: dict[str, Any] = {"id": bid, "tipo": tipo}
        for campo, defecto in _CAMPOS_BARRA:
            barra[campo] = _numero(
                d.get(campo, defecto),
                f"La barra {bid} tiene un valor no numérico en «{campo}».",
            )
        barras.append(barra)
    if not any(b["tipo"] == "slack" for b in barras):
        raise HTTPException(
            status_code=422,
            detail="Necesitas una barra oscilante (slack) para resolver el flujo.",
        )
    lineas: list[dict[str, Any]] = []
    for k, d in enumerate(datos.get("lineas") or [], start=1):
        desde = _entero(d.get("desde"), f"La rama {k} necesita barra de origen y de destino.")
        hacia = _entero(d.get("hacia"), f"La rama {k} necesita barra de origen y de destino.")
        if desde not in vistos or hacia not in vistos:
            raise HTTPException(
                status_code=422,
                detail=f"La rama {k} une barras que no existen ({desde} → {hacia}).",
            )
        if desde == hacia:
            raise HTTPException(
                status_code=422, detail=f"La rama {k} une la barra {desde} consigo misma."
            )
        linea: dict[str, Any] = {"desde": desde, "hacia": hacia}
        for campo, defecto in _CAMPOS_LINEA:
            linea[campo] = _numero(
                d.get(campo, defecto),
                f"La rama {k} ({desde} → {hacia}) tiene un valor no numérico en «{campo}».",
            )
        if abs(linea["r"]) + abs(linea["x"]) < 1e-12:
            raise HTTPException(
                status_code=422,
                detail=f"La rama {k} ({desde} → {hacia}) necesita R o X distintos de cero.",
            )
        if linea["tap"] <= 0:
            raise HTTPException(
                status_code=422,
                detail=f"La rama {k} ({desde} → {hacia}) necesita un tap mayor que cero.",
            )
        lineas.append(linea)
    adyacentes: dict[int, list[int]] = {b["id"]: [] for b in barras}
    for linea in lineas:
        adyacentes[linea["desde"]].append(linea["hacia"])
        adyacentes[linea["hacia"]].append(linea["desde"])
    slack_id = next(b["id"] for b in barras if b["tipo"] == "slack")
    alcanzadas = {slack_id}
    cola = [slack_id]
    while cola:
        actual = cola.pop(0)
        for vecino in adyacentes[actual]:
            if vecino not in alcanzadas:
                alcanzadas.add(vecino)
                cola.append(vecino)
    sueltas = [b["id"] for b in barras if b["id"] not in alcanzadas]
    if sueltas:
        raise HTTPException(
            status_code=422,
            detail="Sin camino al slack: "
            + ", ".join(f"barra {i}" for i in sueltas)
            + ". Únelas con una rama.",
        )
    base = _numero(datos.get("base_mva", 100.0), "La base MVA debe ser numérica.")
    if base <= 0:
        raise HTTPException(status_code=422, detail="La base MVA debe ser mayor que cero.")
    return {
        "nombre": str(datos.get("nombre") or "Diagrama"),
        "base_mva": base,
        "barras": barras,
        "lineas": lineas,
    }


def _flujos_ramas(sistema: dict[str, Any], resultado: dict[str, Any]) -> list[dict[str, Any]]:
    """Potencia en cada extremo de cada rama (modelo pi con tap)."""
    base = sistema["base_mva"]
    indice = {b["id"]: i for i, b in enumerate(resultado["barras"])}
    tensiones = [
        b["vm"] * complex(
            math.cos(math.radians(b["va_grados"])),
            math.sin(math.radians(b["va_grados"])),
        )
        for b in resultado["barras"]
    ]
    ramas: list[dict[str, Any]] = []
    if resultado.get("algoritmo") == "flujo_dc":
        thetas = resultado.get("theta_grados") or []
        for ln in sistema["lineas"]:
            i = indice[ln["desde"]]
            j = indice[ln["hacia"]]
            if ln["x"] == 0:
                raise HTTPException(
                    status_code=422,
                    detail="El flujo DC requiere X distinta de cero en todas las ramas.",
                )
            p = (
                math.radians(thetas[i] - thetas[j]) - math.radians(ln["shift"])
            ) / (ln["x"] * ln["tap"])
            ramas.append({
                "desde": ln["desde"],
                "hacia": ln["hacia"],
                "p_mw": p * base,
                "q_mvar": 0.0,
                "p_hacia_mw": -p * base,
                "q_hacia_mvar": 0.0,
                "perdida_mw": 0.0,
            })
        return ramas
    for ln in sistema["lineas"]:
        i = indice[ln["desde"]]
        j = indice[ln["hacia"]]
        y = 1.0 / complex(ln["r"], ln["x"])
        angulo = math.radians(ln["shift"])
        t = ln["tap"] * complex(math.cos(angulo), math.sin(angulo))
        t2 = abs(t) ** 2
        ysh = 1j * ln["b"] / 2.0
        i_desde = (y / t2 + ysh / t2) * tensiones[i] - (y / t.conjugate()) * tensiones[j]
        i_hacia = -(y / t) * tensiones[i] + (y + ysh) * tensiones[j]
        s_desde = tensiones[i] * i_desde.conjugate()
        s_hacia = tensiones[j] * i_hacia.conjugate()
        ramas.append({
            "desde": ln["desde"],
            "hacia": ln["hacia"],
            "p_mw": s_desde.real * base,
            "q_mvar": s_desde.imag * base,
            "p_hacia_mw": s_hacia.real * base,
            "q_hacia_mvar": s_hacia.imag * base,
            "perdida_mw": (s_desde + s_hacia).real * base,
        })
    return ramas


@app.get("/api/salud")
def salud() -> dict[str, Any]:
    return {"ok": True, "motor_disponible": MOTOR.exists(), "motor": str(MOTOR)}


@app.get("/api/ejercicios")
def listar_ejercicios() -> list[dict[str, Any]]:
    return [
        {
            "id": eid,
            "grupo": meta["grupo"],
            "titulo": meta["titulo"],
            "curso": meta["curso"],
            "descripcion": meta["descripcion"],
            "temas": meta["temas"],
        }
        for eid, meta in EJERCICIOS.items()
    ]


def _slug_ejercicio(texto: str) -> str:
    normal = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-zA-Z0-9]+", "_", normal).strip("_").lower()
    return slug[:40] or "ejercicio"


@app.post("/api/ejercicios", status_code=201)
def crear_ejercicio(p: PeticionNuevoEjercicio) -> dict[str, Any]:
    """Valida, guarda y registra un ejercicio personalizado (grupo 4)."""
    titulo = p.titulo.strip()
    if len(titulo) < 3:
        raise HTTPException(status_code=422, detail="El título necesita al menos 3 caracteres.")
    sistema = normalizar_diagrama(p.sistema)
    sistema["nombre"] = titulo
    base_id = _slug_ejercicio(titulo)
    eid = base_id
    numero = 2
    while eid in EJERCICIOS or (DATOS / f"personalizado_{eid}.json").exists():
        eid = f"{base_id}_{numero}"
        numero += 1
    descripcion = p.descripcion.strip() or "Ejercicio personalizado creado desde la interfaz."
    curso = p.curso.strip() or "Mis ejercicios"
    temas = [str(t).strip() for t in p.temas if str(t).strip()] or ["Personalizado", "Flujo de potencia"]
    meta = {
        "id": eid,
        "grupo": 4,
        "titulo": titulo,
        "curso": curso,
        "descripcion": descripcion,
        "temas": temas,
    }
    archivo = f"personalizado_{eid}.json"
    documento = {**sistema, "_meta": meta}
    try:
        (DATOS / archivo).write_text(
            json.dumps(documento, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    except OSError as exc:
        raise HTTPException(status_code=500, detail="No se pudo guardar el ejercicio.") from exc
    EJERCICIOS[eid] = {k: v for k, v in meta.items() if k != "id"} | {"archivo": archivo}
    return meta


@app.get("/api/ejercicios/{ejercicio_id}")
def obtener_ejercicio(ejercicio_id: str) -> dict[str, Any]:
    return cargar_ejercicio(ejercicio_id)


@app.post("/api/ejercicios/{ejercicio_id}/resolver")
def resolver_ejercicio(ejercicio_id: str, opciones: OpcionesResolucion) -> dict[str, Any]:
    ejercicio = cargar_ejercicio(ejercicio_id)
    peticion = {
        "metodo": "flujo_potencia",
        "sistema": ejercicio["sistema"],
        "opciones": {
            "algoritmo": opciones.algoritmo,
            "tol": opciones.tol,
            "max_iter": opciones.max_iter,
        },
    }
    resultado = ejecutar_motor(peticion)
    return {
        "ejercicio_id": ejercicio_id,
        "titulo": ejercicio["titulo"],
        "algoritmo": opciones.algoritmo,
        "metodo": resultado["metodo"],
        "convergio": resultado["convergio"],
        "iteraciones": resultado["iteraciones"],
        "error": resultado["error"],
        "barras": redondear(resultado["barras"]),
        "pasos": construir_pasos(resultado),
    }


@app.get("/api/libro/lecciones")
def libro_lecciones() -> list[dict[str, Any]]:
    """Lecciones de los libros de texto para Prácticas guiadas.

    Lee Stevenson cap. 6 (por unidad) y Grainger & Stevenson caps. 7-9 del
    programa original y devuelve enunciado, pasos del libro y resultado.
    """
    salida: list[dict[str, Any]] = []
    for archivo, capitulo in (("aprender_cap6.json", "cap6"), ("aprender_cap8.json", "cap8")):
        ruta = LIBRO / archivo
        if not ruta.exists():
            continue
        try:
            documento = json.loads(ruta.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        for leccion in documento.get("lecciones", []):
            if not isinstance(leccion, dict):
                continue
            pasos = leccion.get("pasos_libro") or []
            salida.append({
                "id": f"{capitulo}_{leccion.get('id', '')}",
                "capitulo": capitulo,
                "fuente": documento.get("fuente", ""),
                "numero": leccion.get("numero", ""),
                "numero_libro": leccion.get("numero_libro", ""),
                "titulo": leccion.get("titulo", ""),
                "tema": leccion.get("tema", ""),
                "objetivo": leccion.get("objetivo", ""),
                "enunciado": leccion.get("enunciado", ""),
                "explicacion": leccion.get("explicacion", ""),
                "pista": leccion.get("pista", ""),
                "resultado_libro": leccion.get("resultado_libro", ""),
                "caso": leccion.get("caso", ""),
                "pasos": [
                    {
                        "titulo": str(p.get("titulo", "")),
                        "detalle": str(p.get("detalle", "")),
                        "formula": str(p.get("formula", "")),
                    }
                    for p in pasos
                    if isinstance(p, dict)
                ],
            })
    return salida


class PeticionPdfTemario(BaseModel):
    """Capítulo de Prácticas guiadas con sus ejercicios ya desarrollados."""
    capitulo: str
    libros: list[str] = Field(default_factory=list)
    metodo: list[str] = Field(default_factory=list)
    ejercicios: list[dict[str, Any]] = Field(default_factory=list)
    nombre_archivo: str | None = None
    titulo_documento: str | None = None


@app.post("/api/temario/pdf")
def temario_pdf(p: PeticionPdfTemario) -> Response:
    """Genera el PDF A4 con las respuestas paso a paso del capítulo."""
    if not p.ejercicios:
        raise HTTPException(status_code=422, detail="No hay ejercicios para exportar.")
    try:
        from temario_pdf import generar_pdf_temario
    except ImportError as exc:  # reportlab es opcional hasta que se pide un PDF
        raise HTTPException(
            status_code=500,
            detail="Falta la librería reportlab. Ejecuta: python -m pip install reportlab",
        ) from exc
    datos = generar_pdf_temario(p.model_dump())
    base = p.nombre_archivo or p.capitulo or "practicas_guiadas"
    nombre = re.sub(r"[^A-Za-z0-9_-]+", "_", base, flags=re.ASCII).strip("_") or "practicas_guiadas"
    return Response(
        content=datos,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{nombre}.pdf"'},
    )


class PeticionIA(BaseModel):
    """Foto de un ejercicio (data URL o base64) para resolverla con IA."""
    imagen: str
    modelo: str | None = None


@app.get("/api/ia/estado")
def ia_estado() -> dict[str, Any]:
    """Comprueba si Ollama responde y si el modelo de visión está instalado."""
    return estado_ollama()


@app.post("/api/ia/analizar")
def ia_analizar(peticion: PeticionIA) -> dict[str, Any]:
    """Lee la foto con Ollama, guarda el proyecto, lo resuelve y devuelve la solución."""
    try:
        extraido = analizar_imagen(peticion.imagen, modelo=peticion.modelo)
    except ErrorIA as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    datos = extraido["sistema"]
    avisos: list[str] = list(extraido.get("avisos") or [])
    barras = [b for b in datos.get("barras", []) if isinstance(b, dict)]
    if barras and not any(b.get("tipo") == "slack" for b in barras):
        candidata = next(
            (b for b in barras if b.get("tipo") == "pv" or float(b.get("pg") or 0) > 0),
            barras[0],
        )
        candidata["tipo"] = "slack"
        avisos.append(
            f"La IA no marcó una barra slack; se tomó la barra {candidata.get('id')} como oscilante."
        )
    try:
        sistema = normalizar_diagrama(datos)
    except HTTPException as exc:
        raise HTTPException(
            status_code=422,
            detail=f"Los datos leídos de la foto no forman una red válida: {exc.detail}",
        ) from exc
    titulo = str(extraido.get("titulo") or "Ejercicio de foto").strip() or "Ejercicio de foto"
    enunciado = str(extraido.get("enunciado") or "").strip()
    descripcion = (
        enunciado[:400] if enunciado else "Ejercicio leído desde una foto con IA (Ollama)."
    )
    meta = crear_ejercicio(
        PeticionNuevoEjercicio(
            titulo=titulo,
            descripcion=descripcion,
            curso="Mis ejercicios",
            temas=["IA", "Flujo de potencia"],
            sistema=sistema,
        )
    )
    resolucion: dict[str, Any] | None = None
    try:
        resolucion = resolver_ejercicio(
            meta["id"],
            OpcionesResolucion(algoritmo="newton_raphson", tol=1e-6, max_iter=50),
        )
    except HTTPException as exc:
        avisos.append(f"El proyecto se guardó, pero el cálculo falló: {exc.detail}")
    return {
        "ejercicio": obtener_ejercicio(meta["id"]),
        "resolucion": resolucion,
        "avisos": avisos,
        "enunciado": enunciado,
        "modelo": extraido.get("modelo"),
        "duracion_s": extraido.get("duracion_s"),
    }


@app.post("/api/diagrama/falla")
def falla_diagrama(peticion: PeticionFalla) -> dict[str, Any]:
    """Calcula la falla en una barra y el nivel de cortocircuito de todas las barras."""
    sistema = normalizar_diagrama(peticion.sistema)
    if not any(b["id"] == peticion.barra for b in sistema["barras"]):
        raise HTTPException(
            status_code=422, detail=f"La barra {peticion.barra} no existe en el diagrama."
        )
    resultado = ejecutar_motor({
        "metodo": "falla",
        "sistema": sistema,
        "opciones": {
            "barra": peticion.barra,
            "tipo": peticion.tipo,
            "zf": peticion.zf,
            "x_gen": peticion.x_gen,
            "x2_gen": peticion.x2_gen,
            "x0_gen": peticion.x0_gen,
            "z0_factor": peticion.z0_factor,
        },
    })
    return redondear(resultado)


@app.post("/api/diagrama/resolver")
def resolver_diagrama(peticion: PeticionDiagrama) -> dict[str, Any]:
    """Resuelve el sistema dibujado en el editor unifilar."""
    sistema = normalizar_diagrama(peticion.sistema)
    opciones = peticion.opciones
    resultado = ejecutar_motor({
        "metodo": "flujo_potencia",
        "sistema": sistema,
        "opciones": {
            "algoritmo": opciones.algoritmo,
            "tol": opciones.tol,
            "max_iter": opciones.max_iter,
        },
    })
    return {
        "algoritmo": opciones.algoritmo,
        "metodo": resultado["metodo"],
        "convergio": resultado["convergio"],
        "iteraciones": resultado["iteraciones"],
        "error": resultado["error"],
        "barras": redondear(resultado["barras"]),
        "ramas": redondear(_flujos_ramas(sistema, resultado)),
        "ybus": redondear(resultado["ybus"]),
        "traza": [
            {"numero": p["numero"], "error": p["error"]}
            for p in resultado.get("traza", [])
        ],
    }


# ---------------------------------------------------------------------------
# Editor unifilar web: exporta el diagrama al formato .psp de PSP-UFU.
# ---------------------------------------------------------------------------


@app.post("/api/psp/exportar")
def exportar_psp(p: PeticionExportarPsp) -> dict[str, Any]:
    sistema = normalizar_diagrama(p.sistema)
    nombre = p.nombre.strip() or str(sistema.get("nombre") or "proyecto")
    try:
        xml = psp_xml(sistema, nombre)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    normal = unicodedata.normalize("NFKD", nombre).encode("ascii", "ignore").decode("ascii")
    archivo = (re.sub(r"[^a-zA-Z0-9]+", "_", normal).strip("_").lower()[:50] or "proyecto") + ".psp"
    return {"archivo": archivo, "xml": xml.decode("utf-8")}


# ---------------------------------------------------------------------------
# Seccion «Temas»: linea de transmision, fallas con secuencias, Zbus y
# sistema por unidad con transformadores y taps.
# ---------------------------------------------------------------------------


def _ctexto(c: dict[str, Any], dec: int = 4) -> str:
    z = complex(c["re"], c["im"])
    return f"{abs(z):.{dec}f} ∠ {math.degrees(math.atan2(z.imag, z.real)):.2f}°"


def _rect(c: dict[str, Any], dec: int = 4) -> str:
    signo = "+" if c["im"] >= 0 else "−"
    return f"{c['re']:.{dec}f} {signo} j{abs(c['im']):.{dec}f}"


def _bloque_kv(titulo: str, filas: list[tuple[str, str]]) -> dict[str, Any]:
    return {
        "tipo": "kv",
        "titulo": titulo,
        "filas": [{"etiqueta": k, "valor": v} for k, v in filas],
    }


def _bloque_tabla(titulo: str, columnas: list[str], filas: list[list[str]]) -> dict[str, Any]:
    return {"tipo": "tabla", "titulo": titulo, "columnas": columnas, "filas": filas}


def _bloque_matriz(titulo: str, matriz: dict[str, Any], nombres: list[str]) -> dict[str, Any]:
    m = redondear(matriz, 6)
    return {
        "tipo": "matriz",
        "titulo": titulo,
        "compleja": True,
        "re": m["re"],
        "im": m["im"],
        "filasTitulo": nombres,
        "columnas": nombres,
    }


def _paso_tema(pid: str, titulo: str, explicacion: str,
               bloques: list[dict[str, Any]]) -> dict[str, Any]:
    return {"id": pid, "titulo": titulo, "explicacion": explicacion, "bloques": bloques}


class PeticionLineaTema(BaseModel):
    modelo: Literal["corta", "pi_nominal", "larga_exacta"] = "pi_nominal"
    frecuencia: float = Field(default=60.0, gt=0)
    longitud_km: float = Field(default=200.0, gt=0)
    r_ohm_km: float = Field(default=0.032, ge=0)
    x_ohm_km: float = Field(default=0.35, ge=0)
    b_us_km: float = Field(default=4.2, ge=0)
    vr_kv: float = Field(default=327.75, gt=0)
    p_mw: float = 700.0
    q_mvar: float = -99.7446


class PeticionFallasTema(BaseModel):
    sistema: dict[str, Any]
    barra: int
    tipo: Literal["trifasica", "lg", "ll", "llg"] = "trifasica"
    zf: float = Field(default=0.0, ge=0)
    x_gen: float = Field(default=0.2, gt=0)
    x0_gen: float = Field(default=0.05, ge=0)
    z0_factor: float = Field(default=3.0, gt=0)
    base_kv: float = Field(default=0.0, ge=0)


class ModZbusEntrada(BaseModel):
    tipo: int = Field(default=1, ge=1, le=4)
    zb_r: float = 0.0
    zb_x: float = 0.0
    i: int = 0
    j: int = 0


class PeticionZbusTema(BaseModel):
    modo: Literal["construccion", "red"] = "construccion"
    pasos: list[ModZbusEntrada] = Field(default_factory=list)
    sistema: dict[str, Any] | None = None


class PeticionPorUnidadTema(BaseModel):
    s_base: float = Field(default=100.0, gt=0)
    v_base1: float = Field(default=220.0, gt=0)
    v_base2: float = Field(default=66.0, gt=0)
    s_nom: float = Field(default=60.0, gt=0)
    v_nom1: float = Field(default=220.0, gt=0)
    v_nom2: float = Field(default=66.0, gt=0)
    z_pct: float = Field(default=10.0, gt=0)
    tap_pct: float = 5.0
    v1_pu: float = Field(default=1.0, gt=0)
    p_mw: float = 50.0
    q_mvar: float = 20.0


_FORMULAS_FALLA = {
    "trifasica": "I1 = E / (Z1 + Zf); I2 = I0 = 0.",
    "lg": "I1 = I2 = I0 = E / (Z1 + Z2 + Z0 + 3·Zf).",
    "ll": "I1 = E / (Z1 + Z2 + Zf); I2 = −I1; I0 = 0.",
    "llg": (
        "I1 = E / [Z1 + Z2·(Z0 + 3Zf)/(Z2 + Z0 + 3Zf)]; "
        "I2 = −I1·(Z0 + 3Zf)/(Z2 + Z0 + 3Zf); "
        "I0 = −I1·Z2/(Z2 + Z0 + 3Zf)."
    ),
}


@app.post("/api/temas/linea")
def tema_linea(p: PeticionLineaTema) -> dict[str, Any]:
    r = ejecutar_motor({
        "metodo": "linea_transmision",
        "opciones": {
            "modelo": p.modelo,
            "frecuencia": p.frecuencia,
            "longitud_km": p.longitud_km,
            "r_ohm_km": p.r_ohm_km,
            "x_ohm_km": p.x_ohm_km,
            "b_us_km": p.b_us_km,
            "vr_kv": p.vr_kv,
            "p_mw": p.p_mw,
            "q_mvar": p.q_mvar,
        },
    })
    etiqueta = {
        "corta": "Línea corta (solo Z serie)",
        "pi_nominal": "Línea media (π nominal)",
        "larga_exacta": "Línea larga (modelo distribuido exacto)",
    }[p.modelo]
    pasos = [
        _paso_tema(
            "datos",
            "Paso 1. Datos y modelo de la línea",
            "Se multiplican los parámetros por kilómetro por la longitud L. "
            "Z = (r + jx)·L es la impedancia serie total y Y = jb·L la admitancia "
            "capacitiva total de la línea.",
            [
                _bloque_kv("Datos de entrada", [
                    ("Modelo", etiqueta),
                    ("Longitud", f"{r['longitud_km']:g} km"),
                    ("Frecuencia", f"{r['frecuencia']:g} Hz"),
                    ("Tensión en recepción", f"{r['vr_kv']:g} kV (línea-línea)"),
                    ("Carga en recepción", f"{r['p_mw']:g} MW, {r['q_mvar']:g} MVAr"),
                    ("r, x, b por km", f"{r['r_ohm_km']:g} Ω/km, {r['x_ohm_km']:g} Ω/km, {r['b_us_km']:g} µS/km"),
                ]),
                _bloque_kv("Parámetros totales", [
                    ("Z = R + jX", f"{_rect(r['z_total'], 4)} Ω"),
                    ("Y = jB", f"{_rect(r['y_total'], 6)} S"),
                ]),
            ],
        ),
        _paso_tema(
            "abcd",
            "Paso 2. Constantes ABCD del modelo elegido",
            {
                "corta": "Para una línea corta se desprecia la derivación: A = D = 1, B = Z, C = 0.",
                "pi_nominal": (
                    "Modelo π nominal: A = D = 1 + ZY/2, B = Z, C = Y·(1 + ZY/4). "
                    "La mitad de Y se coloca en cada extremo."
                ),
                "larga_exacta": (
                    "Modelo distribuido: γ = √(z·y), Zc = √(z/y) y θ = γ·L. "
                    "A = D = cosh θ, B = Zc·senh θ y C = senh θ / Zc."
                ),
            }[p.modelo],
            [
                _bloque_kv("Constantes ABCD", [
                    ("A = D", _ctexto(r["A"], 5)),
                    ("B", f"{_ctexto(r['B'], 4)} Ω"),
                    ("C", f"{_ctexto(r['C'], 4)} S"),
                ]),
                *(
                    [_bloque_kv("Parámetros distribuidos", [
                        ("γ", f"{r['gamma_real']:.6e} + j{r['gamma_imag']:.6e} 1/km"),
                        ("Zc", f"{r['zc_ohm']:.3f} Ω"),
                        ("θ = γ·L", f"{r['theta']:.6f} rad"),
                        ("SIL = kV²/Zc", f"{r['sil_mw']:.2f} MW"),
                    ])] if p.modelo == "larga_exacta" else []
                ),
            ],
        ),
        _paso_tema(
            "recepcion",
            "Paso 3. Tensión y corriente en recepción",
            "Se toma la tensión de fase de recepción como referencia. Con S = P + jQ, "
            "la corriente se obtiene de S = 3·Vr·Ir*: Ir = conj(Sr / (3·Vr)).",
            [
                _bloque_kv("Recepción", [
                    ("Vr por fase", f"{r['vr_fase_kv']['mag']:.4f} ∠ 0° kV"),
                    ("Sr", f"{r['sr_mva']['re']:.3f} + j{r['sr_mva']['im']:.3f} MVA"),
                    ("Ir", f"{r['ir_ka']['mag']:.5f} ∠ {r['ir_ka']['ang_grados']:.3f}° kA"),
                ]),
            ],
        ),
        _paso_tema(
            "emision",
            "Paso 4. Tensión y corriente en emisión",
            "Se aplican las ecuaciones de la línea: Vs = A·Vr + B·Ir e Is = C·Vr + D·Ir. "
            "B está en Ω y C en S, así que V queda en kV e I en kA.",
            [
                _bloque_kv("Emisión", [
                    ("Vs por fase", f"{r['vs_fase_kv']['mag']:.4f} ∠ {r['vs_fase_kv']['ang_grados']:.3f}° kV"),
                    ("|Vs| línea-línea", f"{r['vs_ll_kv']:.4f} kV  (∠ {r['vs_ang_grados']:.3f}°)"),
                    ("Is", f"{r['is_ka']['mag']:.5f} ∠ {r['is_ka']['ang_grados']:.3f}° kA"),
                    ("Ss = 3·Vs·Is*", f"{r['ss_mva']['re']:.4f} + j{r['ss_mva']['im']:.4f} MVA"),
                ]),
            ],
        ),
        _paso_tema(
            "resultado",
            "Paso 5. Regulación y eficiencia",
            "La regulación compara la tensión de recepción en vacío con la de plena carga: "
            "Vr0 = |Vs| / |A| y Reg = 100·(Vr0 − Vr)/Vr. La eficiencia es η = 100·Pr/Ps.",
            [
                _bloque_kv("Resultados", [
                    ("Pérdidas activas", f"{r['perdidas_mw']:.4f} MW"),
                    ("Vr0 línea-línea", f"{r['vr0_ll_kv']:.4f} kV"),
                    ("Regulación", f"{r['regulacion_pct']:.4f} %"),
                    ("Eficiencia", f"{r['eficiencia_pct']:.4f} %"),
                ]),
            ],
        ),
    ]
    resumen = (
        f"|Vs| = {r['vs_ll_kv']:.3f} kV, |Is| = {r['is_ka']['mag']:.4f} kA, "
        f"regulación {r['regulacion_pct']:.2f} %, eficiencia {r['eficiencia_pct']:.2f} %"
    )
    return {
        "tema": "linea",
        "titulo": f"Línea de transmisión — {etiqueta}",
        "resumen": resumen,
        "pasos": pasos,
    }


@app.post("/api/temas/fallas")
def tema_fallas(p: PeticionFallasTema) -> dict[str, Any]:
    sistema = normalizar_diagrama(p.sistema)
    if not any(b["id"] == p.barra for b in sistema["barras"]):
        raise HTTPException(status_code=422, detail=f"La barra {p.barra} no existe en el sistema.")
    resultado = ejecutar_motor({
        "metodo": "falla",
        "sistema": sistema,
        "opciones": {
            "barra": p.barra,
            "tipo": p.tipo,
            "zf": p.zf,
            "x_gen": p.x_gen,
            "x2_gen": -1.0,
            "x0_gen": p.x0_gen,
            "z0_factor": p.z0_factor,
            "base_kv": p.base_kv,
        },
    })
    r = redondear(resultado)
    nombres = [f"B{b['id']}" for b in sistema["barras"]]
    fb = next(b for b in r["barras"] if b["id"] == p.barra)
    amp = r.get("corriente_base_a") is not None

    def _amp(valor: Any, dec: int = 1) -> str:
        return f"{valor:.{dec}f} A" if valor is not None else "—"

    pasos = [
        _paso_tema(
            "datos",
            "Paso 1. Datos y tensión previa a la falla",
            "Primero se resuelve el flujo de potencia para hallar la tensión interna E de la "
            "barra fallada. Cada generador se representa como una fuente tras X1 = X2 y X0; "
            "las líneas usan Z2 = Z1 y Z0 = k·Z1, sin capacitancia en secuencia cero.",
            [
                _bloque_kv("Falla", [
                    ("Barra", str(p.barra)),
                    ("Tipo", r["nombre_tipo"]),
                    ("Zf", f"{p.zf:g} pu"),
                    ("X1 = X2 generador", f"{p.x_gen:g} pu"),
                    ("X0 generador", f"{p.x0_gen:g} pu"),
                    ("Z0/Z1 líneas", f"{p.z0_factor:g}"),
                    ("Tensión previa E", f"{_ctexto(r['v_prefalla'], 5)} pu"),
                ]),
                _bloque_tabla(
                    "Tensiones previas (flujo de potencia)",
                    ["Barra", "|V| [pu]", "Ángulo [°]"],
                    [[str(b["id"]), f"{b['vm']:.5f}", f"{b['va_grados']:.3f}"] for b in r["prefalla"]],
                ),
            ],
        ),
    ]
    for sec, nombre, zbus_key, ybus_key, zth in (
        (1, "positiva", "zbus1", "ybus1", "z1"),
        (2, "negativa", "zbus2", "ybus2", "z2"),
        (0, "cero", "zbus0", "ybus0", "z0"),
    ):
        explic = {
            1: "Se construye la Ybus con las impedancias serie y la carga capacitiva de las "
               "líneas, más la reactancia X1 de cada generador. Zbus = Ybus⁻¹.",
            2: "Se cambia el signo del desfase de los transformadores y se usa X2 de los "
               "generadores. Las líneas conservan Z2 = Z1.",
            0: "Para las líneas se usa Z0 = k·Z1 y se omite la capacitancia. En los generadores "
               "se usa X0 y el neutro a tierra.",
        }[sec]
        pasos.append(_paso_tema(
            f"sec_{sec}",
            f"Paso {len(pasos) + 1}. Red de secuencia {nombre}",
            explic,
            [
                _bloque_matriz(f"Ybus de secuencia {nombre} [pu]", r[ybus_key], nombres),
                _bloque_matriz(f"Zbus de secuencia {nombre} [pu]", r[zbus_key], nombres),
                _bloque_kv("Impedancia de Thévenin en la barra fallada", [
                    (f"Z{sec if sec != 0 else '0'}_th en B{p.barra}", f"{_ctexto(r[zth], 5)} pu"),
                ]),
            ],
        ))
    pasos.extend([
        _paso_tema(
            "corrientes_secuencia",
            f"Paso {len(pasos) + 1}. Corrientes de secuencia en la falla",
            f"Con E, Z1, Z2, Z0 y Zf se aplican las fórmulas de la falla {r['nombre_tipo']}. "
            + _FORMULAS_FALLA[p.tipo],
            [
                _bloque_kv("Impedancias y corriente de secuencia", [
                    ("E", f"{_ctexto(r['v_prefalla'], 5)} pu"),
                    ("Z1", f"{_ctexto(r['z1'], 5)} pu"),
                    ("Z2", f"{_ctexto(r['z2'], 5)} pu"),
                    ("Z0", f"{_ctexto(r['z0'], 5)} pu"),
                    ("I1", f"{_ctexto(r['i1'], 5)} pu"),
                    ("I2", f"{_ctexto(r['i2'], 5)} pu"),
                    ("I0", f"{_ctexto(r['i0'], 5)} pu"),
                ]),
            ],
        ),
        _paso_tema(
            "corrientes_fase",
            f"Paso {len(pasos) + 1}. Corrientes de fase y nivel de cortocircuito",
            "Se reconstruyen las tres fases con la transformación simétrica: "
            "Ia = I0 + I1 + I2, Ib = I0 + a²·I1 + a·I2, Ic = I0 + a·I1 + a²·I2.",
            [
                _bloque_tabla(
                    "Corrientes en la barra fallada",
                    ["Fase", "Corriente [pu]", "Amperios"],
                    [
                        ["Ia", _ctexto(r["ia"], 5), _amp(r.get("ia_a"))],
                        ["Ib", _ctexto(r["ib"], 5), _amp(r.get("ib_a"))],
                        ["Ic", _ctexto(r["ic"], 5), _amp(r.get("ic_a"))],
                    ],
                ),
                _bloque_kv("Resumen de la falla", [
                    ("|I| máxima", f"{r['corriente_max_pu']:.5f} pu" + (
                        f" = {r['corriente_max_a']:.1f} A" if amp else "")),
                    ("Nivel de cortocircuito", f"{r['scc_mva']:.3f} MVA"),
                    ("Corriente base", f"{r['corriente_base_a']:.2f} A" if amp else "Ingresa una tensión base (kV) para ver amperios."),
                ]),
            ],
        ),
        _paso_tema(
            "tensiones_falla",
            f"Paso {len(pasos) + 1}. Tensiones en la barra fallada",
            "Las tensiones de secuencia en la falla son V1 = E − Z1·I1, V2 = −Z2·I2 y "
            "V0 = −Z0·I0. Luego se transforman a las tres fases.",
            [
                _bloque_tabla(
                    "Tensiones de fase y de secuencia",
                    ["Magnitud", "Valor [pu]"],
                    [
                        ["Va", _ctexto(fb["v_a"], 5)],
                        ["Vb", _ctexto(fb["v_b"], 5)],
                        ["Vc", _ctexto(fb["v_c"], 5)],
                        ["V1", _ctexto(fb["v_1"], 5)],
                        ["V2", _ctexto(fb["v_2"], 5)],
                        ["V0", _ctexto(fb["v_0"], 5)],
                    ],
                ),
            ],
        ),
        _paso_tema(
            "niveles",
            f"Paso {len(pasos) + 1}. Nivel de cortocircuito de todas las barras",
            "Para cada barra se usa el nivel de cortocircuito Scc = Sbase / |Z1_ii|, donde "
            "Z1_ii es la diagonal de la Zbus de secuencia positiva.",
            [
                _bloque_tabla(
                    "Nivel de cortocircuito",
                    ["Barra", "Z1_ii [pu]", "Scc [MVA]"],
                    [
                        [
                            str(b["id"]),
                            _ctexto({
                                "re": r["zbus1"]["re"][k][k],
                                "im": r["zbus1"]["im"][k][k],
                            }, 5),
                            f"{b['scc_mva']:.3f}",
                        ]
                        for k, b in enumerate(r["barras"])
                    ],
                ),
            ],
        ),
    ])
    resumen = (
        f"{r['nombre_tipo']} en la barra {p.barra}: |I|máx = {r['corriente_max_pu']:.4f} pu"
        + (f" ({r['corriente_max_a']:.1f} A)" if amp else "")
        + f", Scc = {r['scc_mva']:.2f} MVA"
    )
    return {
        "tema": "fallas",
        "titulo": "Fallas y redes de secuencia positiva, negativa y cero",
        "resumen": resumen,
        "pasos": pasos,
    }


@app.post("/api/temas/zbus")
def tema_zbus(p: PeticionZbusTema) -> dict[str, Any]:
    if p.modo == "construccion":
        if not p.pasos:
            raise HTTPException(status_code=422, detail="Agrega al menos un paso para construir la Zbus.")
        resultado = ejecutar_motor({
            "metodo": "zbus",
            "opciones": {
                "modo": "construccion",
                "pasos": [
                    {"tipo": s.tipo, "zb_r": s.zb_r, "zb_x": s.zb_x, "i": s.i, "j": s.j}
                    for s in p.pasos
                ],
            },
        })
        r = redondear(resultado)
        pasos = []
        for paso in r["pasos"]:
            n = len(paso["zbus"]["re"])
            nombres = [f"B{k + 1}" for k in range(n)]
            tipo = paso["tipo"]
            zb = _ctexto(paso["zb"], 4)
            if tipo == 1:
                desc = f"Paso {paso['numero']}: nueva barra B{n} conectada a tierra por Z = {zb}."
                expl = (
                    "Se amplía la matriz en una fila y una columna. El nuevo elemento diagonal "
                    "es Z_nn = z_b y los demás elementos nuevos son cero."
                )
            elif tipo == 2:
                desc = f"Paso {paso['numero']}: nueva barra B{n} conectada a la barra {paso['j']} por Z = {zb}."
                expl = (
                    "La fila y la columna nueva copian la fila y la columna j de la Zbus anterior. "
                    "El nuevo elemento diagonal es Z_nn = Z_jj + z_b."
                )
            elif tipo == 3:
                desc = f"Paso {paso['numero']}: rama de la barra {paso['j']} a tierra por Z = {zb}."
                expl = (
                    "Se agrega una rama en paralelo con la red existente: "
                    "Zbus ← Zbus − (col_j · fila_j) / (Z_jj + z_b)."
                )
            else:
                desc = f"Paso {paso['numero']}: rama entre las barras {paso['i']} y {paso['j']} por Z = {zb}."
                expl = (
                    "Se conecta una rama entre dos barras existentes: "
                    "Zbus ← Zbus − ((col_i − col_j)·(fila_i − fila_j)) / (Z_ii + Z_jj − 2·Z_ij + z_b)."
                )
            bloques = [_bloque_matriz(f"Zbus después del paso {paso['numero']}", paso["zbus"], nombres)]
            if paso["numero"] == len(r["pasos"]):
                z = paso["zbus"]
                bloques.append(_bloque_tabla(
                    "Impedancias de conducción (diagonal de Zbus)",
                    ["Barra", "Z_ii [pu]"],
                    [
                        [f"B{k + 1}", _ctexto({"re": z["re"][k][k], "im": z["im"][k][k]}, 5)]
                        for k in range(n)
                    ],
                ))
            pasos.append(_paso_tema(f"zbus_{paso['numero']}", desc, expl, bloques))
        resumen = f"Zbus de {r['n']}×{r['n']} construida en {len(r['pasos'])} pasos."
        return {
            "tema": "zbus",
            "titulo": "Construcción de la matriz Zbus (algoritmo paso a paso)",
            "resumen": resumen,
            "pasos": pasos,
        }

    if p.sistema is None:
        raise HTTPException(status_code=422, detail="Elige un sistema para calcular su Zbus.")
    sistema = normalizar_diagrama(p.sistema)
    resultado = ejecutar_motor({
        "metodo": "zbus",
        "sistema": sistema,
        "opciones": {"modo": "red"},
    })
    r = redondear(resultado)
    nombres = [f"B{i}" for i in r["barras"]]
    z = r["zbus"]
    expl_ybus = (
        "Cada rama aporta su admitancia serie 1/(R + jX) con el modelo π. "
        "La diagonal suma las admitancias conectadas a la barra y los términos fuera "
        "de la diagonal restan la admitancia entre barras."
    )
    if r.get("incluye_generadores"):
        expl_ybus += (
            " Como esta red no tiene admitancias a tierra (líneas sin capacitancia), "
            "se agregó la reactancia de los generadores j0,2 pu en las barras PV y slack "
            "para que Ybus sea invertible."
        )
    pasos = [
        _paso_tema(
            "ybus",
            "Paso 1. Matriz de admitancias Ybus de la red",
            expl_ybus,
            [_bloque_matriz("Ybus = G + jB [pu]", r["ybus"], nombres)],
        ),
        _paso_tema(
            "inversion",
            "Paso 2. Zbus = Ybus⁻¹",
            "La matriz Zbus es la inversa de la matriz de admitancias: Zbus = Ybus⁻¹. "
            "Cada elemento Z_ij representa el efecto de una inyección de corriente en j sobre "
            "la tensión de la barra i.",
            [_bloque_matriz("Zbus = R + jX [pu]", z, nombres)],
        ),
        _paso_tema(
            "thevenin",
            "Paso 3. Impedancias de Thévenin (diagonal de Zbus)",
            "La diagonal Z_ii es la impedancia de Thévenin vista desde la barra i con todas "
            "las fuentes pasivadas. Sirve para calcular fallas y niveles de cortocircuito.",
            [_bloque_tabla(
                "Impedancias de conducción",
                ["Barra", "Z_ii [pu]"],
                [
                    [nombres[k], _ctexto({"re": z["re"][k][k], "im": z["im"][k][k]}, 5)]
                    for k in range(len(nombres))
                ],
            )],
        ),
    ]
    resumen = f"Zbus de {r['n']}×{r['n']} calculada a partir de Ybus de la red."
    return {
        "tema": "zbus",
        "titulo": "Construcción de la matriz Zbus (desde la red)",
        "resumen": resumen,
        "pasos": pasos,
    }


@app.post("/api/temas/por_unidad")
def tema_por_unidad(p: PeticionPorUnidadTema) -> dict[str, Any]:
    resultado = ejecutar_motor({
        "metodo": "por_unidad",
        "opciones": {
            "s_base": p.s_base,
            "v_base1": p.v_base1,
            "v_base2": p.v_base2,
            "s_nom": p.s_nom,
            "v_nom1": p.v_nom1,
            "v_nom2": p.v_nom2,
            "z_pct": p.z_pct,
            "tap_pct": p.tap_pct,
            "v1_pu": p.v1_pu,
            "p_mw": p.p_mw,
            "q_mvar": p.q_mvar,
        },
    })
    r = redondear(resultado)
    con = {b["id"]: b for b in r["tensiones_con_tap"]}
    sin = {b["id"]: b for b in r["tensiones_sin_tap"]}
    pasos = [
        _paso_tema(
            "bases",
            "Paso 1. Bases del sistema",
            "Se eligen una potencia base S_base y una tensión base en cada lado del transformador. "
            "Con ellas se calculan la impedancia base Z_base = V_base²/S_base y la corriente base "
            "I_base = S_base·1000/(√3·V_base).",
            [
                _bloque_kv("Bases", [
                    ("S_base", f"{p.s_base:g} MVA"),
                    ("V_base lado 1", f"{p.v_base1:g} kV"),
                    ("V_base lado 2", f"{p.v_base2:g} kV"),
                ]),
                _bloque_kv("Valores base", [
                    ("Z_base lado 1", f"{r['z_base1_ohm']:.4f} Ω"),
                    ("Z_base lado 2", f"{r['z_base2_ohm']:.4f} Ω"),
                    ("I_base lado 1", f"{r['i_base1_a']:.3f} A"),
                    ("I_base lado 2", f"{r['i_base2_a']:.3f} A"),
                ]),
            ],
        ),
        _paso_tema(
            "trafo",
            "Paso 2. Transformador en su propia base",
            "El dato Z% del transformador está en su propia base: S_nom y V_nom. "
            "En esa base, Z_pu_propio = Z%/100.",
            [
                _bloque_kv("Datos del transformador", [
                    ("Potencia nominal", f"{p.s_nom:g} MVA"),
                    ("Tensión nominal lado 1", f"{p.v_nom1:g} kV"),
                    ("Tensión nominal lado 2", f"{p.v_nom2:g} kV"),
                    ("Z%", f"{p.z_pct:g} %"),
                    ("Z_pu en base propia", f"{r['z_pu_propio']:.5f} pu"),
                    ("Relación nominal", f"{r['ratio_nominal']:.4f}"),
                    ("Relación de bases", f"{r['ratio_base']:.4f}"),
                ]),
            ],
        ),
        _paso_tema(
            "cambio_base",
            "Paso 3. Cambio de base del transformador",
            "Se lleva Z_pu a la base del sistema con la ecuación de cambio de base: "
            "Z_pu_nueva = Z_pu_dada · (S_base/S_nom) · (V_nom1/V_base1)².",
            [
                _bloque_kv("Cambio de base", [
                    ("Factor S_base/S_nom", f"{p.s_base / p.s_nom:.5f}"),
                    ("Factor (V_nom1/V_base1)²", f"{(p.v_nom1 / p.v_base1) ** 2:.5f}"),
                    ("Z_pu en base del sistema", f"{r['z_pu_sistema']:.5f} pu"),
                ]),
            ],
        ),
        _paso_tema(
            "tap",
            "Paso 4. Posición del tap en por unidad",
            "El tap cambia la relación real de transformación. La relación con el tap es "
            "(V_nom1·(1 + tap%/100))/V_nom2 y el tap en pu es esa relación dividida entre "
            "la relación de bases V_base1/V_base2.",
            [
                _bloque_kv("Tap", [
                    ("Posición del tap", f"{p.tap_pct:+g} %"),
                    ("Relación con el tap", f"{r['ratio_con_tap']:.4f}"),
                    ("Relación de bases", f"{r['ratio_base']:.4f}"),
                    ("Tap en pu (t)", f"{r['tap_pu']:.5f} pu"),
                ]),
            ],
        ),
        _paso_tema(
            "modelo",
            "Paso 5. Carga y modelo en por unidad",
            "La carga de la barra 2 se pasa a pu dividiendo entre S_base. El transformador se "
            "modela como una rama serie con R = 0, X = Z_pu_sistema y tap t en el lado 1. "
            "La barra 1 es slack con |V1| fija y la barra 2 es PQ.",
            [
                _bloque_kv("Carga en pu", [
                    ("Carga", f"{p.p_mw:g} MW, {p.q_mvar:g} MVAr"),
                    ("P en pu", f"{r['p_pu']:.5f} pu"),
                    ("Q en pu", f"{r['q_pu']:.5f} pu"),
                ]),
                _bloque_tabla(
                    "Datos de la rama 1 → 2",
                    ["R [pu]", "X [pu]", "B [pu]", "Tap [pu]"],
                    [["0", f"{r['z_pu_sistema']:.5f}", "0", f"{r['tap_pu']:.5f}"]],
                ),
            ],
        ),
        _paso_tema(
            "flujo",
            "Paso 6. Flujo de potencia con y sin tap",
            "Se resuelve el sistema de 2 barras con Newton-Raphson. Primero con el tap calculado "
            "y luego con tap = 1 para comparar el efecto de la posición del tap.",
            [
                _bloque_kv("Resultados", [
                    ("V2 con tap", f"{con[2]['vm']:.5f} pu = {r['v2_kv_con_tap']:.4f} kV  (∠ {con[2]['va_grados']:.4f}°)"),
                    ("V2 sin tap", f"{sin[2]['vm']:.5f} pu = {r['v2_kv_sin_tap']:.4f} kV  (∠ {sin[2]['va_grados']:.4f}°)"),
                    ("Potencia S12", f"{r['s12_mva']['re']:.3f} + j{r['s12_mva']['im']:.3f} MVA"),
                    ("Iteraciones", str(r["iteraciones"])),
                ]),
                _bloque_tabla(
                    "Tensiones por barra",
                    ["Barra", "|V| con tap [pu]", "∠ con tap [°]", "|V| sin tap [pu]", "∠ sin tap [°]"],
                    [
                        [str(k), f"{con[k]['vm']:.5f}", f"{con[k]['va_grados']:.4f}",
                         f"{sin[k]['vm']:.5f}", f"{sin[k]['va_grados']:.4f}"]
                        for k in (1, 2)
                    ],
                ),
            ],
        ),
    ]
    resumen = (
        f"V2 = {con[2]['vm']:.4f} pu ({r['v2_kv_con_tap']:.3f} kV) con tap = {r['tap_pu']:.4f} pu; "
        f"sin tap: {sin[2]['vm']:.4f} pu ({r['v2_kv_sin_tap']:.3f} kV)."
    )
    return {
        "tema": "por_unidad",
        "titulo": "Sistema por unidad y transformadores con taps",
        "resumen": resumen,
        "pasos": pasos,
    }


# Sirve la interfaz web ya compilada (web/dist) en el mismo puerto que el API.
# Se monta al final para que las rutas /api/... se atiendan primero.
WEB_DIST = RAIZ / "web" / "dist"
if (WEB_DIST / "index.html").exists():
    app.mount("/", StaticFiles(directory=str(WEB_DIST), html=True), name="web")
