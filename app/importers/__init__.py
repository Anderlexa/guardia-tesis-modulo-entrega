"""Importadores reproducibles por tipo de fuente (Fase 4).

Cada importador: lee fuente, valida estructura, carga a staging si aplica,
transforma, inserta en tablas finales, registra import_job y errores.
"""
