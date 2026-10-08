"""Construcción de prompts versionados para el análisis del collage."""

from __future__ import annotations

from typing import Final

from config.constants import (
    JSON_KEY_CATEGORIA_NORMALIZADA,
    JSON_KEY_CATEGORIA_PROBABLE,
    JSON_KEY_CONFIANZA,
    JSON_KEY_EVIDENCIAS_CLAVE,
    JSON_KEY_JUSTIFICACION_BREVE,
    JSON_KEY_PUNT,
    JSON_KEY_SENALES,
    JSON_KEY_TRIGGER_FRAME_INDEX,
    PUNT_ARRAY_ORDER_LABEL,
)
from core.category_catalog import CLOSED_CATEGORY_LABELS_ES


PROMPT_VERSION: Final[str] = "v5-incidentes-4clases-gemini31"
"""Taxonomía v2 (4 incidentes) + Gemini 3.1 Pro Preview + JSON compacto (senales + punt)."""

PROMPT_VERSION_OLLAMA: Final[str] = "v5-incidentes-4clases-ollama"
"""Ollama v4.6: post-proceso + modo unificado (1 llamada, tipo Gemini) recomendado para lote local."""

PROMPT_VERSION_OLLAMA_TWO_STAGE: Final[str] = "v4.6-ollama-hybrid-two-stage"
"""Alias documental: misma lógica v4.6 con dos llamadas Ollama."""

PROMPT_VERSION_OLLAMA_32B: Final[str] = "v4.7-ollama-32b-unified"
"""Ollama VLM grande (32B): una llamada con narrativa before/during/after y anti-indeterminada."""

PROMPT_VERSION_VLLM: Final[str] = "v5-incidentes-4clases-vllm72b-v3"
"""Gemini v5 + anexo visual VLLM (misma taxonomía cerrada)."""

_VLLM_VISUAL_ADDENDUM_V1: Final[str] = """
ANEXO CALIBRACIÓN VLLM (misma taxonomía — no añadas etiquetas nuevas)

1) destello vs incendios vs tránsito
- destello:true con vehículos dañados, volcados, frenazo o impacto visible → colision:true y
  categoria_normalizada "accidentes de transito" (NO "incendios").
- "incendios" EXIGE llamas:true o humo denso de combustión en propagación (≥2 fotogramas).
  Destello aislado sin llamas sostenidas → NO incendios.

2) accidentes de transito (prioridad si hay vehículos)
- Si cualquier fotograma muestra choque, atropello, moto/auto caído, daños por impacto o
  colisión aunque luego la escena parezca calmada → colision:true, punt[1]≥2, clase
  "accidentes de transito".
- No uses "sin incidentes catalogizados" si colision=true o hay daño vehicular claro.

3) sin incidentes catalogizados
- Solo si TODA la secuencia es rutinaria: sin choque, sin fuego protagonista, sin arma,
  sin sustracción ni pelea visible.

4) punt obligatorio
- Al menos un valor en punt debe ser ≥2 para la clase elegida; el máximo de punt define
  categoria_normalizada (coherente con senales).

EJEMPLO choque con destello (estructura, NO copies texto):
{"senales":{"colision":true,"llamas":false,"arma":false,"sustraccion":false,"golpes":false,"destello":true},
 "punt":[0,3,0,0],"categoria_normalizada":"accidentes de transito","confianza":0.9,"trigger_frame_index":3}
"""

_VLLM_VISUAL_ADDENDUM_V2: Final[str] = _VLLM_VISUAL_ADDENDUM_V1 + """
REFUERZO V2 (prioridad máxima sobre narrativa)

- incidentes peatonales: persona con arma de fuego, gesto de disparo, forcejeo, robo o asalto visible
  → arma:true o golpes:true; punt[2]≥2. NO clasifiques Shooting/Fighting/Robbery como normal.
- incendios: humo/llamas en combustión (Arson). Chispa de impacto vehicular SIN llamas → accidentes de transito.
- accidentes de transito: vehículo volcado, frenazo con impacto, moto en suelo, humo de NEUMÁTICO sin llamas
  en cabina → colision:true, NO incendios.
- sin incidentes catalogizados: prohibido si hay arma, choque, llamas protagonistas o asalto en cualquier celda.
"""

