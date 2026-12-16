import urllib.request
import urllib.parse
import json
import sqlite3
import datetime
import time
import ssl
import os
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

ssl._create_default_https_context = ssl._create_unverified_context

TOKEN = os.environ.get("TOKEN", "ВСТАВЬ_ТОКЕН_ЗДЕСЬ")
API_URL = f"https://api.telegram.org/bot{TOKEN}/"

# ==========================================
# БАЗА ДАННЫХ SQLITE
# ==========================================
conn = sqlite3.connect("school_tracker.db", check_same_thread=False)
cursor = conn.cursor()

cursor.execute("""
CREATE TABLE IF NOT EXISTS grades (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    chat_id TEXT,
    subject TEXT,
    grade REAL,
    date TEXT
)
""")
conn.commit()

# ==========================================
# TELEGRAM API
# ==========================================
def api_call(method, data=None):
    url = API_URL + method
    if data is not None:
        encoded = urllib.parse.urlencode(data).encode("utf-8")
        req = urllib.request.Request(url, data=encoded)
    else:
        req = urllib.request.Request(url)
    with urllib.request.urlopen(req, timeout=35) as resp:
        return json.loads(resp.read().decode("utf-8"))

def send_message(chat_id, text):
    api_call("sendMessage", {
        "chat_id": chat_id,
        "text": text
    })

# ==========================================
# ЛОГИКА ПЕРИОДОВ
# ==========================================
def get_week_key(d):
    iso = d.isocalendar()
    return (iso[0], iso[1])

def get_month_key(d):
    return (d.year, d.month)

def get_quarter_key(d):
    acad_year = d.year if d.month >= 9 else d.year - 1
    m = d.month
    if m in (9, 10):
        q = 1
    elif m in (11, 12):
        q = 2
    elif m in (1, 2, 3):
        q = 3
    else:
        q = 4
    return (acad_year, q)

def prev_week_key(d):
    return get_week_key(d - datetime.timedelta(days=7))

def prev_month_key(d):
    if d.month == 1:
        return (d.year - 1, 12)
    return (d.year, d.month - 1)

def prev_quarter_key(d):
    acad_year, q = get_quarter_key(d)
    if q == 1:
        return (acad_year - 1, 4)
    return (acad_year, q - 1)

def avg(grades_list):
    if not grades_list:
        return None
    return sum(grades_list) / len(grades_list)

def compare_text(curr, prev, label):
    if curr is None:
        return f"{label}: оценок пока нет"
    if prev is None or prev == 0:
        return f"{label}: {curr:.2f} (не с чем сравнить)"
    diff_abs = curr - prev
    diff_pct = (diff_abs / prev) * 100
    sign = "+" if diff_abs >= 0 else ""
    arrow = "📈" if diff_abs > 0 else ("📉" if diff_abs < 0 else "➖")
    return f"{label}: {curr:.2f} ({arrow} {sign}{diff_abs:.2f} б. / {sign}{diff_pct:.1f}%)"

