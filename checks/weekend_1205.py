"""12/5 週末の検証まとめ（残っている検証＋新しい検証）。GitHub Actions の heavy-check から手動で動かす。

5分足（Yahoo 直近60日）: AI半導体8銘柄と大型108銘柄
  k11   型11の判定の5項目（前場±1%見送り・25本線外し・箱の幅外し・同じ向きだけ・9:30/10:00のそろい・朝の箱OCO）
  close15  15時台は素直か（30分ごとの効率、寄り→14:30の向きと15:00→引けの向き）
  k17   型17 午前安→後場上げの日、13時以降の5分25本線タッチの押し目買い
  k18   型18 窓-3%以下の日、寄りの足の高値の少し下に売り指値を先置き
  lunchA  A 昼の材料で後場寄りが窓を開けた日（前引け→後場寄り±2%）
  leaderB B 仲間（AI半導体8）が先に寄り値を割った後に残りを売る
日足:
  gapbuy  暴落時（日経20日-3%以下）の下窓を買う（プライム6年）
  e023    大型108 窓+15%以上の寄り売りから、強い上げ相場の日を除く
  tsmom   業種ETF(1617〜1633)の月1回の時系列モメンタム
成績はコスト（往復0.1%）込み。結果はログと Summary に表で出す。コミットはしない。
"""

from __future__ import annotations

import argparse
import math
import os
import time

import numpy as np
import pandas as pd

from week_flow import UNIV, download, prime_codes

COST = 0.1
AI8 = ["6857", "8035", "6920", "6146", "4062", "285A", "5801", "5803"]
OUTS: list[str] = []
DIAG: dict = {}
DROP0 = os.environ.get("DROP0", "1") == "1"


def out(s: str = "") -> None:
    print(s, flush=True)
    OUTS.append(s)


def table(title: str, rows: list[dict]) -> None:
    out(f"\n### {title}")
    if not rows:
        out("（該当なし）")
        return
    cols = list(rows[0].keys())
    out("| " + " | ".join(cols) + " |")
    out("|" + "---|" * len(cols))
    for r in rows:
        out("| " + " | ".join("" if (isinstance(v, float) and math.isnan(v)) else str(v) for v in r.values()) + " |")


def st(name: str, r, d, unit="R") -> dict:
    """r: 1回の成績, d: 日付。日ごとに平均して t値、前半/後半（日付の真ん中で分ける）"""
    r = pd.Series(np.asarray(r, dtype=float))
    d = pd.Series(np.asarray(d))
    ok = r.notna()
    r, d = r[ok].reset_index(drop=True), d[ok].reset_index(drop=True)
    if r.empty:
        return {"名前": name, "回数": 0}
    byday = r.groupby(d).mean().sort_index()
    n = len(byday)
    sd = byday.std(ddof=1) if n > 1 else 0
    t = byday.mean() / (sd / math.sqrt(n)) if sd and n > 1 else 0
    h = n // 2
    return {"名前": name, "回数": len(r), "日数": n, f"平均{unit}": round(r.mean(), 3), f"合計{unit}": round(r.sum(), 2),
            "勝率%": round((r > 0).mean() * 100), f"日ごと平均{unit}": round(byday.mean(), 3), "t値": round(t, 2),
            "前半": round(byday.iloc[:h].mean(), 3) if h else None, "後半": round(byday.iloc[h:].mean(), 3)}


# ---------------------------------------------------------------- 5分足
def dl5m(codes: list[str]) -> dict[str, pd.DataFrame]:
    import yfinance as yf
    res = {}
    syms = [f"{c}.T" for c in codes]
    for n in range(0, len(syms), 40):
        part = syms[n:n + 40]
        for a in range(3):
            try:
                df = yf.download(part, period="60d", interval="5m", progress=False, auto_adjust=False, group_by="ticker", threads=True)
                break
            except Exception as e:  # noqa: BLE001
                print("取得失敗", e)
                time.sleep(10)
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
            b = pd.DataFrame({"o": one["Open"].to_numpy(), "h": one["High"].to_numpy(), "l": one["Low"].to_numpy(),
                              "c": one["Close"].to_numpy(), "v": one["Volume"].to_numpy()})
            b["d"] = idx.strftime("%Y%m%d")
            b["t"] = idx.strftime("%H:%M")
            b = b[(b["t"] >= "09:00") & (b["t"] <= "15:30")].reset_index(drop=True)
            DIAG.setdefault("open0", []).append(float(((b.t == "09:00") & (b.v == 0)).sum() / max((b.t == "09:00").sum(), 1)))
            DIAG.setdefault("last", []).extend(b.groupby("d").t.max().tolist())
            if DROP0:
                b = b[b.v > 0].reset_index(drop=True)  # 出来高0の足（寄り前の気配・引け前の板寄せ待ち）は値段が付いていないので除く
            b["ma25"] = b["c"].rolling(25).mean()
            b["ma5"] = b["c"].rolling(5).mean()
            res[s[:-2]] = b
        print(f"5分足 {min(n + 40, len(syms))}/{len(syms)}", flush=True)
        time.sleep(2)
    return res


