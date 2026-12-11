"""12/11 ユーザー「全部行こう」の検証案③〜⑩（①②は手元の1分足で測り済み）。heavy-check から手動で動かす（universe は使わない）。
③ 窓+15%の指値空売り（前の晩に置く）・損切り+8%逆指値 → 前引けで手じまい と 大引けで手じまい（60分足2年・プライム）
④ その銘柄だけの-10%急落（TOPIXは-1%より上）→翌朝の寄りで買い、1/2/5日（日足6年・プライム・代金20億以上）
⑤ 月火で-2〜-4%下げた週（その銘柄自身／日経）→水曜の引けで買い、翌週金曜の引けで売る（日足10年・大型108）
⑥ ストップ高で引けた翌日、寄りで空売り→引け（日足6年・プライム・代金5億以上）
⑦ 引けの板寄せ: 15:20の5分足の終値→大引け（日足の終値）。前日比±3/5%で逆向き（5分足60日・大型108）
⑧ 全面安（1306が-2%以下）の日、引けで一番下げた銘柄（AI半導体8・大型108）を買い→翌朝の寄りで売る（日足6年）
⑩ 月末最終日の14:30の始値で買い→大引け（60分足2年・大型108と1306）
往復0.1%込み。⑨（決算またぎ）は過去の決算発表日が無料で取れないので測らない。結果はログと Summary。
"""
from __future__ import annotations

import os
import time

import numpy as np
import pandas as pd

from book_value import limit_of
from week_flow import UNIV, download, prime_codes
from weekend_1205 import AI8, OUTS, out, st, table

COST = 0.1


def dl_intra(codes: list[str], period: str, interval: str) -> dict[str, pd.DataFrame]:
    import yfinance as yf
    res = {}
    syms = [c if c.startswith("^") else f"{c}.T" for c in codes]
    for n in range(0, len(syms), 40):
        part = syms[n:n + 40]
        for a in range(3):
            try:
                df = yf.download(part, period=period, interval=interval, progress=False, auto_adjust=False, group_by="ticker", threads=True)
                break
            except Exception as e:  # noqa: BLE001
                print("取得失敗", e); time.sleep(10)
        else:
            continue
        for s in part:
            if s not in df.columns.get_level_values(0):
                continue
            one = df[s][["Open", "High", "Low", "Close", "Volume"]].dropna()
            one = one[one["Close"] > 0]
            if one.empty:
                continue
            idx = one.index.tz_convert("Asia/Tokyo") if one.index.tz is not None else one.index
            b = pd.DataFrame({"o": one.Open.to_numpy(), "h": one.High.to_numpy(), "l": one.Low.to_numpy(), "c": one.Close.to_numpy(), "v": one.Volume.to_numpy()})
            b["d"] = idx.strftime("%Y%m%d"); b["t"] = idx.strftime("%H:%M")
            res[s.replace(".T", "")] = b
        print(f"{interval} {min(n + 40, len(syms))}/{len(syms)}", flush=True)
        time.sleep(2)
    return res


def yearly(x: pd.DataFrame, col: str) -> str:
    y = x.assign(y=pd.to_datetime(x.d).dt.year).groupby("y")[col].agg(["size", "mean"])
    return ", ".join(f"{k}:{int(r['size'])}回 {r['mean']:+.2f}" for k, r in y.iterrows())


