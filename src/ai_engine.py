import json
import os
import re
import time
from typing import Any, Dict, List, Literal, Optional
from google import genai
from google.genai import types
from pydantic import BaseModel, Field
from src.config import GEMINI_MODEL


class PreguntaTestSchema(BaseModel):
    enunciado: str = Field(..., min_length=5)
    opcion_a: str = Field(..., min_length=1)
    opcion_b: str = Field(..., min_length=1)
    opcion_c: str = Field(..., min_length=1)
    opcion_d: str = Field(..., min_length=1)
    respuesta_correcta: Literal["A", "B", "C", "D"]
    explicacion: str = Field(..., min_length=10)


class PreguntaImportadaSchema(PreguntaTestSchema):
    numero_tema: int = Field(default=1, ge=1)
    baja_confianza: bool = Field(default=False)


def _obtener_api_key() -> str:
    """Obtiene la API key de Gemini desde entorno o st.secrets."""
    api_key = (os.getenv("GEMINI_API_KEY") or "").strip()
    if not api_key:
        try:
            import streamlit as st
            api_key = str(st.secrets.get("GEMINI_API_KEY", "")).strip()
        except Exception:
            api_key = ""
    if not api_key:
        raise RuntimeError(
            "No se encontró GEMINI_API_KEY en las variables de entorno ni en Streamlit Secrets."
        )
    return api_key


def _limpiar_json(raw_text: str) -> str:
    """Limpia posibles bloques markdown ```json ... ``` o texto extra alrededor del JSON."""
    texto = (raw_text or "").strip()
    if not texto:
        return "[]"
    texto = re.sub(r"^```(?:json)?\s*", "", texto, flags=re.IGNORECASE)
    texto = re.sub(r"\s*```$", "", texto).strip()

    if not (texto.startswith("[") or texto.startswith("{")):
        inicio_arr = texto.find("[")
        inicio_obj = texto.find("{")
        candidatos = [i for i in (inicio_arr, inicio_obj) if i != -1]
        if candidatos:
            inicio = min(candidatos)
            fin = max(texto.rfind("]"), texto.rfind("}"))
            if fin > inicio:
                texto = texto[inicio : fin + 1].strip()
    return texto


def _extraer_items_json(raw_text: str) -> List[Dict[str, Any]]:
    """Parsea la respuesta de Gemini (JSON array, objeto contenedor o parsed SDK)."""
    limpio = _limpiar_json(raw_text)
    cargado = json.loads(limpio)
    if isinstance(cargado, list):
        return [x for x in cargado if isinstance(x, dict)]
    if isinstance(cargado, dict):
        for clave in ("preguntas", "items", "data", "resultados"):
            val = cargado.get(clave)
            if isinstance(val, list):
                return [x for x in val if isinstance(x, dict)]
        return [cargado]
    raise ValueError("La respuesta JSON no tiene una estructura válida de preguntas.")


def _normalizar_texto_corto(texto: str) -> str:
    """Normaliza espacios en blanco sin romper la estructura de líneas de explicación."""
    limpio = (texto or "").replace("\r\n", "\n").strip()
    lineas = [re.sub(r"[ \t]+", " ", ln).strip() for ln in limpio.split("\n")]
    return "\n".join(ln for ln in lineas if ln)


def _asegurar_explicacion_estructurada(
    explicacion: str,
    respuesta_correcta: str,
    enunciado: str = "",
) -> str:
    """Garantiza que la explicación tenga los tres bloques útiles para memorizar."""
    base = _normalizar_texto_corto(explicacion)
    letra = (respuesta_correcta or "A").strip().upper()
    if letra not in {"A", "B", "C", "D"}:
        letra = "A"

    if not base:
        base = f"La opción {letra} responde de forma exacta al contenido del temario."

    tiene_correcta = "por qué es correcta" in base.lower() or "por que es correcta" in base.lower()
    tiene_demas = (
        "por qué fallan las demás" in base.lower()
        or "por que fallan las demas" in base.lower()
        or "descartan" in base.lower()
    )
    tiene_clave = "clave de memoria" in base.lower() or "regla" in base.lower()

    if tiene_correcta and tiene_demas and tiene_clave:
        return base

    partes: List[str] = []
    if not tiene_correcta:
        partes.append(f"Por qué es correcta: La clave {letra} es la que se ajusta al criterio o norma del temario ({base}).")
    else:
        partes.append(base)

    if not tiene_demas:
        partes.append(
            "Por qué fallan las demás: Las alternativas restantes alteran plazos, órganos competentes, condiciones o excepciones recogidas en el texto."
        )

    if not tiene_clave:
        foco = (enunciado or "el concepto clave").strip().rstrip("?.!")[:90]
        partes.append(f"Clave de memoria: Revisa el matiz exacto de '{foco}' y contrasta letra de la norma frente a excepciones.")

    return "\n".join(partes)


