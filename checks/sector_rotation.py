"""業種の「次はどこへ行くか」（セクターローテの順番）が過去のデータで読めるかを測る。
GitHub Actions の「heavy-check」から手動で動かす。結果は Summary（表）と成果物（CSV）。コミットはしない。

使う値: 東証17業種のETF 1617〜1633（Yahoo 日足・配当込み調整値・取れる期間すべて）。
  - 1日で±20%を超える動きはデータの段差（分割・異常値）とみなして0にする。
  - 日の検証では、その日に出来高0のETFの値は使わない（売買のない日の古い値が「翌日に追いつく」偽の連動を作るため）。
業種の強さ = その期間の騰落 − 17業種の平均（相場全体の上げ下げを除いた「相対」）。

先に決めた測り方（結果を見て変えない）:
  期間の長さ k = 1日・5日（週）・20日（月）。期間は重ならないように区切る。
  前半（学ぶ）・後半（確かめる）は期間の数で半分に分ける。
  A. 主役の次: 前の期間の相対1位（主役）ごとに、次の期間にどの業種が一番強かったかを前半で数え、
     後半で「主役がAなら前半で決めた次の業種Bを持つ」を試す。主役が5回未満の組は使わない。
     比べる相手: 主役をそのまま持つ（勢いが続く）・前の期間の最下位を持つ（戻り）・毎回適当に1業種（=0）。
  B. 連動の表: その時点までのデータだけで「業種Aの今の相対 → 業種Bの次の相対」の傾き（17×17）を出し、
     今の相対から次の相対を予想して上位3業種を持つ（毎期間、過去だけで作り直す＝先読みなし）。
     前半は学ぶ期間なので、成績は後半（と後半の年ごと）で見る。比べる相手: 同じ表を前の期間の自分の相対だけで作る版。
  コスト: 入れ替えた業種1本ごとに往復0.2%（ETFの売り買いの幅）を引いた値も出す。
合格の目安: 後半の t値2以上・後半の年ごとの大半がプラス・コスト後もプラス。
"""

from __future__ import annotations

import argparse
import math
import os
import time
from pathlib import Path

import numpy as np
import pandas as pd

OUT = Path(os.environ.get("OUT_DIR", "out"))
COST = 0.2  # 1本の入れ替えごとの往復%（業種ETFは売り買いの幅が広い）

SECTORS = {
    "1617": "食品", "1618": "エネルギー資源", "1619": "建設・資材", "1620": "素材・化学", "1621": "医薬品",
    "1622": "自動車・輸送機", "1623": "鉄鋼・非鉄", "1624": "機械", "1625": "電機・精密", "1626": "情報通信・サービス",
    "1627": "電力・ガス", "1628": "運輸・物流", "1629": "商社・卸売", "1630": "小売", "1631": "銀行",
    "1632": "金融（除く銀行）", "1633": "不動産",
}
HORIZONS = {"1日": 1, "5日": 5, "20日": 20}


def download() -> tuple[pd.DataFrame, pd.DataFrame]:
    import yfinance as yf
    syms = [f"{c}.T" for c in SECTORS]
    for attempt in range(3):
        try:
            df = yf.download(syms, period="max", interval="1d", progress=False, auto_adjust=True,
                             group_by="ticker", threads=True)
            break
        except Exception as e:  # noqa: BLE001
            print(f"取得失敗（{attempt + 1}回目）: {e}")
            time.sleep(10)
    else:
        raise SystemExit("取得できず")
    close, vol = {}, {}
    for s in syms:
        if s not in df.columns.get_level_values(0):
            print(f"{s} 取れず")
            continue
        one = df[s][["Close", "Volume"]].dropna()
        one = one[one["Close"] > 0]
        one.index = pd.to_datetime(one.index).tz_localize(None).normalize()
        close[s[:4]] = one["Close"]
        vol[s[:4]] = one["Volume"]
    c, v = pd.DataFrame(close).sort_index(), pd.DataFrame(vol).sort_index()
    print("取得:", {k: (str(c[k].first_valid_index().date()), int(c[k].count())) for k in c})
    return c, v


def daily_returns(c: pd.DataFrame, v: pd.DataFrame) -> pd.DataFrame:
    r = c.pct_change(fill_method=None) * 100
    jumps = (r.abs() > 20).sum()
    if jumps.sum():
        print("段差として0にした日数:", {k: int(n) for k, n in jumps.items() if n})
    r = r.mask(r.abs() > 20, 0.0)
    return r, v


