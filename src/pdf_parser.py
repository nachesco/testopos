import re
import xml.etree.ElementTree as ET
import zipfile
from io import BytesIO
from pathlib import Path
from typing import Any, Union
from docx import Document
import fitz  # PyMuPDF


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


def extraer_texto_odt(fuente: Union[str, bytes, BytesIO]) -> str:
    """Extrae párrafos, encabezados y filas de tablas de un archivo OpenOffice/LibreOffice (.odt)."""
    if isinstance(fuente, BytesIO):
        fuente.seek(0)
        origen = fuente
    elif isinstance(fuente, bytes):
        origen = BytesIO(fuente)
    else:
        origen = fuente

    with zipfile.ZipFile(origen) as zf:
        xml_content = zf.read("content.xml")

    root = ET.fromstring(xml_content)
    partes = []

    for elem in root.iter():
        tag = elem.tag.split("}")[-1]
        if tag in ("p", "h"):
            texto = "".join(elem.itertext()).strip()
            if texto:
                partes.append(texto)
        elif tag == "table-row":
            celdas = []
            for cell in elem.iter():
                if cell.tag.split("}")[-1] == "table-cell":
                    txt_celda = " ".join("".join(cell.itertext()).split()).strip()
                    if txt_celda:
                        celdas.append(txt_celda)
            if celdas:
                partes.append(" | ".join(celdas))

    return limpiar_texto_extraido("\n\n".join(partes))


def extraer_texto_pptx(fuente: Union[str, bytes, BytesIO]) -> str:
    """Extrae el texto diapositiva a diapositiva de un archivo PowerPoint (.pptx)."""
    if isinstance(fuente, BytesIO):
        fuente.seek(0)
        origen = fuente
    elif isinstance(fuente, bytes):
        origen = BytesIO(fuente)
    else:
        origen = fuente

    diapositivas = []
    with zipfile.ZipFile(origen) as zf:
        slide_names = [
            name
            for name in zf.namelist()
            if re.match(r"^ppt/slides/slide\d+\.xml$", name)
        ]
        slide_names.sort(
            key=lambda n: int(re.search(r"slide(\d+)\.xml$", n).group(1))
        )

        for idx, s_name in enumerate(slide_names, start=1):
            root = ET.fromstring(zf.read(s_name))
            textos_slide = []
            for elem in root.iter():
                if elem.tag.split("}")[-1] == "p":
                    linea = "".join(elem.itertext()).strip()
                    if linea:
                        textos_slide.append(linea)
            if textos_slide:
                diapositivas.append(
                    f"[Diapositiva {idx}]\n" + "\n".join(textos_slide)
                )

    return limpiar_texto_extraido("\n\n".join(diapositivas))


def extraer_texto_documento(archivo_subido: Any) -> str:
    """Detecta el formato por extensión (.pdf, .docx, .odt o .pptx) y extrae el texto limpio."""
    nombre = getattr(archivo_subido, "name", "") or str(archivo_subido)
    ext = Path(nombre).suffix.lower()

    if ext == ".pdf":
        return extraer_texto_pdf(archivo_subido)
    if ext == ".docx":
        return extraer_texto_docx(archivo_subido)
    if ext == ".odt":
        return extraer_texto_odt(archivo_subido)
    if ext == ".pptx":
        return extraer_texto_pptx(archivo_subido)

    raise ValueError(
        f"Formato no soportado ({ext}). Usa archivos .pdf, .docx, .odt o .pptx."
    )


def limpiar_texto_extraido(texto: str) -> str:
    """Limpia espacios redundantes y saltos de línea excesivos manteniendo párrafos."""
    texto = texto.replace("\r\n", "\n").replace("\r", "\n")
    texto = re.sub(r"[ \t]+", " ", texto)
    lineas = [linea.strip() for linea in texto.split("\n")]
    texto = "\n".join(lineas)
    texto = re.sub(r"\n{3,}", "\n\n", texto)
    return texto.strip()