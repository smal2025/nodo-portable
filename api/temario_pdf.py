"""PDF A4 con las respuestas paso a paso de Prácticas guiadas.

Sigue la metodología del documento del curso: cada paso muestra qué se busca,
la fórmula, la sustitución, el resultado con unidad y la comprobación.
El PDF se arma con reportlab y no vuelve a ejecutar el motor eléctrico.
"""
from __future__ import annotations

import re
from io import BytesIO
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas
from reportlab.platypus import (
    BaseDocTemplate,
    Frame,
    KeepTogether,
    PageTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)

INK = colors.HexColor("#172C40")
ACCENT = colors.HexColor("#076457")
GREY = colors.HexColor("#4A6072")
LIGHT = colors.HexColor("#EDF4F4")
SOFT = colors.HexColor("#F5F9F9")

MARGEN_X = 38
ANCHO = A4[0] - 2 * MARGEN_X

_FUENTES: dict[str, str] = {}


def _registrar_fuentes() -> tuple[str, str]:
    """Usa Segoe UI o DejaVu si están instaladas; si no, Helvetica."""
    if _FUENTES:
        return _FUENTES["normal"], _FUENTES["negrita"]
    candidatos = [
        (Path("C:/Windows/Fonts/segoeui.ttf"), Path("C:/Windows/Fonts/segoeuib.ttf")),
        (
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
        ),
    ]
    for normal, negrita in candidatos:
        if normal.exists() and negrita.exists():
            try:
                pdfmetrics.registerFont(TTFont("Nodo", str(normal)))
                pdfmetrics.registerFont(TTFont("NodoBold", str(negrita)))
                _FUENTES.update(normal="Nodo", negrita="NodoBold")
                return "Nodo", "NodoBold"
            except Exception:
                continue
    _FUENTES.update(normal="Helvetica", negrita="Helvetica-Bold")
    return "Helvetica", "Helvetica-Bold"


_RAROS = {
    "∠": " @ ",
    "✓": "OK",
    "⁻": "-",
    "₀": "0",
    "₁": "1",
    "₂": "2",
    "₃": "3",
    "⁰": "0",
    "¹": "1",
    "ᵀ": "T",
    "⊙": "*",
}
_HELVETICA = {
    "→": "->",
    "≈": "~",
    "≤": "<=",
    "≥": ">=",
    "−": "-",
    "Ω": " ohm",
    "√": "sqrt",
    "Δ": "Delta",
    "θ": "theta",
    "α": "alpha",
    "γ": "gamma",
    "µ": "u",
    "·": ".",
}


def _t(valor: Any, helvetica: bool = False) -> str:
    """Prepara un texto para Paragraph: escapa XML y reemplaza glifos raros."""
    texto = str(valor if valor is not None else "")
    for malo, bueno in _RAROS.items():
        texto = texto.replace(malo, bueno)
    if helvetica:
        for malo, bueno in _HELVETICA.items():
            texto = texto.replace(malo, bueno)
    texto = re.sub(r"\s+", " ", texto)
    return escape(texto)


