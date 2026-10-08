"""Constantes canónicas del sistema guardia_tic.

Este módulo NO debe contener lógica. Solo nombres estables compartidos
entre `core/`, `video_pipeline/`, `ai_clients/`, `backend/` y la HMI.

Todo cambio aquí impacta el contrato observable del sistema, por lo que
debe revisarse contra `ARCHITECTURE_GUIDE.md` antes de modificarlo.
"""

from __future__ import annotations


# ---------------------------------------------------------------------------
# Identidad de la aplicación
# ---------------------------------------------------------------------------

APP_NAME: str = "guardia_tic"
APP_DISPLAY_NAME: str = "Guardia TIC"
APP_SUBTITLE: str = "Reconocimiento semántico de incidentes de seguridad"

# Incrementar al cambiar CSS/JS de la HMI para invalidar caché del navegador.
HMI_ASSET_REV: str = "20260711f"

MODEL_DISPLAY_NAMES: dict[str, str] = {
    "gemini": "Gemini",
    "local_vlm": "Qwen2.5-VL local",
    "local": "Qwen2.5-VL local",
}


# ---------------------------------------------------------------------------
# Estados visibles de la HMI
# ---------------------------------------------------------------------------

UI_IDLE: str = "idle"
UI_LOADING: str = "loading"
UI_SUCCESS: str = "success"
UI_ERROR: str = "error"

UI_STATES: tuple[str, ...] = (UI_IDLE, UI_LOADING, UI_SUCCESS, UI_ERROR)


# ---------------------------------------------------------------------------
# Validación humana del operador (persistida en pipeline_metadata)
# ---------------------------------------------------------------------------

OPERATOR_VALIDATION_PENDING: str = "pending"
OPERATOR_VALIDATION_CONFIRMED: str = "confirmed"
OPERATOR_VALIDATION_FALSE_ALARM: str = "false_alarm"
OPERATOR_VALIDATION_AMBIGUOUS: str = "ambiguous"

OPERATOR_VALIDATIONS: tuple[str, ...] = (
    OPERATOR_VALIDATION_PENDING,
    OPERATOR_VALIDATION_CONFIRMED,
    OPERATOR_VALIDATION_FALSE_ALARM,
    OPERATOR_VALIDATION_AMBIGUOUS,
)


# ---------------------------------------------------------------------------
# Claves canónicas del JSON final entregado al frontend
#
# El contrato oficial está definido en `ARCHITECTURE_GUIDE.md` §5 y debe
# permanecer estable entre Gemini y el futuro VLM local.
# ---------------------------------------------------------------------------

JSON_KEY_CATEGORY: str = "category"
JSON_KEY_CATEGORY_SLUG: str = "category_slug"
JSON_KEY_CATEGORIA_PROBABLE: str = "categoria_probable"
JSON_KEY_CATEGORIA_NORMALIZADA: str = "categoria_normalizada"
JSON_KEY_CONFIANZA: str = "confianza"
JSON_KEY_JUSTIFICACION_BREVE: str = "justificacion_breve"
JSON_KEY_EVIDENCIAS_CLAVE: str = "evidencias_clave"
JSON_KEY_NORMALIZATION_CORRECTED: str = "normalization_corrected"
JSON_KEY_NORMALIZATION_REASON: str = "normalization_reason"
JSON_KEY_TRIGGER_FRAME_INDEX: str = "trigger_frame_index"
JSON_KEY_BEFORE: str = "before"
JSON_KEY_DURING: str = "during"
JSON_KEY_AFTER: str = "after"
JSON_KEY_EVIDENCES: str = "evidences"

# Análisis estructurado v5.1 compacto (no se exponen en la HMI final).
JSON_KEY_SENALES: str = "senales"
JSON_KEY_PUNT: str = "punt"
# Alias legacy (solo lectura en normalize_gemini_raw_payload).
JSON_KEY_SENALES_OBSERVADAS: str = "senales_observadas"
JSON_KEY_PUNTUACION_CLASES: str = "puntuacion_clases"
JSON_KEY_ARBITRAJE_FINAL: str = "arbitraje_final"

# Orden de ``punt``: incendios, accidentes, incidentes peatonales, sin incidentes catalogizados.
PUNT_ARRAY_ORDER_LABEL: str = (
    "[incendios, accidentes de transito, incidentes peatonales, sin incidentes catalogizados]"
)

# Etiquetas literales en el mismo orden que ``punt`` (taxonomía v2, longitud 4).
PUNT_V2_CLASS_LABELS: tuple[str, ...] = (
    "incendios",
    "accidentes de transito",
    "incidentes peatonales",
    "sin incidentes catalogizados",
)