# ==========================================
# ОБРАБОТКА КОМАНД
# ==========================================
def handle_message(msg):
    chat_id = str(msg["chat"]["id"])
    text = msg.get("text", "").strip()

    if not text:
        return

    if text in ("/start", "/help"):
        send_message(chat_id,
            "📚 Трекер учёбы\n\n"
            "Команды:\n"
            "/add Предмет Оценка — добавить оценку на сегодня\n"
            "   Пример: /add Алгебра 9\n"
            "   С датой: /add Физика 8 2026-10-15\n"
            "/stats — средний балл и сравнение по неделе/месяцу/четверти\n"
            "/subjects — средний балл по предметам\n"
            "/last — последние 5 оценок\n"
            "/undo — удалить последнюю оценку"
        )
        return

    if text.startswith("/add"):
        parts = text.split()
        if len(parts) < 3:
            send_message(chat_id, "Напиши так: /add Алгебра 9\nИли с датой: /add Алгебра 9 2026-10-15")
            return

        subject = parts[1].capitalize()
        try:
            grade = float(parts[2].replace(",", "."))
            if grade < 1 or grade > 10:
                send_message(chat_id, "❌ Оценка должна быть от 1 до 10.")
                return
        except ValueError:
            send_message(chat_id, "❌ Оценка должна быть числом (например, 9 или 8.5).")
            return

        if len(parts) >= 4:
            try:
                datetime.date.fromisoformat(parts[3])
                date_str = parts[3]
            except ValueError:
                send_message(chat_id, "❌ Дата должна быть в формате ГГГГ-ММ-ДД.")
                return
        else:
            date_str = datetime.date.today().isoformat()

        cursor.execute("INSERT INTO grades (chat_id, subject, grade, date) VALUES (?, ?, ?, ?)",
                       (chat_id, subject, grade, date_str))
        conn.commit()
        send_message(chat_id, f"✅ Добавлено: {subject} — {grade} ({date_str})")
        return

    if text == "/stats":
        cursor.execute("SELECT subject, grade, date FROM grades WHERE chat_id=?", (chat_id,))
        rows = cursor.fetchall()
        if not rows:
            send_message(chat_id, "📭 Оценок пока нет. Добавь первую: /add Алгебра 9")
            return

        today = datetime.date.today()

        def filter_by(key_func, target_key):
            res = []
            for _, g, d_str in rows:
                d = datetime.date.fromisoformat(d_str)
                if key_func(d) == target_key:
                    res.append(g)
            return res

        curr_w = avg(filter_by(get_week_key, get_week_key(today)))
        prev_w = avg(filter_by(get_week_key, prev_week_key(today)))
        curr_m = avg(filter_by(get_month_key, get_month_key(today)))
        prev_m = avg(filter_by(get_month_key, prev_month_key(today)))
        curr_q = avg(filter_by(get_quarter_key, get_quarter_key(today)))
        prev_q = avg(filter_by(get_quarter_key, prev_quarter_key(today)))
        overall = avg([g for _, g, _ in rows])

        answer = (
            f"📊 Твоя успеваемость\n"
            f"Всего оценок: {len(rows)} | Общий средний: {overall:.2f}\n\n"
            + compare_text(curr_w, prev_w, "Неделя") + "\n"
            + compare_text(curr_m, prev_m, "Месяц") + "\n"
            + compare_text(curr_q, prev_q, "Четверть")
        )
        send_message(chat_id, answer)
        return

    if text == "/subjects":
        cursor.execute("SELECT subject, AVG(grade), COUNT(*) FROM grades WHERE chat_id=? GROUP BY subject ORDER BY subject", (chat_id,))
        rows = cursor.fetchall()
        if not rows:
            send_message(chat_id, "📭 Оценок пока нет.")
            return
        ans = "📚 Средний балл по предметам:\n\n"
        for subj, avg_g, cnt in rows:
            ans += f"• {subj}: {avg_g:.2f} (оценок: {cnt})\n"
        send_message(chat_id, ans)
        return

    if text == "/last":
        cursor.execute("SELECT id, subject, grade, date FROM grades WHERE chat_id=? ORDER BY id DESC LIMIT 5", (chat_id,))
        rows = cursor.fetchall()
        if not rows:
            send_message(chat_id, "📭 Оценок пока нет.")
            return
        ans = "🕒 Последние 5 оценок:\n\n"
        for gid, subj, g, d in rows:
            ans += f"#{gid} {subj}: {g} ({d})\n"
        send_message(chat_id, ans)
        return

    if text == "/undo":
        cursor.execute("SELECT id, subject, grade FROM grades WHERE chat_id=? ORDER BY id DESC LIMIT 1", (chat_id,))
        row = cursor.fetchone()
        if not row:
            send_message(chat_id, "Нечего удалять.")
            return
        gid, subj, g = row
        cursor.execute("DELETE FROM grades WHERE id=?", (gid,))
        conn.commit()
        send_message(chat_id, f"🗑 Удалена последняя оценка: {subj} — {g}")
        return

    send_message(chat_id, "Не понял команду. Напиши /help.")

# ==========================================
# ФОНОВЫЙ HTTP-СЕРВЕР ДЛЯ RENDER
# ==========================================
class HealthHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"Bot is running!")
    def log_message(self, format, *args):
        pass

def run_health_server():
    port = int(os.environ.get("PORT", 8080))
    server = HTTPServer(("0.0.0.0", port), HealthHandler)
    server.serve_forever()

threading.Thread(target=run_health_server, daemon=True).start()

# ==========================================
# ЗАПУСК БОТА
# ==========================================
print("🚀 Трекер учёбы запущен...")
last_update_id = 0

while True:
    try:
        res = api_call("getUpdates", {
            "offset": last_update_id + 1,
            "timeout": 30
        })
        for update in res.get("result", []):
            last_update_id = update["update_id"]
            if "message" in update:
                handle_message(update["message"])
    except Exception as e:
        print("Ошибка:", e)
        time.sleep(3)
