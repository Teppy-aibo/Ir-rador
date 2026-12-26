# 週末の検証(12/26)の共通部分: 5分足の三角(tri2と同じ引き方)を60日×34銘柄で拾い、1分足(あれば)で出口を決める
# データ: d5m.csv(Yahoo 5分足、足の始まりの時刻) と m1.csv(1分足)。手数料は0(国内株)。
import sys, os, numpy as np, pandas as pd
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'tri5m'))
import tri2
from det import pivots

W = os.environ.get('WK', '/tmp/wk')
SECT = {'7203':'自動車','7267':'自動車','7201':'自動車','9201':'空運','8306':'銀行','8316':'銀行','8604':'証券',
 '8058':'商社','8001':'商社','1605':'資源','5401':'鉄鋼','9101':'海運','6758':'電機','6501':'電機','7011':'防衛',
 '7013':'防衛','8801':'不動産','8802':'不動産','9432':'通信','9984':'通信','4502':'医薬','9983':'小売','5803':'電線',
 '1306':'指数','6857':'半導体','8035':'半導体','285A':'半導体','4062':'半導体','6330':'レアアース','4082':'レアアース',
 '2768':'レアアース','6269':'レアアース','5713':'レアアース','5711':'レアアース'}

def m2t(m): return f"{m//60:02d}:{m%60:02d}"
def t2m(t): return int(t[:2])*60+int(t[3:])

def load():
    b5 = pd.read_csv(f'{W}/d5m.csv', header=None, names=['code','d','t','o','h','l','c','v'], dtype={'code':str,'d':str})
    b5 = b5[~((b5.t=='09:00') & (b5.v==0))]          # 寄り前の気配の足は外す
    m1 = pd.read_csv(f'{W}/m1.csv', dtype={'code':str,'d':str})
    D5 = {k: g.reset_index(drop=True) for k, g in b5.groupby(['code','d'])}
    D1 = {k: g.reset_index(drop=True) for k, g in m1.groupby(['code','d'])}
    return D5, D1

def day_ctx(D5):
    """前日の終値・揺れ(thr)・業種の前日比(足ごと)"""
    ctx = {}; days = sorted({d for _, d in D5})
    for (c, d), g in D5.items():
        i = days.index(d)
        if i == 0 or (c, days[i-1]) not in D5: continue
        pv = D5[(c, days[i-1])]
        ctx[(c, d)] = dict(pc=pv.c.iloc[-1], thr=np.median((pv.h-pv.l).to_numpy())*tri2.P['mult'])
    return ctx, days

def chg_at(D5, ctx, code, d, tend):
    """足の終わりの時刻 tend までの前日比(%)"""
    g = D5.get((code, d)); cx = ctx.get((code, d))
    if g is None or cx is None: return np.nan
    s = g[g.t.map(t2m)+5 <= tend]
    return np.nan if s.empty else (s.c.iloc[-1]/cx['pc']-1)*100

def sector_dir(D5, ctx, code, d, tend):
    mem = [c for c, s in SECT.items() if s == SECT[code]]
    v = [chg_at(D5, ctx, c, d, tend) for c in mem]; v = [x for x in v if x == x]
    return np.mean(v) if v else np.nan

def lines(e):
    a0,h0,a1,h1,b0,l0,b1,l1 = e['線']
    su = (h1-h0)/(a1-a0); sl = (l1-l0)/(b1-b0)
    return (lambda x: h0+su*(x-a0)), (lambda x: l0+sl*(x-b0))