_VLLM_VISUAL_ADDENDUM_V3: Final[str] = _VLLM_VISUAL_ADDENDUM_V2 + """
REFUERZO V3 (inspección celda a celda — misma taxonomía v5)

1) Revisa TODAS las celdas numeradas (1..N). El incidente puede durar 1–2 fotogramas.
2) Niebla, polvo o baja visibilidad NO implican "sin incidentes"; busca choque, fuego o arma igualmente.
3) accidentes de transito: vía con autos/motos; impacto, frenazo brusco, vehículo detenido en ángulo anómalo,
   peatón atropellado, humo de goma o chispa tras choque → colision:true, llamas:false salvo combustión en cabina.
4) incendios: llamas/humo en combustión sostenida (≥2 celdas), propagación en suelo/edificio/vegetación;
   ignición intencional junto a estructura. Chispa breve solo por impacto vehicular → accidentes de transito.
5) incidentes peatonales: figura con arma, gesto de apuntar/disparar, gente corriendo/aguachada, forcejeo o robo.
   Estacionamiento con actividad tensa y postura defensiva → NO normal.
6) sin incidentes catalogizados: solo si en TODAS las celdas no hay choque, fuego protagonista, arma ni asalto.
7) Coherencia: categoria_normalizada debe coincidir con el máximo de punt y con senales (no punt[3]=3 si hay colision).
"""


_OFFICIAL_LAYOUTS: Final[dict[int, str]] = {
    3: "1 fila x 3 columnas",
    6: "2 filas x 3 columnas",
    9: "3 filas x 3 columnas",
}

_N_FRAME_HINTS: Final[dict[int, str]] = {
    3: (
        "Solo 3 fotogramas: decide la clase ANTES de narrar. Con pocos frames, no uses "
        "'robos' por forcejeo si la acción principal es disparo, arma visible o destello."
    ),
    6: (
        "6 fotogramas: revisa toda la secuencia antes de fijar la clase. Es el N recomendado "
        "para desambiguar incidentes peatonales vs tránsito vs incendio."
    ),
    9: (
        "9 fotogramas: contrasta before/during/after; la clase se fija en el pico del evento, "
        "no en actividad secundaria al fondo."
    ),
}

_CLASS_FIRST_PROTOCOL: Final[str] = """
PROTOCOLO OBLIGATORIO (orden estricto — no lo inviertas)
1) Observa el collage completo.
2) Completa ``senales`` (6 booleanos) según lo que veas.
3) Completa ``punt`` (array[4] enteros 0–3) en el orden del catálogo.
4) Elige UNA SOLA clase del catálogo cerrado (acción principal visible).
5) Escribe categoria_normalizada copiando LITERALMENTE esa etiqueta (sin sinónimos ni inglés).
6) Completa categoria_probable, confianza, justificacion_breve y evidencias_clave COHERENTES con la clase.
7) La narrativa NO puede cambiar la clase. Si la narrativa contradice la clase, corrige la narrativa.
"""

_DISAMBIGUATION_GUIDE: Final[str] = """
REGLAS DE DESAMBIGUACIÓN (incidente de seguridad principal)

A) incidentes peatonales (agrupa disparos, peleas y robos del dataset UCF)
- Clasifica aquí si hay: arma/disparo, forcejeo violento, sustracción/arrebato, asalto a persona o comercio.
- NO uses etiquetas separadas de disparos/peleas/robos: si encaja en cualquiera de esas tres → incidentes peatonales.

B) incendios
- Llamas sostenidas, combustión o humo denso de fuego en propagación (Arson).
- Destello de combustión sin arma → incendios, NO incidentes peatonales.

C) accidentes de transito
- Colisión, choque, atropello; vehículos protagonistas. Destello por IMPACTO sin arma → accidentes de transito.

D) sin incidentes catalogizados
- Escena rutinaria CCTV: peatones/vehículos sin agresión, sin fuego protagonista, sin choque claro.
- Si no hay evidencia mínima de incidente → sin incidentes catalogizados (no indeterminada por duda leve).

E) indeterminada
- Solo si la imagen es ilegible o no hay personas/vehículos discernibles.
"""