def _normalizar_pregunta_dict(
    item: Dict[str, Any],
    fallback_tema_num: Optional[int] = None,
) -> Optional[Dict[str, Any]]:
    """Valida con Pydantic y normaliza un diccionario de pregunta tipo test."""
    if not isinstance(item, dict):
        return None

    respuesta = str(item.get("respuesta_correcta", "")).strip().upper()
    mapa_resp = {"1": "A", "A)": "A", "2": "B", "B)": "B", "3": "C", "C)": "C", "4": "D", "D)": "D"}
    respuesta = mapa_resp.get(respuesta, respuesta)

    explicacion_base = _asegurar_explicacion_estructurada(
        explicacion=str(item.get("explicacion", "")),
        respuesta_correcta=respuesta if respuesta in {"A", "B", "C", "D"} else "A",
        enunciado=str(item.get("enunciado", "")),
    )

    try:
        if fallback_tema_num is not None:
            raw_num = item.get("numero_tema", fallback_tema_num)
            try:
                num_tema = int(raw_num)
            except (TypeError, ValueError):
                num_tema = int(fallback_tema_num)
            modelo = PreguntaImportadaSchema(
                enunciado=_normalizar_texto_corto(str(item.get("enunciado", ""))),
                opcion_a=_normalizar_texto_corto(str(item.get("opcion_a", ""))),
                opcion_b=_normalizar_texto_corto(str(item.get("opcion_b", ""))),
                opcion_c=_normalizar_texto_corto(str(item.get("opcion_c", ""))),
                opcion_d=_normalizar_texto_corto(str(item.get("opcion_d", ""))),
                respuesta_correcta=respuesta,
                explicacion=explicacion_base,
                numero_tema=max(1, num_tema),
                baja_confianza=bool(item.get("baja_confianza", False)),
            )
            return modelo.model_dump()

        modelo_simple = PreguntaTestSchema(
            enunciado=_normalizar_texto_corto(str(item.get("enunciado", ""))),
            opcion_a=_normalizar_texto_corto(str(item.get("opcion_a", ""))),
            opcion_b=_normalizar_texto_corto(str(item.get("opcion_b", ""))),
            opcion_c=_normalizar_texto_corto(str(item.get("opcion_c", ""))),
            opcion_d=_normalizar_texto_corto(str(item.get("opcion_d", ""))),
            respuesta_correcta=respuesta,
            explicacion=explicacion_base,
        )
        salida = modelo_simple.model_dump()
        salida["baja_confianza"] = False
        return salida
    except Exception:
        return None


def _es_pregunta_valida_y_equilibrada(pregunta: Dict[str, Any]) -> bool:
    """Descarta preguntas con opciones duplicadas o descompensadas de forma extrema."""
    opciones = [
        str(pregunta.get("opcion_a", "")).strip(),
        str(pregunta.get("opcion_b", "")).strip(),
        str(pregunta.get("opcion_c", "")).strip(),
        str(pregunta.get("opcion_d", "")).strip(),
    ]
    if any(not op for op in opciones):
        return False
    norm_ops = [re.sub(r"\s+", " ", op.lower()).rstrip(".") for op in opciones]
    if len(set(norm_ops)) < 4:
        return False
    longitudes = [len(op) for op in opciones]
    min_l = max(1, min(longitudes))
    max_l = max(longitudes)
    if max_l > min_l * 4.5 and max_l > 160:
        return False
    return True


