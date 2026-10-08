/**
 * Adaptador: respuesta API → view model de la HMI.
 * Deriva campos que el backend no expone (severidad, confianza, links evidencia-frame).
 */

import {
  inferSeverity,
  inferConfidence,
  recommendedAction,
} from "../utils/badges.js";
import { formatSeconds } from "../utils/format.js";

const FRAME_REF_RE = /(?:^f\s*(\d+)\s*:|frame\s*#?\s*(\d+))/i;

function buildFrames(pipelineSummary) {
  const timeline = Array.isArray(pipelineSummary?.selected_frame_timeline)
    ? pipelineSummary.selected_frame_timeline
    : [];
  const timestamps = pipelineSummary?.selected_timestamps_sec || [];
  const indices = pipelineSummary?.selected_indices || [];
  const scores = pipelineSummary?.motion_scores || [];

  if (timeline.length) {
    return timeline.map((item, idx) => ({
      position: Number(item.position) || idx + 1,
      frameIndex: item.frame_index ?? indices[idx] ?? null,
      timestampSec: Number(item.timestamp_sec),
      motionScore: item.motion_score ?? scores[idx] ?? null,
    }));
  }

  return timestamps.map((ts, idx) => ({
    position: idx + 1,
    frameIndex: indices[idx] ?? null,
    timestampSec: Number(ts),
    motionScore: scores[idx] ?? null,
  }));
}

function linkEvidences(evidences, frames, triggerFrameIndex) {
  return (evidences || []).map((text, idx) => {
    const match = String(text).match(FRAME_REF_RE);
    let framePos = null;
    if (match) {
      framePos = Number(match[1] || match[2]);
    }
    if (!framePos && frames.length) {
      framePos = Math.min(idx + 1, frames.length);
    }
    const frame = frames.find((f) => f.position === framePos) || null;
    const importance = framePos === triggerFrameIndex ? "high"
      : idx === 0 ? "medium" : "normal";
    return {
      id: "E" + (idx + 1),
      index: idx + 1,
      text: String(text),
      framePos,
      timestampSec: frame?.timestampSec ?? null,
      importance,
    };
  });
}

function formatTrigger(triggerFrameIndex, frames) {
  if (triggerFrameIndex == null) return "—";
  const frame = frames.find((f) => f.position === Number(triggerFrameIndex));
  if (frame && Number.isFinite(frame.timestampSec)) {
    return "Frame " + triggerFrameIndex + " · " + formatSeconds(frame.timestampSec);
  }
  return "Frame " + triggerFrameIndex;
}

function normalizeResponse(raw) {
  if (!raw) return null;
  return {
    success: raw.success !== false,
    uiState: raw.ui_state || (raw.success === false ? "error" : "success"),
    collageUrl: raw.collage_url || null,
    videoUrl: raw.video_url || null,
    pipelineSummary: raw.pipeline_summary || null,
    pipelineMetadataUrl: raw.pipeline_metadata_url || null,
    modelOutput: raw.model_output || null,
    modelName: raw.model_name || "",
    modelProvider: raw.model_provider || null,
    processingTimingsSec: raw.processing_timings_sec
      || raw.pipeline_summary?.processing_timings_sec
      || null,
    processingTimeSec: raw.processing_time_sec ?? null,
    error: raw.error || null,
    clipId: raw.clip_id
      || raw.pipeline_summary?.clip_id
      || null,
    operatorValidation: raw.operator_validation || null,
    hmiSemantics: raw.hmi_semantics || null,
    reopened: !!raw.reopened,
  };
}

function resolveValidation(data, options) {
  const fromApi = data.operatorValidation;
  if (fromApi && fromApi.status) return fromApi.status;
  if (options.validation) return options.validation;
  return "pending";
}

export function buildViewModel(rawResponse, options = {}) {
  const data = normalizeResponse(rawResponse);
  if (!data) return null;

  const ps = data.pipelineSummary || {};
  const mo = data.modelOutput || {};
  const frames = buildFrames(ps);
  const triggerFrameIndex = mo.trigger_frame_index ?? null;
  const semantics = data.hmiSemantics;
  const displayCategory = semantics?.category_label || mo.categoria_normalizada || mo.category;
  const dataAgeLabel = resolveDataAgeLabel(data);
  const semanticsHint = buildSemanticsHint({
    normalizationCorrected: !!mo.normalization_corrected,
    severitySource: semantics?.severity?.source,
  });
  const requiredActionLabel = data.success === false
    ? "Revisar error y reintentar"
    : (mo.category_slug === "sin_incidentes" || displayCategory?.includes("sin incidente")
      ? "Registrar observación"
      : recommendedAction((semantics?.severity || inferSeverity(displayCategory, mo.category_slug)).level));
  const severity = semantics?.severity
    || inferSeverity(displayCategory, semantics?.category_slug || mo.category_slug);
  const confidence = semantics?.confidence || inferConfidence(mo, ps);
  const evidences = linkEvidences(
    mo.evidencias_clave || mo.evidences,
    frames,
    triggerFrameIndex,
  );

  const eventSummary = data.success === false
    ? (data.error?.message || "Fallo del análisis.")
    : (mo.during || mo.before || "Sin lectura semántica disponible.");

  return {
    ...data,
    frames,
    triggerFrameIndex,
    triggerLabel: formatTrigger(triggerFrameIndex, frames),
    category: data.success === false
      ? (data.error?.code ? "Error · " + data.error.code : "Error de análisis")
      : (displayCategory || (data.reopened ? "Run reabierto" : "—")),
    categoryProbable: mo.categoria_probable || null,
    categoryNormalized: mo.categoria_normalizada || mo.category || null,
    categorySlug: mo.category_slug || null,
    normalizationCorrected: !!mo.normalization_corrected,
    normalizationReason: mo.normalization_reason || null,
    modelConfidence: typeof mo.confianza === "number" ? mo.confianza : null,
    severity,
    confidence,
    confidenceOrigin: confidence.origin || null,
    confidenceLabel: confidence.label
      || (confidence.origin === "model_confianza"
        ? Math.round((confidence.value || 0) * 100) + "% conf. (modelo)"
        : confidence.origin === "heuristic_motion"
          ? Math.round((confidence.value || 0) * 100) + "% conf. (estimada)"
          : "Confianza no disponible"),
    providerMeta: semantics?.provider || null,
    dataAgeLabel,
    semanticsHint,
    requiredActionLabel,
    evidences,
    eventSummary,
    recommendedAction: recommendedAction(severity.level),
    durationSec: ps.duration_sec ?? null,
    nRequested: ps.n_requested ?? null,
    motionTimelineUrl: ps.motion_timeline_url || null,
    fallbackUsed: semantics?.fallback?.used ?? !!ps.fallback_used,
    fallbackReason: semantics?.fallback?.reason || ps.fallback_reason || null,
    validation: resolveValidation(data, options),
    operatorValidation: data.operatorValidation || null,
    statusState: data.success === false ? "error"
      : data.reopened ? "reopened"
      : options.loading ? "loading"
      : data.modelOutput ? "ready"
      : ps.clip_id ? "partial"
      : "idle",
    statusLabel: data.success === false ? "Error"
      : data.reopened ? "Reabierto"
      : options.loading ? "Procesando"
      : data.modelOutput ? "Listo"
      : ps.clip_id ? "Parcial"
      : "Sin análisis",
  };
}

function resolveDataAgeLabel(data) {
  if (data.reopened) return "Reabierto desde disco";
  if (data.processingTimeSec != null) return "Recién procesado";
  return "—";
}

function buildSemanticsHint({ normalizationCorrected, severitySource }) {
  const parts = [];
  parts.push(normalizationCorrected ? "Categoría: postprocesada" : "Categoría: observada del modelo");
  if (severitySource === "taxonomy_v2_slug") parts.push("Severidad: taxonomía v2");
  else if (severitySource) parts.push("Severidad: " + severitySource);
  return parts.join(" · ");
}

export function buildReopenedViewModel(runData, validation) {
  return buildViewModel({
    success: true,
    ui_state: "success",
    collage_url: runData.collage_url,
    video_url: runData.video_url,
    pipeline_summary: runData.pipeline_summary,
    pipeline_metadata_url: runData.pipeline_metadata_url,
    model_output: runData.model_output,
    model_name: runData.model_name,
    model_provider: runData.model_provider,
    hmi_semantics: runData.hmi_semantics,
    processing_timings_sec: runData.processing_timings_sec,
    processing_time_sec: runData.processing_time_sec,
    clip_id: runData.clip_id,
    operator_validation: runData.operator_validation,
    reopened: true,
  }, { validation });
}
