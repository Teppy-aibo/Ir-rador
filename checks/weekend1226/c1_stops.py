# 1. 損切りの置き場所3通り（+元の置き方）を、損の額をそろえて(R)比べる
import numpy as np, pandas as pd, eng
D5, D1 = eng.load(); ctx, days = eng.day_ctx(D5); ev = eng.events(D5, ctx)
mid = days[len(days)//2]; rows = []
for e in ev:
    j, s, px = e['j'], e['向き'], e['C'][e['j']]
    st = eng.stops(e); pth = eng.path(D5, D1, e['code'], e['d'], e['tend'])
    r = dict(code=e['code'], d=e['d'], t=eng.m2t(e['tend']), side=s, px=px,
             sec=np.sign(e['sec'])==s, mkt=np.sign(e['mkt'])==s, bar=pth[5], wr=e['幅比'], steep=abs(e['su'] if s>0 else e['sl']), tm=e['tend'])
    for k, stp in st.items():
        risk = abs(px-stp);
        if (s > 0 and stp >= px) or (s < 0 and stp <= px): r[k+'_w'] = np.nan; continue
        risk = max(risk, px*0.001)                       # 0.1%より狭い損切りは0.1%として株数を数える
        r[k+'_w'] = risk/px*100
        tg = px*(1+s*0.008)
        g, why, _ = eng.sim(pth, s, px, stp, tg, 25, True, e['tend']); r[k+'_rule'] = g/risk; r[k+'_why'] = why
        g2, why2, _ = eng.sim(pth, s, px, stp, None, None, True, e['tend']); r[k+'_hold'] = g2/risk
        r[k+'_stopped'] = why2 == 'stop'
    rows.append(r)
R = pd.DataFrame(rows); R.to_csv('/tmp/wk/c1.csv', index=False)
print(f"期間 {days[1]}〜{days[-1]}（{len(days)-1}日）・{R.code.nunique()}銘柄・三角の抜け{len(R)}回（後場寄り12:30/12:35の足は除く）")
print("損の額をそろえた1回あたりの成績（R=損切りまで行った時の損を1とした倍率）")
NM = dict(a='線のすぐ下', b='直近の押し安値の下', c='三角の真ん中', d='最後の山谷(元の置き方)')
for k in 'abcd':
    w = R[k+'_w']
    print(f"\n[{NM[k]}] 損切りまでの幅 中央{w.median():.2f}%（作れない回{w.isna().sum()}）")
    for nm, s in [('全部', R), ('前半', R[R.d < mid]), ('後半', R[R.d >= mid]), ('業種と同じ向き', R[R.sec]), ('業種と逆', R[~R.sec]),
                  ('業種と同じ×前半', R[R.sec & (R.d < mid)]), ('業種と同じ×後半', R[R.sec & (R.d >= mid)])]:
        print('  ', eng.stat(s[k+'_rule'], nm+' 0.8%か25分'), '|', eng.stat(s[k+'_hold'], '前引け/大引けまで').split(': ')[1], f"| 損切りに掛かった{s[k+'_stopped'].mean():.0%}")
# 差の確かさ（同じ抜けで並べた差）
import numpy as np
for x, y in [('b','a'),('c','a'),('b','c'),('d','b')]:
    for col in ['_rule','_hold']:
        df = (R[x+col]-R[y+col]).dropna(); print(f"差 {NM[x]}−{NM[y]} {col}: {df.mean():+.3f}R t{df.mean()/df.std()*np.sqrt(len(df)):.1f}")
# てっちゃんのふるいに近い抜け（10時以降・頂点の近く(幅比<0.2)を除く・線の急さ上位1/4を除く・業種と同じ向き）
q = R.steep.quantile(0.75); F = R[(R.tm >= 600) & (R.wr >= 0.2) & (R.steep <= q) & R.sec]
print(f"\nふるい後（10時以降・頂点の近くと急な線を除く・業種と同じ向き）{len(F)}回")
for k in 'abcd':
    for nm, s2 in [('全部', F), ('前半', F[F.d < mid]), ('後半', F[F.d >= mid])]:
        print('  ', NM[k], eng.stat(s2[k+'_rule'], nm+' 0.8%か25分'), '|', eng.stat(s2[k+'_hold'], '').split(': ')[1])
# 東洋エンジ12/25
print('\n東洋エンジ 12/25:', R[(R.code=='6330') & (R.d=='20261225')].to_string())
