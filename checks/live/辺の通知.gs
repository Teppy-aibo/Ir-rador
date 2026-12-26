/**
 * 辺の通知（試作 12/26）: 場中に10分おき、業種の代表34銘柄の5分足に三角の辺を引き、
 * 「新しく抜けた銘柄」と「新しく★三角（上の辺と下の辺の両方）ができた銘柄」をDiscordへ送る。スマホはDiscordのアプリで通知を受ける。
 * 出来高が細った三角には「🔇出来高細り」の印をつける（直近3本の出来高が、前の日の同じ時刻の3本の半分未満）。
 *
 * 引き方は repo checks/tri5m/tri2.py と checks/live/live.py と同じ（Pythonの結果と同じになることを12/25の1分足で確かめた）。
 * データは Yahoo の1分足（約15〜20分遅れ）。9:00〜9:04 は欠ける。
 *
 * 使い方:
 *  1. Apps Script の Ir-rador プロジェクトに「辺の通知」というスクリプトを足し、このファイルを全部貼る。
 *  2. プロジェクトの設定 → スクリプト プロパティに LIVE_EDGE_WEBHOOK_URL（Discordのウェブフックの URL）を足す。
 *     無ければ DISCORD_WEBHOOK_URL に送る。
 *  3. liveEdgeTest を選んで実行 → 今の状態を1回だけ送る（休みの日や場の外でも、直近の日の分で送る）。
 *  4. liveEdgeSetup を実行 → 10分おきのトリガーを登録（平日 9:20〜11:50・12:50〜15:50 だけ動く）。止める時は liveEdgeStop。
 * このファイルの名前はすべて liveEdge / LE_ で始め、他のファイルと重ならないようにしてある。
 */
const LE_STOCKS = [['7203','自動車','トヨタ'],['7267','自動車','ホンダ'],['7201','自動車','日産'],['9201','空運','JAL'],
  ['8306','銀行','三菱UFJ'],['8316','銀行','三井住友'],['8604','証券','野村'],['8058','商社','三菱商事'],
  ['8001','商社','伊藤忠'],['1605','資源','INPEX'],['5401','鉄鋼','日本製鉄'],['9101','海運','郵船'],
  ['6758','電機','ソニーG'],['6501','電機','日立'],['7011','防衛','三菱重工'],['7013','防衛','IHI'],
  ['8801','不動産','三井不'],['8802','不動産','三菱地所'],['9432','通信','NTT'],['9984','通信','SBG'],
  ['4502','医薬','武田'],['9983','小売','ファストリ'],['5803','電線','フジクラ'],['1306','指数','TOPIX連動'],
  ['6857','半導体','アドテスト'],['8035','半導体','東エレク'],['285A','半導体','キオクシア'],['4062','半導体','イビデン'],
  ['6330','レアアース','東洋エンジ'],['4082','レアアース','第一稀元素'],['2768','レアアース','双日'],['6269','レアアース','三井海洋'],
  ['5713','レアアース','住友鉱'],['5711','レアアース','三菱マテ']];
const LE_P = { mult: 2.0, mins: 8, conv: 0.7, anch: 0.6, tolc: 0.3, tolw: 0.6, rev: 0.15, brk: 0.1, maxspan: 80 };

