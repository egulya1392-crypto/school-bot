import urllib.request
import urllib.parse
import json
import sqlite3
import datetime
import time
import ssl
import os
import threading
import re
import io
from http.server import BaseHTTPRequestHandler, HTTPServer
import requests

try:
    import pdfplumber
except ImportError:
    pdfplumber = None

ssl._create_default_https_context = ssl._create_unverified_context

TOKEN = os.environ.get("TOKEN", "ВСТАВЬ_ТОКЕН_ЗДЕСЬ")
API_URL = f"https://api.telegram.org/bot{TOKEN}/"
FILE_URL = f"https://api.telegram.org/file/bot{TOKEN}/"

# ==========================================
# БАЗА ДАННЫХ
# ==========================================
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
    date TEXT,
    mark_type TEXT DEFAULT 'grade'
)
""")

cursor.execute("""
CREATE TABLE IF NOT EXISTS goals (
    chat_id TEXT,
    subject TEXT,
    target REAL,
    PRIMARY KEY (chat_id, subject)
)
""")

cursor.execute("PRAGMA table_info(grades)")
cols = [r[1] for r in cursor.fetchall()]
if "mark_type" not in cols:
    cursor.execute("ALTER TABLE grades ADD COLUMN mark_type TEXT DEFAULT 'grade'")
conn.commit()

# ==========================================
# ПРЕДМЕТЫ ПО КЛАССАМ
# ==========================================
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

# ==========================================
# НОРМАЛИЗАЦИЯ ПРЕДМЕТОВ ИЗ PDF
# ==========================================
def normalize_subject(s):
    s = s.strip().rstrip('.')
    s = re.sub(r'^\d+\.\s*', '', s)
    low = s.lower()

    mapping = {
        "рус. яз": "Русский язык",
        "русский язык": "Русский язык",
        "рус. лит": "Русская литература",
        "русская литература": "Русская литература",
        "бел. яз": "Белорусский язык",
        "белорусский язык": "Белорусский язык",
        "бел. лит": "Белорусская литература",
        "белорусская литература": "Белорусская литература",
        "англ. яз": "Английский язык",
        "английский язык": "Английский язык",
        "матем": "Математика",
        "математика": "Математика",
        "информ": "Информатика",
        "информатика": "Информатика",
        "физ": "Физика",
        "физика": "Физика",
        "хим": "Химия",
        "химия": "Химия",
        "истор": "История",
        "история": "История",
        "геогр": "География",
        "география": "География",
        "биол": "Биология",
        "биология": "Биология",
        "физ-ра": "Физкультура",
        "физкультура": "Физкультура",
        "муз": "Музыка",
        "музыка": "Музыка",
        "труд": "Труд",
        "изо": "ИЗО",
        "лит": "Литература",
        "литература": "Литература",
        "астр": "Астрономия",
        "астрономия": "Астрономия",
    }
    for key, val in mapping.items():
        if low == key or low.startswith(key + " ") or low.startswith(key):
            return val
    return s.capitalize()

def is_garbage_subject(s):
    if not s or not s.strip():
        return True
    low = s.strip().lower()
    if low.startswith("стр") or "стр." in low:
        return True
    if low in ("с", "стр", "англ", "бел", "информ", "матем", "рус", "физ"):
        return True
    return False

# ==========================================
# ЧЕТВЕРТИ И ДАТЫ
# ==========================================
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

def get_quarter_last_school_day(q, acad):
    _, e = quarter_bounds(q, acad)
    d = e
    while d.weekday() >= 5:
        d -= datetime.timedelta(days=1)
    return d

def date_is_allowed(d):
    if d.weekday() >= 5:
        return False
    q, acad = date_to_quarter(d)
    s, e = quarter_bounds(q, acad)
    return s <= d <= e

# ==========================================
# ЦВЕТА И ФОРМАТ
# ==========================================
def grade_color(avg_val):
    if avg_val >= 8:
        return "🟢"
    if avg_val >= 6:
        return "🟡"
    if avg_val >= 4:
        return "🔵"
    return "🟣"

def format_grade(g):
    return str(int(g)) if float(g).is_integer() else f"{g:.1f}"

# ==========================================
# TELEGRAM API
# ==========================================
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
# ПАРСИНГ PDF
# ==========================================
def parse_pdf_diary(file_bytes):
    if pdfplumber is None:
        return None, "Библиотека pdfplumber не установлена."

    results = []
    try:
        with pdfplumber.open(io.BytesIO(file_bytes)) as pdf:
            full_text = "\n".join((page.extract_text() or "") for page in pdf.pages)
    except Exception as e:
        return None, f"Ошибка чтения PDF: {e}"

    lines = [l.strip() for l in full_text.split("\n") if l.strip()]
    current_date = None

    for line in lines:
        m = re.search(r'([А-Яа-я]+),\s*(\d{1,2})', line)
        if m and any(day in m.group(1) for day in ["Понедельник", "Вторник", "Среда", "Четверг", "Пятница"]):
            day_num = int(m.group(2))
            now = datetime.date.today()
            try:
                current_date = datetime.date(now.year, now.month, day_num)
            except ValueError:
                current_date = None
            continue

        m2 = re.match(r'^\d*\.?\s*([А-Яа-я\.\s]+?)\s+.*?\s(\d{1,2}|З|НЗ)\s*$', line)
        if m2 and current_date:
            subj_raw = normalize_subject(m2.group(1))
            if is_garbage_subject(subj_raw):
                continue
            mark_raw = m2.group(2)
            if mark_raw in ("З", "НЗ"):
                mark_type = 'pass' if mark_raw == "З" else 'fail'
                results.append((subj_raw, None, current_date.isoformat(), mark_type))
            else:
                val = float(mark_raw)
                if 1 <= val <= 10:
                    results.append((subj_raw, val, current_date.isoformat(), 'grade'))

    if not results:
        return None, "Не удалось найти оценки в PDF."
    return results, None

# ==========================================
# ОТОБРАЖЕНИЕ КЛЕТКИ
# ==========================================
def cell_display(chat_id, subj, date_str):
    cursor.execute(
        "SELECT grade, mark_type FROM grades WHERE chat_id=? AND subject=? AND date=?",
        (chat_id, subj, date_str)
    )
    recs = cursor.fetchall()
    if not recs:
        return "·"

    grades_only = [g for (g, mt) in recs if mt == 'grade' and g is not None]
    has_pass = any(mt == 'pass' for (_, mt) in recs)
    has_fail = any(mt == 'fail' for (_, mt) in recs)

    parts = []
    if grades_only:
        avg_val = sum(grades_only) / len(grades_only)
        color = grade_color(avg_val)
        parts.append(color + "/".join(format_grade(g) for g in grades_only))
    if has_pass:
        parts.append("✅З")
    if has_fail:
        parts.append("❌НЗ")
    return " ".join(parts) if parts else "·"

# ==========================================
# СЕТКА ДНЕВНИКА
# ==========================================
def diary_keyboard(chat_id, grade_level, ref_date, part_start=0):
    days = get_week_days(ref_date)
    subjects = SUBJECTS_BY_GRADE.get(grade_level, [])
    active_q, acad = date_to_quarter(ref_date)

    q_start, q_end = quarter_bounds(active_q, acad)
    valid_days = [d for d in days if q_start <= d <= q_end]

    rows = []

    q_row = []
    for q in (1, 2, 3, 4):
        mark = "🟢 " if q == active_q else ""
        q_row.append({"text": f"{mark}{q} чт", "callback_data": f"q_{q}"})
    rows.append(q_row)

    prev_date = days[0] - datetime.timedelta(days=7)
    next_date = days[0] + datetime.timedelta(days=7)
    week_range = f"{days[0].strftime('%d.%m')}–{days[-1].strftime('%d.%m')}"
    rows.append([
        {"text": "⬅ нед", "callback_data": f"w_{prev_date.isoformat()}"},
        {"text": week_range, "callback_data": "noop"},
        {"text": "нед ➡", "callback_data": f"w_{next_date.isoformat()}"}
    ])

    rows.append([
        {"text": "📅 Пн–Ср", "callback_data": f"part_0_{ref_date.isoformat()}"},
        {"text": "📅 Чт–Пт", "callback_data": f"part_3_{ref_date.isoformat()}"}
    ])

    cur_days = valid_days[part_start:part_start+3]

    header = [{"text": "Предмет", "callback_data": "noop"}]
    for d in cur_days:
        header.append({"text": d.strftime("%d.%m"), "callback_data": "noop"})
    rows.append(header)

    for s_idx, subj in enumerate(subjects):
        row = [{"text": short_subject(subj), "callback_data": f"subj_{s_idx}"}]
        for d in cur_days:
            date_str = d.isoformat()
            text = cell_display(chat_id, subj, date_str)
            row.append({"text": text, "callback_data": f"cell_{s_idx}_{date_str}_{part_start}"})
        rows.append(row)

    rows.append([
        {"text": "📄 Последняя страница", "callback_data": f"qfinal_menu_{active_q}"},
        {"text": "📊 Статистика", "callback_data": "menu_stats"}
    ])
    rows.append([
        {"text": "📚 Предметы", "callback_data": "menu_subjects"},
        {"text": "👤 Профиль", "callback_data": "menu_profile"}
    ])
    return {"inline_keyboard": rows}

def diary_text(name, grade_level, ref_date, part_start=0):
    days = get_week_days(ref_date)
    q, _ = date_to_quarter(ref_date)
    week_range = f"{days[0].strftime('%d.%m')} – {days[-1].strftime('%d.%m')}"
    part_text = "Пн–Ср" if part_start == 0 else "Чт–Пт"
    return (
        f"📅 Электронный дневник\n"
        f"👤 {name} | 🎓 {grade_level} класс\n"
        f"🗓 {q} четверть | Неделя: {week_range} ({part_text})\n"
        f"🎨 🟢 8–10 | 🟡 6–7 | 🔵 4–5 | 🟣 1–3\n"
        f"📖 Рус.яз / Рус.лит / Бел.яз / Бел.лит\n\n"
        f"Нажми на клетку, чтобы поставить/удалить оценку.\n"
        f"Или пришли PDF дневника — бот сам перенесёт оценки!"
    )

# ==========================================
# СТАТИСТИКА
# ==========================================
def get_week_key(d):
    iso = d.isocalendar()
    return (iso[0], iso[1])

def get_month_key(d):
    return (d.year, d.month)

def get_quarter_key(d):
    acad_year = get_academic_year_start(d)
    q, _ = date_to_quarter(d)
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

def build_stats(chat_id):
    cursor.execute("SELECT subject, grade, date FROM grades WHERE chat_id=? AND mark_type='grade' AND grade IS NOT NULL", (chat_id,))
    rows = cursor.fetchall()
    if not rows:
        return "📭 Оценок пока нет. Открой /diary и поставь первую оценку!"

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

    overall_color = grade_color(overall) if overall else ""
    return (
        f"📊 Твоя успеваемость\n"
        f"Всего оценок: {len(rows)} | Общий средний: {overall_color} {overall:.2f}\n\n"
        + compare_text(curr_w, prev_w, "Неделя") + "\n"
        + compare_text(curr_m, prev_m, "Месяц") + "\n"
        + compare_text(curr_q, prev_q, "Четверть")
    )

# ==========================================
# ЦЕЛИ И РАСЧЁТ ИТОГОВОЙ
# ==========================================
def set_goal(chat_id, subject, target):
    cursor.execute("""
        INSERT INTO goals (chat_id, subject, target) VALUES (?, ?, ?)
        ON CONFLICT(chat_id, subject) DO UPDATE SET target=?
    """, (chat_id, subject, target, target))
    conn.commit()

def build_goals(chat_id, grade_level):
    subjects = SUBJECTS_BY_GRADE.get(grade_level, [])
    cursor.execute("SELECT subject, target FROM goals WHERE chat_id=?", (chat_id,))
    goals = dict(cursor.fetchall())
    if not goals:
        return "🎯 Целей пока нет. Задай так: /goal Математика 9"

    today = datetime.date.today()
    acad = get_academic_year_start(today)
    q, _ = date_to_quarter(today)
    qs, qe = quarter_bounds(q, acad)

    lines = [f"🎯 Цели на {q} четверть:", ""]
    for subj, target in goals.items():
        cursor.execute(
            "SELECT grade FROM grades WHERE chat_id=? AND subject=? AND mark_type='grade' AND grade IS NOT NULL AND date>=? AND date<=?",
            (chat_id, subj, qs.isoformat(), qe.isoformat())
        )
        gs = [r[0] for r in cursor.fetchall()]
        if not gs:
            lines.append(f"• {subj}: цель {target}, оценок в четверти пока нет")
            continue
        cur_avg = sum(gs) / len(gs)
        n = len(gs)
        needed = target * (n + 1) - sum(gs)
        color = grade_color(cur_avg)
        if needed > 10:
            lines.append(f"• {subj}: сейчас {color} {cur_avg:.2f}, цель {target}. Нужно ещё несколько оценок.")
        elif needed < 1:
            lines.append(f"• {subj}: сейчас {color} {cur_avg:.2f}, цель {target} уже достигнута! 🎉")
        else:
            lines.append(f"• {subj}: сейчас {color} {cur_avg:.2f}, цель {target}. Получи {needed:.1f} и выйдешь на цель.")
    return "\n".join(lines)

# ==========================================
# ПОСЛЕДНЯЯ СТРАНИЦА ЧЕТВЕРТИ
# ==========================================
def qfinal_menu(chat_id, grade_level, q):
    subjects = SUBJECTS_BY_GRADE.get(grade_level, [])
    rows = []
    for s_idx, subj in enumerate(subjects):
        rows.append([{"text": short_subject(subj), "callback_data": f"qfinalsubj_{q}_{s_idx}"}])
    rows.append([
        {"text": "1 чт", "callback_data": "qfinal_menu_1"},
        {"text": "2 чт", "callback_data": "qfinal_menu_2"},
        {"text": "3 чт", "callback_data": "qfinal_menu_3"},
        {"text": "4 чт", "callback_data": "qfinal_menu_4"}
    ])
    rows.append([{"text": "⬅ Назад к дневнику", "callback_data": "open_diary"}])
    return {"inline_keyboard": rows}

def qfinal_scores_list(chat_id, grade_level, q):
    acad = get_academic_year_start(datetime.date.today())
    last_day = get_quarter_last_school_day(q, acad).isoformat()
    subjects = SUBJECTS_BY_GRADE.get(grade_level, [])
    lines = [f"📄 Итоги {q} четверти (последний учебный день: {last_day})", ""]
    for subj in subjects:
        disp = cell_display(chat_id, subj, last_day)
        lines.append(f"• {subj}: {disp}")
    lines.append("")
    lines.append("📊 Средний балл по итогам:")
    total_vals = []
    for subj in subjects:
        cursor.execute(
            "SELECT grade FROM grades WHERE chat_id=? AND subject=? AND date=? AND mark_type='grade' AND grade IS NOT NULL",
            (chat_id, subj, last_day)
        )
        gs = [r[0] for r in cursor.fetchall()]
        if gs:
            a = sum(gs) / len(gs)
            total_vals.append(a)
            lines.append(f"• {subj}: {grade_color(a)} {a:.2f}")
        else:
            lines.append(f"• {subj}: ·")
    if total_vals:
        overall = sum(total_vals) / len(total_vals)
        lines.append("")
        lines.append(f"🎓 Общий средний: {grade_color(overall)} {overall:.2f}")
    return "\n".join(lines)

# ==========================================
# ОБРАБОТКА КНОПОК
# ==========================================
def handle_callback(cb):
    cb_id = cb["id"]
    chat_id = str(cb["message"]["chat"]["id"])
    message_id = cb["message"]["message_id"]
    data = cb.get("data", "")

    if data == "noop":
        answer_cb(cb_id)
        return

    prof = get_profile(chat_id)
    if not prof:
        answer_cb(cb_id, "Сначала напиши /start")
        return
    name, grade_level, state = prof

    if data.startswith("set_grade_"):
        new_grade = int(data.replace("set_grade_", ""))
        cursor.execute("UPDATE profiles SET grade=?, state='ready' WHERE chat_id=?", (new_grade, chat_id))
        conn.commit()
        answer_cb(cb_id, f"Класс {new_grade} сохранён!")
        ref_date = datetime.date.today()
        edit_message(chat_id, message_id,
                     diary_text(name, new_grade, ref_date, 0),
                     diary_keyboard(chat_id, new_grade, ref_date, 0))
        return

    if data == "open_diary":
        answer_cb(cb_id)
        ref_date = datetime.date.today()
        edit_message(chat_id, message_id,
                     diary_text(name, grade_level, ref_date, 0),
                     diary_keyboard(chat_id, grade_level, ref_date, 0))
        return

    if data.startswith("q_"):
        q = int(data.replace("q_", ""))
        answer_cb(cb_id, f"Открываю {q} четверть")
        ref_date = get_default_date_for_quarter(q)
        edit_message(chat_id, message_id,
                     diary_text(name, grade_level, ref_date, 0),
                     diary_keyboard(chat_id, grade_level, ref_date, 0))
        return

    if data.startswith("w_"):
        new_ref = datetime.date.fromisoformat(data.replace("w_", ""))
        answer_cb(cb_id)
        edit_message(chat_id, message_id,
                     diary_text(name, grade_level, new_ref, 0),
                     diary_keyboard(chat_id, grade_level, new_ref, 0))
        return

    if data.startswith("part_"):
        _, part_s, date_s = data.split("_")
        part_start = int(part_s)
        ref_date = datetime.date.fromisoformat(date_s)
        answer_cb(cb_id)
        edit_message(chat_id, message_id,
                     diary_text(name, grade_level, ref_date, part_start),
                     diary_keyboard(chat_id, grade_level, ref_date, part_start))
        return

    if data.startswith("qfinal_menu_"):
        q = int(data.replace("qfinal_menu_", ""))
        answer_cb(cb_id)
        edit_message(chat_id, message_id,
                     qfinal_scores_list(chat_id, grade_level, q),
                     qfinal_menu(chat_id, grade_level, q))
        return

    if data.startswith("qfinalsubj_"):
        _, q_s, s_idx_s = data.split("_")
        q = int(q_s)
        s_idx = int(s_idx_s)
        subjects = SUBJECTS_BY_GRADE.get(grade_level, [])
        subj = subjects[s_idx]
        acad = get_academic_year_start(datetime.date.today())
        last_day = get_quarter_last_school_day(q, acad)
        date_str = last_day.isoformat()

        rows = [
            [{"text": str(i), "callback_data": f"qfg_{q}_{s_idx}_{i}"} for i in range(1, 6)],
            [{"text": str(i), "callback_data": f"qfg_{q}_{s_idx}_{i}"} for i in range(6, 11)],
            [
                {"text": "✅ Зачёт", "callback_data": f"qfp_{q}_{s_idx}"},
                {"text": "❌ Незачёт", "callback_data": f"qfn_{q}_{s_idx}"}
            ],
            [{"text": "🗑 Очистить", "callback_data": f"qfc_{q}_{s_idx}"}],
            [{"text": "⬅ К итогам", "callback_data": f"qfinal_menu_{q}"}]
        ]
        answer_cb(cb_id)
        text = f"📄 {subj} | {q} четверть\nДата итога: {date_str}\nВыбери оценку или зачёт:"
        edit_message(chat_id, message_id, text, {"inline_keyboard": rows})
        return

    if data.startswith("qfg_"):
        _, q_s, s_idx_s, val_s = data.split("_")
        q = int(q_s)
        s_idx = int(s_idx_s)
        val = int(val_s)
        subjects = SUBJECTS_BY_GRADE.get(grade_level, [])
        subj = subjects[s_idx]
        acad = get_academic_year_start(datetime.date.today())
        date_str = get_quarter_last_school_day(q, acad).isoformat()
        cursor.execute(
            "INSERT INTO grades (chat_id, subject, grade, date, mark_type) VALUES (?, ?, ?, ?, 'grade')",
            (chat_id, subj, val, date_str)
        )
        conn.commit()
        answer_cb(cb_id, f"Итоговая {val} сохранена!")
        edit_message(chat_id, message_id,
                     qfinal_scores_list(chat_id, grade_level, q),
                     qfinal_menu(chat_id, grade_level, q))
        return

    if data.startswith("qfp_"):
        _, q_s, s_idx_s = data.split("_")
        q = int(q_s)
        s_idx = int(s_idx_s)
        subjects = SUBJECTS_BY_GRADE.get(grade_level, [])
        subj = subjects[s_idx]
        acad = get_academic_year_start(datetime.date.today())
        date_str = get_quarter_last_school_day(q, acad).isoformat()
        cursor.execute(
            "INSERT INTO grades (chat_id, subject, grade, date, mark_type) VALUES (?, ?, NULL, ?, 'pass')",
            (chat_id, subj, date_str)
        )
        conn.commit()
        answer_cb(cb_id, "Зачёт сохранён!")
        edit_message(chat_id, message_id,
                     qfinal_scores_list(chat_id, grade_level, q),
                     qfinal_menu(chat_id, grade_level, q))
        return

    if data.startswith("qfn_"):
        _, q_s, s_idx_s = data.split("_")
        q = int(q_s)
        s_idx = int(s_idx_s)
        subjects = SUBJECTS_BY_GRADE.get(grade_level, [])
        subj = subjects[s_idx]
        acad = get_academic_year_start(datetime.date.today())
        date_str = get_quarter_last_school_day(q, acad).isoformat()
        cursor.execute(
            "INSERT INTO grades (chat_id, subject, grade, date, mark_type) VALUES (?, ?, NULL, ?, 'fail')",
            (chat_id, subj, date_str)
        )
        conn.commit()
        answer_cb(cb_id, "Незачёт сохранён!")
        edit_message(chat_id, message_id,
                     qfinal_scores_list(chat_id, grade_level, q),
                     qfinal_menu(chat_id, grade_level, q))
        return

    if data.startswith("qfc_"):
        _, q_s, s_idx_s = data.split("_")
        q = int(q_s)
        s_idx = int(s_idx_s)
        subjects = SUBJECTS_BY_GRADE.get(grade_level, [])
        subj = subjects[s_idx]
        acad = get_academic_year_start(datetime.date.today())
        date_str = get_quarter_last_school_day(q, acad).isoformat()
        cursor.execute("DELETE FROM grades WHERE chat_id=? AND subject=? AND date=?", (chat_id, subj, date_str))
        conn.commit()
        answer_cb(cb_id, "Очищено!")
        edit_message(chat_id, message_id,
                     qfinal_scores_list(chat_id, grade_level, q),
                     qfinal_menu(chat_id, grade_level, q))
        return

    if data.startswith("cell_"):
        parts = data.split("_")
        s_idx = int(parts[1])
        date_str = parts[2]
        part_start = int(parts[3]) if len(parts) > 3 else 0
        subjects = SUBJECTS_BY_GRADE.get(grade_level, [])
        if s_idx >= len(subjects):
            answer_cb(cb_id)
            return
        d_check = datetime.date.fromisoformat(date_str)
        if not date_is_allowed(d_check):
            answer_cb(cb_id, "В этот день оценку ставить нельзя (выходной или вне четверти).")
            return

        subj = subjects[s_idx]
        date_disp = d_check.strftime("%d.%m")

        rows = [
            [{"text": str(i), "callback_data": f"setg_{s_idx}_{date_str}_{i}_{part_start}"} for i in range(1, 6)],
            [{"text": str(i), "callback_data": f"setg_{s_idx}_{date_str}_{i}_{part_start}"} for i in range(6, 11)],
            [
                {"text": "✅ Зачёт (З)", "callback_data": f"setpass_{s_idx}_{date_str}_{part_start}"},
                {"text": "❌ Незачёт (НЗ)", "callback_data": f"setfail_{s_idx}_{date_str}_{part_start}"}
            ],
            [{"text": "🗑 Очистить день", "callback_data": f"delcell_{s_idx}_{date_str}_{part_start}"}],
            [{"text": "⬅ Назад к дневнику", "callback_data": f"back_{date_str}_{part_start}"}]
        ]
        answer_cb(cb_id)
        text = f"✏️ Предмет: {subj}\n📅 Дата: {date_disp}\nВыбери оценку, зачёт/незачёт или очисти:"
        edit_message(chat_id, message_id, text, {"inline_keyboard": rows})
        return

    if data.startswith("setg_"):
        parts = data.split("_")
        s_idx = int(parts[1])
        date_str = parts[2]
        val = int(parts[3])
        part_start = int(parts[4]) if len(parts) > 4 else 0
        d_check = datetime.date.fromisoformat(date_str)
        if not date_is_allowed(d_check):
            answer_cb(cb_id, "В этот день оценку ставить нельзя.")
            return
        subjects = SUBJECTS_BY_GRADE.get(grade_level, [])
        subj = subjects[s_idx]
        cursor.execute(
            "INSERT INTO grades (chat_id, subject, grade, date, mark_type) VALUES (?, ?, ?, ?, 'grade')",
            (chat_id, subj, val, date_str)
        )
        conn.commit()
        answer_cb(cb_id, f"Оценка {val} поставлена!")
        ref_date = d_check
        edit_message(chat_id, message_id,
                     diary_text(name, grade_level, ref_date, part_start),
                     diary_keyboard(chat_id, grade_level, ref_date, part_start))
        return

    if data.startswith("setpass_"):
        parts = data.split("_")
        s_idx = int(parts[1])
        date_str = parts[2]
        part_start = int(parts[3]) if len(parts) > 3 else 0
        d_check = datetime.date.fromisoformat(date_str)
        if not date_is_allowed(d_check):
            answer_cb(cb_id, "В этот день оценку ставить нельзя.")
            return
        subjects = SUBJECTS_BY_GRADE.get(grade_level, [])
        subj = subjects[s_idx]
        cursor.execute(
            "INSERT INTO grades (chat_id, subject, grade, date, mark_type) VALUES (?, ?, NULL, ?, 'pass')",
            (chat_id, subj, date_str)
        )
        conn.commit()
        answer_cb(cb_id, "Зачёт поставлен!")
        ref_date = d_check
        edit_message(chat_id, message_id,
                     diary_text(name, grade_level, ref_date, part_start),
                     diary_keyboard(chat_id, grade_level, ref_date, part_start))
        return

    if data.startswith("setfail_"):
        parts = data.split("_")
        s_idx = int(parts[1])
        date_str = parts[2]
        part_start = int(parts[3]) if len(parts) > 3 else 0
        d_check = datetime.date.fromisoformat(date_str)
        if not date_is_allowed(d_check):
            answer_cb(cb_id, "В этот день оценку ставить нельзя.")
            return
        subjects = SUBJECTS_BY_GRADE.get(grade_level, [])
        subj = subjects[s_idx]
        cursor.execute(
            "INSERT INTO grades (chat_id, subject, grade, date, mark_type) VALUES (?, ?, NULL, ?, 'fail')",
            (chat_id, subj, date_str)
        )
        conn.commit()
        answer_cb(cb_id, "Незачёт поставлен!")
        ref_date = d_check
        edit_message(chat_id, message_id,
                     diary_text(name, grade_level, ref_date, part_start),
                     diary_keyboard(chat_id, grade_level, ref_date, part_start))
        return

    if data.startswith("delcell_"):
        parts = data.split("_")
        s_idx = int(parts[1])
        date_str = parts[2]
        part_start = int(parts[3]) if len(parts) > 3 else 0
        subjects = SUBJECTS_BY_GRADE.get(grade_level, [])
        subj = subjects[s_idx]
        cursor.execute("DELETE FROM grades WHERE chat_id=? AND subject=? AND date=?", (chat_id, subj, date_str))
        conn.commit()
        answer_cb(cb_id, "Очищено!")
        ref_date = datetime.date.fromisoformat(date_str)
        edit_message(chat_id, message_id,
                     diary_text(name, grade_level, ref_date, part_start),
                     diary_keyboard(chat_id, grade_level, ref_date, part_start))
        return

    if data.startswith("back_"):
        parts = data.split("_")
        date_str = parts[1]
        part_start = int(parts[2]) if len(parts) > 2 else 0
        answer_cb(cb_id)
        ref_date = datetime.date.fromisoformat(date_str)
        edit_message(chat_id, message_id,
                     diary_text(name, grade_level, ref_date, part_start),
                     diary_keyboard(chat_id, grade_level, ref_date, part_start))
        return

    if data == "menu_stats":
        answer_cb(cb_id)
        send_message(chat_id, build_stats(chat_id))
        return

    if data == "menu_subjects":
        answer_cb(cb_id)
        cursor.execute("""
            SELECT subject, AVG(grade), COUNT(*) FROM grades
            WHERE chat_id=? AND mark_type='grade' AND grade IS NOT NULL
            GROUP BY subject ORDER BY subject
        """, (chat_id,))
        rows = cursor.fetchall()
        if not rows:
            send_message(chat_id, "📭 Оценок пока нет.")
            return
        ans = "📚 Средний балл по предметам:\n\n"
        for subj, avg_g, cnt in rows:
            ans += f"• {subj}: {grade_color(avg_g)} {avg_g:.2f} (оценок: {cnt})\n"
        send_message(chat_id, ans)
        return

    if data == "menu_profile":
        answer_cb(cb_id)
        send_message(chat_id, f"👤 Имя: {name}\n🎓 Класс: {grade_level}\n\nЧтобы изменить имя или класс, напиши /reset")
        return

    answer_cb(cb_id)

# ==========================================
# ОБРАБОТКА СООБЩЕНИЙ
# ==========================================
def handle_message(msg):
    chat_id = str(msg["chat"]["id"])
    text = msg.get("text", "").strip()

    if "document" in msg:
        doc = msg["document"]
        if doc.get("mime_type") == "application/pdf" or doc.get("file_name", "").lower().endswith(".pdf"):
            send_message(chat_id, "📄 Читаю PDF и переношу оценки...")
            try:
                file_id = doc["file_id"]
                file_info = api_call("getFile", {"file_id": file_id})
                file_path = file_info["result"]["file_path"]
                file_bytes = requests.get(FILE_URL + file_path, timeout=30).content
                results, err = parse_pdf_diary(file_bytes)
                if err:
                    send_message(chat_id, f"❌ {err}")
                    return
                count = 0
                for subj_raw, val, date_str, mark_type in results:
                    subj = subj_raw
                    cursor.execute(
                        "INSERT INTO grades (chat_id, subject, grade, date, mark_type) VALUES (?, ?, ?, ?, ?)",
                        (chat_id, subj, val, date_str, mark_type)
                    )
                    count += 1
                conn.commit()
                send_message(chat_id, f"✅ Перенесено оценок из PDF: {count}")
            except Exception as e:
                send_message(chat_id, f"❌ Ошибка при обработке PDF: {e}")
        else:
            send_message(chat_id, "Пожалуйста, пришли PDF-файл дневника.")
        return

    if not text:
        return

    prof = get_profile(chat_id)

    if text == "/start":
        cursor.execute("DELETE FROM profiles WHERE chat_id=?", (chat_id,))
        conn.commit()
        cursor.execute("INSERT INTO profiles (chat_id, name, grade, state) VALUES (?, '', 0, 'waiting_name')", (chat_id,))
        conn.commit()
        send_message(chat_id, "👋 Привет! Давай познакомимся.\nКак тебя зовут?")
        return

    if text == "/help":
        send_message(chat_id,
            "📚 Трекер учёбы\n\n"
            "/diary — электронный дневник\n"
            "/stats — статистика и сравнение\n"
            "/subjects — средний балл по предметам\n"
            "/last — последние 5 записей\n"
            "/undo — удалить последнюю запись\n"
            "/reset — заново указать имя и класс\n"
            "/goal Предмет Оценка — поставить цель\n"
            "/goals — цели и расчёт итоговой\n"
            "/cleanup — удалить мусор из базы\n\n"
            "📄 Или просто пришли PDF дневника — бот сам перенесёт оценки."
        )
        return

    if text == "/reset":
        cursor.execute("UPDATE profiles SET state='waiting_name' WHERE chat_id=?", (chat_id,))
        conn.commit()
        send_message(chat_id, "Хорошо, давай заново. Как тебя зовут?")
        return

    if text == "/cleanup":
        cursor.execute("""
            DELETE FROM grades
            WHERE chat_id=? AND (
                subject = '' OR
                subject LIKE 'Стр%' OR
                subject LIKE 'стр%' OR
                subject IN ('Англ','Бел','Информ','Матем','Рус','Физ','С')
            )
        """, (chat_id,))
        removed = cursor.rowcount
        conn.commit()
        send_message(chat_id, f"🧹 Удалено мусорных записей: {removed}")
        return

    if text.startswith("/goal"):
        parts = text.split()
        if len(parts) < 3:
            send_message(chat_id, "Напиши так: /goal Математика 9")
            return
        subj = " ".join(parts[1:-1]).capitalize()
        try:
            target = float(parts[-1].replace(",", "."))
            if target < 1 or target > 10:
                send_message(chat_id, "❌ Цель должна быть от 1 до 10.")
                return
        except ValueError:
            send_message(chat_id, "❌ Цель должна быть числом (например, 9 или 8.5).")
            return
        set_goal(chat_id, subj, target)
        send_message(chat_id, f"🎯 Цель по «{subj}»: {target}")
        return

    if text == "/goals":
        if prof is None:
            send_message(chat_id, "Сначала напиши /start")
            return
        name, grade_level, state = prof
        send_message(chat_id, build_goals(chat_id, grade_level))
        return

    if prof is None or prof[2] == 'waiting_name':
        name = text[:30]
        cursor.execute("""
            INSERT INTO profiles (chat_id, name, grade, state) VALUES (?, ?, 0, 'waiting_grade')
            ON CONFLICT(chat_id) DO UPDATE SET name=?, state='waiting_grade'
        """, (chat_id, name, name))
        conn.commit()
        send_message(chat_id, f"Приятно познакомиться, {name}! В каком ты классе?")
        show_grade_buttons(chat_id)
        return

    if prof[2] == 'waiting_grade':
        show_grade_buttons(chat_id)
        return

    name, grade_level, state = prof

    if text == "/diary":
        ref_date = datetime.date.today()
        send_message(chat_id,
                     diary_text(name, grade_level, ref_date, 0),
                     diary_keyboard(chat_id, grade_level, ref_date, 0))
        return

    if text == "/stats":
        send_message(chat_id, build_stats(chat_id))
        return

    if text == "/subjects":
        cursor.execute("""
            SELECT subject, AVG(grade), COUNT(*) FROM grades
            WHERE chat_id=? AND mark_type='grade' AND grade IS NOT NULL
            GROUP BY subject ORDER BY subject
        """, (chat_id,))
        rows = cursor.fetchall()
        if not rows:
            send_message(chat_id, "📭 Оценок пока нет.")
            return
        ans = "📚 Средний балл по предметам:\n\n"
        for subj, avg_g, cnt in rows:
            ans += f"• {subj}: {grade_color(avg_g)} {avg_g:.2f} (оценок: {cnt})\n"
        send_message(chat_id, ans)
        return

    if text == "/last":
        cursor.execute("SELECT id, subject, grade, date, mark_type FROM grades WHERE chat_id=? ORDER BY id DESC LIMIT 5", (chat_id,))
        rows = cursor.fetchall()
        if not rows:
            send_message(chat_id, "📭 Оценок пока нет.")
            return
        ans = "🕒 Последние 5 записей:\n\n"
        for gid, subj, g, d, mt in rows:
            if mt == 'pass':
                val_txt = "З"
            elif mt == 'fail':
                val_txt = "НЗ"
            else:
                val_txt = format_grade(g) if g is not None else "—"
            ans += f"#{gid} {subj}: {val_txt} ({d})\n"
        send_message(chat_id, ans)
        return

    if text == "/undo":
        cursor.execute("SELECT id, subject, grade, mark_type FROM grades WHERE chat_id=? ORDER BY id DESC LIMIT 1", (chat_id,))
        row = cursor.fetchone()
        if not row:
            send_message(chat_id, "Нечего удалять.")
            return
        gid, subj, g, mt = row
        cursor.execute("DELETE FROM grades WHERE id=?", (gid,))
        conn.commit()
        if mt == 'pass':
            val_txt = "З"
        elif mt == 'fail':
            val_txt = "НЗ"
        else:
            val_txt = format_grade(g) if g is not None else "—"
        send_message(chat_id, f"🗑 Удалена последняя запись: {subj} — {val_txt}")
        return

    if text.startswith("/add"):
        parts = text.split()
        if len(parts) < 3:
            send_message(chat_id, "Для сетки нажми /diary.\nИли текстом: /add Алгебра 9\nДля двух слов: /add Русский_язык 10")
            return
        subject = parts[1].replace("_", " ").capitalize()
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
        cursor.execute("INSERT INTO grades (chat_id, subject, grade, date, mark_type) VALUES (?, ?, ?, ?, 'grade')",
                       (chat_id, subject, grade, date_str))
        conn.commit()
        send_message(chat_id, f"✅ Добавлено: {subject} — {grade} ({date_str})")
        return

    send_message(chat_id, "Не понял команду. Напиши /diary или /help.")

def show_grade_buttons(chat_id):
    rows = []
    row = []
    for g in range(3, 12):
        row.append({"text": str(g), "callback_data": f"set_grade_{g}"})
        if len(row) == 5:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    send_message(chat_id, "Выбери свой класс:", {"inline_keyboard": rows})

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
# САМОПИНГ ДЛЯ RENDER
# ==========================================
def self_ping():
    app_url = os.environ.get("RENDER_EXTERNAL_URL")
    if not app_url:
        print("RENDER_EXTERNAL_URL не задан — самопинг отключён.")
        return
    while True:
        try:
            with urllib.request.urlopen(app_url, timeout=10) as resp:
                print(f"🔄 Самопинг: {resp.status}")
        except Exception as e:
            print(f"⚠️ Самопинг не удался: {e}")
        time.sleep(600)

threading.Thread(target=self_ping, daemon=True).start()

# ==========================================
# ЗАПУСК БОТА
# ==========================================
print("🚀 Трекер учёбы (Электронный дневник v9 — cleanup/goals) запущен...")
last_update_id = 0

while True:
    try:
        res = api_call("getUpdates", {
            "offset": last_update_id + 1,
            "timeout": 25,
            "allowed_updates": ["message", "callback_query"]
        })
        for update in res.get("result", []):
            last_update_id = update["update_id"]
            try:
                if "message" in update:
                    handle_message(update["message"])
                elif "callback_query" in update:
                    handle_callback(update["callback_query"])
            except Exception as e:
                print("Ошибка обработки update:", e)
    except Exception as e:
        print("Ошибка getUpdates:", e)
        time.sleep(3)
