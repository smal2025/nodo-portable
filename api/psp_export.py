"""Genera el XML .psp de PSP-UFU desde un sistema del curso.

Copia la estructura que PSP-UFU guarda (plantilla tomada de las muestras de
``ejecutable/data/samples``). Las impedancias se escriben en p.u. sobre la base
del sistema (UnitID 0), las potencias en MW/Mvar y los taps/desfases como
transformador. Lo usa el editor unifilar web para «Save» / «Save As...».
"""
from __future__ import annotations

import copy
import math
import xml.etree.ElementTree as ET
from functools import lru_cache
from pathlib import Path
from typing import Any

RAIZ = Path(__file__).resolve().parent.parent
MUESTRA = RAIZ / "ejecutable" / "data" / "samples" / "IEEE 14 bus.psp"

# Orden en que PSP-UFU guarda las listas dentro de <Elements>.
_LISTAS = (
    "BusList", "CapacitorList", "IndMotorList", "InductorList", "LineList",
    "LoadList", "SyncGeneratorList", "SyncMotorList", "TransformerList",
    "HarmCurrentList", "EMTElementList", "TextList",
)

_KV_NOMINAL = 138.0


def _leer(ruta: Path) -> ET.Element:
    raw = ruta.read_bytes()
    try:
        texto = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        texto = raw.decode("cp1252")
    if "<!DOCTYPE" in texto.upper() or "<!ENTITY" in texto.upper():
        raise ValueError("La plantilla no puede tener DTD ni entidades XML.")
    return ET.fromstring(texto)


@lru_cache(maxsize=1)
def _plantillas() -> dict[str, Any]:
    raiz = _leer(MUESTRA)
    elementos = raiz.find("Elements")
    if elementos is None:
        raise ValueError("La plantilla de PSP-UFU no tiene <Elements>.")
    return {
        "props": copy.deepcopy(raiz.find("Properties")),
        "bus": copy.deepcopy(elementos.find("BusList/Bus")),
        "linea": copy.deepcopy(elementos.find("LineList/Line")),
        "carga": copy.deepcopy(elementos.find("LoadList/Load")),
        "generador": copy.deepcopy(elementos.find("SyncGeneratorList/SyncGenerator")),
        "transformador": copy.deepcopy(elementos.find("TransformerList/Transfomer")),
        "capacitor": copy.deepcopy(elementos.find("CapacitorList/Capacitor")),
    }


def _texto(nodo: ET.Element, ruta: str, valor: str) -> None:
    hijo = nodo.find(ruta)
    if hijo is None:
        raise ValueError(f"La plantilla no tiene el campo {ruta}.")
    hijo.text = valor


def _num(nodo: ET.Element, ruta: str, valor: float, unidad: int | None = None) -> None:
    hijo = nodo.find(ruta)
    if hijo is None:
        raise ValueError(f"La plantilla no tiene el campo {ruta}.")
    hijo.text = f"{float(valor):.10f}"
    if unidad is not None:
        hijo.set("UnitID", str(unidad))


def _nodos(cad: ET.Element, puntos: list[tuple[float, float]], padres: list[int]) -> None:
    lista = cad.find("NodeList")
    plista = cad.find("ParentIDList")
    if lista is None or plista is None:
        raise ValueError("La plantilla no tiene NodeList/ParentIDList.")
    lista.clear()
    for k, (x, y) in enumerate(puntos):
        nodo = ET.SubElement(lista, "Node", {"ID": str(k)})
        ET.SubElement(nodo, "X").text = f"{x:.10f}"
        ET.SubElement(nodo, "Y").text = f"{y:.10f}"
    plista.clear()
    for k, indice in enumerate(padres):
        ET.SubElement(plista, "ParentID", {"ID": str(k)}).text = str(indice)


def _posiciones(barras: list[dict[str, Any]]) -> dict[int, tuple[float, float]]:
    n = len(barras)
    if n == 1:
        return {int(barras[0]["id"]): (0.0, 0.0)}
    radio = max(230.0, 18.0 * n)
    pos: dict[int, tuple[float, float]] = {}
    for i, b in enumerate(barras):
        angulo = math.radians(90.0 - 360.0 * i / n)
        pos[int(b["id"])] = (radio * math.cos(angulo), radio * math.sin(angulo))
    return pos


