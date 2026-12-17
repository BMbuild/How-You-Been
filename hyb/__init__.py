"""How You Been: companionship calls between isolated older New Yorkers and vetted volunteers."""
import json
import os
from functools import wraps
from pathlib import Path

from flask import (Flask, abort, flash, redirect, render_template, request,
                   session, url_for, Response)
from itsdangerous import BadSignature, URLSafeSerializer

from . import db, matching, opendata, safety, starters, telephony

BOROUGHS = ["Bronx", "Brooklyn", "Manhattan", "Queens", "Staten Island"]
LANGUAGES = ["English", "Spanish", "Chinese (Mandarin)", "Chinese (Cantonese)", "Russian",
             "Haitian Creole", "Bengali", "Korean", "Yiddish", "Arabic", "French", "Polish", "Italian"]
INTERESTS = ["music", "cooking", "baseball", "gardening", "books", "movies", "history",
             "travel", "art", "chess", "dance", "faith", "family"]
SLOTS = {"weekday_morning": "Weekday mornings", "weekday_afternoon": "Weekday afternoons",
         "weekday_evening": "Weekday evenings", "weekend": "Weekends"}
CALLS_BEFORE_MEETUP = 3


def create_app(test_config=None):
    root = Path(__file__).resolve().parent.parent
    app = Flask(__name__)
    app.config.update(
        SECRET_KEY=os.environ.get("SECRET_KEY", "dev-only-change-me"),
        DATABASE=os.environ.get("DATABASE", str(root / "howyoubeen.db")),
        COORDINATOR_PIN=os.environ.get("COORDINATOR_PIN", "1234"),
        PUBLIC_BASE_URL=os.environ.get("PUBLIC_BASE_URL", "").rstrip("/"),
        EVERYORG_DEFAULT_SLUG=os.environ.get("EVERYORG_SLUG", ""),
        DEMO_MODE=os.environ.get("DEMO_MODE", "").lower() in ("1", "true", "yes"),
    )
    if test_config:
        app.config.update(test_config)
    # Behind a hosting proxy (Render, Railway...), trust its https/host headers for links we generate.
    from werkzeug.middleware.proxy_fix import ProxyFix
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
    app.teardown_appcontext(db.close_db)
    app.telephony = app.config.get("TELEPHONY_CLIENT") or telephony.from_env()
    signer = URLSafeSerializer(app.config["SECRET_KEY"], salt="hyb-links")

    with app.app_context():
        db.init_db()

    # ---------- helpers ----------
    def coordinator_required(view):
        @wraps(view)
        def wrapped(*a, **kw):
            if not session.get("coordinator"):
                return redirect(url_for("login", next=request.path))
            return view(*a, **kw)
        return wrapped

    def partner():
        return db.query("SELECT * FROM partners ORDER BY id LIMIT 1", one=True)

    def donate_url(p=None):
        p = p or partner()
        slug = (p or {}).get("everyorg_slug") or app.config["EVERYORG_DEFAULT_SLUG"]
        return f"https://www.every.org/{slug}#/donate" if slug else None

    def external(endpoint, **values):
        path = url_for(endpoint, **values)
        base = app.config["PUBLIC_BASE_URL"]
        return base + path if base else url_for(endpoint, _external=True, **values)

    def load_token(token, kind):
        try:
            data = signer.loads(token)
        except BadSignature:
            abort(404)
        if data.get("k") != kind:
            abort(404)
        return data

    def match_bundle(match_id):
        m = db.query("SELECT * FROM matches WHERE id=?", (match_id,), one=True)
        if not m:
            abort(404)
        s = db.query("SELECT * FROM seniors WHERE id=?", (m["senior_id"],), one=True)
        v = db.query("SELECT * FROM volunteers WHERE id=?", (m["volunteer_id"],), one=True)
        calls = db.query("SELECT * FROM calls WHERE match_id=? ORDER BY id DESC", (match_id,))
        checkins = db.query(
            "SELECT c.* FROM checkins c JOIN calls k ON k.id=c.call_id WHERE k.match_id=? ORDER BY c.id DESC",
            (match_id,))
        completed = sum(1 for c in calls if c["status"] == "completed")
        shared = sorted({i.lower() for i in s["interests"]} & {i.lower() for i in v["interests"]})
        langs = [l for l in s["languages"] if l in v["languages"]]
        meetup, meetup_source = ([], None)
        if completed >= CALLS_BEFORE_MEETUP and m["status"] == "active":
            meetup, meetup_source = opendata.centers_near(s["borough"], shared)
        return dict(m=m, s=s, v=v, calls=calls, checkins=checkins, completed=completed,
                    shared=shared, langs=langs, meetup=meetup, meetup_source=meetup_source,
                    calls_needed=max(0, CALLS_BEFORE_MEETUP - completed))

    def raise_alert(match_id, kind, message):
        db.execute("INSERT INTO alerts(match_id, kind, message) VALUES (?,?,?)", (match_id, kind, message))
        p = partner()
        if p and p.get("coordinator_phone"):
            try:
                app.telephony.send_sms(p["coordinator_phone"],
                                       f"How You Been {kind.upper()} alert on match #{match_id}. "
                                       "Please check your dashboard.")
            except Exception:
                app.logger.exception("Coordinator SMS failed; alert is still on the dashboard")

    def record_checkin(call_id, role, rating, comment):
        call = db.query("SELECT * FROM calls WHERE id=?", (call_id,), one=True)
        crisis, alert_kind = safety.assess_checkin(rating, comment)
        db.execute("INSERT INTO checkins(call_id, role, rating, comment, crisis) VALUES (?,?,?,?,?)",
                   (call_id, role, "concern" if rating == "crisis" else rating, comment, int(crisis)))
        if alert_kind:
            what = "may be in crisis" if crisis else "flagged a concern"
            raise_alert(call["match_id"], alert_kind,
                        f"After call #{call_id}, the {role} {what}." + (f' Note: "{comment}"' if comment else ""))
        return crisis

    def checkin_links(call_id):
        return {role: url_for("checkin", token=signer.dumps({"k": "checkin", "c": call_id, "r": role}))
                for role in ("volunteer", "senior")}

    @app.context_processor
    def inject():
        return dict(crisis=safety.CRISIS_LINE, donate_url=donate_url(), mask=db.mask_phone,
                    slots=SLOTS, is_coordinator=session.get("coordinator", False),
                    mock_mode=app.telephony.provider == "mock")

    # ---------- public ----------
    @app.route("/")
    def index():
        stats = {
            "seniors": db.query("SELECT COUNT(*) n FROM seniors", one=True)["n"],
            "volunteers": db.query("SELECT COUNT(*) n FROM volunteers WHERE vetted=1", one=True)["n"],
            "calls": db.query("SELECT COUNT(*) n FROM calls WHERE status='completed'", one=True)["n"],
        }
        return render_template("index.html", stats=stats, partner=partner())

    @app.route("/donate")
    def donate():
        url = donate_url()
        if not url:
            flash("No donation page is set up for this partner yet.")
            return redirect(url_for("index"))
        return redirect(url)

    @app.route("/volunteer", methods=["GET", "POST"])
    def volunteer_signup():
        if request.method == "POST":
            f = request.form
            errors = []
            if not f.get("is_adult"):
                errors.append("Volunteers must be 18 or older.")
            if not f.get("agree"):
                errors.append("Please agree to the volunteer guidelines.")
            for field in ("first_name", "phone", "borough"):
                if not f.get(field, "").strip():
                    errors.append(f"Please fill in {field.replace('_', ' ')}.")
            if not f.getlist("languages") or not f.getlist("availability"):
                errors.append("Pick at least one language and one time you're free.")
            if errors:
                return render_template("volunteer_form.html", errors=errors, form=f, boroughs=BOROUGHS,
                                       languages=LANGUAGES, interests=INTERESTS), 400
            p = partner()
            db.execute(
                "INSERT INTO volunteers(partner_id, first_name, phone, email, borough, languages, interests,"
                " availability, is_adult, vetted) VALUES (?,?,?,?,?,?,?,?,1,0)",
                (p["id"] if p else None, f["first_name"].strip(), f["phone"].strip(), f.get("email", "").strip(),
                 f["borough"], json.dumps(f.getlist("languages")), json.dumps(f.getlist("interests")),
                 json.dumps(f.getlist("availability"))))
            return render_template("volunteer_thanks.html", name=f["first_name"].strip(), partner=p)
        return render_template("volunteer_form.html", errors=[], form={}, boroughs=BOROUGHS,
                               languages=LANGUAGES, interests=INTERESTS)

    # ---------- coordinator ----------
    @app.route("/login", methods=["GET", "POST"])
    def login():
        if request.method == "POST":
            if request.form.get("pin") == app.config["COORDINATOR_PIN"]:
                session["coordinator"] = True
                return redirect(request.args.get("next") or url_for("dashboard"))
            flash("That PIN didn't match.")
        return render_template("login.html")

    @app.route("/logout")
    def logout():
        session.clear()
        return redirect(url_for("index"))

    @app.route("/coordinator")
    @coordinator_required
    def dashboard():
        seniors = db.query("SELECT * FROM seniors ORDER BY id")
        volunteers = db.query("SELECT * FROM volunteers ORDER BY vetted, id")
        active = db.query(
            "SELECT m.*, s.first_name senior_name, v.first_name volunteer_name, "
            "(SELECT COUNT(*) FROM calls c WHERE c.match_id=m.id AND c.status='completed') n_calls "
            "FROM matches m JOIN seniors s ON s.id=m.senior_id JOIN volunteers v ON v.id=m.volunteer_id "
            "WHERE m.status='active' ORDER BY m.id DESC")
        suggestions = matching.suggest(
            seniors, volunteers,
            busy_senior_ids=[m["senior_id"] for m in active],
            busy_volunteer_ids=[m["volunteer_id"] for m in active])
        alerts = db.query(
            "SELECT a.*, s.first_name senior_name FROM alerts a LEFT JOIN matches m ON m.id=a.match_id "
            "LEFT JOIN seniors s ON s.id=m.senior_id WHERE a.resolved=0 ORDER BY a.kind='crisis' DESC, a.id DESC")
        return render_template("dashboard.html", seniors=seniors, volunteers=volunteers, active=active,
                               suggestions=suggestions, alerts=alerts, partner=partner())

    @app.route("/coordinator/seniors/new", methods=["GET", "POST"])
    @coordinator_required
    def senior_new():
        if request.method == "POST":
            f = request.form
            errors = []
            for field in ("first_name", "phone", "borough"):
                if not f.get(field, "").strip():
                    errors.append(f"Please fill in {field.replace('_', ' ')}.")
            if not f.getlist("languages") or not f.getlist("availability"):
                errors.append("Pick at least one language and one time they're free.")
            if not f.get("consent"):
                errors.append("The older adult must agree to receive calls before enrollment.")
            if errors:
                return render_template("senior_form.html", errors=errors, form=f, boroughs=BOROUGHS,
                                       languages=LANGUAGES, interests=INTERESTS), 400
            db.execute(
                "INSERT INTO seniors(partner_id, first_name, phone, borough, languages, interests, availability,"
                " phone_type, notes, consent) VALUES (?,?,?,?,?,?,?,?,?,1)",
                (partner()["id"], f["first_name"].strip(), f["phone"].strip(), f["borough"],
                 json.dumps(f.getlist("languages")), json.dumps(f.getlist("interests")),
                 json.dumps(f.getlist("availability")), f.get("phone_type", "landline"), f.get("notes", "")))
            flash(f"{f['first_name'].strip()} is enrolled. See suggested volunteers below.")
            return redirect(url_for("dashboard"))
        return render_template("senior_form.html", errors=[], form={}, boroughs=BOROUGHS,
                               languages=LANGUAGES, interests=INTERESTS)

    @app.post("/coordinator/volunteers/<int:vid>/vet")
    @coordinator_required
    def vet_volunteer(vid):
        db.execute("UPDATE volunteers SET vetted=? WHERE id=?", (1 if request.form.get("vetted") else 0, vid))
        return redirect(url_for("dashboard") + "#volunteers")

    @app.post("/coordinator/matches")
    @coordinator_required
    def approve_match():
        sid, vid = int(request.form["senior_id"]), int(request.form["volunteer_id"])
        s = db.query("SELECT * FROM seniors WHERE id=?", (sid,), one=True)
        v = db.query("SELECT * FROM volunteers WHERE id=?", (vid,), one=True)
        if not s or not v:
            abort(404)
        score, reasons = matching.score_pair(s, v)
        if score is None:
            flash("That pair can't be matched: " + "; ".join(reasons))
            return redirect(url_for("dashboard"))
        busy = db.query("SELECT id FROM matches WHERE status='active' AND (senior_id=? OR volunteer_id=?)",
                        (sid, vid))
        if busy:
            flash("One of them already has an active match.")
            return redirect(url_for("dashboard"))
        p = partner()
        mid = db.execute("INSERT INTO matches(senior_id, volunteer_id, score, reasons, approved_by) VALUES (?,?,?,?,?)",
                         (sid, vid, score, json.dumps(reasons), p["coordinator_name"] if p else "coordinator"))
        link = external("volunteer_match", token=signer.dumps({"k": "vol", "m": mid}))
        app.telephony.send_sms(v["phone"], f"How You Been: you've been matched with {s['first_name']}! "
                               f"Your call page: {link}")
        flash(f"Match approved: {s['first_name']} & {v['first_name']}. "
              f"{v['first_name']} was sent their private call link by SMS.")
        return redirect(url_for("match_detail", mid=mid))

    @app.route("/coordinator/matches/<int:mid>")
    @coordinator_required
    def match_detail(mid):
        b = match_bundle(mid)
        vol_link = url_for("volunteer_match", token=signer.dumps({"k": "vol", "m": mid}))
        return render_template("match.html", role="coordinator", vol_link=vol_link,
                               starters=None, call_url=url_for("start_call_coord", mid=mid), **b)

    @app.post("/coordinator/matches/<int:mid>/end")
    @coordinator_required
    def end_match(mid):
        db.execute("UPDATE matches SET status='ended', ended_at=CURRENT_TIMESTAMP, end_reason=? WHERE id=?",
                   (request.form.get("reason", "Ended by coordinator"), mid))
        flash("Match ended. Neither person can start new calls through this match.")
        return redirect(url_for("dashboard"))

    @app.post("/coordinator/alerts/<int:aid>/resolve")
    @coordinator_required
    def resolve_alert(aid):
        db.execute("UPDATE alerts SET resolved=1 WHERE id=?", (aid,))
        return redirect(url_for("dashboard"))

    @app.route("/coordinator/settings", methods=["GET", "POST"])
    @coordinator_required
    def settings():
        p = partner()
        if request.method == "POST":
            f = request.form
            db.execute("UPDATE partners SET name=?, coordinator_name=?, coordinator_phone=?, everyorg_slug=? "
                       "WHERE id=?", (f["name"], f["coordinator_name"], f.get("coordinator_phone", ""),
                                      f.get("everyorg_slug", "").strip().strip("/"), p["id"]))
            flash("Settings saved.")
            return redirect(url_for("dashboard"))
        return render_template("settings.html", partner=p)

    # ---------- calls ----------
    def start_call(mid):
        b = match_bundle(mid)
        if b["m"]["status"] != "active":
            abort(403)
        cid = db.execute("INSERT INTO calls(match_id, provider, status) VALUES (?,?,'started')",
                         (mid, app.telephony.provider))
        token = signer.dumps({"k": "checkin", "c": cid, "r": "volunteer"})
        checkin_url = external("twilio_checkin", token=token) if app.config["PUBLIC_BASE_URL"] else None
        try:
            ref = app.telephony.start_bridge(b["v"]["phone"], b["s"]["phone"], b["s"]["first_name"], checkin_url)
        except Exception:
            app.logger.exception("Call bridge failed")
            db.execute("UPDATE calls SET status='failed' WHERE id=?", (cid,))
            flash("The call couldn't be placed. Please try again or contact your coordinator.")
            return None
        # Mock calls end immediately; real calls are marked completed by the post-call check-in.
        status = "completed" if app.telephony.provider == "mock" else "started"
        db.execute("UPDATE calls SET provider_ref=?, status=? WHERE id=?", (ref, status, cid))
        return cid

    @app.post("/coordinator/matches/<int:mid>/call")
    @coordinator_required
    def start_call_coord(mid):
        cid = start_call(mid)
        if cid:
            flash("Calling the volunteer now. Once they answer, Twilio connects them to the older adult. "
                  "Neither sees the other's number.")
        return redirect(url_for("match_detail", mid=mid))

    @app.route("/v/<token>")
    def volunteer_match(token):
        mid = load_token(token, "vol")["m"]
        b = match_bundle(mid)
        lang = b["langs"][0] if b["langs"] else "English"
        ideas, source = starters.generate(b["shared"], lang)
        return render_template("match.html", role="volunteer", token=token, starters=ideas,
                               starters_source=source, call_url=url_for("start_call_vol", token=token), **b)

    @app.post("/v/<token>/call")
    def start_call_vol(token):
        mid = load_token(token, "vol")["m"]
        cid = start_call(mid)
        if not cid:
            return redirect(url_for("volunteer_match", token=token))
        return render_template("calling.html", links=checkin_links(cid), token=token,
                               senior=match_bundle(mid)["s"])

    # ---------- check-ins ----------
    @app.route("/checkin/<token>", methods=["GET", "POST"])
    def checkin(token):
        data = load_token(token, "checkin")
        call = db.query("SELECT * FROM calls WHERE id=?", (data["c"],), one=True)
        if not call:
            abort(404)
        if request.method == "POST":
            rating = request.form.get("rating", "good")
            if rating not in ("good", "okay", "concern", "crisis"):
                abort(400)
            crisis = record_checkin(call["id"], data["r"], rating, request.form.get("comment", "").strip())
            db.execute("UPDATE calls SET status='completed' WHERE id=? AND status='started'", (call["id"],))
            return render_template("checkin_done.html", crisis_flag=crisis, rating=rating, role=data["r"])
        return render_template("checkin.html", role=data["r"])

    @app.post("/twilio/checkin/<token>")
    def twilio_checkin(token):
        """Keypad check-in for people on landlines: 1 good, 2 okay, 3 please follow up."""
        if app.telephony.provider == "twilio":
            from twilio.request_validator import RequestValidator
            validator = RequestValidator(os.environ.get("TWILIO_AUTH_TOKEN", ""))
            url = app.config["PUBLIC_BASE_URL"] + request.full_path.rstrip("?")
            if not validator.validate(url, request.form, request.headers.get("X-Twilio-Signature", "")):
                abort(403)
        data = load_token(token, "checkin")
        rating = {"1": "good", "2": "okay", "3": "concern"}.get(request.form.get("Digits", ""), "okay")
        record_checkin(data["c"], data["r"], rating, "Keypad check-in")
        db.execute("UPDATE calls SET status='completed' WHERE id=? AND status='started'", (data["c"],))
        reply = ("Thank you. Your coordinator will call you soon. If you are in crisis, call or text 9 8 8."
                 if rating == "concern" else "Thank you. Have a lovely day.")
        return Response(f"<Response><Say>{reply}</Say></Response>", mimetype="text/xml")

    @app.post("/coordinator/calls/<int:cid>/senior-checkin")
    @coordinator_required
    def senior_checkin_call(cid):
        """Phone the older adult for a keypad check-in (works on landlines)."""
        call = db.query("SELECT * FROM calls WHERE id=?", (cid,), one=True)
        b = match_bundle(call["match_id"])
        token = signer.dumps({"k": "checkin", "c": cid, "r": "senior"})
        if app.telephony.provider == "mock":
            flash("Mock mode: this is the check-in link the senior's keypad call stands in for.")
            return redirect(url_for("checkin", token=token))
        app.telephony.call_for_checkin(b["s"]["phone"], external("twilio_checkin", token=token))
        flash(f"Calling {b['s']['first_name']} for a quick keypad check-in.")
        return redirect(url_for("match_detail", mid=call["match_id"]))

    @app.cli.command("seed")
    def seed_command():
        from .seed import seed
        seed()
        print("Seeded demo data.")

    @app.cli.command("reset")
    def reset_command():
        from .seed import reset
        reset()
        print("Database reset and re-seeded.")

    @app.post("/coordinator/reset-demo")
    @coordinator_required
    def reset_demo():
        if not app.config["DEMO_MODE"]:
            abort(404)
        from .seed import reset
        reset()
        flash("Demo data reset: fictional people only, no matches yet.")
        return redirect(url_for("dashboard"))

    @app.context_processor
    def inject_demo():
        return dict(demo_mode=app.config["DEMO_MODE"])

    with app.app_context():
        if app.config["DEMO_MODE"]:
            from .seed import seed
            seed()  # no-op when data already exists
        elif not partner():
            from .seed import seed_partner
            seed_partner()

    return app
