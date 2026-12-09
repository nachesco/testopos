import os
import re
import sqlite3
from datetime import datetime
from typing import Any, Dict, List, Optional
from src.config import DB_PATH

try:
    import psycopg
    from psycopg.rows import dict_row
except ImportError:  # pragma: no cover
    psycopg = None
    dict_row = None


DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
USE_POSTGRES = bool(DATABASE_URL)


class _CursorAdapter:
    """Adapta placeholders '?' a '%s' cuando se usa PostgreSQL."""

    def __init__(self, raw_cursor: Any, is_postgres: bool):
        self._cur = raw_cursor
        self._is_postgres = is_postgres

    def _adapt_sql(self, sql: str) -> str:
        if not self._is_postgres:
            return sql
        adapted = sql.replace("?", "%s")
        adapted = adapted.replace(
            "INTEGER PRIMARY KEY AUTOINCREMENT", "SERIAL PRIMARY KEY"
        )
        adapted = re.sub(r"PRAGMA\s+[^;]+;", "", adapted, flags=re.IGNORECASE)
        return adapted

    def execute(self, sql: str, params: Any = ()) -> "_CursorAdapter":
        query = self._adapt_sql(sql).strip()
        if not query:
            return self
        if self._is_postgres and query.upper().startswith("INSERT INTO "):
            sin_punto_coma = query.rstrip(";").strip()
            if "RETURNING " not in sin_punto_coma.upper():
                query = f"{sin_punto_coma} RETURNING id;"
        self._cur.execute(query, params if params is not None else ())
        return self

    def fetchone(self) -> Optional[Dict[str, Any]]:
        row = self._cur.fetchone()
        return dict(row) if row is not None else None

    def fetchall(self) -> List[Dict[str, Any]]:
        rows = self._cur.fetchall()
        return [dict(r) for r in rows]

    @property
    def lastrowid(self) -> Optional[int]:
        if not self._is_postgres:
            return getattr(self._cur, "lastrowid", None)
        row = self._cur.fetchone()
        if isinstance(row, dict):
            return row.get("id")
        if row is not None:
            return row[0]
        return None


class _ConnectionAdapter:
    def __init__(self, raw_conn: Any, is_postgres: bool):
        self._conn = raw_conn
        self._is_postgres = is_postgres

    def cursor(self) -> _CursorAdapter:
        return _CursorAdapter(self._conn.cursor(), self._is_postgres)

    def execute(self, sql: str, params: Any = ()) -> _CursorAdapter:
        cur = self.cursor()
        return cur.execute(sql, params)

    def commit(self) -> None:
        self._conn.commit()

    def __enter__(self) -> "_ConnectionAdapter":
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        try:
            if exc_type:
                self._conn.rollback()
            else:
                self._conn.commit()
        finally:
            self._conn.close()


def get_connection() -> _ConnectionAdapter:
    if USE_POSTGRES:
        if psycopg is None:
            raise RuntimeError(
                "Falta instalar 'psycopg[binary]' para conectar a PostgreSQL."
            )
        pg_conn = psycopg.connect(DATABASE_URL, row_factory=dict_row)
        return _ConnectionAdapter(pg_conn, is_postgres=True)

    sqlite_conn = sqlite3.connect(DB_PATH)
    sqlite_conn.row_factory = sqlite3.Row
    sqlite_conn.execute("PRAGMA foreign_keys = ON;")
    return _ConnectionAdapter(sqlite_conn, is_postgres=False)


def _normalizar_enunciado(texto: str) -> str:
    return re.sub(r"\s+", " ", (texto or "").strip().lower())


