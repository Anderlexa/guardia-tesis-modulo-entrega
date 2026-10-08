"""guardia_tic — backend unificado sobre PostgreSQL.

Este paquete centraliza el acceso a datos del proyecto completo:
videos, lotes, variantes, corridas de IA, resultados, narrativas,
evidencias, artefactos de procesamiento y evaluación humana.

PostgreSQL (base `guardia_tic`) es la fuente principal de verdad.
Los archivos en disco quedan como origen histórico / staging.
"""

__version__ = "0.1.0"
