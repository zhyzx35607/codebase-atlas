from backend.worker import run


def endpoint() -> str:
    return run()
