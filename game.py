"""犯人在跳舞 — 遊戲邏輯（由原本的終端機版改寫，不再使用 input()/print()）

規則與原版一致；差別只在「需要玩家選擇」的地方改成狀態機：
伺服器把等待中的動作存在 self.pending，等玩家透過 API 回應後再繼續。
"""
import random
import secrets

CARD_LIST = (
    ["第一發現者", "犯人", "偵探", "共犯", "共犯",
     "不在場證明", "不在場證明", "不在場證明", "神犬", "神犬"]
    + ["普通人"] * 8
    + ["交易"] * 2
    + ["目擊者"] * 2
    + ["謠言"] * 2
)

CARD_INFO = {
    "第一發現者": "持有者最先出牌，開局時自動打出。",
    "犯人": "只能當作最後一張手牌打出，打出即獲勝。不能與偵探同時在一位玩家手上。",
    "偵探": "打出後手牌須剩 3 張以下。指定一位玩家，若對方是犯人（且沒有不在場證明）你就獲勝。",
    "共犯": "成為共犯，只有犯人成功獲勝時才一起得分。",
    "不在場證明": "持有時偵探無法判定你是犯人。打出沒有效果。",
    "神犬": "所有玩家至少出過一次牌後才能使用；每局限用一次。指定一位玩家並看他的手牌，挑一張要他棄掉。若棄掉犯人，你就獲勝，否則神犬加入對方手牌。",
    "交易": "指定一位玩家，雙方各選一張牌互換。",
    "目擊者": "偷看一位手牌 3 張以下的玩家的手牌。",
    "謠言": "所有玩家都參與：從右手邊玩家手中抽一張牌；沒有手牌者仍可成為抽牌者。",
    "普通人": "沒有效果。",
}

TARGET_CARDS = ("偵探", "神犬", "交易", "目擊者")


class GameError(Exception):
    pass


def conflict(hand):
    """犯人與偵探不能在同一位玩家手上。"""
    return "犯人" in hand and "偵探" in hand


