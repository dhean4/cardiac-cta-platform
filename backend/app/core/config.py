from pydantic_settings import BaseSettings
from pathlib import Path
from typing import Optional


class Settings(BaseSettings):
    APP_NAME: str = "Cardiac CTA Platform"
    API_VERSION: str = "v1"
    DEBUG: bool = True

    # Storage
    UPLOAD_DIR: Path = Path("./data/uploads")
    PROCESSED_DIR: Path = Path("./data/processed")
    MODELS_DIR: Path = Path("./data/models")
    RESULTS_DIR: Path = Path("./data/results")

    # Database
    DATABASE_URL: str = "sqlite:///./cardiac_cta.db"

    # Redis / Celery
    REDIS_URL: str = "redis://localhost:6379/0"
    CELERY_BROKER_URL: str = "redis://localhost:6379/0"

    # ML Model settings
    SEGMENTATION_MODEL_PATH: Optional[str] = None
    DEVICE: str = "cpu"  # "cuda" for GPU
    BATCH_SIZE: int = 4
    INPUT_SIZE: tuple = (512, 512)

    # DICOM processing
    TARGET_SPACING: tuple = (0.5, 0.5, 0.5)  # mm
    HU_WINDOW_CENTER: int = 200
    HU_WINDOW_WIDTH: int = 800
    MIN_SLICES: int = 50

    # Quality control thresholds
    QC_MIN_SNR: float = 10.0
    QC_MIN_CONTRAST: float = 150.0
    QC_MAX_MOTION_SCORE: float = 0.3

    # JWT
    SECRET_KEY: str = "change-this-in-production"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60

    class Config:
        env_file = ".env"


settings = Settings()

# Ensure directories exist
for dir_path in [settings.UPLOAD_DIR, settings.PROCESSED_DIR, settings.MODELS_DIR, settings.RESULTS_DIR]:
    dir_path.mkdir(parents=True, exist_ok=True)