def _barra(b: dict[str, Any], indice: int, pos: tuple[float, float]) -> ET.Element:
    nodo = copy.deepcopy(_plantillas()["bus"])
    nodo.set("ID", str(indice))
    cad = nodo.find("CADProperties")
    _num(cad, "Position/X", pos[0])
    _num(cad, "Position/Y", pos[1])
    _num(cad, "Size/Width", 160.0)
    _num(cad, "Size/Height", 5.0)
    _num(cad, "Angle", 180.0)
    e = nodo.find("ElectricalProperties")
    bid = int(b["id"])
    _texto(e, "Name", str(b.get("nombre") or f"Barra {bid}"))
    _num(e, "NominalVoltage", _KV_NOMINAL, 2)
    controlada = b.get("tipo") in ("slack", "pv")
    _num(e, "IsVoltageControlled", 1 if controlada else 0)
    _num(e, "ControlledVoltage", float(b.get("vm", 1.0)))
    _num(e, "SlackBus", 1 if b.get("tipo") == "slack" else 0)
    return nodo


def _linea(
    ln: dict[str, Any], indice: int, desde_id: int, hacia_id: int,
    origen: tuple[float, float], destino: tuple[float, float],
    desde_idx: int, hasta_idx: int, base: float,
) -> ET.Element:
    nodo = copy.deepcopy(_plantillas()["linea"])
    nodo.set("ID", str(indice))
    x0, y0 = origen
    x1, y1 = destino
    puntos = [
        (x0, y0),
        (x0 + (x1 - x0) / 3.0, y0 + (y1 - y0) / 3.0),
        (x0 + 2.0 * (x1 - x0) / 3.0, y0 + 2.0 * (y1 - y0) / 3.0),
        (x1, y1),
    ]
    _nodos(nodo.find("CADProperties"), puntos, [desde_idx, hasta_idx])
    e = nodo.find("ElectricalProperties")
    _num(e, "IsOnline", 1)
    _texto(e, "Name", f"Línea {indice + 1} (Barra {desde_id} - Barra {hacia_id})")
    _num(e, "NominalVoltage", _KV_NOMINAL, 2)
    _num(e, "NominalPower", base, 10)
    _num(e, "Resistance", float(ln.get("r", 0.0)), 0)
    _num(e, "IndReactance", float(ln.get("x", 0.0)), 0)
    _num(e, "CapSusceptance", float(ln.get("b", 0.0)), 0)
    _num(e, "LineSize", 100.0)
    _num(e, "UseLinePower", 0)
    return nodo


def _transformador(
    ln: dict[str, Any], indice: int, desde_id: int, hacia_id: int,
    origen: tuple[float, float], destino: tuple[float, float],
    desde_idx: int, hasta_idx: int, base: float,
) -> ET.Element:
    nodo = copy.deepcopy(_plantillas()["transformador"])
    nodo.set("ID", str(indice))
    cad = nodo.find("CADProperties")
    _num(cad, "Position/X", (origen[0] + destino[0]) / 2.0)
    _num(cad, "Position/Y", (origen[1] + destino[1]) / 2.0)
    _num(cad, "Size/Width", 70.0)
    _num(cad, "Size/Height", 40.0)
    _num(cad, "Angle", 270.0)
    _nodos(cad, [origen, destino], [desde_idx, hasta_idx])
    e = nodo.find("ElectricalProperties")
    _num(e, "IsOnline", 1)
    _texto(e, "Name", f"Transformador {indice + 1} (Barra {desde_id} - Barra {hacia_id})")
    _num(e, "PrimaryNominalVoltage", _KV_NOMINAL, 2)
    _num(e, "SecondaryNominalVoltage", _KV_NOMINAL, 2)
    _num(e, "NominalPower", base, 10)
    _num(e, "Resistance", float(ln.get("r", 0.0)), 0)
    _num(e, "IndReactance", float(ln.get("x", 0.0)), 0)
    _num(e, "Connection", 0)
    _num(e, "TurnsRatio", float(ln.get("tap", 1.0)))
    # El motor del curso usa a = tap * e^(+j·shift); PSP-UFU usa e^(-j·PhaseShift).
    _num(e, "PhaseShift", -float(ln.get("shift", 0.0)))
    _num(e, "UseTransfomerPower", 0)
    return nodo


