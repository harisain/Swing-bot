import os, time, threading, requests
from flask import Flask

TOKEN = os.environ["TELEGRAM_TOKEN"]
CHAT_ID = os.environ["CHAT_ID"]
NTFY_TOPIC = os.environ.get("NTFY_TOPIC", "")
BASE = "https://api.bybit.com"

PAIRS = [
    {"symbol": "BTCUSDT", "naam": "BTC", "paas": 80, "door": 150},
    {"symbol": "XAUUSDT", "naam": "GOLD", "paas": 3, "door": 6},
]

app = Flask(__name__)

@app.route("/")
def home():
    return "Bot chal raha hai"

def ntfy(msg):
    if not NTFY_TOPIC:
        print("ntfy topic khaali hai")
        return
    try:
        r = requests.post(f"https://ntfy.envs.net/{NTFY_TOPIC}",
                          data=msg.encode("utf-8"),
                          headers={"Title": "Swing Alert", "Priority": "high"},
                          timeout=10)
        print("ntfy jawab", r.status_code, r.text[:200])
    except Exception as e:
        print("ntfy error", e)

def telegram(msg):
    ntfy(msg)
    try:
        requests.get(f"https://api.telegram.org/bot{TOKEN}/sendMessage",
                     params={"chat_id": CHAT_ID, "text": msg}, timeout=10)
    except Exception as e:
        print("Telegram error", e)

def live_price(symbol):
    r = requests.get(f"{BASE}/v5/market/tickers",
                     params={"category": "linear", "symbol": symbol},
                     timeout=5)
    data = r.json()
    return float(data["result"]["list"][0]["lastPrice"])

def candles(symbol):
    r = requests.get(f"{BASE}/v5/market/kline",
                     params={"category": "linear", "symbol": symbol,
                             "interval": "5", "limit": 300},
                     timeout=10)
    data = r.json()
    rows = data["result"]["list"][::-1]
    cs = [{"t": int(c[0]), "o": float(c[1]), "h": float(c[2]),
           "l": float(c[3]), "c": float(c[4])} for c in rows]
    return cs[:-1]

def supertrend_zone(cs, period=10, mult=3):
    atr = [None] * len(cs)
    trs = []
    for i in range(1, len(cs)):
        tr = max(cs[i]["h"] - cs[i]["l"],
                 abs(cs[i]["h"] - cs[i-1]["c"]),
                 abs(cs[i]["l"] - cs[i-1]["c"]))
        trs.append(tr)
        if i == period:
            atr[i] = sum(trs[-period:]) / period
        elif i > period:
            atr[i] = (atr[i-1] * (period - 1) + tr) / period

    zones = [None] * len(cs)
    upper = lower = None
    zone = "GREEN"
    for i in range(len(cs)):
        if atr[i] is None:
            continue
        mid = (cs[i]["h"] + cs[i]["l"]) / 2
        bu, bl = mid + mult * atr[i], mid - mult * atr[i]
        if upper is None:
            upper, lower = bu, bl
        else:
            upper = bu if (bu < upper or cs[i-1]["c"] > upper) else upper
            lower = bl if (bl > lower or cs[i-1]["c"] < lower) else lower
        if cs[i]["c"] > upper:
            zone = "GREEN"
        elif cs[i]["c"] < lower:
            zone = "RED"
        zones[i] = zone
    return zones

def swing_at(cs, i):
    a, b = cs[i], cs[i+1]
    low_bana = b["c"] > a["h"] and b["l"] >= a["l"]
    high_bana = b["c"] < a["l"] and b["h"] <= a["h"]
    return low_bana, high_bana

def price_loop(cfg, info):
    while True:
        try:
            if info["level"] is not None:
                price = live_price(cfg["symbol"])
                zone = info["zone"]
                level = info["level"]
                doori = (level - price) if zone == "GREEN" else (price - level)

                if doori > cfg["door"]:
                    info["door_gaya"] = True
                    info["paas_bataya"] = False

                naam = "Swing High" if zone == "GREEN" else "Swing Low"

                if info["door_gaya"] and not info["paas_bataya"] and 0 < doori <= cfg["paas"]:
                    info["paas_bataya"] = True
                    telegram(f"{cfg['naam']} {zone} ZONE\n{naam} ke paas aa gaya\nLevel: {level}\nAbhi price: {price}\n{cfg['naam']} 5m")

                if not info["touch_bataya"] and doori <= 0:
                    info["touch_bataya"] = True
                    info["paas_bataya"] = True
                    telegram(f"{cfg['naam']} {zone} ZONE\n{naam} touch/cross kar liya\nLevel: {level}\nAbhi price: {price}\n{cfg['naam']} 5m")
        except Exception as e:
            print(cfg["naam"], "price error", e)
        time.sleep(1)

def bot_loop(cfg, info):
    last_candle_time = None
    extreme = None
    last_zone = None
    pehli_baar = True

    while True:
        try:
            cs = candles(cfg["symbol"])
            zones = supertrend_zone(cs)
            i = len(cs) - 2
            zone = zones[i + 1]

            if zone != last_zone:
                extreme = None
                last_zone = zone
                info.update({"zone": None, "level": None, "door_gaya": False,
                             "paas_bataya": False, "touch_bataya": False})
                if not pehli_baar:
                    telegram(f"{cfg['naam']} Zone change: ab {zone} zone hai\n{cfg['naam']} 5m")

            if cs[-1]["t"] != last_candle_time:
                last_candle_time = cs[-1]["t"]
                low_bana, high_bana = swing_at(cs, i)

                if zone == "RED" and low_bana:
                    price = cs[i]["l"]
                    if extreme is None or price < extreme:
                        if not pehli_baar:
                            telegram(f"{cfg['naam']} RED ZONE\nNaya Swing Low: {price}\n{cfg['naam']} 5m")
                        extreme = price
                        info.update({"zone": "RED", "level": price, "door_gaya": False,
                                     "paas_bataya": False, "touch_bataya": False})

                if zone == "GREEN" and high_bana:
                    price = cs[i]["h"]
                    if extreme is None or price > extreme:
                        if not pehli_baar:
                            telegram(f"{cfg['naam']} GREEN ZONE\nNaya Swing High: {price}\n{cfg['naam']} 5m")
                        extreme = price
                        info.update({"zone": "GREEN", "level": price, "door_gaya": False,
                                     "paas_bataya": False, "touch_bataya": False})

                pehli_baar = False
        except Exception as e:
            print(cfg["naam"], "error", e)
        time.sleep(20)

def shuruaat():
    lines = ["Bot chalu ho gaya (Bybit)"]
    for cfg in PAIRS:
        try:
            lines.append(f"{cfg['naam']}: {live_price(cfg['symbol'])}")
        except Exception as e:
            lines.append(f"{cfg['naam']}: price nahi mila")
            print(cfg["naam"], "shuruaat error", e)
    telegram("\n".join(lines))

shuruaat()

for cfg in PAIRS:
    info = {"zone": None, "level": None, "door_gaya": False,
            "paas_bataya": False, "touch_bataya": False}
    threading.Thread(target=bot_loop, args=(cfg, info), daemon=True).start()
    threading.Thread(target=price_loop, args=(cfg, info), daemon=True).start()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 10000)))
