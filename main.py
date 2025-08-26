from fastapi import FastAPI, UploadFile, File, Form, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from pydantic_settings import BaseSettings
from pathlib import Path
from typing import Optional
import base64, shutil, os, mimetypes, time

class Settings(BaseSettings):
    BASE_DIR: Path = Path(os.getenv("BASE_DIR", "./test_folder")).resolve()

settings = Settings()
app = FastAPI(title="File Hub", version="1.0")

from fastapi.middleware.cors import CORSMiddleware

# If you know your frontend origins, list them explicitly:
# e.g. React dev server, Vite, Next.js, your prod domain, etc.
ALLOWED_ORIGINS = [
    "http://localhost:3000",
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "https://your-frontend.example.com",
]

app.add_middleware(
    CORSMiddleware,
    # allow_origins=ALLOWED_ORIGINS,   # use ["*"] for open dev, see note below
    allow_origins=["*"],
    allow_credentials=True,          # set to True only if you send cookies/auth
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["*"],             # or list specific headers you use
    expose_headers=["Content-Disposition"],  # helpful for downloads/filenames
    max_age=3600,                    # cache preflight for an hour
)


def safe_path(rel: str) -> Path:
    # Normalize and ensure within BASE_DIR
    p = (settings.BASE_DIR / rel).resolve()
    try:
        p.relative_to(settings.BASE_DIR)
    except ValueError:
        raise HTTPException(status_code=400, detail="Path escapes BASE_DIR")
    return p

def stat_entry(p: Path) -> dict:
    s = p.stat()
    is_dir = p.is_dir()
    return {
        "name": p.name,
        "path": str(p.relative_to(settings.BASE_DIR)),
        "type": "dir" if is_dir else "file",
        "entityType": "Folder" if is_dir else "File",  # human-friendly alias
        "size": s.st_size,
        "mtime": int(s.st_mtime),
    }

class WriteTextIn(BaseModel):
    path: str
    content_base64: Optional[str] = None   # for binary/text
    text: Optional[str] = None             # convenience for utf-8 text
    overwrite: bool = True
    create_dirs: bool = True

class WriteToFileIn(BaseModel):
    path: str
    content_base64: Optional[str] = None
    text: Optional[str] = None
    overwrite: bool = True                 # overwrite if not appending
    append: bool = False                   # set True to append
    create_dirs: bool = True

class MoveIn(BaseModel):
    src: str
    dst: str
    overwrite: bool = False

@app.get("/")
def root():
    return {
        "status": "ok",
        "message": "File Hub API is running 🚀",
        "base_dir": str(settings.BASE_DIR),
        "time": int(time.time())
    }

@app.get("/healthz")
def health():
    return {"ok": True, "time": int(time.time())}

@app.get("/api/ls")
def list_dir(path: str = ""):
    target = safe_path(path)
    if not target.exists():
        raise HTTPException(status_code=404, detail="Not found")
    if target.is_file():
        return stat_entry(target)
    entries = []
    for child in sorted(target.iterdir(), key=lambda p: (p.is_file(), p.name.lower())):
        entries.append(stat_entry(child))
    return {"path": path, "entries": entries}

@app.get("/api/tree")
def tree(path: str = "", depth: int = 2):
    base = safe_path(path)
    if not base.exists():
        raise HTTPException(status_code=404, detail="Not found")
    if depth < 0 or depth > 10:
        raise HTTPException(status_code=400, detail="depth 0..10")
    def walk(p: Path, d: int) -> dict:
        node = stat_entry(p)
        if p.is_dir() and d > 0:
            node["children"] = [
                walk(c, d-1) for c in sorted(p.iterdir(), key=lambda x: (x.is_file(), x.name.lower()))
            ]
        return node
    return walk(base, depth)

