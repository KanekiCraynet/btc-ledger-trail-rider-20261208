"""BTC Ledger bot: trend rider with a trailing stop and a drawdown guard.

Strategy (original design; see STRATEGY.md for the full reasoning):
  * Sit in BTC (flat) until a real trend shows: the strongest asset's 12h
    log return clears 1% with its 24h return above 0.5%. 15-minute noise
    (sd ~0.3-0.45%, lag-1 autocorrelation slightly negative on the practice
    window) is not traded: every round trip costs 0.6% in fees.
  * Once in, ride with a trailing stop: sell 100% when the close falls 2%
    under the peak close since entry. No switching between assets mid-trend
    (in a rally they move together; switching just pays fees).
  * Crash fuses: a single candle worse than -2% sells; an equity drawdown
    worse than 3% from peak liquidates everything and sits out 16 steps.
  * Prize-eligibility probe: an entry needs at least one filled trade. If
    no trade has filled by step 240, buy 20% (the minimum size) of the
    strongest asset by 12h return, so a dead-flat window still leaves a
    filled trade on the books.
  * No new buys in the last 5 steps (a fill that close to the end pays two
    fees for ~one step of exposure).

The bot mirrors the ledger exactly (integer math, same formulas as the
harness): BTC balance, per-asset quantities, pending orders, latest closes,
total holdings E, equity peak. The bot never sees its balance from the
harness, so the mirror must be exact; every order is sized and checked
against the mirror, so the bot never emits an order the replay rejects for
insufficient funds.

Deterministic: pure functions of the lines seen. No randomness, no clock,
no network, no files, stdlib only. Two runs on the same candles give
byte-identical decisions.
"""
import json
import math
import sys

STEP_MS = 15 * 60_000
PBTC = 10 ** 12
START_PBTC = PBTC
FEE_BPS = 30
BPS = 10_000
UNIVERSE = ["ETH", "SOL", "RAY"]

# Published harness constant: the window is 288 steps of 15 minutes.
WINDOW_STEPS = 288
NO_BUY_TAIL = 5  # no new buys once this many steps remain

# Strategy parameters (chosen on the practice window, validated walk-forward;
# see STRATEGY.md for the numbers).
ENTER12 = 0.010   # min 12h log return to enter
ENTER24 = 0.005   # min 24h log return to enter (confirmation)
TRAIL = 0.020     # trailing stop: sell when close falls this far under peak
SHOCK = -0.020    # single-candle log drop that sells at once (crash fuse)
GUARD = 0.030     # equity drawdown from peak that liquidates + cools down
COOLDOWN = 16     # steps to sit out after the guard trips (4h)
PROBE_STEP = 240  # if no trade has filled by here, buy a 20% probe
PROBE_PCT = 20    # minimum trade size

HOLD = {"action": "hold"}


def _after_fee(x):
    return (x * (BPS - FEE_BPS)) // BPS


def _value(qty, price):
    return (qty * price) // PBTC


