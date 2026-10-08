"""FastAPI application for the semantic evaluation system."""
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse

from semantic_evaluation.api.routes import router
from semantic_evaluation.config import RAW_CLIPS_DIR, COLLAGES_DIR
from semantic_evaluation.sampling.strata import STRATUM_BY_CODE

FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"

app = FastAPI(
    title="Guardia TIC — Evaluación Semántica",
    version="2.0.0",
    docs_url="/docs",
)

app.include_router(router)

app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR / "static")), name="static")
app.mount("/artifacts/clips", StaticFiles(directory=str(RAW_CLIPS_DIR.parent)), name="clips")
app.mount("/artifacts/collages", StaticFiles(directory=str(COLLAGES_DIR)), name="collages")


@app.get("/")
def serve_index():
    return FileResponse(str(FRONTEND_DIR / "index.html"))


@app.get("/evaluar")
def serve_evaluation():
    return FileResponse(str(FRONTEND_DIR / "evaluation.html"))


@app.get("/eval/{group_code}")
def serve_group_login(group_code: str):
    code = group_code.lower().strip()
    if code not in STRATUM_BY_CODE:
        raise HTTPException(status_code=404, detail="Grupo no válido. Usa /eval/g1 … /eval/g6.")
    return FileResponse(str(FRONTEND_DIR / "group.html"))
