from __future__ import annotations

import asyncio
import os
import re
import shutil
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Deque

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parent
ROOM_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,128}$")

app = FastAPI(title="Highrise Bot Studio", docs_url=None, redoc_url=None)


@dataclass
class BotSession:
    process: asyncio.subprocess.Process
    room_id: str
    logs: Deque[str] = field(default_factory=lambda: deque(maxlen=250))
    reader: asyncio.Task | None = None


session: BotSession | None = None
session_lock = asyncio.Lock()


class StartRequest(BaseModel):
    token: str = Field(min_length=8, max_length=512)
    room_id: str = Field(min_length=1, max_length=128)
    welcome: bool = False
    commands: bool = True
    welcome_text: str = Field(default="أهلًا بك في الغرفة! ✨", max_length=180)
    rules_text: str = Field(default="يرجى احترام الجميع واتباع قوانين الغرفة.", max_length=300)


async def capture_output(current: BotSession) -> None:
    assert current.process.stdout is not None
    while line := await current.process.stdout.readline():
        text = line.decode("utf-8", errors="replace").rstrip()
        # Avoid accidentally echoing a credential if the SDK includes argv in an error.
        text = text.replace(os.environ.get("HRBOTS_ACTIVE_TOKEN", "\0"), "[hidden]")
        current.logs.append(text[:1000])
    code = await current.process.wait()
    current.logs.append(f"[hrbots] انتهى اتصال البوت (رمز الخروج: {code}).")


@app.get("/")
async def home():
    return FileResponse(ROOT / "index.html")


@app.get("/api/status")
async def status():
    async with session_lock:
        current = session
        if current is None:
            return {"running": False, "room_id": None, "logs": []}
        running = current.process.returncode is None
        return {"running": running, "room_id": current.room_id, "logs": list(current.logs)[-80:]}


@app.post("/api/start")
async def start_bot(body: StartRequest):
    global session
    room_id = body.room_id.strip()
    token = body.token.strip()
    if not ROOM_ID_RE.fullmatch(room_id):
        raise HTTPException(422, "معرّف الغرفة غير صالح.")
    if not token:
        raise HTTPException(422, "أدخل رمز البوت.")
    executable = shutil.which("highrise")
    if executable is None:
        raise HTTPException(503, "لم يتم العثور على أمر highrise. ثبّت المتطلبات من README ثم أعد تشغيل الخادم.")

    async with session_lock:
        if session is not None and session.process.returncode is None:
            raise HTTPException(409, "يوجد بوت متصل بالفعل. أوقفه قبل تشغيل بوت آخر.")

        env = os.environ.copy()
        env.update({
            "HRBOTS_WELCOME": "1" if body.welcome else "0",
            "HRBOTS_COMMANDS": "1" if body.commands else "0",
            "HRBOTS_WELCOME_TEXT": body.welcome_text,
            "HRBOTS_RULES_TEXT": body.rules_text,
            "PYTHONUNBUFFERED": "1",
        })
        try:
            process = await asyncio.create_subprocess_exec(
                executable, "bot:Bot", room_id, token,
                cwd=str(ROOT), env=env,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT,
            )
        except OSError as exc:
            raise HTTPException(503, f"تعذّر بدء مشغّل Highrise: {exc}") from exc
        # Keep the token only in the SDK process arguments while it is running; never save it to disk or return it.
        session = BotSession(process=process, room_id=room_id)
        session.logs.append("[hrbots] جارٍ بدء اتصال Highrise…")
        session.reader = asyncio.create_task(capture_output(session))
        return {"running": True, "room_id": room_id, "message": "تم إرسال طلب الاتصال."}


@app.post("/api/stop")
async def stop_bot():
    global session
    async with session_lock:
        current = session
        if current is None or current.process.returncode is not None:
            return {"running": False, "message": "لا يوجد بوت يعمل الآن."}
        current.process.terminate()
    try:
        await asyncio.wait_for(current.process.wait(), timeout=8)
    except asyncio.TimeoutError:
        current.process.kill()
        await current.process.wait()
    if current.reader:
        await asyncio.gather(current.reader, return_exceptions=True)
    return {"running": False, "message": "تم إيقاف البوت."}