class Bot:
    def __init__(self):
        self.btc = START_PBTC
        self.qty = {a: 0 for a in UNIVERSE}
        self.latest = {}
        self.hist = {a: [] for a in UNIVERSE}  # closes, ints, arrival order
        self.pending = {}  # asset -> {"side", "amount", "t"}
        self.peak = START_PBTC
        self.cooldown_until = -1
        self.step_idx = -1
        self._last_t = None
        self.fills_made = 0
        self.trail_peak = {}
        self.entry_step = {}
        self._last_seen = {}  # asset -> close time of its last accepted line

    # -- ledger mirror ---------------------------------------------------
    def _equity(self):
        e = self.btc
        for a, q in self.qty.items():
            if q > 0:
                e += _value(q, self.latest[a])
        return e

    def _apply_fill(self, asset, t, open_px):
        """A pending order decided on this asset's previous line fills at this
        candle's open when this is the very next step; otherwise it was
        rejected (no candle) and vanishes."""
        pend = self.pending.pop(asset, None)
        if pend is None:
            return
        if t != pend["t"] + STEP_MS:
            return  # no_candle: rejected, nothing changes
        if pend["side"] == "buy":
            q = (_after_fee(pend["amount"]) * PBTC) // open_px
            if q == 0:
                return  # zero_qty: rejected, takes no BTC
            self.btc -= pend["amount"]
            self.qty[asset] += q
            self.fills_made += 1
        else:
            gross = _value(pend["amount"], open_px)
            self.btc += _after_fee(gross)
            self.qty[asset] -= pend["amount"]
            self.fills_made += 1

    def _held_asset(self):
        for a in UNIVERSE:
            if self.qty[a] > 0 or (a in self.pending and self.pending[a]["side"] == "buy"):
                return a
        return None

    # -- signal ----------------------------------------------------------
    def _ret(self, asset, n):
        """Log return over the last n steps, None until n+1 closes seen."""
        h = self.hist[asset]
        if len(h) < n + 1:
            return None
        return math.log(h[-1] / h[-n - 1])

    def _last_ret(self, asset):
        h = self.hist[asset]
        if len(h) < 2:
            return 0.0
        return math.log(h[-1] / h[-2])

    # -- orders (checked against the mirror, so the replay accepts them) --
    def _buy(self, asset, eq, pct=100):
        spend = (eq * pct) // 100
        waiting = sum(o["amount"] for o in self.pending.values() if o["side"] == "buy")
        if spend <= 0 or spend > self.btc - waiting:
            return HOLD
        self.pending[asset] = {"side": "buy", "amount": spend, "t": self._last_t}
        self.trail_peak[asset] = self.latest[asset]
        self.entry_step[asset] = self.step_idx
        return {"action": "buy", "pct": pct}

    def _sell(self, asset, eq):
        if self.qty[asset] <= 0:
            return HOLD
        pend = self.pending.get(asset)
        selling = pend["amount"] if pend is not None and pend["side"] == "sell" else 0
        left = self.qty[asset] - selling
        if left <= 0:
            return HOLD
        q = (eq * PBTC) // self.latest[asset]  # pct 100 of total holdings
        if q == 0:
            return HOLD
        q = min(q, left)
        self.pending[asset] = {"side": "sell", "amount": q, "t": self._last_t}
        self.trail_peak.pop(asset, None)
        self.entry_step.pop(asset, None)
        return {"action": "sell", "pct": 100}

    # -- decision --------------------------------------------------------
    def decide(self, line):
        try:
            c = json.loads(line)
        except (ValueError, RecursionError):
            return HOLD
        if not isinstance(c, dict):
            return HOLD
        asset, t = c.get("asset"), c.get("t")
        open_s, close_s = c.get("open"), c.get("close")
        if asset not in UNIVERSE or type(t) is not int:
            return HOLD
        if not (isinstance(open_s, str) and open_s.isascii() and open_s.isdigit()
                and isinstance(close_s, str) and close_s.isascii() and close_s.isdigit()):
            return HOLD
        if len(open_s) > 20 or len(close_s) > 20:
            return HOLD
        open_px, close_px = int(open_s), int(close_s)
        if open_px <= 0 or close_px <= 0:
            return HOLD
        # Defensive: the harness sends one line per asset per step. A repeated
        # line (same asset, same close) is answered hold without touching
        # history or the mirror, so a duplicate can never corrupt either.
        if self._last_seen.get(asset) == t:
            return HOLD
        self._last_seen[asset] = t

        if self._last_t is None or t != self._last_t:
            self.step_idx += 1
            self._last_t = t
        self._apply_fill(asset, t, open_px)
        self.latest[asset] = close_px
        self.hist[asset].append(close_px)

        eq = self._equity()
        if eq > self.peak:
            self.peak = eq
        dd = (self.peak - eq) / self.peak if self.peak > 0 else 0.0

        held = self._held_asset()
        if held is not None:
            return self._manage_position(asset, eq, dd, held)
        return self._try_enter(asset, eq)

    def _manage_position(self, asset, eq, dd, held):
        """Holding a position: drawdown guard, crash fuse, trailing stop.
        The guard is checked on any line (its sell happens on the held
        asset's line); the fuse and the stop only on that asset's line."""
        # Drawdown guard: liquidate, sit out.
        if dd > GUARD:
            self.cooldown_until = self.step_idx + COOLDOWN
            if asset == held:
                return self._sell(asset, eq)
            return HOLD
        if asset != held:
            return HOLD
        # Crash fuse on a violent single candle.
        if self._last_ret(asset) < SHOCK:
            return self._sell(asset, eq)
        # Trailing stop off the peak close since entry.
        peak = self.trail_peak.get(asset)
        if peak is None:
            self.trail_peak[asset] = self.latest[asset]
        else:
            peak = max(peak, self.latest[asset])
            self.trail_peak[asset] = peak
            if math.log(self.latest[asset] / peak) < -TRAIL:
                return self._sell(asset, eq)
        return HOLD

    def _try_enter(self, asset, eq):
        """Flat: buy the strongest trend, or the eligibility probe.
        No buys in the tail, none during cooldown."""
        if self.step_idx >= WINDOW_STEPS - NO_BUY_TAIL or self.step_idx < self.cooldown_until:
            return HOLD
        r12 = {a: self._ret(a, 48) for a in UNIVERSE}
        r24 = {a: self._ret(a, 96) for a in UNIVERSE}
        cands = [(a, v) for a, v in r12.items() if v is not None]
        if not cands:
            return HOLD
        best, best12 = max(cands, key=lambda kv: kv[1])
        if asset != best:
            return HOLD
        r24b = r24.get(best)
        if best12 > ENTER12 and r24b is not None and r24b > ENTER24:
            return self._buy(asset, eq, 100)
        # Prize-eligibility probe: no filled trade yet and the window is
        # nearly over — take the minimum-size position in the strongest
        # asset (by 12h return) so the entry still counts as traded. No
        # return threshold: in a dead market the point is eligibility, and
        # the exposure is only 20% with the trailing stop still guarding it.
        if self.fills_made == 0 and self.step_idx >= PROBE_STEP:
            return self._buy(asset, eq, PROBE_PCT)
        return HOLD


def main():
    bot = Bot()
    src = sys.stdin.buffer
    out = sys.stdout
    while True:
        raw = src.readline()
        if not raw:
            return
        line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
        out.write(json.dumps(bot.decide(line), separators=(",", ":")) + "\n")
        out.flush()


if __name__ == "__main__":
    main()
