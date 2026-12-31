"""Serving node (runs on the cloud VM): ONNX inference plus utilisation telemetry. Auth: shared bearer token (NAEF_SERVE_TOKEN)."""
import base64, binascii, os, time
import numpy as np
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from pydantic import BaseModel, Field
from typing import Literal
from .engine import Engine
from .telemetry import Sampler

class Infer(BaseModel):
    workload: Literal["W1", "W2", "W3"]; variant: Literal["full", "int8"]
    dtype: Literal["float32", "int64"]; shape: list[int] = Field(min_length=1, max_length=4); data: str = Field(max_length=40_000_000)

def create_app(models_dir=None):
    eng = Engine(models_dir or os.environ.get("NAEF_MODELS_DIR", "data/models")); smp = Sampler(); app = FastAPI(title="Network-Aware Energy-efficient Framework serving node")
    token = os.environ.get("NAEF_SERVE_TOKEN", "")
    def auth(req: Request):
        if token and req.headers.get("authorization") != f"Bearer {token}": raise HTTPException(401, "bad token")
    @app.get("/health")
    def health(): return {"ok": True, "vcpus": os.cpu_count()}
    @app.post("/infer", dependencies=[Depends(auth)])
    def infer(b: Infer, resp: Response):
        if not (1 <= b.shape[0] <= 64) or any(d < 1 for d in b.shape): raise HTTPException(422, "batch must be 1..64 and dimensions positive")
        try:
            x = np.frombuffer(base64.b64decode(b.data, validate=True), dtype=b.dtype).reshape(b.shape)
        except (ValueError, binascii.Error):
            raise HTTPException(422, "payload does not match dtype/shape")
        want = [d for d in eng.session(b.workload, b.variant).get_inputs()[0].shape[1:]]
        if list(x.shape[1:]) != want: raise HTTPException(422, f"input shape must be [N, {', '.join(map(str, want))}]")
        out, comp = eng.infer(b.workload, b.variant, x.copy()); resp.headers["X-Compute-Ms"] = f"{comp * 1000:.3f}"
        return {"logits": base64.b64encode(out.astype(np.float32).tobytes()).decode(), "shape": list(out.shape), "compute_ms": comp * 1000}
    @app.post("/telemetry/start", dependencies=[Depends(auth)])
    def t_start(): smp.start(); return {"ok": True}
    @app.post("/telemetry/stop", dependencies=[Depends(auth)])
    def t_stop(): return {"samples": smp.stop()}
    return app

app = create_app() if os.environ.get("NAEF_SERVE_AUTOCREATE") else None
