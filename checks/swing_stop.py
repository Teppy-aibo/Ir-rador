"""12/11 日経の深い下げの後の指数買いに損切りを足す（^N225 1965〜、手数料0.1%込み、引けで判断・引けで売る）。"""
from __future__ import annotations

import os

import numpy as np
import pandas as pd

from swing_verify import idx, nonoverlap, signals
from weekend_1205 import OUTS, out, st, table

COST = 0.1


def main() -> None:
    c = idx("^N225"); v = c.values; n_ = len(c)
    sig = signals(c)
    for hold in (10, 20):
        rows = []
        for nm, m in sig.items():
            pos = nonoverlap(m.fillna(False), hold)
            for stop in (None, 5, 8, 12):
                r, d = [], []
                for p in pos:
                    if p + hold >= n_:
                        continue
                    e = p + hold
                    if stop:
                        for j in range(p + 1, p + hold + 1):
                            if v[j] <= v[p] * (1 - stop / 100):
                                e = j; break
                    r.append((v[e] / v[p] - 1) * 100 - COST); d.append(c.index[p])
                rows.append(st(f"{nm} {hold}日 損切り{'なし' if not stop else f'終値-{stop}%'}", r, d, unit="%"))
        table(f"損切りを足す {hold}日", rows)
    p = os.environ.get("GITHUB_STEP_SUMMARY")
    if p:
        with open(p, "a") as fh:
            fh.write("\n".join(OUTS) + "\n")


if __name__ == "__main__":
    main()
