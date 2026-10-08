"""Análisis sistemático global de lotes (tesis GUARDIA TIC)."""

__all__ = ["run_global_analysis"]


def run_global_analysis(*args, **kwargs):
    from evaluation.global_analysis.run import run_global_analysis as _run

    return _run(*args, **kwargs)