def _carga(
    indice: int, indice_barra: int, pos: tuple[float, float], nombre: str,
    activa_mw: float, reactiva_mvar: float, tipo: int,
) -> ET.Element:
    nodo = copy.deepcopy(_plantillas()["carga"])
    nodo.set("ID", str(indice))
    x, y = pos
    cad = nodo.find("CADProperties")
    _num(cad, "Position/X", x + 70.0)
    _num(cad, "Position/Y", y - 70.0)
    _num(cad, "Size/Width", 20.0)
    _num(cad, "Size/Height", 20.0)
    _num(cad, "Angle", 270.0)
    _num(cad, "NodePosition/X", x + 35.0)
    _num(cad, "NodePosition/Y", y)
    _num(cad, "ParentID", indice_barra)
    e = nodo.find("ElectricalProperties")
    _num(e, "IsOnline", 1)
    _texto(e, "Name", nombre)
    _num(e, "ActivePower", activa_mw, 7)
    _num(e, "ReactivePower", reactiva_mvar, 13)
    _num(e, "LoadType", tipo)
    return nodo


def _capacitor(
    indice: int, indice_barra: int, pos: tuple[float, float], nombre: str,
    reactiva_mvar: float,
) -> ET.Element:
    nodo = copy.deepcopy(_plantillas()["capacitor"])
    nodo.set("ID", str(indice))
    x, y = pos
    cad = nodo.find("CADProperties")
    _num(cad, "Position/X", x + 55.0)
    _num(cad, "Position/Y", y + 65.0)
    _num(cad, "Size/Width", 40.0)
    _num(cad, "Size/Height", 30.0)
    _num(cad, "Angle", 270.0)
    _num(cad, "NodePosition/X", x + 55.0)
    _num(cad, "NodePosition/Y", y)
    _num(cad, "ParentID", indice_barra)
    e = nodo.find("ElectricalProperties")
    _num(e, "IsOnline", 1)
    _texto(e, "Name", nombre)
    _num(e, "ReactivePower", reactiva_mvar, 13)
    return nodo


def _generador(
    b: dict[str, Any], indice: int, indice_barra: int, pos: tuple[float, float], base: float,
) -> ET.Element:
    nodo = copy.deepcopy(_plantillas()["generador"])
    nodo.set("ID", str(indice))
    x, y = pos
    cad = nodo.find("CADProperties")
    _num(cad, "Position/X", x - 55.0)
    _num(cad, "Position/Y", y - 75.0)
    _num(cad, "Size/Width", 50.0)
    _num(cad, "Size/Height", 50.0)
    _num(cad, "Angle", 90.0)
    _num(cad, "NodePosition/X", x - 35.0)
    _num(cad, "NodePosition/Y", y)
    _num(cad, "ParentID", indice_barra)
    e = nodo.find("ElectricalProperties")
    bid = int(b["id"])
    _num(e, "IsOnline", 1)
    _texto(e, "Name", f"Generador {indice + 1} (Barra {bid})")
    _num(e, "NominalPower", base, 10)
    _num(e, "NominalVoltage", _KV_NOMINAL, 2)
    _num(e, "ActivePower", float(b.get("pg", 0.0)) * base, 7)
    _num(e, "ReactivePower", float(b.get("qg", 0.0)) * base, 13)
    qmin = b.get("qmin")
    qmax = b.get("qmax")
    _num(e, "HaveMaxReactive", 1 if qmax is not None else 0)
    _num(e, "MaxReactive", float(qmax) * base if qmax is not None else 0.0, 13)
    _num(e, "HaveMinReactive", 1 if qmin is not None else 0)
    _num(e, "MinReactive", float(qmin) * base if qmin is not None else 0.0, 13)
    _num(e, "UseMachineBase", 0)
    return nodo


