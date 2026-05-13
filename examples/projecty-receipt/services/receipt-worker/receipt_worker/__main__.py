"""python -m receipt_worker"""

from __future__ import annotations

import asyncio

from receipt_worker.config import Settings
from receipt_worker.worker import configure_logging, run_forever


def main() -> None:
    settings = Settings.from_environ()
    configure_logging(settings.log_level)
    asyncio.run(run_forever(settings))


if __name__ == "__main__":
    main()