def events(D5, ctx, P=None, excl_lunch=True):
    P = P or tri2.P; out = []
    for (c, d), g in D5.items():
        if c == '1306' or (c, d) not in ctx or len(g) < 30: continue
        thr = ctx[(c, d)]['thr']; T = list(g.t); H, L, C = g.h.to_numpy(), g.l.to_numpy(), g.c.to_numpy()
        for e in tri2.scan(T, H, L, C, thr, P, False):
            j = e['j']; tend = t2m(T[j])+5
            if excl_lunch and T[j] in ('12:30', '12:35'): continue      # 後場寄り直後は入らない
            up, lo = lines(e)
            e.update(code=c, d=d, tend=tend, thr=thr, up=up, lo=lo, H=H, L=L, C=C, O=g.o.to_numpy(), V=g.v.to_numpy(), T=T,
                     sec=sector_dir(D5, ctx, c, d, tend), mkt=chg_at(D5, ctx, '1306', d, tend), own=(C[j]/ctx[(c,d)]['pc']-1)*100)
            out.append(e)
    return out

def path(D5, D1, c, d, tstart, src='auto'):
    """tstart(分)以降の足: 1分足があれば1分足、無ければ5分足。(時刻の終わり, o,h,l,c) の配列"""
    g1 = D1.get((c, d))
    if src != '5' and g1 is not None and len(g1) > 200:
        m = g1.t.map(t2m).to_numpy(); s = g1[m >= tstart]
        return s.t.map(t2m).to_numpy()+1, s.o.to_numpy(), s.h.to_numpy(), s.l.to_numpy(), s.c.to_numpy(), 1
    g = D5[(c, d)]; m = g.t.map(t2m).to_numpy(); s = g[m >= tstart]
    return s.t.map(t2m).to_numpy()+5, s.o.to_numpy(), s.h.to_numpy(), s.l.to_numpy(), s.c.to_numpy(), 5

def sim(pth, side, px, stop, tgt=None, tmax=None, sess_end=True, t0=None):
    """出口。stop/tgt は値段。tmax は分。前場で入ったら前引け(11:30)で降りる(sess_end)。止めと目標が同じ足なら止めが先。"""
    te, O, H, L, C, bar = pth
    if len(C) == 0: return 0.0, 'none', t0
    am = t0 is not None and t0 <= 690
    for i in range(len(C)):
        if sess_end and am and te[i] > 690: return side*(C[i-1]-px) if i else 0.0, 'am_end', te[i-1] if i else t0
        if side > 0:
            if L[i] <= stop: return (min(O[i], stop)-px), 'stop', te[i]
            if tgt is not None and H[i] >= tgt: return (max(O[i], tgt)-px) if O[i] > tgt else (tgt-px), 'tgt', te[i]
        else:
            if H[i] >= stop: return (px-max(O[i], stop)), 'stop', te[i]
            if tgt is not None and L[i] <= tgt: return (px-min(O[i], tgt)) if O[i] < tgt else (px-tgt), 'tgt', te[i]
        if tmax is not None and t0 is not None:
            el = te[i]-t0 - (60 if t0 <= 690 < te[i] else 0)
            if el >= tmax: return side*(C[i]-px), 'time', te[i]
    return side*(C[-1]-px), 'eod', te[-1]

def stops(e):
    """損切りの置き場所: a=線のすぐ下 b=直近の押し安値の下(30分) c=三角の真ん中 d=最後の山谷(tri2の元の置き方)"""
    j = e['j']; s = e['向き']; thr = e['thr']; H, L = e['H'], e['L']; u, l = e['up'](j), e['lo'](j)
    tick = e['C'][j]*0.0005   # 呼び値の代わりに0.05%
    if s > 0:
        a = u - 0.1*thr; b = L[max(0, j-5):j+1].min() - tick; cc = (u+l)/2; dd = e['損切り']
    else:
        a = l + 0.1*thr; b = H[max(0, j-5):j+1].max() + tick; cc = (u+l)/2; dd = e['損切り']
    return dict(a=a, b=b, c=cc, d=dd)

def stat(x, nm=''):
    x = np.asarray([v for v in x if v == v]); n = len(x)
    if n == 0: return f"{nm}: 0回"
    t = x.mean()/x.std(ddof=1)*np.sqrt(n) if n > 1 and x.std() > 0 else 0
    return f"{nm}: {n}回 平均{x.mean():+.3f}R 勝率{(x>0).mean():.0%} t{t:.1f} 合計{x.sum():+.1f}R"
