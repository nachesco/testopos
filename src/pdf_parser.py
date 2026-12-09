import re
from io import BytesIO
from pathlib import Path
from typing import Any, Union
import fitz  # PyMuPDF
from docx import Document


def extraer_texto_pdf(fuente: Union[str, bytes, BytesIO]) -> str:
    """Extrae el texto de un PDF desde ruta, bytes o archivo subido en Streamlit."""
    if isinstance(fuente, str):
        doc = fitz.open(fuente)
    elif isinstance(fuente, bytes):
        doc = fitz.open(stream=fuente, filetype="pdf")
    elif isinstance(fuente, BytesIO):
        doc = fitz.open(stream=fuente.getvalue(), filetype="pdf")
    else:
        raise ValueError("Formato de fuente PDF no soportado.")

    paginas_texto = []
    with doc:
        for pagina in doc:
            texto = pagina.get_text("text")
            if texto:
                paginas_texto.append(texto)

    return limpiar_texto_extraido("\n\n".join(paginas_texto))


def extraer_texto_docx(fuente: Union[str, bytes, BytesIO]) -> str:
    """Extrae párrafos y contenido de tablas de un archivo Word (.docx)."""
    if isinstance(fuente, BytesIO):
        fuente.seek(0)
        doc = Document(fuente)
    elif isinstance(fuente, bytes):
        doc = Document(BytesIO(fuente))
    else:
        doc = Document(fuente)

    partes = []
    for p in doc.paragraphs:
        if p.text.strip():
            partes.append(p.text.strip())

    for tabla in doc.tables:
        for fila in tabla.rows:
            celdas = [c.text.strip() for c in fila.cells if c.text.strip()]
            if celdas:
                partes.append(" | ".join(celdas))

    return limpiar_texto_extraido("\n\n".join(partes))


def extraer_texto_documento(archivo_subido: Any) -> str:
    """Detecta el formato por extensión (.pdf o .docx) y extrae el texto limpio."""
    nombre = getattr(archivo_subido, "name", "") or str(archivo_subido)
    ext = Path(nombre).suffix.lower()

    if ext == ".pdf":
        return extraer_texto_pdf(archivo_subido)
    if ext == ".docx":
        return extraer_texto_docx(archivo_subido)

    raise ValueError(f"Formato no soportado ({ext}). Usa archivos .pdf o .docx.")


def limpiar_texto_extraido(texto: str) -> str:
    """Limpia espacios redundantes y saltos de línea excesivos manteniendo párrafos."""
    texto = texto.replace("\r\n", "\n").replace("\r", "\n")
    texto = re.sub(r"[ \t]+", " ", texto)
    lineas = [linea.strip() for linea in texto.split("\n")]
    texto = "\n".join(lineas)
    texto = re.sub(r"\n{3,}", "\n\n", texto)
    return texto.strip()