_STRUCTURED_EXAMPLE: Final[str] = """
EJEMPLO JSON v5.1 (NO copies texto; solo estructura):
{"senales":{"colision":false,"llamas":true,"arma":false,"sustraccion":false,"golpes":false,"destello":true},"punt":[3,0,0,0],"categoria_probable":"combustion","categoria_normalizada":"incendios","confianza":0.88,"justificacion_breve":"Llamas y humo; destello sin arma.","evidencias_clave":["f2:llamas","f3:humo"],"trigger_frame_index":2}
"""

_OLLAMA_DISAMBIGUATION_COMPACT: Final[str] = """
DESAMBIGUACIÓN (4 incidentes de seguridad)
A) incidentes peatonales: disparo, pelea o robo visible → incidentes peatonales (arma/sustraccion/golpes).
B) incendios: llamas/combustión sostenida → llamas:true.
C) accidentes de transito: choque vehicular protagonista → colision:true.
D) sin incidentes catalogizados: escena rutinaria sin incidente claro.
"""

_OLLAMA_EXAMPLE_PEATONAL: Final[str] = """
EJEMPLO incidentes peatonales (estructura):
{"senales":{"colision":false,"llamas":false,"arma":true,"sustraccion":false,"golpes":false,"destello":false},"punt":[0,0,3,0],"categoria_normalizada":"incidentes peatonales","confianza":0.9,"trigger_frame_index":5}
"""

_OLLAMA_EXAMPLE_INCENDIO: Final[str] = """
EJEMPLO incendios (estructura):
{"senales":{"colision":false,"llamas":true,"arma":false,"sustraccion":false,"golpes":false,"destello":true},"punt":[3,0,0,0],"categoria_normalizada":"incendios","confianza":0.85,"trigger_frame_index":3}
"""

_OLLAMA_EXAMPLE_NORMAL: Final[str] = """
EJEMPLO sin incidentes catalogizados (estructura):
{"senales":{"colision":false,"llamas":false,"arma":false,"sustraccion":false,"golpes":false,"destello":false},"punt":[0,0,0,1],"categoria_normalizada":"sin incidentes catalogizados","confianza":0.8,"trigger_frame_index":2}
"""


def _describe_layout(n_frames: int) -> str:
    return _OFFICIAL_LAYOUTS.get(n_frames, f"{n_frames} celdas en grilla")


def _n_frame_hint(n_frames: int) -> str:
    return _N_FRAME_HINTS.get(n_frames, _N_FRAME_HINTS[9])


def build_ollama_classify_prompt(n_frames: int) -> str:
    """Etapa 1 Ollama: clasificación híbrida (protocolo v4.3 + ejemplos disparo/incendio)."""
    layout = _describe_layout(n_frames)
    catalog = ", ".join(f'"{label}"' for label in CLOSED_CATEGORY_LABELS_ES)
    n_hint = _n_frame_hint(n_frames)

    return f"""Clasificador CCTV UCF. Collage {n_frames} celdas ({layout}), lectura 1→{n_frames} (antiguo→reciente).
{n_hint}

CATÁLOGO (categoria_normalizada = copia LITERAL de UNA etiqueta):
{catalog}, o "indeterminada".

PROTOCOLO
1) Observa TODAS las celdas. 2) Completa senales (6 bool). 3) Completa punt (4 enteros 0-3; NO todos cero).
4) Elige UNA clase del catálogo coherente con senales y el máximo de punt. 5) trigger_frame_index = pico del incidente.

{_OLLAMA_DISAMBIGUATION_COMPACT}

INDETERMINADA: solo si la imagen es ilegible o no hay personas/vehículos/acto visible.
PROHIBIDO usar "indeterminada" por duda leve. Disparo/pelea/robo → incidentes peatonales.
Llamas sostenidas → incendios. Choque vehicular → accidentes de transito. Escena rutinaria → sin incidentes catalogizados.

punt: enteros 0-3 en orden [{PUNT_ARRAY_ORDER_LABEL}]. OBLIGATORIO: al menos un valor >= 1; el máximo indica la clase principal.

{_OLLAMA_EXAMPLE_PEATONAL}
{_OLLAMA_EXAMPLE_INCENDIO}
{_OLLAMA_EXAMPLE_NORMAL}

JSON único (sin markdown):
{{"{JSON_KEY_SENALES}":{{"colision":<bool>,"llamas":<bool>,"arma":<bool>,"sustraccion":<bool>,"golpes":<bool>,"destello":<bool>}},
 "{JSON_KEY_PUNT}":[<inc>,<acc>,<peat>,<norm>],
 "{JSON_KEY_CATEGORIA_NORMALIZADA}":"<etiqueta>",
 "{JSON_KEY_CONFIANZA}":<0-1>,
 "{JSON_KEY_TRIGGER_FRAME_INDEX}":<1-{n_frames}>}}"""


