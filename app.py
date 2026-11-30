"""Lance le frontend et le backend FastAPI sur un seul serveur."""
import os

import uvicorn

if __name__ == "__main__":
    uvicorn.run("main:app", host="127.0.0.1", port=int(os.getenv("PORT", "8000")), reload=True)
