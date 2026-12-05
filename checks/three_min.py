"""X投稿「銘柄ごとの3分足のクセと攻略基準」を確かめる（12/6 ユーザー依頼）。heavy-check から手動で動かす。

Yahoo の1分足（直近約30日、7日ずつ取る）から3分足と当日のVWAPを作る。出来高0の足は除く。
投稿の決め事を機械にして、名指しの銘柄と他の銘柄で同じように測る（その銘柄だけのクセなら、名指しの銘柄だけ良いはず）。
  R1 アドテスト型: 3分足終値がVWAPと5本線の上の流れで、安値が5本線に触れて終値は線の上（初押し）→買い。
     損切り=3分足終値で5本線割れ。最長10本（30分）。売りは上下反対で同じく測る。
  R2 フジクラ型: 9:00〜9:09の高安を、10:00までに3分足終値で抜けた向きに入る。損切り=反対側。10:00と大引けで手じまい。
  R3 フジクラ型: VWAPを3分足1本だけ終値で割り、次の足の終値でVWAPの上に戻したら買い。損切り=割った足の安値。最長10本。
  R4 ソフトバンクG型: 出来高が直近20本平均より多い陽線が2本続き、次が小さい陰線（実体が前2本の平均の半分以下）→その終値で買い。
     損切り=小さい陰線の安値。手じまい=前の陽線2本を飲み込む陰線、または10本。
  R5 キオクシア型: 寄りの3分足が陽線のとき、2本目が「高値圏のはらみ足」なら買い／「長い上ヒゲの陰線」なら売り。10:00で手じまい。
  時間帯: 15分ごとの効率（|最後−最初|÷途中の動きの合計）と、直前30分の高安を3分足終値で抜けた後15分の動き（抜けの向き）。
往復0.1%込み。日付は約20営業日しかないので、回数は少ない。
"""

from __future__ import annotations

import datetime as dt
import math
import os
import time

import numpy as np
import pandas as pd

from weekend_1205 import COST, OUTS, out, st, table

NAMED = {"6857": "アドテスト", "5803": "フジクラ", "9984": "ソフトバンクG", "285A": "キオクシア"}
OTHERS = ["8035", "6920", "6146", "4062", "5801", "7203", "8306", "6758", "8801", "7011", "9983", "6501"]


def dl1m(codes: list[str]) -> dict[str, pd.DataFrame]:
    import yfinance as yf
    res: dict[str, list] = {}
    end = dt.datetime.now(dt.timezone.utc)
    for w in range(4):
        e = end - dt.timedelta(days=7 * w)
        s = e - dt.timedelta(days=7)
        for a in range(3):
            try:
                df = yf.download([f"{c}.T" for c in codes], start=s.strftime("%Y-%m-%d"), end=e.strftime("%Y-%m-%d"),
                                 interval="1m", progress=False, auto_adjust=False, group_by="ticker", threads=True)
                break
            except Exception as ex:  # noqa: BLE001
                print("取得失敗", ex)
                time.sleep(10)
        else:
            continue
        for c in codes:
            sym = f"{c}.T"
            if df.empty or sym not in df.columns.get_level_values(0):
                continue
            one = df[sym][["Open", "High", "Low", "Close", "Volume"]].dropna()
            one = one[(one["Close"] > 0) & (one["Volume"] > 0)]
            if not one.empty:
                res.setdefault(c, []).append(one)
        print(f"1分足 {w + 1}/4週", flush=True)
        time.sleep(2)
    out_ = {}
    for c, parts in res.items():
        one = pd.concat(parts).sort_index()
        one = one[~one.index.duplicated()]
        idx = one.index.tz_convert("Asia/Tokyo")
        b = pd.DataFrame({"o": one["Open"].to_numpy(), "h": one["High"].to_numpy(), "l": one["Low"].to_numpy(),
                          "c": one["Close"].to_numpy(), "v": one["Volume"].to_numpy()}, index=idx)
        out_[c] = b[(b.index.strftime("%H:%M") >= "09:00") & (b.index.strftime("%H:%M") < "15:30")]
    return out_