def days_of(b: pd.DataFrame) -> dict[str, pd.DataFrame]:
    return {d: g for d, g in b.groupby("d") if len(g) >= 40}


def stop_trade(bars: pd.DataFrame, side: str, entry: float, stop: float, start: int = 0):
    """entry 済みの後、bars を順に見て stop に触れたら損切り、なければ最後の終値。戻り値 exit"""
    for i in range(start, len(bars)):
        b = bars.iloc[i]
        if side == "買い" and b.l <= stop:
            return min(b.o, stop)
        if side == "売り" and b.h >= stop:
            return max(b.o, stop)
    return bars.iloc[-1].c


def oco(bars: pd.DataFrame, hi: float, lo: float):
    """箱の上に買い・下に売りの逆指値。同じ足で両方→-1R。戻り値 (side, R)"""
    risk = hi - lo
    if risk <= 0:
        return None, np.nan
    for i in range(len(bars)):
        b = bars.iloc[i]
        up, dn = b.h >= hi, b.l <= lo
        if up and dn:
            return "両方", -1 - COST / 100 * hi / risk
        if up or dn:
            side = "買い" if up else "売り"
            entry = max(b.o, hi) if up else min(b.o, lo)
            stop = lo if up else hi
            # 入った足の中で反対側に触れたら損切り（同じ足の順番は分からないので悪い方）
            if (up and b.l <= stop) or (dn and b.h >= stop):
                ex = stop
            else:
                ex = stop_trade(bars, side, entry, stop, i + 1)
            r1 = abs(entry - stop)
            R = ((ex - entry) if up else (entry - ex)) / r1 - COST / 100 * entry / r1
            return side, R
    return "約定なし", np.nan


