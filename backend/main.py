from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, FileResponse, StreamingResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from urllib.parse import unquote
from pathlib import Path
import json
import asyncio

from backend.llm_utils import query_index_with_sources, update_filename_map


MAX_CONCURRENT_REQUESTS = 3
semaphore = asyncio.Semaphore(MAX_CONCURRENT_REQUESTS)
current_requests = 0
subscribers = set()

app = FastAPI()


app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# === Server-Sent Events ===
async def notify_status_change():
    status = {
        "active": current_requests,
        "waiting": len(semaphore._waiters) if semaphore._waiters else 0,
        "max": MAX_CONCURRENT_REQUESTS
    }
    for queue in subscribers.copy():
        try:
            await queue.put(json.dumps(status))
        except:
            subscribers.discard(queue)

@app.get("/status/stream")
async def status_stream():
    async def event_generator():
        queue = asyncio.Queue()
        subscribers.add(queue)
        try:
            while True:
                data = await queue.get()
                yield f"data: {data}\n\n"
        finally:
            subscribers.discard(queue)
    return StreamingResponse(event_generator(), media_type="text/event-stream")

# === POST /ask ===
@app.post("/ask")
async def ask(req: Request):
    global current_requests
    data = await req.json()
    question = data["question"]

    async with semaphore:
        current_requests += 1
        await notify_status_change()
        try:
            loop = asyncio.get_event_loop()
            answer, sources = await loop.run_in_executor(None, query_index_with_sources, question)
            return JSONResponse({"answer": answer, "sources": sources})
        finally:
            current_requests -= 1
            await notify_status_change()

# === pdf.worker.mjs вручную ===
@app.get("/build/pdf.worker.mjs")
def serve_pdf_worker_mjs():
    path = Path(__file__).resolve().parent / "frontend/pdfjs/build/pdf.worker.mjs"
    if not path.exists():
        return JSONResponse(status_code=404, content={"detail": "Worker not found"})
    with open(path, "rb") as f:
        content = f.read()
    return Response(content, media_type="application/javascript")

# === Автозагрузка filename_map.json ===
update_filename_map()
filename_map_path = Path(__file__).resolve().parent / "filename_map.json"
with open(filename_map_path, "r", encoding="utf-8") as f:
    FILENAME_MAP = json.load(f)

# === PDF отображение ===
@app.get("/pdf")
def get_pdf(filename: str):
    pdf_dir = Path("/app/backend/course_material")
    decoded = unquote(filename)
    real_filename = FILENAME_MAP.get(decoded)
    if not real_filename:
        return JSONResponse(status_code=404, content={"detail": f"File '{decoded}' not found in mapping"})
    file_path = pdf_dir / real_filename
    if file_path.exists():
        return FileResponse(file_path, media_type="application/pdf", headers={"Content-Disposition": f'inline; filename="{real_filename}"'})
    return JSONResponse(status_code=404, content={"detail": "File not found on disk"})

from unicodedata import normalize

@app.get("/pdf_proxy/{filename}")
def proxy_pdf(filename: str):
    decoded = unquote(filename).replace("+", " ").replace("\xa0", " ").strip()
    decoded = normalize("NFKC", decoded)

    real_filename = FILENAME_MAP.get(decoded)

    if not real_filename:
        for key in FILENAME_MAP:
            norm_key = normalize("NFKC", key).replace("\xa0", " ").strip()
            if norm_key == decoded:
                real_filename = FILENAME_MAP[key]
                break

    if not real_filename:
        return JSONResponse(status_code=404, content={"detail": f"File '{decoded}' not found in mapping"})

    file_path = Path("/app/backend/course_material") / real_filename
    if file_path.exists():
        return FileResponse(
            file_path,
            media_type="application/pdf",
            headers={"Content-Disposition": f'inline; filename=\"{real_filename}\"'}
        )
    return JSONResponse(status_code=404, content={"detail": f"File '{real_filename}' not found on disk"})


# === MIME Fix for StaticFiles (.mjs) ===
class CustomStaticFiles(StaticFiles):
    def lookup_mime_type(self, path: str) -> str:
        if path.endswith(".mjs"):
            return "application/javascript"
        return super().lookup_mime_type(path)

# === Монтируем статику ===
app.mount("/pdfjs", CustomStaticFiles(directory="frontend/pdfjs"), name="pdfjs")
app.mount("/", StaticFiles(directory="frontend", html=True), name="static")
