
import os, sqlite3, secrets
from datetime import datetime
from functools import wraps
from flask import Flask, render_template, request, redirect, url_for, flash, session, abort, send_from_directory
from werkzeug.utils import secure_filename
from werkzeug.security import generate_password_hash, check_password_hash

BASE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(BASE, "alpang.db")
UPLOAD_DIR = os.path.join(BASE, "static", "uploads")
os.makedirs(UPLOAD_DIR, exist_ok=True)

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", secrets.token_hex(32))
app.config["MAX_CONTENT_LENGTH"] = 10 * 1024 * 1024
ALLOWED = {"jpg", "jpeg", "png", "webp"}

def db():
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    return con

def init_db():
    con = db()
    con.executescript("""
    CREATE TABLE IF NOT EXISTS reports (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        nickname TEXT NOT NULL,
        incident_date TEXT NOT NULL,
        category TEXT NOT NULL,
        damage_amount TEXT,
        description TEXT NOT NULL,
        reporter_contact TEXT,
        status TEXT NOT NULL DEFAULT 'pending',
        admin_note TEXT DEFAULT '',
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS evidence (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        report_id INTEGER NOT NULL,
        filename TEXT NOT NULL,
        FOREIGN KEY(report_id) REFERENCES reports(id)
    );
    CREATE TABLE IF NOT EXISTS admin_logs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        action TEXT NOT NULL,
        report_id INTEGER,
        created_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS settings (
        key TEXT PRIMARY KEY,
        value TEXT NOT NULL
    );
    """)
    if not con.execute("SELECT 1 FROM settings WHERE key='admin_password_hash'").fetchone():
        pw = os.environ.get("ADMIN_PASSWORD", "ChangeThisPassword123!")
        con.execute("INSERT INTO settings(key,value) VALUES('admin_password_hash',?)",
                    (generate_password_hash(pw),))
    con.commit()
    con.close()

def admin_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not session.get("admin"):
            return redirect(url_for("admin_login"))
        return fn(*args, **kwargs)
    return wrapper

@app.context_processor
def inject():
    return {"site_name": "알팡월드 블랙리스트"}

@app.route("/")
def home():
    con = db()
    stats = {
        "approved": con.execute("SELECT COUNT(*) c FROM reports WHERE status='approved'").fetchone()["c"],
        "pending": con.execute("SELECT COUNT(*) c FROM reports WHERE status='pending'").fetchone()["c"],
        "today": con.execute("SELECT COUNT(*) c FROM reports WHERE date(created_at)=date('now','localtime')").fetchone()["c"],
    }
    recent = con.execute("""
        SELECT id,nickname,category,incident_date,description
        FROM reports WHERE status='approved'
        ORDER BY id DESC LIMIT 6
    """).fetchall()
    con.close()
    return render_template("home.html", stats=stats, recent=recent)

@app.route("/search")
def search():
    nickname = request.args.get("nickname","").strip()
    con = db()
    rows = []
    if nickname:
        rows = con.execute("""
            SELECT id,nickname,category,incident_date,damage_amount,description
            FROM reports
            WHERE status='approved' AND nickname LIKE ?
            ORDER BY id DESC
        """, (f"%{nickname}%",)).fetchall()
    con.close()
    return render_template("search.html", nickname=nickname, rows=rows)

@app.route("/reports")
def reports():
    con = db()
    rows = con.execute("""
        SELECT id,nickname,category,incident_date,damage_amount,description
        FROM reports WHERE status='approved' ORDER BY id DESC
    """).fetchall()
    con.close()
    return render_template("reports.html", rows=rows)

@app.route("/report/<int:rid>")
def report_detail(rid):
    con = db()
    row = con.execute("SELECT * FROM reports WHERE id=? AND status='approved'", (rid,)).fetchone()
    if not row:
        abort(404)
    evidence = con.execute("SELECT filename FROM evidence WHERE report_id=?", (rid,)).fetchall()
    con.close()
    return render_template("report_detail.html", row=row, evidence=evidence)

@app.route("/submit", methods=["GET","POST"])
def submit():
    if request.method == "POST":
        nickname = request.form.get("nickname","").strip()
        incident_date = request.form.get("incident_date","").strip()
        category = request.form.get("category","").strip()
        damage_amount = request.form.get("damage_amount","").strip()
        description = request.form.get("description","").strip()
        reporter_contact = request.form.get("reporter_contact","").strip()
        consent = request.form.get("consent")
        if not all([nickname, incident_date, category, description]) or consent != "yes":
            flash("필수 항목과 동의사항을 확인해주세요.", "error")
            return render_template("submit.html")
        now = datetime.now().isoformat(timespec="seconds")
        con = db()
        cur = con.execute("""
            INSERT INTO reports(nickname,incident_date,category,damage_amount,description,
            reporter_contact,status,created_at,updated_at)
            VALUES(?,?,?,?,?,?, 'pending',?,?)
        """, (nickname,incident_date,category,damage_amount,description,reporter_contact,now,now))
        rid = cur.lastrowid
        for f in request.files.getlist("evidence"):
            if not f or not f.filename:
                continue
            ext = f.filename.rsplit(".",1)[-1].lower() if "." in f.filename else ""
            if ext not in ALLOWED:
                continue
            name = secure_filename(f.filename)
            unique = f"{rid}_{secrets.token_hex(5)}_{name}"
            f.save(os.path.join(UPLOAD_DIR, unique))
            con.execute("INSERT INTO evidence(report_id,filename) VALUES(?,?)", (rid,unique))
        con.commit()
        con.close()
        return render_template("submitted.html", rid=rid)
    return render_template("submit.html")