def periods(r: pd.DataFrame, v: pd.DataFrame, k: int) -> pd.DataFrame:
    """重ならない k 日ごとの相対の騰落（%）。行=期間の最終日"""
    if k == 1:
        x = r.where(v > 0)  # 売買のない日の値は使わない
    else:
        x = r
    x = x.dropna(how="all")
    # 全業種がそろってから始める（新しいETFを待つ）
    start = x.apply(lambda s: s.first_valid_index()).max()
    x = x.loc[start:].iloc[1:]
    g = np.arange(len(x)) // k
    lg = np.log1p(x.fillna(0) / 100)
    p = (np.expm1(lg.groupby(g).sum()) * 100)
    if k == 1:
        p = p.where(x.notna().values)
    p.index = x.index[[min((i + 1) * k - 1, len(x) - 1) for i in range(len(p))]]
    if len(x) % k:
        p = p.iloc[:-1]  # 途中の期間は使わない
    rel = p.sub(p.mean(axis=1), axis=0)
    return rel


def tstat(s: pd.Series) -> float:
    s = s.dropna()
    if len(s) < 3 or s.std(ddof=1) == 0:
        return 0.0
    return float(s.mean() / (s.std(ddof=1) / math.sqrt(len(s))))


def summarize(name: str, ret: pd.Series, turns: pd.Series | None, k: int) -> dict:
    ret = ret.dropna()
    if ret.empty:
        return dict(方法=name, 回数=0)
    net = ret - (turns.reindex(ret.index).fillna(1) * COST if turns is not None else COST)
    h = len(ret) // 2
    years = net.groupby(net.index.year).sum()
    return dict(方法=name, 回数=len(ret), 平均=round(ret.mean(), 3), 勝率=round((ret > 0).mean() * 100),
                t値=round(tstat(ret), 2), 前半=round(ret.iloc[:h].mean(), 3), 後半=round(ret.iloc[h:].mean(), 3),
                コスト後平均=round(net.mean(), 3), コスト後t値=round(tstat(net), 2),
                年率換算=round(net.mean() * 245 / k, 1),
                プラスの年=f"{int((years > 0).sum())}/{len(years)}")


