"""Configuration lue depuis les variables d'environnement."""
import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env")


def _bool(name: str, default: bool) -> bool:
    return os.getenv(name, str(default)).strip().lower() in ("1", "true", "yes", "on")


class Settings:
    @property
    def llm_api_key(self) -> str:
        # LLM_API_KEY, ou OPENROUTER_API_KEY (ancien nom, conservé pour compatibilité).
        return os.getenv("LLM_API_KEY") or os.getenv("OPENROUTER_API_KEY", "")

    @property
    def llm_base_url(self) -> str:
        """URL d'une API compatible OpenAI (sans /chat/completions)."""
        return os.getenv("LLM_BASE_URL", "https://openrouter.ai/api/v1").rstrip("/")

    @property
    def llm_model(self) -> str:
        return os.getenv("LLM_MODEL", "")

    @property
    def use_mocks(self) -> bool:
        if os.getenv("USE_MOCK_LLM", "").strip():
            return _bool("USE_MOCK_LLM", True)
        # USE_MOCKS explicite : on le respecte (utile pour Ollama, qui n'a pas de clé).
        explicit = os.getenv("USE_MOCKS")
        if explicit is not None and explicit.strip() != "":
            return _bool("USE_MOCKS", True)
        # Sinon : sans clé, on bascule automatiquement en mode simulé.
        return not self.llm_api_key

    # --- Transcription audio/vidéo (STT) ---
    @property
    def stt_provider(self) -> str:
        """'api' (service compatible OpenAI /audio/transcriptions) ou 'local' (faster-whisper sur CPU)."""
        return os.getenv("STT_PROVIDER", "api").strip().lower()

    @property
    def stt_base_url(self) -> str:
        return os.getenv("STT_BASE_URL", "https://api.groq.com/openai/v1").rstrip("/")

    @property
    def stt_api_key(self) -> str:
        return os.getenv("STT_API_KEY", "")

    @property
    def stt_model(self) -> str:
        return os.getenv("STT_MODEL", "")

    @property
    def local_whisper_model(self) -> str:
        return os.getenv("LOCAL_WHISPER_MODEL", "small")

    @property
    def app_api_key(self) -> str:
        return os.getenv("APP_API_KEY", "")

    @property
    def max_upload_bytes(self) -> int:
        return int(os.getenv("MAX_UPLOAD_MB", "10")) * 1024 * 1024

    @property
    def data_dir(self) -> Path:
        p = Path(os.getenv("DATA_DIR", "./data"))
        p.mkdir(parents=True, exist_ok=True)
        return p


settings = Settings()