def to3m(b1: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for d, g in b1.groupby(b1.index.date):
        # 前場は9:00起点、後場は12:30起点で3分ごと
        r = g.resample("3min", origin=pd.Timestamp(f"{d} 09:00", tz="Asia/Tokyo"), label="left").agg(
            {"o": "first", "h": "max", "l": "min", "c": "last", "v": "sum"}).dropna()
        tp = (g.h + g.l + g.c) / 3
        cum = (tp * g.v).cumsum() / g.v.cumsum()
        r["vwap"] = cum.resample("3min", origin=pd.Timestamp(f"{d} 09:00", tz="Asia/Tokyo"), label="left").last().reindex(r.index)
        r["d"] = str(d)
        rows.append(r)
    b = pd.concat(rows)
    b["t"] = b.index.strftime("%H:%M")
    b["ma5"] = b.c.rolling(5).mean()
    b["vavg"] = b.v.rolling(20).mean().shift(1)
    return b.reset_index(drop=True)


def exit_scan(g, k, side, stop_fn, max_bars=10, extra=None):
    """k の終値で入った後、k+1から。stop_fn(bar)->True で終値手じまい。extra(bar, j)->True でも終値手じまい"""
    sgn = 1 if side > 0 else -1
    end = min(k + max_bars, len(g) - 1)
    for j in range(k + 1, end + 1):
        x = g.iloc[j]
        if stop_fn(x) or (extra is not None and extra(g, j)):
            return x.c
    return g.iloc[end].c


def pct(side, e, x):
    return side * (x / e - 1) * 100 - COST


def run_rules(b3: dict[str, pd.DataFrame]) -> None:
    res = {k: [] for k in ("R1買", "R1売", "R2_10", "R2_引け", "R3", "R4", "R5買", "R5売")}
    for code, b in b3.items():
        for d, g in b.groupby("d"):
            g = g.reset_index(drop=True)
            if len(g) < 60:
                continue
            # R1
            for side, key in ((1, "R1買"), (-1, "R1売")):
                fresh, busy = False, -1
                for k in range(5, len(g) - 1):
                    x = g.iloc[k]
                    if x.t < "09:09" or x.t > "14:57" or k <= busy:
                        continue
                    above = (x.c > x.vwap and x.c > x.ma5) if side > 0 else (x.c < x.vwap and x.c < x.ma5)
                    if not above:
                        fresh = True
                        continue
                    touch = (x.l <= x.ma5) if side > 0 else (x.h >= x.ma5)
                    if fresh and touch:
                        ex = exit_scan(g, k, side, (lambda y: y.c < y.ma5) if side > 0 else (lambda y: y.c > y.ma5))
                        res[key].append((code, d, pct(side, x.c, ex)))
                        fresh, busy = False, k + 10
            # R2
            orb = g[g.t < "09:09"]
            if len(orb) == 3:
                hi, lo = orb.h.max(), orb.l.min()
                for k in range(3, len(g)):
                    x = g.iloc[k]
                    if x.t >= "10:00":
                        break
                    if x.c > hi or x.c < lo:
                        side = 1 if x.c > hi else -1
                        stop = lo if side > 0 else hi
                        r1 = abs(x.c - stop)
                        def run_to(tend):
                            for j in range(k + 1, len(g)):
                                y = g.iloc[j]
                                if (side > 0 and y.l <= stop) or (side < 0 and y.h >= stop):
                                    return stop
                                if tend and y.t >= tend:
                                    return y.o
                            return g.iloc[-1].c
                        for tend, key in (("10:00", "R2_10"), (None, "R2_引け")):
                            ex = run_to(tend)
                            res[key].append((code, d, (side * (ex - x.c) / r1 - COST / 100 * x.c / r1) if r1 > 0 else np.nan))
                        break
            # R3
            busy = -1
            for k in range(2, len(g) - 1):
                p, x = g.iloc[k - 1], g.iloc[k]
                if x.t < "09:15" or x.t > "14:57" or k <= busy:
                    continue
                if g.iloc[k - 2].c > g.iloc[k - 2].vwap and p.c < p.vwap and x.c > x.vwap:
                    stop = p.l
                    ex = exit_scan(g, k, 1, lambda y, s=stop: y.l <= s)
                    ex = min(ex, ex) if True else ex
                    res["R3"].append((code, d, pct(1, x.c, ex)))
                    busy = k + 10
            # R4
            busy = -1
            for k in range(3, len(g) - 1):
                a, b_, x = g.iloc[k - 2], g.iloc[k - 1], g.iloc[k]
                if k <= busy or x.t > "14:57" or not (a.vavg > 0):
                    continue
                bull2 = a.c > a.o and b_.c > b_.o and a.v > a.vavg and b_.v > b_.vavg
                small = x.c < x.o and (x.o - x.c) <= 0.5 * ((a.c - a.o) + (b_.c - b_.o)) / 2
                if bull2 and small:
                    stop = x.l
                    eng = lambda gg, j: gg.iloc[j].c < gg.iloc[j].o and gg.iloc[j].c < gg.iloc[j - 2].o and gg.iloc[j].o >= gg.iloc[j - 1].c
                    ex = exit_scan(g, k, 1, lambda y, s=stop: y.c < s, extra=eng)
                    res["R4"].append((code, d, pct(1, x.c, ex)))
                    busy = k + 10
            # R5
            if len(g) > 25 and g.iloc[0].t == "09:00":
                b1, b2 = g.iloc[0], g.iloc[1]
                if b1.c > b1.o:
                    mid = (b1.o + b1.c) / 2
                    e10 = g[g.t >= "10:00"]
                    if not e10.empty:
                        x10 = e10.iloc[0].o
                        harami = b2.h <= b1.h and b2.l >= b1.l and min(b2.o, b2.c) >= mid
                        upper = b2.h - max(b2.o, b2.c)
                        shoot = b2.c < b2.o and upper >= (b2.o - b2.c) and b2.h >= b1.h * 0.999
                        if harami:
                            res["R5買"].append((code, d, pct(1, b2.c, x10)))
                        if shoot:
                            res["R5売"].append((code, d, pct(-1, b2.c, x10)))
    names = {"R1買": "R1 VWAP・5本線の上の初押しで買い（アドテスト型）", "R1売": "R1 の売り版（VWAP・5本線の下の初戻り）",
             "R2_10": "R2 9:00〜9:09の箱の抜け→10:00（R）（フジクラ型）", "R2_引け": "R2 同→大引け（R）",
             "R3": "R3 VWAPを1本割って戻したら買い（フジクラ型）", "R4": "R4 出来高陽線2本＋小陰線で買い（ソフトバンクG型）",
             "R5買": "R5 寄り陽線→2本目が高値圏はらみで買い→10:00（キオクシア型）", "R5売": "R5 寄り陽線→2本目が長い上ヒゲ陰線で売り→10:00"}
    owner = {"R1買": "6857", "R1売": "6857", "R2_10": "5803", "R2_引け": "5803", "R3": "5803", "R4": "9984", "R5買": "285A", "R5売": "285A"}
    rows = []
    for key, lst in res.items():
        ev = pd.DataFrame(lst, columns=["code", "d", "r"])
        if ev.empty:
            rows.append({"決め事": names[key], "名指し": "なし"})
            continue
        unit = "R" if key.startswith("R2") else "%"
        own, oth = ev[ev.code == owner[key]], ev[ev.code != owner[key]]
        s_own, s_oth = st("", own.r, own.d, unit), st("", oth.r, oth.d, unit)
        rows.append({"決め事": names[key], "名指しの銘柄": f"{NAMED[owner[key]]} {s_own.get('回数', 0)}回 平均{s_own.get(f'平均{unit}', '')}{unit} t{s_own.get('t値', '')}",
                     "他の銘柄": f"{s_oth.get('回数', 0)}回 平均{s_oth.get(f'平均{unit}', '')}{unit} 日ごと{s_oth.get(f'日ごと平均{unit}', '')} t{s_oth.get('t値', '')} 前{s_oth.get('前半', '')}/後{s_oth.get('後半', '')}"})
    table("投稿の決め事（3分足・往復0.1%込み）: 名指しの銘柄と、他の銘柄", rows)


def time_slots(b1s: dict[str, pd.DataFrame], b3: dict[str, pd.DataFrame]) -> None:
    eff, brk = {}, {}
    for code, b in b1s.items():
        for d, g in b.groupby(b.index.date):
            t = g.index.strftime("%H:%M")
            for h in range(9, 15):
                for m in (0, 15, 30, 45):
                    a = f"{h:02d}:{m:02d}"
                    z = f"{h:02d}:{m + 15:02d}" if m < 45 else f"{h + 1:02d}:00"
                    x = g[(t >= a) & (t < z)]
                    if len(x) < 8:
                        continue
                    path = np.abs(np.diff(np.r_[x.o.iloc[0], x.c.to_numpy()])).sum()
                    if path > 0:
                        eff.setdefault(a, []).append(abs(x.c.iloc[-1] - x.o.iloc[0]) / path)
    for code, g0 in b3.items():
        for d, g in g0.groupby("d"):
            g = g.reset_index(drop=True)
            for k in range(10, len(g) - 5):
                x = g.iloc[k]
                prev = g.iloc[k - 10:k]
                hi, lo = prev.h.max(), prev.l.min()
                if x.c > hi or x.c < lo:
                    side = 1 if x.c > hi else -1
                    slot = f"{x.t[:3]}{'00' if int(x.t[3:]) < 30 else '30'}"
                    brk.setdefault(slot, []).append(pct(side, x.c, g.iloc[k + 5].c))
    rows = [{"時間帯": a, "効率（15分）": round(float(np.mean(v)), 3), "件数": len(v)} for a, v in sorted(eff.items())]
    table("15分ごとの効率（1に近いほど一方向、0に近いほど行って戻る）", rows)
    rows = [{"30分枠": a, "抜けの回数": len(v), "抜けた向きに15分後の平均%（コスト込み）": round(float(np.mean(v)), 3),
             "勝率%": round(float(np.mean(np.array(v) > 0)) * 100)} for a, v in sorted(brk.items())]
    table("直前30分の高安を3分足終値で抜けた後15分（ダマシの多さ）", rows)


def main() -> None:
    codes = list(NAMED) + OTHERS
    b1 = dl1m(codes)
    b3 = {c: to3m(b) for c, b in b1.items()}
    days = sorted({d for b in b3.values() for d in b.d.unique()})
    out(f"1分足 {len(b1)}銘柄・{days[0]}〜{days[-1]}・{len(days)}日（3分足に組み直し）")
    # 寄りの足があるかの確認（R2・R5の回数が少ないため）
    for c, b in list(b3.items())[:6]:
        first = b.groupby("d").t.apply(lambda x: ",".join(sorted(x)[:4]))
        out(f"確認 {c}: 1分足の最初の時刻 {sorted(set(b1[c].groupby(b1[c].index.date).apply(lambda x: x.index[0].strftime('%H:%M'))))[:5]} / 3分足の最初の4本 {first.iloc[:3].tolist()}")
    run_rules(b3)
    time_slots(b1, b3)
    p = os.environ.get("GITHUB_STEP_SUMMARY")
    if p:
        with open(p, "a") as fh:
            fh.write("\n".join(OUTS) + "\n")


if __name__ == "__main__":
    main()