// ---------- 引き方（tri2.py / det.py / live.py と同じ） ----------
function liveEdgePivots_(h, l, thr) {
  const piv = []; let mode = 0, hi = 0, lo = 0;
  const am = (a, s, e) => { let b = s; for (let i = s; i <= e; i++) if (a[i] > a[b]) b = i; return b; };
  const an = (a, s, e) => { let b = s; for (let i = s; i <= e; i++) if (a[i] < a[b]) b = i; return b; };
  for (let j = 1; j < h.length; j++) {
    if (mode === 0) {
      if (h[j] > h[hi]) hi = j;
      if (l[j] < l[lo]) lo = j;
      if (lo < j && h[j] - l[lo] >= thr && lo <= hi) { piv.push(['L', lo, l[lo], j]); mode = 1; hi = am(h, lo, j); }
      else if (hi < j && h[hi] - l[j] >= thr) { piv.push(['H', hi, h[hi], j]); mode = -1; lo = an(l, hi, j); }
    } else if (mode === 1) {
      if (h[j] > h[hi]) hi = j;
      else if (h[hi] - l[j] >= thr) { piv.push(['H', hi, h[hi], j]); mode = -1; lo = an(l, hi, j); }
    } else {
      if (l[j] < l[lo]) lo = j;
      else if (h[j] - l[lo] >= thr) { piv.push(['L', lo, l[lo], j]); mode = 1; hi = am(h, lo, j); }
    }
  }
  return piv;
}
function liveEdgeIdx_(piv, typ, k, floor, X, isMax) {
  const s = new Set(piv.filter(q => q[0] === typ && q[3] <= k && q[1] >= floor).map(q => q[1]));
  let b = floor; for (let i = floor; i <= k; i++) if (isMax ? X[i] > X[b] : X[i] < X[b]) b = i;
  s.add(b); return [...s].sort((a, c) => a - c);
}
/** 線を1本探す。sign=1 上の辺（高値）、-1 下の辺（安値）。maxspan=false なら長さの上限なし（live.py の edge と同じ） */
function liveEdgeBest_(idx, X, sign, k, thr, H, L, C, useMax) {
  const P = LE_P;
  for (const a of idx) {
    if (useMax && k - a > P.maxspan) continue;
    for (let q = idx.length - 1; q >= 0; q--) {
      const b = idx[q];
      if (b - a < 3 || b > k) continue;
      const s = (X[b] - X[a]) / (b - a), f = x => X[a] + s * (x - a);
      if (sign * s > P.rev * thr * 0.1) continue;
      let bad = false;
      for (let x = a; x <= k && !bad; x++) {
        if (sign < 0) bad = C[x] < f(x) - P.tolc * thr || L[x] < f(x) - P.tolw * thr;
        else bad = C[x] > f(x) + P.tolc * thr || H[x] > f(x) + P.tolw * thr;
      }
      if (!bad) return { a, b, f, s };
    }
  }
  return null;
}
/** その日の三角の抜け（tri2.scan と同じ） */
function liveEdgeScan_(H, L, C, thr) {
  const P = LE_P, n = C.length, piv = liveEdgePivots_(H, L, thr), ev = [];
  let floor = 0, k = 0;
  while (k < n - 1) {
    const hs = liveEdgeIdx_(piv, 'H', k, floor, H, true), ls = liveEdgeIdx_(piv, 'L', k, floor, L, false);
    const u = liveEdgeBest_(hs, H, 1, k, thr, H, L, C, true), l = liveEdgeBest_(ls, L, -1, k, thr, H, L, C, true);
    let ok = false;
    if (u && l) {
      const st = Math.min(u.a, l.a), mx = Math.max(u.a, l.a);
      if (k - st >= P.mins && mx - st <= P.anch * (k - st) && u.b > mx && l.b > mx) {
        const w0 = u.f(st) - l.f(st), wk = u.f(k) - l.f(k);
        if (w0 > 0 && wk > 0 && wk < P.conv * w0) ok = true;
      }
    }
    if (ok) {
      const mb = thr * P.brk, j = k + 1;
      const side = C[j] > u.f(j) + mb ? 1 : C[j] < l.f(j) - mb ? -1 : 0;
      if (side) { ev.push({ j, side, px: C[j], u, l, st: Math.min(u.a, l.a) }); floor = j; k = j + 1; continue; }
    }
    k++;
  }
  return ev;
}
/** 1分足（同じ日の配列）→ 5分足（アプリと同じく終わりの時刻、9:01-9:05 → 9:05）。できかけの最後の足は外す */
function liveEdgeBars5_(m) {
  const map = new Map();
  m.forEach(r => {
    const mm = Number(r.t.slice(0, 2)) * 60 + Number(r.t.slice(3)), b = Math.floor((mm - 1) / 5) * 5 + 5;
    let x = map.get(b);
    if (!x) { x = { b, o: r.o, h: r.h, l: r.l, c: r.c, v: 0, n: 0 }; map.set(b, x); }
    x.h = Math.max(x.h, r.h); x.l = Math.min(x.l, r.l); x.c = r.c; x.v += r.v; x.n++;
  });
  const a = [...map.values()].sort((p, q) => p.b - q.b);
  a.forEach(x => { x.t = ('0' + Math.floor(x.b / 60)).slice(-2) + ':' + ('0' + x.b % 60).slice(-2); });
  if (a.length > 1 && a[a.length - 1].n < 5 && !['11:30', '15:30'].includes(a[a.length - 1].t)) a.pop();
  return a;
}
const liveEdgeMedian_ = v => { const s = [...v].sort((a, b) => a - b), n = s.length; return n ? (n % 2 ? s[(n - 1) / 2] : (s[n / 2 - 1] + s[n / 2]) / 2) : NaN; };
/** 1銘柄の今の状態: 抜け(済み)・上の辺・下の辺・★三角・出来高細り */
function liveEdgeAnalyze_(todayM1, prevM1) {
  const a = liveEdgeBars5_(todayM1), pv = liveEdgeBars5_(prevM1);
  if (a.length < 2 || !pv.length) return null;
  const thr = liveEdgeMedian_(pv.map(x => x.h - x.l)) * LE_P.mult;
  const T = a.map(x => x.t), H = a.map(x => x.h), L = a.map(x => x.l), C = a.map(x => x.c), V = a.map(x => x.v), n = C.length, k = n - 1;
  const ev = n >= 10 ? liveEdgeScan_(H, L, C, thr) : [];
  const breaks = ev.map(e => ({ t: T[e.j], side: e.side, px: e.px }));
  const floor = ev.length ? ev[ev.length - 1].j : 0;
  const piv = liveEdgePivots_(H, L, thr);
  let u = null, l = null;
  if (k - floor >= 4) {
    u = liveEdgeBest_(liveEdgeIdx_(piv, 'H', k, floor, H, true), H, 1, k, thr, H, L, C, false);
    l = liveEdgeBest_(liveEdgeIdx_(piv, 'L', k, floor, L, false), L, -1, k, thr, H, L, C, false);
  }
  let thin = false;
  if (u && l) {
    // 朝は出来高が多く昼に向けて減るのが普通なので、前の日の同じ時刻の3本と比べる
    const pvV = {}; pv.forEach(x => { pvV[x.t] = x.v; });
    const idx = [k - 2, k - 1, k].filter(i => i >= 0 && pvV[T[i]] != null);
    const now3 = idx.reduce((p, i) => p + V[i], 0), prev3 = idx.reduce((p, i) => p + pvV[T[i]], 0);
    thin = idx.length === 3 && prev3 > 0 && now3 < 0.5 * prev3;
  }
  return { last: T[k], lastC: C[k], breaks, up: u && { from: T[u.a], to: T[u.b], now: u.f(k) }, lo: l && { from: T[l.a], to: T[l.b], now: l.f(k) },
           tri: !!(u && l), thin };
}

