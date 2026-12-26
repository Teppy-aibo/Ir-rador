# 2. 入り方: 5分足の終値ですぐ入る vs 抜けた線への戻りを指値で待つ（何分待つか・約定率・成績）
# 指値は抜けた足の終わりの時点の線の値段。約定は1分足の安値が指値を下回った時だけ（同じ値段では数えない）。
import numpy as np, pandas as pd, eng
D5, D1 = eng.load(); ctx, days = eng.day_ctx(D5); ev = eng.events(D5, ctx)
mid = days[len(days)//2]; rows = []
for e in ev:
    j, s, px = e['j'], e['向き'], e['C'][e['j']]
    pth = eng.path(D5, D1, e['code'], e['d'], e['tend'])
    if pth[5] != 1: continue                                    # 1分足のある日だけ
    st = eng.stops(e); stp = st['b']; risk = max(abs(px-stp), px*0.001)
    lim = e['up'](j) if s > 0 else e['lo'](j)
    r = dict(code=e['code'], d=e['d'], side=s, sec=np.sign(e['sec'])==s, dist=abs(px-lim)/px*100)
    g, _, _ = eng.sim(pth, s, px, stp, px*(1+s*0.008), 25, True, e['tend']); r['now'] = g/risk
    te, O, H, L, C, _ = pth
    for Wm in (5, 10, 15, 20, 30, 60):
        fill = None
        for i in range(len(C)):
            if te[i]-e['tend'] > Wm or (e['tend'] <= 690 < te[i]): break
            if (s > 0 and L[i] <= stp) or (s < 0 and H[i] >= stp): break        # 先に損切りの値まで行ったら取り消し
            if (s > 0 and L[i] < lim) or (s < 0 and H[i] > lim): fill = i; break
        if fill is None: r[f'w{Wm}'] = 0.0; r[f'f{Wm}'] = False; continue
        rk = max(abs(lim-stp), lim*0.001)
        sub = tuple(x[fill:] for x in pth[:5]) + (1,)
        # 約定した足の中は、指値で買った後の同じ足の安値で止めに掛かる場合だけ見る
        g, _, _ = eng.sim(sub, s, lim, stp, lim*(1+s*0.008), 25, True, te[fill]-1)
        r[f'w{Wm}'] = g/rk; r[f'f{Wm}'] = True; r[f'm{Wm}'] = te[fill]-e['tend']
    rows.append(r)
R = pd.DataFrame(rows); R.to_csv('/tmp/wk/c2.csv', index=False)
print(f"1分足のある日の抜け {len(R)}回（{R.d.min()}〜{R.d.max()}）。損切り=直近の押し安値の下、出口=0.8%か25分。指値の回は約定しなければ0R")
print('すぐ入る', eng.stat(R.now, '全部'))
for Wm in (5, 10, 15, 20, 30, 60):
    f = R[f'f{Wm}']
    print(f"戻りを{Wm}分待つ: 約定{f.mean():.0%}（約定までの中央{R[f'm{Wm}'].median():.0f}分）| 抜け1回あたり{R[f'w{Wm}'].mean():+.3f}R | 約定した回だけ {eng.stat(R.loc[f, f'w{Wm}'], '').split(': ')[1]} | 約定しなかった回をすぐ入っていたら {R.loc[~f,'now'].mean():+.3f}R")
for nm, s in [('前半', R[R.d < sorted(R.d.unique())[R.d.nunique()//2]]), ('後半', R[R.d >= sorted(R.d.unique())[R.d.nunique()//2]]), ('業種と同じ', R[R.sec]), ('業種と逆', R[~R.sec])]:
    print(f"  {nm}: すぐ {s.now.mean():+.3f}R / 15分待つ {s.w15.mean():+.3f}R（約定{s.f15.mean():.0%}）/ 30分待つ {s.w30.mean():+.3f}R（約定{s.f30.mean():.0%}）")
print(f"抜けた足の終値と線の差 中央{R.dist.median():.2f}%")
