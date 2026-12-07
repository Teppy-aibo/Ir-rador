"""中長期の本の割安株の型（12/7 ユーザー共有）を測る。heavy-check から手動で動かす（universe=プライム）。
  1) 今の候補: 収益バリュー株（営業利益率10%以上・PER10以下・PBR1.5以下・ROA7%以上、時価総額は1,000億以上に置き換え）
     シクリカルバリュー株（景気敏感の業種・営業益が2年続けて減益か赤字・PSRが自社の過去範囲の下側）
     危ない会社の6項目で足切り
  2) 過去4年: 毎年7月末に、その時点で出ていた年次決算で収益バリュー株を選び1年持つ vs TOPIX(1306)
  3) 暴落の合図: ストップ安100銘柄超・売買代金がプライム時価総額の1%超 → 1306を翌朝の寄りで買う
注意: 財務は Yahoo の年次4期分しかない。銘柄は今のプライム（消えた会社が入らない）・株数は今の数で近似。
"""
from __future__ import annotations

import argparse
import os
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

from week_flow import UNIV, download, prime_codes
from weekend_1205 import OUTS, out, table

CYCL = ("Basic Materials", "Energy")
CYCL_IND = ("Marine Shipping", "Auto", "Semiconductor", "Steel", "Chemicals", "Paper", "Oil", "Metal", "Travel",
            "Airlines", "Building Materials", "Specialty Industrial Machinery", "Engineering & Construction", "Lodging")


def fetch(code: str) -> dict | None:
    import yfinance as yf
    for attempt in range(3):
        try:
            t = yf.Ticker(f"{code}.T")
            info = t.info or {}
            if (info.get("marketCap") or 0) < 1e11:  # 1,000億未満は財務を取らない
                return {"code": code, "info": info}
            return {"code": code, "info": info, "inc": t.income_stmt, "bs": t.balance_sheet, "cf": t.cashflow}
        except Exception as e:  # noqa: BLE001
            print(f"{code} 取得失敗 {attempt + 1}: {e}")
            time.sleep(5 * (attempt + 1))
    return None


def row(df: pd.DataFrame | None, *names: str) -> pd.Series:
    if df is None or df.empty:
        return pd.Series(dtype=float)
    for n in names:
        if n in df.index:
            return df.loc[n].dropna().sort_index()
    return pd.Series(dtype=float)


def danger(f: dict) -> list[str]:
    bs, cf, inc = f.get("bs"), f.get("cf"), f.get("inc")
    bad = []
    ca, cl = row(bs, "Current Assets"), row(bs, "Current Liabilities")
    ta, eq = row(bs, "Total Assets"), row(bs, "Stockholders Equity", "Common Stock Equity")
    debt, ocf = row(bs, "Total Debt"), row(cf, "Operating Cash Flow")
    inv, ar, rev = row(bs, "Inventory"), row(bs, "Accounts Receivable", "Receivables"), row(inc, "Total Revenue")
    if len(ca) and len(cl) and cl.iloc[-1] > ca.iloc[-1] * 1.2:
        bad.append("流動負債＞流動資産")
    if len(ta) and len(eq):
        if eq.iloc[-1] <= 0:
            bad.append("債務超過")
        elif eq.iloc[-1] / ta.iloc[-1] <= 0.2:
            bad.append("自己資本比率20%以下")
    if len(debt) and len(ocf):
        if ocf.iloc[-1] <= 0:
            bad.append("営業CFマイナス")
        elif debt.iloc[-1] / ocf.iloc[-1] > 10:
            bad.append("借金が営業CFの10倍超")
    if len(rev) >= 3:
        g = rev.iloc[-1] / rev.iloc[-3]
        for s, name in ((inv, "在庫"), (ar, "売掛金")):
            if len(s) >= 3 and s.iloc[-3] > 0 and s.iloc[-1] / s.iloc[-3] > g * 1.3 and s.iloc[-1] > s.iloc[-2] > s.iloc[-3]:
                bad.append(f"{name}が売上より速く増え続ける")
    return bad


