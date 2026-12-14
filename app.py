"""犯人在跳舞 — Flask 後端。啟動：python app.py，然後開啟 http://localhost:5000"""
import random
import string
import time
from functools import wraps
from threading import RLock

from flask import Flask, jsonify, request, send_from_directory

from game import Game, GameError

app = Flask(__name__, static_folder="static", static_url_path="/static")
ROOMS = {}
LOCK = RLock()
ROOM_TTL = 6 * 3600  # 房間閒置 6 小時後清除


def api(fn):
    """統一處理 JSON 輸入、鎖與錯誤訊息。"""
    @wraps(fn)
    def wrapper():
        data = request.get_json(silent=True) or {}
        with LOCK:
            try:
                return jsonify(fn(data))
            except GameError as e:
                return jsonify(error=str(e)), 400
    return wrapper


def get_room(data):
    room = ROOMS.get(str(data.get("code", "")).upper().strip())
    if not room:
        raise GameError("找不到這個房間。")
    room.last_active = time.time()
    return room


def purge():
    now = time.time()
    for code in [c for c, g in ROOMS.items() if now - g.last_active > ROOM_TTL]:
        del ROOMS[code]


@app.route("/")
def index():
    return send_from_directory("static", "index.html")


@app.post("/api/create")
@api
def create(data):
    purge()
    try:
        rounds = int(data.get("rounds", 4))
    except (TypeError, ValueError):
        raise GameError("局數必須是整數。")
    if not 4 <= rounds <= 20:
        raise GameError("遊戲局數必須在 4 到 20 局之間。")
    while True:
        code = "".join(random.choices(string.ascii_uppercase, k=4))
        if code not in ROOMS:
            break
    room = Game(code, rounds)
    room.last_active = time.time()
    ROOMS[code] = room
    token = room.add_player(data.get("name"))
    return {"code": code, "token": token}


@app.post("/api/join")
@api
def join(data):
    room = get_room(data)
    return {"code": room.code, "token": room.add_player(data.get("name"))}


@app.post("/api/state")
@api
def state(data):
    return get_room(data).view(data.get("token"))


@app.post("/api/start")
@api
def start(data):
    room = get_room(data)
    room.start(data.get("token"))
    return {"ok": True}


@app.post("/api/play")
@api
def play(data):
    room = get_room(data)
    room.play(data.get("token"), data.get("index"))
    return {"ok": True}


@app.post("/api/choose")
@api
def choose(data):
    room = get_room(data)
    room.choose(data.get("token"), data.get("value"))
    return {"ok": True}


@app.post("/api/next")
@api
def next_round(data):
    room = get_room(data)
    room.next_round(data.get("token"))
    return {"ok": True}

@app.post("/api/leave")
@api
def leave(data):
    room = get_room(data)
    result = room.leave(data.get("token"))
    if not room.players:
        ROOMS.pop(room.code, None)
    return result


if __name__ == "__main__":
    # host=0.0.0.0 讓同一個網路的其他裝置也能連線（用你的區網 IP）
    app.run(host="0.0.0.0", port=5000, debug=False)