@app.get("/api/file")
def read_file(path: str, as_base64: bool = False):
    p = safe_path(path)
    if not p.exists() or not p.is_file():
        raise HTTPException(status_code=404, detail="Not found")
    if as_base64:
        data = p.read_bytes()
        return {"path": path, "content_base64": base64.b64encode(data).decode("ascii")}
    mime, _ = mimetypes.guess_type(p.name)
    return StreamingResponse(open(p, "rb"), media_type=mime or "application/octet-stream")

@app.get("/api/download")
def download(path: str):
    p = safe_path(path)
    if not p.is_file():
        raise HTTPException(status_code=404, detail="Not found")
    mime, _ = mimetypes.guess_type(p.name)
    headers = {"Content-Disposition": f'attachment; filename="{p.name}"'}
    return StreamingResponse(open(p, "rb"), media_type=mime or "application/octet-stream", headers=headers)

@app.put("/api/file")
def write_file(body: WriteTextIn):
    p = safe_path(body.path)
    if p.exists() and not body.overwrite:
        raise HTTPException(status_code=409, detail="File exists")
    if body.create_dirs:
        p.parent.mkdir(parents=True, exist_ok=True)
    if body.text is not None:
        p.write_text(body.text, encoding="utf-8")
    elif body.content_base64 is not None:
        p.write_bytes(base64.b64decode(body.content_base64))
    else:
        raise HTTPException(status_code=400, detail="Provide text or content_base64")
    return stat_entry(p)

@app.post("/api/write_to_file")
def write_to_file(body: WriteToFileIn):
    """
    Create/overwrite/append to a file.
    - If append=True: appends text/bytes to existing (creates file if missing).
    - Else: overwrites the file (unless overwrite=False and file exists).
    """
    p = safe_path(body.path)
    if body.create_dirs:
        p.parent.mkdir(parents=True, exist_ok=True)

    if not body.append and p.exists() and not body.overwrite:
        raise HTTPException(status_code=409, detail="File exists")

    if body.text is None and body.content_base64 is None:
        raise HTTPException(status_code=400, detail="Provide text or content_base64")

    if body.append:
        # Append mode (text -> utf-8; base64 -> raw bytes)
        if body.text is not None:
            with open(p, "a", encoding="utf-8") as f:
                f.write(body.text)
        else:
            with open(p, "ab") as f:
                f.write(base64.b64decode(body.content_base64))
    else:
        # Overwrite mode
        if body.text is not None:
            p.write_text(body.text, encoding="utf-8")
        else:
            p.write_bytes(base64.b64decode(body.content_base64))

    return stat_entry(p)

@app.post("/api/folder")
def create_folder(path: str):
    p = safe_path(path)
    p.mkdir(parents=True, exist_ok=True)
    return stat_entry(p)

@app.post("/api/upload")
async def upload(path: str = Form(...), file: UploadFile = File(...), overwrite: bool = Form(True)):
    dst = safe_path(path)
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists() and not overwrite:
        raise HTTPException(status_code=409, detail="File exists")
    with open(dst, "wb") as out:
        shutil.copyfileobj(file.file, out)
    return stat_entry(dst)

@app.post("/api/move")
def move(body: MoveIn):
    src = safe_path(body.src)
    dst = safe_path(body.dst)
    if not src.exists():
        raise HTTPException(status_code=404, detail="Source not found")
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists():
        if body.overwrite:
            if dst.is_dir():
                shutil.rmtree(dst)
            else:
                dst.unlink()
        else:
            raise HTTPException(status_code=409, detail="Destination exists")
    shutil.move(str(src), str(dst))
    return {"moved": True, "from": body.src, "to": body.dst}

@app.delete("/api/delete")
def delete(path: str, recursive: bool = False):
    p = safe_path(path)
    if not p.exists():
        raise HTTPException(status_code=404, detail="Not found")
    if p.is_dir():
        if recursive:
            shutil.rmtree(p)
        else:
            try:
                p.rmdir()
            except OSError:
                raise HTTPException(status_code=400, detail="Directory not empty; use recursive=true")
    else:
        p.unlink()
    return {"deleted": True, "path": path}
