"""Selección de N fotogramas por flujo óptico según AUFM + diferencia δ.

Implementa Adaptive Unsupervised Frame Mining (`docs/Overview-System-AUFM.md`):

- S(t): media de magnitudes Farnebäck (delegado en ``optical_flow``).
- µ, MAD trailing; θ(t) = µ(t) + α·MAD(t).
- Picos locales (SciPy ``find_peaks``) con prominencia κ y ``S(t) > θ(t)``.
- Agrupamiento temporal ≤ g: dentro del grupo conserva el pico con **mayor δ**,
  con desempate por prominencia, S bruto e instante menor.
- Selección global de los N puntos ordenando sobre todo por δ; separación temporal
  mínima para reducir redundancia; complemento hasta N ordenando por δ igualmente.

Este módulo persiste CSV + PNG + JSON lateral bajo ``data/processed/motion_timelines/``.
"""

from __future__ import annotations

import csv
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Final, Iterable

import numpy as np
from scipy.signal import find_peaks

from config import settings
from core import FrameSelectionError, get_logger
from core.utils import ensure_dir
from config import constants
from core.validators import validate_n, validate_selection_strategy
from video_pipeline.optical_flow import compute_motion_scores

_logger = get_logger(__name__)

# ── Overview-System-AUFM baseline (§4.1) ─────────────────────────────────
AUfm_W_BASE: Final[int] = 5
AUfm_ALPHA: Final[float] = 0.3
AUfm_KAPPA: Final[float] = 0.01
AUfm_GROUP_GAP_SEC: Final[float] = 1.0
AUfm_SELECTION_MIN_GAP_FRAC_DURATION: Final[float] = 0.08

SELECTION_STRATEGY_AUFM_GLOBAL: Final[str] = (
    constants.FRAME_SELECTION_STRATEGY_STORAGE[
        constants.FRAME_SELECTION_STRATEGY_AUFM_GLOBAL
    ]
)
SELECTION_STRATEGY_EQUAL_WINDOWS: Final[str] = (
    constants.FRAME_SELECTION_STRATEGY_STORAGE[
        constants.FRAME_SELECTION_STRATEGY_AUFM_EQUAL_WINDOWS
    ]
)
# Alias retrocompatible del módulo.
SELECTION_STRATEGY: Final[str] = SELECTION_STRATEGY_AUFM_GLOBAL


def _transition_times_sec(num_transitions: int, fps: float) -> np.ndarray:
    """Tiempo del frame destino tras la transición (índice S j → tiempo (j+1)/fps)."""
    return (np.arange(num_transitions, dtype=float) + 1.0) / float(fps)


def rolling_mu_mad_trailing(S: np.ndarray, W: int) -> tuple[np.ndarray, np.ndarray]:
    """µ,MAD trailing: para t ∈ [W−1,n), µ[t]=median(S[t−W+1:t+1]) (aligned Colab/PDF)."""
    n = len(S)
    mu = np.full(n, np.nan, dtype=float)
    mad = np.full(n, np.nan, dtype=float)
    for t in range(W - 1, n):
        seg = S[t - (W - 1) : t + 1]
        m = float(np.median(seg))
        mu[t] = m
        mad[t] = float(np.median(np.abs(seg - m))) + 1e-9
    return mu, mad


def compute_theta(mu: np.ndarray, mad: np.ndarray, alpha: float) -> np.ndarray:
    """θ(t) = µ(t) + α·MAD(t) como en Overview §3."""
    return mu + alpha * mad


def _delta_full(S: np.ndarray, theta: np.ndarray) -> np.ndarray:
    out = np.full_like(S, np.nan, dtype=float)
    m = np.isfinite(theta)
    out[m] = S[m] - theta[m]
    return out


def detect_candidate_peak_indices(
    S: np.ndarray,
    theta: np.ndarray,
    kappa: float,
) -> tuple[np.ndarray, np.ndarray]:
    idx_raw, props = find_peaks(S.astype(float), prominence=float(kappa))
    prom_arr = np.asarray(
        props.get("prominences", np.zeros(0)),
        dtype=float,
    ).ravel()
    peak_idx_arr = np.atleast_1d(idx_raw).astype(int).ravel()

    idx_list: list[int] = []
    prom_list: list[float] = []
    for k, ix in enumerate(peak_idx_arr):
        if not np.isfinite(theta[ix]) or not float(S[ix]) > float(theta[ix]):
            continue
        idx_list.append(int(ix))
        prom_list.append(
            float(prom_arr[k])
            if k < len(prom_arr) and np.isfinite(prom_arr[k])
            else float("nan")
        )

    return (
        np.asarray(idx_list, dtype=int),
        np.asarray(prom_list, dtype=float),
    )


