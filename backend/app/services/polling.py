from __future__ import annotations

import asyncio
import logging

from app.core.config import settings
from app.services.issue_discovery import poll_enabled_repositories

logger = logging.getLogger(__name__)


async def issue_poll_loop() -> None:
    # Delay the first run to allow the service to finish startup and migrations.
    while True:
        await asyncio.sleep(settings.issue_poll_interval_seconds)
        try:
            await asyncio.to_thread(poll_enabled_repositories)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Scheduled issue polling cycle failed.")
