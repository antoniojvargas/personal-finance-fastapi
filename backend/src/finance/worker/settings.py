from arq.connections import RedisSettings
from arq.typing import WorkerSettingsBase

from finance.core.config import get_settings
from finance.worker.jobs import WorkerFunctions


def get_redis_settings() -> RedisSettings:
    settings = get_settings()
    return RedisSettings.from_dsn(settings.resolved_redis_url)


class Settings(WorkerSettingsBase):
    redis_settings = get_redis_settings()
    functions = WorkerFunctions
    queue_name = "finance"
    job_timeout = 300  # 5 minutes
    keep_result = 86400  # 24 hours
    max_jobs = 10
    health_check_interval = 30
    health_check_key = "arq:health"


WorkerSettings = Settings
