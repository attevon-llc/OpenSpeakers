from __future__ import annotations

import secrets
from functools import lru_cache

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Application
    ENVIRONMENT: str = "development"
    # Empty default so we can require it in non-dev at boot time.
    SECRET_KEY: str = ""
    LOG_LEVEL: str = "INFO"

    # Database
    POSTGRES_HOST: str = "localhost"
    POSTGRES_PORT: int = 5432
    POSTGRES_DB: str = "openspeakers"
    POSTGRES_USER: str = "openspeakers"
    POSTGRES_PASSWORD: str = "openspeakers"

    @property
    def DATABASE_URL(self) -> str:
        return (
            f"postgresql+psycopg://{self.POSTGRES_USER}:{self.POSTGRES_PASSWORD}"
            f"@{self.POSTGRES_HOST}:{self.POSTGRES_PORT}/{self.POSTGRES_DB}"
        )

    # Redis / Celery
    REDIS_HOST: str = "localhost"
    REDIS_PORT: int = 6379
    REDIS_PASSWORD: str = ""
    # If explicitly set, use as-is. Otherwise, constructed from REDIS_HOST/PORT below.
    CELERY_BROKER_URL: str = ""
    CELERY_RESULT_BACKEND: str = ""

    @model_validator(mode="after")
    def _build_celery_urls(self) -> Settings:
        auth = f":{self.REDIS_PASSWORD}@" if self.REDIS_PASSWORD else ""
        base = f"redis://{auth}{self.REDIS_HOST}:{self.REDIS_PORT}"
        if not self.CELERY_BROKER_URL:
            self.CELERY_BROKER_URL = f"{base}/0"
        if not self.CELERY_RESULT_BACKEND:
            self.CELERY_RESULT_BACKEND = f"{base}/1"
        return self

    # GPU
    GPU_DEVICE_ID: int = 0
    # Host indexes of every card the stack may use, comma-separated; empty = GPU_DEVICE_ID.
    # No setting made in the UI reaches a card outside this list.
    ALLOWED_GPUS: str = ""
    GPU_DEVICE: str = "cuda"
    # Cap per worker; empty = the whole card.
    GPU_MEMORY_LIMIT_GB: float | None = None
    # Seconds an unused model stays loaded (0 = until another model needs the GPU).
    MODEL_IDLE_TIMEOUT: int = 300
    # A load plus generation running longer than this is hung: the job fails, the worker exits.
    MAX_GENERATION_SECONDS: int = 900

    @field_validator("GPU_MEMORY_LIMIT_GB", mode="before")
    @classmethod
    def _empty_limit_is_none(cls, value: object) -> object:
        return None if value == "" else value

    # File paths
    AUDIO_OUTPUT_DIR: str = "./audio_output"
    # Where the containers mount MODEL_STORE_DIR; a model is listed only if its ``requires`` are here.
    MODEL_STORE_ROOT: str = "/models"
    # The host folder mounted there, as configured; only shown to the user.
    MODEL_STORE_DIR: str = ""

    # Models
    ENABLED_MODELS: str = ""  # comma-separated; empty = all registered models
    VIBEVOICE_MODEL_PATH: str = "microsoft/VibeVoice-Realtime-0.5B"
    VIBEVOICE_1P5B_MODEL_PATH: str = "microsoft/VibeVoice-1.5B"
    FISH_SPEECH_MODEL_PATH: str = "fishaudio/s2-pro"
    VIBEVOICE_7B_MODEL_PATH: str = "/models/vibevoice/VibeVoice-Large"
    QWEN3_TTS_MODEL_PATH: str = "Qwen/Qwen3-TTS"
    KOKORO_MODEL_PATH: str = "hexgrad/Kokoro-82M"

    # Reference-audio transcription (faster-whisper, runs in worker-asr).
    # Default is the 460 MB ``small`` checkpoint — markedly more accurate than
    # ``base`` on accented / noisy speech, still fast on CPU (~1-2 s for a 10 s
    # clip in int8 mode). Available sizes (rough size / quality tradeoff):
    #   - ``tiny``           (~75 MB) — fastest, lowest quality
    #   - ``base``           (~140 MB) — fast, ok quality
    #   - ``small``          (~460 MB) — balanced (default)
    #   - ``medium``         (~1.5 GB) — better, slower CPU
    #   - ``large-v3``       (~3 GB) — best, GPU recommended
    #   - ``large-v3-turbo`` (~1.6 GB) — near-large quality, ~4x faster
    WHISPER_MODEL: str = "small"
    WHISPER_DEVICE: str = "cpu"
    WHISPER_COMPUTE_TYPE: str = "int8"
    # Master kill switch for the ASR pipeline. When ``False``, voice profile
    # uploads no longer dispatch the auto-transcribe task and rely on manual
    # entry only.
    AUTO_TRANSCRIBE_REFERENCES: bool = True
    # Optional OpenAI-compatible transcription endpoint; empty = the local worker only.
    ASR_BASE_URL: str = ""
    ASR_API_KEY: str = ""
    ASR_MODEL: str = "whisper-1"
    # F5-TTS-specific opt-out: when ``False`` the F5 model will refuse to
    # invoke its built-in Whisper fallback for missing transcripts (avoids a
    # surprise 600 MB download in the worker container).
    F5_TTS_AUTO_TRANSCRIBE: bool = True

    # OpenAI-compatible API. An empty token means no authentication on /v1.
    API_TOKEN: str = ""
    # Largest recording taken for transcription, conversion, editing or a further clip.
    MAX_UPLOAD_MB: int = 50
    OPENAI_WAIT_SECONDS: float = 300  # Open WebUI's default client timeout

    # CORS — comma-separated origins. The defaults cover the standard dev setup
    # (Vite on 5173, docker-compose mapping to 5200, and the docker network).
    CORS_ALLOW_ORIGINS: str = (
        "http://localhost:5173,http://localhost:5200,http://localhost:3000,http://frontend:5173"
    )

    @property
    def allowed_gpu_list(self) -> list[int]:
        listed = {int(part) for part in self.ALLOWED_GPUS.split(",") if part.strip()}
        return sorted(listed) or [self.GPU_DEVICE_ID]

    @property
    def default_gpu(self) -> int:
        allowed = self.allowed_gpu_list
        return self.GPU_DEVICE_ID if self.GPU_DEVICE_ID in allowed else allowed[0]

    @property
    def enabled_model_list(self) -> list[str]:
        if not self.ENABLED_MODELS:
            return []
        return [m.strip() for m in self.ENABLED_MODELS.split(",") if m.strip()]

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.CORS_ALLOW_ORIGINS.split(",") if o.strip()]

    @model_validator(mode="after")
    def _secret_key_required_in_non_dev(self) -> Settings:
        """Production / staging must supply SECRET_KEY via env. Dev gets an
        ephemeral random key so local runs never leak a default secret."""
        if not self.SECRET_KEY:
            if self.ENVIRONMENT.lower() == "development":
                self.SECRET_KEY = secrets.token_urlsafe(32)
            else:
                raise ValueError(
                    "SECRET_KEY must be set via environment variable when "
                    f"ENVIRONMENT={self.ENVIRONMENT!r} (only 'development' auto-generates)"
                )
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