def psp_xml(sistema: dict[str, Any], nombre: str = "proyecto") -> bytes:
    """Devuelve el XML .psp (bytes UTF-8) del sistema indicado."""
    barras = sistema.get("barras") or []
    lineas = sistema.get("lineas") or []
    if not barras:
        raise ValueError("El ejercicio no tiene barras para dibujar en PSP-UFU.")
    base = float(sistema.get("base_mva") or 100.0)
    pos = _posiciones(barras)
    idx = {int(b["id"]): i for i, b in enumerate(barras)}

    plantillas = _plantillas()
    raiz = ET.Element("Project")
    ET.SubElement(raiz, "Name").text = str(nombre or sistema.get("nombre") or "Proyecto")
    props = copy.deepcopy(plantillas["props"])
    _num(props, "SimulationProperties/General/BasePower", base, 10)
    slack = next((b for b in barras if b.get("tipo") == "slack"), barras[0])
    _num(props, "SimulationProperties/PowerFlow/SlackAngle", float(slack.get("va", 0.0)))
    raiz.append(props)

    elementos = ET.SubElement(raiz, "Elements")
    listas = {nombre_lista: ET.SubElement(elementos, nombre_lista) for nombre_lista in _LISTAS}

    for i, b in enumerate(barras):
        listas["BusList"].append(_barra(b, i, pos[int(b["id"])]))

    n_carga = 0
    n_gen = 0
    for i, b in enumerate(barras):
        bid = int(b["id"])
        punto = pos[bid]
        pd = float(b.get("pd", 0.0))
        qd = float(b.get("qd", 0.0))
        gs = float(b.get("gs", 0.0))
        bs = float(b.get("bs", 0.0))
        if abs(pd) > 1e-12 or abs(qd) > 1e-12:
            listas["LoadList"].append(_carga(
                n_carga, i, punto, f"Carga {n_carga + 1} (Barra {bid})",
                pd * base, qd * base, 0,
            ))
            n_carga += 1
        if abs(gs) > 1e-12 or abs(bs) > 1e-12:
            # Carga de impedancia constante: PSP la lee como gs y bs de la barra.
            listas["LoadList"].append(_carga(
                n_carga, i, punto, f"Shunt {n_carga + 1} (Barra {bid})",
                gs * base, -bs * base, 1,
            ))
            n_carga += 1
        if b.get("tipo") in ("slack", "pv"):
            listas["SyncGeneratorList"].append(_generador(b, n_gen, i, punto, base))
            n_gen += 1

    n_linea = 0
    n_trafo = 0
    n_cap = 0
    for ln in lineas:
        desde = int(ln["desde"])
        hacia = int(ln["hacia"])
        if desde not in idx or hacia not in idx:
            raise ValueError(f"La rama {desde} → {hacia} une barras que no existen.")
        tap = float(ln.get("tap", 1.0))
        shift = float(ln.get("shift", 0.0))
        b = float(ln.get("b", 0.0))
        es_trafo = abs(tap - 1.0) > 1e-12 or abs(shift) > 1e-12
        if es_trafo:
            listas["TransformerList"].append(_transformador(
                ln, n_trafo, desde, hacia, pos[desde], pos[hacia],
                idx[desde], idx[hacia], base,
            ))
            n_trafo += 1
            if abs(b) > 1e-12:
                # PSP no admite capacitancia en transformadores: se reparte como
                # capacitor en cada extremo (modelo pi, b/2 en cada barra).
                for extremo, i_barra in ((desde, idx[desde]), (hacia, idx[hacia])):
                    listas["CapacitorList"].append(_capacitor(
                        n_cap, i_barra, pos[extremo],
                        f"Capacitor {n_cap + 1} (Barra {extremo})",
                        (b / 2.0) * base,
                    ))
                    n_cap += 1
        else:
            listas["LineList"].append(_linea(
                ln, n_linea, desde, hacia, pos[desde], pos[hacia],
                idx[desde], idx[hacia], base,
            ))
            n_linea += 1

    ET.indent(raiz, space="\t")
    return b'<?xml version="1.0" encoding="utf-8"?>\n' + ET.tostring(raiz, encoding="utf-8")
