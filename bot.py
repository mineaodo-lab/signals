import os, json, requests
from datetime import datetime, timezone

TOKEN = os.environ["TOKEN"]
CHAT_ID = os.environ["CHAT_ID"]
BALANCE, RISK_PCT = 999, 1.0
PERIODS = [5, 8, 13, 21, 50, 100, 200]
# naam: (yahoo, market, mode, lot, decimals)
PAIRS = {
    "EURUSD": ("EURUSD=X", "fx", "usd", 100000, 5),
    "GBPUSD": ("GBPUSD=X", "fx", "usd", 100000, 5),
    "AUDUSD": ("AUDUSD=X", "fx", "usd", 100000, 5),
    "USDJPY": ("USDJPY=X", "fx", "base", 100000, 3),
    "USDCAD": ("USDCAD=X", "fx", "base", 100000, 5),
    "USDCHF": ("USDCHF=X", "fx", "base", 100000, 5),
    "GOLD": ("GC=F", "fx", "usd", 100, 2),
    "BTCUSD": ("BTC-USD", "24x7", "usd", 1, 2),
    "NIFTY 50": ("^NSEI", "nse", "usd", 1, 2),
}

def fetch(sym, iv, rng):
    u = f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}?interval={iv}&range={rng}"
    r = requests.get(u, headers={"User-Agent": "Mozilla/5.0"}, timeout=20).json()
    q = r["chart"]["result"][0]["indicators"]["quote"][0]
    d = [(a, b, c) for a, b, c in zip(q["high"], q["low"], q["close"]) if a and b and c]
    return [x[0] for x in d], [x[1] for x in d], [x[2] for x in d]

def ema(data, p):
    k = 2 / (p + 1)
    e = data[0]
    for c in data[1:]:
        e = c * k + e * (1 - k)
    return e

def rsi(c, n=14):
    g = l = 0
    for i in range(-n, 0):
        d = c[i] - c[i - 1]
        g += max(d, 0)
        l += max(-d, 0)
    return 100 if l == 0 else 100 - 100 / (1 + g / l)

def atr(h, l, c, n=14):
    return sum(max(h[i] - l[i], abs(h[i] - c[i - 1]), abs(l[i] - c[i - 1])) for i in range(-n, 0)) / n

def adx(h, l, c, n=14):
    tr, pdm, mdm = [], [], []
    for i in range(1, len(c)):
        up, dn = h[i] - h[i - 1], l[i - 1] - l[i]
        pdm.append(up if up > dn and up > 0 else 0)
        mdm.append(dn if dn > up and dn > 0 else 0)
        tr.append(max(h[i] - l[i], abs(h[i] - c[i - 1]), abs(l[i] - c[i - 1])))
    def sm(x):
        s = sum(x[:n])
        out = [s]
        for v in x[n:]:
            s = s - s / n + v
            out.append(s)
        return out
    t, p, m = sm(tr), sm(pdm), sm(mdm)
    dx = []
    for a, b, d in zip(t, p, m):
        pi = 100 * b / a if a else 0
        mi = 100 * d / a if a else 0
        dx.append(100 * abs(pi - mi) / (pi + mi) if pi + mi else 0)
    v = sum(dx[:n]) / n
    for z in dx[n:]:
        v = (v * (n - 1) + z) / n
    return v

def trend(c):
    g = (ema(c, 21) - ema(c, 50)) / ema(c, 50) * 100
    return "UP" if g > 0.03 else "DOWN" if g < -0.03 else "FLAT"

def is_open(m):
    if m == "24x7":
        return True
    n = datetime.now(timezone.utc)
    wd, hm = n.weekday(), n.hour + n.minute / 60
    if m == "fx":
        return not (wd == 5 or (wd == 4 and hm >= 22) or (wd == 6 and hm < 22))
    return wd < 5 and 3.75 <= hm < 10

def session():
    h = datetime.now(timezone.utc).hour
    if 12 <= h < 16: return "London+NewYork (best)"
    if 7 <= h < 12: return "London"
    if 16 <= h < 21: return "New York"
    return "Asia (quiet)"

def trend_text(e, t1h, t1d, ax):
    up = (e[21] > e[50]) + (e[50] > e[200]) + (t1h == "UP") + (t1d == "UP")
    dn = (e[21] < e[50]) + (e[50] < e[200]) + (t1h == "DOWN") + (t1d == "DOWN")
    if ax < 20: return "SIDEWAYS ↔️ (range)"
    s = "STRONG " if ax >= 30 else ""
    if up >= 3: return s + "UP ⬆️"
    if dn >= 3: return s + "DOWN ⬇️"
    return "MIXED (saaf nahi)"

