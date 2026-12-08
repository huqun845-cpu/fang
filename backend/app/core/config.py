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
    session_days: int = 30
    # Page reads for rent/buy. Point this at a self-hosted Firecrawl to read pages without credits.
    firecrawl_scrape_url: str = "https://api.firecrawl.dev/v2/scrape"
    homes_scheduler: bool = True
    min_credits: int = 3000  # automatic collection pauses below this many Firecrawl credits
    homes_cities: str = "kl,sel"
    homes_deals: str = "rent,buy"
    homes_full_hours: float = 24
    homes_fresh_minutes: float = 60
    homes_max_pages: int = 3
    homes_max_fetches: int = 300
    homes_max_ai_pages: int = 20  # pages read by AI when a site's parser finds nothing (~5 credits each)
    homes_concurrency: int = 3  # pages fetched at once; Firecrawl queues or answers 429 past its plan's limit
    homes_max_details_free: int = 2000  # with a self-hosted Firecrawl reading pages costs nothing
    homes_max_details: int = 150  # listing pages read per sweep for coordinates and photos
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    @property
    def cors_origin_list(self) -> list[str]:
        return [x.strip() for x in self.cors_origins.split(",") if x.strip()]

settings = Settings()


def free_fetches() -> bool:
    """True when pages are read through a self-hosted Firecrawl, so reading more costs no credits."""
    url = (settings.firecrawl_scrape_url or "").strip()
    return bool(url) and "api.firecrawl.dev" not in url
