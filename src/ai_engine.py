import json
import os
import re
import time
import unicodedata
from typing import Any, Dict, List, Optional
from google import genai
from google.genai import types
from pydantic import BaseModel, Field


class PreguntaTest(BaseModel):
    enunciado: str = Field(..., min_length=8)
    opcion_a: str = Field(..., min_length=1)
    opcion_b: str = Field(..., min_length=1)
    opcion_c: str = Field(..., min_length=1)
    opcion_d: str = Field(..., min_length=1)
    respuesta_correcta: str = Field(..., pattern="^[ABCDabcd]$")
    explicacion: str = Field(..., min_length=10)


class ListaPreguntasTest(BaseModel):
    preguntas: List[PreguntaTest]


class PreguntaImportada(PreguntaTest):
    numero_tema: int = Field(default=1, ge=1)
    baja_confianza: bool = Field(default=False)


class ListaPreguntasImportadas(BaseModel):
    preguntas: List[PreguntaImportada]


MODELO_POR_DEFECTO = "gemini-2.5-flash"


def _obtener_cliente() -> genai.Client:
    api_key = (os.getenv("GEMINI_API_KEY") or "").strip()
    if not api_key:
        try:
            import streamlit as st
            api_key = str(st.secrets.get("GEMINI_API_KEY", "")).strip()
        except Exception:
            api_key = ""
    if not api_key:
        raise RuntimeError(
            "No se encontró GEMINI_API_KEY en variables de entorno ni en st.secrets."
        )
    return genai.Client(api_key=api_key)


def _obtener_modelo() -> str:
    env_model = (os.getenv("GEMINI_MODEL") or "").strip()
    if env_model:
        return env_model
    try:
        import streamlit as st
        sec_model = str(st.secrets.get("GEMINI_MODEL", "")).strip()
        if sec_model:
            return sec_model
    except Exception:
        pass
    return MODELO_POR_DEFECTO


def _normalizar_texto(texto: str) -> str:
    limpio = unicodedata.normalize("NFKD", (texto or "").lower())
    limpio = "".join(ch for ch in limpio if not unicodedata.combining(ch))
    limpio = re.sub(r"[^a-z0-9\s]", " ", limpio)
    return re.sub(r"\s+", " ", limpio).strip()


def _tokens_clave(texto: str) -> set:
    stop = {
        "para", "por", "los", "las", "del", "una", "uno", "unos", "unas",
        "que", "con", "sin", "sobre", "entre", "segun", "cual", "cuales",
        "como", "mas", "pero", "este", "esta", "estos", "estas", "ser", "estar",
        "tener", "haber", "hacer", "todo", "todos", "toda", "todas", "cada",
        "de", "la", "el", "en", "a", "y", "o", "u", "al", "lo", "su", "sus",
    }
    return {
        tok for tok in _normalizar_texto(texto).split()
        if len(tok) > 2 and tok not in stop
    }


def _es_similar(a: str, b: str, umbral: float = 0.72) -> bool:
    na, nb = _normalizar_texto(a), _normalizar_texto(b)
    if not na or not nb:
        return False
    if na == nb or na in nb or nb in na:
        return True
    ta, tb = _tokens_clave(na), _tokens_clave(nb)
    if not ta or not tb:
        return False
    return (len(ta & tb) / len(ta | tb)) >= umbral


def _dividir_por_documentos(texto_completo: str) -> List[Dict[str, str]]:
    """Separa bloques delimitados por '=== ARCHIVO: nombre ===' o devuelve un único bloque."""
    raw = (texto_completo or "").strip()
    if not raw:
        return []
    patron = re.compile(r"^===\s*ARCHIVO:\s*(.+?)\s*===\s*$", re.MULTILINE)
    matches = list(patron.finditer(raw))
    if not matches:
        return [{"nombre": "Documento único", "texto": raw}]

    secciones: List[Dict[str, str]] = []
    for idx, m in enumerate(matches):
        inicio = m.end()
        fin = matches[idx + 1].start() if idx + 1 < len(matches) else len(raw)
        cuerpo = raw[inicio:fin].strip()
        if cuerpo:
            secciones.append({"nombre": m.group(1).strip(), "texto": cuerpo})
    return secciones or [{"nombre": "Documento único", "texto": raw}]