def build_ollama_interpret_prompt(
    n_frames: int,
    *,
    categoria_normalizada: str,
    confianza: float,
    trigger_frame_index: int,
    senales: dict[str, bool] | None = None,
    punt: list[int] | None = None,
) -> str:
    """Etapa 2 Ollama: narrativa operador (clase fija + pistas senales/punt)."""
    layout = _describe_layout(n_frames)
    k_jb = JSON_KEY_JUSTIFICACION_BREVE
    k_ev = JSON_KEY_EVIDENCIAS_CLAVE
    senales_txt = ""
    if senales:
        senales_txt = (
            f"\nSeñales etapa 1: colision={senales.get('colision')}, llamas={senales.get('llamas')}, "
            f"arma={senales.get('arma')}, sustraccion={senales.get('sustraccion')}, "
            f"golpes={senales.get('golpes')}, destello={senales.get('destello')}."
        )
    punt_txt = f"\nPuntuación punt: {punt}." if punt else ""

    class_hints = {
        "incidentes peatonales": "Menciona disparo, pelea, robo o forcejeo según lo visible.",
        "incendios": "Menciona llamas, humo o combustión sostenida.",
        "accidentes de transito": "Menciona vehículos, choque o impacto.",
        "sin incidentes catalogizados": "Indica que la escena es rutinaria sin incidente claro.",
    }
    hint = class_hints.get(categoria_normalizada, "Describe hechos visibles en celdas numeradas.")

    return (
        f"CCTV collage {n_frames} celdas ({layout}). Clase FIJA: "
        f'"{categoria_normalizada}" (confianza {confianza:.2f}, pico f{trigger_frame_index}).'
        f"{senales_txt}{punt_txt}\n"
        f"Guía narrativa: {hint}\n"
        "NO cambies la clase. Usa números de fotograma reales (f1.."
        f"f{n_frames}), sin placeholders.\n\n"
        "JSON único (sin markdown):\n"
        f'{{"{k_jb}":"máx. 45 palabras. Explica quién hace qué, a quién, con qué (si aplica).",\n'
        f' "{k_ev}":["fN:evidencia concreta","fN:evidencia concreta","fN:evidencia concreta"],\n'
        ' "before":"máx. 35 palabras (contexto previo visible)",\n'
        ' "during":"máx. 40 palabras (acción principal y cambio observable)",\n'
        ' "after":"máx. 35 palabras (resultado inmediato / estado final)"}'
    )


def build_ollama_prompt(n_frames: int) -> str:
    """Alias retrocompatible: prompt de clasificación (etapa 1)."""
    return build_ollama_classify_prompt(n_frames)


def is_large_ollama_vlm(model_name: str | None = None) -> bool:
    """True si el tag Ollama configurado es un VLM de capacidad alta (p. ej. 32B)."""
    from config import settings

    m = (model_name or settings.OLLAMA_MODEL or "").lower()
    return "32b" in m or "32-b" in m or "70b" in m


def prompt_version_for_provider(provider: str) -> str:
    """Versión de prompt persistida en results.json según proveedor y modelo."""
    if (provider or "").strip().lower() == "local":
        if is_large_ollama_vlm():
            return PROMPT_VERSION_OLLAMA_32B
        if settings_ollama_two_stage_active():
            return PROMPT_VERSION_OLLAMA_TWO_STAGE
        return PROMPT_VERSION_OLLAMA
    return PROMPT_VERSION


def settings_ollama_two_stage_active() -> bool:
    from config import settings

    return bool(settings.OLLAMA_TWO_STAGE and not settings.OLLAMA_UNIFIED_STAGE)


