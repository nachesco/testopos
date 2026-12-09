from datetime import datetime, timedelta


# Intervalos de repaso en días según el número de vueltas completadas
INTERVALOS_DIAS = {
    0: 1,
    1: 3,
    2: 7,
    3: 15,
    4: 30,
}


def calcular_proximo_repaso(vueltas: int, desde: datetime | None = None) -> str:
    """Calcula la fecha ISO del próximo repaso según el número de vueltas."""
    base = desde or datetime.now()
    dias = INTERVALOS_DIAS.get(vueltas, 30)
    fecha_repaso = base + timedelta(days=dias)
    return fecha_repaso.date().isoformat()


def calcular_nota_test(
    aciertos: int,
    fallos: int,
    total_preguntas: int,
    penalizacion: int = 3,
) -> float:
    """Calcula la nota sobre 10 aplicando penalización por fallo."""
    if total_preguntas <= 0:
        return 0.0

    descuento = (fallos / penalizacion) if penalizacion > 0 else 0.0
    puntuacion_neta = max(0.0, aciertos - descuento)
    nota = (puntuacion_neta / total_preguntas) * 10.0
    return round(nota, 2)