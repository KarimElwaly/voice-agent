"""Local-only HTTP wrapper around the upstream Tiny Voca CPU model."""

from contextlib import asynccontextmanager
from threading import Lock
from typing import Literal

import numpy as np
import tiny_voca_neural
import torch
from fastapi import FastAPI
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response
from pydantic import BaseModel, Field

model = None
model_lock = Lock()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    global model
    torch.set_num_threads(1)
    model = tiny_voca_neural.load(
        "/opt/model/tiny-voca-neural-egyptian-code-switching.pt", device="cpu"
    )
    await run_in_threadpool(
        _synthesize, SynthesisRequest(text="\u0645\u0631\u062d\u0628\u0627", voice="arzcs_female")
    )
    yield
    model = None


app = FastAPI(lifespan=lifespan)


class SynthesisRequest(BaseModel):
    text: str = Field(min_length=1, max_length=8000)
    voice: Literal["arzcs_female", "arzcs_male"]


def _synthesize(req: SynthesisRequest) -> bytes:
    with model_lock:
        audio = tiny_voca_neural.speak(model, req.text, req.voice)
    return (np.clip(audio, -1.0, 1.0) * 32767).astype("<i2").tobytes()


@app.get("/healthz")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/synthesize")
async def synthesize(req: SynthesisRequest) -> Response:
    pcm = await run_in_threadpool(_synthesize, req)
    return Response(content=pcm, media_type="audio/pcm")
