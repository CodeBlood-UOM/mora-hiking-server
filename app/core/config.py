from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str
    secret_key: str
    cors_origins: str = "http://localhost:3000"
    access_token_expire_minutes: int = 60  # how long a login token stays valid

    model_config = SettingsConfigDict(env_file=".env")


settings = Settings()