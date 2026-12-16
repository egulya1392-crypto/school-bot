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

conn = sqlite3.connect("school_tracker.db", check_same_thread=False)
cursor = conn.cursor()

cursor.execute("""
CREATE TABLE IF NOT EXISTS profiles (
    chat_id TEXT PRIMARY KEY,
    name TEXT,
    grade INTEGER,
    state TEXT
)
""")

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

SUBJECTS_BY_GRADE = {
    3: ["Математика", "Русский язык", "Белорусский язык", "Литературное чтение",
        "Окружающий мир", "Английский язык", "Труд", "Музыка", "ИЗО", "Физкультура"],
    4: ["Математика", "Русский язык", "Белорусский язык", "Литературное чтение",
        "Окружающий мир", "Английский язык", "Труд", "Музыка", "ИЗО", "Физкультура"],
    5: ["Математика", "Русский язык", "Белорусский язык", "Русская литература",
        "Белорусская литература", "Английский язык", "История", "География",
        "Биология", "Информатика", "Труд", "Музыка", "ИЗО", "Физкультура"],
    6: ["Математика", "Русский язык", "Белорусский язык", "Русская литература",
        "Белорусская литература", "Английский язык", "История", "География",
        "Биология", "Информатика", "Труд", "Музыка", "ИЗО", "Физкультура"],
    7: ["Алгебра", "Геометрия", "Физика", "Русский язык", "Белорусский язык",
        "Литература", "Английский язык", "История", "География", "Биология",
        "Информатика", "Труд", "Музыка", "Физкультура"],
    8: ["Алгебра", "Геометрия", "Физика", "Химия", "Русский язык", "Белорусский язык",
        "Литература", "Английский язык", "История", "География", "Биология",
        "Информатика", "Физкультура", "Труд"],
    9: ["Алгебра", "Геометрия", "Физика", "Химия", "Русский язык", "Белорусский язык",
        "Литература", "Английский язык", "История", "Обществоведение", "География",
        "Биология", "Информатика", "Физкультура"],
    10: ["Алгебра", "Геометрия", "Физика", "Химия", "Русский язык", "Белорусский язык",
         "Литература", "Английский язык", "История", "Обществоведение", "География",
         "Биология", "Информатика", "Физкультура"],
    11: ["Алгебра", "Геометрия", "Физика", "Химия", "Русский язык", "Белорусский язык",
         "Литература", "Английский язык", "История", "Обществоведение", "География",
         "Биология", "Информатика", "Астрономия", "Физкультура"]
}

def short_subject(name):
    repl = {
        "Белорусский язык": "Бел.яз",
        "Русский язык": "Рус.яз",
        "Русская литература": "Рус.лит",
        "Белорусская литература": "Бел.лит",
        "Литературное чтение": "Лит.чт",
        "Окружающий мир": "Окр.мир",
        "Английский язык": "Англ.яз",
        "Обществоведение": "Общ-во",
        "Физкультура": "Физ-ра",
        "Информатика": "Информ",
        "Изобразительное искусство": "ИЗО",
        "Математика": "Мат",
        "Алгебра": "Алг",
        "Геометрия": "Геом",
        "Физика": "Физ",
        "Химия": "Хим",
        "История": "Ист",
        "География": "Геогр",
        "Биология": "Био",
        "Труд": "Труд",
        "Музыка": "Муз",
        "Литература": "Лит",
        "Астрономия": "Астр"
    }
    return repl.get(name, name[:10])

def get_academic_year_start(d=None):
    if d is None:
        d = datetime.date.today()
    return d.year if d.month >= 9 else d.year - 1

def quarter_bounds(q, acad_start_year):
    if q == 1:
        return datetime.date(acad_start_year, 9, 1), datetime.date(acad_start_year, 10, 31)
    if q == 2:
        return datetime.date(acad_start_year, 11, 1), datetime.date(acad_start_year, 12, 31)
    if q == 3:
        return datetime.date(acad_start_year + 1, 1, 1), datetime.date(acad_start_year + 1, 3, 31)
    return datetime.date(acad_start_year + 1, 4, 1), datetime.date(acad_start_year + 1, 5, 31)

def date_to_quarter(d):
    acad = get_academic_year_start(d)
    for q in (1, 2, 3, 4):
        s, e = quarter_bounds(q, acad)
        if s <= d <= e:
            return q, acad
    return 4, acad

def get_default_date_for_quarter(q):
    today = datetime.date.today()
    cur_q, acad = date_to_quarter(today)
    if q == cur_q:
        return today
    s, _ = quarter_bounds(q, acad)
    return s

def get_week_days(ref_date):
    monday = ref_date - datetime.timedelta(days=ref_date.weekday())
    return [monday + datetime.timedelta(days=i) for i in range(5)]

