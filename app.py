"""Barangay Service Center: Flask web app.
Run:  python app.py   then open  http://127.0.0.1:5000"""
import json
import re
import secrets
import time
from datetime import date
from functools import wraps

from flask import (Flask, abort, flash, g, redirect, render_template,
                   request, session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

import database as dbm
import mailer
from dsa.bst import BinarySearchTree
from dsa.queue import Queue
from dsa.searching import binary_search, linear_search
from dsa.sorting import bubble_sort_count, merge_sort
from dsa.stack import Stack

app = Flask(__name__)
app.secret_key = secrets.token_hex(32)   # restarting the app signs everyone out
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"

DOCUMENTS = ["Barangay Clearance", "Certificate of Residency",
             "Certificate of Indigency", "Business Permit Clearance",
             "Barangay ID"]

SORT_KEYS = {
    "name": ("Name", lambda r: (r["last_name"].lower(),
                                r["first_name"].lower())),
    "number": ("Resident no.", lambda r: r["resident_no"]),
    "age": ("Age", lambda r: age_of(r["birthdate"])),
    "purok": ("Purok", lambda r: r["purok"]),
    "registered": ("Date registered", lambda r: r["registered_on"]),
}


# ---------- helpers ----------
def age_of(birthdate):
    born, today = date.fromisoformat(birthdate), date.today()
    return today.year - born.year - (
        (today.month, today.day) < (born.month, born.day))


app.jinja_env.globals["age_of"] = age_of


def load_queues(db):
    """Build the two waiting lines (priority and regular) in arrival order."""
    priority, regular = Queue(), Queue()
    for row in db.execute(
            "SELECT * FROM requests WHERE status='waiting' ORDER BY id"):
        (priority if row["priority"] else regular).enqueue(dict(row))
    return priority, regular


def load_stack(db):
    """Push every logged action, oldest first, so the newest is on top."""
    stack = Stack()
    for row in db.execute("SELECT * FROM actions ORDER BY id"):
        stack.push(dict(row))
    return stack


def build_tree(db):
    tree = BinarySearchTree()
    for r in dbm.all_residents(db):
        key = (r["last_name"].lower(), r["first_name"].lower(), r["id"])
        tree.insert(key, r)
    return tree


def read_form():
    """Validate the resident form. Returns (record, error message)."""
    f = request.form
    record = {k: " ".join(f.get(k, "").split())
              for k in ("last_name", "first_name", "birthdate", "sex",
                        "contact")}
    record["purok"] = f.get("purok", type=int)
    if not record["last_name"] or not record["first_name"]:
        return record, "First name and last name are required."
    try:
        born = date.fromisoformat(record["birthdate"])
    except ValueError:
        return record, "Enter a valid birthdate."
    if not date(1900, 1, 1) <= born <= date.today():
        return record, "Birthdate must be between 1900 and today."
    if record["sex"] not in ("Male", "Female"):
        return record, "Choose a sex."
    if record["purok"] is None or not 1 <= record["purok"] <= 20:
        return record, "Purok must be a number from 1 to 20."
    return record, None


def full_name(r):
    return f"{r['first_name']} {r['last_name']}"


@app.context_processor
def shared():
    db = dbm.connect()
    stack = load_stack(db)
    waiting = db.execute(
        "SELECT COUNT(*) FROM requests WHERE status='waiting'").fetchone()[0]
    db.close()
    return {"top_action": stack.peek(), "waiting_count": waiting}


# ---------- login and authorization ----------
@app.before_request
def require_login():
    """Runs before every page. No login, no access."""
    g.user = None
    if request.endpoint == "static":
        return None
    if "user_id" in session:
        db = dbm.connect()
        row = db.execute("SELECT * FROM users WHERE id=?",
                         (session["user_id"],)).fetchone()
        db.close()
        g.user = dict(row) if row else None
    public = ("login", "register", "verify", "resend")
    if g.user and g.user["status"] != "active":
        g.user = None
    if g.user is None and request.endpoint not in public:
        return redirect(url_for("login"))
    return None


def admin_only(view):
    """Authorization: block anyone who is not an administrator."""
    @wraps(view)
    def wrapper(*args, **kwargs):
        if g.user["role"] != "admin":
            flash("Access denied. Only an administrator can do that.", "error")
            return redirect(url_for("dashboard"))
        return view(*args, **kwargs)
    return wrapper


@app.route("/login", methods=["GET", "POST"])
def login():
    if g.user:
        return redirect(url_for("dashboard"))
    username = ""
    if request.method == "POST":
        username = request.form.get("username", "").strip().lower()[:120]
        db = dbm.connect()
        user = db.execute("SELECT * FROM users WHERE username=?",
                          (username,)).fetchone()
        ok = bool(user) and check_password_hash(
            user["password_hash"], request.form.get("password", ""))
        # What happened since this user's last successful sign-in?
        last = db.execute(
            "SELECT id, created_at FROM logins WHERE username=? AND success=1 "
            "ORDER BY id DESC LIMIT 1", (username,)).fetchone()
        failed = db.execute(
            "SELECT COUNT(*) FROM logins WHERE username=? AND success=0 "
            "AND id>?", (username, last["id"] if last else 0)).fetchone()[0]
        db.execute("INSERT INTO logins (username, success, created_at) "
                   "VALUES (?,?,?)", (username, int(ok and user["status"] == "active"), dbm.now()))
        db.commit()
        db.close()
        if ok and user["status"] == "unverified":
            session["verify_email"] = username
            flash("Verify your email first. Enter your code, or ask for a "
                  "new one.", "error")
            return redirect(url_for("verify"))
        if ok and user["status"] == "pending":
            flash("Your account is waiting for administrator approval.",
                  "error")
        elif ok:
            session.clear()
            session["user_id"] = user["id"]
            when = (f"Last sign-in: {last['created_at']}." if last
                    else "This is your first sign-in.")
            flash(f"Welcome, {user['full_name']}. {when}", "toast")
            if failed:
                flash(f"{failed} failed sign-in attempt(s) on your account "
                      + ("since then." if last else "before this one."),
                      "toast-warn")
            return redirect(url_for("dashboard"))
        else:
            flash("Incorrect email, username or password.", "error")
    return render_template("login.html", username=username)


# ---------- registration with email verification ----------
def issue_code(db, email):
    """Make a new 6-digit code, store only its hash, and email it."""
    code = f"{secrets.randbelow(1_000_000):06d}"
    db.execute("UPDATE users SET code_hash=?, code_sent=?, code_tries=0 "
               "WHERE username=?",
               (generate_password_hash(code), time.time(), email))
    db.commit()
    result = mailer.send_code(email, code)
    if result == "sent":
        flash(f"We sent a code to {email}. Check Spam too.", "ok")
    elif result == "terminal":
        flash("Email is not set up yet, so the code was printed in the "
              "terminal.", "ok")
    else:
        flash("The email could not be sent. Check email_config.json and your "
              "internet, then request a new code.", "error")


@app.route("/register", methods=["GET", "POST"])
def register():
    if g.user:
        return redirect(url_for("dashboard"))
    form = {"full_name": "", "email": ""}
    if request.method == "POST":
        name = " ".join(request.form.get("full_name", "").split())[:60]
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        form = {"full_name": name, "email": email}
        db = dbm.connect()
        old = db.execute("SELECT * FROM users WHERE username=?",
                         (email,)).fetchone()
        error = None
        if not name:
            error = "Enter your full name."
        elif (len(email) > 120 or not email.isascii()
              or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email)):
            error = "Enter a valid email address."
        elif len(password) < 8:
            error = "Password must be at least 8 characters."
        elif password != request.form.get("confirm", ""):
            error = "The passwords do not match."
        elif old and old["status"] != "unverified":
            error = "That email is already registered."
        elif old and time.time() - old["code_sent"] < 60:
            error = "A code was just sent. Wait a minute and try again."
        if error:
            flash(error, "error")
            db.close()
        else:
            hashed = generate_password_hash(password)
            if old:
                db.execute("UPDATE users SET full_name=?, password_hash=? "
                           "WHERE id=?", (name, hashed, old["id"]))
            else:
                db.execute(
                    "INSERT INTO users (username, full_name, password_hash,"
                    " role, status) VALUES (?,?,?,'staff','unverified')",
                    (email, name, hashed))
            issue_code(db, email)
            db.close()
            session["verify_email"] = email
            return redirect(url_for("verify"))
    return render_template("register.html", form=form)