def k11(d5: dict[str, pd.DataFrame]) -> None:
    out("日数（銘柄ごと）: " + ", ".join(f"{c}:{len(days_of(d5[c]))}" for c in AI8 if c in d5))
    out("\n## 型11の判定の5項目（AI半導体8・5分足60日・逆指値を5分足で再現・往復0.1%込み）")
    rows = []
    for code in AI8:
        b = d5.get(code)
        if b is None:
            continue
        for d, g in days_of(b).items():
            sp = lambda a, z: g[(g.t >= a) & (g.t < z)]
            am, box, early = sp("09:00", "10:00"), sp("11:00", "11:30"), sp("09:10", "10:00")
            if len(am) < 10 or len(box) < 5:
                continue
            hi, lo = box.h.max(), box.l.min()
            amw = am.h.max() - am.l.min()
            ma = box.iloc[-1].ma25
            mapct = (box.iloc[-1].c / ma - 1) * 100
            vr = box.v.sum() / early.v.sum() if early.v.sum() > 0 else np.nan
            box_ok, ma_ok, vol_ok = hi - lo <= amw * 0.5, abs(mapct) <= 0.7, vr < 0.5
            side, R = oco(g[g.t >= "12:30"], hi, lo)
            o0 = g.iloc[0].o
            at = lambda t: g[g.t < t].iloc[-1].c if (g.t < t).any() else np.nan
            # 朝の箱（9:00と9:05の足）のOCO、9:10から、手じまい大引け
            mb = sp("09:00", "09:10")
            side_m, R_m = oco(g[g.t >= "09:10"], mb.h.max(), mb.l.min()) if len(mb) >= 1 else (None, np.nan)
            rows.append(dict(d=d, code=code, box_ok=box_ok, ma_ok=ma_ok, vol_ok=vol_ok, side=side, R=R,
                             am=(at("11:30") / o0 - 1) * 100, m930=(at("09:30") / o0 - 1) * 100, m1000=(at("10:00") / o0 - 1) * 100,
                             oc=(g.iloc[-1].c / o0 - 1) * 100, gap=np.nan, side_m=side_m, R_m=R_m,
                             mb_w=(mb.h.max() / mb.l.min() - 1) * 100 if len(mb) >= 1 else np.nan))
    ev = pd.DataFrame(rows)
    if ev.empty:
        out("データなし")
        return
    day = ev.groupby("d").agg(am=("am", "mean"), oc=("oc", "mean"), m930=("m930", "mean"), m1000=("m1000", "mean"))
    ev = ev.join(day[["am"]].rename(columns={"am": "am8"}), on="d")
    trd = ev[ev.side.isin(["買い", "売り", "両方"])].copy()
    all3 = trd.box_ok & trd.ma_ok & trd.vol_ok
    flat = trd.am8.abs() <= 1
    same = ((trd.side == "買い") & (trd.am8 > 0)) | ((trd.side == "売り") & (trd.am8 < 0))
    R = []
    for name, m in [("本番（3条件そろう）", all3), ("見送り側（どれか×）", ~all3), ("全部（条件なし）", all3 | ~all3),
                    ("① 本番＋前場8銘柄平均±1%以内は見送り", all3 & ~flat), ("① 全部＋前場±1%以内は見送り", ~flat),
                    ("② 25本線の条件を外す（箱・しぼみだけ）", trd.box_ok & trd.vol_ok),
                    ("②' 箱の幅の条件を外す（25本線・しぼみだけ）", trd.ma_ok & trd.vol_ok),
                    ("③ 本番＋前場と同じ向きだけ", all3 & same), ("③ 全部＋前場と同じ向きだけ", same),
                    ("③ 全部＋前場と逆の向きだけ", ~same & trd.side.isin(["買い", "売り"])),
                    ("①+③ 全部＋前場±1%超＋同じ向き", ~flat & same)]:
        x = trd[m]
        R.append(st(name, x.R, x.d))
    table("型11 本番と見送り、条件の付け外し（1回=1R、日ごとに平均してt値）", R)
    # ③ 1日の値幅のうち前場・後場の割合（8銘柄平均の寄り→前引け と 後場寄り→引け）
    amabs, ocabs = day.am.abs().mean(), (day.oc - day.am).abs().mean()
    out(f"\n前場の動き（8銘柄平均の寄り→11:30）の大きさ平均 {amabs:.2f}% ／ 後場（11:30→引け）{ocabs:.2f}%。"
        f" 前場と後場が同じ向きの日 {((day.am * (day.oc - day.am)) > 0).mean() * 100:.0f}%（{len(day)}日）")
    # ④ 9:30・10:00 のそろいでトレンドの日（寄り→引け8銘柄平均 ±1.5%超）を当てられるか
    ev2 = ev.copy()
    rows4 = []
    trend = day.oc.abs() > 1.5
    for col, tname in [("m930", "9:30"), ("m1000", "10:00")]:
        sgn = ev2.groupby("d")[col].apply(lambda s: (np.sign(s).sum()))
        for th in (0.5, 1.0):
            pred = (day[col].abs() > th) & (sgn.abs() >= 7)
            hit = (pred & trend).sum()
            same_dir = (np.sign(day[col]) == np.sign(day.oc))[pred].mean() * 100 if pred.any() else np.nan
            # その時刻→引けを、そろった向きに持った場合（8銘柄平均・コスト込み）
            fol = (np.sign(day[col]) * (day.oc - day[col]) - COST)[pred]
            rows4.append({"時刻": tname, "しきい値%": th, "そろった日": int(pred.sum()), "全日": len(day),
                          "うちトレンドの日": int(hit), "トレンドの日の総数": int(trend.sum()),
                          "引けまで同じ向き%": round(same_dir, 0) if not math.isnan(same_dir) else "",
                          "その時刻→引けを同じ向きに持った平均%": round(fol.mean(), 3) if len(fol) else ""})
    table("④ 9:30・10:00に8銘柄中7銘柄以上が同じ向き＋平均がしきい値超え→トレンドの日（寄り→引け±1.5%超）を当てるか", rows4)
    # ⑤ 朝の箱
    m = ev[ev.side_m.isin(["買い", "売り", "両方"])]
    r5 = [st("⑤ 朝の箱（9:00〜9:10の高安）の上下に逆指値→大引け", m.R_m, m.d),
          st("⑤ 箱の幅1.5%以下だけ", m[m.mb_w <= 1.5].R_m, m[m.mb_w <= 1.5].d),
          st("⑤ 箱の幅1.5%超だけ", m[m.mb_w > 1.5].R_m, m[m.mb_w > 1.5].d)]
    table("⑤ 朝の箱のOCO（損切り=箱の反対側、手じまい=大引け）", r5)
    out(f"朝の箱の幅の中央値 {m.mb_w.median():.2f}%")
    # 日ごとの本番の合計R（紙と照らす用）
    s = trd[all3].groupby("d").R.agg(["count", "sum"]).round(2)
    out("\n本番の日ごと（回数・合計R）: " + ", ".join(f"{d}:{int(r['count'])}回{r['sum']:+.2f}" for d, r in s.iterrows()))