// ---------- データ（Yahoo 1分足） ----------
function liveEdgeFetch_() {
  const reqs = LE_STOCKS.map(s => ({ url: `https://query1.finance.yahoo.com/v8/finance/chart/${s[0]}.T?interval=1m&range=5d`,
    headers: { 'User-Agent': 'Mozilla/5.0' }, muteHttpExceptions: true }));
  const res = UrlFetchApp.fetchAll(reqs), out = {};
  res.forEach((r, i) => {
    try {
      const x = JSON.parse(r.getContentText()).chart.result[0], q = x.indicators.quote[0], byDay = {};
      (x.timestamp || []).forEach((ts, j) => {
        if (q.close[j] == null || q.open[j] == null) return;
        const d = new Date(ts * 1000), day = Utilities.formatDate(d, 'Asia/Tokyo', 'yyyyMMdd'), t = Utilities.formatDate(d, 'Asia/Tokyo', 'HH:mm');
        if (t < '09:00' || t > '15:30') return;
        (byDay[day] = byDay[day] || []).push({ t, o: q.open[j], h: q.high[j], l: q.low[j], c: q.close[j], v: q.volume[j] || 0 });
      });
      out[LE_STOCKS[i][0]] = byDay;
    } catch (e) { Logger.log(`${LE_STOCKS[i][0]}: 取れませんでした ${e}`); }
  });
  return out;
}

