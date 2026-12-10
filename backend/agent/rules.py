"""The MACD and RSI rule, written as a pure function of the bars so far.

Three decisions worth knowing about, because each one is a place where the
textbook version of this strategy loses money.

  It fires on the CROSSOVER, not on the state. "MACD is above its signal" stays
  true for long stretches; an agent polling that re-enters all day and pays
  brokerage for every one. The entry is the bar where the lines actually cross.

  RSI is a veto, not a trigger. MACD picks the direction; RSI only refuses the
  trade when the move is already stretched. Buying calls at RSI 80 is chasing,
  and chasing is what the indicator pair is usually blamed for.

  A signal has to clear its own costs before it is allowed to trade. Charges on
  one lot come to roughly fifty rupees whatever happens, so a setup whose
  expected move does not cover that several times over is refused outright.
  This, rather than a trade counter, is what keeps the trade count low.
"""

from options_scalper import _atr, _ema, _rsi

from .costs import break_even_move


def macd_rsi(fast=12, slow=26, signal=9, rsi_period=14, rsi_veto=70,
             min_edge_multiple=3.0, min_separation=0.0, chop_flips=3):
    """Build a strategy closure from one set of parameters.

    Parameters are kept few on purpose. With a few thousand bars to fit on,
    every extra knob buys another way to memorise noise.
    """

    def strategy(bars, context):
        closes = [bar["close"] for bar in bars]
        if len(closes) < slow + signal + 2:
            return "WAIT", "not enough bars yet"

        fast_line = _ema(closes, fast)
        slow_line = _ema(closes, slow)
        macd_line = [f - s for f, s in zip(fast_line, slow_line)]
        signal_line = _ema(macd_line, signal)

        now = macd_line[-1] - signal_line[-1]
        before = macd_line[-2] - signal_line[-2]

        crossed_up = before <= 0 < now
        crossed_down = before >= 0 > now
        if not (crossed_up or crossed_down):
            return "WAIT", "no crossover on this bar"

        # A crossover that barely separates the lines is noise wearing a signal's hat.
        atr = _atr([b["high"] for b in bars], [b["low"] for b in bars], closes)
        if min_separation and atr > 0 and abs(now) < min_separation * atr:
            return "WAIT", f"crossover too shallow ({abs(now):.2f} against ATR {atr:.1f})"

        # The tape has to be going somewhere. Repeated crossings mean it is not.
        sides = [a > b for a, b in zip(macd_line[-11:], signal_line[-11:])]
        flips = sum(1 for a, b in zip(sides, sides[1:]) if a != b)
        if flips >= chop_flips:
            return "WAIT", f"MACD crossed {flips} times in 10 bars, that is chop"

        rsi = _rsi(closes, rsi_period)
        if crossed_up and rsi > rsi_veto:
            return "WAIT", f"RSI {rsi:.0f} is already stretched, not chasing this"
        if crossed_down and rsi < 100 - rsi_veto:
            return "WAIT", f"RSI {rsi:.0f} is already washed out, not chasing this"

        # Does the expected move pay for the trade? An at-the-money option moves
        # about half as far as the index, so half the ATR is the premium we can
        # hope for, and it has to clear the break-even several times over.
        quantity = context["quantity"]
        spot = closes[-1]
        hoped_premium = 0.5 * atr
        needed = break_even_move(max(spot * 0.004, 10), quantity, context.get("rates"))
        if hoped_premium < needed * min_edge_multiple:
            return "WAIT", (f"expected move ₹{hoped_premium:.1f} does not clear "
                            f"{min_edge_multiple}x the ₹{needed:.2f} break-even")

        side = "BUY_CE" if crossed_up else "BUY_PE"
        return side, (f"MACD crossed {'up' if crossed_up else 'down'} "
                      f"with RSI {rsi:.0f}, ATR {atr:.1f}")

    return strategy