def close15(d5: dict[str, pd.DataFrame], codes: list[str], label: str) -> None:
    out(f"\n## 15時台は素直か（{label}・5分足60日）")
    eff = {}
    rows = []
    for code in codes:
        b = d5.get(code)
        if b is None:
            continue
        for d, g in days_of(b).items():
            o0 = g.iloc[0].o
            for a, z in [("09:00", "09:30"), ("09:30", "10:00"), ("10:00", "10:30"), ("10:30", "11:30"), ("12:30", "13:00"),
                         ("13:00", "13:30"), ("13:30", "14:00"), ("14:00", "14:30"), ("14:30", "15:00"), ("15:00", "15:31")]:
                x = g[(g.t >= a) & (g.t < z)]
                if len(x) < 4:
                    continue
                path = np.abs(np.diff(np.r_[x.iloc[0].o, x.c.to_numpy()])).sum()
                if path > 0:
                    eff.setdefault(a, []).append(abs(x.iloc[-1].c - x.iloc[0].o) / path)
            p1430 = g[g.t < "14:30"]
            p15 = g[g.t >= "15:00"]
            if p1430.empty or len(p15) < 4:
                continue
            day_dir = p1430.iloc[-1].c / o0 - 1
            r15 = (p15.iloc[-1].c / p15.iloc[0].o - 1) * 100
            rows.append(dict(d=d, code=code, day=day_dir * 100, r15=r15))
    table("30分ごとの効率（|最後−最初|÷途中の動きの合計、1に近いほど一方向）",
          [{"時間帯": k, "件数": len(v), "効率の平均": round(float(np.mean(v)), 3)} for k, v in eff.items()])
    ev = pd.DataFrame(rows)
    if ev.empty:
        return
    ev["fol"] = np.sign(ev.day) * ev.r15 - COST
    r = [st("寄り→14:30の向きに15:00の寄りで乗り大引けで降りる（%）", ev.fol, ev.d, "%"),
         st("同上 寄り→14:30が±1.5%超の日だけ", ev[ev.day.abs() > 1.5].fol, ev[ev.day.abs() > 1.5].d, "%"),
         st("同上 ±0.5%以内の日だけ", ev[ev.day.abs() <= 0.5].fol, ev[ev.day.abs() <= 0.5].d, "%")]
    table("15:00→引けを、その日の向き（寄り→14:30）に持った場合（コスト込み%）", r)
    agree = (np.sign(ev.day) == np.sign(ev.r15)).mean() * 100
    out(f"向きの一致率 {agree:.0f}%（{len(ev)}件）。15:00→引けの動きの大きさ平均 {ev.r15.abs().mean():.2f}%")


def k17(d5: dict[str, pd.DataFrame], codes: list[str], label: str) -> None:
    out(f"\n## 型17 後場の押し目買い（{label}・5分足60日）")
    rows = []
    for code in codes:
        b = d5.get(code)
        if b is None:
            continue
        for d, g in days_of(b).items():
            o0 = g.iloc[0].o
            am = g[g.t < "11:30"]
            p = g[g.t >= "12:30"]
            if am.empty or len(p) < 20:
                continue
            amr = (am.iloc[-1].c / o0 - 1) * 100
            pm_up = p[p.t < "13:00"].iloc[-1].c > p.iloc[0].o if (p.t < "13:00").any() else False
            # 13:00以降、5本線>25本線・25本線が上向き（3本前より上）で、足の安値が25本線に触れて終値は線の上
            cand = p[p.t >= "13:00"]
            for k in range(len(cand)):
                i = cand.index[k]
                x = b.loc[i]
                if i < 3 or x.t > "14:50":
                    continue
                if x.ma5 > x.ma25 and x.ma25 > b.loc[i - 3].ma25 and x.l <= x.ma25 < x.c:
                    entry, stop = x.c, x.l * 0.999
                    rest = g.loc[i + 1:]
                    if rest.empty or entry <= stop:
                        break
                    ex = stop_trade(rest, "買い", entry, stop)
                    ex30 = stop_trade(rest.iloc[:6], "買い", entry, stop)
                    r1 = entry - stop
                    rows.append(dict(d=d, code=code, am=amr, pm_up=pm_up, R=(ex - entry) / r1 - COST / 100 * entry / r1,
                                     R30=(ex30 - entry) / r1 - COST / 100 * entry / r1, risk=r1 / entry * 100))
                    break
    ev = pd.DataFrame(rows)
    if ev.empty:
        out("該当なし")
        return
    cond = (ev.am <= -1) & ev.pm_up
    r = [st("全部の日（13時以降の最初の25本線タッチ）→大引け", ev.R, ev.d), st("同 →30分後", ev.R30, ev.d),
         st("型17の日（前場-1%以下＋後場寄り→13:00が上げ）→大引け", ev[cond].R, ev[cond].d),
         st("同 →30分後", ev[cond].R30, ev[cond].d),
         st("前場+1%以上の日→大引け（比べる用）", ev[ev.am >= 1].R, ev[ev.am >= 1].d)]
    table("型17（損切り=タッチした足の安値の少し下）", r)
    out(f"損切り幅の中央値 {ev.risk.median():.2f}%")


