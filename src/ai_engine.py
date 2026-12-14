import json
import os
import re
import time
from typing import Any, Dict, List, Optional
from google import genai
from google.genai import types
from src.config import GEMINI_MODEL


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
    """Limpia posibles bloques markdown ```json ... ``` alrededor del JSON."""
    texto = (raw_text or "").strip()
    if not texto:
        return "[]"
    texto = re.sub(r"^```(?:json)?\s*", "", texto, flags=re.IGNORECASE)
    texto = re.sub(r"\s*```$", "", texto)
    return texto.strip()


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
    """Valida y normaliza un diccionario de pregunta tipo test."""
    if not isinstance(item, dict):
        return None

    enunciado = _normalizar_texto_corto(str(item.get("enunciado", "")))
    op_a = _normalizar_texto_corto(str(item.get("opcion_a", "")))
    op_b = _normalizar_texto_corto(str(item.get("opcion_b", "")))
    op_c = _normalizar_texto_corto(str(item.get("opcion_c", "")))
    op_d = _normalizar_texto_corto(str(item.get("opcion_d", "")))
    respuesta = str(item.get("respuesta_correcta", "")).strip().upper()
    if respuesta in {"1", "A)"}:
        respuesta = "A"
    elif respuesta in {"2", "B)"}:
        respuesta = "B"
    elif respuesta in {"3", "C)"}:
        respuesta = "C"
    elif respuesta in {"4", "D)"}:
        respuesta = "D"

    if not enunciado or not all([op_a, op_b, op_c, op_d]) or respuesta not in {"A", "B", "C", "D"}:
        return None

    explicacion = _asegurar_explicacion_estructurada(
        explicacion=str(item.get("explicacion", "")),
        respuesta_correcta=respuesta,
        enunciado=enunciado,
    )

    resultado: Dict[str, Any] = {
        "enunciado": enunciado,
        "opcion_a": op_a,
        "opcion_b": op_b,
        "opcion_c": op_c,
        "opcion_d": op_d,
        "respuesta_correcta": respuesta,
        "explicacion": explicacion,
        "baja_confianza": bool(item.get("baja_confianza", False)),
    }

    if fallback_tema_num is not None:
        raw_num = item.get("numero_tema", fallback_tema_num)
        try:
            resultado["numero_tema"] = int(raw_num)
        except (TypeError, ValueError):
            resultado["numero_tema"] = int(fallback_tema_num)

    return resultado


def _llamar_gemini(prompt: str, sistema: str, temperatura: float = 0.35) -> str:
    """Llama a Gemini con reintentos suaves ante límites temporales."""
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
                response = client.models.generate_content(
                    model=modelo,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        system_instruction=sistema,
                        temperature=temperatura,
                        response_mime_type="application/json",
                    ),
                )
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

    raise RuntimeError(f"No se pudo obtener respuesta de Gemini: {ultimo_error}")


