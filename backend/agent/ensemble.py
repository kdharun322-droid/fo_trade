"""One forecast of the next 30 to 60 minutes, built out of what was measured.

Twenty-five candidates have been tested on a year of 5-minute exchange data and
none of them cleared the cost of trading it. That is the finding, and this does
not argue with it. But "nothing pays after costs" and "nothing carries
information" are different claims, and only the first one has been established.
Several candidates measured a real forward edge -- opening range fade at 8.21
points with p = 0.028, supertrend 10/3 at 7.93, gap continuation at 6.67 --
they simply measured less than the 11.53 points a weekly at-the-money round
trip costs at the spread recorded on 2026-12-11.

So the question this answers is "which way is NIFTY likely to go, and how far",
not "should I buy an option". Those have different bars to clear, and a
forecast that is useful for the first can be useless for the second. Every
reading this produces carries the cost hurdle beside it so the gap stays
visible rather than being something the reader has to remember.

How it works. At any bar, each candidate either fired or did not, and if it
fired it pointed somewhere. Weight each by the edge it measured, add up the
votes, and the sum is a score: positive for up, negative for down, larger when
more of them agree and when the ones agreeing have measured more. The score is
then turned into an expected move by looking up what actually happened, on the
fitting data, at scores in the same band -- no curve assumed, just the
historical average for that band.

Two rules keep this from fitting itself to noise, which is the whole danger
with an ensemble of twenty things:

  * Weights and calibration come only from the slice handed to fit(). The
    caller is responsible for never showing it the holdout, and agent.forecast
    is what enforces that.
  * A candidate needs MIN_EVENTS firings in the fitting slice to get a weight
    at all. A signal seen nine times has a mean, and that mean is noise.

What it is not: a trade signal. It has no opinion about whether to buy
anything, and on the measured numbers the honest answer to that question is
still no.
"""

import statistics
from collections import defaultdict

from .signal_study import forward_move
from .signal_zoo import CANDIDATES

# Below this many firings in the fitting slice, a candidate's measured edge is
# not a measurement. Chosen before looking at any result, and left alone.
MIN_EVENTS = 50

# How many bands the score is cut into for calibration. Enough to separate
# "everything agrees" from "one thing fired", few enough that each band holds
# a few hundred observations rather than a handful.
BANDS = 7


def votes_by_index(bars, candidates=CANDIDATES):
    """For each candidate, which bars it fired on and which way it pointed."""
    table = {}
    for label, build in candidates:
        fired = {}
        for index, direction in build(bars):
            fired[index] = direction
        table[label] = fired
    return table


def _edges(bars, votes, horizon):
    """What each candidate's firings were worth, measured on these bars alone."""
    measured = {}
    for label, fired in votes.items():
        moves = []
        for index, direction in fired.items():
            move = forward_move(bars, index, horizon)
            if move is not None:
                moves.append(move * direction)
        if len(moves) >= MIN_EVENTS:
            measured[label] = {"edge": statistics.mean(moves), "events": len(moves)}
    return measured


def score_at(index, votes, weights):
    """Weighted agreement at one bar. Positive is up, negative is down."""
    total = 0.0
    for label, weight in weights.items():
        direction = votes[label].get(index)
        if direction:
            total += weight * direction
    return total


