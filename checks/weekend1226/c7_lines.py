# 7. 機械の線をてっちゃんの線に近づける試し（本番の引き方は変えない。比べた結果を出すだけ）
#  V1 急な動きの後の山谷を起点にする: 6本以内に揺れ(thr)のK倍以上動いたら、その動きの端(一番安い/高い足)より前の山谷を使わない
#  V2 揺れの決め方: 前日1日の5分足の値幅中央 → 直近5日の中央（前日だけ大きく動いた銘柄で揺れが大きくなりすぎないように）
import sys, numpy as np, pandas as pd, eng, scanhook, tri2
W = eng.W
m1 = pd.read_csv(f'{W}/m1.csv', dtype={'code': str, 'd': str})
def bars5(g):   # 1分足→5分足（アプリと同じく終わりの時刻。9:01-9:05→9:05）
    mm = g.t.str[:2].astype(int)*60+g.t.str[3:].astype(int); g = g.assign(b=((mm-1)//5)*5+5)
    a = g.groupby('b').agg(o=('o', 'first'), h=('h', 'max'), l=('l', 'min'), c=('c', 'last'), v=('v', 'sum')).reset_index()
    a['t'] = a.b.map(lambda x: f"{x//60:02d}:{x%60:02d}"); return a
B = {k: bars5(g) for k, g in m1.groupby(['code', 'd'])}
DAYS = sorted(m1.d.unique())
def rng_of(code, d, var):
    ps = [x for x in DAYS if x < d and (code, x) in B]
    if not ps: return None
    if var.get('v2'):
        return np.median([np.median((B[(code, x)].h-B[(code, x)].l).to_numpy()) for x in ps[-5:]])
    return np.median((B[(code, ps[-1])].h-B[(code, ps[-1])].l).to_numpy())
def sharp_ends(H, L, thr, K, nb=6):
    out = []
    for m in range(1, len(H)):
        lo = max(0, m-nb)
        if H[lo:m].max()-L[m] >= K*thr and L[m] <= L[lo:m+1].min(): out.append(m)       # 急な下げの端
        elif H[m]-L[lo:m].min() >= K*thr and H[m] >= H[lo:m+1].max(): out.append(m)   # 急な上げの端
    return out
def run(code, d, var, open_end=True, bars=None):
    a = bars if bars is not None else B.get((code, d))
    if a is None or len(a) < 10: return []
    rng = var.get('rng') or rng_of(code, d, var)
    if rng is None: return []
    thr = rng*tri2.P['mult']; H, L, C = a.h.to_numpy(), a.l.to_numpy(), a.c.to_numpy()
    ff = None
    if var.get('K'):
        ends = sharp_ends(H, L, thr, var['K'])
        ff = lambda k: max([m for m in ends if m+2 <= k], default=0)
    return scanhook.scan_hook(list(a.t), H, L, C, thr, tri2.P, open_end, None, ff)
VARS = {'今の版': {}, 'V1 急な動き(4倍)の後から': {'K': 4}, 'V1 急な動き(3倍)の後から': {'K': 3},
        'V2 揺れ=直近5日': {'v2': 1}, 'V1(3倍)+V2': {'K': 3, 'v2': 1}}
tm = eng.t2m
if __name__ == '__main__' and sys.argv[1:2] == ['ox']:
    D = '/mnt/project-files/charts/三角-5分足版-1222/○×の返事/'
    OX = pd.read_csv(D+'○×_アド東エレク_1222.csv', dtype=str); MISS = pd.read_csv(D+'機械が見落とした三角_1222.csv', dtype=str)
    tris = lambda c, d, v: [dict(u0=e['上の辺'][0], u1=e['上の辺'][2], l0=e['下の辺'][0], l1=e['下の辺'][2]) for e in run(c, d, v)]
    same = lambda a, b, tol=15: all(abs(tm(a[k])-tm(b[k])) <= tol for k in ['u0', 'l0']) and all(abs(tm(a[k])-tm(b[k])) <= tol*2 for k in ['u1', 'l1'])
    OLD = {(c, d): tris(c, d, {}) for (c, d), _ in OX.groupby(['code', 'date'])}
    for nm, v in VARS.items():
        keep = {'○': 0, '△': 0, '×': 0}; tot = dict(keep); bad = 0; found = 0; extra = 0
        for (c, d), g in OX.groupby(['code', 'date']):
            new = tris(c, d, v); old = OLD[(c, d)]
            for _, r in g.iterrows():
                if int(r.no) > len(old): bad += 1; continue
                tot[r['mark']] += 1; keep[r['mark']] += any(same(old[int(r.no)-1], n) for n in new)
            extra += sum(not any(same(o, n) for o in old) for n in new)
        for _, r in MISS.iterrows():
            u = dict(u0=r['上の線の起点'], u1=r['上の線の終点'], l0=r['下の線の起点'], l1=r['下の線の終点'])
            found += any(same(u, n, 20) for n in tris(r.code, r.date, v))
        print(f"{nm}: ○が残る {keep['○']}/{tot['○']}・△ {keep['△']}/{tot['△']}・×が残る {keep['×']}/{tot['×']}・見落としを拾う {found}/{len(MISS)}・新しく増えた三角 {extra}（番号が合わない{bad}）")
if __name__ == '__main__' and sys.argv[1:2] == ['bt']:
    # 60日の5分足(Yahoo)で、各版の抜けの成績（損切り=直近の押し安値の下、0.8%か25分）
    D5, D1 = eng.load(); ctx, days = eng.day_ctx(D5); mid = days[len(days)//2]
    d5days = sorted({d for _, d in D5})
    for nm, v in VARS.items():
        rs = []
        for (c, d), g in D5.items():
            if c == '1306' or (c, d) not in ctx or len(g) < 30: continue
            i = d5days.index(d)
            if v.get('v2'):
                ps = [D5[(c, x)] for x in d5days[max(0, i-5):i] if (c, x) in D5]
                rng = np.median([np.median((p.h-p.l).to_numpy()) for p in ps])
            else: rng = ctx[(c, d)]['thr']/tri2.P['mult']
            vv = dict(v); vv['rng'] = rng
            for e in run(c, d, vv, open_end=False, bars=g):
                j = e['j']; T = list(g.t)
                if T[j] in ('12:30', '12:35'): continue
                tend = tm(T[j])+5; s = e['向き']; px = g.c.iloc[j]
                stp = (g.l.iloc[max(0, j-5):j+1].min()-px*0.0005) if s > 0 else (g.h.iloc[max(0, j-5):j+1].max()+px*0.0005)
                risk = max(abs(px-stp), px*0.001); pth = eng.path(D5, D1, c, d, tend)
                r, _, _ = eng.sim(pth, s, px, stp, px*(1+s*0.008), 25, True, tend); r10, _, _ = eng.sim(pth, s, px, stp, None, 10, True, tend)
                rs.append((d, r/risk, r10/risk))
        R = pd.DataFrame(rs, columns=['d', 'r', 'r10'])
        print(f"{nm}: {len(R)}回 0.8%か25分 {R.r.mean():+.3f}R（前半{R[R.d<mid].r.mean():+.3f}/後半{R[R.d>=mid].r.mean():+.3f}）10分 {R.r10.mean():+.3f}R")
if __name__ == '__main__' and sys.argv[1:2] == ['d1225']:
    import matplotlib; matplotlib.use('Agg'); import matplotlib.pyplot as plt
    from matplotlib import font_manager
    font_manager.fontManager.addfont('/usr/share/fonts/opentype/ipafont-gothic/ipag.ttf'); plt.rcParams['font.family'] = 'IPAGothic'
    codes = [('8035', '東エレク'), ('285A', 'キオクシア'), ('6857', 'アドテスト'), ('7201', '日産'), ('6330', '東洋エンジ')]
    vs = ['今の版', 'V1 急な動き(3倍)の後から', 'V2 揺れ=直近5日', 'V1(3倍)+V2']
    fig, axs = plt.subplots(len(codes), len(vs), figsize=(5*len(vs), 3.3*len(codes)))
    for r, (c, nm) in enumerate(codes):
        a = B[(c, '20261225')]
        for q, vn in enumerate(vs):
            ax = axs[r, q]
            for i in range(len(a)):
                col = '#e05050' if a.c[i] >= a.o[i] else '#3070d0'
                ax.vlines(i, a.l[i], a.h[i], color=col, lw=0.7); ax.bar(i, abs(a.c[i]-a.o[i]) or 0.01, bottom=min(a.o[i], a.c[i]), color=col, width=0.7)
            txt = []
            for e in run(c, '20261225', VARS[vn]):
                a0, h0, a1, h1, b0, l0, b1, l1 = e['線']; j = e['j']
                for (i0, v0, i1, v1, cl) in [(a0, h0, a1, h1, 'orange'), (b0, l0, b1, l1, 'deepskyblue')]:
                    s = (v1-v0)/(i1-i0); xs = np.array([i0, j]); ax.plot(xs, v0+s*(xs-i0), color=cl, lw=1.4)
                if e['向き']: txt.append(f"{e['入り']}{'上' if e['向き']>0 else '下'}"); ax.plot(j, e['入り値'], 'g^' if e['向き'] > 0 else 'mv')
            ticks = [i for i, t in enumerate(a.t) if t.endswith(':00')]
            ax.set_xticks(ticks); ax.set_xticklabels([a.t[i] for i in ticks], fontsize=6); ax.tick_params(axis='y', labelsize=6)
            ax.set_title(f"{nm} {vn}　抜け: {' '.join(txt) or 'なし'}", fontsize=8); ax.grid(alpha=0.2)
    fig.suptitle('12/25 の5分足: 今の版と試しの版（橙=上の線 水色=下の線 ▲▼=抜け）', fontsize=12)
    fig.tight_layout(rect=(0, 0, 1, 0.97)); out = '/mnt/project-files/charts/週末の検証-1226/線の比べ_1225.png'
    import os; os.makedirs(os.path.dirname(out), exist_ok=True); fig.savefig(out, dpi=70); print(out)
