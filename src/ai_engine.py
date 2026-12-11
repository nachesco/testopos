import json
import random
import re
import time
from typing import Any, Dict, List, Optional
from google import genai
from google.genai import types
from google.genai.errors import APIError
from src.config import GEMINI_API_KEY, GEMINI_MODEL


ENFOQUES_OPOSICION = [
    "plazos, fechas, cómputos y duraciones exactas",
    "excepciones, salvedades, límites y cláusulas restrictivas ('excepto', 'salvo', 'únicamente', 'no')",
    "órganos competentes, funciones, procedimientos y fases administrativas",
    "supuestos prácticos y aplicación de conceptos a situaciones concretas del temario",
    "requisitos, condiciones, definiciones, clasificaciones y diferencias entre figuras similares",
]


def _limpiar_json(texto: str) -> str:
    limpio = (texto or "").strip()
    limpio = re.sub(r"^```(?:json)?\s*", "", limpio, flags=re.IGNORECASE)
    limpio = re.sub(r"\s*```$", "", limpio)
    return limpio.strip()


def _normalizar_clave(texto: str) -> str:
    limpio = (texto or "").strip().lower()
    limpio = re.sub(r"[^\w\sáéíóúüñ]", " ", limpio, flags=re.UNICODE)
    return re.sub(r"\s+", " ", limpio).strip()


def _tokens_clave(texto: str) -> set:
    stop = {
        "el", "la", "los", "las", "un", "una", "unos", "unas", "de", "del",
        "al", "a", "en", "por", "para", "con", "sin", "sobre", "entre",
        "y", "o", "u", "que", "cual", "cuales", "segun", "según", "es", "son",
        "ser", "estar", "haber", "como", "mas", "más", "pero", "si", "no",
    }
    return {t for t in _normalizar_clave(texto).split() if len(t) > 2 and t not in stop}


def _es_parecido(enun_a: str, enun_b: str, umbral: float = 0.78) -> bool:
    na = _normalizar_clave(enun_a)
    nb = _normalizar_clave(enun_b)
    if not na or not nb:
        return False
    if na == nb:
        return True
    ta = _tokens_clave(na)
    tb = _tokens_clave(nb)
    if not ta or not tb:
        return False
    inter = len(ta & tb)
    union = len(ta | tb)
    jaccard = inter / union if union else 0.0
    min_len = min(len(ta), len(tb))
    overlap = inter / min_len if min_len else 0.0
    return jaccard >= umbral or (min_len >= 5 and overlap >= 0.88)


def _separar_documentos_tema(texto_tema: str) -> List[tuple]:
    """Separa el texto del tema por marcadores '=== ARCHIVO: ... ===' si existen."""
    limpio = (texto_tema or "").strip()
    if not limpio:
        return []

    patron = re.compile(r"^=== ARCHIVO:\s*(.+?)\s*===$", re.MULTILINE)
    matches = list(patron.finditer(limpio))
    if not matches:
        return [("temario", limpio)]

    documentos: List[tuple] = []
    for idx, m in enumerate(matches):
        nombre = m.group(1).strip() or f"documento_{idx + 1}"
        inicio_cuerpo = m.end()
        fin_cuerpo = matches[idx + 1].start() if idx + 1 < len(matches) else len(limpio)
        cuerpo = limpio[inicio_cuerpo:fin_cuerpo].strip()
        if cuerpo:
            documentos.append((nombre, cuerpo))

    return documentos if documentos else [("temario", limpio)]