def k18(d5: dict[str, pd.DataFrame], codes: list[str], label: str) -> None:
    out(f"\n## 型18 窓を開けて下げた日の最初の戻り売り（{label}・5分足60日）")
    rows = []
    for code in codes:
        b = d5.get(code)
        if b is None:
            continue
        dd = days_of(b)
        keys = sorted(dd)
        for j in range(1, len(keys)):
            g, pg = dd[keys[j]], dd[keys[j - 1]]
            pc = pg.iloc[-1].c
            o0 = g.iloc[0].o
            gap = (o0 / pc - 1) * 100
            if gap > -3:
                continue
            h0, l0 = g.iloc[0].h, g.iloc[0].l
            lim = h0 - 0.1 * (h0 - l0)
            stop = h0 * 1.002
            win = g.iloc[1:][g.iloc[1:].t < "09:30"]
            hit = win[win.h >= lim]
            oc = -(g.iloc[-1].c / o0 - 1) * 100 - COST
            if hit.empty or lim <= l0 or stop <= lim:
                rows.append(dict(d=keys[j], code=code, gap=gap, R=np.nan, R10=np.nan, oc=oc, filled=False, pct=np.nan, pct10=np.nan, risk=np.nan))
                continue
            i = hit.index[0]
            entry = max(lim, b.loc[i].o)
            stop = max(stop, entry * 1.005)
            r1 = stop - entry
            if r1 <= 0:
                continue
            if b.loc[i].h >= stop:
                ex = ex10 = stop
            else:
                rest = g.loc[i + 1:]
                ex = stop_trade(rest, "売り", entry, stop)
                ex10 = stop_trade(rest[rest.t < "10:00"], "売り", entry, stop) if (rest.t < "10:00").any() else entry
            c = COST / 100 * entry / r1
            rows.append(dict(d=keys[j], code=code, gap=gap, R=(entry - ex) / r1 - c, R10=(entry - ex10) / r1 - c, oc=oc, filled=True,
                             pct=(1 - ex / entry) * 100 - COST, pct10=(1 - ex10 / entry) * 100 - COST, risk=r1 / entry * 100))
    ev = pd.DataFrame(rows)
    if ev.empty:
        out("該当なし")
        return
    f = ev[ev.filled]
    big = f[f.gap <= -5]
    out(f"損切り幅の中央値 {f.risk.median():.2f}%（最低0.5%）")
    out(f"窓-3%以下 {len(ev)}件・{ev.d.nunique()}日、指値が9:30までに約定 {len(f)}件（{len(f) / len(ev) * 100:.0f}%）")
    table("型18（売り指値=寄りの足の高値−幅の1割、損切り=高値+0.2%、9:30までに届かなければ取消）",
          [st("約定分→大引け", f.R, f.d), st("約定分→10:00", f.R10, f.d), st("窓-5%以下だけ→大引け", big.R, big.d),
           st("約定分→大引け（%）", f.pct, f.d, "%"), st("約定分→10:00（%）", f.pct10, f.d, "%"), st("窓-5%以下→大引け（%）", big.pct, big.d, "%"),
           st("比べる用: 窓-3%以下を寄りで売り→大引け（%）", ev.oc, ev.d, "%")])


