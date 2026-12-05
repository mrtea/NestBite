"""Konfiguration ausschließlich über Umgebungsvariablen (siehe .env.example)."""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Datenbank: SQLite-Datei auf dem persistenten Volume
    database_url: str = "sqlite:////data/essensplaner.db"

    # Zeitzone für "nächste Woche" und "heute Abend"
    tz: str = "Europe/Berlin"

    # Sessions
    session_days: int = 90
    cookie_secure: bool = True
    cookie_name: str = "ep_session"

    # Schutz gegen PIN-Raten: nach N Fehlversuchen Sperre für M Minuten
    login_max_failures: int = 5
    login_lock_minutes: int = 10

    # Grenzen für Wünsche (siehe services/limits.py). Gelten für Kinder und
    # Mehrheitsentscheidungen; Eltern können per "Nehmen" abweichen.
    expensive_per_week: int = 1  # teure Gerichte (€€€) pro Woche
    same_recipe_per_week: int = 1  # wie oft dasselbe Gericht pro Woche (0 = beliebig)
    child_proposals_per_week: int = 7  # Vorschläge je Kind und Woche (0 = unbegrenzt)

    # KI (OpenAI-kompatible Chat-Completions-API); ohne Key ist die KI aus
    ai_base_url: str = "https://api.openai.com/v1"
    ai_api_key: str = ""
    ai_model: str = "gpt-4o-mini"
    ai_timeout_seconds: float = 60.0

    # Bring!
    bring_email: str = ""
    bring_password: str = ""
    bring_list_name: str = "Zuhause"

    # Gebautes Frontend (wird im Container nach /app/static kopiert)
    static_dir: Path = Path(__file__).resolve().parent.parent / "static"

    @property
    def ai_enabled(self) -> bool:
        return bool(self.ai_api_key.strip())

    @property
    def bring_enabled(self) -> bool:
        return bool(self.bring_email.strip() and self.bring_password.strip())


@lru_cache
def get_settings() -> Settings:
    return Settings()
