import hmac
import os
import random
import streamlit as st
from src.config import PENALIZACION_DEFAULT
from src.database import (
    actualizar_nota_pregunta,
    actualizar_pregunta,
    actualizar_respuesta_pregunta,
    actualizar_tema,
    agregar_documentos_a_tema,
    crear_tema,
    eliminar_documento_tema,
    eliminar_pregunta,
    eliminar_tema,
    guardar_preguntas,
    init_db,
    listar_documentos_tema,
    listar_enunciados_tema,
    listar_historial_tests,
    listar_preguntas_temas,
    listar_temas,
    obtener_estadisticas_temario,
    registrar_resultado_pregunta,
    registrar_test,
)
from src.pdf_parser import extraer_texto_documento
from src.ai_engine import (
    generar_preguntas_test,
    importar_y_resolver_examen_pdf,
    refinar_pregunta_con_ia,
)
from src.spaced_rep import calcular_nota_test, seleccionar_preguntas_inteligente


st.set_page_config(
    page_title="TestOpos · Plataforma de Tests",
    page_icon="🎯",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# ---------------------------------------------------------------------------
# ESTILOS VISUALES MODERNOS (ESTILO WEB APP / AUTOESCUELA)
# ---------------------------------------------------------------------------
st.markdown(
    """
    <style>
        @import url('https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700;800&display=swap');

        html, body, [class*="css"] {
            font-family: 'Plus Jakarta Sans', -apple-system, BlinkMacSystemFont, sans-serif;
        }

        #MainMenu {visibility: hidden;}
        footer {visibility: hidden;}
        header[data-testid="stHeader"] {
            background: transparent;
            height: 0rem;
        }

        .stApp {
            background: #f4f6fb;
            color: #0f172a;
        }

        .block-container {
            padding-top: 1.5rem !important;
            padding-bottom: 3rem !important;
            max-width: 1240px !important;
        }

        .app-topbar {
            background: #0b1120;
            border: 1px solid rgba(255, 255, 255, 0.08);
            border-radius: 20px;
            padding: 1.5rem 2rem;
            margin-bottom: 1.25rem;
            display: flex;
            justify-content: space-between;
            align-items: center;
            box-shadow: 0 16px 36px rgba(11, 17, 32, 0.16);
        }
        .app-brand-badge {
            display: inline-block;
            background: rgba(59, 130, 246, 0.18);
            color: #93c5fd;
            border: 1px solid rgba(147, 197, 253, 0.3);
            font-size: 0.75rem;
            font-weight: 700;
            letter-spacing: 0.06em;
            text-transform: uppercase;
            padding: 0.25rem 0.7rem;
            border-radius: 999px;
            margin-bottom: 0.55rem;
        }
        .app-title {
            color: #ffffff;
            font-size: 1.9rem;
            font-weight: 800;
            margin: 0;
            line-height: 1.2;
        }
        .app-subtitle {
            color: #94a3b8;
            font-size: 0.95rem;
            margin: 0.35rem 0 0 0;
        }

        div[data-testid="stMetric"] {
            background: #ffffff;
            border: 1px solid #e2e8f0;
            border-radius: 16px;
            padding: 1rem 1.2rem;
            box-shadow: 0 4px 14px rgba(15, 23, 42, 0.04);
            transition: transform 0.15s ease, box-shadow 0.15s ease;
        }
        div[data-testid="stMetric"]:hover {
            transform: translateY(-2px);
            box-shadow: 0 10px 22px rgba(15, 23, 42, 0.07);
        }
        div[data-testid="stMetric"] label {
            color: #64748b !important;
            font-weight: 600 !important;
            font-size: 0.8rem !important;
        }
        div[data-testid="stMetric"] div[data-testid="stMetricValue"] {
            color: #0f172a !important;
            font-weight: 800 !important;
            font-size: 1.65rem !important;
        }

        .stTabs [data-baseweb="tab-list"] {
            gap: 0.5rem;
            background: #e9eef8;
            padding: 0.35rem;
            border-radius: 14px;
            margin-bottom: 1.25rem;
        }
        .stTabs [data-baseweb="tab"] {
            height: 2.6rem;
            border-radius: 10px;
            padding: 0 1.2rem;
            font-weight: 600;
            color: #475569;
            background: transparent;
            border: none;
        }
        .stTabs [aria-selected="true"] {
            background: #ffffff !important;
            color: #0f172a !important;
            box-shadow: 0 2px 8px rgba(15, 23, 42, 0.08) !important;
        }

        .panel-card {
            background: #ffffff;
            border: 1px solid #e2e8f0;
            border-radius: 18px;
            padding: 1.35rem 1.5rem;
            margin-bottom: 1.15rem;
            box-shadow: 0 4px 16px rgba(15, 23, 42, 0.04);
        }

        .q-card {
            background: #ffffff;
            border: 1px solid #e2e8f0;
            border-left: 5px solid #2563eb;
            border-radius: 16px;
            padding: 1.2rem 1.45rem;
            margin-top: 0.85rem;
            margin-bottom: 0.25rem;
            box-shadow: 0 4px 14px rgba(15, 23, 42, 0.04);
        }
        .q-card-duda {
            border-left: 5px solid #f59e0b;
            background: #fffdf7;
        }
        .q-badge {
            display: inline-block;
            background: #eff6ff;
            color: #1d4ed8;
            border: 1px solid #bfdbfe;
            font-size: 0.74rem;
            font-weight: 700;
            padding: 0.2rem 0.65rem;
            border-radius: 999px;
            margin-bottom: 0.55rem;
        }
        .q-badge-duda {
            display: inline-block;
            background: #fef3c7;
            color: #92400e;
            border: 1px solid #fde68a;
            font-size: 0.74rem;
            font-weight: 700;
            padding: 0.2rem 0.65rem;
            border-radius: 999px;
            margin-left: 0.45rem;
            margin-bottom: 0.55rem;
        }
        .q-text {
            font-size: 1.04rem;
            font-weight: 700;
            color: #0f172a;
            line-height: 1.45;
            margin: 0;
        }

        div[data-testid="stRadio"] > div {
            gap: 0.45rem;
        }
        div[data-testid="stRadio"] label {
            background: #ffffff;
            border: 1px solid #cbd5e1;
            border-radius: 12px;
            padding: 0.65rem 1rem !important;
            margin: 0 !important;
            transition: all 0.14s ease;
            cursor: pointer;
            width: 100%;
        }
        div[data-testid="stRadio"] label:hover {
            border-color: #2563eb;
            background: #f8faff;
        }

        .stButton > button {
            border-radius: 12px !important;
            font-weight: 700 !important;
            padding: 0.6rem 1.15rem !important;
            border: 1px solid #cbd5e1 !important;
            transition: all 0.15s ease !important;
        }
        .stButton > button[kind="primary"] {
            background: linear-gradient(135deg, #2563eb 0%, #1d4ed8 100%) !important;
            color: #ffffff !important;
            border: none !important;
            box-shadow: 0 8px 18px rgba(37, 99, 235, 0.25) !important;
        }
        .stButton > button[kind="primary"]:hover {
            transform: translateY(-1px);
            box-shadow: 0 12px 24px rgba(37, 99, 235, 0.32) !important;
        }

        .stProgress > div > div > div > div {
            background: linear-gradient(90deg, #2563eb 0%, #10b981 100%) !important;
            border-radius: 999px !important;
        }
        .stProgress > div > div > div {
            background-color: #e2e8f0 !important;
            border-radius: 999px !important;
        }

        .tema-row {
            background: #ffffff;
            border: 1px solid #e2e8f0;
            border-radius: 14px;
            padding: 0.95rem 1.2rem;
            margin-bottom: 0.75rem;
            box-shadow: 0 2px 8px rgba(15, 23, 42, 0.03);
        }
        .pill-ok {
            background: #dcfce7;
            color: #166534;
            padding: 0.2rem 0.65rem;
            border-radius: 999px;
            font-size: 0.78rem;
            font-weight: 700;
        }
        .pill-mid {
            background: #fef3c7;
            color: #92400e;
            padding: 0.2rem 0.65rem;
            border-radius: 999px;
            font-size: 0.78rem;
            font-weight: 700;
        }
        .pill-low {
            background: #fee2e2;
            color: #991b1b;
            padding: 0.2rem 0.65rem;
            border-radius: 999px;
            font-size: 0.78rem;
            font-weight: 700;
        }
    </style>
    """,
    unsafe_allow_html=True,
)


# ---------------------------------------------------------------------------
# ACCESO PRIVADO POR CONTRASEÑA (APP_PASSWORD)
# ---------------------------------------------------------------------------
def _obtener_clave_acceso() -> str:
    clave = (os.getenv("APP_PASSWORD") or "").strip()
    if not clave:
        try:
            clave = str(st.secrets.get("APP_PASSWORD", "")).strip()
        except Exception:
            clave = ""
    return clave


def _exigir_acceso() -> None:
    clave_esperada = _obtener_clave_acceso()
    if not clave_esperada:
        return

    if st.session_state.get("acceso_autorizado"):
        return

    st.markdown(
        """
        <div class="app-topbar">
            <div>
                <span class="app-brand-badge">Acceso Privado · Multi-Dispositivo</span>
                <h1 class="app-title">TestOpos</h1>
                <p class="app-subtitle">Introduce tu contraseña para acceder a tus exámenes y progreso sincronizado.</p>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    with st.form("form_login_testopos"):
        clave_introducida = st.text_input("Contraseña de acceso", type="password")
        entrar = st.form_submit_button("Entrar a TestOpos", type="primary")

    if entrar:
        if hmac.compare_digest(clave_introducida, clave_esperada):
            st.session_state["acceso_autorizado"] = True
            st.rerun()
        else:
            st.error("Contraseña incorrecta.")

    st.stop()


def _formatear_explicacion_markdown(texto_exp: str) -> str:
    """Formatea las líneas de explicación para que se lean con claridad en Markdown."""
    limpio = (texto_exp or "").strip()
    if not limpio:
        return "Sin explicación detallada registrada."
    lineas = [ln.strip() for ln in limpio.split("\n") if ln.strip()]
    formateadas = []
    for ln in lineas:
        for prefijo in (
            "Por qué es correcta:",
            "Por que es correcta:",
            "Por qué fallan las demás:",
            "Por que fallan las demas:",
            "Clave de memoria:",
        ):
            if ln.lower().startswith(prefijo.lower()):
                cuerpo = ln[len(prefijo):].strip()
                ln = f"**{prefijo}** {cuerpo}" if cuerpo else f"**{prefijo}**"
                break
        formateadas.append(ln)
    return "\n\n".join(formateadas)


def _construir_resumen_bloques(detalle_temas, temas_lista):
    """Agrupa dominio medio, acierto y fallos por bloque temático."""
    mapa_bloque = {
        int(t["id"]): (str(t.get("bloque") or "General").strip() or "General")
        for t in temas_lista
    }
    agrupado = {}
    for d in detalle_temas:
        tid = int(d["id"])
        blk = mapa_bloque.get(tid, "General")
        entry = agrupado.setdefault(
            blk,
            {
                "bloque": blk,
                "num_temas": 0,
                "suma_dominio": 0.0,
                "aciertos": 0,
                "fallos": 0,
                "banco_preguntas": 0,
            },
        )
        entry["num_temas"] += 1
        entry["suma_dominio"] += float(d.get("pct_dominio", 0.0))
        entry["aciertos"] += int(d.get("aciertos", 0))
        entry["fallos"] += int(d.get("fallos", 0))
        entry["banco_preguntas"] += int(d.get("banco_preguntas", 0))

    filas = []
    for blk, e in agrupado.items():
        n_t = max(1, e["num_temas"])
        tot_resp = e["aciertos"] + e["fallos"]
        filas.append(
            {
                "bloque": blk,
                "temas": e["num_temas"],
                "pct_dominio": round(e["suma_dominio"] / n_t, 1),
                "pct_acierto": round((e["aciertos"] / tot_resp) * 100.0, 1) if tot_resp else 0.0,
                "aciertos": e["aciertos"],
                "fallos": e["fallos"],
                "banco_preguntas": e["banco_preguntas"],
            }
        )
    filas.sort(key=lambda x: (x["pct_dominio"], -x["fallos"], x["bloque"]))
    return filas


_exigir_acceso()
if not st.session_state.get("db_inicializada"):
    init_db()
    st.session_state["db_inicializada"] = True

stats = obtener_estadisticas_temario()
temas = listar_temas()
mapa_temas = {
    f"T{t['numero_tema']} · {t['bloque']} — {t['titulo']}": t for t in temas
}
mapa_pct_tema = {d["id"]: d for d in stats["detalle_temas"]}
tiene_clave_acceso = bool(_obtener_clave_acceso())

st.markdown(
    f"""
    <div class="app-topbar">
        <div>
            <span class="app-brand-badge">Modo Autoescuela · Oposiciones</span>
            <h1 class="app-title">TestOpos</h1>
            <p class="app-subtitle">Exámenes tipo test por tema, combinados y globales con selección inteligente, marca de duda y explicación razonada.</p>
        </div>
        <div style="text-align:right; color:#e2e8f0;">
            <div style="font-size:0.78rem; color:#94a3b8; text-transform:uppercase; font-weight:700;">Dominio global</div>
            <div style="font-size:2rem; font-weight:800; color:#60a5fa;">{stats['pct_dominio_medio']}%</div>
        </div>
    </div>
    """,
    unsafe_allow_html=True,
)

if tiene_clave_acceso:
    col_ses_esp, col_ses_btn = st.columns([5, 1])
    with col_ses_btn:
        if st.button("🔒 Salir", use_container_width=True):
            st.session_state["acceso_autorizado"] = False
            st.rerun()

k1, k2, k3, k4, k5 = st.columns(5)
k1.metric("Temas cargados", stats["total_temas"])
k2.metric("% Acierto global", f"{stats['pct_global_acierto']}%")
k3.metric("% Dominio medio", f"{stats['pct_dominio_medio']}%")
k4.metric("% Temas mayor o igual a 70%", f"{stats['pct_temario_cubierto']}%")
k5.metric("Exámenes hechos", stats["total_tests"])

st.progress(
    min(max(stats["pct_dominio_medio"] / 100.0, 0.0), 1.0),
    text=f"Progreso global del temario: {stats['pct_dominio_medio']}% · {stats['total_preguntas_banco']} preguntas disponibles en el banco",
)

tab_exam, tab_temas, tab_stats = st.tabs(
    ["📝 Exámenes Tipo Test", "📂 Temario y Exámenes", "📈 Porcentajes e Historial"]
)

# ---------------------------------------------------------------------------
# PESTAÑA 1: EXÁMENES TIPO TEST
# ---------------------------------------------------------------------------
with tab_exam:
    if not temas:
        st.markdown(
            """
            <div class="panel-card">
                <h3 style="margin-top:0;">Empieza cargando tu primer tema</h3>
                <p style="color:#475569; margin-bottom:0;">Ve a la pestaña <strong>Temario y Exámenes</strong>, sube uno o varios documentos (.pdf, .docx, .odt o .pptx) y genera exámenes tipo test ilimitados.</p>
            </div>
            """,
            unsafe_allow_html=True,
        )
    else:
        st.markdown('<div class="panel-card">', unsafe_allow_html=True)
        st.markdown("#### Configura tu examen")
        col_m1, col_m2, col_m3, col_m4 = st.columns([1.4, 1.8, 1, 1.1])

        with col_m1:
            modo_examen = st.selectbox(
                "Modo de examen",
                [
                    "Por tema",
                    "Combinado (varios temas)",
                    "Global (todo el temario)",
                ],
            )

        with col_m2:
            if modo_examen == "Por tema":
                tema_sel_label = st.selectbox(
                    "Elige el tema", list(mapa_temas.keys()), key="exam_tema_unico"
                )
                temas_seleccionados = [mapa_temas[tema_sel_label]]
                etiqueta_temas = tema_sel_label
            elif modo_examen == "Combinado (varios temas)":
                labels_comb = st.multiselect(
                    "Selecciona 2 o más temas",
                    list(mapa_temas.keys()),
                    default=list(mapa_temas.keys())[: min(2, len(mapa_temas))],
                )
                temas_seleccionados = [mapa_temas[lbl] for lbl in labels_comb]
                etiqueta_temas = ", ".join(labels_comb) if labels_comb else "Ninguno"
            else:
                temas_seleccionados = temas
                etiqueta_temas = f"Todo el temario ({len(temas)} temas)"
                st.text_input(
                    "Alcance del examen",
                    value=f"Todos los temas ({len(temas)})",
                    disabled=True,
                )

        with col_m3:
            num_preguntas = st.slider(
                "Preguntas", min_value=5, max_value=30, value=10, step=5
            )

        with col_m4:
            tipo_ronda = st.selectbox(
                "Origen",
                [
                    "Generar nuevas con IA",
                    "Banco guardado",
                    "Solo preguntas falladas",
                ],
            )

        col_pen, col_cor, col_btn = st.columns([1.1, 1.3, 2.2])
        with col_pen:
            penalizacion = st.number_input(
                "Resta 1 bien cada X fallos",
                min_value=1,
                max_value=6,
                value=PENALIZACION_DEFAULT,
            )

        with col_cor:
            estilo_correccion = st.selectbox(
                "Corrección",
                ["Al entregar examen", "Inmediata al responder"],
            )

        with col_btn:
            st.write("")
            st.write("")
            lanzar_examen = st.button(
                "🚀 Comenzar examen", type="primary", use_container_width=True
            )
        st.markdown("</div>", unsafe_allow_html=True)

        if lanzar_examen:
            if not temas_seleccionados:
                st.error("Selecciona al menos un tema para iniciar el examen.")
            else:
                ids_sel = [t["id"] for t in temas_seleccionados]
                preguntas_examen = []

                try:
                    if tipo_ronda == "Solo preguntas falladas":
                        candidatas = listar_preguntas_temas(ids_sel, solo_falladas=True)
                        if not candidatas:
                            st.warning(
                                "No hay preguntas falladas en los temas elegidos; generando nuevas preguntas..."
                            )
                            tipo_ronda = "Generar nuevas con IA"
                        else:
                            preguntas_examen = seleccionar_preguntas_inteligente(
                                candidatas,
                                k=int(num_preguntas),
                                priorizar_falladas=True,
                            )

                    if tipo_ronda == "Banco guardado":
                        candidatas = listar_preguntas_temas(ids_sel, solo_falladas=False)
                        if len(candidatas) >= int(num_preguntas):
                            preguntas_examen = seleccionar_preguntas_inteligente(
                                candidatas,
                                k=int(num_preguntas),
                                priorizar_falladas=False,
                            )
                        else:
                            st.info(
                                f"Había {len(candidatas)} preguntas en el banco; completando con IA..."
                            )
                            preguntas_examen.extend(candidatas)
                            faltan = int(num_preguntas) - len(candidatas)
                            reparto = max(1, faltan // len(temas_seleccionados))
                            for t_obj in temas_seleccionados:
                                if len(preguntas_examen) >= int(num_preguntas):
                                    break
                                prev_enun = listar_enunciados_tema(t_obj["id"])
                                nuevas = generar_preguntas_test(
                                    t_obj["texto_completo"],
                                    num_preguntas=min(
                                        reparto,
                                        int(num_preguntas) - len(preguntas_examen),
                                    ),
                                    preguntas_existentes=prev_enun,
                                )
                                ids_new = guardar_preguntas(t_obj["id"], nuevas)
                                for p_dict, p_id in zip(nuevas, ids_new):
                                    p_dict["id"] = p_id
                                    p_dict["tema_id"] = t_obj["id"]
                                    p_dict["numero_tema"] = t_obj["numero_tema"]
                                    p_dict["titulo_tema"] = t_obj["titulo"]
                                    preguntas_examen.append(p_dict)

                    if tipo_ronda == "Generar nuevas con IA":
                        with st.spinner("Preparando preguntas del examen..."):
                            total_req = int(num_preguntas)
                            n_temas = len(temas_seleccionados)
                            base = total_req // n_temas
                            resto = total_req % n_temas

                            for idx_t, t_obj in enumerate(temas_seleccionados):
                                cupo = base + (1 if idx_t < resto else 0)
                                if cupo <= 0:
                                    continue
                                prev_enun = listar_enunciados_tema(t_obj["id"])
                                nuevas = generar_preguntas_test(
                                    t_obj["texto_completo"],
                                    num_preguntas=cupo,
                                    preguntas_existentes=prev_enun,
                                )
                                ids_new = guardar_preguntas(t_obj["id"], nuevas)
                                for p_dict, p_id in zip(nuevas, ids_new):
                                    p_dict["id"] = p_id
                                    p_dict["tema_id"] = t_obj["id"]
                                    p_dict["numero_tema"] = t_obj["numero_tema"]
                                    p_dict["titulo_tema"] = t_obj["titulo"]
                                    preguntas_examen.append(p_dict)
                            random.shuffle(preguntas_examen)

                    st.session_state["examen_preguntas"] = preguntas_examen
                    st.session_state["examen_modo"] = modo_examen
                    st.session_state["examen_temas_label"] = etiqueta_temas
                    st.session_state["examen_penalizacion"] = int(penalizacion)
                    st.session_state["examen_estilo_correccion"] = estilo_correccion
                    st.session_state["examen_corregido"] = False
                    st.session_state["examen_resultado"] = None
                    st.session_state["examen_num"] = (
                        st.session_state.get("examen_num", 0) + 1
                    )
                    st.rerun()
                except Exception as exc:
                    st.error(f"Error al preparar el examen: {exc}")

        if st.session_state.get("examen_preguntas"):
            preguntas_activas = st.session_state["examen_preguntas"]
            num_ex = st.session_state.get("examen_num", 1)
            correccion_inmediata = (
                st.session_state.get("examen_estilo_correccion")
                == "Inmediata al responder"
            )

            st.markdown(
                f"### Examen #{num_ex} · {st.session_state.get('examen_modo', '')}"
            )
            st.caption(st.session_state.get("examen_temas_label", ""))

            respuestas = {}
            marcas_duda = {}
            for idx, p in enumerate(preguntas_activas):
                duda_key = f"ex{num_ex}_duda{idx}"
                duda_activa = bool(
                    st.session_state.get(duda_key, p.get("_era_duda", False))
                )
                etiqueta_t = (
                    f"TEMA {p.get('numero_tema', '')} · {p.get('titulo_tema', '')}"
                    if p.get("titulo_tema")
                    else "EXAMEN"
                )
                card_cls = "q-card q-card-duda" if duda_activa else "q-card"
                badge_duda_html = (
                    "<span class='q-badge-duda'>❓ Marcada como duda</span>"
                    if duda_activa
                    else ""
                )
                st.markdown(
                    f"""
                    <div class="{card_cls}">
                        <span class="q-badge">{etiqueta_t}</span>{badge_duda_html}
                        <p class="q-text">{idx + 1}. {p['enunciado']}</p>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
                opciones = {
                    "A": f"A)  {p['opcion_a']}",
                    "B": f"B)  {p['opcion_b']}",
                    "C": f"C)  {p['opcion_c']}",
                    "D": f"D)  {p['opcion_d']}",
                }
                eleccion = st.radio(
                    f"Respuesta pregunta {idx + 1}",
                    options=list(opciones.keys()),
                    format_func=lambda k, ops=opciones: ops[k],
                    key=f"ex{num_ex}_q{idx}",
                    index=None,
                    label_visibility="collapsed",
                )
                respuestas[idx] = eleccion

                marcas_duda[idx] = st.checkbox(
                    "❓ Marcar como duda para repasar",
                    value=bool(p.get("_era_duda", False)),
                    key=duda_key,
                )

                if correccion_inmediata and eleccion is not None:
                    correcta_q = p["respuesta_correcta"].upper().strip()
                    exp_fmt = _formatear_explicacion_markdown(p.get("explicacion", ""))
                    if eleccion == correcta_q:
                        st.success(f"¡Correcto! Clave **{correcta_q}**")
                    else:
                        st.error(
                            f"Incorrecto. La respuesta correcta es **{correcta_q}**"
                        )
                    st.markdown(exp_fmt)

            total_dudas_activas = sum(1 for v in marcas_duda.values() if v)
            if total_dudas_activas > 0:
                st.info(
                    f"❓ Tienes **{total_dudas_activas}** pregunta(s) marcada(s) como duda para repasar al entregar."
                )

            st.write("")
            if st.button(
                "✅ Entregar examen y ver corrección",
                type="primary",
                use_container_width=True,
            ):
                aciertos = 0
                fallos = 0
                blancos = 0
                dudas_total = 0
                correcciones = []
                preguntas_a_reintentar = []
                vistos_reintento = set()

                for idx, p in enumerate(preguntas_activas):
                    elegida = respuestas.get(idx)
                    correcta = p["respuesta_correcta"].upper().strip()
                    preg_id = p.get("id")
                    es_duda = bool(marcas_duda.get(idx, False))
                    if es_duda:
                        dudas_total += 1

                    if elegida is None:
                        blancos += 1
                        estado_res = "blanco"
                    elif elegida == correcta:
                        aciertos += 1
                        estado_res = "acierto"
                        if preg_id:
                            registrar_resultado_pregunta(preg_id, acertada=True)
                    else:
                        fallos += 1
                        estado_res = "fallo"
                        if preg_id:
                            registrar_resultado_pregunta(preg_id, acertada=False)

                    if estado_res in {"fallo", "blanco"} or es_duda:
                        clave_unica = preg_id if preg_id else f"idx_{idx}"
                        if clave_unica not in vistos_reintento:
                            vistos_reintento.add(clave_unica)
                            p_reintento = dict(p)
                            p_reintento["_era_duda"] = es_duda
                            preguntas_a_reintentar.append(p_reintento)

                    correcciones.append(
                        {
                            "num": idx + 1,
                            "pregunta_id": preg_id,
                            "tema": p.get("titulo_tema") or "",
                            "enunciado": p["enunciado"],
                            "elegida": elegida or "En blanco",
                            "correcta": correcta,
                            "explicacion": p["explicacion"],
                            "estado": estado_res,
                            "duda": es_duda,
                        }
                    )

                total_p = len(preguntas_activas)
                pct_acierto_ex = (
                    round((aciertos / total_p) * 100.0, 1) if total_p else 0.0
                )
                nota_ex = calcular_nota_test(
                    aciertos=aciertos,
                    fallos=fallos,
                    total_preguntas=total_p,
                    penalizacion=st.session_state.get(
                        "examen_penalizacion", PENALIZACION_DEFAULT
                    ),
                )

                registrar_test(
                    modo=st.session_state.get("examen_modo", "Por tema"),
                    temas_evaluados=st.session_state.get("examen_temas_label", "Tema"),
                    total_preguntas=total_p,
                    aciertos=aciertos,
                    fallos=fallos,
                    porcentaje_acierto=pct_acierto_ex,
                    nota_sobre_10=nota_ex,
                )

                st.session_state["examen_resultado"] = {
                    "nota": nota_ex,
                    "pct_acierto": pct_acierto_ex,
                    "aciertos": aciertos,
                    "fallos": fallos,
                    "blancos": blancos,
                    "dudas": dudas_total,
                    "correcciones": correcciones,
                    "reintentar": preguntas_a_reintentar,
                }
                st.session_state["examen_corregido"] = True
                st.rerun()

        if st.session_state.get("examen_corregido") and st.session_state.get(
            "examen_resultado"
        ):
            res = st.session_state["examen_resultado"]
            num_ex = st.session_state.get("examen_num", 1)
            st.markdown("---")
            st.markdown("### 🏆 Corrección del Examen")

            r1, r2, r3, r4, r5, r6 = st.columns(6)
            r1.metric("Nota final", f"{res['nota']} / 10")
            r2.metric("% Acierto", f"{res['pct_acierto']}%")
            r3.metric("Aciertos", res["aciertos"])
            r4.metric("Fallos", res["fallos"])
            r5.metric("En blanco", res["blancos"])
            r6.metric("❓ Dudas", res.get("dudas", 0))

            if res.get("reintentar"):
                st.write("")
                if st.button(
                    f"🔁 Rehacer falladas, en blanco y dudas ({len(res['reintentar'])})",
                    use_container_width=True,
                ):
                    reintento_copia = [dict(x) for x in res["reintentar"]]
                    random.shuffle(reintento_copia)
                    st.session_state["examen_preguntas"] = reintento_copia
                    st.session_state["examen_modo"] = "Repaso (falladas / blancas / dudas)"
                    st.session_state["examen_corregido"] = False
                    st.session_state["examen_resultado"] = None
                    st.session_state["examen_num"] = (
                        st.session_state.get("examen_num", 0) + 1
                    )
                    st.rerun()

            st.write("")
            for item in res["correcciones"]:
                cab = f"**{item['num']}. {item['enunciado']}**"
                if item["tema"]:
                    cab += f" · *{item['tema']}*"
                if item.get("duda"):
                    cab += " · `❓ Marcada como duda`"
                if item["estado"] == "acierto":
                    st.success(
                        f"{cab}\n\nTu respuesta: **{item['elegida']}** · Correcta: **{item['correcta']}**"
                    )
                elif item["estado"] == "fallo":
                    st.error(
                        f"{cab}\n\nTu respuesta: **{item['elegida']}** · Correcta: **{item['correcta']}**"
                    )
                else:
                    st.warning(
                        f"{cab}\n\nEn blanco · Correcta: **{item['correcta']}**"
                    )
                st.markdown(_formatear_explicacion_markdown(item["explicacion"]))

                if item.get("pregunta_id"):
                    c_fix1, c_fix2, c_fix3 = st.columns([1.2, 1.2, 3.6])
                    with c_fix1:
                        nueva_let = st.selectbox(
                            "Corregir clave",
                            ["A", "B", "C", "D"],
                            index=["A", "B", "C", "D"].index(item["correcta"])
                            if item["correcta"] in ["A", "B", "C", "D"]
                            else 0,
                            key=f"fix_let_{num_ex}_{item['num']}_{item['pregunta_id']}",
                            label_visibility="collapsed",
                        )
                    with c_fix2:
                        if st.button(
                            "💾 Cambiar clave",
                            key=f"btn_fix_{num_ex}_{item['num']}_{item['pregunta_id']}",
                        ):
                            actualizar_respuesta_pregunta(
                                item["pregunta_id"], nueva_let
                            )
                            st.toast(f"Clave actualizada a {nueva_let}")
                    with c_fix3:
                        if st.button(
                            "🗑️ Borrar pregunta del banco",
                            key=f"btn_del_{num_ex}_{item['num']}_{item['pregunta_id']}",
                        ):
                            eliminar_pregunta(item["pregunta_id"])
                            st.toast("Pregunta eliminada del banco")
                            st.rerun()

# ---------------------------------------------------------------------------
# PESTAÑA 2: TEMARIO Y EXÁMENES
# ---------------------------------------------------------------------------
with tab_temas:
    col_izq, col_der = st.columns([1, 1.35], gap="large")

    with col_izq:
        st.markdown('<div class="panel-card">', unsafe_allow_html=True)
        st.markdown("#### Nuevo tema (uno o varios archivos)")
        with st.form("form_nuevo_tema", clear_on_submit=True):
            num_tema = st.number_input("Número de tema", min_value=1, step=1, value=1)
            bloque = st.text_input("Bloque", value="Legislación General")
            titulo = st.text_input("Título del tema", placeholder="Ej. Ley 39/2015")
            archivos_tema = st.file_uploader(
                "Sube uno o más archivos (.pdf, .docx, .odt o .pptx)",
                type=["pdf", "docx", "odt", "pptx"],
                accept_multiple_files=True,
            )
            enviar = st.form_submit_button("Guardar tema")

        if enviar:
            if not titulo.strip() or not archivos_tema:
                st.error(
                    "Indica un título y sube al menos un archivo .pdf, .docx, .odt o .pptx."
                )
            else:
                documentos_extraidos = []
                with st.spinner("Extrayendo texto de los archivos..."):
                    for archivo in archivos_tema:
                        texto_doc = extraer_texto_documento(archivo)
                        if texto_doc:
                            documentos_extraidos.append(
                                {
                                    "nombre_archivo": archivo.name,
                                    "contenido_texto": texto_doc,
                                }
                            )

                if documentos_extraidos:
                    texto_total = "\n\n".join(
                        f"=== ARCHIVO: {d['nombre_archivo']} ===\n{d['contenido_texto']}"
                        for d in documentos_extraidos
                    )
                    tema_id = crear_tema(
                        numero_tema=int(num_tema),
                        bloque=bloque.strip() or "General",
                        titulo=titulo.strip(),
                        texto_completo=texto_total,
                    )
                    agregar_documentos_a_tema(tema_id, documentos_extraidos)
                    st.success(
                        f"Tema guardado con {len(documentos_extraidos)} documento(s)."
                    )
                    st.rerun()
                else:
                    st.error("No se pudo extraer texto útil de los archivos.")
        st.markdown("</div>", unsafe_allow_html=True)

        st.markdown('<div class="panel-card">', unsafe_allow_html=True)
        st.markdown("#### Importar examen tipo test al banco (PDF, Word u ODT)")
        archivo_examen = st.file_uploader(
            "Sube un examen tipo test (.pdf, .docx o .odt)",
            type=["pdf", "docx", "odt"],
            key="upload_examen_oficial_doc",
        )

        if st.button(
            "🔍 Extraer, resolver y guardar en el banco",
            key="btn_importar_ex_doc",
            use_container_width=True,
        ):
            if not archivo_examen:
                st.warning("Sube primero un archivo de examen (.pdf, .docx o .odt).")
            elif not temas:
                st.warning("Carga al menos un tema antes para asociar las preguntas.")
            else:
                try:
                    with st.spinner(
                        "Leyendo documento, resolviendo respuestas y guardando en el banco..."
                    ):
                        texto_ex = extraer_texto_documento(archivo_examen)
                        resueltas = importar_y_resolver_examen_pdf(texto_ex, temas)

                    if not resueltas:
                        st.error("No se pudieron extraer preguntas válidas de ese archivo.")
                    else:
                        mapa_tema_por_num = {int(t["numero_tema"]): t for t in temas}
                        tema_defecto = temas[0]
                        preguntas_para_jugar = []

                        for r in resueltas:
                            t_obj = mapa_tema_por_num.get(
                                int(r.get("numero_tema", tema_defecto["numero_tema"])),
                                tema_defecto,
                            )
                            ids_guardados = guardar_preguntas(t_obj["id"], [r])
                            p_item = dict(r)
                            if ids_guardados:
                                p_item["id"] = ids_guardados[0]
                            p_item["tema_id"] = t_obj["id"]
                            p_item["numero_tema"] = t_obj["numero_tema"]
                            p_item["titulo_tema"] = t_obj["titulo"]
                            preguntas_para_jugar.append(p_item)

                        st.session_state["ultimo_examen_importado"] = preguntas_para_jugar
                        st.session_state["ultimo_examen_nombre"] = archivo_examen.name
                        st.success(
                            f"Se guardaron {len(preguntas_para_jugar)} preguntas en el banco (sin duplicados). Ya puedes contestarlas o hacerlas en test."
                        )
                        st.rerun()
                except Exception as exc:
                    st.error(f"Error al importar el examen: {exc}")

        if st.session_state.get("ultimo_examen_importado"):
            preguntas_imp = st.session_state["ultimo_examen_importado"]
            nombre_imp = st.session_state.get("ultimo_examen_nombre", "Examen importado")
            st.markdown("---")
            if st.button(
                f"📝 Contestar ahora este examen en modo test ({len(preguntas_imp)} preguntas)",
                type="primary",
                key="btn_jugar_examen_importado",
                use_container_width=True,
            ):
                copia_imp = [dict(q) for q in preguntas_imp]
                random.shuffle(copia_imp)
                st.session_state["examen_preguntas"] = copia_imp
                st.session_state["examen_modo"] = "Examen importado"
                st.session_state["examen_temas_label"] = nombre_imp
                st.session_state["examen_penalizacion"] = PENALIZACION_DEFAULT
                st.session_state["examen_estilo_correccion"] = "Al entregar examen"
                st.session_state["examen_corregido"] = False
                st.session_state["examen_resultado"] = None
                st.session_state["examen_num"] = st.session_state.get("examen_num", 0) + 1
                st.toast("Examen cargado en la pestaña 'Exámenes Tipo Test'. ¡Ve allí a responderlo!")

            solo_baja = st.checkbox(
                "Mostrar solo marcadas como ⚠️ Revisar",
                value=False,
                key="chk_solo_baja_confianza",
            )
            st.markdown("**Resumen guardado en el banco (también disponible en 'Banco guardado'):**")
            for idx, q in enumerate(preguntas_imp, start=1):
                if solo_baja and not q.get("baja_confianza"):
                    continue
                alerta = " · ⚠️ Revisar" if q.get("baja_confianza") else ""
                st.markdown(
                    f"**{idx}. {q['enunciado']}** → Respuesta: **{q['respuesta_correcta']}** (Tema {q['numero_tema']}{alerta})"
                )
                st.markdown(_formatear_explicacion_markdown(q.get("explicacion", "")))
        st.markdown("</div>", unsafe_allow_html=True)

    with col_der:
        st.markdown('<div class="panel-card">', unsafe_allow_html=True)
        st.markdown("#### Gestionar tema y documentos")
        if not temas:
            st.info("Aún no tienes temas cargados.")
        else:
            sel_label = st.selectbox(
                "Selecciona un tema", list(mapa_temas.keys()), key="gestion_tema_sel"
            )
            t_act = mapa_temas[sel_label]
            p_info = mapa_pct_tema.get(t_act["id"], {})
            docs = listar_documentos_tema(t_act["id"])

            st.metric(
                "Porcentaje de dominio del tema",
                f"{p_info.get('pct_dominio', 0.0)}%",
                delta=f"{p_info.get('pct_acierto', 0.0)}% acierto",
            )

            with st.expander("✏️ Editar datos del tema (número, bloque o título)", expanded=False):
                with st.form(f"form_editar_tema_{t_act['id']}"):
                    c_ed1, c_ed2 = st.columns([1, 2])
                    with c_ed1:
                        edit_num = st.number_input(
                            "Número de tema",
                            min_value=1,
                            step=1,
                            value=int(t_act["numero_tema"]),
                            key=f"edit_num_{t_act['id']}",
                        )
                    with c_ed2:
                        edit_bloque = st.text_input(
                            "Bloque",
                            value=str(t_act["bloque"]),
                            key=f"edit_bloque_{t_act['id']}",
                        )
                    edit_titulo = st.text_input(
                        "Título del tema",
                        value=str(t_act["titulo"]),
                        key=f"edit_titulo_{t_act['id']}",
                    )
                    guardar_edicion = st.form_submit_button("💾 Guardar cambios del tema")

                if guardar_edicion:
                    if not edit_titulo.strip():
                        st.error("El título del tema no puede quedar vacío.")
                    else:
                        actualizar_tema(
                            tema_id=t_act["id"],
                            numero_tema=int(edit_num),
                            bloque=edit_bloque.strip() or "General",
                            titulo=edit_titulo.strip(),
                        )
                        st.success("Tema actualizado correctamente.")
                        st.rerun()

            st.markdown("**Documentos vinculados al tema**")
            if not docs:
                st.caption("Este tema aún no tiene documentos individuales registrados.")
            else:
                for d in docs:
                    col_d1, col_d2, col_d3 = st.columns([3.2, 1.5, 0.8])
                    with col_d1:
                        st.markdown(f"📄 **{d['nombre_archivo']}**")
                    with col_d2:
                        fecha_corta = str(d.get("fecha_subida", ""))[:16].replace("T", " ")
                        st.caption(f"{d.get('caracteres', 0)} car. · {fecha_corta}")
                    with col_d3:
                        if st.button(
                            "🗑️",
                            key=f"del_doc_{t_act['id']}_{d['id']}",
                            help=f"Eliminar {d['nombre_archivo']}",
                        ):
                            eliminar_documento_tema(d["id"], t_act["id"])
                            st.toast(f"Documento '{d['nombre_archivo']}' eliminado.")
                            st.rerun()

            st.markdown("---")
            nuevos = st.file_uploader(
                "Añadir más documentos a este tema",
                type=["pdf", "docx", "odt", "pptx"],
                accept_multiple_files=True,
                key=f"mas_docs_{t_act['id']}",
            )
            if st.button("➕ Añadir archivos", key=f"btn_mas_docs_{t_act['id']}"):
                if not nuevos:
                    st.warning("Selecciona al menos un archivo.")
                else:
                    extraidos = []
                    for f in nuevos:
                        txt = extraer_texto_documento(f)
                        if txt:
                            extraidos.append(
                                {"nombre_archivo": f.name, "contenido_texto": txt}
                            )
                    if extraidos:
                        agregar_documentos_a_tema(t_act["id"], extraidos)
                        st.success(f"Añadidos {len(extraidos)} archivo(s).")
                        st.rerun()

            with st.expander("🗑️ Zona peligrosa · Eliminar tema completo", expanded=False):
                st.warning(
                    "Al borrar el tema se eliminarán también sus documentos y preguntas guardadas."
                )
                if st.button(
                    f"Eliminar T{t_act['numero_tema']} · {t_act['titulo']}",
                    key=f"btn_del_tema_{t_act['id']}",
                ):
                    eliminar_tema(t_act["id"])
                    st.success("Tema eliminado.")
                    st.rerun()
        st.markdown("</div>", unsafe_allow_html=True)

    st.markdown('<div class="panel-card">', unsafe_allow_html=True)
    st.markdown("#### Visor y editor del banco de preguntas")
    if not temas:
        st.info("Sube un tema y genera o importa preguntas para gestionarlas aquí.")
    else:
        opciones_filtro_tema = ["Todos los temas"] + list(mapa_temas.keys())
        col_f1, col_f2, col_f3 = st.columns([1.6, 1.2, 1.6])

        with col_f1:
            filtro_tema_lbl = st.selectbox(
                "Tema", opciones_filtro_tema, key="visor_filtro_tema"
            )
        with col_f2:
            filtro_estado = st.selectbox(
                "Estado",
                ["Todas", "Con fallos", "Sin fallos", "Nunca acertadas", "Con nota"],
                key="visor_filtro_estado",
            )
        with col_f3:
            texto_buscar = st.text_input(
                "Buscar en enunciado, opciones o notas",
                placeholder="Ej. plazo, recurso, artículo...",
                key="visor_buscar_texto",
            )

        ids_consulta = (
            [t["id"] for t in temas]
            if filtro_tema_lbl == "Todos los temas"
            else [mapa_temas[filtro_tema_lbl]["id"]]
        )
        preguntas_banco = listar_preguntas_temas(ids_consulta, solo_falladas=False)

        if filtro_estado == "Con fallos":
            preguntas_banco = [
                p for p in preguntas_banco if int(p.get("veces_fallada", 0)) > 0
            ]
        elif filtro_estado == "Sin fallos":
            preguntas_banco = [
                p for p in preguntas_banco if int(p.get("veces_fallada", 0)) == 0
            ]
        elif filtro_estado == "Nunca acertadas":
            preguntas_banco = [
                p for p in preguntas_banco if int(p.get("veces_acertada", 0)) == 0
            ]
        elif filtro_estado == "Con nota":
            preguntas_banco = [
                p for p in preguntas_banco if str(p.get("nota_personal") or "").strip()
            ]

        busq = (texto_buscar or "").strip().lower()
        if busq:
            preguntas_banco = [
                p
                for p in preguntas_banco
                if busq
                in " ".join(
                    [
                        str(p.get("enunciado", "")),
                        str(p.get("opcion_a", "")),
                        str(p.get("opcion_b", "")),
                        str(p.get("opcion_c", "")),
                        str(p.get("opcion_d", "")),
                        str(p.get("explicacion", "")),
                        str(p.get("nota_personal", "")),
                    ]
                ).lower()
            ]

        st.caption(f"Mostrando {len(preguntas_banco)} pregunta(s) del banco.")

        for p in preguntas_banco[:30]:
            pid = int(p["id"])
            ac_p = int(p.get("veces_acertada", 0))
            fa_p = int(p.get("veces_fallada", 0))
            nota_actual = str(p.get("nota_personal") or "")
            marca_nota = " · 📝 Nota" if nota_actual.strip() else ""
            resumen_p = (
                f"T{p.get('numero_tema', '')} · [{p.get('respuesta_correcta', 'A')}] "
                f"{p.get('enunciado', '')[:95]} ({ac_p}✓ / {fa_p}✗{marca_nota})"
            )
            with st.expander(resumen_p, expanded=False):
                with st.form(f"form_editar_preg_{pid}"):
                    ed_enun = st.text_area(
                        "Enunciado",
                        value=str(p.get("enunciado", "")),
                        key=f"ed_enun_{pid}",
                    )
                    c_op1, c_op2 = st.columns(2)
                    with c_op1:
                        ed_a = st.text_input(
                            "Opción A",
                            value=str(p.get("opcion_a", "")),
                            key=f"ed_a_{pid}",
                        )
                        ed_c = st.text_input(
                            "Opción C",
                            value=str(p.get("opcion_c", "")),
                            key=f"ed_c_{pid}",
                        )
                    with c_op2:
                        ed_b = st.text_input(
                            "Opción B",
                            value=str(p.get("opcion_b", "")),
                            key=f"ed_b_{pid}",
                        )
                        ed_d = st.text_input(
                            "Opción D",
                            value=str(p.get("opcion_d", "")),
                            key=f"ed_d_{pid}",
                        )

                    clave_actual = str(p.get("respuesta_correcta", "A")).upper().strip()
                    idx_clave = (
                        ["A", "B", "C", "D"].index(clave_actual)
                        if clave_actual in ["A", "B", "C", "D"]
                        else 0
                    )
                    ed_clave = st.selectbox(
                        "Respuesta correcta",
                        ["A", "B", "C", "D"],
                        index=idx_clave,
                        key=f"ed_clave_{pid}",
                    )
                    ed_exp = st.text_area(
                        "Explicación",
                        value=str(p.get("explicacion", "")),
                        key=f"ed_exp_{pid}",
                    )
                    ed_nota = st.text_area(
                        "Nota personal (artículo, regla mnemotécnica o criterio)",
                        value=nota_actual,
                        placeholder="Ej. Art. 122.1 Ley 39/2015: 1 mes si el acto es expreso.",
                        key=f"ed_nota_{pid}",
                    )
                    guardar_p = st.form_submit_button("💾 Guardar cambios")

                if guardar_p:
                    actualizar_pregunta(
                        pregunta_id=pid,
                        enunciado=ed_enun,
                        opcion_a=ed_a,
                        opcion_b=ed_b,
                        opcion_c=ed_c,
                        opcion_d=ed_d,
                        respuesta_correcta=ed_clave,
                        explicacion=ed_exp,
                        nota_personal=ed_nota,
                    )
                    actualizar_nota_pregunta(pid, ed_nota)
                    st.success("Pregunta y nota personal guardadas en el banco.")
                    st.rerun()

                c_ref1, c_ref2, c_ref3 = st.columns([2.2, 1.5, 1.3])
                with c_ref1:
                    enfoque_ia = st.selectbox(
                        "Enfoque de mejora con IA",
                        [
                            "Pulir estilo examen oficial y opciones",
                            "Recalcular y detallar explicación en 3 líneas",
                            "Aumentar exigencia con matiz de plazos/órganos/excepciones",
                        ],
                        key=f"enfoque_ia_{pid}",
                        label_visibility="collapsed",
                    )
                with c_ref2:
                    if st.button("✨ Refinar con IA", key=f"btn_refinar_ia_{pid}"):
                        try:
                            tema_obj = next(
                                (t for t in temas if int(t["id"]) == int(p.get("tema_id", 0))),
                                None,
                            )
                            ctx_tema = tema_obj.get("texto_completo", "") if tema_obj else ""
                            with st.spinner("Refinando pregunta y explicación..."):
                                mejorada = refinar_pregunta_con_ia(
                                    p, contexto_tema=ctx_tema, enfoque=enfoque_ia
                                )
                            actualizar_pregunta(
                                pregunta_id=pid,
                                enunciado=mejorada["enunciado"],
                                opcion_a=mejorada["opcion_a"],
                                opcion_b=mejorada["opcion_b"],
                                opcion_c=mejorada["opcion_c"],
                                opcion_d=mejorada["opcion_d"],
                                respuesta_correcta=mejorada["respuesta_correcta"],
                                explicacion=mejorada["explicacion"],
                                nota_personal=nota_actual,
                            )
                            st.success("Pregunta refinada y guardada en el banco.")
                            st.rerun()
                        except Exception as exc:
                            st.error(f"No se pudo refinar la pregunta: {exc}")
                with c_ref3:
                    if st.button(
                        "🗑️ Eliminar",
                        key=f"visor_del_preg_{pid}",
                    ):
                        eliminar_pregunta(pid)
                        st.toast("Pregunta eliminada del banco.")
                        st.rerun()

        if len(preguntas_banco) > 30:
            st.caption(
                "Se muestran las primeras 30 coincidencias; afina el tema o el buscador para ver el resto."
            )
    st.markdown("</div>", unsafe_allow_html=True)

# ---------------------------------------------------------------------------
# PESTAÑA 3: PORCENTAJES E HISTORIAL
# ---------------------------------------------------------------------------
with tab_stats:
    st.markdown("### Resumen por bloque (prioridad de repaso)")
    if not stats["detalle_temas"]:
        st.info("Sube temas y haz exámenes para ver el resumen por bloque.")
    else:
        resumen_bloques = _construir_resumen_bloques(stats["detalle_temas"], temas)
        for b in resumen_bloques:
            pct_b = b["pct_dominio"]
            if pct_b >= 70:
                pill_cls_b = "pill-ok"
                pill_txt_b = f"Sólido · {pct_b}%"
            elif pct_b >= 40:
                pill_cls_b = "pill-mid"
                pill_txt_b = f"En progreso · {pct_b}%"
            else:
                pill_cls_b = "pill-low"
                pill_txt_b = f"A reforzar · {pct_b}%"

            st.markdown('<div class="tema-row">', unsafe_allow_html=True)
            cb1, cb2, cb3 = st.columns([3.2, 2.2, 1.2])
            with cb1:
                st.markdown(
                    f"**{b['bloque']}** ({b['temas']} tema(s)) &nbsp; "
                    f"<span class='{pill_cls_b}'>{pill_txt_b}</span>",
                    unsafe_allow_html=True,
                )
                st.progress(min(max(pct_b / 100.0, 0.0), 1.0))
            with cb2:
                st.caption(
                    f"Acierto: **{b['pct_acierto']}%** · Fallos: **{b['fallos']}** ({b['aciertos']} bien)"
                )
            with cb3:
                st.caption(f"Banco: **{b['banco_preguntas']}** preg.")
            st.markdown("</div>", unsafe_allow_html=True)

        st.dataframe(
            [
                {
                    "Bloque": b["bloque"],
                    "Temas": b["temas"],
                    "% Dominio medio": b["pct_dominio"],
                    "% Acierto": b["pct_acierto"],
                    "Fallos": b["fallos"],
                    "Aciertos": b["aciertos"],
                    "Banco": b["banco_preguntas"],
                }
                for b in resumen_bloques
            ],
            use_container_width=True,
            hide_index=True,
        )

    st.markdown("### Porcentaje de dominio por tema")
    if not stats["detalle_temas"]:
        st.info("Sube temas y haz exámenes para ver los porcentajes por tema.")
    else:
        for d in stats["detalle_temas"]:
            pct = d["pct_dominio"]
            if pct >= 70:
                pill_cls = "pill-ok"
                pill_txt = f"Sólido · {pct}%"
            elif pct >= 40:
                pill_cls = "pill-mid"
                pill_txt = f"En progreso · {pct}%"
            else:
                pill_cls = "pill-low"
                pill_txt = f"A reforzar · {pct}%"

            st.markdown('<div class="tema-row">', unsafe_allow_html=True)
            c_t1, c_t2, c_t3 = st.columns([3.2, 2, 1])
            with c_t1:
                st.markdown(
                    f"**T{d['numero_tema']} · {d['titulo']}** &nbsp; "
                    f"<span class='{pill_cls}'>{pill_txt}</span>",
                    unsafe_allow_html=True,
                )
                st.progress(min(max(pct / 100.0, 0.0), 1.0))
            with c_t2:
                st.caption(
                    f"Acierto: **{d['pct_acierto']}%** ({d['aciertos']} bien / {d['fallos']} mal)"
                )
            with c_t3:
                st.caption(f"Banco: **{d['banco_preguntas']}** preg.")
            st.markdown("</div>", unsafe_allow_html=True)

    st.markdown("### Historial de exámenes")
    historial = listar_historial_tests()
    if not historial:
        st.info("Aún no has completado ningún examen.")
    else:
        st.dataframe(historial, use_container_width=True, hide_index=True)