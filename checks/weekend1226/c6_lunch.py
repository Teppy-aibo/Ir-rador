# 6. 昼またぎ: 前場に業種の向きと同じ向きで抜け、前引けで含み益の玉を持ち越した場合
# (a) 前引け→後場寄りの窓  (b) 後場の伸び。昼は逆指値が動かないので、後場寄りで損切りの値を越えていたら寄り値で約定。
import numpy as np, pandas as pd, eng
D5, D1 = eng.load(); ctx, days = eng.day_ctx(D5); ev = eng.events(D5, ctx); mid = days[len(days)//2]
rows = []
for e in ev:
    if e['tend'] > 690 or np.sign(e['sec']) != e['向き']: continue
    j, s, px, T = e['j'], e['向き'], e['C'][e['j']], e['T']
    stp = eng.stops(e)['b']; risk = max(abs(px-stp), px*0.001)
    pth = eng.path(D5, D1, e['code'], e['d'], e['tend'], src='5')
    g, why, tx = eng.sim(pth, s, px, stp, None, None, True, e['tend'])
    if why != 'am_end' or g <= 0: continue                                  # 前引けまで損切りに掛からず含み益
    g5 = D5[(e['code'], e['d'])]; am = g5[g5.t <= '11:25']; pm = g5[g5.t >= '12:30']
    if am.empty or pm.empty: continue
    c_am, o_pm = am.c.iloc[-1], pm.o.iloc[0]
    pp = eng.path(D5, D1, e['code'], e['d'], 750, src='5')
    pm_eod, why2, _ = eng.sim(pp, s, px, stp, None, None, False, 750)        # 後場寄りから大引けまで（損切りは同じ値）
    pm_30, _, _ = eng.sim(pp, s, px, stp, None, 30, False, 750)
    be = px                                                                  # 後場は建値に逆指値を上げた場合
    pm_be, _, _ = eng.sim(pp, s, px, be if (s > 0 and o_pm > be) or (s < 0 and o_pm < be) else stp, None, None, False, 750)
    gap_hit = (s > 0 and o_pm <= stp) or (s < 0 and o_pm >= stp)
    rows.append(dict(code=e['code'], d=e['d'], s=s, am=g/risk, gap=s*(o_pm-c_am)/px*100, gapR=s*(o_pm-c_am)/risk,
                     pm_open=s*(o_pm-px)/risk, pm_eod=pm_eod/risk, pm_30=pm_30/risk, pm_be=pm_be/risk, gap_hit=gap_hit))
R = pd.DataFrame(rows); R.to_csv('/tmp/wk/c6.csv', index=False)
print(f"前場・業種と同じ向き・前引けで含み益: {len(R)}回 {R.d.nunique()}日 {R.code.nunique()}銘柄（{days[1]}〜{days[-1]}、5分足）")
print(f"(a) 前引け→後場寄りの窓（持っている向きを+）: 平均{R.gap.mean():+.3f}% 中央{R.gap.median():+.3f}% 逆向きの上位5% {R.gap.quantile(0.05):+.2f}% 最悪{R.gap.min():+.2f}% 良い方の上位5% {R.gap.quantile(0.95):+.2f}%")
print(f"    R で: 平均{R.gapR.mean():+.3f}R 逆向きの上位5% {R.gapR.quantile(0.05):+.2f}R 最悪{R.gapR.min():+.2f}R。後場寄りで損切りの値を越えて寄った {R.gap_hit.sum()}回")
w = R.loc[R.gap.idxmin()]; print(f"    最悪の例: {w.code} {w.d} 窓{w.gap:+.2f}%")
print(f"(b) 1回あたり（入りからの R）: 前引けで降りる {R.am.mean():+.3f}R / 後場寄りで降りる {R.pm_open.mean():+.3f}R / 後場30分 {R.pm_30.mean():+.3f}R / 大引けまで(同じ損切り) {R.pm_eod.mean():+.3f}R / 後場は建値に逆指値 {R.pm_be.mean():+.3f}R")
print(f"    昼をまたいで増えた分（大引けまで−前引け）: 平均{(R.pm_eod-R.am).mean():+.3f}R t{(R.pm_eod-R.am).mean()/(R.pm_eod-R.am).std()*np.sqrt(len(R)):.1f} 増えた割合{((R.pm_eod-R.am)>0).mean():.0%} 最悪{(R.pm_eod-R.am).min():+.2f}R")
print(f"    後場寄りで降りる−前引け: 平均{(R.pm_open-R.am).mean():+.3f}R")
for nm, s in [('前半', R[R.d < mid]), ('後半', R[R.d >= mid]), ('買い', R[R.s > 0]), ('売り', R[R.s < 0])]:
    print(f"  {nm} {len(s)}回: 窓{s.gap.mean():+.3f}%（下位5% {s.gap.quantile(0.05):+.2f}%）前引け{s.am.mean():+.3f}R → 大引け{s.pm_eod.mean():+.3f}R / 建値逆指値{s.pm_be.mean():+.3f}R")
print("銘柄ごとの窓（3回以上）:")
print(R.groupby('code').gap.agg(['count', 'mean', 'min']).query('count>=3').round(2).sort_values('min').to_string())