def _llamar_gemini_estructurado(
    prompt: str,
    sistema: str,
    response_schema: Any,
    temperatura: float = 0.35,
) -> str:
    """Llama a Gemini aplicando response_schema con reintentos suaves."""
    api_key = _obtener_api_key()
    client = genai.Client(api_key=api_key)
    modelos_candidatos = [GEMINI_MODEL, "gemini-2.5-flash", "gemini-2.0-flash"]
    vistos = set()
    modelos = []
    for m in modelos_candidatos:
        m_limpio = (m or "").strip()
        if m_limpio and m_limpio not in vistos:
            vistos.add(m_limpio)
            modelos.append(m_limpio)

    ultimo_error: Optional[Exception] = None
    for modelo in modelos:
        for intento in range(2):
            try:
                config = types.GenerateContentConfig(
                    system_instruction=sistema,
                    temperature=temperatura,
                    response_mime_type="application/json",
                    response_schema=response_schema,
                )
                response = client.models.generate_content(
                    model=modelo,
                    contents=prompt,
                    config=config,
                )
                if getattr(response, "parsed", None) is not None:
                    parsed_obj = response.parsed
                    if isinstance(parsed_obj, list):
                        return json.dumps(
                            [
                                p.model_dump() if hasattr(p, "model_dump") else p
                                for p in parsed_obj
                            ],
                            ensure_ascii=False,
                        )
                    if hasattr(parsed_obj, "model_dump"):
                        return json.dumps(parsed_obj.model_dump(), ensure_ascii=False)

                texto = (getattr(response, "text", None) or "").strip()
                if texto:
                    return texto
            except Exception as exc:
                ultimo_error = exc
                msg = str(exc).lower()
                if ("429" in msg or "quota" in msg or "resource_exhausted" in msg or "503" in msg) and intento == 0:
                    time.sleep(1.5)
                    continue
                break

    raise RuntimeError(f"No se pudo obtener respuesta estructurada de Gemini: {ultimo_error}")


def _partir_documentos_tema(texto_completo: str) -> List[tuple[str, str]]:
    """Separa bloques marcadores '=== ARCHIVO: nombre ===' si existen."""
    texto = (texto_completo or "").strip()
    if not texto:
        return []
    patron = re.compile(r"^===\s*ARCHIVO:\s*(.+?)\s*===\s*$", re.MULTILINE)
    matches = list(patron.finditer(texto))
    if not matches:
        return [("temario", texto)]

    secciones: List[tuple[str, str]] = []
    for idx, m in enumerate(matches):
        nombre = m.group(1).strip() or f"doc_{idx + 1}"
        inicio = m.end()
        fin = matches[idx + 1].start() if idx + 1 < len(matches) else len(texto)
        cuerpo = texto[inicio:fin].strip()
        if cuerpo:
            secciones.append((nombre, cuerpo))
    return secciones or [("temario", texto)]


