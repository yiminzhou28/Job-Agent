"""Job sources. Every source returns list[Job]."""
from .arbeitsagentur import search_arbeitsagentur
from .ats import (fetch_greenhouse, fetch_lever, fetch_ashby, fetch_smartrecruiters,
                  fetch_workday, fetch_personio, fetch_recruitee, fetch_board, detect_board)
from .arbeitnow import search_arbeitnow

__all__ = [
    "search_arbeitsagentur", "search_arbeitnow",
    "fetch_greenhouse", "fetch_lever", "fetch_ashby", "fetch_smartrecruiters",
    "fetch_workday", "fetch_personio", "fetch_recruitee", "fetch_board", "detect_board",
]
