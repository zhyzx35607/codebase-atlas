"""Configuration reads for the sample service."""

import os

# Keep local development usable when DATABASE_URL is not set.
DATABASE_URL = os.environ.get("DATABASE_URL", "sqlite:///./catalog.sqlite3")
API_TOKEN = os.getenv("API_TOKEN", "")
