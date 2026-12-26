"""Yahoo 1分足（直近約4週）をログに書き出すだけ（12/7 ユーザーの三角を機械で再現するための材料）。
gzip→base64 を 'B64:' 行で出す。手元で読み直して使う。コミットはしない。"""
from __future__ import annotations

import argparse
import base64
import datetime as dt
import gzip
import io
import time

import pandas as pd

AI8 = ["6857", "8035", "6920", "6146", "4062", "285A", "5801", "5803"]


# 場中ライブ用（12/24）: 業種の代表。今日と前日の2日だけ取る（速い）
SECTOR = ["7203", "7267", "7201", "8306", "8316", "8604", "8058", "8001", "6758", "6501",
          "8801", "8802", "7011", "7013", "6857", "8035", "285A", "4062", "5803", "9984",
          "9432", "9101", "4502", "9983", "5401", "1605", "9201", "1306",
          "6330", "4082", "2768", "6269", "5713", "5711"]  # 12/25 レアアース


def dl1m(codes, weeks=5):
    import yfinance as yf
    res = {}
    end = dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=1)
    for w in range(weeks):
        e = end - dt.timedelta(days=7 * w)
        s = e - dt.timedelta(days=7 if weeks > 1 else 5)
        df = None
        for _ in range(3):
            try:
                df = yf.download([f"{c}.T" for c in codes], start=s.strftime("%Y-%m-%d"), end=e.strftime("%Y-%m-%d"),
                                 interval="1m", progress=False, auto_adjust=False, group_by="ticker", threads=True)
                break
            except Exception as ex:  # noqa: BLE001
                print("取得失敗", ex)
                time.sleep(10)
        if df is None or df.empty:
            continue
        for c in codes:
            sym = f"{c}.T"
            if sym not in df.columns.get_level_values(0):
                continue
            one = df[sym][["Open", "High", "Low", "Close", "Volume"]].dropna()
            one = one[one["Close"] > 0]
            if not one.empty:
                res.setdefault(c, []).append(one)
        time.sleep(2)
    rows = []
    for c, parts in res.items():
        one = pd.concat(parts).sort_index()
        one = one[~one.index.duplicated()]
        one.index = one.index.tz_convert("Asia/Tokyo")
        one = one[(one.index.strftime("%H:%M") >= "09:00") & (one.index.strftime("%H:%M") < "15:31")]
        for ts, r in one.iterrows():
            rows.append(f"{c},{ts:%Y%m%d},{ts:%H:%M},{r.Open:g},{r.High:g},{r.Low:g},{r.Close:g},{int(r.Volume)}")
    return rows


def dl5m(codes):
    import yfinance as yf
    df = yf.download([f"{c}.T" for c in codes], period="60d", interval="5m", progress=False,
                     auto_adjust=False, group_by="ticker", threads=True)
    rows = []
    for c in codes:
        sym = f"{c}.T"
        if df is None or df.empty or sym not in df.columns.get_level_values(0):
            continue
        one = df[sym][["Open", "High", "Low", "Close", "Volume"]].dropna()
        one = one[one["Close"] > 0]
        one.index = one.index.tz_convert("Asia/Tokyo")
        for ts, r in one.iterrows():
            rows.append(f"{c},{ts:%Y%m%d},{ts:%H:%M},{r.Open:g},{r.High:g},{r.Low:g},{r.Close:g},{int(r.Volume)}")
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--universe", default="AI半導体")
    a = ap.parse_args()
    if a.universe == "大型108":  # 場中ライブ: 業種の代表・直近数日だけ
        rows = dl1m(SECTOR, weeks=1)
    elif a.universe == "プライム":  # 週末の検証(12/26): 業種の代表34銘柄の1分足(約30日)＋5分足(60日)
        rows = dl1m(SECTOR, weeks=5)
        r5 = dl5m(SECTOR)
        print("5分足の行数", len(r5))
        b5 = base64.b64encode(gzip.compress("\n".join(r5).encode())).decode()
        for i in range(0, len(b5), 4000):
            print("B5:" + b5[i:i + 4000])
    else:
        rows = dl1m(AI8 + ["1306", "9984", "7011", "8802"])
    print("行数", len(rows))
    raw = gzip.compress("\n".join(rows).encode())
    b = base64.b64encode(raw).decode()
    for i in range(0, len(b), 4000):
        print("B64:" + b[i:i + 4000])
    print("END")


if __name__ == "__main__":
    main()
