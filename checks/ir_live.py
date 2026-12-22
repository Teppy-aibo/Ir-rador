"""場中（9:00〜15:20）のTDnet開示の直後に買ったら取れるかを測るための材料を書き出す（12/22）。

1. やのしん TDnet WEB-API（予備に TDnet 公式の一覧）で、直近の取引日の開示一覧を取る。
2. 場中の開示のうち、題名が業績修正・増配・自社株買い・TOB・決算短信などの物だけ残す。
3. その銘柄の Yahoo 5分足（約60日）・1分足（約4週）・日足（売買代金の平均用）を取る。
4. 開示一覧と、開示のあった日の足だけを gzip→base64 の 'B64:<名前>:' 行でログに出す。

計算は手元でする。コミットもしない・注文もしない。
"""
from __future__ import annotations

import argparse
import base64
import datetime as dt
import gzip
import json
import re
import time

import pandas as pd
import requests

UA = {"User-Agent": "Mozilla/5.0 (research script)"}
KEEP = re.compile(r"業績予想|上方修正|下方修正|配当予想|増配|剰余金の配当|自己株式取得|自己株式の取得|公開買付|ＴＯＢ|TOB|ＭＢＯ|MBO|決算短信|株式分割|特別配当|業務提携|資本提携|受注")


def trading_days(n_back: int):
    today = dt.date.today()
    d = today - dt.timedelta(days=n_back)
    out = []
    while d <= today:
        if d.weekday() < 5:
            out.append(d.strftime("%Y%m%d"))
        d += dt.timedelta(days=1)
    return out


def fetch_list(day: str):
    items = []
    try:
        r = requests.get(f"https://webapi.yanoshin.jp/webapi/tdnet/list/{day}.json?limit=3000", headers=UA, timeout=60)
        if r.status_code == 200:
            for x in r.json().get("items", []):
                d = x.get("Tdnet", {})
                items.append((str(d.get("pubdate", ""))[11:16], str(d.get("company_code", ""))[:4],
                              d.get("company_name", ""), d.get("title", "")))
    except Exception as ex:  # noqa: BLE001
        print("やのしん失敗", day, ex)
    if items:
        return items
    for page in range(1, 40):
        url = f"https://www.release.tdnet.info/inbs/I_list_{page:03d}_{day}.html"
        try:
            r = requests.get(url, headers=UA, timeout=60)
        except Exception:  # noqa: BLE001
            break
        if r.status_code != 200:
            break
        r.encoding = "utf-8"
        n = 0
        for tr in re.split(r"<tr[\s>]", r.text)[1:]:
            def cell(cls):
                m = re.search(r'class="[^"]*' + cls + r'[^"]*"[^>]*>([\s\S]*?)</td>', tr)
                return re.sub(r"<[^>]+>", "", m.group(1)).strip() if m else ""
            t, c, nm = cell("kjTime"), cell("kjCode"), cell("kjName")
            m = re.search(r'kjTitle[^"]*"[^>]*>\s*<a href="[^"]+"[^>]*>([\s\S]*?)</a>', tr)
            if t and c and m:
                items.append((t, c[:4], nm, re.sub(r"<[^>]+>", "", m.group(1)).strip()))
                n += 1
        if n == 0:
            break
    return items


def dl(codes, interval, windows):
    import yfinance as yf
    res = {}
    end = dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=1)
    for s, e in windows(end):
        for i in range(0, len(codes), 80):
            chunk = codes[i:i + 80]
            df = None
            for _ in range(3):
                try:
                    df = yf.download([f"{c}.T" for c in chunk], start=s.strftime("%Y-%m-%d"), end=e.strftime("%Y-%m-%d"),
                                     interval=interval, progress=False, auto_adjust=False, group_by="ticker", threads=True)
                    break
                except Exception as ex:  # noqa: BLE001
                    print("取得失敗", ex)
                    time.sleep(10)
            if df is None or df.empty:
                continue
            for c in chunk:
                sym = f"{c}.T"
                if sym not in df.columns.get_level_values(0):
                    continue
                one = df[sym][["Open", "High", "Low", "Close", "Volume"]].dropna()
                one = one[one["Close"] > 0]
                if not one.empty:
                    res.setdefault(c, []).append(one)
            time.sleep(1)
    out = {}
    for c, parts in res.items():
        one = pd.concat(parts).sort_index()
        one = one[~one.index.duplicated()]
        if one.index.tz is not None:
            one.index = one.index.tz_convert("Asia/Tokyo")
        out[c] = one
    return out


def emit(name, rows):
    raw = gzip.compress("\n".join(rows).encode())
    b = base64.b64encode(raw).decode()
    print(f"行数 {name} {len(rows)}")
    for i in range(0, len(b), 4000):
        print(f"B64:{name}:" + b[i:i + 4000])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--universe", default="")
    ap.parse_args()
    days = trading_days(62)
    ev = []
    for d in days:
        items = fetch_list(d)
        k = 0
        for t, c, nm, title in items:
            if "09:00" <= t <= "15:20" and KEEP.search(title) and re.fullmatch(r"[0-9A-Z]{4}", c or ""):
                ev.append((d, t, c, nm.replace(",", " "), title.replace(",", " ").replace("\n", " ")))
                k += 1
        print(d, "一覧", len(items), "場中の対象", k)
        time.sleep(0.5)
    emit("events", [",".join(x) for x in ev])
    codes = sorted({x[2] for x in ev})
    need = {(x[2], x[0]) for x in ev}
    print("銘柄数", len(codes))

    daily = dl(codes, "1d", lambda end: [(end - dt.timedelta(days=130), end)])
    rows = []
    for c, df in daily.items():
        for ts, r in df.iterrows():
            rows.append(f"{c},{ts:%Y%m%d},{r.Open:g},{r.High:g},{r.Low:g},{r.Close:g},{int(r.Volume)}")
    emit("daily", rows)

    for interval, windows in (
        ("5m", lambda end: [(end - dt.timedelta(days=59), end)]),
        ("1m", lambda end: [(end - dt.timedelta(days=7 * (w + 1)), end - dt.timedelta(days=7 * w)) for w in range(4)]),
    ):
        bars = dl(codes, interval, windows)
        rows = []
        for c, df in bars.items():
            df = df[(df.index.strftime("%H:%M") >= "09:00") & (df.index.strftime("%H:%M") < "15:31")]
            for ts, r in df.iterrows():
                if (c, ts.strftime("%Y%m%d")) in need:
                    rows.append(f"{c},{ts:%Y%m%d},{ts:%H:%M},{r.Open:g},{r.High:g},{r.Low:g},{r.Close:g},{int(r.Volume)}")
        emit("bars" + interval, rows)
    print("END")


if __name__ == "__main__":
    main()
