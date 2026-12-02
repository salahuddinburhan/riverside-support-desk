import os
import uuid
from contextlib import contextmanager

import privacy
from langfuse import Langfuse
from langfuse.langchain import CallbackHandler

_client = None
_user_ids: dict[str, str] = {}


def tracing_enabled() -> bool:
    return bool(
        os.environ.get("LANGFUSE_PUBLIC_KEY") and os.environ.get("LANGFUSE_SECRET_KEY")
    )


def _mask(*, data, **kwargs):
    return privacy.mask_data(data)


def _get_client():
    global _client
    if _client is None:
        _client = Langfuse(mask=_mask)
        try:
            accepted = _client.auth_check()
        except Exception as error:
            accepted = False
            print(f"Langfuse check failed: {type(error).__name__}")
        if not accepted:
            print("LANGFUSE: the keys in .env were rejected or the server is not reachable. No traces will arrive.")
    return _client


@contextmanager
def langfuse_trace(trace_name: str, session_id: str, user_id: str):
    if not tracing_enabled():
        yield {}
        return
    client = _get_client()
    random_id = _user_ids.setdefault(user_id.lower(), "user-" + uuid.uuid4().hex[:12])
    try:
        yield {
            "run_name": trace_name,
            "callbacks": [CallbackHandler()],
            "metadata": {
                "langfuse_session_id": session_id,
                "langfuse_user_id": random_id,
            },
        }
    finally:
        client.flush()
