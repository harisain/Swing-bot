import os, time, threading, requests
from flask import Flask

TOKEN = os.environ["TELEGRAM_TOKEN"]
CHAT_ID = os.environ["CHAT_ID"]
NTFY_TOPIC = os.environ.get("NTFY_TOPIC", "")
PAIR = "BTCUSDT"
TF = "5m"
PAAS = 80
DOOR = 150

app = Flask(__name__)

@app.route("/")
def home():
    return "Bot chal raha hai"

def ntfy(msg):
    if not NTFY_TOPIC:
        return
    try:
        requests.post(f"https://ntfy.sh/{NTFY_TOPIC}",
                      data=msg.encode("utf-8"),
                      headers={"Title": "BTC Swing Alert", "Priority": "high"},
                      timeout=10)
    except Exception as e:
        print("ntfy error", e)

def telegram(msg):
    ntfy(msg)
    try:
        requests.get(f"https://api.telegram.org/bot{TOKEN}/sendMessage",
                     params={"chat_id": CHAT_ID, "text": msg}, timeout=10)
    except Exception as e:
        print("Telegram error", e)

level_info = {"zone": None, "level": None, "door_gaya": False,
              "paas_bataya": False, "touch_bataya": False}

def level_set(zone, level):
    level_info.update({"zone": zone, "level": level, "door_gaya": False,
                       "paas_bataya": False, "touch_bataya": False})
    print("Naya level", zone, level)

def level_clear():
    level_info.update({"zone": None, "level": None, "door_gaya": False,
                       "paas_bataya": False, "touch_bataya": False})

def price_loop():
    while True:
        try:
            if level_info["level"] is not None:
                url = "https://data-api.binance.vision/api/v3/ticker/price"
                price = float(requests.get(url, params={"symbol": PAIR}, timeout=5).json()["price"])
                zone = level_info["zone"]
                level = level_info["level"]

                if zone == "GREEN":
                    doori = level - price
                else:
                    doori = price - level

                if doori > DOOR:
                    level_info["door_gaya"] = True

                if level_info["door_gaya"] and not level_info["paas_bataya"] and 0 < doori <= PAAS:
                    level_info["paas_bataya"] = True
                    naam = "Swing High" if zone == "GREEN" else "Swing Low"
                    telegram(f"{zone} ZONE\n{naam} ke paas aa gaya\nLevel: {level}\nAbhi price: {price}\nBTC 5m")

                if not level_info["touch_bataya"] and doori <= 0:
                    level_info["touch_bataya"] = True
                    level_info["paas_bataya"] = True
                    naam = "Swing High" if zone == "GREEN" else "Swing Low"
                    telegram(f"{zone} ZONE\n{naam} touch/cross kar liya\nLevel: {level}\nAbhi price: {price}\nBTC 5m")
        except Exception as e:
            print("Price error", e)
        time.sleep(1)

def candles():
    url = "https://data-api.binance.vision/api/v3/klines"
    data = requests.get(url, params={"symbol": PAIR, "interval": TF, "limit": 300}, timeout=10).json()
    return [{"t": c[0], "o": float(c[1]), "h": float(c[2]),
             "l": float(c[3]), "c": float(c[4])} for c in data[:-1]]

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

def bot_loop():
    telegram("Bot chalu ho gaya\nBTC 5m")
    last_candle_time = None
    extreme = None
    last_zone = None
    pehli_baar = True

    while True:
        try:
            cs = candles()
            zones = supertrend_zone(cs)
            i = len(cs) - 2
            zone = zones[i + 1]

            if zone != last_zone:
                extreme = None
                last_zone = zone
                level_clear()
                if not pehli_baar:
                    telegram(f"Zone change: ab {zone} zone hai\nBTC 5m")

            if cs[-1]["t"] != last_candle_time:
                last_candle_time = cs[-1]["t"]
                low_bana, high_bana = swing_at(cs, i)

                if zone == "RED" and low_bana:
                    price = cs[i]["l"]
                    if extreme is None or price < extreme:
                        if not pehli_baar:
                            telegram(f"RED ZONE\nNaya Swing Low: {price}\nBTC 5m")
                        extreme = price
                        level_set("RED", price)

                if zone == "GREEN" and high_bana:
                    price = cs[i]["h"]
                    if extreme is None or price > extreme:
                        if not pehli_baar:
                            telegram(f"GREEN ZONE\nNaya Swing High: {price}\nBTC 5m")
                        extreme = price
                        level_set("GREEN", price)

                pehli_baar = False
        except Exception as e:
            print("Error", e)
        time.sleep(20)

threading.Thread(target=bot_loop, daemon=True).start()
threading.Thread(target=price_loop, daemon=True).start()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 10000)))