def oku(x) -> str:
    return "" if x is None or pd.isna(x) else f"{x / 1e8:,.0f}"


def screen(fs: list[dict]) -> None:
    out("\n## 1) 今の候補（時価総額1,000億以上）")
    val, cyc = [], []
    for f in fs:
        i = f["info"]
        if "inc" not in f:
            continue
        pe, pb, om, roa = i.get("trailingPE"), i.get("priceToBook"), i.get("operatingMargins"), i.get("returnOnAssets")
        rev, op = row(f["inc"], "Total Revenue"), row(f["inc"], "Operating Income")
        bad = danger(f)
        base = {"コード": f["code"], "名前": (i.get("shortName") or "")[:18], "業種": i.get("industry", ""),
                "時価総額(億)": oku(i.get("marketCap")), "PER": round(pe, 1) if pe else "", "PBR": round(pb, 2) if pb else "",
                "営業利益率%": round(om * 100, 1) if om else "", "ROA%": round(roa * 100, 1) if roa else "",
                "売上(億)": "→".join(oku(x) for x in rev.iloc[-4:]), "営業益(億)": "→".join(oku(x) for x in op.iloc[-4:]),
                "配当利回り%": round(i.get("dividendYield") or 0, 2), "危ない項目": "・".join(bad) or "なし"}
        if pe and pb and om and roa and 0 < pe <= 10 and pb <= 1.5 and om >= 0.10 and roa >= 0.07:
            val.append(base)
        cyclical = i.get("sector") in CYCL or any(k in (i.get("industry") or "") for k in CYCL_IND)
        if cyclical and len(op) >= 3 and len(rev) >= 3:
            down2 = (op.iloc[-1] < op.iloc[-2] < op.iloc[-3]) or (op.iloc[-1] < 0 and op.iloc[-2] < 0)
            cap, sh = i.get("marketCap"), i.get("sharesOutstanding")
            if down2 and cap and sh:
                # 過去のPSR: 各決算期末の株価×今の株数÷その期の売上
                hist = f.get("px")
                psr_now = cap / rev.iloc[-1]
                psrs = []
                if hist is not None:
                    for d, rv in rev.items():
                        p = hist[hist.index <= d]
                        if len(p) and rv > 0:
                            psrs.append(p.iloc[-1] * sh / rv)
                lo, hi = (min(psrs), max(psrs)) if psrs else (np.nan, np.nan)
                pos = (psr_now - lo) / (hi - lo) if psrs and hi > lo else np.nan
                if pd.isna(pos) or pos <= 0.34:
                    cyc.append(base | {"PSR": round(psr_now, 2), "過去のPSRの範囲": f"{lo:.2f}〜{hi:.2f}" if psrs else "",
                                       "範囲の中の位置(0=最安)": "" if pd.isna(pos) else round(pos, 2)})
    table(f"収益バリュー株の条件に当てはまる会社（{len(val)}社、PER低い順）", sorted(val, key=lambda r: r["PER"]))
    table(f"シクリカルバリュー株の候補（景気敏感・営業益2年減益か赤字・PSRが過去範囲の下3分の1、{len(cyc)}社）",
          sorted(cyc, key=lambda r: (r["範囲の中の位置(0=最安)"] if r["範囲の中の位置(0=最安)"] != "" else 9)))


