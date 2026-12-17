"""Application settings read from the environment."""

from datetime import date, datetime
from zoneinfo import ZoneInfo

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Settings of the application.

    Every value can be overridden with an environment variable, for example
    `MARKETPLACE_ANALYTICS_DATABASE_URL=sqlite:////tmp/other.db`.
    """

    model_config = SettingsConfigDict(env_prefix="MARKETPLACE_ANALYTICS_", env_file=".env", extra="ignore")

    database_url: str = "sqlite:///data/app.db"
    # Marketplaces close the day by Moscow time, so "today" in filters means the same day as in their reports.
    timezone: str = "Europe/Moscow"
    # Loads the data from the test assignment into an empty database at the first start.
    load_demo_data: bool = True

    def today(self) -> date:
        """Return the current date in the time zone of the business."""
        return datetime.now(ZoneInfo(self.timezone)).date()