def _seleccionar_ventana_texto(
    texto_completo: str,
    preguntas_existentes: Optional[List[str]] = None,
) -> str:
    """Rota ventanas de texto equilibrando todos los archivos vinculados al tema."""
    secciones = _partir_documentos_tema(texto_completo)
    if not secciones:
        return ""

    num_prev = len(preguntas_existentes or [])
    max_total = 36000
    cupo_por_doc = max(3500, max_total // len(secciones))
    fragmentos: List[str] = []

    for idx_doc, (nombre, cuerpo) in enumerate(secciones):
        if len(cuerpo) <= cupo_por_doc:
            fragmentos.append(f"[{nombre}]\n{cuerpo}")
        else:
            paso = max(1, len(cuerpo) - cupo_por_doc)
            offset = ((num_prev + idx_doc * 2) * 3900) % max(1, paso)
            tramo = cuerpo[offset : offset + cupo_por_doc]
            fragmentos.append(f"[{nombre} · tramo]\n{tramo}")

    resultado = "\n\n---\n\n".join(fragmentos)
    return resultado[: max_total + 1500]


def generar_preguntas_test(
    texto_tema: str,
    num_preguntas: int = 10,
    preguntas_existentes: Optional[List[str]] = None,
) -> List[Dict[str, Any]]:
    """Genera preguntas tipo test realistas al estilo de oposiciones oficiales de Trabajo Social."""
    cantidad = max(1, min(int(num_preguntas), 30))
    contexto = _seleccionar_ventana_texto(texto_tema, preguntas_existentes)
    if not contexto:
        raise ValueError("El tema no contiene texto suficiente para generar preguntas.")

    previas = preguntas_existentes or []
    bloque_evitar = ""
    if previas:
        muestra_previas = "\n".join(f"- {e[:160]}" for e in previas[-35:])
        bloque_evitar = (
            "\nNO repitas ni parafrasees de forma casi idéntica estos enunciados ya generados:\n"
            f"{muestra_previas}\n"
        )

    sistema = (
        "Eres un preparador experto de oposiciones oficiales de Trabajo Social en España "
        "(administración local, autonómica, sanitaria y servicios sociales). "
        "Redacta preguntas tipo test de dificultad realista de tribunal, precisas, técnicas y fieles al temario, "
        "con cuatro opciones (A, B, C, D) y una única respuesta correcta. "
        "Combina preguntas normativas y procedimentales (plazos exactos, cómputo, órganos competentes, "
        "excepciones con 'NO' o 'EXCEPTO') con metodología e intervención profesional del Trabajo Social "
        "(valoración, diagnóstico social, plan de intervención, coordinación, derivación, informes y ética profesional) "
        "y breves supuestos prácticos situados en el contexto del documento. "
        "Mantén las cuatro opciones equilibradas en extensión y estilo, sin pistas obvias ni 'todas son correctas' salvo que proceda."
    )

    prompt = (
        f"Genera exactamente {cantidad} preguntas tipo test al estilo de exámenes oficiales de Trabajo Social "
        "basadas exclusivamente en el siguiente temario:\n\n"
        f"--- TEMARIO ---\n{contexto}\n--- FIN TEMARIO ---\n"
        f"{bloque_evitar}\n"
        "Criterios de calidad para cada pregunta:\n"
        "- Alterna entre: (1) norma, plazos, órganos o excepciones; (2) metodología/intervención de Trabajo Social; "
        "y (3) microcasos prácticos breves de aplicación profesional o normativa.\n"
        "- Haz que las opciones A, B, C y D sean creíbles y similares en longitud y tono; construye los distractores "
        "modificando plazos, órganos, requisitos, fases de intervención o introduciendo excepciones.\n"
        "- Rellena 'explicacion' en 3 líneas con este formato exacto:\n"
        "Por qué es correcta: <motivo y referencia del texto o criterio técnico>.\n"
        "Por qué fallan las demás: <qué error concreto cometen o alteran las otras tres opciones>.\n"
        "Clave de memoria: <regla breve o contraste rápido para fijar en examen>"
    )

    raw = _llamar_gemini_estructurado(
        prompt=prompt,
        sistema=sistema,
        response_schema=list[PreguntaTestSchema],
        temperatura=0.42,
    )
    items = _extraer_items_json(raw)

    preguntas_validas: List[Dict[str, Any]] = []
    for item in items:
        normalizada = _normalizar_pregunta_dict(item)
        if normalizada and _es_pregunta_valida_y_equilibrada(normalizada):
            preguntas_validas.append(normalizada)

    if not preguntas_validas:
        raise ValueError("No se pudieron validar preguntas generadas por la IA.")

    return preguntas_validas[:cantidad]


def refinar_pregunta_con_ia(
    pregunta: Dict[str, Any],
    contexto_tema: str = "",
    enfoque: str = "Pulir estilo examen oficial y opciones",
) -> Dict[str, Any]:
    """Reescribe o afina una pregunta y su explicación estructurada usando Gemini."""
    base_enun = str(pregunta.get("enunciado", "")).strip()
    if not base_enun:
        raise ValueError("La pregunta no tiene enunciado para refinar.")

    extracto = _seleccionar_ventana_texto(contexto_tema) if contexto_tema else ""
    bloque_contexto = (
        f"\nContexto del tema de referencia:\n{extracto[:12000]}\n"
        if extracto
        else ""
    )

    sistema = (
        "Eres un preparador experto de oposiciones de Trabajo Social en España. "
        "Mejora preguntas tipo test y sus explicaciones manteniendo fidelidad absoluta a la norma o criterio "
        "y asegurando cuatro opciones (A, B, C, D) equilibradas, claras y sin pistas obvias."
    )

    prompt = (
        f"Objetivo de mejora: {enfoque}\n"
        f"{bloque_contexto}\n"
        "Pregunta actual:\n"
        f"- Enunciado: {base_enun}\n"
        f"- Opción A: {pregunta.get('opcion_a', '')}\n"
        f"- Opción B: {pregunta.get('opcion_b', '')}\n"
        f"- Opción C: {pregunta.get('opcion_c', '')}\n"
        f"- Opción D: {pregunta.get('opcion_d', '')}\n"
        f"- Respuesta correcta: {pregunta.get('respuesta_correcta', 'A')}\n"
        f"- Explicación actual: {pregunta.get('explicacion', '')}\n\n"
        "Devuelve un JSON con un único objeto que tenga:\n"
        '- "enunciado": string\n'
        '- "opcion_a": string\n'
        '- "opcion_b": string\n'
        '- "opcion_c": string\n'
        '- "opcion_d": string\n'
        '- "respuesta_correcta": "A", "B", "C" o "D"\n'
        '- "explicacion": string en 3 líneas con este formato:\n'
        '  "Por qué es correcta: <motivo y referencia>.\\n'
        '  Por qué fallan las demás: <error concreto de cada opción descartada>.\\n'
        '  Clave de memoria: <regla breve para fijar en examen>"'
    )

    raw = _llamar_gemini_estructurado(
        prompt=prompt,
        sistema=sistema,
        response_schema=PreguntaTestSchema,
        temperatura=0.3,
    )
    items = _extraer_items_json(raw)
    if not items:
        raise RuntimeError("No se obtuvo una pregunta refinada válida.")

    normalizada = _normalizar_pregunta_dict(items[0])
    if not normalizada:
        raise RuntimeError("La pregunta refinada no superó la validación.")
    return normalizada


def importar_y_resolver_examen_pdf(
    texto_examen: str,
    temas_disponibles: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Extrae preguntas de un examen en texto, las resuelve con response_schema Pydantic y asigna tema."""
    texto = (texto_examen or "").strip()
    if not texto:
        raise ValueError("El archivo de examen no contiene texto extraíble.")

    resumen_temas = "\n".join(
        f"- Tema {t.get('numero_tema')}: {t.get('titulo')} ({t.get('bloque')})"
        for t in temas_disponibles
    ) or "- Tema 1: General"

    contexto_temas = []
    for t in temas_disponibles[:8]:
        snippet = (t.get("texto_completo") or "").strip()[:3500]
        if snippet:
            contexto_temas.append(
                f"[Tema {t.get('numero_tema')} · {t.get('titulo')}]\n{snippet}"
            )
    bloque_apoyo = "\n\n".join(contexto_temas)

    sistema = (
        "Eres un especialista en oposiciones de Trabajo Social y normativa pública española. "
        "Extrae las preguntas tipo test del examen aportado, determina la opción correcta (A, B, C o D) "
        "y asocia cada pregunta al número de tema más adecuado del temario disponible."
    )

    prompt = (
        f"Temario disponible:\n{resumen_temas}\n\n"
        f"Extractos de apoyo del temario:\n{bloque_apoyo[:14000]}\n\n"
        f"Examen a procesar:\n{texto[:34000]}\n\n"
        "Asigna 'numero_tema' al tema más adecuado, marca 'baja_confianza' si la clave es dudosa "
        "y redacta 'explicacion' en 3 líneas:\n"
        "Por qué es correcta: <justificación>.\n"
        "Por qué fallan las demás: <motivo por el que se descartan las otras>.\n"
        "Clave de memoria: <regla breve para recordar>"
    )

    raw = _llamar_gemini_estructurado(
        prompt=prompt,
        sistema=sistema,
        response_schema=list[PreguntaImportadaSchema],
        temperatura=0.25,
    )
    items = _extraer_items_json(raw)

    tema_default = int(temas_disponibles[0]["numero_tema"]) if temas_disponibles else 1
    resueltas: List[Dict[str, Any]] = []
    for item in items:
        norm = _normalizar_pregunta_dict(item, fallback_tema_num=tema_default)
        if norm:
            resueltas.append(norm)

    return resueltas