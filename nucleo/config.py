"""Configuración externalizada y tipada para TutorHub (Twelve-Factor, factor III)."""

from functools import lru_cache

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Ajustes(BaseSettings):
    # frozen=True: la configuración es inmutable tras la carga.
    model_config = SettingsConfigDict(
        env_prefix="TH_",
        env_file=".env",
        frozen=True,
        extra="ignore",
    )

    servicio: str = "tutorhub"
    entorno: str = "dev"
    url_tutores: str = "http://tutores:8001"
    url_sesiones: str = "http://sesiones:8002"

    # Base de datos propia de cada servicio core (por defecto SQLite solo para desarrollo/pruebas).
    database_url: SecretStr = Field(
        default=SecretStr("sqlite+aiosqlite:///./local.db")
    )

    # Clave pública PEM (una línea con \n) o URL JWKS de un IdP externo.
    jwt_public_key: str = ""
    jwks_url: str = ""
    jwt_issuer: str = "https://auth.tutorhub.local/realms/th"
    jwt_audience: str = "tutorhub-api"
    jwt_algoritmo: str = "RS256"
    jwt_tolerancia_s: int = 30

    # Timeouts ajustados al arranque en frío del plan gratuito (un servicio dormido tarda ~1 min).
    timeout_total_ms: int = 75000
    timeout_conexion_ms: int = 15000
    timeout_lectura_ms: int = 60000


@lru_cache
def ajustes() -> Ajustes:
    return Ajustes()
