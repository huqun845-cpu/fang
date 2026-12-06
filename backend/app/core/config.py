from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "KL Stay Finder AI"
    app_env: str = "development"
    api_v1_prefix: str = "/api/v1"
    database_url: str = "sqlite:///./klstay.db"
    cors_origins: str = "http://localhost:3000,http://localhost:5173"
    firecrawl_api_key: str = ""
    stays_data_dir: str = "./data/stays"
    stays_scheduler: bool = True
    secrets_file: str = "./data/secrets.json"
    admin_password: str = ""
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    @property
    def cors_origin_list(self) -> list[str]:
        return [x.strip() for x in self.cors_origins.split(",") if x.strip()]

settings = Settings()
