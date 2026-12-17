"""Fictional demo data. Every person and phone number here is made up (555 numbers)."""
import json

from . import db


def seed_partner():
    db.execute("INSERT INTO partners(name, coordinator_name, coordinator_phone, everyorg_slug) VALUES (?,?,?,?)",
               ("Demo Older Adult Center", "Demo Coordinator", "", ""))


SENIORS = [
    ("Rosa", "+12125550101", "Bronx", ["Spanish", "English"], ["music", "cooking", "baseball"],
     ["weekday_morning", "weekday_afternoon"], "landline"),
    ("Mei", "+17185550102", "Queens", ["Chinese (Cantonese)", "English"], ["gardening", "cooking", "movies"],
     ["weekday_afternoon", "weekend"], "mobile"),
    ("Boris", "+17185550103", "Brooklyn", ["Russian"], ["chess", "history", "books"],
     ["weekday_evening", "weekend"], "landline"),
    ("Marie", "+17185550104", "Brooklyn", ["Haitian Creole", "French"], ["faith", "music", "family"],
     ["weekday_morning"], "landline"),
]

VOLUNTEERS = [
    ("Daniela", "+19175550201", "Bronx", ["Spanish", "English"], ["music", "baseball", "dance"],
     ["weekday_afternoon", "weekend"], 1),
    ("Kevin", "+19175550202", "Queens", ["Chinese (Cantonese)", "Chinese (Mandarin)", "English"],
     ["movies", "cooking"], ["weekend"], 1),
    ("Anya", "+19175550203", "Manhattan", ["Russian", "English"], ["books", "history", "art"],
     ["weekday_evening"], 1),
    ("Jean", "+19175550204", "Brooklyn", ["Haitian Creole", "English"], ["music", "family"],
     ["weekday_morning", "weekday_evening"], 0),   # waiting on vetting: shows the human gate
    ("Sam", "+19175550205", "Manhattan", ["English"], ["books", "travel"], ["weekend"], 1),
]


def seed():
    p = db.query("SELECT id FROM partners LIMIT 1", one=True)
    if not p:
        seed_partner()
        p = db.query("SELECT id FROM partners LIMIT 1", one=True)
    if db.query("SELECT id FROM seniors LIMIT 1", one=True):
        return
    for name, phone, boro, langs, ints, avail, ptype in SENIORS:
        db.execute("INSERT INTO seniors(partner_id, first_name, phone, borough, languages, interests, availability,"
                   " phone_type, consent) VALUES (?,?,?,?,?,?,?,?,1)",
                   (p["id"], name, phone, boro, json.dumps(langs), json.dumps(ints), json.dumps(avail), ptype))
    for name, phone, boro, langs, ints, avail, vetted in VOLUNTEERS:
        db.execute("INSERT INTO volunteers(partner_id, first_name, phone, borough, languages, interests,"
                   " availability, is_adult, vetted) VALUES (?,?,?,?,?,?,?,1,?)",
                   (p["id"], name, phone, boro, json.dumps(langs), json.dumps(ints), json.dumps(avail), vetted))


def reset():
    conn = db.get_db()
    for t in ("alerts", "checkins", "calls", "matches", "seniors", "volunteers", "partners"):
        conn.execute(f"DELETE FROM {t}")
    conn.commit()
    seed()