def init_db() -> None:
    """Crea las tablas principales si todavía no existen."""
    with get_connection() as conn:
        cursor = conn.cursor()

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS temas (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                numero_tema INTEGER NOT NULL,
                bloque TEXT NOT NULL,
                titulo TEXT NOT NULL,
                texto_completo TEXT NOT NULL,
                estado TEXT NOT NULL DEFAULT 'Pendiente',
                vueltas INTEGER NOT NULL DEFAULT 0,
                proximo_repaso TEXT,
                fecha_creacion TEXT NOT NULL
            );
        """)

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS documentos_tema (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tema_id INTEGER NOT NULL,
                nombre_archivo TEXT NOT NULL,
                contenido_texto TEXT NOT NULL,
                fecha_subida TEXT NOT NULL,
                FOREIGN KEY (tema_id) REFERENCES temas (id) ON DELETE CASCADE
            );
        """)

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS preguntas (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tema_id INTEGER NOT NULL,
                enunciado TEXT NOT NULL,
                opcion_a TEXT NOT NULL,
                opcion_b TEXT NOT NULL,
                opcion_c TEXT NOT NULL,
                opcion_d TEXT NOT NULL,
                respuesta_correcta TEXT NOT NULL,
                explicacion TEXT NOT NULL,
                veces_acertada INTEGER NOT NULL DEFAULT 0,
                veces_fallada INTEGER NOT NULL DEFAULT 0,
                FOREIGN KEY (tema_id) REFERENCES temas (id) ON DELETE CASCADE
            );
        """)

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS historial_tests (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                fecha TEXT NOT NULL,
                modo TEXT NOT NULL DEFAULT 'Por tema',
                temas_evaluados TEXT NOT NULL,
                total_preguntas INTEGER NOT NULL,
                aciertos INTEGER NOT NULL,
                fallos INTEGER NOT NULL,
                porcentaje_acierto REAL NOT NULL DEFAULT 0.0,
                nota_sobre_10 REAL NOT NULL
            );
        """)

        if not USE_POSTGRES:
            cols_preg = {
                r["name"]
                for r in cursor.execute("PRAGMA table_info(preguntas);").fetchall()
            }
            if "veces_acertada" not in cols_preg:
                cursor.execute(
                    "ALTER TABLE preguntas ADD COLUMN veces_acertada INTEGER NOT NULL DEFAULT 0;"
                )

            cols_hist = {
                r["name"]
                for r in cursor.execute("PRAGMA table_info(historial_tests);").fetchall()
            }
            if "modo" not in cols_hist:
                cursor.execute(
                    "ALTER TABLE historial_tests ADD COLUMN modo TEXT NOT NULL DEFAULT 'Por tema';"
                )
            if "porcentaje_acierto" not in cols_hist:
                cursor.execute(
                    "ALTER TABLE historial_tests ADD COLUMN porcentaje_acierto REAL NOT NULL DEFAULT 0.0;"
                )

        conn.commit()


def _reconstruir_texto_tema(cursor: _CursorAdapter, tema_id: int) -> str:
    rows = cursor.execute(
        """
        SELECT nombre_archivo, contenido_texto
        FROM documentos_tema
        WHERE tema_id = ?
        ORDER BY id ASC;
        """,
        (tema_id,),
    ).fetchall()

    bloques = [
        f"=== ARCHIVO: {r['nombre_archivo']} ===\n{r['contenido_texto']}"
        for r in rows
    ]
    texto_combinado = "\n\n".join(bloques).strip()
    cursor.execute(
        "UPDATE temas SET texto_completo = ? WHERE id = ?;",
        (texto_combinado, tema_id),
    )
    return texto_combinado


def crear_tema(
    numero_tema: int,
    bloque: str,
    titulo: str,
    texto_completo: str,
    estado: str = "Pendiente",
    proximo_repaso: Optional[str] = None,
) -> int:
    ahora = datetime.now().isoformat(timespec="seconds")
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO temas (
                numero_tema, bloque, titulo, texto_completo,
                estado, vueltas, proximo_repaso, fecha_creacion
            ) VALUES (?, ?, ?, ?, ?, 0, ?, ?);
            """,
            (numero_tema, bloque, titulo, texto_completo, estado, proximo_repaso, ahora),
        )
        nuevo_id = int(cursor.lastrowid or 0)
        conn.commit()
        return nuevo_id


def agregar_documentos_a_tema(
    tema_id: int, documentos: List[Dict[str, str]]
) -> int:
    ahora = datetime.now().isoformat(timespec="seconds")
    insertados = 0
    with get_connection() as conn:
        cursor = conn.cursor()
        for doc in documentos:
            nombre = (doc.get("nombre_archivo") or "documento").strip()
            texto = (doc.get("contenido_texto") or "").strip()
            if not texto:
                continue
            cursor.execute(
                """
                INSERT INTO documentos_tema (
                    tema_id, nombre_archivo, contenido_texto, fecha_subida
                ) VALUES (?, ?, ?, ?);
                """,
                (tema_id, nombre, texto, ahora),
            )
            insertados += 1
        if insertados > 0:
            _reconstruir_texto_tema(cursor, tema_id)
        conn.commit()
    return insertados


def listar_documentos_tema(tema_id: int) -> List[Dict[str, Any]]:
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT id, tema_id, nombre_archivo, fecha_subida,
                   LENGTH(contenido_texto) AS caracteres
            FROM documentos_tema
            WHERE tema_id = ?
            ORDER BY id ASC;
            """,
            (tema_id,),
        ).fetchall()
        return [dict(row) for row in rows]


