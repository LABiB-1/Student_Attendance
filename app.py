import csv
import os
import re
import secrets
import sqlite3
from functools import wraps
from io import BytesIO, StringIO
from pathlib import Path
from urllib.parse import urlsplit

import click
import qrcode
from flask import (
    Flask, abort, flash, g, make_response, redirect, render_template, request,
    send_file, session, url_for,
)
from qrcode.image.svg import SvgPathFillImage

app = Flask(__name__, instance_relative_config=True)
app.config.from_mapping(
    SECRET_KEY=secrets.token_hex(32),
    TEACHER_PASSCODE=None,
    SESSION_COOKIE_SAMESITE="Lax",
    MAX_CONTENT_LENGTH=16_384,
)
app.config.from_pyfile("config.py", silent=True)
app.config.from_prefixed_env()


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(Path(app.instance_path) / "attendance.sqlite3")
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


@app.teardown_appcontext
def close_db(_error):
    db = g.pop("db", None)
    if db is not None:
        db.close()


with app.app_context():
    Path(app.instance_path).mkdir(parents=True, exist_ok=True)
    db = get_db()
    with app.open_resource("schema.sql") as schema:
        db.executescript(schema.read().decode("utf-8"))
    with db:
        db.execute("BEGIN IMMEDIATE")
        # Earlier versions used the same database without these columns.
        if "archived_at" not in {column["name"] for column in db.execute("PRAGMA table_info(students)")}:
            db.execute("ALTER TABLE students ADD COLUMN archived_at TEXT")
        if "title" not in {column["name"] for column in db.execute("PRAGMA table_info(sessions)")}:
            db.execute("ALTER TABLE sessions ADD COLUMN title TEXT NOT NULL DEFAULT 'Class attendance'")


