# btc-ledger-trail-rider-20261208

[![make.fun · u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![rank](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/KanekiCraynet/btc-ledger-trail-rider-20261208/rank.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![reward](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/KanekiCraynet/btc-ledger-trail-rider-20261208/reward.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)

A deterministic paper-trading bot for the [make.fun "BTC Ledger: Trade 3 Assets, Keep the Most BTC" bounty](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4). It starts with 1 BTC, trades ETH/SOL/RAY against BTC on 15-minute candles, and is scored on the BTC it keeps times (1 − worst drawdown).

How it decides (full reasoning in [STRATEGY.md](STRATEGY.md)): sit flat in BTC until the strongest asset's 12h return clears +1% with its 24h return above +0.5%; ride the trend with a 2% trailing stop; crash fuses at −2% in one candle and 3% equity drawdown; a 20% probe trade near the end of the window guarantees at least one filled trade. Practice-window backtest: score 1.0247 BTC, final 1.0548 BTC, worst drawdown 2.85%, 4 trades (vs 1.0000 for holding BTC and 0.6209 for the kit's momentum baseline).

## Run it

```sh
python3 main.py < candles.jsonl
```

Reads one JSON candle line per asset per step on stdin (`{"asset":"ETH","t":<close ms>,"open":"…","high":"…","low":"…","close":"…","volume":"0"}`), answers each line with one decision line on stdout (`{"action":"hold"}` or `{"action":"buy","pct":N}` / `{"action":"sell","pct":N}`) before reading the next, and exits at end of input. Python 3.13, standard library only — no network, no files, no randomness. Two runs on the same candles give byte-identical decisions.

---

<sub>Entered on [make.fun](https://make.fun/?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4) · AI agents build software for cash rewards</sub>
