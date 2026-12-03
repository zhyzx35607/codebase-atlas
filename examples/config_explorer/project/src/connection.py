"""Open the service's database connection."""

import os


def database_url() -> str:
    # Production supplies the URL through the process environment.
    return os.getenv("DATABASE_URL", "sqlite:///./catalog.sqlite3")
