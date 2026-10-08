"""Registro de referencias (solo lectura) y lotes numerados por N (append-only)."""

from __future__ import annotations

import json
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from config import settings
from core import get_logger
from core.utils import save_json


_logger = get_logger(__name__)

BATCH_TYPE_EVAL: str = "evaluation_batch"

# Referencias históricas — nunca se reejecutan ni se sobrescriben.
REFERENCE_EXPERIMENTS: dict[str, dict[str, Any]] = {
    "baseline": {
        "display_name": "Referencia N=9",
        "n_frames": 9,
        "description": "Corrida histórica (prompt v1 · catálogo ES).",
        "results_basename": "results_baseline",
        "role": "reference",
    },
    "baseline_N3": {
        "display_name": "Referencia N=3",
        "n_frames": 3,
        "description": "Referencia congelada 62.4% (prompt v2).",
        "results_basename": "results_baseline_N3",
        "role": "reference",
    },
}

READONLY_EXPERIMENT_IDS: frozenset[str] = frozenset(REFERENCE_EXPERIMENTS.keys())
LEGACY_BASELINE_BATCH_ID: str = "20260528_162024_b02645ba"
LEGACY_SLOT_IDS: tuple[str, ...] = ("exp_N3", "exp_N6", "exp_N9")

LOT_GEMINI_RE = re.compile(r"^n(?P<n>[369])_lot_(?P<num>\d{2,3})$")
LOT_LOCAL_RE = re.compile(r"^n(?P<n>[369])_local_lot_(?P<num>\d{2,3})$")
# Retrocompat
LOT_ID_RE = LOT_GEMINI_RE


def normalize_model_provider(provider: str | None) -> str:
    p = (provider or "gemini").strip().lower()
    if p not in ("gemini", "local"):
        raise ValueError(f"Proveedor de lote no válido: {provider!r}")
    return p


def lot_provider_from_id(experiment_id: str) -> str:
    eid = (experiment_id or "").strip()
    if LOT_LOCAL_RE.match(eid):
        return "local"
    if LOT_GEMINI_RE.match(eid):
        return "gemini"
    return "gemini"


def experiments_root() -> Path:
    return settings.BATCH_EXPERIMENTS_DIR


def experiment_dir(experiment_id: str) -> Path:
    return experiments_root() / experiment_id


def registry_path() -> Path:
    return experiments_root() / "registry.json"


def parse_lot_id(experiment_id: str) -> tuple[int, int] | None:
    eid = (experiment_id or "").strip()
    for pattern in (LOT_LOCAL_RE, LOT_GEMINI_RE):
        m = pattern.match(eid)
        if m:
            return int(m.group("n")), int(m.group("num"))
    return None


def format_lot_id(
    n_frames: int,
    lot_number: int,
    model_provider: str = "gemini",
) -> str:
    if n_frames not in settings.SUPPORTED_N:
        raise ValueError(f"N no soportado: {n_frames}")
    if lot_number < 1:
        raise ValueError("lot_number debe ser >= 1")
    prov = normalize_model_provider(model_provider)
    if prov == "local":
        return f"n{n_frames}_local_lot_{lot_number:02d}"
    return f"n{n_frames}_lot_{lot_number:02d}"


def format_lot_display(
    n_frames: int,
    lot_number: int,
    model_provider: str = "gemini",
) -> str:
    prov = normalize_model_provider(model_provider)
    if prov == "local":
        return f"N={n_frames} · Lote {lot_number} · IA local"
    return f"N={n_frames} · Lote {lot_number}"


def is_reference_experiment(experiment_id: str) -> bool:
    return experiment_id in REFERENCE_EXPERIMENTS


def is_lot_experiment(experiment_id: str) -> bool:
    return parse_lot_id(experiment_id) is not None


def is_known_experiment_id(experiment_id: str) -> bool:
    return is_reference_experiment(experiment_id) or is_lot_experiment(experiment_id)


def is_readonly_experiment(experiment_id: str) -> bool:
    return experiment_id in READONLY_EXPERIMENT_IDS


def results_json_path(experiment_id: str) -> Path:
    eid = (experiment_id or "").strip()
    if eid in REFERENCE_EXPERIMENTS:
        base = REFERENCE_EXPERIMENTS[eid]["results_basename"]
        return experiment_dir(eid) / f"{base}.json"
    if parse_lot_id(eid):
        return experiment_dir(eid) / "results.json"
    raise ValueError(f"experiment_id desconocido: {experiment_id}")


