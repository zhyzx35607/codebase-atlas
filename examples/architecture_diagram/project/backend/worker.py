from frontend.api import endpoint

from backend.internal.store import load


def run() -> str:
    return endpoint() + load()