def _seleccionar_ventana_texto(texto_completo: str, preguntas_existentes: Optional[List[str]] = None) -> str:
    """Selecciona un tramo amplio y variado del temario para rotar el foco entre rondas."""
    texto = (texto_completo or "").strip()
    max_chars = 36000
    if len(texto) <= max_chars:
        return texto

    num_prev = len(preguntas_existentes or [])
    paso = max(1, len(texto) // 4)
    inicio = (num_prev * 4700) % max(1, len(texto) - max_chars)
    ventanas = [
        texto[inicio : inicio + max_chars],
        texto[: min(len(texto), 12000)],
    ]
    if inicio + paso < len(texto):
        ventanas.append(texto[max(0, inicio - 6000) : min(len(texto), inicio + max_chars - 6000)])

    combinado = "\n\n[...]\n\n".join(dict.fromkeys(v for v in ventanas if v.strip()))
    return combinado[: max_chars + 1500]


def generar_preguntas_test(
    texto_tema: str,
    num_preguntas: int = 10,
    preguntas_existentes: Optional[List[str]] = None,
) -> List[Dict[str, Any]]:
    """Genera preguntas tipo test de oposición con explicaciones estructuradas."""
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
        "Eres un preparador experto de oposiciones de Trabajo Social y Administraciones Públicas en España. "
        "Redacta preguntas tipo test exigentes, claras y fieles al documento proporcionado, con cuatro opciones (A, B, C, D) "
        "y una sola respuesta correcta. Prioriza plazos exactos, excepciones ('NO', 'EXCEPTO'), competencias y órganos, "
        "conceptos clave y breves supuestos prácticos de intervención o aplicación normativa. "
        "Responde EXCLUSIVAMENTE con un JSON array válido."
    )

    prompt = (
        f"Genera exactamente {cantidad} preguntas tipo test basadas en el siguiente temario:\n\n"
        f"--- TEMARIO ---\n{contexto}\n--- FIN TEMARIO ---\n"
        f"{bloque_evitar}\n"
        "Cada objeto del JSON debe tener estas claves exactas:\n"
        '- "enunciado": string claro y preciso\n'
        '- "opcion_a": string\n'
        '- "opcion_b": string\n'
        '- "opcion_c": string\n'
        '- "opcion_d": string\n'
        '- "respuesta_correcta": "A", "B", "C" o "D"\n'
        '- "explicacion": string obligatorio en 3 líneas con este formato exacto:\n'
        '  "Por qué es correcta: <motivo y referencia del texto>.\\n'
        '  Por qué fallan las demás: <qué cambian o confunden las otras opciones>.\\n'
        '  Clave de memoria: <regla breve para recordar>"\n'
    )

    raw = _llamar_gemini(prompt=prompt, sistema=sistema, temperatura=0.4)
    data = json.loads(_limpiar_json(raw))
    if not isinstance(data, list):
        raise ValueError("La respuesta de la IA no tiene formato de lista JSON.")

    preguntas_validas: List[Dict[str, Any]] = []
    for item in data:
        normalizada = _normalizar_pregunta_dict(item)
        if normalizada:
            preguntas_validas.append(normalizada)

    if not preguntas_validas:
        raise ValueError("No se pudieron validar preguntas generadas por la IA.")

    return preguntas_validas[:cantidad]


def importar_y_resolver_examen_pdf(
    texto_examen: str,
    temas_disponibles: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Extrae preguntas de un examen en texto, las resuelve con explicaciones estructuradas y asigna tema."""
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
        "y asocia cada pregunta al número de tema más adecuado del temario disponible. "
        "Responde EXCLUSIVAMENTE con un JSON array válido."
    )

    prompt = (
        f"Temario disponible:\n{resumen_temas}\n\n"
        f"Extractos de apoyo del temario:\n{bloque_apoyo[:14000]}\n\n"
        f"Examen a procesar:\n{texto[:34000]}\n\n"
        "Devuelve un JSON array donde cada elemento tenga:\n"
        '- "numero_tema": entero (uno de los números de tema disponibles)\n'
        '- "enunciado": string\n'
        '- "opcion_a": string\n'
        '- "opcion_b": string\n'
        '- "opcion_c": string\n'
        '- "opcion_d": string\n'
        '- "respuesta_correcta": "A", "B", "C" o "D"\n'
        '- "baja_confianza": booleano (true si la clave del examen no está clara o es dudosa)\n'
        '- "explicacion": string en 3 líneas con este formato exacto:\n'
        '  "Por qué es correcta: <justificación>.\\n'
        '  Por qué fallan las demás: <motivo por el que se descartan las otras>.\\n'
        '  Clave de memoria: <regla breve para recordar>"\n'
    )

    raw = _llamar_gemini(prompt=prompt, sistema=sistema, temperatura=0.25)
    data = json.loads(_limpiar_json(raw))
    if not isinstance(data, list):
        raise ValueError("No se obtuvo una lista JSON al resolver el examen.")

    tema_default = int(temas_disponibles[0]["numero_tema"]) if temas_disponibles else 1
    resueltas: List[Dict[str, Any]] = []
    for item in data:
        norm = _normalizar_pregunta_dict(item, fallback_tema_num=tema_default)
        if norm:
            resueltas.append(norm)

    return resueltas