def lunch_a(d5: dict[str, pd.DataFrame], codes: list[str], label: str) -> None:
    out(f"\n## A 昼の材料で後場寄りが窓を開けた日（{label}・5分足60日）")
    rows = []
    for code in codes:
        b = d5.get(code)
        if b is None:
            continue
        for d, g in days_of(b).items():
            am, pm = g[g.t < "11:30"], g[g.t >= "12:30"]
            if am.empty or len(pm) < 20:
                continue
            gap = (pm.iloc[0].o / am.iloc[-1].c - 1) * 100
            if abs(gap) < 2:
                continue
            vr = pm.iloc[0].v / max(am.v.iloc[1:].mean(), 1)
            sgn = -1 if gap < 0 else 1  # 窓と同じ向き
            oc = sgn * (pm.iloc[-1].c / pm.iloc[0].o - 1) * 100 - COST
            # 後場最初の15分（12:30〜12:45）の箱を窓と同じ向きに抜けたら入る（5分足の終値）、損切り=箱の反対側、大引け
            bx = pm[pm.t < "12:45"]
            hi, lo = bx.h.max(), bx.l.min()
            rest = pm[(pm.t >= "12:45") & (pm.t < "14:30")]
            R = np.nan
            for k in range(len(rest)):
                x = rest.iloc[k]
                if (sgn < 0 and x.c < lo) or (sgn > 0 and x.c > hi):
                    entry, stop = x.c, (hi if sgn < 0 else lo)
                    side = "売り" if sgn < 0 else "買い"
                    ex = stop_trade(pm.loc[rest.index[k] + 1:], side, entry, stop)
                    r1 = abs(entry - stop)
                    R = (sgn * (ex - entry)) / r1 - COST / 100 * entry / r1
                    break
            rows.append(dict(d=d, code=code, gap=gap, vr=vr, oc=oc, R=R))
    ev = pd.DataFrame(rows)
    if ev.empty:
        out("該当なし")
        return
    dn, up = ev[ev.gap < 0], ev[ev.gap > 0]
    dnv = dn[dn.vr >= 2]
    table("後場寄りの窓±2%以上（前引け→後場寄り）", [
        st("下窓: 後場寄りで売り→大引け（%）", dn.oc, dn.d, "%"),
        st("下窓＋後場寄りの足の出来高が前場平均の2倍以上: 売り→大引け（%）", dnv.oc, dnv.d, "%"),
        st("下窓: 12:30〜12:45の箱の下抜け（5分終値）で売り→大引け", dn.R, dn.d),
        st("上窓: 後場寄りで買い→大引け（%）", up.oc, up.d, "%"),
        st("上窓: 箱の上抜けで買い→大引け", up.R, up.d)])
    out("下窓の日: " + ", ".join(sorted(dn.d.unique())))


def leader_b(d5: dict[str, pd.DataFrame]) -> None:
    out("\n## B 仲間が先に崩れたら売る（AI半導体8・5分足60日）")
    rows, base = [], []
    bars = {c: days_of(d5[c]) for c in AI8 if c in d5}
    alld = sorted(set.intersection(*[set(v) for v in bars.values()]))
    for d in alld:
        gs = {c: bars[c][d].reset_index(drop=True) for c in bars}
        n = min(len(g) for g in gs.values())
        times = gs[AI8[0]].t.tolist()[:n]
        broke = {}
        for k in range(2, n):  # 9:10以降の足
            if times[k] > "11:00":
                break
            for c, g in gs.items():
                if c not in broke and g.loc[k].c < g.loc[0].o:
                    broke[c] = k
            if broke and len(broke) <= 3:
                first_k = min(broke.values())
                if k == first_k:
                    # 先に崩れた（1〜3銘柄）。まだ寄り値の上にいる残りを次の足の寄りで売る
                    for c, g in gs.items():
                        if c in broke or k + 1 >= len(g):
                            continue
                        e = g.loc[k + 1].o
                        rows.append(dict(d=d, code=c, t=times[k + 1], close=(1 - g.iloc[-1].c / e) * 100 - COST,
                                         m60=(1 - g.loc[min(k + 13, len(g) - 1)].c / e) * 100 - COST))
                    break
        # 比べる用: 同じ日の 9:30 に全部を売る
        for c, g in gs.items():
            k = times.index("09:30") if "09:30" in times else None
            if k is None:
                continue
            e = g.loc[k].o
            base.append(dict(d=d, code=c, close=(1 - g.iloc[-1].c / e) * 100 - COST, m60=(1 - g.loc[min(k + 12, len(g) - 1)].c / e) * 100 - COST))
    ev, bs = pd.DataFrame(rows), pd.DataFrame(base)
    if ev.empty:
        out("該当なし")
        return
    table("先に1〜3銘柄が寄り値を5分足終値で割った次の足で、まだ寄り値の上の銘柄を売る（%・コスト込み）", [
        st("条件あり→大引け", ev.close, ev.d, "%"), st("条件あり→60分後", ev.m60, ev.d, "%"),
        st("比べる用: 毎日9:30に全部売る→大引け", bs.close, bs.d, "%"), st("比べる用: 9:30に全部売る→60分後", bs.m60, bs.d, "%")])
    out(f"合図が出た日 {ev.d.nunique()}/{len(alld)}日、合図の時刻の中央値 {sorted(ev.t)[len(ev) // 2]}")