class _CanvasNumerado(canvas.Canvas):
    """Dibuja «Página k de N» al final, cuando ya se sabe el total."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        canvas.Canvas.__init__(self, *args, **kwargs)
        self._estados: list[dict[str, Any]] = []

    def showPage(self) -> None:  # noqa: N802 (API de reportlab)
        self._estados.append(dict(self.__dict__))
        self._startPage()

    def save(self) -> None:
        total = len(self._estados)
        for estado in self._estados:
            self.__dict__.update(estado)
            self._pie(total)
            canvas.Canvas.showPage(self)
        canvas.Canvas.save(self)

    def _pie(self, total: int) -> None:
        normal, negrita = _registrar_fuentes()
        pagina = self.getPageNumber()
        self.setStrokeColor(colors.HexColor("#D7E2E4"))
        self.setLineWidth(0.6)
        self.line(MARGEN_X, 38, A4[0] - MARGEN_X, 38)
        self.setFont(normal, 8)
        self.setFillColor(GREY)
        self.drawString(
            MARGEN_X,
            27,
            "Prácticas guiadas  /  respuestas paso a paso  /  magnitudes en p.u. salvo que se indique unidad",
        )
        self.setFont(negrita, 8)
        self.setFillColor(ACCENT)
        self.drawRightString(A4[0] - MARGEN_X, 27, f"Página {pagina} de {total}")


def _encabezado(c: Any, doc: Any) -> None:
    normal, negrita = _registrar_fuentes()
    c.saveState()
    c.setFillColor(ACCENT)
    c.setFont(negrita, 8)
    c.drawString(MARGEN_X, A4[1] - 34, "SISTEMAS DE POTENCIA  /  PRÁCTICAS GUIADAS")
    c.setFillColor(GREY)
    c.drawRightString(A4[0] - MARGEN_X, A4[1] - 34, "DESARROLLO PASO A PASO")
    c.setStrokeColor(ACCENT)
    c.setLineWidth(1)
    c.line(MARGEN_X, A4[1] - 42, A4[0] - MARGEN_X, A4[1] - 42)
    c.restoreState()


def _estilos(normal: str, negrita: str) -> dict[str, ParagraphStyle]:
    base = dict(fontName=normal, textColor=INK)
    return {
        "titulo": ParagraphStyle("titulo", fontName=negrita, fontSize=18, leading=22, textColor=INK, spaceAfter=4),
        "bajada": ParagraphStyle("bajada", fontSize=9.4, leading=13.2, textColor=GREY, spaceAfter=2, **{k: v for k, v in base.items() if k != "textColor"}),
        "seccion": ParagraphStyle("seccion", fontName=negrita, fontSize=11.5, leading=15, textColor=ACCENT, spaceBefore=10, spaceAfter=3),
        "sobretitulo": ParagraphStyle("sobretitulo", fontName=negrita, fontSize=7.8, leading=10, textColor=ACCENT, spaceBefore=12, spaceAfter=1),
        "ejercicio": ParagraphStyle("ejercicio", fontName=negrita, fontSize=11.6, leading=14.6, textColor=INK, spaceAfter=2),
        "fuente": ParagraphStyle("fuente", fontName=normal, fontSize=8.3, leading=11, textColor=GREY, spaceAfter=3),
        "cuerpo": ParagraphStyle("cuerpo", fontName=normal, fontSize=9.2, leading=12.8, textColor=INK, spaceAfter=3),
        "paso": ParagraphStyle("paso", fontName=normal, fontSize=9.1, leading=12.7, textColor=INK, spaceAfter=3),
        "formula": ParagraphStyle("formula", fontName=normal, fontSize=8.9, leading=12.3, textColor=INK),
        "nota": ParagraphStyle("nota", fontName=normal, fontSize=8.6, leading=12, textColor=GREY, spaceBefore=6),
        "lista": ParagraphStyle("lista", fontName=normal, fontSize=9, leading=12.4, textColor=INK, leftIndent=14, firstLineIndent=-14, spaceAfter=1.5),
    }


def _caja(texto: str, estilo: ParagraphStyle, fondo: Any, borde: Any) -> Table:
    tabla = Table([[Paragraph(texto, estilo)]], colWidths=[ANCHO])
    tabla.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), fondo),
                ("LINEBEFORE", (0, 0), (0, -1), 2.2, borde),
                ("LEFTPADDING", (0, 0), (-1, -1), 9),
                ("RIGHTPADDING", (0, 0), (-1, -1), 9),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]
        )
    )
    return tabla


def _flujo_ejercicio(
    numero: int,
    ej: dict[str, Any],
    est: dict[str, ParagraphStyle],
    helv: bool,
) -> list[Any]:
    flujo: list[Any] = []
    cabecera: list[Any] = [
        Paragraph(f"EJERCICIO {numero}", est["sobretitulo"]),
        Paragraph(_t(ej.get("titulo", ""), helv), est["ejercicio"]),
    ]
    if ej.get("fuente"):
        cabecera.append(Paragraph(_t(ej["fuente"], helv), est["fuente"]))
    if ej.get("enunciado"):
        cabecera.append(Paragraph(f"<b>Enunciado.</b> {_t(ej['enunciado'], helv)}", est["cuerpo"]))
    flujo.append(KeepTogether(cabecera))

    pasos = ej.get("pasos") or []
    if pasos:
        flujo.append(Paragraph("Desarrollo paso a paso", est["seccion"]))
    for k, paso in enumerate(pasos, 1):
        if isinstance(paso, str):
            paso = {"busca": paso}
        bloque: list[Any] = []
        busca = _t(paso.get("busca", ""), helv)
        bloque.append(
            Paragraph(f'<font color="#076457"><b>{k}.</b></font> <b>{busca}</b>', est["paso"])
        )
        formula = _t(paso.get("formula", ""), helv)
        if formula:
            bloque.append(_caja(f'<font color="#076457"><b>Fórmula</b></font>&nbsp;&nbsp;{formula}', est["formula"], SOFT, ACCENT))
            bloque.append(Spacer(1, 3))
        lineas = []
        for etiqueta, clave in (
            ("Sustitución", "sustitucion"),
            ("Resultado", "resultado"),
            ("Comprobación", "comprobacion"),
        ):
            valor = _t(paso.get(clave, ""), helv)
            if valor:
                lineas.append(f'<font color="#076457"><b>{etiqueta}</b></font>&nbsp;&nbsp;{valor}')
        if lineas:
            bloque.append(Paragraph("<br/>".join(lineas) + "<br/>", est["paso"]))
        flujo.append(KeepTogether(bloque))

    if ej.get("resultado"):
        flujo.append(Spacer(1, 4))
        flujo.append(
            _caja(
                f'<font color="#076457"><b>Respuesta.</b></font>&nbsp;&nbsp;{_t(ej["resultado"], helv)}',
                est["cuerpo"],
                LIGHT,
                ACCENT,
            )
        )
    flujo.append(Spacer(1, 8))
    return flujo


def generar_pdf_temario(doc: dict[str, Any]) -> bytes:
    """Arma el PDF A4 a partir del capítulo, su método y sus ejercicios resueltos."""
    normal, negrita = _registrar_fuentes()
    helv = normal == "Helvetica"
    est = _estilos(normal, negrita)

    salida = BytesIO()
    marco = Frame(MARGEN_X, 48, ANCHO, A4[1] - 48 - 64, id="marco", leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)
    plantilla = BaseDocTemplate(
        salida,
        pagesize=A4,
        leftMargin=MARGEN_X,
        rightMargin=MARGEN_X,
        topMargin=64,
        bottomMargin=48,
        title=str(doc.get("titulo_documento") or "Prácticas guiadas - respuestas"),
        author="Nodo",
    )
    plantilla.addPageTemplates([PageTemplate(id="pagina", frames=[marco], onPage=_encabezado)])

    flujo: list[Any] = []
    capitulo = str(doc.get("capitulo") or "Prácticas guiadas")
    flujo.append(Paragraph(_t(capitulo, helv), est["titulo"]))
    flujo.append(
        Paragraph(
            "Respuestas paso a paso. Cada paso sigue el mismo orden: qué se busca, la fórmula, "
            "la sustitución con los datos, el resultado con su unidad y la comprobación.",
            est["bajada"],
        )
    )
    libros = [str(x) for x in (doc.get("libros") or []) if str(x).strip()]
    if libros:
        flujo.append(Paragraph(f"<b>Libros de referencia.</b> {_t(' · '.join(libros), helv)}", est["nota"]))
    metodo = [str(x) for x in (doc.get("metodo") or []) if str(x).strip()]
    if metodo:
        flujo.append(Paragraph("Método general del capítulo", est["seccion"]))
        for i, linea in enumerate(metodo, 1):
            flujo.append(Paragraph(f'<font color="#076457"><b>{i}.</b></font> {_t(linea, helv)}', est["lista"]))

    ejercicios = doc.get("ejercicios") or []
    for numero, ej in enumerate(ejercicios, 1):
        if isinstance(ej, dict):
            flujo.extend(_flujo_ejercicio(numero, ej, est, helv))

    flujo.append(
        Paragraph(
            "Los valores se redondean solo al imprimir. Las capturas y los cálculos usan doble precisión; "
            "las unidades de corriente son A cuando se indica la tensión base.",
            est["nota"],
        )
    )

    plantilla.build(flujo, canvasmaker=_CanvasNumerado)
    return salida.getvalue()