// ---------- 知らせる ----------
function liveEdgeMessage_(state, now, force) {
  const data = liveEdgeFetch_();
  const days = [...new Set(Object.values(data).flatMap(b => Object.keys(b)))].sort();
  const today = Utilities.formatDate(now, 'Asia/Tokyo', 'yyyyMMdd');
  const day = force ? days[days.length - 1] : today;
  if (!days.includes(day)) return null;                                  // 今日の足が無い＝休みの日
  if (state.day !== day) { state.day = day; state.brk = {}; state.tri = {}; }
  const newBrk = [], tris = [], name = {};
  LE_STOCKS.forEach(s => { name[s[0]] = `${s[2]}［${s[1]}］`; });
  let last = '';
  LE_STOCKS.forEach(([code]) => {
    const b = data[code]; if (!b || !b[day]) return;
    const prevDay = Object.keys(b).filter(d => d < day).sort().pop(); if (!prevDay) return;
    const r = liveEdgeAnalyze_(b[day], b[prevDay]); if (!r) return;
    if (r.last > last) last = r.last;
    const seen = new Set(state.brk[code] || []);
    r.breaks.forEach(x => { if (!seen.has(x.t)) newBrk.push(`${name[code]} ${x.t} ${x.side > 0 ? '上抜け' : '下抜け'} ${x.px}`); });
    state.brk[code] = r.breaks.map(x => x.t);
    if (r.tri) {
      const isNew = !state.tri[code];
      tris.push(`${isNew ? '🆕' : ''}${name[code]} ${Math.round(r.lastC).toLocaleString()}: 上の辺 いま${Math.round(r.up.now).toLocaleString()} / 下の辺 いま${Math.round(r.lo.now).toLocaleString()}${r.thin ? '　🔇出来高細り' : ''}`);
    }
    state.tri[code] = r.tri;
  });
  const hasNew = newBrk.length || tris.some(x => x.startsWith('🆕'));
  if (!hasNew && !force) return null;
  const lag = Math.round((now.getTime() - new Date(`${day.slice(0, 4)}-${day.slice(4, 6)}-${day.slice(6)}T${last}:00+09:00`).getTime()) / 60000);
  const lines = [`**${last} の足まで（今から約${lag}分前）**`];
  lines.push(newBrk.length ? '新しい抜け:\n' + newBrk.join('\n') : '新しい抜け: なし');
  lines.push(tris.length ? '★三角（🆕=今回できた・🔇=出来高が細った＝狙い目にしない）:\n' + tris.join('\n') : '★三角: なし');
  return lines.join('\n').slice(0, 1990);
}
function liveEdgeSend_(text) {
  const P = PropertiesService.getScriptProperties();
  const url = P.getProperty('LIVE_EDGE_WEBHOOK_URL') || P.getProperty('DISCORD_WEBHOOK_URL');
  if (!url) throw new Error('スクリプト プロパティに LIVE_EDGE_WEBHOOK_URL を入れてください');
  for (let i = 0; i < 3; i++) {
    const r = UrlFetchApp.fetch(url, { method: 'post', contentType: 'application/json', payload: JSON.stringify({ content: text }), muteHttpExceptions: true });
    if (r.getResponseCode() < 300) return true;
    Utilities.sleep(2000);
  }
  return false;
}
function liveEdgeRun_(force) {
  const now = new Date(), hm = Utilities.formatDate(now, 'Asia/Tokyo', 'HH:mm'), wd = Number(Utilities.formatDate(now, 'Asia/Tokyo', 'u'));
  if (!force && (wd > 5 || !((hm >= '09:20' && hm <= '11:50') || (hm >= '12:50' && hm <= '15:50')))) return;
  const P = PropertiesService.getScriptProperties();
  const state = JSON.parse(P.getProperty('LE_STATE') || '{}');
  const text = liveEdgeMessage_(state, now, force);
  if (!force) P.setProperty('LE_STATE', JSON.stringify(state));
  if (text) { liveEdgeSend_(text); Logger.log(text); } else Logger.log('新しい物なし（または休みの日）');
}
function liveEdgeRun() { liveEdgeRun_(false); }
function liveEdgeTest() { liveEdgeRun_(true); }
function liveEdgeSetup() {
  liveEdgeStop();
  ScriptApp.newTrigger('liveEdgeRun').timeBased().everyMinutes(10).create();
  Logger.log('10分おきのトリガーを登録しました（平日 9:20〜11:50・12:50〜15:50 だけ動きます）');
}
function liveEdgeStop() {
  ScriptApp.getProjectTriggers().filter(t => t.getHandlerFunction() === 'liveEdgeRun').forEach(t => ScriptApp.deleteTrigger(t));
}