# Claves mínimas que Gemini debe devolver (antes de normalización).
GEMINI_RAW_OUTPUT_KEYS: tuple[str, ...] = (
    JSON_KEY_SENALES,
    JSON_KEY_PUNT,
    JSON_KEY_CATEGORIA_PROBABLE,
    JSON_KEY_CATEGORIA_NORMALIZADA,
    JSON_KEY_CONFIANZA,
    JSON_KEY_JUSTIFICACION_BREVE,
    JSON_KEY_EVIDENCIAS_CLAVE,
    JSON_KEY_TRIGGER_FRAME_INDEX,
)

# Opcionales en crudo (el normalizer rellena before/during/after si faltan).
GEMINI_RAW_OUTPUT_OPTIONAL_KEYS: tuple[str, ...] = (
    JSON_KEY_BEFORE,
    JSON_KEY_DURING,
    JSON_KEY_AFTER,
)

REQUIRED_OUTPUT_KEYS: tuple[str, ...] = (
    JSON_KEY_CATEGORY,
    JSON_KEY_CATEGORY_SLUG,
    JSON_KEY_CATEGORIA_PROBABLE,
    JSON_KEY_CATEGORIA_NORMALIZADA,
    JSON_KEY_CONFIANZA,
    JSON_KEY_JUSTIFICACION_BREVE,
    JSON_KEY_NORMALIZATION_CORRECTED,
    JSON_KEY_TRIGGER_FRAME_INDEX,
    JSON_KEY_BEFORE,
    JSON_KEY_DURING,
    JSON_KEY_AFTER,
    JSON_KEY_EVIDENCES,
    JSON_KEY_EVIDENCIAS_CLAVE,
)


# ---------------------------------------------------------------------------
# Etiquetas visibles de la HMI del operador
# ---------------------------------------------------------------------------

LABEL_PROCESS_BUTTON: str = "Procesar clip"
LABEL_CONFIRM_EVENT: str = "Confirmar incidente"
LABEL_SILENCE_ALARM: str = "Silenciar alarma"
LABEL_SELECT_CLIP: str = "Seleccionar clip"
LABEL_SELECT_N: str = "Cantidad de fotogramas (N)"
LABEL_BACKEND_STATUS: str = "Estado del backend"
LABEL_TRIGGER_FRAME: str = "Frame disparador"
LABEL_CATEGORY: str = "Categoría"
LABEL_BEFORE: str = "Antes"
LABEL_DURING: str = "Durante"
LABEL_AFTER: str = "Después"
LABEL_EVIDENCES: str = "Evidencias"


# ---------------------------------------------------------------------------
# Estrategias de selección de frames (flujo óptico)
# ---------------------------------------------------------------------------

FRAME_SELECTION_STRATEGY_AUFM_GLOBAL: str = "aufm_global"
FRAME_SELECTION_STRATEGY_AUFM_EQUAL_WINDOWS: str = "aufm_equal_windows"
FRAME_SELECTION_STRATEGY_DEFAULT: str = FRAME_SELECTION_STRATEGY_AUFM_GLOBAL

FRAME_SELECTION_STRATEGY_IDS: tuple[str, ...] = (
    FRAME_SELECTION_STRATEGY_AUFM_GLOBAL,
    FRAME_SELECTION_STRATEGY_AUFM_EQUAL_WINDOWS,
)

FRAME_SELECTION_STRATEGY_LABELS: dict[str, str] = {
    FRAME_SELECTION_STRATEGY_AUFM_GLOBAL: "AUFM global (δ + separación)",
    FRAME_SELECTION_STRATEGY_AUFM_EQUAL_WINDOWS: "Ventanas iguales (max δ)",
}

FRAME_SELECTION_STRATEGY_STORAGE: dict[str, str] = {
    FRAME_SELECTION_STRATEGY_AUFM_GLOBAL: (
        "dense_optical_flow_farneback_aufm_theta_delta_rank"
    ),
    FRAME_SELECTION_STRATEGY_AUFM_EQUAL_WINDOWS: (
        "dense_optical_flow_farneback_aufm_theta_delta_equal_windows"
    ),
}

# Variante de lote: reanálisis de fallos con ventanas iguales.
LOT_VARIANT_AUFM_EQUAL_WINDOWS: str = FRAME_SELECTION_STRATEGY_AUFM_EQUAL_WINDOWS
LOT_VARIANT_BASELINE: str = "baseline"

# Lotes Gemini 3.x elegibles para reanálisis de fallos (model_name en results.json).
GEMINI3_MODEL_NAME_MARKERS: tuple[str, ...] = ("gemini-3",)
