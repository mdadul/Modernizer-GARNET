from __future__ import annotations
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    modernizer_web_host: str = "127.0.0.1"
    modernizer_web_port: int = 8765
    modernizer_cors_origins: str = "http://127.0.0.1:5173,http://localhost:5173"
    modernizer_web_dist: str = ""
    modernizer_web_root: str = ""
    modernizer_web_data: str = ""
    modernizer_web_reload: bool = False
    modernizer_github_webhook_secret: str = ""
    langsmith_api_key: str = ""
    langsmith_tracing: bool = False
    langsmith_project: str = "legacy-modernizer"
    bedrock_model_id: str = ""
    aws_region: str = ""

    model_config = {"env_file": ".env", "extra": "allow"}


settings = Settings()