@app.route("/verify", methods=["GET", "POST"])
def verify():
    email = session.get("verify_email")
    if not email:
        return redirect(url_for("login"))
    if request.method == "POST":
        db = dbm.connect()
        user = db.execute(
            "SELECT * FROM users WHERE username=? AND status='unverified'",
            (email,)).fetchone()
        code = request.form.get("code", "").strip()
        if (not user or not user["code_hash"] or user["code_tries"] >= 5
                or time.time() - user["code_sent"] > 600):
            flash("That code has expired. Request a new one.", "error")
        elif check_password_hash(user["code_hash"], code):
            db.execute("UPDATE users SET status='pending', code_hash=NULL "
                       "WHERE id=?", (user["id"],))
            db.commit()
            db.close()
            session.pop("verify_email")
            flash("Email verified. An administrator must approve your account "
                  "before you can sign in.", "ok")
            return redirect(url_for("login"))
        else:
            db.execute("UPDATE users SET code_tries=code_tries+1 WHERE id=?",
                       (user["id"],))
            db.commit()
            flash("Wrong code.", "error")
        db.close()
    return render_template("verify.html", email=email)


@app.post("/resend")
def resend():
    email = session.get("verify_email")
    if not email:
        return redirect(url_for("login"))
    db = dbm.connect()
    user = db.execute(
        "SELECT * FROM users WHERE username=? AND status='unverified'",
        (email,)).fetchone()
    if user and time.time() - user["code_sent"] < 60:
        flash("Please wait a minute before asking for another code.", "error")
    elif user:
        issue_code(db, email)
    db.close()
    return redirect(url_for("verify"))