def _calibrate(bars, votes, weights, horizon):
    """What a score of this size was actually followed by, historically.

    Deliberately a lookup table rather than a fitted line. The relationship
    between agreement and outcome has no reason to be linear, and assuming it
    is would be one more thing taken on faith in a project whose whole point is
    that very little survives being measured.
    """
    observed = []
    for index in range(len(bars)):
        move = forward_move(bars, index, horizon)
        if move is None:
            continue
        observed.append((score_at(index, votes, weights), move))
    if not observed:
        return []

    ranked = sorted(observed, key=lambda row: row[0])
    size = max(len(ranked) // BANDS, 1)
    bands = []
    for start in range(0, len(ranked), size):
        chunk = ranked[start:start + size]
        if len(chunk) < 20:
            if bands:                       # Fold a short tail into the last band.
                bands[-1]["upto"] = chunk[-1][0]
            continue
        bands.append({
            "from": chunk[0][0],
            "upto": chunk[-1][0],
            "expected": round(statistics.mean(move for _, move in chunk), 2),
            "hit_up": round(sum(1 for _, move in chunk if move > 0) / len(chunk) * 100, 1),
            "observations": len(chunk),
        })
    return bands


def fit(bars, horizon, candidates=CANDIDATES):
    """Weights and calibration from these bars and no others.

    Returns everything a forecast needs, plus the evidence behind it, so a
    reading can always be taken apart into the candidates that produced it.
    """
    votes = votes_by_index(bars, candidates)
    measured = _edges(bars, votes, horizon)
    weights = {label: round(row["edge"], 4) for label, row in measured.items()}
    return {
        "horizon": horizon,
        "weights": weights,
        "contributors": measured,
        "bands": _calibrate(bars, votes, weights, horizon),
        "sessions": len({bar["ts"].date() for bar in bars}),
        "bars": len(bars),
        # Which candidates these weights were fitted over. A cached model
        # outliving a change to the list is not a stale number, it is a wrong
        # one: forecast() walks the model's weights and asks votes for each
        # label, so a dropped candidate raises and a changed one is scored
        # against a weight measured for something else.
        "candidates": sorted(label for label, _ in candidates),
    }


def expected_move(score, model):
    """The band this score falls in, and what followed scores like it."""
    bands = model["bands"]
    if not bands:
        return {"expected": 0.0, "hit_up": 50.0, "band": None, "observations": 0}
    for position, band in enumerate(bands):
        if score <= band["upto"] or position == len(bands) - 1:
            return {"expected": band["expected"], "hit_up": band["hit_up"],
                    "band": position, "observations": band["observations"]}
    return {"expected": 0.0, "hit_up": 50.0, "band": None, "observations": 0}


def forecast(bars, model, index=None, candidates=CANDIDATES):
    """A reading for one bar, by default the last one.

    `agreeing` is what is actually worth showing a person: which candidates
    fired and which way, so the number can be argued with instead of believed.
    """
    index = len(bars) - 1 if index is None else index
    votes = votes_by_index(bars, candidates)
    score = score_at(index, votes, model["weights"])
    outlook = expected_move(score, model)

    agreeing = []
    for label, weight in model["weights"].items():
        direction = votes[label].get(index)
        if direction:
            agreeing.append({"candidate": label, "direction": "up" if direction > 0 else "down",
                             "measured_edge": weight})
    agreeing.sort(key=lambda row: -abs(row["measured_edge"]))

    # Nothing firing is not a quiet prediction of a small move -- it is the
    # absence of one. A score of zero lands in whatever band straddles zero,
    # and that band carries the unconditional drift of the index, which
    # reported as "down 3.3 points" reads like a view when it is the opposite.
    if not agreeing:
        direction = "no view"
    elif outlook["expected"] > 0:
        direction = "up"
    elif outlook["expected"] < 0:
        direction = "down"
    else:
        direction = "flat"

    return {
        "at": bars[index]["ts"].isoformat(timespec="seconds"),
        "spot": bars[index]["close"],
        "horizon_minutes": model["horizon"] * 5,
        "score": round(score, 3),
        "direction": direction,
        "expected_points": outlook["expected"] if agreeing else 0.0,
        "historical_hit_up": outlook["hit_up"],
        "band": outlook["band"],
        "band_observations": outlook["observations"],
        "agreeing": agreeing,
        "firing": len(agreeing),
    }


def grade(bars, model, candidates=CANDIDATES, top_fraction=0.1):
    """Score the ensemble on bars it has never seen.

    Reported two ways on purpose. `all_bars` is every moment, which is the
    honest headline: a forecaster that is right only when it is loud is still
    wrong the rest of the time. `confident` is the strongest tenth by absolute
    score, which is the only part anyone would act on.
    """
    votes = votes_by_index(bars, candidates)
    rows = []
    for index in range(len(bars)):
        move = forward_move(bars, index, model["horizon"])
        if move is None:
            continue
        score = score_at(index, votes, model["weights"])
        predicted = expected_move(score, model)["expected"]
        rows.append({"score": score, "predicted": predicted, "realised": move})

    def summarise(subset):
        if len(subset) < 20:
            return {"n": len(subset), "verdict": "too few to say anything"}
        # Signed by what was predicted, exactly as study() signs by direction.
        signed = [row["realised"] * (1 if row["predicted"] > 0 else -1)
                  for row in subset if row["predicted"] != 0]
        if len(signed) < 20:
            return {"n": len(signed), "verdict": "too few directional calls"}
        return {
            "n": len(signed),
            "mean_points": round(statistics.mean(signed), 2),
            "hit_rate": round(sum(1 for move in signed if move > 0) / len(signed) * 100, 1),
            "mean_abs_error": round(statistics.mean(
                abs(row["realised"] - row["predicted"]) for row in subset), 2),
        }

    loud = sorted(rows, key=lambda row: -abs(row["score"]))
    cut = max(int(len(loud) * top_fraction), 1)
    return {"all_bars": summarise(rows), "confident": summarise(loud[:cut]),
            "scored_bars": len(rows)}