def build_ollama_unified_prompt(n_frames: int) -> str:
    """Una sola llamada: compacto (7B) o enriquecido con narrativa (32B)."""
    if is_large_ollama_vlm():
        return build_ollama_unified_prompt_32b(n_frames)
    layout = _describe_layout(n_frames)
    catalog = "\n".join(f'  - "{label}"' for label in CLOSED_CATEGORY_LABELS_ES)
    n_hint = _n_frame_hint(n_frames)
    return f"""Clasificador CCTV UCF. Collage {n_frames} celdas ({layout}), lectura 1→{n_frames}.
{n_hint}

CATÁLOGO (categoria_normalizada = copia LITERAL):
{catalog}

{_CLASS_FIRST_PROTOCOL}
{_OLLAMA_DISAMBIGUATION_COMPACT}

INDETERMINADA solo si ilegible. Si hay actividad humana visible, elige una clase del catálogo.

SALIDA JSON (sin markdown):
{{
  "{JSON_KEY_SENALES}": {{"colision":<bool>,"llamas":<bool>,"arma":<bool>,"sustraccion":<bool>,"golpes":<bool>,"destello":<bool>}},
  "{JSON_KEY_PUNT}": [<inc>,<acc>,<peat>,<norm>],
  "{JSON_KEY_CATEGORIA_PROBABLE}": "<texto corto>",
  "{JSON_KEY_CATEGORIA_NORMALIZADA}": "<etiqueta catálogo>",
  "{JSON_KEY_CONFIANZA}": <0.0-1.0>,
  "{JSON_KEY_JUSTIFICACION_BREVE}": "<≤20 palabras>",
  "{JSON_KEY_EVIDENCIAS_CLAVE}": ["fN:...", "fN:..."],
  "{JSON_KEY_TRIGGER_FRAME_INDEX}": <1-{n_frames}>
}}

{_OLLAMA_EXAMPLE_PEATONAL}
{_OLLAMA_EXAMPLE_INCENDIO}
{_OLLAMA_EXAMPLE_NORMAL}

CIERRE: senales y punt obligatorios; punt no puede ser [0,0,0,0].
""".strip()


def build_ollama_unified_prompt_32b(n_frames: int) -> str:
    """Prompt unificado para VLM 32B: clasificación + semántica operador en una llamada."""
    layout = _describe_layout(n_frames)
    catalog = "\n".join(f'  - "{label}"' for label in CLOSED_CATEGORY_LABELS_ES)
    n_hint = _n_frame_hint(n_frames)
    return f"""Clasificador CCTV UCF (modelo visión-lenguaje grande). Collage {n_frames} celdas ({layout}), 1→{n_frames}.
{n_hint}

CATÁLOGO (categoria_normalizada = copia LITERAL de UNA etiqueta):
{catalog}

{_CLASS_FIRST_PROTOCOL}
{_OLLAMA_DISAMBIGUATION_COMPACT}

REGLAS ESTRICTAS
- "indeterminada" SOLO si la imagen es ilegible o no hay personas/vehículos/acto visible.
- Si hay interacción humana, vehículos en choque, llamas, arma o arrebato: elige la clase del catálogo.
- punt: enteros 0-3 [{PUNT_ARRAY_ORDER_LABEL}]; al menos un valor >= 1; el máximo guía la clase.
- before/during/after: español claro, referencias a fotogramas f1..f{n_frames} (sin placeholders).
- justificacion_breve: ≤35 palabras, hechos observables.
- evidencias_clave: 3-5 entradas "fN: ..." con detalle visual.

{_OLLAMA_EXAMPLE_PEATONAL}
{_OLLAMA_EXAMPLE_INCENDIO}
{_OLLAMA_EXAMPLE_NORMAL}

JSON único (sin markdown):
{{
  "{JSON_KEY_SENALES}": {{"colision":<bool>,"llamas":<bool>,"arma":<bool>,"sustraccion":<bool>,"golpes":<bool>,"destello":<bool>}},
  "{JSON_KEY_PUNT}": [<inc>,<acc>,<peat>,<norm>],
  "{JSON_KEY_CATEGORIA_PROBABLE}": "<texto corto del hecho>",
  "{JSON_KEY_CATEGORIA_NORMALIZADA}": "<etiqueta catálogo>",
  "{JSON_KEY_CONFIANZA}": <0.0-1.0>,
  "{JSON_KEY_JUSTIFICACION_BREVE}": "<≤35 palabras>",
  "{JSON_KEY_EVIDENCIAS_CLAVE}": ["fN:...", "fN:...", "fN:..."],
  "{JSON_KEY_TRIGGER_FRAME_INDEX}": <1-{n_frames}>,
  "before": "<contexto previo visible, ≤40 palabras>",
  "during": "<acción principal y cambio, ≤45 palabras>",
  "after": "<resultado inmediato, ≤40 palabras>"
}}
""".strip()


