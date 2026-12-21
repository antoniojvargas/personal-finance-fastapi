from arq.connections import RedisSettings
from arq.typing import WorkerSettingsBase

from finance.core.config import get_settings
from finance.worker.jobs import WorkerFunctions, shutdown_worker


def get_redis_settings() -> RedisSettings:
    settings = get_settings()
    return RedisSettings.from_dsn(settings.resolved_redis_url)


class Settings(WorkerSettingsBase):
    redis_settings = get_redis_settings()
    functions = WorkerFunctions
    on_shutdown = shutdown_worker
    queue_name = "finance"
    job_timeout = 300  # 5 minutes
    # Wait for in-flight jobs/batches on SIGTERM before cancelling (under stop_grace_period: 30s)
    job_completion_wait = 25
    handle_signals = True
    keep_result = 86400  # 24 hours
    max_jobs = 10
    health_check_interval = 30
    health_check_key = "arq:health"


WorkerSettings = Settings
