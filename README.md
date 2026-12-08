# Smart Network-Based Attendance System

This Flask app records classroom attendance over Wi-Fi. Teachers manage the roster, open a named session, share a QR code or session code, watch check-ins appear, and review completed sessions or download their records as CSV.

## Run locally

Use Python 3.9 or newer. Run these commands from the project folder.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m flask --app app setup
.venv/bin/python -m flask --app app run --port 8000
```

Keep that terminal running, then open [the attendance site](http://127.0.0.1:8000/) or go directly to the [teacher dashboard](http://127.0.0.1:8000/teacher). Port 8000 avoids the conflict with macOS Control Center on port 5000.

On Windows, use `py -m venv .venv` for the first command and `.venv\Scripts\python.exe` for the Python commands that follow.

## Upload to GitHub

Extract the source ZIP and upload the extracted files and folders to the root of your GitHub repository. Include the hidden `.gitignore` file. On each machine, follow **Run locally** to install dependencies and create a local database and teacher passcode.

The repository stores the source. The site runs on a machine that can serve Flask and persist its SQLite database. GitHub Pages serves static files and cannot run the Python server. [GitHub Pages documentation](https://docs.github.com/en/pages/getting-started-with-github-pages/creating-a-github-pages-site)

## Take attendance

1. Open **Teacher dashboard**. Use the `TEACHER_PASSCODE` from the local `instance/config.py` file created by setup.
2. Open **Add a student** directly on the dashboard. Use **Roster** to search, edit, archive, or restore students. The database comes with three sample IDs: `DEMO001`, `DEMO002`, and `DEMO003`. Archiving an ID blocks future check-ins and retains earlier attendance records.
3. Name the session and select **Start session**. Share the QR code or the eight-character session code.
4. Students scan the QR code with their phone camera, or open the site and type the session code. Each student enters their student ID and submits once.
5. Watch the attendance list update on the dashboard. Select **End session** to close check-ins. Open **History** for completed sessions and use **Download CSV** to export a session's check-in records.

For a phone on the same Wi-Fi network, stop the local server with Ctrl+C and run this command on the host laptop.

```sh
.venv/bin/python -m flask --app app run --host=0.0.0.0 --port 8000
```

Open the **network URL** Flask prints (the laptop's Wi-Fi IP address and port `8000`) on both devices. Open the teacher dashboard using that address before showing the QR code so the phone can reach its link. Use this development server on a trusted classroom or demo network. The student ID is a roster lookup for the lab demo.

## Database

SQLite stores the roster, sessions, and check-ins in `instance/attendance.sqlite3`. Each check-in references one student and one session. A database key prevents duplicate check-ins, and a unique index restricts the class to one open session. Older project databases are upgraded on startup without clearing their data.

## Project files

| File | Purpose |
| --- | --- |
| `app.py` | Flask routes, teacher sign-in, and submission validation |
| `schema.sql` | SQLite tables and the demo roster |
| `templates/` | Student check-in, teacher sign-in, and dashboard pages |
| `static/css/style.css` | Page styles |
| `static/js/main.js` | Automatic dashboard refresh during an open session |
| `requirements.txt` | Python dependencies |

The local `instance/` directory contains the SQLite database and private teacher configuration. Git ignores it.
