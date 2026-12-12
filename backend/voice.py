import base64
import binascii
import json
import os
from uuid import uuid4
from urllib.error import URLError
from urllib.request import Request, urlopen

from fastapi import HTTPException
from pydantic import BaseModel, Field


class VoiceRequest(BaseModel):
    audio_base64: str = Field(min_length=16, max_length=4_000_000)


def transcribe_meal(recording: VoiceRequest) -> str:
    key = os.getenv("OPENAI_API_KEY")
    if not key:
        raise HTTPException(status_code=503, detail="Voice logging is not configured.")
    try:
        audio = base64.b64decode(recording.audio_base64, validate=True)
    except (binascii.Error, ValueError):
        raise HTTPException(status_code=422, detail="Invalid audio recording.") from None

    if audio.startswith(b"\x1a\x45\xdf\xa3"):
        filename, media_type = "meal.webm", "audio/webm"
    elif audio[4:8] == b"ftyp":
        filename, media_type = "meal.m4a", "audio/mp4"
    else:
        raise HTTPException(status_code=422, detail="Use a WebM or M4A recording.")

    boundary = uuid4().hex
    body = (
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"model\"\r\n\r\n"
        f"gpt-4o-mini-transcribe\r\n--{boundary}\r\n"
        f"Content-Disposition: form-data; name=\"file\"; filename=\"{filename}\"\r\n"
        f"Content-Type: {media_type}\r\n\r\n"
    ).encode() + audio + f"\r\n--{boundary}--\r\n".encode()
    request = Request(
        "https://api.openai.com/v1/audio/transcriptions",
        data=body,
        headers={"Authorization": f"Bearer {key}", "Content-Type": f"multipart/form-data; boundary={boundary}"},
    )
    try:
        with urlopen(request, timeout=24) as response:
            transcript = json.load(response)["text"].strip()
    except (URLError, TimeoutError, ValueError, KeyError):
        raise HTTPException(status_code=502, detail="Couldn’t transcribe the recording.") from None
    return transcript
