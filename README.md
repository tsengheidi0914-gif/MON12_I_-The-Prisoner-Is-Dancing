# 犯人在跳舞（網頁版）

四人線上推理牌戲。前端為純 HTML（`static/index.html`），後端為 Flask（`app.py`），遊戲規則在 `game.py`（由原本的終端機版改寫）。

## 啟動
```bash
pip install -r requirements.txt
python app.py
```
開啟 http://localhost:5000 ，建立房間後把 4 位字母房號傳給朋友。
同一個區網的朋友請用你電腦的區網 IP 連線，例如 `http://192.168.1.10:5000`。

## 檔案
- `app.py`：Flask 伺服器與 API（create / join / state / start / play / choose / next）
- `game.py`：遊戲邏輯與狀態機（出牌、效果、計分）
- `static/index.html`：前端畫面（每 1.2 秒輪詢狀態）

## 與原版的差異
- 每位玩家用自己的瀏覽器，只看得到自己的手牌，需要選擇時由伺服器請對應玩家操作。
- 第一發現者在開局時自動打出。
- 犯人、偵探、目擊者不符合條件時，該牌在介面上會變暗且無法點選；若某位玩家完全無牌可出會自動跳過。
- 局數限制為 4–20 局（原版為大於 3 局）。
- 房間資料存在記憶體，重啟伺服器會清空；閒置 6 小時的房間會自動刪除。

## 正式上線
開發用伺服器不適合正式環境，可改用 `pip install gunicorn` 後執行 `gunicorn -w 1 --threads 8 app:app`（務必只用 1 個 worker，因為房間存在記憶體中）。