def results_csv_path(experiment_id: str) -> Path:
    return results_json_path(experiment_id).with_suffix(".csv")


def validate_experiment_id(experiment_id: str) -> str:
    eid = (experiment_id or "").strip()
    if not is_known_experiment_id(eid):
        raise ValueError(
            f"experiment_id inválido: '{experiment_id}'. "
            "Use referencias (baseline, baseline_N3), lotes Gemini (n6_lot_01) "
            "o lotes IA local (n6_local_lot_01)."
        )
    return eid


def load_registry() -> dict[str, Any]:
    experiments_root().mkdir(parents=True, exist_ok=True)
    path = registry_path()
    if not path.is_file():
        return {"experiments": [], "updated_at": None}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        _logger.warning("registry corrupto: %s", exc)
        return {"experiments": [], "updated_at": None}
    if isinstance(data, dict):
        return data
    return {"experiments": [], "updated_at": None}


def save_registry(entries: list[dict[str, Any]]) -> None:
    payload = {
        "experiments": entries,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    save_json(registry_path(), payload)


def upsert_registry_entry(entry: dict[str, Any]) -> None:
    reg = load_registry()
    items = [
        e for e in reg.get("experiments", [])
        if e.get("experiment_id") != entry.get("experiment_id")
    ]
    items.append(entry)
    items.sort(key=lambda x: (x.get("n_frames") or 0, x.get("lot_number") or 0, x.get("experiment_id", "")))
    save_registry(items)


def _discover_lot_ids_from_disk() -> list[str]:
    root = experiments_root()
    if not root.is_dir():
        return []
    found: list[str] = []
    for path in root.iterdir():
        if path.is_dir() and parse_lot_id(path.name):
            found.append(path.name)
    return sorted(
        found,
        key=lambda eid: (
            parse_lot_id(eid) or (0, 0),
            lot_provider_from_id(eid),
            eid,
        ),
    )


def list_lot_ids_for_n(n_frames: int, model_provider: str = "gemini") -> list[str]:
    prov = normalize_model_provider(model_provider)
    return [
        eid
        for eid in _discover_lot_ids_from_disk()
        if (parsed := parse_lot_id(eid))
        and parsed[0] == n_frames
        and lot_provider_from_id(eid) == prov
    ]


def next_lot_number(n_frames: int, model_provider: str = "gemini") -> int:
    lots = list_lot_ids_for_n(n_frames, model_provider)
    if not lots:
        return 1
    return max(parse_lot_id(eid)[1] for eid in lots) + 1


def peek_next_lot(n_frames: int, model_provider: str = "gemini") -> dict[str, Any]:
    """Vista previa del próximo lote que se creará (sin reservar)."""
    prov = normalize_model_provider(model_provider)
    num = next_lot_number(n_frames, prov)
    eid = format_lot_id(n_frames, num, prov)
    return {
        "n_frames": n_frames,
        "lot_number": num,
        "experiment_id": eid,
        "model_provider": prov,
        "display_name": format_lot_display(n_frames, num, prov),
    }


def allocate_next_lot(n_frames: int, model_provider: str = "gemini") -> str:
    """Reserva un nuevo id de lote (carpeta vacía + entrada en registry)."""
    prov = normalize_model_provider(model_provider)
    num = next_lot_number(n_frames, prov)
    eid = format_lot_id(n_frames, num, prov)
    dest = experiment_dir(eid)
    if dest.exists() and results_json_path(eid).is_file():
        raise RuntimeError(f"El lote {eid} ya existe; no se puede duplicar.")
    dest.mkdir(parents=True, exist_ok=True)
    upsert_registry_entry({
        "experiment_id": eid,
        "n_frames": n_frames,
        "lot_number": num,
        "model_provider": prov,
        "role": "lot",
        "status": "pending",
        "registered_at": datetime.now(timezone.utc).isoformat(),
    })
    _logger.info("Nuevo lote reservado: %s (%s)", eid, prov)
    return eid


def resolve_lot_for_start(n_frames: int, model_provider: str = "gemini") -> str:
    """Reanuda ``running``, reutiliza lote reservado sin results, o asigna el siguiente número."""
    prov = normalize_model_provider(model_provider)
    root = experiments_root()
    pending_eid: str | None = None
    if root.is_dir():
        for path in sorted(root.iterdir(), reverse=True):
            eid = path.name
            parsed = parse_lot_id(eid)
            if not parsed or parsed[0] != n_frames:
                continue
            if lot_provider_from_id(eid) != prov:
                continue
            rj = results_json_path(eid)
            data = load_experiment_results(eid) if rj.is_file() else None
            if data and data.get("status") == "running":
                lot_prov = data.get("model_provider") or lot_provider_from_id(eid)
                if lot_prov == prov:
                    return eid
            if path.is_dir() and not rj.is_file() and pending_eid is None:
                pending_eid = eid
    if pending_eid:
        _logger.info("Reutilizando lote reservado: %s", pending_eid)
        return pending_eid
    return allocate_next_lot(n_frames, prov)


def delete_lot_experiment(experiment_id: str) -> dict[str, Any]:
    """Elimina un lote numerado (carpeta + registry). Las referencias no se pueden borrar."""
    eid = validate_experiment_id(experiment_id)
    if is_readonly_experiment(eid) or not is_lot_experiment(eid):
        raise ValueError(
            f"No se puede eliminar «{eid}»: solo lotes n*_lot_XX o n*_local_lot_XX."
        )

    from evaluation.lot_preservation import protection_block_message

    block = protection_block_message(eid)
    if block:
        raise ValueError(block)

    from evaluation.batch_runner import get_batch_status

    status = get_batch_status()
    if status.get("status") == "running" and status.get("experiment_id") == eid:
        raise ValueError("Este lote está en ejecución. Detén el lote antes de eliminarlo.")

    parsed = parse_lot_id(eid)
    display = (
        format_lot_display(*parsed, lot_provider_from_id(eid)) if parsed else eid
    )
    lot_dir = experiment_dir(eid)

    removed_files = False
    if lot_dir.is_dir():
        shutil.rmtree(lot_dir)
        removed_files = True

    reg = load_registry()
    items = [e for e in reg.get("experiments", []) if e.get("experiment_id") != eid]
    save_registry(items)

    _logger.info("Lote eliminado: %s (archivos=%s)", eid, removed_files)
    return {
        "success": True,
        "experiment_id": eid,
        "display_name": display,
        "deleted": True,
        "files_removed": removed_files,
    }


def experiment_start_policy(experiment_id: str, *, force: bool = False) -> dict[str, Any]:
    """Política de arranque (``force`` ignorado: los lotes no se sobrescriben)."""
    del force
    eid = validate_experiment_id(experiment_id)
    if is_readonly_experiment(eid):
        return {
            "can_start": False,
            "needs_force": False,
            "code": "baseline_readonly",
            "message": f"{eid} es referencia (solo lectura).",
        }
    parsed = parse_lot_id(eid)
    if not parsed:
        return {"can_start": False, "needs_force": False, "message": "Id de lote inválido."}
    data = load_experiment_results(eid)
    if data and experiment_is_complete(eid):
        return {
            "can_start": False,
            "needs_force": False,
            "code": "lot_complete",
            "message": (
                f"{format_lot_display(*parsed, lot_provider_from_id(eid))} ya está completo. "
                "Inicia un nuevo lote desde la consola."
            ),
        }
    prov = lot_provider_from_id(eid)
    from evaluation.lot_preservation import load_preservation_manifest

    manifest = load_preservation_manifest(eid)
    msg = f"Listo para procesar {format_lot_display(*parsed, prov)}."
    if manifest and manifest.get("status") == "paused":
        hint = manifest.get("resume_instructions") or {}
        fn = hint.get("resume_from_filename")
        if fn:
            msg += f" Pausado: reanuda desde «{fn}» (proveedor {hint.get('provider', prov)})."
    return {
        "can_start": True,
        "needs_force": False,
        "code": "ok",
        "message": msg,
    }


def _lot_entry_meta(eid: str) -> dict[str, Any]:
    parsed = parse_lot_id(eid)
    if not parsed:
        return {}
    n_frames, lot_number = parsed
    prov = lot_provider_from_id(eid)
    return {
        "experiment_id": eid,
        "n_frames": n_frames,
        "lot_number": lot_number,
        "model_provider": prov,
        "display_name": format_lot_display(n_frames, lot_number, prov),
        "role": "lot",
        "is_baseline": False,
        "is_readonly": False,
        "batch_type": BATCH_TYPE_EVAL,
    }


def list_experiments() -> list[dict[str, Any]]:
    ensure_baseline_registered()
    ensure_baseline_n3_registered()
    migrate_legacy_slots()

    out: list[dict[str, Any]] = []
    reg = {
        e["experiment_id"]: e
        for e in load_registry().get("experiments", [])
        if e.get("experiment_id")
    }

    db_index = _db_batch_index() if _use_db() else None

    for eid, spec in REFERENCE_EXPERIMENTS.items():
        entry = dict(spec)
        entry["experiment_id"] = eid
        entry["is_baseline"] = True
        entry["is_readonly"] = True
        entry["lot_number"] = None
        entry.update({k: v for k, v in reg.get(eid, {}).items() if k not in entry})
        _attach_results_fields(entry, eid, db_index)
        entry["can_start"] = False
        entry["needs_force"] = False
        entry["start_hint"] = "Solo lectura (referencia)."
        out.append(entry)

    for eid in _discover_lot_ids_from_disk():
        entry = _lot_entry_meta(eid)
        entry.update({k: v for k, v in reg.get(eid, {}).items() if k not in entry})
        _attach_results_fields(entry, eid, db_index)
        policy = experiment_start_policy(eid)
        entry["can_start"] = policy.get("can_start", False)
        entry["needs_force"] = False
        entry["start_hint"] = policy.get("message", "")
        out.append(entry)

    out.sort(
        key=lambda x: (
            0 if x.get("role") == "reference" else 1,
            x.get("n_frames") or 0,
            x.get("lot_number") or 0,
        )
    )
    return out


def list_experiments_grouped() -> dict[str, Any]:
    """Agrupación para la HMI: referencias + lotes por N + próximo número."""
    items = list_experiments()
    references = [e for e in items if e.get("role") == "reference"]
    lots_by_n: dict[str, list[dict[str, Any]]] = {str(n): [] for n in settings.SUPPORTED_N}
    lots_by_n_by_provider: dict[str, dict[str, list[dict[str, Any]]]] = {
        "gemini": {str(n): [] for n in settings.SUPPORTED_N},
        "local": {str(n): [] for n in settings.SUPPORTED_N},
    }
    for e in items:
        if e.get("role") != "lot":
            continue
        key = str(e.get("n_frames"))
        prov = e.get("model_provider") or lot_provider_from_id(e["experiment_id"])
        if key in lots_by_n:
            lots_by_n[key].append(e)
        if prov in lots_by_n_by_provider and key in lots_by_n_by_provider[prov]:
            lots_by_n_by_provider[prov][key].append(e)
    next_lot_gemini = {str(n): peek_next_lot(n, "gemini") for n in settings.SUPPORTED_N}
    next_lot_local = {str(n): peek_next_lot(n, "local") for n in settings.SUPPORTED_N}
    return {
        "references": references,
        "lots_by_n": lots_by_n,
        "lots_by_n_by_provider": lots_by_n_by_provider,
        "next_lot": next_lot_gemini,
        "next_lot_by_provider": {
            "gemini": next_lot_gemini,
            "local": next_lot_local,
        },
        "experiments": items,
    }


def _use_db() -> bool:
    """Flag de transición (igual que en batch_runner): leer datos del catálogo
    desde PostgreSQL. Default OFF (archivos)."""
    import os

    return os.environ.get("GUARDIA_USE_DB", "").strip().lower() in {"1", "true", "yes", "on"}


def _db_batch_index() -> dict[str, dict[str, Any]]:
    """Índice ``{experiment_id: campos}`` desde ``batches`` (una sola consulta).

    Trae los campos que ``_attach_results_fields`` obtenía abriendo cada
    ``results.json``. Devuelve ``{}`` ante cualquier problema para caer al lector
    de archivos sin romper la HMI.
    """
    try:
        from sqlalchemy import text as _text

        from app.db.session import SessionLocal

        session = SessionLocal()
        try:
            rows = session.execute(_text(
                "SELECT experiment_id, accuracy_pct, prompt_version, taxonomy_version, "
                "status, model_provider, total_items FROM batches"
            )).mappings().all()
        finally:
            session.close()
        index: dict[str, dict[str, Any]] = {}
        for r in rows:
            index[r["experiment_id"]] = {
                "accuracy_pct": float(r["accuracy_pct"]) if r["accuracy_pct"] is not None else None,
                "prompt_version": r["prompt_version"],
                "taxonomy_version": r["taxonomy_version"],
                "status": r["status"],
                "model_provider": r["model_provider"],
                "total_items": r["total_items"],
            }
        return index
    except Exception:  # noqa: BLE001 - cualquier fallo cae a archivos
        _logger.warning("Índice de lotes desde BD no disponible; uso archivos.", exc_info=True)
        return {}


def _attach_results_fields(
    entry: dict[str, Any],
    eid: str,
    db_index: dict[str, dict[str, Any]] | None = None,
) -> None:
    rj = results_json_path(eid)
    entry["has_results"] = rj.is_file()
    entry["results_json_path"] = str(rj) if rj.is_file() else None
    rc = results_csv_path(eid)
    entry["results_csv_path"] = str(rc) if rc.is_file() else None
    if not entry["has_results"]:
        entry["is_complete"] = False
        return

    db_row = db_index.get(eid) if db_index else None
    if db_row is not None:
        # Datos derivados desde PostgreSQL (lossless: importados de results.json).
        entry["accuracy_pct"] = db_row.get("accuracy_pct")
        entry["prompt_version"] = db_row.get("prompt_version")
        entry["taxonomy_version"] = db_row.get("taxonomy_version")
        entry["status"] = db_row.get("status")
        entry["model_provider"] = db_row.get("model_provider") or lot_provider_from_id(eid)
        total = db_row.get("total_items") or 0
        entry["is_complete"] = bool(
            total >= settings.BATCH_EVAL_CLIP_COUNT and db_row.get("status") == "completed"
        )
        return

    # Fallback a archivos.
    entry["is_complete"] = experiment_is_complete(eid)
    data = load_experiment_results(eid)
    summary = (data or {}).get("summary") or {}
    entry["accuracy_pct"] = summary.get("accuracy_pct")
    entry["prompt_version"] = (data or {}).get("prompt_version")
    entry["taxonomy_version"] = (data or {}).get("taxonomy_version")
    entry["status"] = (data or {}).get("status")
    entry["model_provider"] = (data or {}).get("model_provider") or lot_provider_from_id(eid)


def get_experiment(experiment_id: str) -> dict[str, Any]:
    eid = validate_experiment_id(experiment_id)
    for item in list_experiments():
        if item["experiment_id"] == eid:
            return item
    raise KeyError(eid)


def load_experiment_results(experiment_id: str) -> dict[str, Any] | None:
    path = results_json_path(experiment_id)
    if not is_known_experiment_id(experiment_id):
        return None
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        _logger.warning("No se pudo leer %s: %s", path, exc)
        return None


def experiment_is_complete(experiment_id: str) -> bool:
    data = load_experiment_results(experiment_id)
    if not data:
        return False
    items = data.get("items") if isinstance(data.get("items"), list) else []
    return len(items) >= settings.BATCH_EVAL_CLIP_COUNT and data.get("status") == "completed"


# Compatibilidad con imports antiguos
OFFICIAL_EXPERIMENTS: dict[str, dict[str, Any]] = {
    **REFERENCE_EXPERIMENTS,
}


def resolve_experiment_for_n(n: int) -> str | None:
    """Obsoleto para arranque; usar ``resolve_lot_for_start``."""
    return format_lot_id(n, next_lot_number(n))


def migrate_legacy_slots() -> None:
    """Mueve ``exp_N3`` / ``exp_N6`` / ``exp_N9`` al esquema ``n{N}_lot_XX`` sin borrar datos."""
    reg_entries = load_registry().get("experiments", [])
    for legacy_id in LEGACY_SLOT_IDS:
        legacy_dir = experiment_dir(legacy_id)
        if not legacy_dir.is_dir():
            continue
        legacy_json = _legacy_results_path(legacy_id)
        marker = legacy_json.with_suffix(".json.migrated")
        if marker.is_file():
            continue
        if any(e.get("migrated_from") == legacy_id for e in reg_entries):
            if legacy_json.is_file():
                try:
                    legacy_json.rename(marker)
                except OSError:
                    pass
            continue
        if not legacy_json.is_file():
            continue
        try:
            data = json.loads(legacy_json.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        n_frames = int(data.get("n_frames") or legacy_id.replace("exp_N", "") or 3)
        lot_num = next_lot_number(n_frames)
        new_id = format_lot_id(n_frames, lot_num)
        new_dir = experiment_dir(new_id)
        if new_dir.exists():
            _logger.info("Omitida migración %s → %s (destino existe)", legacy_id, new_id)
            continue
        new_dir.mkdir(parents=True, exist_ok=True)
        new_json = results_json_path(new_id)
        migrated = dict(data)
        migrated["experiment_id"] = new_id
        migrated["lot_number"] = lot_num
        migrated["migrated_from"] = legacy_id
        for row in migrated.get("items") or []:
            if isinstance(row, dict):
                row["experiment_id"] = new_id
                row["lot_number"] = lot_num
        save_json(new_json, migrated)
        legacy_csv = legacy_json.with_suffix(".csv")
        if legacy_csv.is_file():
            shutil.copy2(legacy_csv, results_csv_path(new_id))
        upsert_registry_entry({
            "experiment_id": new_id,
            "n_frames": n_frames,
            "lot_number": lot_num,
            "role": "lot",
            "status": migrated.get("status"),
            "total_items": len(migrated.get("items") or []),
            "accuracy_pct": (migrated.get("summary") or {}).get("accuracy_pct"),
            "migrated_from": legacy_id,
            "registered_at": datetime.now(timezone.utc).isoformat(),
        })
        try:
            legacy_json.rename(legacy_json.with_suffix(".json.migrated"))
        except OSError as exc:
            _logger.warning("No se pudo marcar legacy %s: %s", legacy_json, exc)
        _logger.info("Migrado %s → %s", legacy_id, new_id)


def _legacy_results_path(legacy_id: str) -> Path:
    names = {
        "exp_N3": "results_N3.json",
        "exp_N6": "results_N6.json",
        "exp_N9": "results_N9.json",
    }
    return experiment_dir(legacy_id) / names.get(legacy_id, "results.json")


def ensure_baseline_registered() -> None:
    """Importa la corrida legacy a ``experiments/baseline/`` sin borrarla."""
    eid = "baseline"
    dest_json = results_json_path(eid)
    if dest_json.is_file():
        return

    legacy_dir = settings.BATCH_EVAL_DIR / LEGACY_BASELINE_BATCH_ID
    legacy_json = legacy_dir / "results.json"
    legacy_csv = legacy_dir / "results.csv"

    if not legacy_json.is_file():
        _logger.info("Baseline legacy no encontrada en %s", legacy_dir)
        return

    experiment_dir(eid).mkdir(parents=True, exist_ok=True)
    try:
        data = json.loads(legacy_json.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        _logger.warning("No se pudo importar baseline: %s", exc)
        return

    items = data.get("items") if isinstance(data.get("items"), list) else []
    enriched = [_enrich_reference_item(row, eid, 9) for row in items]
    payload = {
        "experiment_id": eid,
        "batch_type": BATCH_TYPE_EVAL,
        "batch_id": data.get("batch_id") or LEGACY_BASELINE_BATCH_ID,
        "n_frames": 9,
        "model_provider": "gemini",
        "status": "completed",
        "started_at": data.get("started_at"),
        "finished_at": data.get("finished_at"),
        "summary": data.get("summary"),
        "items": enriched,
        "imported_from": str(legacy_json),
    }
    save_json(dest_json, payload)
    if legacy_csv.is_file():
        shutil.copy2(legacy_csv, results_csv_path(eid))
    else:
        _write_csv(enriched, results_csv_path(eid))

    upsert_registry_entry({
        "experiment_id": eid,
        "n_frames": 9,
        "role": "reference",
        "status": "completed",
        "total_items": len(enriched),
        "registered_at": datetime.now(timezone.utc).isoformat(),
    })
    _tag_pipeline_metadata_from_items(enriched, eid)
    _logger.info("Baseline registrado en %s (%d items)", dest_json, len(enriched))


def ensure_baseline_n3_registered() -> None:
    """Congela referencia N=3 desde ``n3_lot_01`` o legacy ``exp_N3`` si aplica."""
    eid = "baseline_N3"
    if results_json_path(eid).is_file():
        return

    source_id: str | None = None
    path: Path | None = None
    for candidate in ("n3_lot_01",):
        if is_known_experiment_id(candidate):
            cand_path = results_json_path(candidate)
            if cand_path.is_file():
                source_id = candidate
                path = cand_path
                break
    leg = _legacy_results_path("exp_N3")
    if not path and leg.is_file():
        source_id = "exp_N3"
        path = leg

    if not source_id or not path or not path.is_file():
        _logger.info("Sin fuente para baseline_N3")
        return

    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        _logger.warning("No se pudo congelar baseline_N3: %s", exc)
        return

    items = data.get("items") if isinstance(data.get("items"), list) else []
    if len(items) < settings.BATCH_EVAL_CLIP_COUNT or data.get("status") != "completed":
        _logger.info(
            "Fuente %s incompleta (%d items); baseline_N3 no creado.",
            source_id,
            len(items),
        )
        return

    enriched = [_enrich_reference_item(row, eid, 3) for row in items]
    experiment_dir(eid).mkdir(parents=True, exist_ok=True)
    payload = {
        "experiment_id": eid,
        "batch_type": BATCH_TYPE_EVAL,
        "batch_id": data.get("batch_id"),
        "n_frames": 3,
        "model_provider": "gemini",
        "prompt_version": data.get("prompt_version") or "v2-es-closed-catalog",
        "status": "completed",
        "started_at": data.get("started_at"),
        "finished_at": data.get("finished_at"),
        "summary": data.get("summary"),
        "items": enriched,
        "frozen_from": source_id,
        "frozen_at": datetime.now(timezone.utc).isoformat(),
    }
    save_json(results_json_path(eid), payload)
    src_csv = path.with_suffix(".csv")
    if src_csv.is_file():
        shutil.copy2(src_csv, results_csv_path(eid))
    else:
        _write_csv(enriched, results_csv_path(eid))

    upsert_registry_entry({
        "experiment_id": eid,
        "n_frames": 3,
        "role": "reference",
        "status": "completed",
        "total_items": len(enriched),
        "accuracy_pct": (payload.get("summary") or {}).get("accuracy_pct"),
        "registered_at": datetime.now(timezone.utc).isoformat(),
        "note": f"Congelado desde {source_id}.",
    })
    _tag_pipeline_metadata_from_items(enriched, eid)
    _logger.info("baseline_N3 congelado (%d items)", len(enriched))


def _tag_pipeline_metadata_from_items(items: list[dict[str, Any]], experiment_id: str) -> None:
    from config import settings as cfg

    parsed = parse_lot_id(experiment_id)
    lot_number = parsed[1] if parsed else None

    for row in items:
        clip_id = row.get("clip_id")
        if not clip_id:
            continue
        meta_path = cfg.PIPELINE_METADATA_DIR / f"{clip_id}.json"
        if not meta_path.is_file():
            continue
        try:
            data = json.loads(meta_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(data, dict):
            continue
        existing = data.get("batch_eval") if isinstance(data.get("batch_eval"), dict) else {}
        if existing.get("experiment_id") and existing.get("experiment_id") != experiment_id:
            continue
        data["batch_eval"] = {
            "experiment_id": experiment_id,
            "lot_number": lot_number,
            "batch_type": BATCH_TYPE_EVAL,
            "batch_id": row.get("batch_id"),
            "n_frames": row.get("n_frames") or (parsed[0] if parsed else 9),
            "model_provider": "gemini",
            "video_filename": row.get("video_filename") or row.get("filename"),
            "ground_truth_category": row.get("ground_truth_category"),
            "category_match": row.get("category_match"),
            "predicted_category_raw": row.get("predicted_category_raw"),
            "predicted_category_normalized": row.get("predicted_category_normalized"),
        }
        save_json(meta_path, data)


def _write_csv(items: list[dict[str, Any]], path: Path) -> None:
    import csv

    path.parent.mkdir(parents=True, exist_ok=True)
    if not items:
        path.write_text("", encoding="utf-8")
        return
    keys = list(items[0].keys())
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=keys, extrasaction="ignore")
        writer.writeheader()
        for row in items:
            out = dict(row)
            if isinstance(out.get("evidences"), list):
                out["evidences"] = " | ".join(str(e) for e in out["evidences"])
            writer.writerow(out)


def _enrich_reference_item(row: dict[str, Any], experiment_id: str, n_frames: int) -> dict[str, Any]:
    out = dict(row)
    out["experiment_id"] = experiment_id
    out["batch_type"] = BATCH_TYPE_EVAL
    out["n_frames"] = n_frames
    out["model_provider"] = out.get("model_provider") or "gemini"
    out["video_filename"] = out.get("video_filename") or out.get("filename")
    out["predicted_category_raw"] = out.get("predicted_category_raw") or out.get("predicted_category")
    out["predicted_category_normalized"] = (
        out.get("predicted_category_normalized") or out.get("categoria_normalizada")
    )
    out["timestamp"] = out.get("timestamp") or out.get("processed_at")
    return out