def main() -> None:
    t0 = time.time()
    prime = prime_codes()
    out(f"プライム {len(prime)}銘柄")
    daily = download([f"{c}.T" for c in prime] + ["1306.T", "^N225"], "6y")
    tp = daily.get("1306.T"); nk = daily.get("^N225")
    tpc = (tp.close / tp.close.shift(1) - 1) * 100
    tpc = tpc[(tpc.abs() < 8)]  # 分割の飛びを除く
    out(f"日足 {len(daily)}本 取得 {time.time() - t0:.0f}秒")

    # ④ ⑥ ⑧（日足6年）
    r4, r6, r8w, r8a = [], [], [], []
    for s, b in daily.items():
        if s in ("1306.T", "^N225"):
            continue
        o, h, l, c, v = (b[k].to_numpy() for k in ("open", "high", "low", "close", "volume"))
        idx = b.index; val = pd.Series(c * v).rolling(20).mean().shift(1).to_numpy() / 1e8
        for i in range(21, len(b) - 6):
            pc = c[i - 1]
            ch = (c[i] / pc - 1) * 100
            # ④
            if ch <= -10 and val[i] >= 20 and abs(ch) < 40:
                t = tpc.get(idx[i], np.nan)
                e = o[i + 1]
                rr = {f"h{k}": (c[i + k] / e - 1) * 100 - COST for k in (1, 2, 5)}
                r4.append(dict(d=idx[i], code=s, ch=ch, tp=t, gapn=(o[i + 1] / c[i] - 1) * 100, **rr))
            # ⑥ ストップ高で引けた
            lim = limit_of(pc)
            if c[i] >= pc + lim - 1e-6 and c[i] == h[i] and val[i] >= 5:
                e = o[i + 1]
                yorazu = o[i + 1] >= c[i] + limit_of(c[i]) - 1e-6
                r6.append(dict(d=idx[i], code=s, gap=(o[i + 1] / c[i] - 1) * 100, yorazu=yorazu,
                               oc=(e - c[i + 1]) / e * 100 - COST, oh=(h[i + 1] / e - 1) * 100,
                               first=(c[i - 1] < c[i - 2] + limit_of(c[i - 2]) - 1e-6)))
    ev4 = pd.DataFrame(r4); ev6 = pd.DataFrame(r6)
    out("\n## ④ その銘柄だけの-10%急落→翌朝の寄りで買う（プライム・日足6年・20日平均代金20億以上、単位=%・手数料込み）")
    rows = []
    for nm, x in [("全部の-10%急落", ev4), ("TOPIXが-1%より上（その銘柄だけ）", ev4[ev4.tp > -1]),
                  ("TOPIXが-1%以下（全体も下げ）", ev4[ev4.tp <= -1]), ("その銘柄だけ×翌朝さらに下窓-2%以下", ev4[(ev4.tp > -1) & (ev4.gapn <= -2)]),
                  ("その銘柄だけ×-15%以下", ev4[(ev4.tp > -1) & (ev4.ch <= -15)])]:
        for k in (1, 2, 5):
            rows.append(st(f"{nm} 保有{k}日", x[f"h{k}"], x.d, unit="%"))
    table("④ -10%急落の翌朝買い", rows)
    x = ev4[ev4.tp > -1]
    if len(x):
        out("④ その銘柄だけ・保有2日の年別: " + yearly(x, "h2"))

    out("\n## ⑥ ストップ高で引けた翌日、寄りで空売り→大引け（プライム・日足6年・代金5億以上、単位=%）")
    if len(ev6):
        y = ev6[~ev6.yorazu]
        rows = [st("全部（寄らずを除く）", y.oc, y.d, unit="%"),
                st("初めてのS高", y[y.first].oc, y[y.first].d, unit="%"),
                st("2日目以上の連続S高", y[~y.first].oc, y[~y.first].d, unit="%"),
                st("翌朝+5%以上の窓", y[y.gap >= 5].oc, y[y.gap >= 5].d, unit="%"),
                st("翌朝0〜+5%の窓", y[(y.gap >= 0) & (y.gap < 5)].oc, y[(y.gap >= 0) & (y.gap < 5)].d, unit="%"),
                st("翌朝マイナスの窓", y[y.gap < 0].oc, y[y.gap < 0].d, unit="%")]
        table("⑥ S高翌日の寄り売り", rows)
        out(f"⑥ 寄らず {int(ev6.yorazu.sum())}件／{len(ev6)}件。寄りからの高値の伸び 中央{y.oh.median():.1f}%・上位25% {y.oh.quantile(.75):.1f}%（損切りの置き場所の目安）")
        out("⑥ 年別: " + yearly(y, "oc"))

    # ⑧ 全面安の日
    out("\n## ⑧ 全面安（1306 -2%以下）の日、引けで一番下げた銘柄を買い→翌朝の寄りで売る（日足6年、単位=%）")
    crash_days = set(tpc[tpc <= -2].index)
    rows = []
    for nm, codes in (("AI半導体8", AI8), ("大型108", UNIV["大型108"])):
        best, alls, ds = [], [], []
        for d in sorted(crash_days):
            moves = {}
            for c in codes:
                b = daily.get(f"{c}.T")
                if b is None or d not in b.index:
                    continue
                i = b.index.get_loc(d)
                if i < 1 or i + 1 >= len(b):
                    continue
                moves[c] = ((b.close.iloc[i] / b.close.iloc[i - 1] - 1) * 100, (b.open.iloc[i + 1] / b.close.iloc[i] - 1) * 100 - COST)
            if len(moves) < 3:
                continue
            w = min(moves, key=lambda k: moves[k][0])
            best.append(moves[w][1]); alls.append(np.mean([m[1] for m in moves.values()])); ds.append(d)
        rows += [st(f"{nm} 一番下げた銘柄", best, ds, unit="%"), st(f"{nm} 全部を同じ額", alls, ds, unit="%")]
        # 普段の日の引け→翌朝
        norm = []
        for c in codes:
            b = daily.get(f"{c}.T")
            if b is None:
                continue
            norm += list(((b.open.shift(-1) / b.close - 1) * 100 - COST).dropna().to_numpy())
        out(f"⑧ {nm} 普段の日の引け→翌朝の寄り 平均{np.mean(norm):+.3f}%（{len(norm)}回）")
    table("⑧ 全面安の日の引け買い→翌朝", rows)

    # ⑤（大型108 日足10年）
    out("\n## ⑤ 月火で下げた週の水曜引け買い→翌週金曜引け（大型108・日足10年、単位=%）")
    d10 = download([f"{c}.T" for c in UNIV["大型108"]] + ["^N225"], "10y")
    n10 = d10.get("^N225")
    def weeks(b: pd.DataFrame):
        s = b.close
        wk = s.index.to_period("W-FRI")
        res = []
        g = {k: v for k, v in s.groupby(wk)}
        keys = sorted(g)
        for j in range(1, len(keys) - 1):
            cur, prev, nxt = g[keys[j]], g[keys[j - 1]], g[keys[j + 1]]
            tue = cur[cur.index.dayofweek <= 1]; wed = cur[cur.index.dayofweek == 2]
            if len(tue) == 0 or len(wed) == 0 or len(nxt) == 0:
                continue
            mt = (tue.iloc[-1] / prev.iloc[-1] - 1) * 100
            res.append(dict(d=wed.index[0], mt=mt, r=(nxt.iloc[-1] / wed.iloc[0] - 1) * 100 - COST))
        return pd.DataFrame(res)
    nkw = weeks(n10).set_index("d")
    allr = []
    for c in UNIV["大型108"]:
        b = d10.get(f"{c}.T")
        if b is None:
            continue
        w = weeks(b)
        w = w[w.r.abs() < 40]
        w["nk"] = w.d.map(nkw.mt)
        allr.append(w)
    W = pd.concat(allr)
    rows = [st("全部の週（比べる相手）", W.r, W.d, unit="%"),
            st("その銘柄が月火-2〜-4%", W[(W.mt <= -2) & (W.mt > -4)].r, W[(W.mt <= -2) & (W.mt > -4)].d, unit="%"),
            st("その銘柄が月火-4%以下", W[W.mt <= -4].r, W[W.mt <= -4].d, unit="%"),
            st("日経が月火-2〜-4%（全銘柄）", W[(W.nk <= -2) & (W.nk > -4)].r, W[(W.nk <= -2) & (W.nk > -4)].d, unit="%"),
            st("日経-2〜-4%×その銘柄-2%以下", W[(W.nk <= -2) & (W.nk > -4) & (W.mt <= -2)].r, W[(W.nk <= -2) & (W.nk > -4) & (W.mt <= -2)].d, unit="%")]
    table("⑤ 月火で下げた週", rows)
    x = W[(W.nk <= -2) & (W.nk > -4)]
    if len(x):
        out("⑤ 日経-2〜-4%の週・年別: " + yearly(x, "r"))
        dd = x.groupby("d").r.mean()
        out(f"⑤ 1週1回にまとめると {len(dd)}週 平均{dd.mean():+.3f}%（全部の週の平均 {W.groupby('d').r.mean().mean():+.3f}%）")

    # ③（60分足2年）
    out("\n## ③ 前の晩に前日終値+15%の指値空売り・損切り+8%逆指値 → 前引け／大引け（60分足2年・プライム・代金5億以上、単位=R=8%）")
    cut = pd.Timestamp.today() - pd.Timedelta(days=725)
    cand = set()
    for s, b in daily.items():
        if s in ("1306.T", "^N225"):
            continue
        bb = b[b.index >= cut]
        if len(bb) < 2:
            continue
        hit = (bb.high >= bb.close.shift(1) * 1.15)
        val = (b.close * b.volume).rolling(20).mean().shift(1) / 1e8
        if (hit & (val.reindex(bb.index) >= 5)).any():
            cand.add(s.replace(".T", ""))
    out(f"③ 候補の銘柄 {len(cand)}")
    h60 = dl_intra(sorted(cand), "730d", "60m")
    r3 = []
    for code, b in h60.items():
        dy = daily.get(f"{code}.T")
        if dy is None:
            continue
        val = (dy.close * dy.volume).rolling(20).mean().shift(1) / 1e8
        for d, g in b.groupby("d"):
            dt = pd.Timestamp(d)
            if dt not in dy.index:
                continue
            i = dy.index.get_loc(dt)
            if i < 1 or val.iloc[i] < 5:
                continue
            pc = dy.close.iloc[i - 1]; lvl = pc * 1.15
            if dy.high.iloc[i] < lvl:
                continue
            lim = pc + limit_of(pc)
            if dy.open.iloc[i] >= lim - 1e-6:
                continue  # S高寄り
            g = g.sort_values("t")
            e = None; k0 = None
            for k in range(len(g)):
                if g.h.iloc[k] >= lvl:
                    e = max(g.o.iloc[k], lvl); k0 = k; break
            if e is None:
                continue
            stop = e * 1.08
            am = g[g.t < "12:00"]
            res = {}
            for nm, part in (("前引け", am), ("大引け", g)):
                pp = part[part.index >= g.index[k0]]
                if nm == "前引け" and g.t.iloc[k0] >= "12:00":
                    res[nm] = np.nan; continue
                ex = pp.c.iloc[-1] if len(pp) else e
                if (pp.h >= stop).any():
                    ex = stop
                res[nm] = ((e - ex) / e * 100 - COST) / 8
            r3.append(dict(d=dt, code=code, open_fill=dy.open.iloc[i] >= lvl, t=g.t.iloc[k0], big=val.iloc[i] >= 50, **res))
    ev3 = pd.DataFrame(r3)
    if len(ev3):
        rows = []
        for nm, x in (("全部", ev3), ("寄りで約定", ev3[ev3.open_fill]), ("場中に届いて約定", ev3[~ev3.open_fill]), ("代金50億以上", ev3[ev3.big])):
            for col in ("前引け", "大引け"):
                y = x[x[col].notna()]
                rows.append(st(f"{nm}→{col}", y[col], y.d))
        table("③ +15%指値空売り", rows)
        y = ev3[ev3["前引け"].notna()]
        out("③ 前引け・年月別: " + yearly(y.assign(d=y.d), "前引け"))

    # ⑩ 月末（60分足2年）と ⑦（5分足60日）
    out("\n## ⑩ 月末最終日の14:30の始値で買い→大引け（60分足2年・大型108と1306、単位=%）")
    big = UNIV["大型108"] + ["1306"]
    hb = dl_intra(big, "730d", "60m")
    rows10 = []
    for code, b in hb.items():
        for d, g in b.groupby("d"):
            g = g.sort_values("t"); x = g[g.t >= "14:30"]
            if x.empty:
                continue
            rows10.append(dict(code=code, d=pd.Timestamp(d), r=(g.c.iloc[-1] / x.o.iloc[0] - 1) * 100 - COST))
    R10 = pd.DataFrame(rows10)
    days = sorted(R10.d.unique()); dser = pd.Series(days)
    last = set(dser.groupby(dser.dt.to_period("M")).max())
    first = set(dser.groupby(dser.dt.to_period("M")).min())
    R10["last"] = R10.d.isin(last); R10["first"] = R10.d.isin(first)
    rows = []
    for nm, x in (("大型108 月末最終日", R10[(R10.code != "1306") & R10["last"]]), ("大型108 それ以外の日", R10[(R10.code != "1306") & ~R10["last"]]),
                  ("1306 月末最終日", R10[(R10.code == "1306") & R10["last"]]), ("1306 それ以外の日", R10[(R10.code == "1306") & ~R10["last"]]),
                  ("大型108 月初の日", R10[(R10.code != "1306") & R10["first"]])):
        rows.append(st(nm, x.r, x.d, unit="%"))
    table("⑩ 14:30→大引け", rows)

    out("\n## ⑦ 引けの板寄せ: 15:20の5分足の終値→大引け（5分足60日・大型108、単位=%）")
    m5 = dl_intra(UNIV["大型108"], "60d", "5m")
    rows7 = []
    for code, b in m5.items():
        dy = daily.get(f"{code}.T")
        if dy is None:
            continue
        for d, g in b.groupby("d"):
            dt = pd.Timestamp(d)
            if dt not in dy.index:
                continue
            i = dy.index.get_loc(dt)
            x = g[g.t == "15:20"]
            if x.empty or i < 1:
                continue
            p = x.c.iloc[0]; pc = dy.close.iloc[i - 1]; fin = dy.close.iloc[i]
            rows7.append(dict(d=dt, code=code, ch=(p / pc - 1) * 100, mv=(fin / p - 1) * 100))
    R7 = pd.DataFrame(rows7)
    if len(R7):
        out(f"⑦ 15:20→大引けの動き 全体平均{R7.mv.mean():+.3f}%・絶対値の中央{R7.mv.abs().median():.3f}%（{len(R7)}件）。15:20と大引けが同じ値の割合 {(R7.mv.abs() < 1e-9).mean():.0%}")
        rows = []
        for th in (2, 3, 5):
            u = R7[R7.ch >= th]; dn = R7[R7.ch <= -th]
            rows += [st(f"前日比+{th}%以上→売り", -u.mv - COST, u.d, unit="%"), st(f"前日比-{th}%以下→買い", dn.mv - COST, dn.d, unit="%"),
                     st(f"前日比+{th}%以上→買い（同じ向き）", u.mv - COST, u.d, unit="%"), st(f"前日比-{th}%以下→売り（同じ向き）", -dn.mv - COST, dn.d, unit="%")]
        table("⑦ 15:20→大引け", rows)
    out(f"\n全体の時間 {time.time() - t0:.0f}秒")
    p = os.environ.get("GITHUB_STEP_SUMMARY")
    if p:
        with open(p, "a") as fh:
            fh.write("\n".join(OUTS) + "\n")


if __name__ == "__main__":
    main()
