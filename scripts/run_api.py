"""Run the FastAPI service locally."""

from __future__ import annotations

import uvicorn

from enterprise_assistant.api.app import create_app

app = create_app()

if __name__ == "__main__":
    uvicorn.run("scripts.run_api:app", host="127.0.0.1", port=8000, reload=False)
