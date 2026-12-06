import os
import sqlite3
from functools import wraps

import httpx
from quart import Quart, request, jsonify, session, send_from_directory
from werkzeug.security import generate_password_hash, check_password_hash
import uvicorn
from content import SUBJECTS

BASE = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.environ.get("EDU_DB", os.path.join(BASE, "edu.db"))
STATIC_DIR = os.path.join(BASE, "static")

PASS_LESSON = 0.66   # dərs quizi üçün keçid həddi
PASS_EXAM = 0.60     # yekun imtahan üçün keçid həddi

GEMINI_KEY = os.environ.get("GEMINI_API_KEY")
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")

app = Quart(__name__, static_folder=STATIC_DIR, static_url_path="/static")
app.secret_key = os.environ.get("EDU_SECRET", "dev-only-change-me")


# ---------------------------------------------------------------- database

def q(sql, args=(), one=False):
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(sql, args).fetchall()
        conn.commit()
        if one:
            return rows[0] if rows else None
        return rows
    finally:
        conn.close()


def init_db():
    conn = sqlite3.connect(DB_PATH)
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            name TEXT NOT NULL,
            password_hash TEXT NOT NULL,
            last_lesson TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS lesson_progress (
            user_id INTEGER NOT NULL,
            lesson_id TEXT NOT NULL,
            score INTEGER NOT NULL,
            total INTEGER NOT NULL,
            passed INTEGER NOT NULL,
            PRIMARY KEY (user_id, lesson_id)
        );
        CREATE TABLE IF NOT EXISTS exam_results (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            subject TEXT NOT NULL,
            score INTEGER NOT NULL,
            total INTEGER NOT NULL,
            taken_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
    """)
    conn.commit()
    conn.close()


init_db()


# ---------------------------------------------------------------- helpers

def find_lesson(lesson_id):
    """Dərsi və onun fənn/sıra məlumatını qaytarır."""
    for sid, subject in SUBJECTS.items():
        for index, lesson in enumerate(subject["lessons"]):
            if lesson["id"] == lesson_id:
                return sid, index, lesson
    return None


def passed_lessons(uid):
    rows = q("SELECT lesson_id FROM lesson_progress WHERE user_id=? AND passed=1", (uid,))
    return {r["lesson_id"] for r in rows}


def best_exam_ratios(uid):
    rows = q("""SELECT subject, MAX(CAST(score AS REAL) / total) AS best
                FROM exam_results WHERE user_id=? GROUP BY subject""", (uid,))
    return {r["subject"]: r["best"] for r in rows}


def login_required(fn):
    @wraps(fn)
    async def wrapper(*args, **kwargs):
        if not session.get("uid"):
            return jsonify(error="Giriş tələb olunur"), 401
        return await fn(*args, **kwargs)
    return wrapper


def strip_answers(questions):
    return [{"q": item["q"], "options": item["options"]} for item in questions]


# ---------------------------------------------------------------- pages

@app.route("/")
async def index():
    return await send_from_directory(STATIC_DIR, "index.html")


# ---------------------------------------------------------------- auth

@app.route("/api/register", methods=["POST"])
async def register():
    data = await request.get_json(silent=True) or {}
    name = (data.get("name") or "").strip()
    username = (data.get("username") or "").strip().lower()
    password = data.get("password") or ""

    if not name or not username or len(password) < 6:
        return jsonify(error="Ad, istifadəçi adı və ən azı 6 simvollu şifrə tələb olunur"), 400
    if q("SELECT id FROM users WHERE username=?", (username,), one=True):
        return jsonify(error="Bu istifadəçi adı artıq mövcuddur"), 409

    q("INSERT INTO users (username, name, password_hash) VALUES (?, ?, ?)",
      (username, name, generate_password_hash(password)))
    user = q("SELECT id FROM users WHERE username=?", (username,), one=True)
    session["uid"] = user["id"]
    return jsonify(ok=True)


@app.route("/api/login", methods=["POST"])
async def login():
    data = await request.get_json(silent=True) or {}
    username = (data.get("username") or "").strip().lower()
    password = data.get("password") or ""

    user = q("SELECT * FROM users WHERE username=?", (username,), one=True)
    if not user or not check_password_hash(user["password_hash"], password):
        return jsonify(error="İstifadəçi adı və ya şifrə yanlışdır"), 401

    session["uid"] = user["id"]
    return jsonify(ok=True)


@app.route("/api/logout", methods=["POST"])
async def logout():
    session.clear()
    return jsonify(ok=True)


@app.route("/api/me")
@login_required
async def me():
    user = q("SELECT id, username, name FROM users WHERE id=?", (session["uid"],), one=True)
    if not user:
        session.clear()
        return jsonify(error="Giriş tələb olunur"), 401
    return jsonify(user={"id": user["id"], "username": user["username"], "name": user["name"]})


# ---------------------------------------------------------------- dashboard

@app.route("/api/subjects")
@login_required
async def subjects():
    uid = session["uid"]
    done = passed_lessons(uid)
    exam_best = best_exam_ratios(uid)
    user = q("SELECT last_lesson FROM users WHERE id=?", (uid,), one=True)

    result = []
    for sid, subject in SUBJECTS.items():
        lessons = []
        previous_done = True
        for lesson in subject["lessons"]:
            is_done = lesson["id"] in done
            lessons.append({
                "id": lesson["id"],
                "title": lesson["title"],
                "done": is_done,
                "locked": not previous_done,
            })
            previous_done = is_done

        all_lessons_done = all(l["done"] for l in lessons)
        best = exam_best.get(sid)
        result.append({
            "id": sid,
            "title": subject["title"],
            "lessons": lessons,
            "exam": {
                "unlocked": all_lessons_done,
                "best": best,
                "passed": best is not None and best >= PASS_EXAM,
            },
        })

    # Qaldığı yeri tap: son baxılan dərs (hələ açıq və keçilməyibsə), yoxsa ilk açıq keçilməmiş dərs, yoxsa imtahan
    resume = None
    candidates = [(s, l) for s in result for l in s["lessons"] if not l["done"] and not l["locked"]]
    if user and user["last_lesson"]:
        match = next(((s, l) for s, l in candidates if l["id"] == user["last_lesson"]), None)
        if match:
            resume = {"type": "lesson", "id": match[1]["id"],
                      "title": f"{match[0]['title']}: {match[1]['title']}"}
    if not resume and candidates:
        s, l = candidates[0]
        resume = {"type": "lesson", "id": l["id"], "title": f"{s['title']}: {l['title']}"}
    if not resume:
        for s in result:
            if s["exam"]["unlocked"] and not s["exam"]["passed"]:
                resume = {"type": "exam", "subject": s["id"], "title": f"{s['title']} imtahanı"}
                break

    return jsonify(subjects=result, resume=resume)


# ---------------------------------------------------------------- lessons

@app.route("/api/lessons/<lesson_id>")
@login_required
async def get_lesson(lesson_id):
    found = find_lesson(lesson_id)
    if not found:
        return jsonify(error="Dərs tapılmadı"), 404
    sid, index, lesson = found

    done = passed_lessons(session["uid"])
    if index > 0 and SUBJECTS[sid]["lessons"][index - 1]["id"] not in done:
        return jsonify(error="Bu dərs hələ açılmayıb. Əvvəlki dərsi keçin."), 403

    q("UPDATE users SET last_lesson=? WHERE id=?", (lesson_id, session["uid"]))
    return jsonify(
        id=lesson["id"],
        subject=SUBJECTS[sid]["title"],
        title=lesson["title"],
        sections=lesson["sections"],
        quiz=strip_answers(lesson["quiz"]),
        passed=lesson_id in done,
    )


@app.route("/api/lessons/<lesson_id>/quiz", methods=["POST"])
@login_required
async def submit_lesson_quiz(lesson_id):
    found = find_lesson(lesson_id)
    if not found:
        return jsonify(error="Dərs tapılmadı"), 404
    _, _, lesson = found

    data = await request.get_json(silent=True) or {}
    answers = data.get("answers") or []
    questions = lesson["quiz"]
    if len(answers) != len(questions):
        return jsonify(error="Bütün sualları cavablandırın"), 400

    review = []
    score = 0
    for question, chosen in zip(questions, answers):
        correct = chosen == question["answer"]
        score += int(correct)
        review.append({"correct": correct, "answer": question["answer"],
                       "explanation": question["explanation"]})

    total = len(questions)
    passed = score / total >= PASS_LESSON

    # Ən yaxşı nəticəni saxla; dərs bir dəfə keçilibsə, sonrakı cəhdlərdə də keçilmiş qalır
    uid = session["uid"]
    prev = q("SELECT score, total, passed FROM lesson_progress WHERE user_id=? AND lesson_id=?",
             (uid, lesson_id), one=True)
    ratio = score / total
    keep_prev = bool(prev) and prev["score"] / prev["total"] >= ratio
    best_score, best_total = (prev["score"], prev["total"]) if keep_prev else (score, total)
    was_passed = bool(prev and prev["passed"])
    is_passed = passed or was_passed

    q("INSERT OR REPLACE INTO lesson_progress (user_id, lesson_id, score, total, passed) VALUES (?,?,?,?,?)",
      (uid, lesson_id, best_score, best_total, int(is_passed)))

    return jsonify(score=score, total=total, passed=passed, review=review)


# ---------------------------------------------------------------- final exam

@app.route("/api/exam/<subject_id>")
@login_required
async def get_exam(subject_id):
    subject = SUBJECTS.get(subject_id)
    if not subject:
        return jsonify(error="Fənn tapılmadı"), 404

    done = passed_lessons(session["uid"])
    if not all(l["id"] in done for l in subject["lessons"]):
        return jsonify(error="İmtahan bütün dərslər keçildikdən sonra açılır"), 403

    return jsonify(subject=subject["title"], questions=strip_answers(subject["exam"]))


@app.route("/api/exam/<subject_id>", methods=["POST"])
@login_required
async def submit_exam(subject_id):
    subject = SUBJECTS.get(subject_id)
    if not subject:
        return jsonify(error="Fənn tapılmadı"), 404

    done = passed_lessons(session["uid"])
    if not all(l["id"] in done for l in subject["lessons"]):
        return jsonify(error="İmtahan bütün dərslər keçildikdən sonra açılır"), 403

    data = await request.get_json(silent=True) or {}
    answers = data.get("answers") or []
    questions = subject["exam"]
    if len(answers) != len(questions):
        return jsonify(error="Bütün sualları cavablandırın"), 400

    review = []
    score = 0
    for question, chosen in zip(questions, answers):
        correct = chosen == question["answer"]
        score += int(correct)
        review.append({"correct": correct, "answer": question["answer"],
                       "explanation": question["explanation"]})

    total = len(questions)
    passed = score / total >= PASS_EXAM
    q("INSERT INTO exam_results (user_id, subject, score, total) VALUES (?,?,?,?)",
      (session["uid"], subject_id, score, total))

    return jsonify(score=score, total=total, passed=passed, review=review)


# ---------------------------------------------------------------- AI feedback

async def call_gemini(prompt):
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent"
    async with httpx.AsyncClient(timeout=30) as client:
        response = await client.post(
            url,
            headers={
                "x-goog-api-key": GEMINI_KEY,
                "Content-Type": "application/json",
            },
            json={
                "contents": [{"role": "user", "parts": [{"text": prompt}]}],
                "generationConfig": {
                    "maxOutputTokens": 1500,  # 2.5 modellərində düşüncə tokenləri də bu limitə daxildir
                    "temperature": 0.4,
                },
            },
        )
        response.raise_for_status()
        data = response.json()

    parts = data["candidates"][0]["content"]["parts"]
    return "".join(part.get("text", "") for part in parts).strip()

@app.route("/api/ai/feedback", methods=["POST"])
@login_required
async def ai_feedback():
    """
    Şagirdin səhv cavablarına AI müəllim izahı verir.
    ANTHROPIC_API_KEY yoxdursa və ya API xəta verərsə, sadə izah qaytarılır.
    """
    data = await request.get_json(silent=True) or {}
    subject_title = (SUBJECTS.get(data.get("subject")) or {}).get("title", "fənn")
    mistakes = (data.get("mistakes") or [])[:10]
    if not mistakes:
        return jsonify(error="Səhv cavab tapılmadı"), 400

    fallback = "\n\n".join(
        f"• {str(m.get('question', ''))[:300]}\n  {str(m.get('explanation', ''))[:400]}"
        for m in mistakes
    )

    if not GEMINI_KEY:
        return jsonify(feedback=fallback, ai=False)

    items = []
    for m in mistakes:
        items.append(
            f"- Sual: {str(m.get('question', ''))[:300]}\n"
            f"  Şagirdin cavabı: {str(m.get('chosen', ''))[:200]}\n"
            f"  Düzgün cavab: {str(m.get('correct', ''))[:200]}\n"
            f"  Qısa izah: {str(m.get('explanation', ''))[:400]}"
        )
    prompt = (
        f"Sən buraxılış imtahanına hazırlaşan orta məktəb şagirdinə kömək edən müəllimsən. "
        f"Fənn: {subject_title}.\n"
        "Aşağıdakı səhv cavablar üçün Azərbaycan dilində qısa və sadə izah yaz. "
        "Hər səhv üçün: səhvin səbəbini, düzgün qaydanı və bir qısa nümunəni göstər. "
        "Sonda 2 cümlə ilə nəyi təkrar etməyi məsləhət gördüyünü yaz. "
        "Şagirdə nəzakətlə və həvəsləndirici şəkildə yaz.\n\n"
        + "\n".join(items)
    )

    try:
        text = await call_gemini(prompt)
        return jsonify(feedback=text or fallback, ai=bool(text))
    except Exception:
        app.logger.exception("Gemini izahı alınmadı, sadə izah göstərilir")
        return jsonify(feedback=fallback, ai=False)


if __name__ == "__main__":
    uvicorn.run(app,port=8000)
