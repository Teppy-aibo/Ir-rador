# 5. 1回目がダマシで戻った後、2回目に終値で抜けた時に入る成績（1回目と比べる）と、負けた直後の合図の成績
import numpy as np, pandas as pd, eng
D5, D1 = eng.load(); ctx, days = eng.day_ctx(D5); ev = eng.events(D5, ctx); mid = days[len(days)//2]
def trade(e, j, px, tend):
    s = e['向き']; H, L = e['H'], e['L']
    stp = (L[max(0, j-5):j+1].min() - px*0.0005) if s > 0 else (H[max(0, j-5):j+1].max() + px*0.0005)
    risk = max(abs(px-stp), px*0.001); pth = eng.path(D5, D1, e['code'], e['d'], tend)
    g, why, tx = eng.sim(pth, s, px, stp, px*(1+s*0.008), 25, True, tend)
    g10, _, _ = eng.sim(pth, s, px, stp, None, 10, True, tend)
    return g/risk, g10/risk, tx
rows = []
for e in ev:
    j, s, C, T = e['j'], e['向き'], e['C'], e['T']; f = e['up'] if s > 0 else e['lo']
    inside = lambda q: (C[q] < f(q)) if s > 0 else (C[q] > f(q))
    r1, r10, tx = trade(e, j, C[j], e['tend'])
    back = next((q for q in range(j+1, min(j+4, len(C))) if inside(q)), None)       # 3本以内に線の内側へ戻る=ダマシ
    sec = None
    if back is not None:
        for q in range(back+1, min(back+7, len(C))):                                   # 戻ってから30分以内にもう一度終値で抜ける
            if T[q] in ('12:30', '12:35'): continue
            if not inside(q) and abs(C[q]-f(q)) > 0.1*e['thr']:
                sec = q; break
    r = dict(code=e['code'], d=e['d'], tend=e['tend'], tx=tx, r1=r1, r10=r10, fail=back is not None, second=sec is not None)
    if sec is not None:
        r['r2'], r['r2_10'], _ = trade(e, sec, C[sec], eng.t2m(T[sec])+5)
    rows.append(r)
R = pd.DataFrame(rows); R.to_csv('/tmp/wk/c5.csv', index=False)
print(f"抜け{len(R)}回。損切り=直近の押し安値の下、出口=0.8%か25分（括弧は10分で降りる）")
print(f" 1回目 全部: {eng.stat(R.r1,'').split(': ')[1]}（10分 {R.r10.mean():+.3f}R）")
print(f" 1回目のうちダマシ(3本以内に戻った) {R.fail.sum()}回: {R[R.fail].r1.mean():+.3f}R")
S = R[R.second]
print(f" 2回目に終値で抜けた {len(S)}回: {eng.stat(S.r2,'').split(': ')[1]}（10分 {S.r2_10.mean():+.3f}R）")
for nm, s in [('前半', S[S.d < mid]), ('後半', S[S.d >= mid])]: print(f"   {nm} {len(s)}回 {s.r2.mean():+.3f}R（10分 {s.r2_10.mean():+.3f}R）")
print(f"  同じ三角の1回目（ダマシの方）の成績 {S.r1.mean():+.3f}R")
# 負けた直後の合図: 同じ日に、その前に終わった自分の取引（全銘柄、時間順）が負けだったか
R = R.sort_values(['d', 'tend']).reset_index(drop=True); prev = []
for d, g in R.groupby('d'):
    done = []
    for i, x in g.iterrows():
        last = [y for y in done if y[0] <= x.tend]
        prev.append(np.nan if not last else (last[-1][1] < 0)); done.append((x.tx, x.r1)); done.sort()
R['after_loss'] = prev
for nm, s in [('直前の取引が負け', R[R.after_loss == True]), ('直前の取引が勝ち/0', R[R.after_loss == False]), ('その日の最初', R[R.after_loss.isna()])]:
    print(f" {nm}: {eng.stat(s.r1,'').split(': ')[1]}（前半{s[s.d<mid].r1.mean():+.3f}/後半{s[s.d>=mid].r1.mean():+.3f}）")