def temporal_grouping_representatives_by_delta(
    peak_indices_sorted_by_time: np.ndarray,
    t_s: np.ndarray,
    S: np.ndarray,
    deltas: np.ndarray,
    prominence_by_idx: dict[int, float],
    group_gap_sec: float,
) -> list[int]:
    """Agrupa picos cercanos |Δt|≤g; cada grupo usa argmax sobre δ (+ desempates)."""
    peaks = np.asarray(peak_indices_sorted_by_time, dtype=int)
    if peaks.size == 0:
        return []

    def best_in_group(indices: list[int]) -> int:
        def key(jj: int) -> tuple[float, float, float, float]:
            j = int(jj)
            prom = prominence_by_idx.get(j, float("nan"))
            prom_val = float(prom) if np.isfinite(prom) else 0.0
            dj = float(deltas[j]) if np.isfinite(deltas[j]) else float("-inf")
            return (dj, prom_val, float(S[j]), -float(t_s[j]))

        return max(indices, key=key)

    groups: list[list[int]] = []
    current = [int(peaks[0])]
    for j in peaks[1:]:
        j = int(j)
        if (t_s[j] - t_s[current[-1]]) <= group_gap_sec:
            current.append(j)
        else:
            groups.append(current)
            current = [j]
    groups.append(current)

    reps = [best_in_group(g) for g in groups]
    reps.sort(key=lambda jj: float(t_s[jj]))
    return reps


def _ranking_tuple_for_idx(
    j: int,
    deltas: np.ndarray,
    prominence_by_idx: dict[int, float],
    S: np.ndarray,
) -> tuple[float, float, float, int]:
    dj = float(deltas[j]) if np.isfinite(deltas[j]) else float("-inf")
    pj_raw = prominence_by_idx.get(j, float("nan"))
    pj = float(pj_raw) if np.isfinite(pj_raw) else 0.0
    return (dj, pj, float(S[j]), -int(j))


def _greedy_pick_with_spacing(
    ordered_indices: list[int],
    picked: list[int],
    tau: np.ndarray,
    target_n: int,
    min_gap_sec: float,
) -> list[int]:
    chosen: list[int] = sorted(
        {int(x) for x in picked},
        key=lambda jj: float(tau[jj]),
    )

    def has_gap(jj: int) -> bool:
        tj = float(tau[jj])
        return all(abs(tj - float(tau[c])) >= min_gap_sec for c in chosen)

    for j in ordered_indices:
        if len(chosen) >= target_n:
            break
        jj = int(j)
        if jj in chosen:
            continue
        if min_gap_sec <= 0:
            chosen.append(jj)
        elif has_gap(jj):
            chosen.append(jj)

    return sorted(set(chosen), key=lambda jj: float(tau[jj]))


def _sort_indices_by_priority(
    indices: Iterable[int],
    deltas: np.ndarray,
    prominence_by_idx: dict[int, float],
    S: np.ndarray,
) -> list[int]:
    uniq = sorted({int(j) for j in indices})
    return sorted(
        uniq,
        key=lambda j: _ranking_tuple_for_idx(j, deltas, prominence_by_idx, S),
        reverse=True,
    )


def _indices_in_time_window(
    t_s: np.ndarray,
    t_start: float,
    t_end: float,
    *,
    is_last_window: bool,
) -> list[int]:
    """Índices de transición cuyo instante cae en [t_start, t_end] (inclusivo al final)."""
    out: list[int] = []
    for j in range(len(t_s)):
        tj = float(t_s[j])
        if tj < t_start:
            continue
        if is_last_window:
            if tj <= t_end + 1e-9:
                out.append(int(j))
        elif tj < t_end:
            out.append(int(j))
    return out