def _muestrear_fragmentos_documento(
    texto: str, max_chars: int = 9000, num_trozos: int = 3
) -> str:
    """Extrae trozos distribuidos a lo largo del documento para cubrir inicio, medio y final."""
    limpio = (texto or "").strip()
    if len(limpio) <= max_chars:
        return limpio
    cuota = max(1200, max_chars // max(1, num_trozos))
    n = len(limpio)
    posiciones = [0]
    if num_trozos > 2:
        for i in range(1, num_trozos - 1):
            posiciones.append(int((n - cuota) * (i / (num_trozos - 1))))
    posiciones.append(max(0, n - cuota))

    rangos = sorted((p, min(n, p + cuota)) for p in posiciones)
    fusionados: List[tuple] = []
    for ini, fin in rangos:
        if fusionados and ini <= fusionados[-1][1] + 250:
            prev_ini, prev_fin = fusionados[-1]
            fusionados[-1] = (prev_ini, max(prev_fin, fin))
        else:
            fusionados.append((ini, fin))

    partes = []
    for i, (ini, fin) in enumerate(fusionados, start=1):
        marcador = f"[Extracto {i}/{len(fusionados)} · chars {ini}-{fin} de {n}]\n"
        partes.append(marcador + limpio[ini:fin].strip())
    return "\n\n".join(partes)


def _construir_contexto_multidocumento(
    texto_completo: str, max_total_chars: int = 26000
) -> str:
    """Reparte el contexto entre todos los documentos y secciones del tema para evitar repetir lo mismo."""
    secciones = _dividir_por_documentos(texto_completo)
    if not secciones:
        return ""
    if len(secciones) == 1:
        return _muestrear_fragmentos_documento(
            secciones[0]["texto"], max_chars=max_total_chars, num_trozos=4
        )

    presupuesto_por_doc = max(2500, max_total_chars // len(secciones))
    bloques = []
    for i, sec in enumerate(secciones, start=1):
        muestra = _muestrear_fragmentos_documento(
            sec["texto"], max_chars=presupuesto_por_doc, num_trozos=3
        )
        bloques.append(
            f"--- DOCUMENTO {i}/{len(secciones)}: {sec['nombre']} ---\n{muestra}"
        )
    return "\n\n".join(bloques)


def _llamar_gemini_estructurado(
    prompt: str,
    response_schema: Any,
    temperature: float = 0.55,
    max_reintentos: int = 3,
) -> Any:
    client = _obtener_cliente()
    model_name = _obtener_modelo()
    ultimo_error: Optional[Exception] = None

    for intento in range(max_reintentos):
        try:
            resp = client.models.generate_content(
                model=model_name,
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=response_schema,
                    temperature=temperature,
                ),
            )
            if getattr(resp, "parsed", None) is not None:
                return resp.parsed
            texto_resp = (getattr(resp, "text", None) or "").strip()
            if not texto_resp:
                raise ValueError("La respuesta del modelo llegó vacía.")
            return response_schema.model_validate_json(texto_resp)
        except Exception as exc:
            ultimo_error = exc
            if intento < max_reintentos - 1:
                time.sleep(1.2 * (intento + 1))

    raise RuntimeError(
        f"Error al consultar Gemini ({model_name}) tras {max_reintentos} intentos: {ultimo_error}"
    )


def _validar_y_normalizar_pregunta(
    raw: Dict[str, Any],
    enunciados_vistos: List[str],
    permitir_similar: bool = False,
) -> Optional[Dict[str, Any]]:
    enun = " ".join(str(raw.get("enunciado") or "").split()).strip()
    oa = " ".join(str(raw.get("opcion_a") or "").split()).strip()
    ob = " ".join(str(raw.get("opcion_b") or "").split()).strip()
    oc = " ".join(str(raw.get("opcion_c") or "").split()).strip()
    od = " ".join(str(raw.get("opcion_d") or "").split()).strip()
    clave = str(raw.get("respuesta_correcta") or "").strip().upper()
    exp = str(raw.get("explicacion") or "").strip()

    if len(enun) < 8 or not all([oa, ob, oc, od]):
        return None
    if clave not in {"A", "B", "C", "D"}:
        return None

    opciones_lista = [oa, ob, oc, od]
    if len({_normalizar_texto(x) for x in opciones_lista}) < 4:
        return None

    if not permitir_similar and any(_es_similar(enun, prev) for prev in enunciados_vistos):
        return None

    return {
        "enunciado": enun,
        "opcion_a": oa,
        "opcion_b": ob,
        "opcion_c": oc,
        "opcion_d": od,
        "respuesta_correcta": clave,
        "explicacion": exp or "Sin explicación detallada registrada.",
    }


def _verificar_coherencia_lote(
    preguntas: List[Dict[str, Any]], contexto_resumen: str
) -> List[Dict[str, Any]]:
    """Revisa y corrige con el modelo si alguna pregunta tiene clave incoherente o explicación floja."""
    if not preguntas:
        return []
    payload = []
    for idx, p in enumerate(preguntas):
        payload.append(
            {
                "indice": idx,
                "enunciado": p["enunciado"],
                "opcion_a": p["opcion_a"],
                "opcion_b": p["opcion_b"],
                "opcion_c": p["opcion_c"],
                "opcion_d": p["opcion_d"],
                "respuesta_correcta": p["respuesta_correcta"],
                "explicacion": p["explicacion"],
            }
        )

    prompt = f"""Eres un revisor técnico de preguntas tipo test para oposiciones.
Comprueba cada pregunta contra el contexto del tema y corrige únicamente si hay error de clave, opción ambigua o explicación incompleta.

Reglas de revisión:
1. Verifica que 'respuesta_correcta' (A, B, C o D) sea verdaderamente la opción correcta según el texto.
2. Si la opción marcada como correcta no lo es o hay una mejor basada en el texto, corrige 'respuesta_correcta' y ajusta las opciones si hace falta para mantener 4 opciones distintas y plausibles.
3. Asegura que 'explicacion' siga exactamente estas 3 líneas:
Por qué es correcta: ...
Por qué fallan las demás: ...
Clave de memoria: ...
4. Mantén el mismo número de preguntas ({len(preguntas)}) y el mismo orden.

Contexto de referencia:
{contexto_resumen[:12000]}

Preguntas a revisar (JSON):
{json.dumps(payload, ensure_ascii=False)}
"""
    try:
        revisado: ListaPreguntasTest = _llamar_gemini_estructurado(
            prompt=prompt,
            response_schema=ListaPreguntasTest,
            temperature=0.25,
            max_reintentos=2,
        )
        salida: List[Dict[str, Any]] = []
        vistos_local: List[str] = []
        for idx, orig in enumerate(preguntas):
            if idx < len(revisado.preguntas):
                cand = revisado.preguntas[idx].model_dump()
                norm = _validar_y_normalizar_pregunta(
                    cand, vistos_local, permitir_similar=True
                )
                if norm:
                    vistos_local.append(norm["enunciado"])
                    salida.append(norm)
                    continue
            salida.append(orig)
        return salida
    except Exception:
        return preguntas


def generar_preguntas_test(
    texto_tema: str,
    num_preguntas: int = 10,
    preguntas_existentes: Optional[List[str]] = None,
) -> List[Dict[str, Any]]:
    """Genera preguntas tipo test variadas, ancladas a todos los documentos del tema y sin repetir."""
    total_obj = max(1, int(num_preguntas))
    existentes = list(preguntas_existentes or [])
    secciones = _dividir_por_documentos(texto_tema)
    nombres_docs = [s["nombre"] for s in secciones]

    if len(secciones) > 1:
        base_doc = total_obj // len(secciones)
        resto_doc = total_obj % len(secciones)
        cupos = [
            (secciones[i], base_doc + (1 if i < resto_doc else 0))
            for i in range(len(secciones))
        ]
        cupos = [(sec, c) for sec, c in cupos if c > 0]
    else:
        cupos = [(secciones[0] if secciones else {"nombre": "Tema", "texto": texto_tema}, total_obj)]

    recolectadas: List[Dict[str, Any]] = []
    vistos_enunciados: List[str] = list(existentes)

    for sec, cupo in cupos:
        contexto_sec = _muestrear_fragmentos_documento(
            sec["texto"], max_chars=18000, num_trozos=4
        )
        enunciados_evitar = "\n".join(f"- {e[:160]}" for e in vistos_enunciados[-45:])

        prompt = f"""Eres un preparador experto de oposiciones en España.
Genera exactamente {cupo} preguntas tipo test de 4 opciones (A, B, C, D) basadas EXCLUSIVAMENTE en el documento indicado.

Documento objetivo: {sec['nombre']}
Otros documentos presentes en el tema (no concentres todo ahí; este lote cubre '{sec['nombre']}'): {', '.join(nombres_docs)}

Instrucciones clave para evitar repeticiones y aumentar calidad:
1. Explora distintos fragmentos, artículos, apartados, plazos, requisitos, funciones, excepciones o casos prácticos del documento (inicio, parte media y final).
2. Varía el formato de las preguntas: algunas directas sobre concepto/requisito/plazo, otras sobre excepciones o enunciados negativos ("NO es correcto", "excepto"), y otras sobre relaciones o procedimientos.
3. No inventes datos, plazos ni leyes que no estén respaldados por el texto.
4. Las 4 opciones deben tener extensión y estilo equilibrados, y ser todas distintas entre sí.
5. No repitas ni reformules de forma casi idéntica ninguna pregunta ya existente.
6. Redacta 'explicacion' exactamente en 3 líneas con estos prefijos:
Por qué es correcta: [justificación directa apoyada en el texto]
Por qué fallan las demás: [motivo concreto por el que las otras 3 opciones no aplican]
Clave de memoria: [regla breve o gancho para fijar el dato]

Preguntas ya existentes o generadas (NO repetir ni parafrasear):
{enunciados_evitar if enunciados_evitar else "(Ninguna previa)"}

Texto del documento ({sec['nombre']}):
{contexto_sec}
"""
        resultado: ListaPreguntasTest = _llamar_gemini_estructurado(
            prompt=prompt,
            response_schema=ListaPreguntasTest,
            temperature=0.65,
            max_reintentos=3,
        )
        for item in resultado.preguntas:
            norm = _validar_y_normalizar_pregunta(
                item.model_dump(), vistos_enunciados, permitir_similar=False
            )
            if norm:
                vistos_enunciados.append(norm["enunciado"])
                recolectadas.append(norm)
                if len(recolectadas) >= total_obj:
                    break

    if len(recolectadas) < total_obj:
        faltan = total_obj - len(recolectadas)
        ctx_global = _construir_contexto_multidocumento(texto_tema, max_total_chars=24000)
        enunciados_evitar = "\n".join(f"- {e[:160]}" for e in vistos_enunciados[-60:])
        prompt_extra = f"""Completa exactamente {faltan} preguntas tipo test adicionales (A, B, C, D) sobre aspectos distintos de los ya preguntados en el temario.
Cubre distintos documentos y secciones del temario, evitando repetir temas ya tratados arriba.
Usa exactamente el formato de 3 líneas en 'explicacion':
Por qué es correcta: ...
Por qué fallan las demás: ...
Clave de memoria: ...

Ya preguntados:
{enunciados_evitar}

Temario:
{ctx_global}
"""
        try:
            extra: ListaPreguntasTest = _llamar_gemini_estructurado(
                prompt=prompt_extra,
                response_schema=ListaPreguntasTest,
                temperature=0.72,
                max_reintentos=2,
            )
            for item in extra.preguntas:
                norm = _validar_y_normalizar_pregunta(
                    item.model_dump(), vistos_enunciados, permitir_similar=False
                )
                if norm:
                    vistos_enunciados.append(norm["enunciado"])
                    recolectadas.append(norm)
                    if len(recolectadas) >= total_obj:
                        break
        except Exception:
            pass

    ctx_verif = _construir_contexto_multidocumento(texto_tema, max_total_chars=14000)
    verificadas = _verificar_coherencia_lote(recolectadas[:total_obj], ctx_verif)
    return verificadas[:total_obj]


def importar_y_resolver_examen_pdf(
    texto_examen: str, temas_disponibles: List[Dict[str, Any]]
) -> List[Dict[str, Any]]:
    """Extrae preguntas de un examen importado, asocia tema y marca baja_confianza si aplica."""
    limpio_ex = (texto_examen or "").strip()
    if not limpio_ex:
        return []

    resumen_temas = "\n".join(
        f"- Tema {t.get('numero_tema')}: [{t.get('bloque', 'General')}] {t.get('titulo')}"
        for t in (temas_disponibles or [])
    )
    nums_validos = {
        int(t["numero_tema"]) for t in (temas_disponibles or []) if t.get("numero_tema") is not None
    }
    tema_por_defecto = min(nums_validos) if nums_validos else 1

    prompt = f"""Eres un especialista en exámenes tipo test de oposiciones.
Extrae todas las preguntas tipo test del examen adjunto, completa o normaliza sus 4 opciones (A, B, C, D), determina la respuesta correcta y asígnale el 'numero_tema' más adecuado del temario disponible.

Reglas importantes:
1. Si el documento incluye plantilla o respuestas al final o junto a cada pregunta, respétala; si no incluye clave explícita, resuélvela con rigor jurídico/técnico.
2. Marca 'baja_confianza = true' si el texto del enunciado o alguna opción está incompleto/cortado, si no hay plantilla explícita y el caso es ambiguo o de interpretación dudosa, o si no encaja con claridad en un tema concreto.
3. Redacta 'explicacion' en 3 líneas:
Por qué es correcta: ...
Por qué fallan las demás: ...
Clave de memoria: ...

Temario disponible:
{resumen_temas if resumen_temas else "- Tema 1: General"}

Texto del examen:
{limpio_ex[:28000]}
"""
    resultado: ListaPreguntasImportadas = _llamar_gemini_estructurado(
        prompt=prompt,
        response_schema=ListaPreguntasImportadas,
        temperature=0.3,
        max_reintentos=3,
    )

    salida: List[Dict[str, Any]] = []
    vistos: List[str] = []
    for item in resultado.preguntas:
        data = item.model_dump()
        norm = _validar_y_normalizar_pregunta(data, vistos, permitir_similar=False)
        if not norm:
            continue
        vistos.append(norm["enunciado"])
        n_tema = int(data.get("numero_tema", tema_por_defecto))
        if nums_validos and n_tema not in nums_validos:
            n_tema = tema_por_defecto
        norm["numero_tema"] = n_tema
        norm["baja_confianza"] = bool(data.get("baja_confianza", False))
        salida.append(norm)

    return salida


def refinar_pregunta_con_ia(
    pregunta: Dict[str, Any],
    contexto_tema: str = "",
    enfoque: str = "Pulir estilo examen oficial y opciones",
) -> Dict[str, Any]:
    """Refina una pregunta del banco según el enfoque elegido y valida su coherencia."""
    ctx_muestra = (
        _construir_contexto_multidocumento(contexto_tema, max_total_chars=10000)
        if contexto_tema
        else ""
    )

    prompt = f"""Eres un revisor y redactor de preguntas de oposición.
Mejora la siguiente pregunta tipo test aplicando exactamente este enfoque: "{enfoque}".

Criterios:
- Mantén 4 opciones (A, B, C, D) claras, equilibradas y distintas entre sí.
- Verifica que 'respuesta_correcta' sea coherente con las opciones y el contenido.
- Si el enfoque pide aumentar exigencia, introduce un matiz real de plazo, competencia, excepción o supuesto práctico respaldado por el contexto si existe.
- Formatea 'explicacion' en 3 líneas:
Por qué es correcta: ...
Por qué fallan las demás: ...
Clave de memoria: ...

Pregunta actual:
- Enunciado: {pregunta.get('enunciado', '')}
- A: {pregunta.get('opcion_a', '')}
- B: {pregunta.get('opcion_b', '')}
- C: {pregunta.get('opcion_c', '')}
- D: {pregunta.get('opcion_d', '')}
- Respuesta correcta actual: {pregunta.get('respuesta_correcta', 'A')}
- Explicación actual: {pregunta.get('explicacion', '')}

Contexto del tema (si aplica):
{ctx_muestra if ctx_muestra else "(Sin contexto adicional del tema)"}
"""
    mejorada: PreguntaTest = _llamar_gemini_estructurado(
        prompt=prompt,
        response_schema=PreguntaTest,
        temperature=0.45,
        max_reintentos=3,
    )
    norm = _validar_y_normalizar_pregunta(
        mejorada.model_dump(), enunciados_vistos=[], permitir_similar=True
    )
    if not norm:
        raise ValueError("La IA devolvió una pregunta refinada no válida.")
    return norm