def backtest(fs: list[dict], px: pd.DataFrame) -> None:
    out("\n## 2) 過去4年: 毎年7月末に収益バリュー株を選び1年持つ（等金額）vs TOPIX(1306)")
    tp = px.get("1306.T")
    if tp is None:
        out("1306が取れず")
        return
    rows, picks_all = [], []
    for y in range(2022, 2026):
        d0, d1 = pd.Timestamp(f"{y}-07-31"), pd.Timestamp(f"{y + 1}-07-31")
        rets, rets_all, names = [], [], []
        for f in fs:
            if "inc" not in f:
                continue
            s = f"{f['code']}.T"
            if s not in px:
                continue
            p = px[s].dropna()
            p0, p1 = p[p.index <= d0], p[p.index <= d1]
            if len(p0) == 0 or len(p1) == 0 or p0.index[-1] < d0 - pd.Timedelta(days=10):
                continue
            r = p1.iloc[-1] / p0.iloc[-1] - 1
            rets_all.append(r)
            inc, bs = f["inc"], f["bs"]
            sh = f["info"].get("sharesOutstanding")
            # 7月末に出ている決算＝期末が4月末以前の最新の年度
            cols = [c for c in inc.columns if c <= d0 - pd.Timedelta(days=90)]
            if not cols or not sh:
                continue
            c = max(cols)
            try:
                rev, op, ni = inc.at["Total Revenue", c], inc.at["Operating Income", c], inc.at["Net Income", c]
                ta = bs.at["Total Assets", c]
                eq = bs.at["Stockholders Equity", c] if "Stockholders Equity" in bs.index else bs.at["Common Stock Equity", c]
            except KeyError:
                continue
            if any(pd.isna(x) for x in (rev, op, ni, ta, eq)) or rev <= 0 or ni <= 0 or eq <= 0:
                continue
            cap = p0.iloc[-1] * sh
            if cap < 1e11:
                continue
            if op / rev >= 0.10 and cap / ni <= 10 and cap / eq <= 1.5 and ni / ta >= 0.07:
                rets.append(r)
                names.append(f["code"])
        t = tp[(tp.index <= d1)].iloc[-1] / tp[tp.index <= d0].iloc[-1] - 1
        rows.append({"年": f"{y}/7→{y + 1}/7", "選ばれた数": len(rets), "平均%": round(np.mean(rets) * 100, 1) if rets else "",
                     "勝った割合(TOPIX超え)%": round(np.mean(np.array(rets) > t) * 100) if rets else "",
                     "TOPIX%": round(t * 100, 1), "1,000億以上の全社平均%": round(np.mean(rets_all) * 100, 1) if rets_all else "",
                     "例": " ".join(names[:12])})
        picks_all += rets
    table("毎年の成績（税・手数料なし）", rows)


LIMITS = [(100, 30), (200, 50), (500, 80), (700, 100), (1000, 150), (1500, 300), (2000, 400), (3000, 500), (5000, 700),
          (7000, 1000), (10000, 1500), (15000, 3000), (20000, 4000), (30000, 5000), (50000, 7000), (70000, 10000),
          (100000, 15000), (150000, 30000), (200000, 40000), (300000, 50000), (500000, 70000), (1e12, 100000)]


def limit_of(p: float) -> float:
    for up, w in LIMITS:
        if p < up:
            return w
    return LIMITS[-1][1]