def select_n_with_equal_windows_max_delta(
    S: np.ndarray,
    t_s: np.ndarray,
    n: int,
    *,
    W: int,
    alpha: float,
    kappa: float,
) -> dict[str, Any]:
    """Divide la duración en N ventanas iguales; en cada una elige max δ (AUFM)."""
    mu, mad = rolling_mu_mad_trailing(S, W)
    theta = compute_theta(mu, mad, alpha)
    delta_arr = _delta_full(S, theta)

    raw_peak_idx, raw_prom = detect_candidate_peak_indices(S, theta, kappa)
    prom_map = {int(i): float(p) for i, p in zip(raw_peak_idx, raw_prom)}

    is_peak_arr = np.zeros(len(S), dtype=np.int8)
    for jj in raw_peak_idx.tolist():
        is_peak_arr[int(jj)] = 1

    theta_ok = np.isfinite(theta)
    valid_candidates = [int(j) for j in np.where(theta_ok)[0]]

    duration = float(t_s[-1]) if len(t_s) else 0.0
    clip_duration_sec = duration
    if duration <= 0:
        raise FrameSelectionError(
            "Duración del clip inválida para ventanas temporales."
        )

    chosen: list[int] = []
    window_bounds: list[tuple[float, float]] = []
    for w in range(n):
        t_start = (w / float(n)) * duration
        t_end = ((w + 1) / float(n)) * duration
        window_bounds.append((t_start, t_end))
        in_window = _indices_in_time_window(
            t_s,
            t_start,
            t_end,
            is_last_window=(w == n - 1),
        )
        pool = [j for j in in_window if j >= W - 1]
        if not pool:
            pool = list(in_window)
        if not pool:
            continue
        best = max(
            pool,
            key=lambda j: _ranking_tuple_for_idx(j, delta_arr, prom_map, S),
        )
        chosen.append(int(best))

    fallback_used = len(chosen) < n
    fallback_reason = (
        "aufm_window_deficit:equal_time_windows" if fallback_used else None
    )
    if fallback_used:
        remaining = _sort_indices_by_priority(
            [j for j in valid_candidates if j >= W - 1 and j not in chosen],
            delta_arr,
            prom_map,
            S,
        )
        for j in remaining:
            if len(chosen) >= n:
                break
            chosen.append(int(j))

    chosen = sorted(set(chosen), key=lambda j: float(t_s[j]))
    if len(chosen) < n:
        raise FrameSelectionError(
            "No hay suficientes índices con θ válido para seleccionar N="
            f"{n} por ventanas: obtenidos {len(chosen)}."
        )
    chosen = chosen[:n]

    selected_final_marker = np.zeros(len(S), dtype=np.int8)
    for jj in chosen:
        selected_final_marker[int(jj)] = 1

    peaks_t_order = sorted(raw_peak_idx.tolist(), key=lambda j: float(t_s[j]))
    group_reps = temporal_grouping_representatives_by_delta(
        np.asarray(peaks_t_order, dtype=int),
        t_s,
        S,
        delta_arr,
        prom_map,
        AUfm_GROUP_GAP_SEC,
    )

    return {
        "selected_transition_indices": chosen,
        "S": S,
        "theta": theta,
        "delta": delta_arr,
        "mu": mu,
        "mad": mad,
        "is_peak": is_peak_arr,
        "selected_final_marker": selected_final_marker,
        "prominence_by_idx": prom_map,
        "group_representative_indices": group_reps,
        "duration_sec_approx": clip_duration_sec,
        "raw_peak_indices": raw_peak_idx.tolist(),
        "min_spacing_used_sec_final": 0.0,
        "window_bounds_sec": window_bounds,
        "fallback_used": fallback_used,
        "fallback_reason": fallback_reason,
    }


