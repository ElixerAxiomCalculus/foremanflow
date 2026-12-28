from __future__ import annotations

from datetime import date, datetime
from time import perf_counter

from app.contracts.base import utc_now


class Clock:
    def now(self) -> datetime:
        return utc_now()

    def today(self) -> date:
        return self.now().date()

    def ticks(self) -> float:
        return perf_counter()