# ---------------------------------------------------------------- 日足
def gapbuy() -> None:
    out("\n## 暴落時の下窓を買う（プライム・日足6年）")
    codes = prime_codes()
    data = download([f"{c}.T" for c in codes] + ["^N225"], "6y")
    nk = data.get("^N225")
    if nk is None:
        out("日経が取れず")
        return
    nk20 = (nk.close / nk.close.shift(20) - 1) * 100
    rows = []
    for s, b in data.items():
        if s == "^N225":
            continue
        o, h, l, c, v = (b[k].to_numpy() for k in ("open", "high", "low", "close", "volume"))
        idx = b.index
        va = pd.Series(v).rolling(20).mean().shift(1).to_numpy()
        for i in range(21, len(b) - 21):
            if not (o[i] <= c[i - 1] * 0.95 and v[i] >= 2 * va[i] and c[i] <= c[i - 1] * 0.97 and c[i] * v[i] >= 5e8
                    and (c[i] - l[i]) <= (h[i] - l[i]) * 0.5):
                continue
            m20 = nk20.get(idx[i], np.nan)
            e = o[i + 1]
            stop = l[i] * 0.998
            if e <= stop:
                continue
            risk = (e - stop) / e * 100
            res = {}
            for hold in (3, 5, 10, 20):
                ex = c[i + hold]
                for k in range(i + 1, i + hold + 1):
                    if c[k] < stop:  # 終値で割ったら翌朝の寄りで売る
                        ex = o[k + 1]
                        break
                res[hold] = ((ex / e - 1) * 100 - COST) / risk
            rows.append(dict(d=idx[i], code=s, m20=m20, risk=risk, **{f"R{k}": x for k, x in res.items()}))
    ev = pd.DataFrame(rows)
    if ev.empty:
        out("該当なし")
        return
    ev = ev[(ev.risk >= 1.5) & (ev.risk <= 8)]
    crash = ev[ev.m20 <= -3]
    calm = ev[ev.m20 > -3]
    r = []
    for name, x in [("日経20日-3%以下（暴落時）", crash), ("それ以外", calm), ("日経20日-6%以下", ev[ev.m20 <= -6])]:
        for k in (3, 5, 10, 20):
            r.append(st(f"{name} 保有{k}日", x[f"R{k}"], x.d))
    table("下窓（-5%以下で寄り・出来高2倍・下半分引け・-3%以下引け・代金5億）を翌朝の寄りで買い、損切り=窓の日の安値を終値で割ったら翌朝（損切り幅1.5〜8%）", r)
    if not crash.empty:
        y = crash.assign(y=pd.to_datetime(crash.d).dt.year).groupby("y").agg(回数=("R5", "size"), 日数=("d", "nunique"), 平均R5=("R5", "mean"))
        out("暴落時・年別（保有5日）: " + ", ".join(f"{yy}:{int(r['回数'])}回/{int(r['日数'])}日 {r['平均R5']:+.2f}R" for yy, r in y.iterrows()))


def e023() -> None:
    out("\n## E023 大型108 窓+15%以上の寄り売りから強い上げ相場を除く（日足6年）")
    data = download([f"{c}.T" for c in UNIV["大型108"]] + ["^N225"], "6y")
    nk = data["^N225"]
    up = (nk.close > nk.close.rolling(25).mean()) & ((nk.close / nk.close.shift(20) - 1) * 100 >= 5)
    up_prev = up.shift(1)  # 前日の引けで分かる
    rows = []
    for s, b in data.items():
        if s == "^N225":
            continue
        for i in range(1, len(b)):
            pc, o, h, l, c = b.close.iloc[i - 1], b.open.iloc[i], b.high.iloc[i], b.low.iloc[i], b.close.iloc[i]
            g = (o / pc - 1) * 100
            if g < 15:
                continue
            if h >= o * 1.02:
                r = -2.0
            elif l <= o * 0.96:
                r = 4.0
            else:
                r = -(c / o - 1) * 100
            rows.append(dict(d=b.index[i], code=s, gap=g, r=r - COST, up=bool(up_prev.get(b.index[i], False))))
    ev = pd.DataFrame(rows)
    if ev.empty:
        out("該当なし")
        return
    table("窓+15%以上を寄りで売り（損切り+2%・利確-4%・どちらも届けば損切り扱い・それ以外は引け）%", [
        st("全部", ev.r, ev.d, "%"), st("強い上げ相場（日経25日線の上かつ20日+5%以上）を除く", ev[~ev.up].r, ev[~ev.up].d, "%"),
        st("強い上げ相場の日だけ", ev[ev.up].r, ev[ev.up].d, "%")])
    out("日付: " + ", ".join(sorted({str(x.date()) for x in ev.d})))