def select_n_with_aufm_delta(
    S: np.ndarray,
    t_s: np.ndarray,
    n: int,
    *,
    W: int,
    alpha: float,
    kappa: float,
    group_gap_sec: float,
) -> dict[str, Any]:
    mu, mad = rolling_mu_mad_trailing(S, W)
    theta = compute_theta(mu, mad, alpha)
    delta_arr = _delta_full(S, theta)

    raw_peak_idx, raw_prom = detect_candidate_peak_indices(S, theta, kappa)
    prom_map = {int(i): float(p) for i, p in zip(raw_peak_idx, raw_prom)}

    peaks_t_order = sorted(raw_peak_idx.tolist(), key=lambda j: float(t_s[j]))
    group_reps = temporal_grouping_representatives_by_delta(
        np.asarray(peaks_t_order, dtype=int),
        t_s,
        S,
        delta_arr,
        prom_map,
        group_gap_sec,
    )

    is_peak_arr = np.zeros(len(S), dtype=np.int8)
    for jj in peaks_t_order:
        is_peak_arr[int(jj)] = 1

    theta_ok = np.isfinite(theta)
    valid_candidates = np.where(theta_ok)[0].tolist()

    duration = float(np.max(t_s)) if len(t_s) > 0 else 0.0
    clip_duration_sec = float(t_s[-1]) if len(t_s) else 0.0

    min_spacing = max(
        1e-3,
        AUfm_SELECTION_MIN_GAP_FRAC_DURATION
        * (duration / max(float(n), 1.0)),
    )
    last_gap_used = min_spacing

    pool1 = _sort_indices_by_priority(group_reps, delta_arr, prom_map, S)
    chosen = _greedy_pick_with_spacing(pool1, [], t_s, n, min_spacing)

    if len(chosen) < n:
        remaining = [
            jj for jj in valid_candidates
            if jj not in chosen and jj >= W - 1
        ]
        pool2 = _sort_indices_by_priority(
            remaining, delta_arr, prom_map, S,
        )
        chosen = _greedy_pick_with_spacing(pool2, chosen, t_s, n, min_spacing)

    if len(chosen) < n:
        last_gap_used = relax = max(1e-4, min_spacing * 0.25)
        pool_rest = [
            jj for jj in valid_candidates
            if jj not in chosen and jj >= W - 1
        ]
        pool_rest_sorted = _sort_indices_by_priority(
            pool_rest, delta_arr, prom_map, S,
        )
        chosen = _greedy_pick_with_spacing(
            pool_rest_sorted, chosen, t_s, n, relax,
        )

    if len(chosen) < n:
        deficit_sorted = _sort_indices_by_priority(
            [jj for jj in valid_candidates if jj >= W - 1 and jj not in chosen],
            delta_arr,
            prom_map,
            S,
        )
        last_gap_used = 0.0
        for jj in deficit_sorted:
            if len(chosen) >= n:
                break
            chosen.append(int(jj))

    chosen = sorted(set(chosen), key=lambda j: float(t_s[j]))
    if len(chosen) < n:
        raise FrameSelectionError(
            "No hay suficientes índices con θ válido para seleccionar N="
            f"{n}: obtenidos {len(chosen)}."
        )

    selected_final_marker = np.zeros(len(S), dtype=np.int8)
    for jj in chosen:
        selected_final_marker[int(jj)] = 1

    return {
        "selected_transition_indices": chosen,
        "S": S,
        "theta": theta,
        "delta": delta_arr,
        "mu": mu,
        "mad": mad,
        "is_peak": is_peak_arr,
        "selected_final_marker": selected_final_marker,
        "prominence_by_idx": prom_map,
        "group_representative_indices": group_reps,
        "duration_sec_approx": clip_duration_sec,
        "raw_peak_indices": raw_peak_idx.tolist(),
        "min_spacing_used_sec_final": last_gap_used,
    }


