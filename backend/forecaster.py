"""Serve the ensemble forecast to the desk without making anyone wait for it.

Fitting reads a year of 5-minute bars and runs twenty candidates over all
of them, which takes about fifteen seconds. That is fine once a day and
unacceptable inside a request, so the fitted model is written to disk and
refitted in the background, and a reading is computed from a short recent
window against the model already in hand.

A reading before the first fit finishes says so. It does not fall back to a
model fitted on less data, because a number the reader cannot tell apart from
the real one is worse than no number.

Nothing here decides anything. The desk shows the reading beside what the
forecast scored on sessions it had never seen, so it is read with its own
track record attached rather than on trust.
"""

import json
import logging
import os
import threading
import time
from datetime import date, datetime
from pathlib import Path

MODEL_PATH = Path(os.getenv("FO_FORECAST_MODEL")
                  or Path(__file__).resolve().parent / "forecast_model.json")

# Bars to read for a live reading. Enough for the slowest candidate to have its
# history -- MACD's 26-period EMA and supertrend's 10-bar ATR -- and for the
# opening-range and gap signals to see whole sessions, without re-reading a year.
LIVE_PERIOD = "15d"
FIT_PERIOD = "365d"
INTERVAL = "5m"
HORIZON = 12                     # 12 five-minute bars, so sixty minutes.

# What this forecast scored on sessions it was never fitted on, recorded from
# ./fo forecast validate. Kept beside the reading so the number is never shown
# without what it is worth. Re-run that command and update this if the model
# changes; it is a measurement, not a setting.
MEASURED = {
    "run_on": "2026-12-14",
    "holdout_sessions": 40,
    "holdout_from": "2026-10-16",
    "holdout_to": "2026-12-14",
    "every_bar": {"edge_points": 1.31, "hit_rate": 52.3},
    "confident": {"edge_points": 3.46, "hit_rate": 55.6, "p_value": 0.2112},
    "cost_hurdle_points": 11.67,
    # The p-value gets its own line on the card, so it is not repeated here.
    "note": ("Measured on the strongest tenth of readings, and it does not "
             "cover a round trip. Read it as a lean, not a trade signal."),
}

# The desk polls. Bars are five minutes wide, so a reading recomputed every few
# seconds would be the same reading at the cost of re-reading a fortnight of
# history each time. A minute is well inside one bar.
READING_TTL = 60

_lock = threading.Lock()
_model = None
_fitting = False
_error = None
_readings = {}                   # symbol -> (computed_at, payload)


def _fresh(payload):
    """A model fitted today, or on the last session, and over today's candidates.

    Age is the obvious half. The candidate list is the half that bites: a
    cached model carrying weights for candidates that no longer exist is not
    merely out of date, it is wrong, and reading it raises rather than
    quietly drifting. Refitting costs fifteen seconds once.
    """
    try:
        fitted = datetime.fromisoformat(payload["fitted_at"]).date()
    except (KeyError, TypeError, ValueError):
        return False
    if (date.today() - fitted).days > 3:
        return False
    from agent.signal_zoo import CANDIDATES
    return payload.get("candidates") == sorted(label for label, _ in CANDIDATES)


def _load_from_disk():
    if not MODEL_PATH.exists():
        return None
    try:
        payload = json.loads(MODEL_PATH.read_text())
    except (OSError, ValueError):
        return None
    return payload if _fresh(payload) else None


def _fit_now():
    """The slow part, run off the request thread."""
    global _model, _fitting, _error
    try:
        from agent.ensemble import fit
        from agent.report import load_bars

        bars = load_bars("NIFTY", FIT_PERIOD, INTERVAL)
        # Hold back the current session: fitting on bars the reading will also
        # score is how an ensemble flatters itself.
        today = bars[-1]["ts"].date()
        history = [bar for bar in bars if bar["ts"].date() != today]
        model = fit(history or bars, HORIZON)
        model["fitted_at"] = datetime.now().isoformat(timespec="seconds")
        model["fitted_through"] = str(history[-1]["ts"].date() if history else today)
        try:
            MODEL_PATH.write_text(json.dumps(model))
        except OSError as error:
            logging.warning("Forecast model not saved: %s", error)
        with _lock:
            _model, _error = model, None
        logging.info("Forecast model fitted on %s sessions.", model.get("sessions"))
    except Exception as error:                  # A missing model is not a broken desk.
        logging.warning("Forecast model could not be fitted: %s", error)
        with _lock:
            _error = str(error)
    finally:
        with _lock:
            _fitting = False


def ensure_model():
    """The model in hand, kicking off a fit if there is none. Never blocks."""
    global _model, _fitting
    with _lock:
        if _model is not None and _fresh(_model):
            return _model
        if _fitting:
            return None
    found = _load_from_disk()
    if found:
        with _lock:
            _model = found
        return found
    with _lock:
        if _fitting:
            return None
        _fitting = True
    threading.Thread(target=_fit_now, daemon=True).start()
    return None


def reading(symbol="NIFTY"):
    """The current forecast, or an honest account of why there is not one yet."""
    with _lock:
        cached = _readings.get(symbol)
    if cached and time.time() - cached[0] < READING_TTL:
        return cached[1]

    model = ensure_model()
    if model is None:
        with _lock:
            problem = _error
        return {"ready": False,
                "reason": problem or "Fitting the forecast on a year of bars. "
                                     "This takes about fifteen seconds, once a day.",
                "measured": MEASURED}

    try:
        from agent.ensemble import forecast
        from agent.report import load_bars
        from agent.signal_study import cost_hurdle

        bars = load_bars(symbol, LIVE_PERIOD, INTERVAL)
        if not bars:
            return {"ready": False, "reason": "No recent bars to read.",
                    "measured": MEASURED}
        found = forecast(bars, model)
        found["ready"] = True
        found["measured"] = MEASURED
        found["fitted_through"] = model.get("fitted_through")
        found["fitted_sessions"] = model.get("sessions")
        found["cost_hurdle_points"] = cost_hurdle(
            found["spot"], HORIZON * 5, days_to_expiry=3, symbol=symbol,
            spread_percent=0.25)["index_points_needed"]
        # Said plainly on every reading rather than left to the reader: the
        # expected move is smaller than what acting on it costs.
        found["covers_cost"] = abs(found["expected_points"]) > found["cost_hurdle_points"]
        with _lock:
            _readings[symbol] = (time.time(), found)
        return found
    except Exception as error:
        return {"ready": False, "reason": str(error), "measured": MEASURED}


def warm():
    """Start the first fit at boot so the desk is not waiting on its first ask."""
    ensure_model()
