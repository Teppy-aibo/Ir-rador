import numpy as np, pandas as pd, run2, big5
df=big5.df; rows=[]
codes=['6857','8035','6920','6146','4062','285A','5801','5803']
days=sorted(df.d.unique())[1:]
def tmin(t): return int(t[:2])*60+int(t[3:])
for c in codes:
    for d in days:
        g=df[(df.code==c)&(df.d==d)].reset_index(drop=True)
        if len(g)<100: continue
        for e in run2.run(c,d):
            # 5分足の確定時刻(終わり)で入る → 1分足でその時刻の終値
            t0=tmin(e['入り']); side=e['向き']; px=e['入り値']; stop=e['損切り']
            after=g[g.t.map(tmin)>t0]
            def outcome(mins):
                seg=after[after.t.map(tmin)<=t0+mins] if mins else after
                if tmin(e['入り'])<=690 and mins: seg=seg[(seg.t<'11:31')|(seg.t.map(tmin)<=t0+mins+60)]
                for _,r in seg.iterrows():
                    if side>0 and r.l<=stop: return (stop-px)/px*100,'損切り'
                    if side<0 and r.h>=stop: return (px-stop)/px*100,'損切り'
                if len(seg)==0: return 0,'-'
                return side*(seg.c.iloc[-1]-px)/px*100,'時間'
            r30,k30=outcome(30); rc,kc=outcome(None)
            rows.append(dict(code=c,d=d,入り=e['入り'],向き=side,入り値=px,損切り=stop,損切り幅=abs(px-stop)/px*100,r30=r30,k30=k30,引け=rc,
                上の辺=e['上の辺'],下の辺=e['下の辺']))
R=pd.DataFrame(rows); R.to_csv('/tmp/tri/bt5m.csv',index=False)
print(len(R),'回',R.d.nunique(),'日')
for name,s in [('全部',R),('前場入り',R[R.入り<'12:00']),('後場入り',R[R.入り>='12:00']),('前半の日',R[R.d<=sorted(R.d.unique())[len(R.d.unique())//2]]),('後半の日',R[R.d>sorted(R.d.unique())[len(R.d.unique())//2]]),('買い',R[R.向き>0]),('売り',R[R.向き<0])]:
    print(f"{name}: {len(s)}回 30分 平均{s.r30.mean():+.2f}% 勝率{(s.r30>0).mean():.0%} t={s.r30.mean()/s.r30.std()*np.sqrt(len(s)):.2f} / 引けまで 平均{s.引け.mean():+.2f}% / 損切り幅中央{s.損切り幅.median():.2f}%")