class Game:
    def __init__(self, code, total_rounds):
        self.code = code
        self.total_rounds = total_rounds
        self.round_no = 0
        self.phase = "lobby"  # lobby / playing / round_over / game_over
        self.players = []
        self.current = 0
        self.pending = None
        self.log = []
        self.result = None
        self.private = {}
        self.hound_used = False
        self.has_played = []
        self.notice = None

    # ---------- 基本工具 ----------
    def say(self, msg):
        self.log.append(msg)
        self.log = self.log[-60:]

    def _idx(self, token):
        for i, p in enumerate(self.players):
            if p["token"] == token:
                return i
        raise GameError("找不到玩家，請重新加入房間。")

    def _need_playing(self):
        if self.phase != "playing":
            raise GameError("目前不在出牌階段。")

    def name(self, i):
        return self.players[i]["name"]

    # ---------- 大廳 ----------
    def add_player(self, name):
        name = (name or "").strip()[:12]
        if not name:
            raise GameError("請輸入玩家名稱。")
        if self.phase != "lobby":
            raise GameError("遊戲已經開始，無法加入。")
        if len(self.players) >= 4:
            raise GameError("房間已滿（4 人）。")
        if any(p["name"] == name for p in self.players):
            raise GameError("這個名稱已被使用，請換一個。")
        token = secrets.token_hex(8)
        self.players.append(
            {"name": name, "token": token, "hand": [], "score": 0,
             "accomplice": False, "played": []}
        )
        return token

    def start(self, token):
        if self._idx(token) != 0:
            raise GameError("只有房主可以開始遊戲。")
        if self.phase != "lobby":
            raise GameError("遊戲已經開始。")
        if len(self.players) != 4:
            raise GameError("需要 4 位玩家才能開始。")
        self._begin_round()

    def next_round(self, token):
        if self._idx(token) != 0:
            raise GameError("只有房主可以開始下一局。")
        if self.phase != "round_over":
            raise GameError("現在不能開始下一局。")
        self._begin_round()

    def leave(self, token):
        """移除離房玩家；若正在遊戲，取消當局並回到大廳，保留已累積分數。"""
        idx = self._idx(token)
        leaver = self.players[idx]["name"]
        was_playing = self.phase == "playing"
        self.players.pop(idx)
        if was_playing:
            # _begin_round 已先將 round_no 加一；取消本局後退回上一個已完成局數。
            self.round_no = max(0, self.round_no - 1)
            for p in self.players:
                p.update(hand=[], accomplice=False, played=[])
            self.phase = "lobby"
            self.pending = None
            self.result = None
            self.private = {}
            self.hound_used = False
            self.has_played = []
            reason = f"玩家「{leaver}」離開房間，本局已取消。已完成局數與累積分數保留，請補滿 4 人後重新開始本局。"
        else:
            self.pending = None
            self.private = {}
            if self.phase in ("round_over", "game_over"):
                self.phase = "lobby"
                self.result = None
            reason = f"玩家「{leaver}」離開房間。房間已更新，請補滿 4 人後再開始。"
        self.notice = reason
        self.say(reason)
        return {"ok": True, "notice": reason}

    # ---------- 開局 ----------
    def _begin_round(self):
        self.round_no += 1
        n = len(self.players)
        cards = list(CARD_LIST)
        while True:  # 發牌後若有人同時拿到犯人與偵探就重發
            random.shuffle(cards)
            hands = [cards[i::n] for i in range(n)]
            if not any(conflict(h) for h in hands):
                break
        for p, h in zip(self.players, hands):
            p.update(hand=h, accomplice=False, played=[])
        self.phase = "playing"
        self.result = None
        self.pending = None
        self.private = {}
        self.hound_used = False
        self.has_played = [False] * n
        self.notice = None
        self.say(f"—— 第 {self.round_no} 局開始 ——")
        first = next(i for i, p in enumerate(self.players) if "第一發現者" in p["hand"])
        p = self.players[first]
        p["hand"].remove("第一發現者")
        p["played"].append("第一發現者")
        self.has_played[first] = True
        self.say(f"{p['name']} 是第一發現者，打出【第一發現者】，遊戲開始！")
        self.current = first
        self._end_turn()

    # ---------- 規則判斷 ----------
    def _targets(self, idx, witness=False):
        out = []
        for i, p in enumerate(self.players):
            if i == idx or not p["hand"]:
                continue
            if witness and len(p["hand"]) > 3:
                continue
            out.append(i)
        return out

    def legal(self, idx):
        hand = self.players[idx]["hand"]
        out = []
        for i, c in enumerate(hand):
            if c == "偵探" and len(hand) - 1 > 3:
                continue
            if c == "犯人" and len(hand) != 1:
                continue
            if c == "目擊者" and not self._targets(idx, witness=True):
                continue
            if c == "神犬" and (self.hound_used or not all(self.has_played)):
                continue
            out.append(i)
        return out

    def _end_turn(self):
        n = len(self.players)
        if all(not p["hand"] for p in self.players):
            return self._finish_draw("所有玩家手牌皆已用完")
        idx = self.current
        for _ in range(n):
            idx = (idx + 1) % n
            p = self.players[idx]
            if not p["hand"]:
                continue
            if self.legal(idx):
                self.current = idx
                return
            self.say(f"{p['name']} 沒有可以打出的牌，跳過。")
        self._finish_draw("所有玩家都無法出牌")

    # ---------- 出牌 ----------
    def play(self, token, index):
        self._need_playing()
        idx = self._idx(token)
        if self.pending:
            raise GameError("請先完成目前的動作。")
        if idx != self.current:
            raise GameError("還沒輪到你。")
        try:
            index = int(index)
        except (TypeError, ValueError):
            raise GameError("選擇無效。")
        if index not in self.legal(idx):
            raise GameError("這張牌現在不能打出。")
        self.private.pop(idx, None)
        p = self.players[idx]
        card = p["hand"].pop(index)
        p["played"].append(card)
        self.has_played[idx] = True
        if card == "神犬":
            self.hound_used = True
        self.say(f"{p['name']} 打出【{card}】")

        if card == "犯人":
            return self._finish({"type": "criminal", "winner": idx})
        if card == "共犯":
            p["accomplice"] = True
            self.say(f"{p['name']} 成為共犯，與犯人同輸同贏。")
        elif card == "謠言":
            self._rumor()
        elif card in TARGET_CARDS:
            can = bool(self._targets(idx, card == "目擊者"))
            if card == "交易":
                can = can and bool(p["hand"])
            if can:
                self.pending = {"kind": card, "actor": idx, "stage": "target",
                                "responder": idx}
                return
            self.say("沒有可以指定的對象，效果不發動。")
        self._end_turn()

    # ---------- 回應（選玩家 / 選牌） ----------
    def choose(self, token, value):
        self._need_playing()
        idx = self._idx(token)
        pd = self.pending
        if not pd or pd["responder"] != idx:
            raise GameError("現在不需要你操作。")
        try:
            value = int(value)
        except (TypeError, ValueError):
            raise GameError("選擇無效。")
        kind, actor, stage = pd["kind"], pd["actor"], pd["stage"]
        a = self.players[actor]

        if stage == "target":
            if value not in self._targets(actor, kind == "目擊者"):
                raise GameError("不能指定這位玩家。")
            pd["target"] = value
            t = self.players[value]
            if kind == "偵探":
                self.pending = None
                is_c = "犯人" in t["hand"] and "不在場證明" not in t["hand"]
                self.say(f"{a['name']} 詢問 {t['name']}：你是犯人嗎？"
                         f"回答：{'是犯人！' if is_c else '不是犯人。'}")
                if is_c:
                    return self._finish({"type": "detective", "winner": actor,
                                         "criminal": value})
                return self._end_turn()
            if kind == "目擊者":
                self.pending = None
                self.private[actor] = f"你偷看了 {t['name']} 的手牌：" + "、".join(t["hand"])
                self.say(f"{a['name']} 偷看了 {t['name']} 的手牌。")
                return self._end_turn()
            pd["stage"] = "discard" if kind == "神犬" else "own"
            return

        if kind == "神犬" and stage == "discard":
            t = self.players[pd["target"]]
            if not 0 <= value < len(t["hand"]):
                raise GameError("編號錯誤。")
            card = t["hand"].pop(value)
            self.pending = None
            self.say(f"{a['name']} 令 {t['name']} 棄掉了一張牌。")
            if card == "犯人":
                return self._finish({"type": "hound", "winner": actor,
                                     "criminal": pd["target"]})
            t["hand"].append("神犬")  # 神犬不會與任何牌衝突
            if a["played"] and a["played"][-1] == "神犬":
                a["played"].pop()
            self.say(f"神犬加入了 {t['name']} 的手牌。")
            return self._end_turn()

        if kind == "交易" and stage == "own":
            if not 0 <= value < len(a["hand"]):
                raise GameError("編號錯誤。")
            pd["card1"] = value
            pd["stage"] = "theirs"
            pd["responder"] = pd["target"]
            return

        if kind == "交易" and stage == "theirs":
            t = self.players[pd["target"]]
            if not 0 <= value < len(t["hand"]):
                raise GameError("編號錯誤。")
            h1, h2 = list(a["hand"]), list(t["hand"])
            h1[pd["card1"]], h2[value] = h2[value], h1[pd["card1"]]
            self.pending = None
            if conflict(h1) or conflict(h2):
                self.say(f"{a['name']} 與 {t['name']} 交易失敗（犯人與偵探不能在同一人手上）。")
            else:
                a["hand"], t["hand"] = h1, h2
                self.say(f"公開紀錄：{a['name']} 與 {t['name']} 完成交易；交換的卡牌內容不公開。")
            return self._end_turn()

        raise GameError("無效的操作。")

    # ---------- 謠言 ----------
    def _rumor(self):
        """所有玩家都參與循環抽牌；手牌為 0 的玩家仍可抽到右手邊玩家的牌。"""
        n = len(self.players)
        moves = []
        for receiver in range(n):
            source = (receiver + 1) % n
            source_hand = self.players[source]["hand"]
            receiver_hand = self.players[receiver]["hand"]
            if not source_hand:
                continue
            eligible = [c for c in source_hand
                        if not conflict(receiver_hand + [c])]
            if eligible:
                moves.append((receiver, source, random.choice(eligible)))

        # 同步移動：先決定每個人的抽牌，再統一執行，避免順序影響結果。
        for receiver, source, card in moves:
            self.players[source]["hand"].remove(card)
            self.players[receiver]["hand"].append(card)
        self.say(f"謠言傳開了！所有玩家（包含原本沒有手牌的人）都參與抽牌，共有 {len(moves)} 張牌轉移。")

    # ---------- 結算 ----------
    def _scores(self, res):
        n = len(self.players)
        s = [0] * n
        w, t = res["winner"], res["type"]
        if t == "detective":
            for i in range(n):
                if i == w:
                    s[i] = 2
                elif i == res["criminal"] or self.players[i]["accomplice"]:
                    s[i] = 0
                else:
                    s[i] = 1
        elif t == "hound":
            s[w] = 3
        elif t == "criminal":
            for i, p in enumerate(self.players):
                if i == w or p["accomplice"]:
                    s[i] = 2
        return s

    def _close_round(self, result):
        for p, sc in zip(self.players, result["scores"]):
            p["score"] += sc
        self.result = result
        self.pending = None
        self.phase = "game_over" if self.round_no >= self.total_rounds else "round_over"
        self.say(result["text"])

    def _finish(self, res):
        w = self.name(res["winner"])
        if res["type"] == "detective":
            crim = res["criminal"]
            text = f"偵探獲勝！{w} 抓到了犯人 {self.name(crim)}。"
        elif res["type"] == "hound":
            crim = res["criminal"]
            text = f"神犬獲勝！{w} 的神犬揪出了犯人 {self.name(crim)}。"
        else:
            crim = res["winner"]
            text = f"犯人獲勝！{w} 成功打出最後一張牌，全身而退。"
        self._close_round({
            "type": res["type"], "text": text, "scores": self._scores(res),
            "criminal": crim,
            "accomplices": [i for i, p in enumerate(self.players)
                            if p["accomplice"] and i != crim],
        })

    def _finish_draw(self, why):
        self._close_round({
            "type": "draw", "text": f"{why}，本局平手。",
            "scores": [0] * len(self.players), "criminal": None, "accomplices": [],
        })

    # ---------- 給前端的畫面資料 ----------
    def view(self, token):
        me = self._idx(token) if token else None
        players = [{
            "name": p["name"], "count": len(p["hand"]), "score": p["score"],
            "accomplice": p["accomplice"], "played": p["played"],
        } for p in self.players]

        out = {
            "code": self.code, "phase": self.phase, "round": self.round_no,
            "total_rounds": self.total_rounds, "players": players, "me": me,
            "current": self.current if self.phase == "playing" else None,
            "log": self.log[-14:], "result": self.result,
            "cards": CARD_INFO, "prompt": None, "waiting": None,
            "notice": self.notice, "hound_used": self.hound_used,
            "hand": self.players[me]["hand"] if me is not None else [],
            "legal": [], "private": self.private.get(me),
        }
        if self.phase == "game_over":
            top = max(p["score"] for p in self.players)
            out["champions"] = [p["name"] for p in self.players if p["score"] == top]
        if self.phase != "playing":
            return out

        pd = self.pending
        if not pd:
            if me == self.current:
                out["legal"] = self.legal(me)
            return out

        actor, kind, stage = pd["actor"], pd["kind"], pd["stage"]
        actor_name = self.name(actor)
        if pd["responder"] == me:
            if stage == "target":
                opts = [{"value": i, "label": f"{self.name(i)}（{len(self.players[i]['hand'])} 張）"}
                        for i in self._targets(actor, kind == "目擊者")]
                out["prompt"] = {"type": "player", "text": f"【{kind}】請選擇一位玩家", "options": opts}
            elif stage == "discard":
                t = self.players[pd["target"]]
                out["prompt"] = {"type": "cards", "cards": t["hand"],
                                 "text": f"這是 {t['name']} 的手牌，選一張要他棄掉"}
            elif stage == "own":
                out["prompt"] = {"type": "cards", "cards": self.players[me]["hand"],
                                 "text": "選擇你要交換出去的牌"}
            elif stage == "theirs":
                out["prompt"] = {"type": "cards", "cards": self.players[me]["hand"],
                                 "text": f"{actor_name} 想和你交易，選擇你要交出的牌"}
        else:
            who = self.name(pd["responder"])
            out["waiting"] = f"【{kind}】等待 {who} 做出選擇……"
        return out
