"""Which model and backend she thinks with, and her personality (preset)."""
from fastapi import APIRouter
from pydantic import BaseModel

from process import backend
from process import config as cfg
from process import idle

router = APIRouter()


def barge_enabled():
    """Read on every call: presentation mode turns it off, since a busy room
    would keep cutting her off."""
    return bool(cfg.setting("barge_in", "enabled", True))


def _list_models(base_url, api_key):
    if not base_url:
        return []
    try:
        from openai import OpenAI
        c = OpenAI(api_key=api_key or "not-needed", base_url=base_url,
                   timeout=4.0, max_retries=0)
        return sorted(m.id for m in c.models.list().data)
    except Exception:
        return []


@router.get("/models")
def models_list():
    from concurrent.futures import ThreadPoolExecutor
    # Ask every backend at once, so one box that is off costs 4 seconds total
    # rather than 4 seconds each.
    with ThreadPoolExecutor(len(backend.BACKENDS)) as pool:
        found = list(pool.map(
            lambda b: _list_models(b["base_url"], b["api_key"]), backend.BACKENDS))
    out = {b["name"]: m for b, m in zip(backend.BACKENDS, found)}
    out.update({
        "backends": [{"name": b["name"], "label": b["label"], "models": m}
                     for b, m in zip(backend.BACKENDS, found)],
        "selected": backend.models(),
        "mode": backend.mode(),
        "current": backend.current(),
        **_preset_info(),
    })
    return out


class ModelIn(BaseModel):
    backend: str
    model: str


@router.post("/model")
def model_set(body: ModelIn):
    try:
        backend.set_model(body.backend, body.model)
        backend.set_mode(body.backend)
    except ValueError as e:
        return {"ok": False, "error": str(e)}
    print(f"[llm] using {body.model} on {body.backend}", flush=True)
    return {"ok": True, "backend": body.backend, "model": body.model,
            "mode": backend.mode()}


class BackendIn(BaseModel):
    mode: str


@router.get("/backend")
def backend_get():
    return {
        "mode": backend.mode(),
        "current": backend.current(),
        "choices": list(backend.VALID),
    }


@router.post("/backend")
def backend_set(body: BackendIn):
    try:
        backend.set_mode(body.mode)
    except ValueError as e:
        return {"ok": False, "error": str(e), "mode": backend.mode()}
    print(f"[llm] backend switched to {backend.mode()}", flush=True)
    return {"ok": True, "mode": backend.mode(), "current": backend.current()}


def _preset_info():
    return {
        "preset": cfg.preset(),
        "presets": [{"name": n, "label": cfg.preset_label(n)} for n in cfg.presets()],
    }


@router.get("/preset")
def preset_get():
    return _preset_info()


class PresetIn(BaseModel):
    name: str


@router.post("/preset")
def preset_set(body: PresetIn):
    try:
        cfg.set_preset(body.name)
    except ValueError as e:
        return {"ok": False, "error": str(e), **_preset_info()}
    print(f"[config] personality switched to {cfg.preset_label(cfg.preset())}", flush=True)
    return {"ok": True, **_preset_info(), "idle": idle.status(),
            "barge_in": barge_enabled()}
