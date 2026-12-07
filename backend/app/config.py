"""Configuración de la aplicación leída desde variables de entorno (.env)."""

from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

APP_NAME = "MercaNova"
APP_VERSION = "0.1.0"


class Settings(BaseSettings):
    """Variables de entorno de MercaNova; cada una está documentada en .env.example."""

    model_config = SettingsConfigDict(env_file=("../.env", ".env"), env_file_encoding="utf-8", extra="ignore")

    # LLM
    llm_provider: Literal["ollama", "openai"] = "ollama"
    ollama_base_url: str = "http://localhost:11434"
    llm_model: str = "qwen2.5:7b"
    embedding_model: str = "bge-m3"
    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"
    llm_timeout_seconds: int = Field(default=60, ge=5, le=600)
    llm_max_attempts: int = Field(default=3, ge=1, le=5)
    llm_max_output_tokens: int = Field(default=400, ge=64, le=4000)
    # Precarga del modelo al arrancar y cuánto tiempo queda cargado sin uso (formato de Ollama: "30m", "24h", "-1").
    llm_preload: bool = True
    llm_keep_alive: str = "24h"
    # bge-m3 en CPU por defecto: en una GPU chica compite con el modelo de chat y lo desaloja (D-32).
    embedding_use_gpu: bool = False
    # Cuánto esperan la precarga y la indexación a que ollama-init termine de bajar los modelos (D-41).
    ollama_models_warn_seconds: int = Field(default=1800, ge=0, le=14400)

    # Voz (D-30)
    whisper_model: str = "small"
    whisper_device: str = "cpu"
    whisper_compute_type: str = "int8"
    whisper_cache_dir: str = "./var/whisper"
    whisper_preload: bool = True

    # Persistencia
    database_url: str = "sqlite:///./var/mercanova.db"
    chroma_path: str = "./var/chroma"
    dataset_path: str = "../data/MercaNova_dataset_obligatorio_2.xlsx"

    # Harness del agente (stop conditions)
    max_agent_steps: int = Field(default=6, ge=1, le=20)
    agent_timeout_seconds: int = Field(default=150, ge=5, le=600)
    agent_max_tokens: int = Field(default=12000, ge=500)
    chat_history_turns: int = Field(default=3, ge=0, le=20)

    # Checkout
    checkout_token_ttl_seconds: int = Field(default=600, ge=30)

    # Observabilidad
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"


# Devuelve la configuración cacheada para no releer el entorno en cada request.
@lru_cache
def get_settings() -> Settings:
    """Devuelve la instancia única de Settings."""
    return Settings()
