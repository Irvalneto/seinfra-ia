from functools import lru_cache

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DIMENSAO_EMBEDDING = 768  # casa com vector(768) em db/schema.sql


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = Field(
        "postgresql://postgres:postgres@localhost:5432/seinfra", alias="SEINFRA_DATABASE_URL"
    )
    gemini_api_key: str | None = Field(None, alias="GEMINI_API_KEY")
    embed_model: str = Field("gemini-embedding-001", alias="SEINFRA_GEMINI_EMBED_MODEL")
    embed_dim: int = Field(DIMENSAO_EMBEDDING, alias="SEINFRA_EMBED_DIM")
    ocr_model: str = Field("gemini-2.5-flash", alias="SEINFRA_GEMINI_OCR_MODEL")
    # gemini-2.5-* não está disponível para contas novas; os Pro exigem faturamento ativo
    # (com faturamento: SEINFRA_GEMINI_PARECER_MODEL=gemini-pro-latest)
    chat_model: str = Field("gemini-3.8-flash", alias="SEINFRA_GEMINI_CHAT_MODEL")
    parecer_model: str = Field("gemini-3.8-flash", alias="SEINFRA_GEMINI_PARECER_MODEL")
    # usado quando o modelo principal segue sobrecarregado (503) após as novas tentativas; "" desliga
    modelo_reserva: str = Field("gemini-3.5-flash-lite", alias="SEINFRA_GEMINI_MODELO_RESERVA")
    gemini_timeout_s: int = Field(120, alias="SEINFRA_GEMINI_TIMEOUT_S")
    sessao_horas: int = Field(12, alias="SEINFRA_SESSAO_HORAS")
    cookie_seguro: bool = Field(True, alias="SEINFRA_COOKIE_SEGURO")

    @field_validator("embed_dim")
    @classmethod
    def _dim_fixa(cls, v: int) -> int:
        if v != DIMENSAO_EMBEDDING:
            raise ValueError(
                f"SEINFRA_EMBED_DIM deve ser {DIMENSAO_EMBEDDING} (dimensão fixa do schema); recebido {v}"
            )
        return v


@lru_cache
def get_settings() -> Settings:
    return Settings()
