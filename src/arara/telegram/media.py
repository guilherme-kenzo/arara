"""Media processing helpers for Telegram attachments."""

from __future__ import annotations

import logging
import tempfile
from pathlib import Path

import httpx
from telegram import Update
from telegram.ext import ContextTypes

logger = logging.getLogger(__name__)


async def transcribe_voice(file_path: Path, mode: str = "api") -> str:
    """Transcribe a voice/audio file.

    Args:
        file_path: Path to the downloaded audio file.
        mode: "api" for OpenAI Whisper API, "local" for whisper CLI.
    """
    if mode == "api":
        return await _transcribe_via_api(file_path)
    elif mode == "local":
        return await _transcribe_via_cli(file_path)
    else:
        raise ValueError(f"Unknown whisper mode: {mode}")


async def _transcribe_via_api(file_path: Path) -> str:
    """Transcribe using OpenAI Whisper API."""
    import os

    api_key = os.environ.get("OPENAI_API_KEY", "")
    async with httpx.AsyncClient() as client:
        with open(file_path, "rb") as f:
            response = await client.post(
                "https://api.openai.com/v1/audio/transcriptions",
                headers={"Authorization": f"Bearer {api_key}"},
                files={"file": (file_path.name, f, "audio/ogg")},
                data={"model": "whisper-1"},
                timeout=60.0,
            )
        response.raise_for_status()
        return response.json()["text"]


async def _transcribe_via_cli(file_path: Path) -> str:
    """Transcribe using local whisper CLI."""
    import asyncio

    proc = await asyncio.create_subprocess_exec(
        "whisper",
        str(file_path),
        "--output_format",
        "txt",
        "--model",
        "base",
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    stdout, stderr = await proc.communicate()
    if proc.returncode != 0:
        raise RuntimeError(f"Whisper CLI failed: {stderr.decode()}")
    # whisper outputs a .txt file next to the input
    txt_path = file_path.with_suffix(".txt")
    if txt_path.exists():
        return txt_path.read_text().strip()
    return stdout.decode().strip()


async def download_telegram_file(
    update: Update, context: ContextTypes.DEFAULT_TYPE, file_id: str, suffix: str = ""
) -> Path:
    """Download a Telegram file to a temporary location."""
    tg_file = await context.bot.get_file(file_id)
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=suffix)
    tmp.close()
    path = Path(tmp.name)
    await tg_file.download_to_drive(str(path))
    return path


async def process_voice(
    update: Update, context: ContextTypes.DEFAULT_TYPE, whisper_mode: str = "api"
) -> str:
    """Download and transcribe a voice message."""
    voice = update.message.voice or update.message.audio
    if voice is None:
        return ""

    path = await download_telegram_file(update, context, voice.file_id, suffix=".ogg")
    try:
        transcript = await transcribe_voice(path, mode=whisper_mode)
        return f"[Voice message transcript]: {transcript}"
    finally:
        path.unlink(missing_ok=True)


async def process_photo(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> str:
    """Download highest-res photo and return description text."""
    if not update.message.photo:
        return ""

    # Highest resolution is last in the list
    photo = update.message.photo[-1]
    path = await download_telegram_file(update, context, photo.file_id, suffix=".jpg")
    caption = update.message.caption or ""

    text = f"[Image attached: {path.name}]"
    if caption:
        text += f"\n{caption}"
    return text


async def process_document(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    workspace_path: Path | None = None,
) -> str:
    """Download document and return info text."""
    doc = update.message.document
    if doc is None:
        return ""

    suffix = Path(doc.file_name).suffix if doc.file_name else ""
    path = await download_telegram_file(update, context, doc.file_id, suffix=suffix)

    # Move to user workspace if provided
    if workspace_path:
        workspace_path.mkdir(parents=True, exist_ok=True)
        dest = workspace_path / (doc.file_name or path.name)
        path.rename(dest)
        path = dest

    caption = update.message.caption or ""
    text = f"[Document attached: {doc.file_name or path.name}, type={doc.mime_type}, size={doc.file_size}]"
    if caption:
        text += f"\n{caption}"
    return text