def listar_temas() -> List[Dict[str, Any]]:
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM temas ORDER BY numero_tema ASC, id ASC;"
        ).fetchall()
        return [dict(row) for row in rows]


def guardar_preguntas(tema_id: int, preguntas: List[Dict[str, str]]) -> List[int]:
    """Guarda preguntas evitando duplicados por enunciado dentro del mismo tema."""
    ids: List[int] = []
    with get_connection() as conn:
        cursor = conn.cursor()
        existentes = cursor.execute(
            "SELECT id, enunciado FROM preguntas WHERE tema_id = ?;",
            (tema_id,),
        ).fetchall()
        mapa_existentes = {
            _normalizar_enunciado(r["enunciado"]): int(r["id"]) for r in existentes
        }

        for p in preguntas:
            clave = _normalizar_enunciado(p.get("enunciado", ""))
            if not clave:
                continue
            if clave in mapa_existentes:
                ids.append(mapa_existentes[clave])
                continue

            cursor.execute(
                """
                INSERT INTO preguntas (
                    tema_id, enunciado, opcion_a, opcion_b, opcion_c, opcion_d,
                    respuesta_correcta, explicacion, veces_acertada, veces_fallada
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, 0);
                """,
                (
                    tema_id,
                    p["enunciado"],
                    p["opcion_a"],
                    p["opcion_b"],
                    p["opcion_c"],
                    p["opcion_d"],
                    p["respuesta_correcta"].upper().strip(),
                    p["explicacion"],
                ),
            )
            nuevo_id = int(cursor.lastrowid or 0)
            mapa_existentes[clave] = nuevo_id
            ids.append(nuevo_id)
        conn.commit()
    return ids


def eliminar_pregunta(pregunta_id: int) -> None:
    if not pregunta_id:
        return
    with get_connection() as conn:
        conn.execute("DELETE FROM preguntas WHERE id = ?;", (pregunta_id,))
        conn.commit()


def actualizar_respuesta_pregunta(pregunta_id: int, nueva_respuesta: str) -> None:
    letra = (nueva_respuesta or "").strip().upper()
    if not pregunta_id or letra not in {"A", "B", "C", "D"}:
        return
    with get_connection() as conn:
        conn.execute(
            "UPDATE preguntas SET respuesta_correcta = ? WHERE id = ?;",
            (letra, pregunta_id),
        )
        conn.commit()


def listar_preguntas_temas(
    tema_ids: List[int], solo_falladas: bool = False
) -> List[Dict[str, Any]]:
    if not tema_ids:
        return []
    placeholders = ",".join("?" for _ in tema_ids)
    sql = f"""
        SELECT p.*, t.numero_tema, t.titulo AS titulo_tema, t.bloque
        FROM preguntas p
        JOIN temas t ON t.id = p.tema_id
        WHERE p.tema_id IN ({placeholders})
    """
    params: List[Any] = list(tema_ids)
    if solo_falladas:
        sql += " AND p.veces_fallada > 0"
    sql += " ORDER BY p.veces_fallada DESC, p.id DESC;"

    with get_connection() as conn:
        rows = conn.execute(sql, params).fetchall()
        return [dict(row) for row in rows]


def registrar_resultado_pregunta(pregunta_id: int, acertada: bool) -> None:
    if not pregunta_id:
        return
    campo = "veces_acertada" if acertada else "veces_fallada"
    with get_connection() as conn:
        conn.execute(
            f"UPDATE preguntas SET {campo} = {campo} + 1 WHERE id = ?;",
            (pregunta_id,),
        )
        conn.commit()