def _muestrear_documento_rotatorio(
    nombre: str,
    contenido: str,
    presupuesto_chars: int,
    semilla_offset: int = 0,
) -> str:
    """Extrae un fragmento de un documento evitando quedarse solo en el principio si es largo."""
    cuerpo = (contenido or "").strip()
    if presupuesto_chars <= 0 or not cuerpo:
        return ""

    encabezado = f"=== ARCHIVO: {nombre} ===\n"
    disp = max(500, presupuesto_chars - len(encabezado))

    if len(cuerpo) <= disp:
        return f"{encabezado}{cuerpo}"

    intro_len = min(int(disp * 0.15), 4000)
    cuerpo_rot = cuerpo[intro_len:]
    ventana_len = max(500, disp - intro_len)

    if len(cuerpo_rot) <= ventana_len:
        return f"{encabezado}{cuerpo[:disp]}"

    num_tramos = max(1, (len(cuerpo_rot) + ventana_len - 1) // ventana_len)
    idx_tramo = abs(int(semilla_offset)) % num_tramos
    inicio = idx_tramo * ventana_len
    if inicio + ventana_len > len(cuerpo_rot):
        inicio = max(0, len(cuerpo_rot) - ventana_len)

    trozo = cuerpo_rot[inicio : inicio + ventana_len]
    prefijo_intro = (
        (cuerpo[:intro_len] + "\n\n[... SALTO AL TRAMO SELECCIONADO ...]\n\n")
        if intro_len > 0
        else ""
    )
    return f"{encabezado}{prefijo_intro}{trozo}"


def _seleccionar_fragmento_temario(
    texto_tema: str,
    max_chars: int = 45000,
    semilla_offset: int = 0,
) -> str:
    """Reparte el presupuesto de texto entre todos los documentos del tema y rota secciones."""
    limpio = (texto_tema or "").strip()
    if len(limpio) <= max_chars:
        return limpio

    docs = _separar_documentos_tema(limpio)
    if len(docs) <= 1:
        _, unico = docs[0] if docs else ("temario", limpio)
        return _muestrear_documento_rotatorio(
            "temario",
            unico,
            presupuesto_chars=max_chars,
            semilla_offset=semilla_offset,
        )

    n_docs = len(docs)
    base_cupo = max_chars // n_docs
    resto_cupo = max_chars % n_docs
    rotacion_docs = abs(int(semilla_offset)) % n_docs
    fragmentos: List[str] = []

    for i, (nombre, contenido) in enumerate(docs):
        extra = 1 if ((i + rotacion_docs) % n_docs) < resto_cupo else 0
        cupo_doc = base_cupo + extra
        frag = _muestrear_documento_rotatorio(
            nombre=nombre,
            contenido=contenido,
            presupuesto_chars=cupo_doc,
            semilla_offset=semilla_offset + i,
        )
        if frag:
            fragmentos.append(frag)

    return "\n\n".join(fragmentos)


def _llamar_gemini(
    client: genai.Client,
    contents: str,
    config: types.GenerateContentConfig,
    intentos: int = 3,
):
    ultimo_error = None
    for intento in range(intentos):
        try:
            return client.models.generate_content(
                model=GEMINI_MODEL,
                contents=contents,
                config=config,
            )
        except APIError as exc:
            ultimo_error = exc
            codigo = getattr(exc, "code", None) or getattr(exc, "status_code", None)
            if codigo in (429, 503) and intento < intentos - 1:
                time.sleep(2 ** intento)
                continue
            raise
    raise ultimo_error


def _validar_preguntas(
    preguntas: List[Dict[str, Any]],
    enunciados_a_evitar: Optional[List[str]] = None,
) -> List[Dict[str, str]]:
    """Filtra preguntas incompletas, ambiguas, con clave inválida o repetidas/similares."""
    validadas: List[Dict[str, str]] = []
    vistas_enun: List[str] = []
    evitar = [str(e).strip() for e in (enunciados_a_evitar or []) if str(e).strip()]

    for item in preguntas:
        if not isinstance(item, dict):
            continue

        enunciado = str(item.get("enunciado", "")).strip()
        op_a = str(item.get("opcion_a", "")).strip()
        op_b = str(item.get("opcion_b", "")).strip()
        op_c = str(item.get("opcion_c", "")).strip()
        op_d = str(item.get("opcion_d", "")).strip()
        correcta = str(item.get("respuesta_correcta", "")).strip().upper()
        explicacion = str(item.get("explicacion", "")).strip()

        if correcta not in {"A", "B", "C", "D"}:
            continue
        if not enunciado or not all([op_a, op_b, op_c, op_d]) or not explicacion:
            continue

        opciones_norm = [
            _normalizar_clave(x) for x in [op_a, op_b, op_c, op_d]
        ]
        if len(set(opciones_norm)) < 4:
            continue

        if any(
            frase in explicacion.lower()
            for frase in [
                "ninguna opción es correcta",
                "todas las opciones son correctas",
                "no queda claro en el texto",
            ]
        ):
            continue

        if any(_es_parecido(enunciado, prev) for prev in vistas_enun):
            continue

        if any(_es_parecido(enunciado, evit) for evit in evitar):
            continue

        vistas_enun.append(enunciado)
        validadas.append(
            {
                "enunciado": enunciado,
                "opcion_a": op_a,
                "opcion_b": op_b,
                "opcion_c": op_c,
                "opcion_d": op_d,
                "respuesta_correcta": correcta,
                "explicacion": explicacion,
            }
        )

    return validadas


def generar_preguntas_test(
    texto_tema: str,
    num_preguntas: int = 10,
    preguntas_existentes: Optional[List[str]] = None,
) -> List[Dict[str, str]]:
    """Genera preguntas tipo test de 4 opciones variadas, fieles al temario y sin repetir previas."""
    if not GEMINI_API_KEY:
        raise ValueError("Falta GEMINI_API_KEY en el entorno o en el archivo .env.")

    client = genai.Client(api_key=GEMINI_API_KEY)
    objetivo = max(1, int(num_preguntas))
    existentes_limpios = [
        str(p).strip() for p in (preguntas_existentes or []) if str(p).strip()
    ]
    margen = 5 if existentes_limpios else 3
    pedir = min(objetivo + margen, 35)

    offset = len(existentes_limpios) + random.randint(0, 7)
    recorte_texto = _seleccionar_fragmento_temario(
        texto_tema or "",
        max_chars=45000,
        semilla_offset=offset,
    )

    enfoque_principal = ENFOQUES_OPOSICION[
        offset % len(ENFOQUES_OPOSICION)
    ]
    enfoque_secundario = ENFOQUES_OPOSICION[
        (offset + 2) % len(ENFOQUES_OPOSICION)
    ]

    bloque_evitar = ""
    if existentes_limpios:
        muestra_evitar = existentes_limpios[:45]
        listado_evitar = "\n".join(f"- {e}" for e in muestra_evitar)
        bloque_evitar = f"""
PREGUNTAS YA EXISTENTES EN EL BANCO (PROHIBIDO REPETIR O PARAFRÁSEAR DE FORMA EQUIVALENTE):
{listado_evitar}
"""

    prompt = f"""
Eres un preparador riguroso de oposiciones. Redacta {pedir} preguntas tipo test de 4 opciones (A, B, C, D) basadas EXCLUSIVAMENTE en el temario proporcionado.

REGLAS ANTI-ERROR Y ESTILO EXAMEN (OBLIGATORIAS):
1. Fidelidad absoluta al texto: usa SOLO información explícita del temario. No inventes plazos, porcentajes, órganos, competencias ni excepciones que no estén respaldados por el texto.
2. Cobertura de todo el contenido y documentos: si el temario contiene varios documentos o apartados, reparte las preguntas entre distintos archivos y secciones (no centres todas las preguntas en el preámbulo, introducción o primeros artículos si hay contenido posterior o más documentos).
3. Enfoque de oposición y variedad: prioriza en esta tanda especialmente "{enfoque_principal}" y "{enfoque_secundario}".
4. No repetir preguntas ya hechas: no formules preguntas que pregunten lo mismo o compartan el mismo planteamiento que las preguntas listadas como ya existentes.
5. Respuesta única indiscutible: comprueba antes de responder que la letra indicada en "respuesta_correcta" corresponde exactamente con la opción verdadera o correcta según el texto.
6. Distractores claros y no ambiguos: haz que las otras 3 opciones sean claramente falsas, inexactas o contradictorias con el texto, evitando que dos opciones parezcan válidas a la vez.
7. Justificación comprobable: en "explicacion", indica el fundamento exacto del texto que respalda la opción correcta y por qué se descartan las demás.
8. Formato estricto: "respuesta_correcta" debe ser únicamente una letra mayúscula: "A", "B", "C" o "D".
{bloque_evitar}
Devuelve ÚNICAMENTE un JSON válido (una lista de objetos) con este formato:
[
  {{
    "enunciado": "...",
    "opcion_a": "...",
    "opcion_b": "...",
    "opcion_c": "...",
    "opcion_d": "...",
    "respuesta_correcta": "A",
    "explicacion": "..."
  }}
]

TEMARIO:
{recorte_texto}
"""

    temperatura = 0.35 if existentes_limpios else 0.25
    config = types.GenerateContentConfig(
        temperature=temperatura,
        response_mime_type="application/json",
    )

    response = _llamar_gemini(client=client, contents=prompt, config=config)
    raw_text = _limpiar_json(response.text or "[]")

    try:
        data = json.loads(raw_text)
    except json.JSONDecodeError:
        data = []

    if not isinstance(data, list):
        data = []

    validadas = _validar_preguntas(data, enunciados_a_evitar=existentes_limpios)
    return validadas[:objetivo]


def _dividir_texto_examen(texto: str, tam_bloque: int = 12000) -> List[str]:
    """Divide el texto de un examen largo en bloques procurando no cortar a mitad de línea."""
    limpio = (texto or "").strip()
    if not limpio:
        return []
    if len(limpio) <= tam_bloque:
        return [limpio]

    bloques: List[str] = []
    inicio = 0
    largo = len(limpio)

    while inicio < largo:
        fin = min(inicio + tam_bloque, largo)
        if fin < largo:
            salto = limpio.rfind("\n", inicio + int(tam_bloque * 0.7), fin)
            if salto != -1:
                fin = salto
        trozo = limpio[inicio:fin].strip()
        if trozo:
            bloques.append(trozo)
        inicio = fin

    return bloques


def _resolver_bloque_examen(
    client: genai.Client,
    bloque_examen: str,
    resumen_temas: str,
    numero_tema_defecto: int,
) -> List[Dict[str, Any]]:
    prompt = f"""
Eres un preparador experto de oposiciones. Recibirás un fragmento de un PDF de examen oficial tipo test SIN plantilla de respuestas, junto con el temario de referencia.

TU TAREA:
1. Extrae las preguntas tipo test respetando al máximo el enunciado y las opciones A, B, C y D originales. No alteres negaciones como "no", "excepto", "salvo" o "únicamente".
2. Determina cuál es la opción correcta ("A", "B", "C" o "D") basándote en el temario de referencia y en la normativa/materia del examen, revisando con cuidado cada opción antes de decidir.
3. Asigna el "numero_tema" del catálogo que mejor encaje con la pregunta.
4. Escribe en "explicacion" por qué es correcta la opción elegida y por qué fallan las demás.
5. Marca "baja_confianza": true si el temario no contiene el dato, si la pregunta está cortada o si hay dudas razonables; de lo contrario, false.

Devuelve ÚNICAMENTE un JSON válido (una lista de objetos) con este formato:
[
  {{
    "numero_tema": 1,
    "enunciado": "...",
    "opcion_a": "...",
    "opcion_b": "...",
    "opcion_c": "...",
    "opcion_d": "...",
    "respuesta_correcta": "B",
    "explicacion": "...",
    "baja_confianza": false
  }}
]

CATÁLOGO Y EXTRACTO DE TEMAS:
{resumen_temas}

FRAGMENTO DEL EXAMEN EN PDF:
{bloque_examen}
"""

    config = types.GenerateContentConfig(
        temperature=0.1,
        response_mime_type="application/json",
    )

    response = _llamar_gemini(client=client, contents=prompt, config=config)
    raw_text = _limpiar_json(response.text or "[]")

    try:
        data = json.loads(raw_text)
    except json.JSONDecodeError:
        data = []

    if not isinstance(data, list):
        return []

    base_validadas = _validar_preguntas(data)
    mapa_orig = {}
    for item in data:
        if isinstance(item, dict) and item.get("enunciado"):
            mapa_orig[_normalizar_clave(str(item["enunciado"]))] = item

    resueltas: List[Dict[str, Any]] = []
    for p in base_validadas:
        orig = mapa_orig.get(_normalizar_clave(p["enunciado"]), {})
        try:
            num_t = int(orig.get("numero_tema", numero_tema_defecto))
        except (TypeError, ValueError):
            num_t = numero_tema_defecto

        resueltas.append(
            {
                **p,
                "numero_tema": num_t,
                "baja_confianza": bool(orig.get("baja_confianza", False)),
            }
        )

    return resueltas


def importar_y_resolver_examen_pdf(
    texto_pdf_examen: str,
    catalogo_temas: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """
    Extrae preguntas literales de un PDF de examen oficial sin plantilla
    (en bloques si es extenso) y resuelve respuesta correcta, tema y explicación.
    """
    if not GEMINI_API_KEY:
        raise ValueError("Falta GEMINI_API_KEY en el entorno o en el archivo .env.")

    client = genai.Client(api_key=GEMINI_API_KEY)
    bloques = _dividir_texto_examen(texto_pdf_examen, tam_bloque=12000)
    if not bloques:
        return []

    resumen_temas = "\n".join(
        f"- Tema {t['numero_tema']} ({t['bloque']} — {t['titulo']}): "
        f"{(t.get('texto_completo') or '')[:3500]}"
        for t in catalogo_temas
    )[:40000]

    numero_tema_defecto = (
        int(catalogo_temas[0]["numero_tema"]) if catalogo_temas else 1
    )

    todas_resueltas: List[Dict[str, Any]] = []
    enunciados_vistos: List[str] = []

    for bloque in bloques:
        parciales = _resolver_bloque_examen(
            client=client,
            bloque_examen=bloque,
            resumen_temas=resumen_temas,
            numero_tema_defecto=numero_tema_defecto,
        )
        for preg in parciales:
            if not any(_es_parecido(preg["enunciado"], prev) for prev in enunciados_vistos):
                enunciados_vistos.append(preg["enunciado"])
                todas_resueltas.append(preg)

    return todas_resueltas