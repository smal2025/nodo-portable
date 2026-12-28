"""Lectura de ejercicios desde una foto con Ollama local (modelo de visión).

Solo usa la biblioteca estándar. La API (main.py) valida la red extraída,
crea el proyecto, lo resuelve con el motor C++ y devuelve la solución.
"""
from __future__ import annotations

import base64
import binascii
import json
import math
import os
import re
import socket
import time
import urllib.error
import urllib.request
from typing import Any

OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
MODELO_VISION = os.environ.get("IA_MODELO_VISION", "qwen2.5vl:3b")
TIMEOUT_VISION = float(os.environ.get("IA_TIMEOUT", "240"))
TIEMPO_TOTAL = float(os.environ.get("IA_TIEMPO_TOTAL", "300"))
MIN_SEGUNDOS_INTENTO = float(os.environ.get("IA_MIN_INTENTO", "25"))
MAX_TOKENS = int(os.environ.get("IA_MAX_TOKENS", "2048"))
MAX_IMAGEN_BYTES = 12 * 1024 * 1024
_PATRON_VISION = re.compile(
    r"(vl|vision|llava|moondream|minicpm-v|gemma3|pixtral|internvl)", re.IGNORECASE
)


class ErrorIA(Exception):
    """Error legible para el usuario al leer la foto o llamar al modelo."""


PROMPT_EXTRACCION = """Eres un ingeniero eléctrico. Lee la imagen de un ejercicio de análisis de sistemas de potencia y extrae los datos de la red eléctrica. Responde SOLO con un objeto JSON válido, sin texto adicional y sin markdown.

Esquema exacto:
{
  "titulo": "nombre corto del ejercicio",
  "enunciado": "transcripción breve de lo que pide el ejercicio",
  "base_mva": 100,
  "barras": [
    {"id": 1, "tipo": "slack", "vm": 1.02, "va": 0.0, "pd": 0.0, "qd": 0.0, "pg": 0.0, "qg": 0.0}
  ],
  "lineas": [
    {"desde": 1, "hacia": 2, "r": 0.04, "x": 0.2, "b": 0.0, "tap": 1.0, "shift": 0.0}
  ]
}

Cómo leer el diagrama unifilar:
- Las BARRAS son los nodos del diagrama (barras horizontales o círculos numerados B1, B2, bus 1, etc.). Cada una genera un objeto en "barras" con su id numérico.
- Las LÍNEAS son cada conexión dibujada entre dos barras. Antes de escribir el JSON recorre el diagrama barra por barra: para cada barra mira TODAS las líneas que salen de ella hacia otras barras. Una línea existe solo si hay un trazo dibujado entre esas dos barras; desde una misma barra pueden salir varias líneas (por ejemplo B1 puede unirse con B2, B3 y B4). No supongas que las barras forman una cadena 1-2-3-4.
- La impedancia escrita junto a cada línea pertenece a esa línea: copia la parte real en "r" y la imaginaria en "x" ("0.10 + j0.40" significa r = 0.10, x = 0.40). No repitas la misma impedancia en varias líneas salvo que el diagrama la muestre repetida.
- Junto a una barra puede aparecer "0.6 + j0.3" o "P = 0.60, Q = 0.30": eso es la CARGA de la barra (pd = 0.6, qd = 0.3). Esos valores NO son la tensión.
- La tensión |V| solo aparece en la barra slack ("1.02∠0°", "|V| = 1.02 pu") y en barras PV ("|V| = 1.04 pu"). Pon ese valor en "vm". En las barras PQ (carga) usa vm = 1.0 (la tensión de una barra PQ es una incógnita).
- En una barra PV, una etiqueta como "Pg = 1.00" o "P = 1.00" es generación: ponla en "pg" (no en "pd").
- "va" es el ángulo en grados: usa el valor dado si aparece (por ejemplo 0° en la slack); si no, 0.

Reglas de los valores:
- "tipo": "slack" para la barra oscilante, de referencia o swing; "pv" para barras de tensión controlada o generación con |V| y P fijados; "pq" para barras de carga.
- Todo va en por unidad (pu) sobre la base "base_mva" (100 MVA si no se indica otra). Convierte MW y MVAr a pu dividiendo entre base_mva. Si dan impedancias en ohmios y tensión en kV, usa Z_base = kV² / MVA.
- "pd" y "qd": carga de la barra en pu (positivos). "pg" y "qg": generación en pu si el enunciado o la etiqueta de la barra la dan; si no, 0.
- "r" y "x": resistencia y reactancia de cada línea en pu. "b": susceptancia total en derivación en pu (0 si no se indica). "tap": 1.0 y "shift": 0.0 si no hay transformador.
- "desde" y "hacia": ids de las dos barras que une la línea.
- No inventes datos que no estén en la imagen. Si algo no se puede leer, usa 0 (o 1.0 en vm y tap).
- Si el ejercicio es de falla o cortocircuito, igual extrae la red (barras y líneas) con sus datos.
- Responde únicamente con el JSON."""