def api_call(method, data=None):
    url = API_URL + method
    if data is not None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"})
    else:
        req = urllib.request.Request(url)
    with urllib.request.urlopen(req, timeout=35) as resp:
        return json.loads(resp.read().decode("utf-8"))

def send_message(chat_id, text, reply_markup=None):
    payload = {"chat_id": chat_id, "text": text}
    if reply_markup:
        payload["reply_markup"] = reply_markup
    return api_call("sendMessage", payload)

def edit_message(chat_id, message_id, text, reply_markup=None):
    payload = {"chat_id": chat_id, "message_id": message_id, "text": text}
    if reply_markup:
        payload["reply_markup"] = reply_markup
    return api_call("editMessageText", payload)

def answer_cb(cb_id, text=""):
    api_call("answerCallbackQuery", {"callback_query_id": cb_id, "text": text})

def get_profile(chat_id):
    cursor.execute("SELECT name, grade, state FROM profiles WHERE chat_id=?", (chat_id,))
    return cursor.fetchone()

# ==========================================
# СЕТКА ДНЕВНИКА: ПО 3 ДНЯ НА ЭКРАН
# ==========================================
def diary_keyboard(chat_id, grade_level, ref_date):
    days = get_week_days(ref_date)
    subjects = SUBJECTS_BY_GRADE.get(grade_level, [])
    active_q, _ = date_to_quarter(ref_date)

    rows = []

    # Четверти
    q_row = []
    for q in (1, 2, 3, 4):
        mark = "🟢 " if q == active_q else ""
        q_row.append({"text": f"{mark}{q} чт", "callback_data": f"q_{q}"})
    rows.append(q_row)

    # Навигация по неделям
    prev_date = days[0] - datetime.timedelta(days=7)
    next_date = days[0] + datetime.timedelta(days=7)
    week_range = f"{days[0].strftime('%d.%m')}–{days[-1].strftime('%d.%m')}"
    rows.append([
        {"text": "⬅ нед", "callback_data": f"w_{prev_date.isoformat()}"},
        {"text": week_range, "callback_data": "noop"},
        {"text": "нед ➡", "callback_data": f"w_{next_date.isoformat()}"}
    ])

    # Выбор половины недели (Пн-Ср / Чт-Пт)
    rows.append([
        {"text": "📅 Пн–Ср", "callback_data": f"part_0_{ref_date.isoformat()}"},
        {"text": "📅 Чт–Пт", "callback_data": f"part_3_{ref_date.isoformat()}"}
    ])

    # Берём только 3 дня для отображения (исходя из сохранённого state или первой половины)
    # Для простоты: показываем дни с индекса part_start (0 или 3)
    # part_start будем передавать через callback_data — тут по умолчанию 0
    part_start = 0
    cur_days = days[part_start:part_start+3]

    header = [{"text": "Предмет", "callback_data": "noop"}]
    for d in cur_days:
        header.append({"text": d.strftime("%d.%m"), "callback_data": "noop"})
    rows.append(header)

    for s_idx, subj in enumerate(subjects):
        row = [{"text": short_subject(subj), "callback_data": f"subj_{s_idx}"}]
        for d in cur_days:
            date_str = d.isoformat()
            cursor.execute(
                "SELECT AVG(grade), COUNT(*) FROM grades WHERE chat_id=? AND subject=? AND date=?",
                (chat_id, subj, date_str)
            )
            avg_g, cnt = cursor.fetchone()
            if cnt == 0:
                cell_text = "·"
            else:
                if float(avg_g).is_integer():
                    cell_text = str(int(avg_g))
                else:
                    cell_text = f"{avg_g:.1f}"
            row.append({"text": cell_text, "callback_data": f"cell_{s_idx}_{date_str}"})
        rows.append(row)

    rows.append([
        {"text": "📊 Статистика", "callback_data": "menu_stats"},
        {"text": "📚 Предметы", "callback_data": "menu_subjects"},
        {"text": "👤 Профиль", "callback_data": "menu_profile"}
    ])
    return {"inline_keyboard": rows}

def diary_text(name, grade_level, ref_date):
    days = get_week_days(ref_date)
    q, _ = date_to_quarter(ref_date)
    week_range = f"{days[0].strftime('%d.%m')} – {days[-1].strftime('%d.%m')}"
    return (
        f"📅 Электронный дневник\n"
        f"👤 {name} | 🎓 {grade_level} класс\n"
        f"🗓 {q} четверть | Неделя: {week_range}\n"
        f"📖 Рус.яз / Рус.лит / Бел.яз / Бел.лит\n\n"
        f"Нажми на клетку, чтобы поставить/удалить оценку."
    )