@app.route("/admin", methods=["GET"])
@admin_required
def admin():
    con = db()
    pending = con.execute("SELECT * FROM reports WHERE status='pending' ORDER BY id DESC").fetchall()
    hold = con.execute("SELECT * FROM reports WHERE status='hold' ORDER BY id DESC").fetchall()
    approved = con.execute("SELECT * FROM reports WHERE status='approved' ORDER BY id DESC LIMIT 20").fetchall()
    rejected = con.execute("SELECT * FROM reports WHERE status='rejected' ORDER BY id DESC LIMIT 20").fetchall()
    con.close()
    return render_template("admin.html", pending=pending, hold=hold, approved=approved, rejected=rejected)

@app.route("/admin/login", methods=["GET","POST"])
def admin_login():
    if request.method == "POST":
        pw = request.form.get("password","")
        con = db()
        h = con.execute("SELECT value FROM settings WHERE key='admin_password_hash'").fetchone()["value"]
        con.close()
        if check_password_hash(h, pw):
            session["admin"] = True
            return redirect(url_for("admin"))
        flash("비밀번호가 올바르지 않습니다.", "error")
    return render_template("admin_login.html")

@app.route("/admin/logout")
def admin_logout():
    session.clear()
    return redirect(url_for("home"))

@app.route("/admin/report/<int:rid>")
@admin_required
def admin_report(rid):
    con = db()
    row = con.execute("SELECT * FROM reports WHERE id=?", (rid,)).fetchone()
    if not row:
        abort(404)
    evidence = con.execute("SELECT filename FROM evidence WHERE report_id=?", (rid,)).fetchall()
    con.close()
    return render_template("admin_report.html", row=row, evidence=evidence)

@app.route("/admin/report/<int:rid>/action", methods=["POST"])
@admin_required
def admin_action(rid):
    action = request.form.get("action")
    note = request.form.get("admin_note","").strip()
    if action not in {"approved","rejected","hold"}:
        abort(400)
    now = datetime.now().isoformat(timespec="seconds")
    con = db()
    con.execute("UPDATE reports SET status=?, admin_note=?, updated_at=? WHERE id=?",
                (action,note,now,rid))
    con.execute("INSERT INTO admin_logs(action,report_id,created_at) VALUES(?,?,?)",
                (action,rid,now))
    con.commit()
    con.close()
    return redirect(url_for("admin"))

@app.route("/admin/report/<int:rid>/delete", methods=["POST"])
@admin_required
def admin_delete(rid):
    con = db()
    evidence = con.execute("SELECT filename FROM evidence WHERE report_id=?", (rid,)).fetchall()
    for e in evidence:
        try: os.remove(os.path.join(UPLOAD_DIR, e["filename"]))
        except OSError: pass
    con.execute("DELETE FROM evidence WHERE report_id=?", (rid,))
    con.execute("DELETE FROM reports WHERE id=?", (rid,))
    con.execute("INSERT INTO admin_logs(action,report_id,created_at) VALUES(?,?,?)",
                ("deleted",rid,datetime.now().isoformat(timespec="seconds")))
    con.commit(); con.close()
    return redirect(url_for("admin"))

@app.route("/robots.txt")
def robots():
    return app.response_class("""User-agent: *
Allow: /
Disallow: /admin
Disallow: /submit
Disallow: /static/uploads/
Sitemap: /sitemap.xml
""", mimetype="text/plain")

@app.route("/sitemap.xml")
def sitemap():
    con = db()
    ids = [r["id"] for r in con.execute("SELECT id FROM reports WHERE status='approved'").fetchall()]
    con.close()
    urls = [url_for("home", _external=True), url_for("reports", _external=True),
            url_for("search", _external=True), url_for("safety", _external=True),
            url_for("faq", _external=True), url_for("terms", _external=True),
            url_for("privacy", _external=True), url_for("policy", _external=True),
            url_for("appeal", _external=True)]
    urls += [url_for("report_detail", rid=i, _external=True) for i in ids]
    xml = '<?xml version="1.0" encoding="UTF-8"?>' + '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">' + ''.join(f"<url><loc>{u}</loc></url>" for u in urls) + "</urlset>"
    return app.response_class(xml, mimetype="application/xml")

