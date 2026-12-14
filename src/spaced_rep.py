import random
from typing import Any, Dict, List


def calcular_nota_test(
    aciertos: int,
    fallos: int,
    total_preguntas: int,
    penalizacion: int = 3,
) -> float:
    """Calcula la nota sobre 10 aplicando penalización por fallo.

    Por ejemplo, con penalizacion=3 (estándar tipo test donde 3 fallos restan 1 acierto):
    nota_neta = max(0.0, aciertos - (fallos / penalizacion))
    nota_sobre_10 = (nota_neta / total_preguntas) * 10
    """
    if total_preguntas <= 0:
        return 0.0

    divisor = max(1, int(penalizacion))
    aciertos_limpios = max(0, int(aciertos))
    fallos_limpios = max(0, int(fallos))

    nota_neta = max(0.0, aciertos_limpios - (fallos_limpios / divisor))
    nota_10 = (nota_neta / int(total_preguntas)) * 10.0
    return round(min(max(nota_10, 0.0), 10.0), 2)


def _peso_pregunta_estudio(pregunta: Dict[str, Any]) -> float:
    """Asigna mayor peso a preguntas sin responder o con mayor proporción de fallos."""
    aciertos = int(pregunta.get("veces_acertada", 0) or 0)
    fallos = int(pregunta.get("veces_fallada", 0) or 0)
    intentos = aciertos + fallos

    if intentos == 0:
        return 4.0

    tasa_fallo = fallos / intentos
    ventaja_acierto = max(0, aciertos - fallos)

    peso = 1.0 + (3.2 * tasa_fallo) + min(fallos * 0.75, 3.0)
    peso = peso / (1.0 + 0.35 * ventaja_acierto)
    return max(0.15, round(peso, 4))


def seleccionar_preguntas_inteligente(
    candidatas: List[Dict[str, Any]],
    k: int,
    priorizar_falladas: bool = False,
) -> List[Dict[str, Any]]:
    """Selecciona hasta k preguntas ponderadas sin repetición dentro de la ronda."""
    if not candidatas or k <= 0:
        return []

    if priorizar_falladas:
        pool = [p for p in candidatas if int(p.get("veces_fallada", 0) or 0) > 0]
        if not pool:
            pool = list(candidatas)
    else:
        pool = list(candidatas)

    k_real = min(int(k), len(pool))
    restantes = list(pool)
    seleccionadas: List[Dict[str, Any]] = []

    for _ in range(k_real):
        pesos = [_peso_pregunta_estudio(item) for item in restantes]
        claves = [random.random() ** (1.0 / max(w, 1e-6)) for w in pesos]
        idx_ganador = max(range(len(restantes)), key=lambda i: claves[i])
        seleccionadas.append(restantes.pop(idx_ganador))

    return seleccionadas