PROMPT_COMPLETAR = """Eres un ingeniero eléctrico. Ya se leyeron estos datos de un diagrama unifilar:
{json_previo}

Problema detectado: {faltantes}

Mira OTRA VEZ la imagen con mucho cuidado y responde SOLO con un objeto JSON válido, sin texto adicional y sin markdown, con el mismo esquema (titulo, enunciado, base_mva, barras, lineas).
- Recorre el diagrama barra por barra y escribe TODAS las líneas dibujadas entre barras, cada una con su r y x en pu.
- Cada barra del diagrama debe tener su objeto en "barras" (slack, pv o pq) con pd, qd, pg y vm según la imagen.
- No dejes ninguna barra sin ninguna línea si en la imagen está conectada.
- Responde únicamente con el JSON."""


def _es_modelo_vision(nombre: str) -> bool:
    return bool(_PATRON_VISION.search(nombre or ""))


def _base_modelo(nombre: str) -> str:
    return (nombre or "").split(":")[0].lower()


def _get_json(url: str, timeout: float = 5.0) -> Any:
    with urllib.request.urlopen(url, timeout=timeout) as respuesta:
        return json.loads(respuesta.read().decode("utf-8", errors="replace"))


def estado_ollama() -> dict[str, Any]:
    """Indica si Ollama responde y si el modelo de visión está instalado."""
    resultado: dict[str, Any] = {
        "ollama": False,
        "modelos": [],
        "modelo": MODELO_VISION,
        "listo": False,
        "url": OLLAMA_URL,
    }
    try:
        datos = _get_json(f"{OLLAMA_URL}/api/tags", timeout=4)
    except Exception:
        return resultado
    nombres = [
        str(m.get("name") or m.get("model") or "")
        for m in datos.get("models", [])
        if isinstance(m, dict)
    ]
    base = _base_modelo(MODELO_VISION)
    vision = [n for n in nombres if _es_modelo_vision(n)]
    if MODELO_VISION not in vision and any(n == MODELO_VISION for n in nombres):
        vision.insert(0, MODELO_VISION)
    resultado.update(
        {
            "ollama": True,
            "modelos": nombres,
            "modelos_vision": vision,
            "listo": any(n == MODELO_VISION or _base_modelo(n) == base for n in nombres),
        }
    )
    return resultado


def _decodificar_imagen(imagen: str) -> str:
    """Valida una data URL o base64 y devuelve la data URL para el modelo."""
    valor = str(imagen or "").strip()
    if not valor:
        raise ErrorIA("Falta la imagen del ejercicio.")
    if valor.startswith("data:"):
        cabecera, _, b64 = valor.partition(",")
        if ";base64" not in cabecera:
            raise ErrorIA("La imagen debe enviarse en base64.")
        mime = cabecera[5:].split(";")[0] or "image/jpeg"
    else:
        b64 = valor
        mime = "image/jpeg"
    try:
        datos = base64.b64decode(b64, validate=False)
    except (binascii.Error, ValueError) as exc:
        raise ErrorIA("La imagen no está bien codificada en base64.") from exc
    if not datos:
        raise ErrorIA("La imagen está vacía o no se pudo leer.")
    if len(datos) > MAX_IMAGEN_BYTES:
        raise ErrorIA("La imagen es demasiado grande (máximo 12 MB). Usa una foto más pequeña.")
    if datos[:8] == b"\x89PNG\r\n\x1a\n":
        mime = "image/png"
    elif datos[:2] == b"\xff\xd8":
        mime = "image/jpeg"
    elif datos[:4] == b"RIFF" and datos[8:12] == b"WEBP":
        mime = "image/webp"
    elif datos[:2] == b"BM":
        mime = "image/bmp"
    elif datos[:2] == b"GIF8":
        mime = "image/gif"
    else:
        raise ErrorIA(
            "El archivo no parece una imagen válida. Sube una foto PNG, JPG o WEBP."
        )
    return f"data:{mime};base64,{base64.b64encode(datos).decode('utf-8')}"