def analyse(name):
    sym, mkt, mode, lot, dec = PAIRS[name]
    h, l, c = fetch(sym, "15m", "30d")
    t1h = trend(fetch(sym, "1h", "60d")[2])
    t1d = trend(fetch(sym, "1d", "1y")[2])
    p = c[-1]
    e = {k: ema(c, k) for k in PERIODS}
    r, a = rsi(c), atr(h, l, c)
    macd = ema(c, 12) - ema(c, 26)
    ax = adx(h, l, c)
    w = c[-20:]
    mid = sum(w) / 20
    sd = (sum((v - mid) ** 2 for v in w) / 20) ** 0.5
    lo, up = mid - 2 * sd, mid + 2 * sd
    pb = (p - lo) / (up - lo) if up > lo else 0.5
    ll, hh = min(l[-14:]), max(h[-14:])
    stoch = (p - ll) / (hh - ll) * 100 if hh > ll else 50
    if e[5] > e[21] and p > e[50]: d, side = 1, "BUY"
    elif e[5] < e[21] and p < e[50]: d, side = -1, "SELL"
    else: d, side = 0, "WAIT"
    want = "UP" if d == 1 else "DOWN"
    score = 0
    if d:
        score = sum([(e[5] - e[21]) * d > 0, (p - e[50]) * d > 0, (e[50] - e[200]) * d > 0,
                     (r - 50) * d > 0, macd * d > 0, t1h == want, t1d == want, ax >= 20,
                     (pb < 0.9 if d == 1 else pb > 0.1),
                     (stoch < 80 if d == 1 else stoch > 20)])
    sl_d = a * 1.5
    risk = BALANCE * RISK_PCT / 100
    units = risk / sl_d if mode == "usd" else risk * p / sl_d
    return dict(name=name, side=side, d=d, p=p, e=e, r=r, a=a, dec=dec, score=score, t1h=t1h,
                t1d=t1d, sl_d=sl_d, risk=risk, lots=units / lot, open=is_open(mkt), adx=ax,
                stoch=stoch, pb=pb, sup=min(l[-50:]), resi=max(h[-50:]), macd=macd,
                trend=trend_text(e, t1h, t1d, ax))

def ticket(x, corr):
    d, p, s, dec = x["d"], x["p"], x["sl_d"], x["dec"]
    fm = lambda v: f"{v:,.{dec}f}"
    sl, tp1, tp2 = p - d * s, p + d * s * 2, p + d * s * 3
    sc = x["score"]
    grade = "A" if sc >= 8 else "B" if sc == 7 else "C" if sc == 6 else "D"
    ic = "🟢 BUY (LONG)" if d == 1 else "🔴 SELL (SHORT)"
    t = f"🎫 PRO SIGNAL\n{ic} - {x['name']}\n15m · {datetime.now(timezone.utc):%H:%M} UTC\n"
    t += "🕒 MARKET : " + ("OPEN ✅" if x["open"] else "CLOSED ❌") + "\n══════════\n"
    t += f"💰 ENTRY : {fm(p)}\n🛑 SL : {fm(sl)}\n🎯 TP1 : {fm(tp1)} (2R)\n🎯 TP2 : {fm(tp2)} (3R)\n══════════\n"
    t += f"📦 SIZE : {x['lots']:.2f} lot\n💵 RISK : ${x['risk']:.2f}\n🏆 REWARD : ${x['risk']*2:.2f} (1:2)\n══════════\n"
    t += f"🧭 TREND : {x['trend']}\n   1h : {x['t1h']} | 1d : {x['t1d']}\n   ADX : {x['adx']:.0f} (20 se upar = trend)\n══════════\n"
    t += f"📊 QUALITY\n   Grade : {grade} | Confluence : {sc}/10\n   Andaza : {40 + sc * 3}% (rough, pakka nahi)\n"
    t += f"   RSI : {x['r']:.0f} | Stoch : {x['stoch']:.0f} | MACD : {'+' if x['macd'] > 0 else '-'}\n"
    t += f"   Bollinger %B : {x['pb']:.2f} | ATR : {x['a']:.{dec}f}\n"
    t += f"   Support : {fm(x['sup'])} | Resistance : {fm(x['resi'])}\n   Session : {session()}\n══════════\n"
    if x["t1h"] not in ("FLAT", "UP" if d == 1 else "DOWN"):
        t += "⚠️ 1h trend khilaf hai, careful\n"
    if sc <= 6:
        t += "⚠️ Confluence kamzor hai\n"
    if corr:
        t += f"⚠️ Correlated: {', '.join(corr)} bhi {x['side']}\n"
    t += f"──────────\n🔁 SL LAGE → REVERSE {'SELL' if d == 1 else 'BUY'}\n"
    t += f"   Entry {fm(sl)} | SL {fm(p)}\n   TP1 {fm(sl - d * s * 2)} | TP2 {fm(sl - d * s * 3)}\n──────────\n📉 EMA LEVELS\n"
    for k in PERIODS:
        t += f"   EMA {k:<3}: {fm(x['e'][k])} {'⬆️' if p > x['e'][k] else '⬇️'}\n"
    return t

def report(res):
    t = "📅 DAILY TREND REPORT\n══════════\n"
    for n, x in res.items():
        t += f"{n} : {x['trend']}\n   price {x['p']:,.{x['dec']}f} | 1h {x['t1h']} | 1d {x['t1d']} | ADX {x['adx']:.0f}\n"
    return t

def send(text):
    r = requests.post(f"https://api.telegram.org/bot{TOKEN}/sendMessage",
                      data={"chat_id": CHAT_ID, "text": text}, timeout=20)
        print("Telegram:", r.status_code, r.text)
    return r.status_code == 200

def main():
    try:
        st = json.load(open("state.json"))
    except Exception:
        st = {}
    res = {}
    for n in PAIRS:
        try:
            res[n] = analyse(n)
        except Exception as ex:
            print(n, "Error:", ex)
    now = datetime.now(timezone.utc)
    today = str(now.date())
    if res and now.hour >= 6 and st.get("daily") != today:
        if send(report(res)):
            st["daily"] = today
    for n, x in res.items():
        if x["side"] != st.get(n):
            if x["side"] == "WAIT":
                st[n] = "WAIT"
                continue
            corr = [m for m, y in res.items() if m != n and y["side"] == x["side"]]
            if send(ticket(x, corr)):
                st[n] = x["side"]
    json.dump(st, open("state.json", "w"))

main()