# ---------- account approval (admin) ----------
@app.route("/users")
@admin_only
def users():
    db = dbm.connect()
    rows = db.execute("SELECT * FROM users ORDER BY status='active', id").fetchall()
    db.close()
    return render_template("users.html", rows=rows)


@app.post("/users/<int:user_id>/<any(approve, reject):decision>")
@admin_only
def decide_user(user_id, decision):
    db = dbm.connect()
    if decision == "approve":
        changed = db.execute("UPDATE users SET status='active' WHERE id=? AND "
                             "status='pending'", (user_id,)).rowcount
    else:
        changed = db.execute("DELETE FROM users WHERE id=? AND "
                             "status!='active'", (user_id,)).rowcount
    db.commit()
    db.close()
    if changed:
        flash("Account approved." if decision == "approve"
              else "Registration removed.", "ok")
    return redirect(url_for("users"))


@app.post("/logout")
def logout():
    session.clear()
    flash("You have signed out.", "ok")
    return redirect(url_for("login"))


@app.route("/logins")
@admin_only
def login_activity():
    db = dbm.connect()
    rows = db.execute("SELECT * FROM logins ORDER BY id DESC LIMIT 50").fetchall()
    db.close()
    return render_template("logins.html", rows=rows)


# ---------- dashboard ----------
@app.route("/")
def dashboard():
    db = dbm.connect()
    priority, regular = load_queues(db)
    line = priority.to_list() + regular.to_list()
    residents = dbm.all_residents(db)
    served = db.execute(
        "SELECT COUNT(*) FROM requests WHERE status='served'").fetchone()[0]
    puroks = {}
    for r in residents:
        puroks[r["purok"]] = puroks.get(r["purok"], 0) + 1
    recent = load_stack(db).to_list()[:5]
    db.close()
    return render_template(
        "dashboard.html", residents=residents, line=line, served=served,
        recent=recent, puroks=sorted(puroks.items()),
        biggest=max(puroks.values(), default=1),
        seniors=sum(age_of(r["birthdate"]) >= 60 for r in residents))


# ---------- residents (CRUD + linear search + merge sort) ----------
@app.route("/residents")
def residents():
    query = request.args.get("q", "").strip()
    sort = request.args.get("sort", "name")
    sort = sort if sort in SORT_KEYS else "name"
    descending = request.args.get("dir") == "desc"
    db = dbm.connect()
    records = dbm.all_residents(db)
    db.close()
    total = len(records)
    if query:
        records = linear_search(records, query,
                                ["first_name", "last_name", "resident_no"])
    records, comparisons = merge_sort(records, SORT_KEYS[sort][1], descending)
    return render_template(
        "residents.html", records=records, q=query, sort=sort,
        descending=descending, total=total, comparisons=comparisons)


@app.route("/residents/new", methods=["GET", "POST"])
def new_resident():
    record = {}
    if request.method == "POST":
        record, error = read_form()
        if not error:
            db = dbm.connect()
            record["resident_no"] = db.execute(
                "SELECT COALESCE(MAX(resident_no),1000)+1 FROM residents"
            ).fetchone()[0]
            record["registered_on"] = str(date.today())
            new_id = dbm.insert_resident(db, record)
            dbm.log_action(db, "add", f"Added {full_name(record)}",
                           {"id": new_id}, g.user["username"])
            db.commit()
            db.close()
            flash(f"{full_name(record)} registered as resident no. "
                  f"{record['resident_no']}.", "ok")
            return redirect(url_for("residents"))
        flash(error, "error")
    return render_template("resident_form.html", r=record, editing=False)