def _llamar_ollama(
    data_url: str,
    modelo: str,
    prompt: str = PROMPT_EXTRACCION,
    timeout: float | None = None,
) -> str:
    # max_tokens evita que el modelo siga escribiendo sin fin y la petición se cuelgue.
    carga = {
        "model": modelo,
        "messages": [
            {
                "role": "system",
                "content": "Eres un ingeniero eléctrico. Respondes únicamente con JSON válido.",
            },
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": prompt},
                    {"type": "image_url", "image_url": {"url": data_url}},
                ],
            },
        ],
        "temperature": 0,
        "max_tokens": MAX_TOKENS,
        "stream": False,
    }
    limite = TIMEOUT_VISION if timeout is None else timeout
    datos = json.dumps(carga, ensure_ascii=False).encode("utf-8")
    solicitud = urllib.request.Request(
        f"{OLLAMA_URL}/v1/chat/completions",
        data=datos,
        headers={"Content-Type": "application/json", "Accept": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(solicitud, timeout=limite) as respuesta:
            cuerpo = respuesta.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        detalle = ""
        try:
            detalle = exc.read().decode("utf-8", errors="replace")[:600]
        except Exception:
            pass
        dmin = detalle.lower()
        if exc.code == 404:
            raise ErrorIA(
                f"Ollama no tiene el modelo «{modelo}». Instálalo con: ollama pull {modelo}"
            ) from exc
        if exc.code == 400 and "image" in dmin:
            raise ErrorIA(
                f"El modelo «{modelo}» no acepta imágenes. Usa un modelo de visión: ollama pull qwen2.5vl:3b"
            ) from exc
        if 500 <= exc.code < 600:
            if "mllama" in dmin or "unknown model architecture" in dmin:
                raise ErrorIA(
                    "Ese modelo de visión no carga en esta versión de Ollama. Usa qwen2.5vl:3b: ollama pull qwen2.5vl:3b"
                ) from exc
            raise ErrorIA(
                f"Ollama falló al procesar la imagen (HTTP {exc.code}). {detalle[:200]}".strip()
            ) from exc
        raise ErrorIA(f"Ollama rechazó la solicitud (HTTP {exc.code}). {detalle[:200]}".strip()) from exc
    except urllib.error.URLError as exc:
        razon = getattr(exc, "reason", "")
        if isinstance(razon, (TimeoutError, socket.timeout)):
            raise ErrorIA(
                f"La IA no respondió a tiempo ({limite:.0f} s). Prueba con una imagen más pequeña o elige otro modelo."
            ) from exc
        raise ErrorIA(
            "No se pudo conectar con Ollama. Inicia Ollama con «ollama serve» y vuelve a intentar."
        ) from exc
    except (TimeoutError, socket.timeout) as exc:
        raise ErrorIA(
            f"La IA no respondió a tiempo ({limite:.0f} s). Prueba con una imagen más pequeña o elige otro modelo."
        ) from exc
    try:
        respuesta_json = json.loads(cuerpo)
    except json.JSONDecodeError as exc:
        raise ErrorIA("Respuesta inválida de Ollama.") from exc
    try:
        contenido = respuesta_json["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise ErrorIA("Ollama no devolvió datos del ejercicio.") from exc
    if isinstance(contenido, list):
        contenido = "".join(
            str(p.get("text") or "") for p in contenido if isinstance(p, dict)
        )
    return str(contenido or "")


def _json_desde_texto(texto: str) -> dict[str, Any]:
    limpio = texto.strip()
    limpio = re.sub(r"^```(?:json)?\s*", "", limpio, flags=re.IGNORECASE)
    limpio = re.sub(r"\s*```$", "", limpio)
    obj: Any = None
    try:
        obj = json.loads(limpio)
    except json.JSONDecodeError:
        inicio, fin = limpio.find("{"), limpio.rfind("}")
        if inicio >= 0 and fin > inicio:
            trozo = limpio[inicio : fin + 1]
            trozo = re.sub(r",\s*([}\]])", r"\1", trozo)
            try:
                obj = json.loads(trozo)
            except json.JSONDecodeError:
                obj = None
    if not isinstance(obj, dict):
        raise ErrorIA(
            "La IA no devolvió un JSON válido. Prueba con una foto más nítida del diagrama y los datos."
        )
    return obj


def _num(valor: Any, defecto: float = 0.0) -> float:
    if isinstance(valor, bool) or valor is None:
        return defecto
    if isinstance(valor, (int, float)):
        numero = float(valor)
        return numero if math.isfinite(numero) else defecto
    texto = str(valor).strip().lower().replace(",", ".")
    texto = texto.replace("pu", "").replace("°", "").replace("º", "").replace("j", "")
    coincidencia = re.search(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:e[-+]?\d+)?", texto)
    if not coincidencia:
        return defecto
    try:
        numero = float(coincidencia.group(0))
    except ValueError:
        return defecto
    return numero if math.isfinite(numero) else defecto


def _id_barra(valor: Any) -> int | None:
    if isinstance(valor, bool) or valor is None:
        return None
    if isinstance(valor, (int, float)):
        return int(round(float(valor)))
    coincidencia = re.search(r"\d+", str(valor))
    return int(coincidencia.group(0)) if coincidencia else None


def _tiene(d: dict[str, Any], *claves: str) -> bool:
    return any(k in d and d[k] not in (None, "") for k in claves)


def _primero(d: dict[str, Any], claves: tuple[str, ...], defecto: float) -> float:
    for k in claves:
        if k in d and d[k] not in (None, ""):
            return _num(d[k], defecto)
    return defecto


_TIPOS_BARRA = {
    "slack": "slack",
    "swing": "slack",
    "oscilante": "slack",
    "referencia": "slack",
    "reference": "slack",
    "ref": "slack",
    "pv": "pv",
    "generacion": "pv",
    "generación": "pv",
    "generador": "pv",
    "gen": "pv",
    "pq": "pq",
    "carga": "pq",
    "load": "pq",
    "motor": "motor",
}


def _barra_cruda(d: dict[str, Any]) -> dict[str, Any] | None:
    bid = _id_barra(d.get("id", d.get("barra", d.get("bus", d.get("numero", d.get("nombre"))))))
    if bid is None:
        return None
    tipo_txt = str(d.get("tipo", d.get("type", d.get("tipo_barra", "pq")))).strip().lower()
    tipo = _TIPOS_BARRA.get(tipo_txt, "pq")
    vm = _primero(d, ("vm", "v", "|v|", "tension", "tensión", "voltaje"), 1.0)
    if abs(vm) < 1e-9:
        vm = 1.0
    va = _primero(d, ("va", "angulo", "ángulo", "ang", "delta", "theta"), 0.0)
    if _tiene(d, "pd", "p_carga", "pcarga", "p_load", "pl"):
        pd = _primero(d, ("pd", "p_carga", "pcarga", "p_load", "pl"), 0.0)
    elif _tiene(d, "p") and tipo == "pq":
        pd = _num(d.get("p"), 0.0)
    else:
        pd = 0.0
    if _tiene(d, "qd", "q_carga", "qcarga", "q_load", "ql"):
        qd = _primero(d, ("qd", "q_carga", "qcarga", "q_load", "ql"), 0.0)
    elif _tiene(d, "q") and tipo == "pq":
        qd = _num(d.get("q"), 0.0)
    else:
        qd = 0.0
    if _tiene(d, "pg", "p_gen", "pgen", "p_generacion"):
        pg = _primero(d, ("pg", "p_gen", "pgen", "p_generacion"), 0.0)
    elif _tiene(d, "p") and tipo in ("pv", "slack"):
        pg = _num(d.get("p"), 0.0)
    else:
        pg = 0.0
    if _tiene(d, "qg", "q_gen", "qgen", "q_generacion"):
        qg = _primero(d, ("qg", "q_gen", "qgen", "q_generacion"), 0.0)
    elif _tiene(d, "q") and tipo in ("pv", "slack"):
        qg = _num(d.get("q"), 0.0)
    else:
        qg = 0.0
    # En una barra PQ la tensión es incógnita: el modelo de visión suele
    # confundirla con la carga, así que se usa el valor inicial clásico 1∠0°.
    if tipo == "pq":
        vm, va = 1.0, 0.0
    # En una barra PV, si el modelo puso la generación en pd, se mueve a pg.
    if tipo == "pv" and pg == 0.0 and pd != 0.0 and qd == 0.0:
        pg, pd = pd, 0.0
    return {
        "id": bid,
        "tipo": tipo,
        "vm": vm,
        "va": va,
        "pd": pd,
        "qd": qd,
        "pg": pg,
        "qg": qg,
    }


def _linea_cruda(d: dict[str, Any]) -> dict[str, Any] | None:
    desde = _id_barra(
        d.get("desde", d.get("de", d.get("from", d.get("origen", d.get("i")))))
    )
    hacia = _id_barra(
        d.get("hacia", d.get("a", d.get("to", d.get("destino", d.get("j")))))
    )
    if desde is None or hacia is None:
        return None
    r = _primero(d, ("r", "resistencia", "r_pu"), 0.0)
    x = _primero(d, ("x", "reactancia", "xl", "x_pu"), 0.0)
    b = _primero(d, ("b", "bsh", "b_shunt", "b_pu", "bc"), 0.0)
    tap = _primero(d, ("tap", "a", "relacion"), 1.0)
    if abs(tap) < 1e-9:
        tap = 1.0
    shift = _primero(d, ("shift", "desfase", "angulo_trafo"), 0.0)
    return {
        "desde": desde,
        "hacia": hacia,
        "r": r,
        "x": x,
        "b": b,
        "tap": tap,
        "shift": shift,
    }


def _interpretar(obj: dict[str, Any]) -> dict[str, Any]:
    """Convierte el JSON del modelo en barras, líneas y datos generales."""
    sis = obj.get("sistema") if isinstance(obj.get("sistema"), dict) else obj

    crudas_barras = sis.get("barras") or sis.get("buses") or []
    if not isinstance(crudas_barras, list):
        crudas_barras = []
    barras: list[dict[str, Any]] = []
    vistas: set[int] = set()
    for item in crudas_barras:
        if isinstance(item, dict):
            barra = _barra_cruda(item)
            if barra and barra["id"] not in vistas:
                vistas.add(barra["id"])
                barras.append(barra)

    crudas_lineas = sis.get("lineas") or sis.get("líneas") or sis.get("ramas") or sis.get("branches") or []
    if not isinstance(crudas_lineas, list):
        crudas_lineas = []
    lineas: list[dict[str, Any]] = []
    for item in crudas_lineas:
        if isinstance(item, dict):
            linea = _linea_cruda(item)
            if linea and linea["desde"] != linea["hacia"]:
                lineas.append(linea)

    base = _num(sis.get("base_mva", sis.get("base", obj.get("base_mva", 100.0))), 100.0)
    if base <= 0:
        base = 100.0
    titulo = str(obj.get("titulo") or sis.get("nombre") or "Ejercicio de foto").strip()
    if not titulo:
        titulo = "Ejercicio de foto"
    enunciado = str(obj.get("enunciado") or obj.get("texto") or "").strip()
    return {
        "barras": barras,
        "lineas": lineas,
        "base": base,
        "titulo": titulo[:70],
        "enunciado": enunciado[:1200],
    }


def _clave_linea(linea: dict[str, Any]) -> tuple[int, int]:
    a, b = int(linea["desde"]), int(linea["hacia"])
    return (a, b) if a < b else (b, a)


def _fusionar(base: dict[str, Any], extra: dict[str, Any]) -> list[str]:
    """Agrega a base las barras y líneas nuevas de extra. Devuelve avisos."""
    avisos: list[str] = []
    ids = {b["id"] for b in base["barras"]}
    for barra in extra["barras"]:
        if barra["id"] not in ids:
            base["barras"].append(barra)
            ids.add(barra["id"])
            avisos.append(f"La IA completó la barra {barra['id']} en una segunda lectura.")
    pares = {_clave_linea(l) for l in base["lineas"]}
    for linea in extra["lineas"]:
        clave = _clave_linea(linea)
        if clave in pares:
            # Si la primera lectura no tenía R ni X, se toma la de la segunda.
            actual = next(l for l in base["lineas"] if _clave_linea(l) == clave)
            if abs(actual["r"]) + abs(actual["x"]) < 1e-12 and (
                abs(linea["r"]) + abs(linea["x"]) >= 1e-12
            ):
                actual.update({k: linea[k] for k in ("r", "x", "b", "tap", "shift")})
            continue
        base["lineas"].append(linea)
        pares.add(clave)
        avisos.append(
            f"La IA añadió la línea {linea['desde']} → {linea['hacia']} en una segunda lectura."
        )
    return avisos


def _componentes(barras: list[dict[str, Any]], lineas: list[dict[str, Any]]) -> int:
    """Cuenta los grupos de barras conectados entre sí."""
    ids = [b["id"] for b in barras]
    padres = {i: i for i in ids}

    def raiz(x: int) -> int:
        while padres[x] != x:
            padres[x] = padres[padres[x]]
            x = padres[x]
        return x

    for l in lineas:
        a, b = int(l["desde"]), int(l["hacia"])
        if a in padres and b in padres:
            padres[raiz(a)] = raiz(b)
    return len({raiz(i) for i in ids})


def _resumen_previo(datos: dict[str, Any]) -> str:
    resumen = {
        "barras": [
            {"id": b["id"], "tipo": b["tipo"], "pd": b["pd"], "qd": b["qd"], "pg": b["pg"]}
            for b in datos["barras"]
        ],
        "lineas": [
            {"desde": l["desde"], "hacia": l["hacia"], "r": l["r"], "x": l["x"]}
            for l in datos["lineas"]
        ],
    }
    return json.dumps(resumen, ensure_ascii=False)


def _faltantes(datos: dict[str, Any]) -> str:
    conectadas: set[int] = set()
    for l in datos["lineas"]:
        conectadas.add(int(l["desde"]))
        conectadas.add(int(l["hacia"]))
    aisladas = [b["id"] for b in datos["barras"] if b["id"] not in conectadas]
    partes: list[str] = []
    if not datos["lineas"]:
        partes.append("no se encontró ninguna línea")
    if aisladas:
        partes.append(
            "estas barras no tienen ninguna línea: " + ", ".join(str(i) for i in aisladas)
        )
    sin_datos = [
        f"{l['desde']}-{l['hacia']}"
        for l in datos["lineas"]
        if abs(l["r"]) + abs(l["x"]) < 1e-12
    ]
    if sin_datos:
        partes.append("estas líneas no tienen R ni X: " + ", ".join(sin_datos))
    return "; ".join(partes) or "revisa que no falte ninguna línea ni dato"


def _extraer_con_modelo(
    data_url: str, modelo: str, prompt: str = PROMPT_EXTRACCION, timeout: float | None = None
) -> dict[str, Any]:
    contenido = _llamar_ollama(data_url, modelo, prompt=prompt, timeout=timeout)
    obj = _json_desde_texto(contenido)
    return _interpretar(obj)


def analizar_imagen(imagen: str, modelo: str | None = None) -> dict[str, Any]:
    """Envía la foto a Ollama y devuelve la red extraída como datos crudos.

    Si el modelo elegido falla o no encuentra la red, prueba con otro modelo de
    visión instalado. Si la red queda incompleta, hace una segunda lectura
    enfocada en las líneas y barras que faltan.
    """
    data_url = _decodificar_imagen(imagen)
    modelo_base = str(modelo or MODELO_VISION).strip() or MODELO_VISION
    inicio = time.time()
    limite_total = inicio + TIEMPO_TOTAL

    def restante() -> float:
        return limite_total - time.time()

    avisos: list[str] = []

    vision = estado_ollama().get("modelos_vision") or []
    candidatos = [modelo_base]
    for nombre in vision:
        if _base_modelo(nombre) != _base_modelo(modelo_base):
            candidatos.append(nombre)
            break

    elegido = modelo_base
    datos: dict[str, Any] | None = None
    errores: list[str] = []
    for i, mod in enumerate(candidatos):
        queda = restante()
        if queda < MIN_SEGUNDOS_INTENTO:
            errores.append(f"se agotó el tiempo total de espera ({TIEMPO_TOTAL:.0f} s)")
            break
        # Si hay otro modelo de reserva, el primero no gasta todo el tiempo.
        if i < len(candidatos) - 1:
            tope = min(TIMEOUT_VISION, max(MIN_SEGUNDOS_INTENTO, TIEMPO_TOTAL * 0.6), queda)
        else:
            tope = min(TIMEOUT_VISION, queda)
        try:
            leido = _extraer_con_modelo(data_url, mod, timeout=tope)
        except ErrorIA as exc:
            errores.append(f"{mod}: {exc}")
            continue
        if not leido["barras"]:
            errores.append(f"{mod}: no encontró barras en la imagen")
            continue
        elegido = mod
        datos = leido
        if i > 0:
            avisos.append(
                f"El modelo {modelo_base} no pudo leer la foto; se usó {mod} en su lugar."
            )
        break
    if datos is None:
        detalle = (errores[-1] if errores else "sin respuesta").rstrip(".")
        raise ErrorIA(
            "La IA no pudo leer la foto. "
            + detalle
            + ". Prueba con una foto más nítida y completa del diagrama o elige otro modelo."
        )

    # Segunda lectura si faltan líneas, hay barras sueltas o líneas sin R ni X.
    conectadas = {int(l["desde"]) for l in datos["lineas"]} | {
        int(l["hacia"]) for l in datos["lineas"]
    }
    hay_aisladas = any(b["id"] not in conectadas for b in datos["barras"])
    hay_sin_datos = any(
        abs(l["r"]) + abs(l["x"]) < 1e-12 for l in datos["lineas"]
    )
    if not datos["lineas"] or hay_aisladas or hay_sin_datos:
        queda = restante()
        if queda < MIN_SEGUNDOS_INTENTO:
            avisos.append(
                f"No se hizo la segunda lectura: se agotó el tiempo total de espera ({TIEMPO_TOTAL:.0f} s). Revisa las líneas que faltan en el editor unifilar."
            )
        else:
            prompt = PROMPT_COMPLETAR.format(
                json_previo=_resumen_previo(datos), faltantes=_faltantes(datos)
            )
            try:
                extra = _extraer_con_modelo(
                    data_url, elegido, prompt=prompt, timeout=min(TIMEOUT_VISION, queda)
                )
                if extra["barras"] or extra["lineas"]:
                    avisos.extend(_fusionar(datos, extra))
            except ErrorIA as exc:
                avisos.append(f"No se pudo hacer la segunda lectura de la foto: {exc}")

    # Barras que aparecen en una línea pero no en la lista de barras.
    ids = {b["id"] for b in datos["barras"]}
    for l in datos["lineas"]:
        for lado in (int(l["desde"]), int(l["hacia"])):
            if lado not in ids:
                datos["barras"].append(
                    {
                        "id": lado,
                        "tipo": "pq",
                        "vm": 1.0,
                        "va": 0.0,
                        "pd": 0.0,
                        "qd": 0.0,
                        "pg": 0.0,
                        "qg": 0.0,
                    }
                )
                ids.add(lado)
                avisos.append(
                    f"La línea {l['desde']} → {l['hacia']} usa la barra {lado}, que no estaba en la lista; se agregó como barra PQ."
                )

    if not datos["lineas"]:
        raise ErrorIA(
            "La IA no encontró líneas en la imagen. Prueba con una foto más nítida del diagrama o elige otro modelo de visión."
        )

    for k, linea in enumerate(datos["lineas"], start=1):
        if abs(linea["r"]) + abs(linea["x"]) < 1e-12:
            linea["x"] = 0.01
            avisos.append(
                f"La rama {k} ({linea['desde']} → {linea['hacia']}) no tenía R ni X legibles; se usó X = 0.01 pu."
            )

    partes = _componentes(datos["barras"], datos["lineas"])
    if partes > 1:
        avisos.append(
            f"La red leída quedó dividida en {partes} partes sin conexión entre ellas. Revisa las líneas que faltan en el editor unifilar."
        )

    sistema = {
        "nombre": datos["titulo"],
        "base_mva": datos["base"],
        "barras": datos["barras"],
        "lineas": datos["lineas"],
    }
    return {
        "titulo": datos["titulo"],
        "enunciado": datos["enunciado"],
        "sistema": sistema,
        "avisos": avisos,
        "modelo": elegido,
        "duracion_s": round(time.time() - inicio, 1),
    }