def test_transition(rel: pd.DataFrame, k: int) -> tuple[list[dict], pd.DataFrame]:
    leader = rel.idxmax(axis=1)
    loser = rel.idxmin(axis=1)
    nxt = rel.shift(-1)
    rows = pd.DataFrame({"leader": leader, "loser": loser}).iloc[:-1]
    n = len(rows)
    half = rows.index[n // 2]
    train = rows.index < half
    # 前半で「主役A → 次に一番強い業種B」を決める（B≠Aも、B=Aも許す）
    table = []
    pick = {}
    for a, idx in rows[train].groupby("leader").groups.items():
        if len(idx) < 5:
            continue
        m = nxt.loc[idx].mean()
        b = m.idxmax()
        pick[a] = b
        table.append(dict(主役=SECTORS[a], 回数=len(idx), 次に強かった=SECTORS[b], 次の相対平均=round(m[b], 3),
                          主役自身の次=round(m[a], 3)))
    test_idx = rows.index[~train]
    ret_pick = pd.Series({d: nxt.at[d, pick[rows.at[d, "leader"]]] for d in test_idx if rows.at[d, "leader"] in pick})
    ret_mom = pd.Series({d: nxt.at[d, rows.at[d, "leader"]] for d in rows.index})
    ret_rev = pd.Series({d: nxt.at[d, rows.at[d, "loser"]] for d in rows.index})
    # 後半だけでも主役ごとの「次の1位」を数え直し、前半の答えと同じだった割合
    same = 0
    tot = 0
    for a, idx in rows[~train].groupby("leader").groups.items():
        if a in pick and len(idx) >= 5:
            tot += 1
            same += int(nxt.loc[idx].mean().idxmax() == pick[a])
    out = [
        summarize(f"A 主役の次（前半で決めた業種を後半で持つ）※後半{len(ret_pick)}回 前半と後半で答えが同じ主役 {same}/{tot}", ret_pick, None, k),
        summarize("比べる: 主役をそのまま持つ（勢い・全期間）", ret_mom.loc[test_idx], None, k),
        summarize("比べる: 最下位を持つ（戻り・全期間）", ret_rev.loc[test_idx], None, k),
    ]
    return out, pd.DataFrame(table)


def test_leadlag(rel: pd.DataFrame, k: int, own_only: bool) -> tuple[dict, pd.Series, pd.DataFrame]:
    X = rel.values
    n = len(X)
    start = n // 2
    rets, turns, dates = [], [], []
    prev = set()
    for t in range(start, n - 1):
        past_x = X[:t]       # 0..t-1 の今
        past_y = X[1:t + 1]  # 1..t の次
        mask = ~np.isnan(past_x).any(1) & ~np.isnan(past_y).any(1)
        px, py = past_x[mask], past_y[mask]
        if len(px) < 30 or np.isnan(X[t]).any() or np.isnan(X[t + 1]).any():
            continue
        if own_only:
            beta = np.array([np.polyfit(px[:, j], py[:, j], 1)[0] for j in range(px.shape[1])])
            pred = beta * X[t]
        else:
            # 17業種の今から各業種の次を当てる重回帰（少しだけ縮める＝リッジ）
            lam = 0.1 * len(px) * np.mean(px.var(0))
            A = px.T @ px + lam * np.eye(px.shape[1])
            B = np.linalg.solve(A, px.T @ py)
            pred = X[t] @ B
        top = set(np.argsort(pred)[-3:])
        rets.append(X[t + 1][list(top)].mean())
        turns.append(len(top - prev) / 3 if prev else 1)
        prev = top
        dates.append(rel.index[t])
    s = pd.Series(rets, index=dates)
    tu = pd.Series(turns, index=dates)
    name = "B 連動の表（自分の今だけ）" if own_only else "B 連動の表（17業種の今→次・過去だけで毎回作り直し）"
    res = summarize(name + "で上位3業種・後半", s, tu, k)
    # 最新のデータでの予想（参考）
    mask = ~np.isnan(X[:-1]).any(1) & ~np.isnan(X[1:]).any(1)
    px, py = X[:-1][mask], X[1:][mask]
    lam = 0.1 * len(px) * np.mean(px.var(0))
    B = np.linalg.solve(px.T @ px + lam * np.eye(px.shape[1]), px.T @ py)
    last = rel.dropna().iloc[-1]
    pred = pd.Series(last.values @ B, index=[SECTORS[c] for c in rel.columns]).sort_values(ascending=False)
    coef = pd.DataFrame(B, index=[SECTORS[c] for c in rel.columns], columns=[SECTORS[c] for c in rel.columns]).round(3)
    return res, pred, coef


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--universe", default="")  # heavy-check の共通の引数（使わない）
    ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    c, v = download()
    r, v = daily_returns(c, v)
    lines = ["# 業種の次はどこへ行くか（業種ETF17本）", "",
             f"期間: {r.index[0].date()}〜{r.index[-1].date()}。相対=その業種の騰落−17業種の平均。コスト=入れ替え1本ごと往復{COST}%。", ""]
    all_rows = []
    for label, k in HORIZONS.items():
        rel = periods(r, v, k)
        lines += [f"## 期間 {label}（{len(rel)}期間、{rel.index[0].date()}〜{rel.index[-1].date()}、後半は{rel.index[len(rel)//2].date()}から）", ""]
        res, table = test_transition(rel, k)
        b17, pred, coef = test_leadlag(rel, k, own_only=False)
        bown, _, _ = test_leadlag(rel, k, own_only=True)
        rows = res + [b17, bown]
        for x in rows:
            x["期間"] = label
        all_rows += rows
        df = pd.DataFrame(rows).drop(columns=["期間"])
        lines += [df.to_markdown(index=False), "", "前半で数えた「主役 → 次に一番強かった業種」:", "",
                  table.to_markdown(index=False) if not table.empty else "(なし)", "",
                  "最新の期間の相対から表Bが予想する次の強い順（参考・未検証の答えなら使わない）:", "",
                  pred.round(3).to_frame("予想の相対%").to_markdown(), ""]
        table.to_csv(OUT / f"transition_{k}.csv", index=False)
        coef.to_csv(OUT / f"leadlag_coef_{k}.csv")
        rel.to_csv(OUT / f"relative_{k}.csv")
    pd.DataFrame(all_rows).to_csv(OUT / "summary.csv", index=False)
    text = "\n".join(lines)
    print(text)
    summ = os.environ.get("GITHUB_STEP_SUMMARY")
    if summ:
        with open(summ, "a", encoding="utf-8") as f:
            f.write(text + "\n")


if __name__ == "__main__":
    main()