def build_gemini_prompt(n_frames: int) -> str:
    """Prompt estricto: catálogo cerrado v4.3 + JSON compacto v5.1."""
    layout = _describe_layout(n_frames)
    catalog = "\n".join(f'  - "{label}"' for label in CLOSED_CATEGORY_LABELS_ES)
    n_hint = _n_frame_hint(n_frames)

    prompt = f"""Eres un clasificador CCTV para tesis de videovigilancia urbana.
Tu tarea es CLASIFICAR el incidente de seguridad principal en UN collage numerado (cámaras de seguridad).
Responde con precisión de etiqueta, no con prosa creativa.

ENTRADA
- Collage de {n_frames} fotogramas (layout {layout}).
- Lectura temporal: izquierda→derecha, arriba→abajo.
- Fotograma 1 = más antiguo; fotograma {n_frames} = más reciente.
- Cada celda muestra un número visible del 1 al {n_frames}.

NOTA N={n_frames}
{n_hint}

CATÁLOGO CERRADO (ÚNICA fuente válida para categoria_normalizada)
Elige EXACTAMENTE UNA etiqueta de esta lista (copia literal, incluyendo tildes y espacios):
{catalog}

También permitido solo si no hay evidencia suficiente:
  - "indeterminada" (confianza ≤ 0.45)

{_CLASS_FIRST_PROTOCOL}

{_DISAMBIGUATION_GUIDE}

REGLAS SOBRE CAMPOS JSON (v5.1 compacto + semántica)
- senales: {{colision, llamas, arma, sustraccion, golpes, destello}} → booleanos según la guía A–I.
- punt: array de 4 enteros 0–3, orden {PUNT_ARRAY_ORDER_LABEL}.
- categoria_normalizada: etiqueta literal del catálogo (obligatoria; coherente con punt máximo).
- justificacion_breve: 25–45 palabras (operador: quién hace qué y por qué se clasifica así).
- before/during/after: describe la secuencia en 3 fases (cada una ≤ 35 palabras).
- evidencias_clave: 3–6 strings ("fN:objeto/acción observable"). Evita vaguedades ("algo pasa").

SALIDA — un solo JSON (sin markdown):

{{
  "{JSON_KEY_SENALES}": {{"colision":<bool>,"llamas":<bool>,"arma":<bool>,"sustraccion":<bool>,"golpes":<bool>,"destello":<bool>}},
  "{JSON_KEY_PUNT}": [<inc>,<acc>,<peat>,<norm>],
  "{JSON_KEY_CATEGORIA_PROBABLE}": "<texto corto>",
  "{JSON_KEY_CATEGORIA_NORMALIZADA}": "<etiqueta catálogo>",
  "{JSON_KEY_CONFIANZA}": <0.0-1.0>,
  "{JSON_KEY_JUSTIFICACION_BREVE}": "<25–45 palabras>",
  "before": "<≤35 palabras>",
  "during": "<≤35 palabras>",
  "after": "<≤35 palabras>",
  "{JSON_KEY_EVIDENCIAS_CLAVE}": ["fN:...", "fN:...", "fN:..."],
  "{JSON_KEY_TRIGGER_FRAME_INDEX}": <1-{n_frames}>
}}

{_STRUCTURED_EXAMPLE}

CIERRE
- senales y punt son OBLIGATORIOS y van antes de categoria_normalizada.
- JSON puro, compacto, sin ```.
- Prioriza el incidente principal; ignora actividad secundaria en el fondo.
"""
    return prompt.strip()


def build_vllm_prompt(n_frames: int, *, addendum_version: int = 3) -> str:
    """Prompt Gemini v5 + anexo visual VLLM (taxonomía idéntica, reglas de desambiguación reforzadas)."""
    base = build_gemini_prompt(n_frames)
    if addendum_version <= 0:
        return base
    if addendum_version == 1:
        addendum = _VLLM_VISUAL_ADDENDUM_V1
    elif addendum_version == 2:
        addendum = _VLLM_VISUAL_ADDENDUM_V2
    else:
        addendum = _VLLM_VISUAL_ADDENDUM_V3
    return f"{base}\n\n{addendum}".strip()