def tsmom() -> None:
    out("\n## 業種ETF(1617〜1633)の月1回の時系列モメンタム（日足・取れる限り）")
    syms = [f"{c}.T" for c in range(1617, 1634)] + ["1306.T"]
    data = download(syms, "max")
    px = pd.DataFrame({s: d.close for s, d in data.items() if s != "1306.T"}).sort_index()
    dr = px.pct_change()
    bad = dr.abs() > 0.2  # 分割・併合の飛びを0にする
    out(f"分割の飛びとして消した日数: {int(bad.sum().sum())}")
    px = (1 + dr.mask(bad, 0).fillna(0)).cumprod().where(px.notna())
    if px.empty:
        out("取れず")
        return
    m = px.resample("ME").last()
    ret = m.pct_change()
    dv = px.pct_change().rolling(60).std().resample("ME").last()
    rows = []
    for lb in (3, 6, 12):
        sig = m / m.shift(lb) - 1
        w = (sig > 0).astype(float) / dv  # 上向きの業種だけ、変動の逆数で重み
        w = w.div(w.sum(axis=1).replace(0, np.nan), axis=0).fillna(0)
        p = (w.shift(1) * ret).sum(axis=1)
        turn = (w - w.shift(1)).abs().sum(axis=1) * COST / 100
        p = (p - turn.shift(1).fillna(0)).iloc[lb + 1:]
        rows.append((f"{lb}か月の向き", p))
    ew = ret.mean(axis=1).iloc[13:]
    rows.append(("比べる用: 17業種を同じ金額でずっと持つ", ew))
    res = []
    for name, p in rows:
        p = p.dropna()
        p = p[p.index >= ew.index[0]]
        h = len(p) // 2
        cum = (1 + p).cumprod()
        dd = (cum / cum.cummax() - 1).min() * 100
        res.append({"名前": name, "月数": len(p), "月平均%": round(p.mean() * 100, 2), "年率%": round(((1 + p.mean()) ** 12 - 1) * 100, 1),
                    "t値": round(p.mean() / (p.std() / math.sqrt(len(p))), 2), "前半%": round(p.iloc[:h].mean() * 100, 2),
                    "後半%": round(p.iloc[h:].mean() * 100, 2), "最大の下げ%": round(dd, 1), "期間": f"{p.index[0]:%Y-%m}〜{p.index[-1]:%Y-%m}"})
    table("月末に判定→翌月持つ（コスト0.1%×入れ替え分）", res)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--universe", default="")
    ap.add_argument("--parts", default="5m,daily")
    a = ap.parse_args()
    parts = a.parts.split(",") if a.universe != "AI半導体" else ["5m", "tsmom"]
    if "5m" in parts:
        big = sorted(set(UNIV["大型108"]) | set(AI8))
        d5 = dl5m(big)
        ds = sorted({d for b in d5.values() for d in b.d.unique()})
        if DIAG:
            out(f"出来高0の足を除く={DROP0}。9:00の足が出来高0だった割合の平均 {np.mean(DIAG['open0']) * 100:.0f}%。"
                f" 1日の最後の足の時刻: {pd.Series(DIAG['last']).value_counts().head(4).to_dict()}")
        out(f"5分足 {len(d5)}銘柄・{ds[0]}〜{ds[-1]}・{len(ds)}日")
        for f in (lambda: k11(d5), lambda: close15(d5, AI8, "AI半導体8"), lambda: close15(d5, big, "大型108"),
                  lambda: k17(d5, AI8, "AI半導体8"), lambda: k17(d5, big, "大型108"), lambda: k18(d5, big, "大型108＋AI半導体"),
                  lambda: lunch_a(d5, big, "大型108＋AI半導体"), lambda: leader_b(d5)):
            try:
                f()
            except Exception as e:  # noqa: BLE001
                import traceback
                out(f"エラー: {e}")
                traceback.print_exc()
    if "tsmom" in parts:
        tsmom()
    if "daily" in parts:
        for f in (e023, tsmom, gapbuy):
            try:
                f()
            except Exception as e:  # noqa: BLE001
                import traceback
                out(f"エラー: {e}")
                traceback.print_exc()
    p = os.environ.get("GITHUB_STEP_SUMMARY")
    if p:
        with open(p, "a") as fh:
            fh.write("\n".join(OUTS) + "\n")


if __name__ == "__main__":
    main()
