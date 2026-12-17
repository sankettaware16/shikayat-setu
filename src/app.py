"""Web app: a citizen page to file complaints and an officer desk to work through them.

Run with:  uvicorn src.app:app --port 8000
"""
import json
import random

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import config
from .desk import WARDS, Desk
from .embedder import Embedder, EmbeddingError

STATIC = config.ROOT / "src" / "static"

app = FastAPI(title="Shikayat Setu")
embedder = Embedder()
desk = Desk(embedder)


def load_split(name):
    path = config.DATA_DIR / f"complaints_{name}.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


if not desk.rows:
    desk.reset(load_split("history"))


class ComplaintIn(BaseModel):
    text: str = Field(min_length=3, max_length=config.MAX_TEXT_CHARS)
    ward: str | None = None
    force_new: bool = False


class DepartmentIn(BaseModel):
    department: str


class UrgentIn(BaseModel):
    urgent: bool


class CatalogueLineIn(BaseModel):
    department: str
    text: str = Field(min_length=5, max_length=300)


def check_issue(issue):
    if issue is None:
        raise HTTPException(404, "No such issue")
    return issue


@app.exception_handler(EmbeddingError)
async def embedding_error(request, error):
    return JSONResponse({"detail": str(error)}, status_code=502)


@app.get("/api/meta")
def meta():
    return {"departments": [{k: d[k] for k in ("id", "name", "name_hi")} for d in desk.departments],
            "wards": WARDS, "model": config.MODEL, "dimensions": config.DIM}


@app.get("/api/catalogue")
def catalogue():
    lines = {d["id"]: [] for d in desk.departments}
    for department, line in desk.catalogue:
        lines[department].append(line)
    return {"catalogue": lines, "urgent_signals": desk.signals}


@app.post("/api/catalogue")
def add_catalogue_line(body: CatalogueLineIn):
    if body.department not in {d["id"] for d in desk.departments}:
        raise HTTPException(400, "Unknown department")
    desk.add_catalogue_line(body.department, body.text)
    return {"catalogue_lines": len(desk.catalogue)}


@app.post("/api/analyze")
def analyze(body: ComplaintIn):
    """Shows what the desk would do with a complaint, without saving it."""
    result, _ = desk.analyze(body.text, body.ward)
    return result


@app.post("/api/complaints")
def submit(body: ComplaintIn):
    return desk.submit(body.text, body.ward, body.force_new)


@app.get("/api/issues")
def issues(status: str = "open"):
    return {"issues": desk.issues(status), "summary": desk.summary()}


@app.post("/api/issues/{issue_id}/confirm")
def confirm(issue_id: int, body: DepartmentIn):
    if body.department not in {d["id"] for d in desk.departments}:
        raise HTTPException(400, "Unknown department")
    return check_issue(desk.confirm(issue_id, body.department))


@app.post("/api/issues/{issue_id}/urgent")
def set_urgent(issue_id: int, body: UrgentIn):
    return check_issue(desk.set_urgent(issue_id, body.urgent))


@app.post("/api/issues/{issue_id}/resolve")
def resolve(issue_id: int):
    return check_issue(desk.resolve(issue_id))


@app.post("/api/complaints/{complaint_id}/split")
def split(complaint_id: int):
    return check_issue(desk.split(complaint_id))


@app.get("/api/samples")
def samples(n: int = 6):
    """Unseen sample complaints (the evaluation's test split) to try the desk with. No labels sent."""
    pool = load_split("test")
    seen = {row["text"] for row in desk.rows}
    fresh = [item for item in pool if item["text"] not in seen] or pool
    picked = random.sample(fresh, min(n, len(fresh)))
    return [{"text": item["text"], "ward": item["ward"], "lang": item["lang"]} for item in picked]


@app.post("/api/simulate")
def simulate(n: int = 12):
    """Feeds unseen sample complaints through the same pipeline a citizen's complaint takes.

    Half of the batch are second reports of incidents already picked, so repeats show up.
    """
    pool = load_split("test")
    seen = {row["text"] for row in desk.rows}
    fresh = [item for item in pool if item["text"] not in seen]
    by_incident = {}
    for item in fresh:
        by_incident.setdefault(item["incident_id"], []).append(item)
    incidents = random.sample(list(by_incident), min(max(n // 2, 1), len(by_incident)))
    batch = [item for incident in incidents for item in by_incident[incident][:2]][:n]
    random.shuffle(batch)
    results = [desk.submit(item["text"], item["ward"]) for item in batch]
    return {"submitted": len(results), "joined_existing": sum(r["joined_existing_issue"] for r in results)}


@app.post("/api/reset")
def reset():
    desk.reset(load_split("history"))
    return desk.summary()


@app.get("/api/model-calls")
def model_calls():
    return embedder.stats()


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


app.mount("/static", StaticFiles(directory=STATIC), name="static")