@app.cli.command("setup")
def setup():
    """Create a local teacher passcode and session secret."""
    config = Path(app.instance_path) / "config.py"
    try:
        descriptor = os.open(config, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        click.echo(f"Teacher access is already set up. Open {config} to view the passcode.")
        return

    with os.fdopen(descriptor, "w", encoding="utf-8") as file:
        file.write(f"TEACHER_PASSCODE = {secrets.token_urlsafe(12)!r}\n")
        file.write(f"SECRET_KEY = {secrets.token_hex(32)!r}\n")

    click.echo(f"Teacher access is ready. Open {config} to view the passcode.")


@app.template_global()
def csrf_token():
    if "csrf_token" not in session:
        session["csrf_token"] = secrets.token_urlsafe(32)
    return session["csrf_token"]


@app.before_request
def verify_form_token():
    if request.method == "POST":
        expected = session.get("csrf_token", "")
        submitted = request.form.get("csrf_token", "")
        if not expected or not secrets.compare_digest(expected.encode(), submitted.encode()):
            abort(400, "This form has expired. Go back, reload the page, and try again.")


def teacher_required(view):
    @wraps(view)
    def protected(*args, **kwargs):
        if not session.get("teacher"):
            return redirect(url_for("login"), code=303)
        response = make_response(view(*args, **kwargs))
        response.cache_control.no_store = True
        return response

    return protected


@app.route("/", methods=["GET", "POST"])
def home():
    if request.method == "GET":
        code = request.args.get("code", "").strip().upper()
        return render_template("index.html", code=code if re.fullmatch(r"[0-9A-F]{8}", code) else "")

    code = request.form.get("code", "").strip().upper()
    student_id = request.form.get("student_id", "").strip().upper()
    db = get_db()

    with db:
        # Serialize submission with closing the session.
        db.execute("BEGIN IMMEDIATE")
        attendance_session = db.execute(
            "SELECT id, closed_at FROM sessions WHERE code = ?", (code,)
        ).fetchone()
        if attendance_session is None:
            error = "Session code not found. Check the code with your teacher."
        elif attendance_session["closed_at"] is not None:
            error = "This session has ended."
        elif db.execute(
            "SELECT 1 FROM students WHERE student_id = ? AND archived_at IS NULL", (student_id,)
        ).fetchone() is None:
            error = "Student ID not found on the class roster."
        else:
            saved = db.execute(
                """
                INSERT INTO attendance (session_id, student_id) VALUES (?, ?)
                ON CONFLICT (session_id, student_id) DO NOTHING
                """,
                (attendance_session["id"], student_id),
            )
            if saved.rowcount:
                flash("Attendance recorded.", "success")
                return redirect(url_for("home"), code=303)
            error = "Attendance was already recorded for this student in this session."

    return render_template("index.html", error=error, code=code, student_id=student_id), 400


@app.route("/teacher/login", methods=["GET", "POST"])
def login():
    if session.get("teacher"):
        return redirect(url_for("dashboard"), code=303)

    if request.method == "POST":
        passcode = app.config["TEACHER_PASSCODE"]
        if not passcode:
            return render_template("login.html", error="Teacher access has not been set up."), 503
        submitted = request.form.get("passcode", "").strip()
        if not secrets.compare_digest(passcode.encode(), submitted.encode()):
            return render_template("login.html", error="The teacher passcode is incorrect."), 401

        session.clear()
        session["teacher"] = True
        return redirect(url_for("dashboard"), code=303)

    return render_template("login.html")


@app.post("/teacher/logout")
@teacher_required
def logout():
    session.clear()
    return redirect(url_for("home"), code=303)


def session_by_id(session_id):
    row = get_db().execute(
        "SELECT id, code, title, started_at, closed_at FROM sessions WHERE id = ?", (session_id,)
    ).fetchone()
    if row is None:
        abort(404)
    return row


def attendance_records(session_id):
    return get_db().execute(
        """
        SELECT students.student_id, students.name, students.department, attendance.submitted_at
        FROM attendance JOIN students USING (student_id)
        WHERE session_id = ?
        ORDER BY attendance.submitted_at, students.student_id
        """,
        (session_id,),
    ).fetchall()


def checkin_url(code):
    origin = app.config.get("ATTENDANCE_PUBLIC_URL") or request.host_url
    return origin.rstrip("/") + url_for("home", code=code)


@app.get("/teacher")
@teacher_required
def dashboard():
    latest = get_db().execute(
        "SELECT id, code, title, started_at, closed_at FROM sessions ORDER BY id DESC LIMIT 1"
    ).fetchone()
    active = latest is not None and latest["closed_at"] is None
    records = attendance_records(latest["id"]) if latest else []
    if request.args.get("live") == "1":
        return render_template("attendance_panel.html", attendance_session=latest, records=records, active=active)

    student_url = checkin_url(latest["code"]) if active else None
    return render_template(
        "dashboard.html", attendance_session=latest, records=records, active=active,
        student_url=student_url,
        local_only=student_url and urlsplit(student_url).hostname in ("127.0.0.1", "localhost", "::1"),
    )


@app.post("/teacher/sessions")
@teacher_required
def start_session():
    title = request.form.get("title", "").strip() or "Class attendance"
    if len(title) > 80:
        flash("Enter a session name with 80 characters or fewer.", "error")
        return redirect(url_for("dashboard"), code=303)

    db = get_db()
    with db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT 1 FROM sessions WHERE closed_at IS NULL").fetchone() is None:
            for _ in range(5):
                created = db.execute(
                    "INSERT INTO sessions (code, title) VALUES (?, ?) ON CONFLICT (code) DO NOTHING",
                    (secrets.token_hex(4).upper(), title),
                )
                if created.rowcount:
                    break
            else:
                flash("Could not create a session code. Try again.", "error")

    return redirect(url_for("dashboard"), code=303)


@app.post("/teacher/sessions/<int:session_id>/end")
@teacher_required
def end_session(session_id):
    db = get_db()
    with db:
        db.execute(
            "UPDATE sessions SET closed_at = CURRENT_TIMESTAMP WHERE id = ? AND closed_at IS NULL",
            (session_id,),
        )

    return redirect(url_for("dashboard"), code=303)


@app.get("/teacher/sessions/<int:session_id>/qr")
@teacher_required
def session_qr(session_id):
    record = session_by_id(session_id)
    if record["closed_at"] is not None:
        abort(404)
    image = qrcode.make(checkin_url(record["code"]), image_factory=SvgPathFillImage)
    svg = BytesIO()
    image.save(svg)
    svg.seek(0)
    return send_file(svg, mimetype="image/svg+xml")


@app.get("/teacher/history")
@teacher_required
def history():
    page = request.args.get("page", 1, type=int)
    if not 1 <= page <= 1_000_000:
        abort(404)
    sessions = get_db().execute(
        """
        SELECT sessions.id, code, title, started_at, closed_at, COUNT(attendance.student_id) AS present
        FROM sessions LEFT JOIN attendance ON sessions.id = attendance.session_id
        WHERE closed_at IS NOT NULL
        GROUP BY sessions.id
        ORDER BY sessions.id DESC
        LIMIT 26 OFFSET ?
        """,
        ((page - 1) * 25,),
    ).fetchall()
    return render_template("history.html", sessions=sessions[:25], page=page, next_page=len(sessions) > 25)


@app.get("/teacher/sessions/<int:session_id>")
@teacher_required
def session_detail(session_id):
    return render_template(
        "session.html", attendance_session=session_by_id(session_id),
        records=attendance_records(session_id), active=False,
    )


def csv_cell(value):
    # Spreadsheet applications may evaluate untrusted cells as formulas.
    if value.lstrip().startswith(("=", "+", "-", "@")) or value.startswith(("\t", "\r", "\n")):
        return "'" + value
    return value


@app.get("/teacher/sessions/<int:session_id>/attendance.csv")
@teacher_required
def session_export(session_id):
    record = session_by_id(session_id)
    report = StringIO(newline="")
    writer = csv.writer(report)
    writer.writerow(["Session", "Session code", "Student ID", "Name", "Department", "Check-in (UTC)"])
    for student in attendance_records(session_id):
        writer.writerow(csv_cell(value) for value in (record["title"], record["code"], *student))
    return send_file(
        BytesIO(report.getvalue().encode("utf-8-sig")), mimetype="text/csv",
        as_attachment=True, download_name=f'attendance-{record["code"]}.csv',
    )


@app.get("/teacher/students")
@teacher_required
def roster():
    query = request.args.get("q", "").strip()[:100]
    students = get_db().execute(
        """
        SELECT student_id, name, department, archived_at
        FROM students
        WHERE instr(lower(student_id), lower(:query)) > 0
           OR instr(lower(name), lower(:query)) > 0
           OR instr(lower(department), lower(:query)) > 0
        ORDER BY archived_at IS NOT NULL, name COLLATE NOCASE, student_id
        """,
        {"query": query},
    ).fetchall()
    return render_template("roster.html", students=students, query=query)


@app.route("/teacher/students/new", methods=["GET", "POST"])
@app.route("/teacher/students/<student_id>/edit", methods=["GET", "POST"])
@teacher_required
def student_edit(student_id=None):
    db = get_db()
    from_dashboard = student_id is None and request.form.get("from_dashboard") == "1"
    student = None
    if student_id is not None:
        student = db.execute("SELECT * FROM students WHERE student_id = ?", (student_id,)).fetchone()
        if student is None:
            abort(404)
    if request.method == "GET":
        return render_template("student_edit.html", student=student, editing=student_id is not None)

    values = {
        "student_id": student_id or request.form.get("student_id", "").strip().upper(),
        "name": request.form.get("name", "").strip(),
        "department": request.form.get("department", "").strip(),
    }
    if not re.fullmatch(r"[A-Z0-9][A-Z0-9._-]{0,39}", values["student_id"]):
        error = "Enter a valid student ID using letters, numbers, periods, hyphens, or underscores."
    elif not 1 <= len(values["name"]) <= 100 or not 1 <= len(values["department"]) <= 80:
        error = "Enter a name (up to 100 characters) and department (up to 80 characters)."
    else:
        with db:
            if student_id is None:
                saved = db.execute(
                    """
                    INSERT INTO students (student_id, name, department)
                    VALUES (:student_id, :name, :department)
                    ON CONFLICT (student_id) DO NOTHING
                    """,
                    values,
                )
            else:
                saved = db.execute(
                    "UPDATE students SET name = :name, department = :department WHERE student_id = :student_id",
                    values,
                )
        if saved.rowcount:
            flash("Student saved.", "success")
            destination = "dashboard" if from_dashboard else "roster"
            return redirect(url_for(destination), code=303)
        error = "That student ID is already on the roster."

    return render_template(
        "student_edit.html", student=values, editing=student_id is not None,
        error=error, from_dashboard=from_dashboard,
    ), 400


@app.post("/teacher/students/<student_id>/status")
@teacher_required
def student_status(student_id):
    action = request.form.get("action")
    if action not in ("archive", "restore"):
        abort(400)
    db = get_db()
    with db:
        updated = db.execute(
            """
            UPDATE students SET archived_at = CASE WHEN ? = 'archive'
                THEN COALESCE(archived_at, CURRENT_TIMESTAMP) ELSE NULL END
            WHERE student_id = ?
            """,
            (action, student_id),
        )
    if not updated.rowcount:
        abort(404)
    flash("Student archived." if action == "archive" else "Student restored.", "success")
    return redirect(url_for("roster"), code=303)
