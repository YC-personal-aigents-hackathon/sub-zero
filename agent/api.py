"""FastAPI skeleton (owner: shyam-1905). Contract: specs/001-cancel-subscription-agent/contracts/agent-api.md"""
from fastapi import FastAPI

from agent import config, trace

app = FastAPI(title="subzero-agent")


@app.on_event("startup")
def _startup():
    trace.init()


@app.get("/health")
def health():
    return {"ok": True, "missing_env": config.missing()}


@app.post("/chat")
def chat(body: dict):
    raise NotImplementedError("T0xx")


@app.post("/approve")
def approve(body: dict):
    raise NotImplementedError("T0xx")