@app.route("/safety")
def safety(): return render_template("content.html", title="안전거래 가이드", content=SAFETY)
@app.route("/faq")
def faq(): return render_template("content.html", title="FAQ", content=FAQ)
@app.route("/terms")
def terms(): return render_template("content.html", title="이용약관", content=TERMS)
@app.route("/privacy")
def privacy(): return render_template("content.html", title="개인정보처리방침", content=PRIVACY)
@app.route("/policy")
def policy(): return render_template("content.html", title="운영정책", content=POLICY)
@app.route("/appeal")
def appeal(): return render_template("content.html", title="이의제기 및 정정 요청", content=APPEAL)

SAFETY = """
<h2>안전거래 기본 원칙</h2>
<p>알팡월드에서 쩔, 보스, 메소, 아이템 등의 거래를 진행할 때는 상대방의 닉네임과 거래 조건을 먼저 확인하세요.</p>
<h3>쩔 거래</h3><p>선입금 여부, 제공되는 서비스, 완료 기준을 채팅으로 명확히 남겨두고 거래가 끝날 때까지 대화 기록을 보관하세요.</p>
<h3>보스 분배</h3><p>분배 대상과 분배 시점, 분배 방식 등을 파티 시작 전에 합의하고 관련 대화와 결과 화면을 보관하세요.</p>
<h3>증거 보관</h3><p>피해가 발생했다면 날짜와 시간이 확인되는 대화, 거래 화면, 캐릭터 정보 등 사실관계를 확인할 수 있는 자료를 원본 그대로 보관하세요.</p>
<h3>제보 전 확인</h3><p>제보는 사실관계를 중심으로 작성하고 상대방의 실명, 전화번호, 계좌번호 등 불필요한 개인정보는 첨부하지 마세요.</p>
"""

FAQ = """
<h2>자주 묻는 질문</h2>
<h3>제보하면 바로 공개되나요?</h3><p>아닙니다. 모든 제보는 관리자 검토 후 승인된 사례만 공개됩니다.</p>
<h3>증거가 없으면 제보할 수 있나요?</h3><p>제보 자체는 가능하지만 객관적인 자료가 부족하면 보류 또는 반려될 수 있습니다.</p>
<h3>잘못된 내용이 게시됐다고 생각합니다.</h3><p>이의제기 및 정정 요청 페이지를 통해 사실관계와 근거를 제출할 수 있습니다.</p>
<h3>모든 피해사례가 사실로 확정된 것인가요?</h3><p>아닙니다. 게시물은 이용자가 제출한 자료를 관리자 검토 후 게시한 정보이며, 수사기관이나 법원의 판단을 대신하지 않습니다.</p>
"""

TERMS = """
<h2>제1조 목적</h2><p>본 약관은 알팡월드 블랙리스트 서비스의 이용조건과 운영원칙을 정합니다.</p>
<h2>제2조 이용자의 의무</h2><p>이용자는 허위·악의적 제보, 타인의 개인정보 공개, 명예훼손 목적의 게시, 조작된 증거 제출 등을 해서는 안 됩니다.</p>
<h2>제3조 게시물 관리</h2><p>운영자는 정책 위반 또는 사실관계 확인이 어려운 게시물을 수정·비공개·삭제하거나 추가 검토할 수 있습니다.</p>
<h2>제4조 서비스 한계</h2><p>게시물은 이용자 제보를 바탕으로 검토된 정보이며 수사기관 또는 법원의 확정 판단을 의미하지 않습니다.</p>
"""

PRIVACY = """
<h2>수집하는 정보</h2><p>제보 처리에 필요한 닉네임, 피해 일시, 피해 내용, 증거자료 및 이용자가 선택적으로 제공한 연락처를 수집할 수 있습니다.</p>
<h2>이용 목적</h2><p>제보 검토, 사실관계 확인, 이의제기 처리, 서비스 운영 및 보안 목적입니다.</p>
<h2>보관 및 파기</h2><p>보관기간은 관련 법령과 운영 목적을 고려해 정하며, 보관 필요성이 없어진 정보는 지체 없이 파기합니다.</p>
<h2>주의</h2><p>제보자는 증거자료에 불필요한 개인정보가 포함되지 않도록 해야 합니다.</p>
"""

POLICY = """
<h2>제보 운영정책</h2>
<ul>
<li>허위 또는 조작된 제보 금지</li>
<li>실명·전화번호·계좌번호 등 불필요한 개인정보 게시 금지</li>
<li>욕설·협박·차별·성적 표현 등 부적절한 내용 금지</li>
<li>동일 사건의 반복 제보 제한</li>
<li>증거자료의 원본성을 훼손하는 편집자료는 추가 확인을 요청할 수 있음</li>
<li>게시물에 대한 이의제기 및 정정 요청 가능</li>
</ul>
"""

APPEAL = """
<h2>이의제기 및 정정 요청</h2>
<p>게시물의 사실관계가 잘못되었거나 개인정보가 포함되어 있다고 판단되면 운영자에게 정정 또는 비공개 요청을 할 수 있습니다.</p>
<p>요청에는 해당 게시물 번호, 문제되는 부분, 정정 근거를 구체적으로 적어주세요.</p>
<p>문의 이메일 주소는 사이트 운영자가 실제 사용하는 주소로 배포 전에 템플릿에서 변경하세요.</p>
"""

if __name__ == "__main__":
    init_db()
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