def save_motion_timeline_artifacts(
    *,
    out_dir: Path,
    stem: str,
    t_s: np.ndarray,
    S: np.ndarray,
    mu: np.ndarray,
    mad: np.ndarray,
    theta: np.ndarray,
    delta_arr: np.ndarray,
    is_peak: np.ndarray,
    selected_final: np.ndarray,
    video_summary: dict[str, Any],
) -> tuple[Path | None, Path | None]:
    """Guarda CSV (columnas requeridas) + JSON resumen + figura PNG (S, θ, picos, δ)."""
    ensure_dir(out_dir)
    csv_path = (out_dir / f"{stem}_timeline.csv").resolve()

    with csv_path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(
            [
                "t_s",
                "S_t",
                "mu_t",
                "mad_t",
                "theta_t",
                "delta_t",
                "is_peak",
                "selected_final",
            ]
        )
        for i in range(len(S)):
            row = [
                f"{float(t_s[i]):.10g}",
                f"{float(S[i]):.10g}",
                "" if not np.isfinite(mu[i]) else f"{float(mu[i]):.10g}",
                "" if not np.isfinite(mad[i]) else f"{float(mad[i]):.10g}",
                ""
                if not np.isfinite(theta[i])
                else f"{float(theta[i]):.10g}",
                ""
                if not np.isfinite(delta_arr[i])
                else f"{float(delta_arr[i]):.10g}",
                int(is_peak[i]),
                int(selected_final[i]),
            ]
            w.writerow(row)

    json_side = csv_path.with_name(stem + "_summary.json")
    meta = dict(video_summary)
    meta["timeline_csv"] = str(csv_path)
    json_side.write_text(
        json.dumps(meta, indent=2, ensure_ascii=False, default=str),
        encoding="utf-8",
    )

    png_path: Path | None = None
    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt

        fig, (ax_top, ax_bot) = plt.subplots(
            2,
            1,
            figsize=(10, 6.2),
            sharex=True,
            gridspec_kw={"height_ratios": [1.55, 1.0]},
        )
        ax_top.plot(t_s, S, color="#374151", linewidth=1.2, label=r"$S(t)$")
        mt = np.isfinite(theta)
        ax_top.plot(
            t_s[mt],
            theta[mt],
            "--",
            color="#ef4444",
            linewidth=1.2,
            label=r"$\theta(t)$",
        )
        peak_ix = np.where(is_peak.astype(bool))[0]
        if peak_ix.size > 0:
            ax_top.scatter(
                t_s[peak_ix],
                S[peak_ix],
                s=42,
                c="#eab308",
                edgecolors="#854d0e",
                linewidths=0.6,
                marker="o",
                zorder=5,
                label="picos (candidatos)",
            )
        sel_ix = np.where(selected_final.astype(bool))[0]
        if sel_ix.size > 0:
            ax_top.scatter(
                t_s[sel_ix],
                S[sel_ix],
                s=74,
                c="#2563eb",
                edgecolors="#172554",
                linewidths=0.7,
                marker="v",
                zorder=6,
                label="selección final (N)",
            )
        md = np.isfinite(delta_arr)
        ax_bot.plot(
            t_s[md],
            delta_arr[md],
            color="#059669",
            linewidth=1.1,
            label=r"$\delta(t)=S(t)-\theta(t)$",
        )
        ax_bot.axhline(0.0, color="#94a3b8", linewidth=0.8, linestyle="-")
        if sel_ix.size > 0:
            ax_bot.scatter(
                t_s[sel_ix],
                delta_arr[sel_ix],
                s=62,
                c="#2563eb",
                edgecolors="#172554",
                linewidths=0.65,
                marker="v",
                zorder=5,
                label=r"$\delta$ en seleccionados",
            )
        ax_top.set_ylabel("intensidad de movimiento")
        ax_bot.set_ylabel(r"$\delta(t)$")
        ax_bot.set_xlabel("t [s]")
        ax_top.set_title("AUFM: $S$, umbral $\\theta$, picos y selección por $\\delta$")
        ax_top.legend(loc="upper right", fontsize=8)
        ax_bot.legend(loc="upper right", fontsize=8)
        ax_top.grid(alpha=0.28, linestyle="-", linewidth=0.55)
        ax_bot.grid(alpha=0.28, linestyle="-", linewidth=0.55)
        fig.tight_layout()
        png_path = (out_dir / f"{stem}_timeline.png").resolve()
        fig.savefig(png_path, dpi=140)
        plt.close(fig)
    except ImportError:
        _logger.warning(
            "matplotlib no instalado o fallo de importación; "
            "se omite el PNG del timeline."
        )

    return csv_path, png_path


def _resolve_strategy_storage(strategy_id: str) -> tuple[str, str]:
    """Devuelve (id_canónico, cadena persistida en metadata)."""
    sid = validate_selection_strategy(strategy_id)
    return sid, constants.FRAME_SELECTION_STRATEGY_STORAGE[sid]