def crash(codes: list[str], shares: dict[str, float]) -> None:
    out("\n## 3) 暴落の合図（ストップ安の数・売買代金÷時価総額）→ TOPIX(1306)を翌朝の寄りで買う（日足6年）")
    data = download([f"{c}.T" for c in codes] + ["1306.T", "^N225"], "6y")
    nk, tp = data.get("^N225"), data.get("1306.T")
    if nk is None or tp is None:
        out("日経か1306が取れず")
        return
    stop_n, turn, capsum = {}, {}, {}
    for s, b in data.items():
        if s in ("^N225", "1306.T"):
            continue
        c, l, v = b.close, b.low, b.volume
        pc = c.shift(1)
        lim = pc.map(lambda x: limit_of(x) if pd.notna(x) else np.nan)
        sl = (c <= pc - lim * 0.97) & (c <= l * 1.001)
        for d in b.index[sl.fillna(False).to_numpy()]:
            stop_n[d] = stop_n.get(d, 0) + 1
        sh = shares.get(s)
        if not sh:
            continue  # 株数がわからない銘柄は代金比の分母と分子の両方から外す
        for d, x in (c * v).fillna(0).items():
            turn[d] = turn.get(d, 0) + x
        for d, x in (c * sh).dropna().items():
            capsum[d] = capsum.get(d, 0) + x
    df = pd.DataFrame({"stop": pd.Series(stop_n), "turn": pd.Series(turn), "cap": pd.Series(capsum)}).fillna(0)
    df = df.reindex(tp.index).fillna(0)
    df["ratio"] = df.turn / df.cap.replace(0, np.nan) * 100
    df["nk20"] = (nk.close / nk.close.shift(20) - 1).reindex(df.index) * 100
    o, c = tp.open.to_numpy(), tp.close.to_numpy()
    idx = list(df.index)

    def res(mask: pd.Series, name: str) -> list[dict]:
        rr = []
        days = [idx.index(d) for d in df.index[mask.fillna(False).to_numpy()]]
        # 続く日は最初の1日だけ（5営業日以内の重なりは数えない）
        first, last = [], -99
        for i in days:
            if i - last > 5:
                first.append(i)
            last = i
        for hold in (5, 10, 20, 60):
            r = [(c[i + hold] / o[i + 1] - 1) * 100 for i in first if i + hold < len(c)]
            if r:
                rr.append({"合図": name, "保有": f"{hold}日", "回数": len(r), "平均%": round(np.mean(r), 2),
                           "勝率%": round(np.mean(np.array(r) > 0) * 100), "最悪%": round(min(r), 1),
                           "日付": " ".join(str(df.index[i].date()) for i in first[:12])})
        return rr

    rows = []
    rows += res(df.stop >= 100, "ストップ安100銘柄以上")
    rows += res(df.ratio >= 1.0, "売買代金≧時価総額の1%")
    rows += res((df.stop >= 100) & (df.ratio >= 1.0), "両方")
    rows += res(df.nk20 <= -6, "比べる用: 日経20日-6%以下")
    base = [(c[i + 20] / o[i + 1] - 1) * 100 for i in range(len(c) - 21)]
    rows.append({"合図": "比べる用: いつでも", "保有": "20日", "回数": len(base), "平均%": round(np.mean(base), 2),
                 "勝率%": round(np.mean(np.array(base) > 0) * 100), "最悪%": round(min(base), 1), "日付": ""})
    table("TOPIX(1306)を合図の翌朝の寄りで買い、N日後の終値で売る（続けて出た合図は最初の1日だけ）", rows)
    top = df.sort_values("stop", ascending=False).head(8)
    out("ストップ安の多かった日: " + ", ".join(f"{d.date()} {int(r.stop)}銘柄・代金比{r.ratio:.2f}%" for d, r in top.iterrows()))
    top = df.sort_values("ratio", ascending=False).head(8)
    out("代金比の高かった日: " + ", ".join(f"{d.date()} {r.ratio:.2f}%・ストップ安{int(r.stop)}" for d, r in top.iterrows()))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--universe", default="プライム")
    a = ap.parse_args()
    codes = prime_codes() if a.universe == "プライム" else UNIV[a.universe]
    out(f"対象 {len(codes)}銘柄")
    with ThreadPoolExecutor(8) as ex:
        fs = [f for f in ex.map(fetch, codes) if f]
    big = [f for f in fs if "inc" in f]
    out(f"情報が取れた {len(fs)}社、うち時価総額1,000億以上 {len(big)}社")
    import yfinance as yf
    px = yf.download([f"{f['code']}.T" for f in big] + ["1306.T"], period="5y", interval="1d", progress=False,
                     auto_adjust=True)["Close"]
    for f in big:
        s = f"{f['code']}.T"
        if s in px:
            f["px"] = px[s].dropna()
    screen(big)
    backtest(big, px)
    shares = {f"{f['code']}.T": f["info"].get("sharesOutstanding") for f in fs if f["info"].get("sharesOutstanding")}
    crash(codes, shares)
    p = os.environ.get("GITHUB_STEP_SUMMARY")
    if p:
        with open(p, "a") as fh:
            fh.write("\n".join(OUTS) + "\n")


if __name__ == "__main__":
    main()
