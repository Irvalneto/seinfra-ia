from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import AliasChoices, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DIMENSAO_EMBEDDING = 768  # casa com vector(768) em db/schema.sql
RAIZ_REPO = Path(__file__).resolve().parents[2]
Esforco = Literal["low", "medium", "high", "xhigh", "max"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = Field(
        "postgresql://postgres:postgres@localhost:5432/seinfra", alias="SEINFRA_DATABASE_URL"
    )
    gemini_api_key: str | None = Field(None, alias="GEMINI_API_KEY")
    embed_model: str = Field("gemini-embedding-001", alias="SEINFRA_GEMINI_EMBED_MODEL")
    embed_dim: int = Field(DIMENSAO_EMBEDDING, alias="SEINFRA_EMBED_DIM")
    ocr_model: str = Field("gemini-3.5-flash-lite", alias="SEINFRA_GEMINI_OCR_MODEL")
    # gemini-2.5-* não está disponível para contas novas; os Pro exigem faturamento ativo
    # (com faturamento: SEINFRA_GEMINI_PARECER_MODEL=gemini-pro-latest)
    chat_model: str = Field("gemini-3.8-flash", alias="SEINFRA_GEMINI_CHAT_MODEL")
    parecer_model: str = Field("gemini-3.8-flash", alias="SEINFRA_GEMINI_PARECER_MODEL")
    # usado quando o modelo principal segue sobrecarregado (503) após as novas tentativas; "" desliga
    modelo_reserva: str = Field("gemini-3.5-flash-lite", alias="SEINFRA_GEMINI_MODELO_RESERVA")
    # tempo-limite das chamadas aos modelos (Gemini e Claude); SEINFRA_GEMINI_TIMEOUT_S é o nome antigo
    llm_timeout_s: int = Field(120, validation_alias=AliasChoices("SEINFRA_LLM_TIMEOUT_S", "SEINFRA_GEMINI_TIMEOUT_S"))
    # provedor da conversa; a reserva vazia (automática) é o outro provedor quando a chave dele existe
    provedor: Literal["gemini", "claude", "nemotron"] = Field("gemini", alias="SEINFRA_PROVEDOR")
    provedor_reserva: Literal["gemini", "claude", "nemotron", "nenhum"] | None = Field(
        None, alias="SEINFRA_PROVEDOR_RESERVA")
    # SEINFRA_ANTHROPIC_API_KEY: nome alternativo para onde ANTHROPIC_API_KEY não chega (sessão cloud do Claude Code)
    anthropic_api_key: str | None = Field(
        None, validation_alias=AliasChoices("ANTHROPIC_API_KEY", "SEINFRA_ANTHROPIC_API_KEY"))
    claude_chat_model: str = Field("claude-opus-5-5", alias="SEINFRA_CLAUDE_CHAT_MODEL")
    claude_parecer_model: str = Field("claude-opus-5-5", alias="SEINFRA_CLAUDE_PARECER_MODEL")
    claude_ocr_model: str = Field("claude-opus-5-5", alias="SEINFRA_CLAUDE_OCR_MODEL")
    # profundidade de raciocínio do Claude por tipo de pedido: o controle de custo
    claude_esforco_consulta: Esforco = Field("low", alias="SEINFRA_CLAUDE_ESFORCO_CONSULTA")
    claude_esforco_analise: Esforco = Field("medium", alias="SEINFRA_CLAUDE_ESFORCO_ANALISE")
    claude_esforco_parecer: Esforco = Field("high", alias="SEINFRA_CLAUDE_ESFORCO_PARECER")
    # Nemotron (NVIDIA) por API no formato OpenAI; trocar o endereço serve a outro serviço compatível (ex.: OpenRouter)
    nvidia_api_key: str | None = Field(None, alias="NVIDIA_API_KEY")
    nemotron_base_url: str = Field("https://integrate.api.nvidia.com/v1", alias="SEINFRA_NEMOTRON_BASE_URL")
    nemotron_chat_model: str = Field("nvidia/nemotron-3-ultra-550b-a55b", alias="SEINFRA_NEMOTRON_CHAT_MODEL")
    nemotron_parecer_model: str = Field("nvidia/nemotron-3-ultra-550b-a55b", alias="SEINFRA_NEMOTRON_PARECER_MODEL")
    sessao_horas: int = Field(12, alias="SEINFRA_SESSAO_HORAS")
    uploads_dir: Path = Field(RAIZ_REPO / "dados" / "uploads", alias="SEINFRA_UPLOADS_DIR")
    max_upload_mb: int = Field(200, alias="SEINFRA_MAX_UPLOAD_MB")
    max_paginas: int = Field(2000, alias="SEINFRA_MAX_PAGINAS")
    retencao_dias: int = Field(90, alias="SEINFRA_RETENCAO_DIAS")
    ocr: Literal["gemini", "tesseract", "claude"] = Field("gemini", alias="SEINFRA_OCR")
    cookie_seguro: bool = Field(True, alias="SEINFRA_COOKIE_SEGURO")

    @field_validator("provedor_reserva", mode="before")
    @classmethod
    def _reserva_vazia_e_automatica(cls, v):
        return None if isinstance(v, str) and not v.strip() else v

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
