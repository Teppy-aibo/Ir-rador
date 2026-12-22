"""5分足の三角（tri2.py、12/22の版で固定）の前場の入りを紙で数える。実弾には使わない。
使い方: python paper.py 1分足.csv 追記先.csv [YYYYMMDD]
1分足.csv は code,date,time,open,high,low,close,volume（ヘッダーあり/なしどちらでも）。
前場（12:00より前）の入りだけ。30分で降りる・引けまで の2通り、損切り=反対側の最後の山谷。手数料は0で数える（12/23 てっちゃん）。"""
import os, sys
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tri2

CODES = ['6857', '8035', '6920', '6146', '4062', '285A', '5801', '5803', '7011', '8802']
COST = 0.0  # 12/23 てっちゃん「国内株の手数料は0で考えていい」


def tmin(t): return int(t[:2]) * 60 + int(t[3:])


def bars5(g):
    g = g.copy(); mm = g.t.map(tmin)
    g['b'] = ((mm - 1) // 5) * 5 + 5
    a = g.groupby('b').agg(h=('h', 'max'), l=('l', 'min'), c=('c', 'last')).reset_index()
    a['t'] = a.b.map(lambda x: f"{x // 60:02d}:{x % 60:02d}")
    return a


def load(p):
    df = pd.read_csv(p, header=None, dtype=str)
    if df.iloc[0, 0] == 'code': df = df.iloc[1:]
    df.columns = ['code', 'd', 't', 'o', 'h', 'l', 'c', 'v']
    for k in 'ohlc': df[k] = df[k].astype(float)
    return df


def day_rows(df, code, d):
    g = df[(df.code == code) & (df.d == d)].sort_values('t').reset_index(drop=True)
    prev = sorted(x for x in df[df.code == code].d.unique() if x < d)
    if len(g) < 100 or not prev: return []
    rng = np.median(bars5(df[(df.code == code) & (df.d == prev[-1])]).eval('h-l'))
    a = bars5(g)
    out = []
    for e in tri2.scan(list(a.t), a.h.to_numpy(), a.l.to_numpy(), a.c.to_numpy(), rng * tri2.P['mult'], tri2.P, False):
        if e['入り'] >= '12:00': continue
        s, px, st, t0 = e['向き'], e['入り値'], e['損切り'], tmin(e['入り'])
        after = g[g.t.map(tmin) > t0].reset_index(drop=True)

        def go(n):
            seg = after.iloc[:n] if n else after
            for _, r in seg.iterrows():
                if (s > 0 and r.l <= st) or (s < 0 and r.h >= st): return s * (st - px) / px * 100, '損切り'
            return (s * (seg.c.iloc[-1] - px) / px * 100, '時間') if len(seg) else (0.0, '-')
        r30, k30 = go(30); rc, kc = go(None)
        out.append(dict(日=d, 銘柄=code, 入り=e['入り'], 向き='買' if s > 0 else '売', 入り値=px, 損切り=st,
                        損切り幅pct=round(abs(px - st) / px * 100, 2), 頂点までの幅比=round(e['幅比'], 2), 線の急さ=round(max(abs(e['su']), abs(e['sl'])), 3),
                        上の線=f"{e['上の辺'][0]} {e['上の辺'][1]:g}→{e['上の辺'][2]} {e['上の辺'][3]:g}",
                        下の線=f"{e['下の辺'][0]} {e['下の辺'][1]:g}→{e['下の辺'][2]} {e['下の辺'][3]:g}",
                        三十分pct=round(r30, 2), 三十分の終わり方=k30,
                        引けまでpct=round(rc, 2), 引けの終わり方=kc))
    return out


def main():
    src, dst = sys.argv[1], sys.argv[2]
    df = load(src)
    d = sys.argv[3] if len(sys.argv) > 3 else df.d.max()
    rows = [r for c in CODES for r in day_rows(df, c, d)]
    old = pd.read_csv(dst, dtype=str) if os.path.exists(dst) else pd.DataFrame()
    if len(old) and (old['日'] == d).any():
        print(d, 'は記録済み'); return
    new = pd.concat([old, pd.DataFrame(rows).astype(str)]) if rows else old
    if not rows and not len(old):
        new = pd.DataFrame(columns=['日'])
    new.to_csv(dst, index=False)
    print(d, len(rows), '件を追記')
    for r in rows: print(r)
    if len(new) and '三十分pct' in new:
        x = new['三十分pct'].astype(float)
        print(f"累計 {len(x)}回 30分 平均{x.mean():+.2f}% 勝率{(x > 0).mean():.0%}")


if __name__ == '__main__':
    main()