def select_significant_frames(
    frames: list[np.ndarray],
    n: int,
    fps: float,
    *,
    persist_timeline: bool = True,
    strategy: str | None = None,
) -> dict[str, Any]:
    """Devuelve N índices según la estrategia AUFM indicada (global o ventanas)."""
    n = validate_n(n)
    if not isinstance(fps, (int, float)) or fps <= 0:
        raise FrameSelectionError(f"fps debe ser > 0, recibido: {fps!r}")

    if len(frames) < 2:
        raise FrameSelectionError(
            "Se requieren al menos 2 frames para flujo óptico, "
            f"recibido: {len(frames)}"
        )

    scores_list = compute_motion_scores(frames)
    M = len(scores_list)
    if M < n:
        raise FrameSelectionError(
            f"Candidatos insuficientes: {M} transiciones vs N={n}."
        )

    S = np.asarray(scores_list, dtype=float)
    t_s = _transition_times_sec(M, fps)

    strategy_id, strategy_storage = _resolve_strategy_storage(strategy)
    if strategy_id == constants.FRAME_SELECTION_STRATEGY_AUFM_EQUAL_WINDOWS:
        core = select_n_with_equal_windows_max_delta(
            S,
            t_s,
            n,
            W=AUfm_W_BASE,
            alpha=AUfm_ALPHA,
            kappa=AUfm_KAPPA,
        )
    else:
        core = select_n_with_aufm_delta(
            S,
            t_s,
            n,
            W=AUfm_W_BASE,
            alpha=AUfm_ALPHA,
            kappa=AUfm_KAPPA,
            group_gap_sec=AUfm_GROUP_GAP_SEC,
        )
    transit = core["selected_transition_indices"]

    selected_indices = [int(idx) + 1 for idx in transit]
    d_arr = core["delta"]
    prom_map = core["prominence_by_idx"]

    sel_scores: list[float] = []
    sel_deltas: list[float] = []
    sel_prom: list[float] = []
    for jj in transit:
        j = int(jj)
        sel_scores.append(float(S[j]))
        sel_deltas.append(
            float(d_arr[j]) if np.isfinite(d_arr[j]) else float("nan")
        )
        pr = prom_map.get(j)
        sel_prom.append(
            float(pr) if pr is not None and np.isfinite(pr) else float("nan")
        )

    selected_timestamps_sec = [fi / float(fps) for fi in selected_indices]

    if len(set(selected_indices)) != len(selected_indices):
        raise FrameSelectionError(
            f"Índices duplicados tras selección: {selected_indices}"
        )

    stem = "motion_" + datetime.now(timezone.utc).strftime(
        "%Y%m%d_%H%M%S_%f"
    )[:-3]
    out_dir = (settings.PROCESSED_DIR / "motion_timelines").resolve()

    window_mode = strategy_id == constants.FRAME_SELECTION_STRATEGY_AUFM_EQUAL_WINDOWS
    vid_summary = {
        "strategy": strategy_storage,
        "strategy_id": strategy_id,
        "W": AUfm_W_BASE,
        "alpha": AUfm_ALPHA,
        "kappa": AUfm_KAPPA,
        "group_gap_sec": AUfm_GROUP_GAP_SEC,
        "window_selection": window_mode,
        "window_bounds_sec": core.get("window_bounds_sec") if window_mode else None,
        "fallback_used": bool(core.get("fallback_used")),
        "fps": float(fps),
        "n_requested": int(n),
        "n_motion_samples": int(M),
        "min_spacing_sec_last": core["min_spacing_used_sec_final"],
        "delta_sel_mean": (
            float(np.nanmean(sel_deltas)) if sel_deltas else None
        ),
        "S_sel_mean": float(np.mean(sel_scores)),
        "raw_peaks_count": len(core["raw_peak_indices"]),
        "group_repr_count": len(core["group_representative_indices"]),
    }

    timeline_ctx = {
        "out_dir": out_dir,
        "stem": stem,
        "t_s": t_s,
        "S": S,
        "mu": core["mu"],
        "mad": core["mad"],
        "theta": core["theta"],
        "delta_arr": core["delta"],
        "is_peak": core["is_peak"],
        "selected_final": core["selected_final_marker"],
        "video_summary": vid_summary,
    }

    csv_p: Path | None = None
    png_p: Path | None = None
    if persist_timeline:
        csv_p, png_p = save_motion_timeline_artifacts(**timeline_ctx)

    result: dict[str, Any] = {
        "selected_indices": selected_indices,
        "selected_timestamps_sec": selected_timestamps_sec,
        "motion_scores": sel_scores,
        "selection_strategy": strategy_storage,
        "selection_strategy_id": strategy_id,
        "fallback_used": bool(core.get("fallback_used")),
        "fallback_reason": (
            f"aufm_window_deficit:{strategy_id}"
            if core.get("fallback_used")
            else None
        ),
        "aufm_timeline_csv": str(csv_p) if csv_p else None,
        "aufm_timeline_png": str(png_p) if png_p else None,
        "aufm_selected_deltas": sel_deltas,
        "aufm_selected_prominences": sel_prom,
        "_timeline_artifact_ctx": timeline_ctx,
    }

    _logger.info(
        "AUFM-δ: n=%d strategy=%s idx=%s timeline=%s raw_peaks=%d",
        n,
        strategy_storage,
        selected_indices,
        csv_p,
        len(core["raw_peak_indices"]),
    )
    return result