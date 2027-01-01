from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str
    secret_key: str
    cors_origins: str = "http://localhost:3000"
    access_token_expire_minutes: int = 60  # how long a login token stays valid

    # Optional admin account settings used by scripts/create_admin.py
    admin_email: str | None = None
    admin_password: str | None = None
    admin_full_name: str = "Mora Hiking Admin"
    admin_phone: str | None = None

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()
