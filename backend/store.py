"""Object writer for the worker and a separate read-only HTTP application."""
import os
import re
from uuid import uuid4

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, PlainTextResponse

from . import config

app = FastAPI(openapi_url=None)
KEY = re.compile(r"(uploads|games)/[a-f0-9-]+/[a-z]+\.(json|html|js|png|jpg|webp|mp4|txt)")
TYPES = {"html": "text/html", "js": "text/javascript", "mp4": "video/mp4",
         "json": "application/json", "png": "image/png", "jpg": "image/jpeg",
         "webp": "image/webp", "txt": "text/plain"}
HEADERS = {
    "Access-Control-Allow-Origin": "*",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "public,max-age=86400,immutable",
    "Content-Security-Policy": (
        "default-src 'none'; script-src 'self'; img-src 'self' data:; media-src 'self'; "
        "style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'; sandbox allow-scripts"
    ),
}


def path(key):
    if not KEY.fullmatch(key):
        raise ValueError("无效对象键")
    return config.DATA / "objects" / key


def put(key, data):
    dest = path(key)
    dest.parent.mkdir(parents=True, exist_ok=True)
    temp = dest.with_name(str(uuid4()) + ".tmp")
    try:
        temp.write_bytes(data)
        os.replace(temp, dest)
    finally:
        temp.unlink(missing_ok=True)


def get(key):
    return path(key).read_bytes()


@app.get("/health", response_class=PlainTextResponse)
def health():
    return "ok"


@app.api_route("/games/{folder}/{name}", methods=["GET", "HEAD"])
def serve(folder: str, name: str):
    key = f"games/{folder}/{name}"
    if not KEY.fullmatch(key) or not path(key).is_file():
        raise HTTPException(404, "Missing object")
    source = path(key)
    config.event("objects", key, source.stat().st_size)
    return FileResponse(source, headers=HEADERS, media_type=TYPES[source.suffix[1:]])
