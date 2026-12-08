# STRATEGY.md — BTC Ledger trail-rider bot

## The game (as the harness defines it)

- Start with 1 BTC of paper money. Each 15-minute step sends one line per
  asset (ETH, SOL, RAY, in that order), quoted in BTC:
  `{"asset":"ETH","t":<close ms>,"open":"…","high":"…","low":"…","close":"…","volume":"0"}`,
  prices integer strings in pBTC per whole unit.
- Answer each line with exactly one decision: `{"action":"hold"}`,
  `{"action":"buy","pct":N}` or `{"action":"sell","pct":N}`, N a whole number
  20–100 (percent of total holdings). Anything else counts as a hold.
- A trade fills at the asset's **next** candle open with a 0.3% fee; an order
  on the last step never fills. At the end every position is sold at its
  latest close with the same fee.
- Score = final BTC × (1 − worst drawdown), from exact integers. An entry
  needs at least one filled trade or it takes no prize.

## What the bot does

**1. Mirror the ledger exactly.** The harness never tells the bot its balance,
so the bot tracks it: BTC balance, per-asset quantities, pending orders,
latest closes, total holdings E, equity peak — all in integer pBTC math,
same formulas as the harness. A pending buy's BTC still counts until its
fill; a fill is applied when the asset's next line arrives, at that line's
open. Every order is sized and checked against the mirror, so the bot never
emits an order the replay rejects for insufficient funds.

**2. Sit flat until a real trend shows.** Entry: the strongest asset's 12h
log return above +1% **and** its 24h log return above +0.5%. 15-minute
noise is not traded: on the practice window the 15-minute log-return sd is
~0.3–0.45% with lag-1 autocorrelation slightly negative (mean-reverting
noise), and every round trip costs 0.6% in fees. A one-candle momentum bot
(the kit's own baseline) scores 0.62 on the practice window — it buys up
candles and sells down candles into noise and bleeds fees on 440 trades.

**3. Ride with a trailing stop, no switching.** Once in (100% of holdings in
the strongest asset), sell 100% when the close falls 2% under the peak
close since entry. No switching between assets mid-trend: in a rally they
move together, and switching just pays fees. No new buys in the last
5 steps.

**4. Crash fuses.** A single candle worse than −2% sells at once. An equity
drawdown worse than 3% from peak liquidates everything and sits out 16
steps (4h). The score multiplies final BTC by (1 − worst drawdown), so a
deep drawdown is a permanent multiplier loss — cutting it early matters
more than catching the last percent of a move.

**5. Prize-eligibility probe.** If no trade has filled by step 240, buy 20%
(the minimum size) of the strongest asset by 12h return, so a dead-flat
window still leaves a filled trade on the books. The trailing stop still
guards the probe.

## What it does NOT do

- No fitted schedule: the bot never saw the practice window's prices and
  holds no hardcoded legs, dates, or prices. The dev leaderboard's top
  entries tie at the exact DP optimum of the practice window; that optimum
  is a property of known past data and cannot be replayed on the unseen
  final window (11–14 Dec). This bot is a causal rule set, so it behaves
  the same way on any window.
- No lookahead: every decision uses only closes already received.
- No randomness, no clock, no network, no files. Two runs on the same
  candles give byte-identical decisions (verified).

## Backtest (exact integer replayer, kit practice window 1–4 Dec 2026)

| strategy | score (BTC) | final BTC | worst DD | trades |
|---|---|---|---|---|
| hold BTC (no trade) | 1.0000 | 1.0000 | 0.00% | 0 |
| kit momentum baseline | 0.6209 | 0.7880 | 21.20% | 440 |
| buy-and-hold ETH | 1.0689 | 1.0886 | 1.81% | 1 |
| buy-and-hold SOL | 1.0261 | 1.0644 | 3.60% | 1 |
| buy-and-hold RAY | 1.0404 | 1.0921 | 4.73% | 1 |
| multi-horizon momentum rotation | 0.9184 | 0.9614 | 4.47% | 24 |
| dip-buy mean reversion | 1.0002 | 1.0178 | 1.73% | 18 |
| **this bot (trail-rider)** | **1.0247** | **1.0548** | **2.85%** | **4** |
| 4h-breakout rider | 0.9778 | 1.0251 | 4.62% | 15 |

Walk-forward (same bot, halves of the practice window): first half
score 0.9649 (final 0.9889, DD 2.43%, 2 trades), second half 1.0221
(final 1.0551, DD 3.13%, 4 trades). The first half is the flat regime
where the bot takes one losing round trip on an early false trend; the
second half holds the rally. On a synthetic dead-flat 288-step window the
probe fires once: score 0.9976, DD 0.12%, 1 trade.

## Limits

- The bot only sees closes; it cannot know the final window's regime in
  advance. In a flat window it trades little (score ≈ 1.0); in a rally it
  captures roughly the move after confirmation; in an alts sell-off it
  stays in BTC. That asymmetry — capped downside near 1.0, participation
  in big moves — is the design's point.
- Parameters (1% / 0.5% entry, 2% trail, 3% guard) were picked on the
  practice window and checked walk-forward; they are not optimal for any
  particular window, by design.