@app.route("/residents/<int:rid>/edit", methods=["GET", "POST"])
def edit_resident(rid):
    db = dbm.connect()
    old = dbm.get_resident(db, rid)
    if not old:
        db.close()
        abort(404)
    record = old
    if request.method == "POST":
        record, error = read_form()
        if not error:
            dbm.update_resident(db, rid, record)
            dbm.log_action(db, "edit", f"Edited {full_name(old)}",
                           {"before": old}, g.user["username"])
            db.commit()
            db.close()
            flash("Changes saved.", "ok")
            return redirect(url_for("residents"))
        flash(error, "error")
    db.close()
    return render_template("resident_form.html", r=record, editing=True)


@app.post("/residents/<int:rid>/delete")
@admin_only
def delete_resident(rid):
    db = dbm.connect()
    record = dbm.get_resident(db, rid)
    if not record:
        db.close()
        abort(404)
    if db.execute("SELECT 1 FROM requests WHERE resident_id=? AND "
                  "status='waiting'", (rid,)).fetchone():
        flash("This resident is still in the queue. Serve or remove the "
              "request first.", "error")
    else:
        db.execute("DELETE FROM residents WHERE id=?", (rid,))
        dbm.log_action(db, "delete", f"Deleted {full_name(record)}",
                       {"record": record}, g.user["username"])
        db.commit()
        flash(f"{full_name(record)} deleted. Use Undo to restore.", "ok")
    db.close()
    return redirect(url_for("residents"))


# ---------- queue ----------
@app.route("/queue")
def queue_page():
    db = dbm.connect()
    priority, regular = load_queues(db)
    records, _ = merge_sort(dbm.all_residents(db), SORT_KEYS["name"][1])
    served = db.execute("SELECT * FROM requests WHERE status='served' "
                        "ORDER BY served_at DESC, id DESC LIMIT 6").fetchall()
    db.close()
    return render_template(
        "queue.html", priority=priority.to_list(), regular=regular.to_list(),
        next_up=priority.peek() or regular.peek(), residents=records,
        documents=DOCUMENTS, served=served)


@app.post("/queue/add")
def enqueue():
    db = dbm.connect()
    resident = dbm.get_resident(db, request.form.get("resident_id", type=int))
    document = request.form.get("document")
    if not resident or document not in DOCUMENTS:
        flash("Choose a resident and a document.", "error")
    else:
        is_priority = int(bool(request.form.get("priority"))
                          or age_of(resident["birthdate"]) >= 60)
        cursor = db.execute(
            "INSERT INTO requests (resident_id, resident_name, document,"
            " purpose, priority, created_at) VALUES (?,?,?,?,?,?)",
            (resident["id"], full_name(resident), document,
             request.form.get("purpose", "").strip()[:100], is_priority,
             dbm.now()))
        dbm.log_action(db, "enqueue",
                       f"Queued {full_name(resident)} ({document})",
                       {"id": cursor.lastrowid}, g.user["username"])
        db.commit()
        lane = "priority" if is_priority else "regular"
        flash(f"Ticket #{cursor.lastrowid} added to the {lane} lane.", "ok")
    db.close()
    return redirect(url_for("queue_page"))


@app.post("/queue/serve")
def serve():
    db = dbm.connect()
    priority, regular = load_queues(db)
    # Priority lane is emptied first. Inside each lane it is strictly FIFO.
    ticket = priority.dequeue() or regular.dequeue()
    if ticket:
        db.execute("UPDATE requests SET status='served', served_at=? "
                   "WHERE id=?", (dbm.now(), ticket["id"]))
        dbm.log_action(db, "serve", f"Served {ticket['resident_name']}",
                       {"id": ticket["id"]}, g.user["username"])
        db.commit()
        flash(f"Now serving #{ticket['id']}: {ticket['resident_name']}.", "ok")
    else:
        flash("The queue is empty.", "error")
    db.close()
    return redirect(url_for("queue_page"))


