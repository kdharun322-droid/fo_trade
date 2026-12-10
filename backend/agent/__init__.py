"""Backtest harness, signal research and the market data recorder.

Loads the project's .env here, at package import, because the recorder runs
under launchd and a launchd job inherits none of your shell environment. Only
app.py used to call load_dotenv, so a token sitting in .env was invisible to
every tool in this package and the chain stream would have stayed empty without
ever saying why.
"""

import os
from pathlib import Path

from dotenv import load_dotenv

ENV_FILE = Path(os.getenv("FO_TRADE_ENV") or Path(__file__).resolve().parents[1] / ".env")
load_dotenv(ENV_FILE)
