# 3. 降り方: (A) 5分足の終値で入った時の利確%・時間  (B) 1分足の抜けで入った時の4分  (C) 値幅の小さい日は目標を下げるか
import numpy as np, pandas as pd, eng, scanhook, tri2
D5, D1 = eng.load(); ctx, days = eng.day_ctx(D5); ev = eng.events(D5, ctx)
mid = days[len(days)//2]
# 揺れの大きさ: 前日の5分足の値幅(thr)を、その銘柄の過去20日の中央と比べる
thrp = {k: v['thr']/v['pc'] for k, v in ctx.items()}
def rel(c, d):
    past = [thrp[(c, x)] for x in days if x < d and (c, x) in thrp][-20:]
    return thrp[(c, d)]/np.median(past) if len(past) >= 5 else np.nan
TG = [0.3, 0.5, 0.8, 1.2, None]; TM = [10, 15, 25, 45, None]; KT = [0.5, 1.0, 1.5, 2.0]
rows = []
for e in ev:
    j, s, px = e['j'], e['向き'], e['C'][e['j']]
    pth = eng.path(D5, D1, e['code'], e['d'], e['tend']); stp = eng.stops(e)['b']; risk = max(abs(px-stp), px*0.001)
    r = dict(code=e['code'], d=e['d'], side=s, sec=np.sign(e['sec'])==s, rel=rel(e['code'], e['d']), thrp=thrp[(e['code'], e['d'])]*100, tm=e['tend'])
    for tg in TG:
        for tm in TM:
            g, _, _ = eng.sim(pth, s, px, stp, None if tg is None else px*(1+s*tg/100), tm, True, e['tend']); r[f'{tg}_{tm}'] = g/risk
    for k in KT:
        for tm in (25, None):
            g, _, _ = eng.sim(pth, s, px, stp, px+s*k*e['thr'], tm, True, e['tend']); r[f'k{k}_{tm}'] = g/risk
    rows.append(r)
R = pd.DataFrame(rows); R.to_csv('/tmp/wk/c3.csv', index=False)
print(f"(A) 5分足の終値で入る {len(R)}回。損切り=直近の押し安値の下。1回あたりR（行=利確%、列=時間で降りる分、None=前引け/大引けまで）")
tab = pd.DataFrame({str(tm): [R[f'{tg}_{tm}'].mean() for tg in TG] for tm in TM}, index=[str(t) for t in TG]).round(3)
print(tab.to_string())
for nm, s in [('前半', R[R.d < mid]), ('後半', R[R.d >= mid])]:
    print(nm, pd.DataFrame({str(tm): [s[f'{tg}_{tm}'].mean() for tg in TG] for tm in TM}, index=[str(t) for t in TG]).round(3).to_string(), sep='\n')
print("\n利確を揺れの大きさ(前日の5分足の値幅中央×2=thr)の倍数にした時（25分 / 時間なし）")
for k in KT: print(f"  {k}×thr: {R[f'k{k}_25'].mean():+.3f}R / {R[f'k{k}_None'].mean():+.3f}R")
print(f"thr の中央 {R.thrp.median():.2f}%（＝1.0×thr の目標の大きさ）")
print("\n(C) 揺れの小さい日（その銘柄の前日の揺れが過去20日の中央の0.8倍未満）と大きい日（1.2倍超）")
for nm, s in [('小さい日', R[R.rel < 0.8]), ('普通', R[(R.rel >= 0.8) & (R.rel <= 1.2)]), ('大きい日', R[R.rel > 1.2])]:
    print(f" {nm} {len(s)}回: " + ' '.join(f"{tg}%/25分 {s[f'{tg}_25'].mean():+.3f}" for tg in TG[:4]) + ' | ' + ' '.join(f"{k}thr/25分 {s[f'k{k}_25'].mean():+.3f}" for k in KT))
# 全体の揺れ: その日の全銘柄の rel の中央
dayrel = R.groupby('d').rel.median()
R['drel'] = R.d.map(dayrel)
for nm, s in [('全体が小さい日', R[R.drel < 0.85]), ('全体が普通〜大きい日', R[R.drel >= 0.85])]:
    print(f" {nm} {len(s)}回 {s.d.nunique()}日: " + ' '.join(f"{tg}%/25分 {s[f'{tg}_25'].mean():+.3f}" for tg in TG[:4]) + ' | ' + ' '.join(f"{k}thr/25分 {s[f'k{k}_25'].mean():+.3f}" for k in KT))

# (B) 1分足の抜けで入る: 三角ができている時、次の5分足の中で1分足の終値が線を越えた所で入る
rowsB = []
for (c, d), g in D5.items():
    if c == '1306' or (c, d) not in ctx or (c, d) not in D1 or len(D1[(c, d)]) < 200: continue
    thr = ctx[(c, d)]['thr']; T = list(g.t); H, L, C = g.h.to_numpy(), g.l.to_numpy(), g.c.to_numpy()
    g1 = D1[(c, d)]; m1 = g1.t.map(eng.t2m).to_numpy(); seen = set()
    def hook(k, j, u, l, st):
        if j >= len(T) or T[j] in ('12:30', '12:35'): return
        key = (u[0], u[1], l[0], l[1])
        if key in seen: return
        t0 = eng.t2m(T[j])
        for i in np.where((m1 >= t0) & (m1 < t0+5))[0]:
            x = j-1+(m1[i]-t0+1)/5; cc = g1.c.iloc[i]
            side = 1 if cc > u[2](x) else -1 if cc < l[2](x) else 0
            if side:
                seen.add(key); tin = m1[i]+1
                stp = (L[max(0, k-5):k+1].min() if side > 0 else H[max(0, k-5):k+1].max())
                stp = min(stp, g1.l.iloc[i]) if side > 0 else max(stp, g1.h.iloc[i])
                risk = max(abs(cc-stp), cc*0.001); pth = eng.path(D5, D1, c, d, tin)
                five = (C[j] > u[2](j)) if side > 0 else (C[j] < l[2](j))
                r = dict(code=c, d=d, side=side, five=five, tin=tin)
                for tm in (2, 4, 6, 10, 25):
                    gg, _, _ = eng.sim(pth, side, cc, stp, None, tm, True, tin); r[f't{tm}'] = gg/risk; r[f'p{tm}'] = gg/cc*100
                gg, _, _ = eng.sim(pth, side, cc, stp, cc*(1+side*0.008), 25, True, tin); r['rule'] = gg/risk
                rowsB.append(r); return
    scanhook.scan_hook(T, H, L, C, thr, tri2.P, False, hook)
B = pd.DataFrame(rowsB); B.to_csv('/tmp/wk/c3b.csv', index=False)
print(f"\n(B) 1分足の終値で線を越えた所で入る {len(B)}回（1分足のある日）。損切り=直近の押し安値の下")
for nm, s in [('全部', B), ('5分足の終値でも抜けた', B[B.five]), ('5分足の終値では戻った(ダマシ)', B[~B.five])]:
    print(f" {nm} {len(s)}回: " + ' '.join(f"{tm}分 {s[f't{tm}'].mean():+.3f}R({s[f'p{tm}'].mean():+.2f}%)" for tm in (2, 4, 6, 10, 25)) + f" | 0.8%か25分 {s.rule.mean():+.3f}R")
mB = sorted(B.d.unique())[B.d.nunique()//2]
for nm, s in [('前半', B[B.d < mB]), ('後半', B[B.d >= mB])]: print(f"  {nm}: 4分 {s.t4.mean():+.3f}R / 25分 {s.t25.mean():+.3f}R / 0.8%か25分 {s.rule.mean():+.3f}R")
print(f" 1分足で越えたうち5分足の終値でも抜けた割合 {B.five.mean():.0%}")