@app.post("/queue/<int:ticket_id>/remove")
def remove_ticket(ticket_id):
    db = dbm.connect()
    row = db.execute("SELECT * FROM requests WHERE id=? AND status='waiting'",
                     (ticket_id,)).fetchone()
    if row:
        db.execute("UPDATE requests SET status='cancelled' WHERE id=?",
                   (ticket_id,))
        dbm.log_action(db, "cancel", f"Removed {row['resident_name']} from "
                       "the queue", {"id": ticket_id},
                       g.user["username"])
        db.commit()
        flash(f"Ticket #{ticket_id} removed.", "ok")
    db.close()
    return redirect(url_for("queue_page"))


# ---------- undo (stack) ----------
@app.post("/undo")
def undo():
    db = dbm.connect()
    action = load_stack(db).pop()        # newest action comes off first
    if not action:
        flash("Nothing to undo.", "error")
    elif (g.user["role"] != "admin"
          and action["username"] != g.user["username"]):
        flash("Access denied. Staff can only undo their own actions.", "error")
    else:
        data, kind = json.loads(action["data"]), action["kind"]
        if kind == "add":
            db.execute("DELETE FROM residents WHERE id=?", (data["id"],))
        elif kind == "edit":
            dbm.update_resident(db, data["before"]["id"], data["before"])
        elif kind == "delete":
            dbm.insert_resident(db, data["record"])
        elif kind == "enqueue":
            db.execute("DELETE FROM requests WHERE id=?", (data["id"],))
        elif kind in ("serve", "cancel"):
            db.execute("UPDATE requests SET status='waiting', served_at=NULL "
                       "WHERE id=?", (data["id"],))
        db.execute("DELETE FROM actions WHERE id=?", (action["id"],))
        db.commit()
        flash(f"Undone: {action['label']}", "ok")
    db.close()
    back = request.form.get("next", "")
    safe = back.startswith("/") and not back.startswith(("//", "/\\"))
    return redirect(back if safe else url_for("dashboard"))


@app.route("/history")
def history():
    db = dbm.connect()
    stack = load_stack(db)
    db.close()
    return render_template("history.html", actions=stack.to_list())


# ---------- binary search tree ----------
@app.route("/directory")
def directory():
    query = request.args.get("q", "").strip()
    db = dbm.connect()
    tree = build_tree(db)
    db.close()
    matches, path = tree.search(query) if query else ([], [])

    # Screen position of each node: column = A-Z rank, row = depth.
    ordered = tree.in_order()
    column = {node: i for i, node in enumerate(ordered)}
    nodes, edges = [], []
    step, row_height = 92, 84

    def place(node, depth):
        x, y = column[node] * step + 48, depth * row_height + 30
        nodes.append({"x": x, "y": y, "r": node.record,
                      "visited": node in path,
                      "found": node.record in matches})
        for child in (node.left, node.right):
            if child:
                cx, cy = place(child, depth + 1)
                edges.append((x, y, cx, cy, child in path))
        return x, y

    if tree.root:
        place(tree.root, 0)
    return render_template(
        "directory.html", q=query, matches=matches, path=path,
        ordered=[n.record for n in ordered], nodes=nodes, edges=edges,
        width=max(len(ordered) * step, step), height=tree.height(),
        svg_height=max(tree.height(), 1) * row_height)


# ---------- search & sort lab ----------
@app.route("/algorithms")
def algorithms():
    db = dbm.connect()
    records = dbm.all_residents(db)
    db.close()

    sort = request.args.get("sort", "name")
    sort = sort if sort in SORT_KEYS else "name"
    key = SORT_KEYS[sort][1]
    trace = []
    ordered, merge_count = merge_sort(records, key, trace=trace)

    def show(r):
        value = key(r)
        return r["last_name"] if sort == "name" else value

    merges = [([show(r) for r in a], [show(r) for r in b],
               [show(r) for r in c]) for a, b, c in trace]

    by_number, _ = merge_sort(records, SORT_KEYS["number"][1])
    target = request.args.get("number", type=int)
    found, steps = None, []
    if target is not None:
        index, steps = binary_search(by_number, target,
                                     SORT_KEYS["number"][1])
        found = by_number[index] if index >= 0 else None

    return render_template(
        "algorithms.html", sort=sort, sort_keys=SORT_KEYS, before=records,
        after=ordered, merges=merges, merge_count=merge_count,
        bubble_count=bubble_sort_count(records, key), show=show,
        numbers=[r["resident_no"] for r in by_number], target=target,
        steps=steps, found=found)


dbm.init_db()

if __name__ == "__main__":
    app.run(debug=False)
