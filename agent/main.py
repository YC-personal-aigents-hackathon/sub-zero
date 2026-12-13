"""Production entry point:  uvicorn agent.main:create --factory

`agent.api.app` has no cancellation runtime configured (it returns 503 for a cancel). This builds
the real one and mounts the web chat on the same app, calling the chat handler in-process.
"""

from __future__ import annotations

from agent import api, runtime
from channels import web


def create(service=None):
    service = service or runtime.create_service()
    app = api.create_app(service)
    web.chat_fn = lambda channel, user_id, text: service.chat(api.ChatBody(channel=channel, user_id=user_id, text=text))
    app.include_router(web.router)
    return app

