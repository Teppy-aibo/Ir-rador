# 4. 何円・何%割れたら抜けと数えるか: 抜けた足の終値が線からどれだけ離れたかで成績とダマシの割合を比べる
import numpy as np, pandas as pd, eng, tri2
D5, D1 = eng.load(); ctx, days = eng.day_ctx(D5); mid = days[len(days)//2]
def run(P):
    rows = []
    for e in eng.events(D5, ctx, P):
        j, s, px = e['j'], e['向き'], e['C'][e['j']]
        ln = e['up'](j) if s > 0 else e['lo'](j)
        pth = eng.path(D5, D1, e['code'], e['d'], e['tend']); stp = eng.stops(e)['b']; risk = max(abs(px-stp), px*0.001)
        g, _, _ = eng.sim(pth, s, px, stp, px*(1+s*0.008), 25, True, e['tend'])
        g10, _, _ = eng.sim(pth, s, px, stp, None, 10, True, e['tend'])
        C = e['C']; back = j+1 < len(C) and ((s > 0 and C[j+1] < e['up'](j+1)) or (s < 0 and C[j+1] > e['lo'](j+1)))
        rows.append(dict(d=e['d'], code=e['code'], ex=s*(px-ln)/e['thr'], exp=s*(px-ln)/px*100, r=g/risk, r10=g10/risk, back=back))
    return pd.DataFrame(rows)
R = run(tri2.P)
print(f"今の決め事（線から揺れ(thr)の0.1倍を越えて終値）{len(R)}回。ダマシ=次の5分足の終値が線の内側に戻る")
print(f"線からの離れ: 中央 {R.exp.median():.2f}%（thr の {R.ex.median():.2f} 倍）")
R['b'] = pd.cut(R.exp, [0, 0.05, 0.1, 0.2, 0.3, 0.5, 99])
for k, s in R.groupby('b', observed=True):
    a, b2 = s[s.d < mid], s[s.d >= mid]
    print(f"  離れ{k}%: {len(s)}回 ダマシ{s.back.mean():.0%} 0.8%か25分 {s.r.mean():+.3f}R 10分 {s.r10.mean():+.3f}R（前半{a.r.mean():+.3f}/後半{b2.r.mean():+.3f}）")
print("\n抜けの決め事を変えて引き直した時（三角そのものは同じ引き方）")
for brk in (0.0, 0.1, 0.2, 0.3, 0.5):
    P = dict(tri2.P); P['brk'] = brk; S = run(P)
    print(f"  thr の {brk} 倍: {len(S)}回 ダマシ{S.back.mean():.0%} 0.8%か25分 {S.r.mean():+.3f}R 10分 {S.r10.mean():+.3f}R（前半{S[S.d<mid].r.mean():+.3f}/後半{S[S.d>=mid].r.mean():+.3f}）")
