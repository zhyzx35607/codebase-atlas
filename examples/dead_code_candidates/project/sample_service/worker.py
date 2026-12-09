def normalize_name(value: str) -> str:
    return value.strip().lower()


def build_label(value: str) -> str:
    return f"item:{normalize_name(value)}"


def process_item(value: str) -> str:
    return build_label(value)


def startup_label() -> str:
    return "service-ready"


STARTUP_LABEL = startup_label()