def registrar_test(
    modo: str,
    temas_evaluados: str,
    total_preguntas: int,
    aciertos: int,
    fallos: int,
    porcentaje_acierto: float,
    nota_sobre_10: float,
) -> int:
    ahora = datetime.now().isoformat(timespec="seconds")
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO historial_tests (
                fecha, modo, temas_evaluados, total_preguntas,
                aciertos, fallos, porcentaje_acierto, nota_sobre_10
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                ahora,
                modo,
                temas_evaluados,
                total_preguntas,
                aciertos,
                fallos,
                porcentaje_acierto,
                nota_sobre_10,
            ),
        )
        nuevo_id = int(cursor.lastrowid or 0)
        conn.commit()
        return nuevo_id


def listar_historial_tests() -> List[Dict[str, Any]]:
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM historial_tests ORDER BY id DESC;"
        ).fetchall()
        return [dict(row) for row in rows]


def obtener_estadisticas_temario() -> Dict[str, Any]:
    """Calcula porcentajes por tema, fallos totales y porcentaje global del temario."""
    temas = listar_temas()
    historial = listar_historial_tests()

    with get_connection() as conn:
        preg_rows = conn.execute(
            """
            SELECT tema_id,
                   COUNT(*) AS total_preguntas,
                   COALESCE(SUM(veces_acertada), 0) AS aciertos_hist,
                   COALESCE(SUM(veces_fallada), 0) AS fallos_hist
            FROM preguntas
            GROUP BY tema_id;
            """
        ).fetchall()

    stats_por_tema = {r["tema_id"]: dict(r) for r in preg_rows}
    detalle_temas: List[Dict[str, Any]] = []

    total_aciertos = 0
    total_fallos = 0
    total_preguntas_banco = 0

    for t in temas:
        st_t = stats_por_tema.get(
            t["id"],
            {"total_preguntas": 0, "aciertos_hist": 0, "fallos_hist": 0},
        )
        ac = int(st_t["aciertos_hist"])
        fa = int(st_t["fallos_hist"])
        nb = int(st_t["total_preguntas"])
        intentos = ac + fa

        if intentos > 0:
            tasa_acierto = (ac / intentos) * 100.0
            cobertura = min(intentos / max(nb, 5), 1.0)
            pct_dominio = round(tasa_acierto * (0.75 + 0.25 * cobertura), 1)
        elif nb > 0:
            pct_dominio = 15.0
        else:
            pct_dominio = 0.0

        total_aciertos += ac
        total_fallos += fa
        total_preguntas_banco += nb

        detalle_temas.append(
            {
                "id": t["id"],
                "numero_tema": t["numero_tema"],
                "bloque": t["bloque"],
                "titulo": t["titulo"],
                "banco_preguntas": nb,
                "aciertos": ac,
                "fallos": fa,
                "pct_acierto": round((ac / intentos) * 100.0, 1) if intentos > 0 else 0.0,
                "pct_dominio": pct_dominio,
            }
        )

    total_intentos = total_aciertos + total_fallos
    pct_global_acierto = (
        round((total_aciertos / total_intentos) * 100.0, 1)
        if total_intentos > 0
        else 0.0
    )
    pct_temario_cubierto = (
        round(
            sum(1 for d in detalle_temas if d["pct_dominio"] >= 70.0)
            / len(detalle_temas)
            * 100.0,
            1,
        )
        if detalle_temas
        else 0.0
    )
    pct_dominio_medio = (
        round(
            sum(d["pct_dominio"] for d in detalle_temas) / len(detalle_temas), 1
        )
        if detalle_temas
        else 0.0
    )

    return {
        "total_temas": len(temas),
        "total_preguntas_banco": total_preguntas_banco,
        "total_aciertos": total_aciertos,
        "total_fallos": total_fallos,
        "total_tests": len(historial),
        "pct_global_acierto": pct_global_acierto,
        "pct_temario_cubierto": pct_temario_cubierto,
        "pct_dominio_medio": pct_dominio_medio,
        "detalle_temas": detalle_temas,
    }