"""Notes app: Flask + PostgreSQL (CloudNativePG).

Writes go to the CNPG primary (<cluster>-rw service),
reads go to the replicas (<cluster>-ro service).
"""
import os
import socket
import time

import psycopg
from flask import Flask, jsonify, redirect, render_template, request

app = Flask(__name__)

DB_RW = os.environ["DATABASE_URL"]               # primary
DB_RO = os.environ.get("DATABASE_URL_RO", DB_RW)  # replicas
POD = socket.gethostname()


def rw():
    return psycopg.connect(DB_RW, connect_timeout=3)


def ro():
    return psycopg.connect(DB_RO, connect_timeout=3)


def init_db():
    with rw() as c:
        c.execute(
            """CREATE TABLE IF NOT EXISTS notes (
                   id SERIAL PRIMARY KEY,
                   body TEXT NOT NULL,
                   pod TEXT NOT NULL,
                   created_at TIMESTAMPTZ DEFAULT now())"""
        )


def db_info(conn):
    row = conn.execute(
        "SELECT inet_server_addr()::text, pg_is_in_recovery()"
    ).fetchone()
    return {"server": row[0], "role": "replica" if row[1] else "primary"}


@app.get("/")
def index():
    with ro() as c:
        notes = c.execute(
            "SELECT id, body, pod, created_at FROM notes ORDER BY id DESC LIMIT 50"
        ).fetchall()
        read_db = db_info(c)
    with rw() as c:
        write_db = db_info(c)
    return render_template(
        "index.html", notes=notes, pod=POD, read_db=read_db, write_db=write_db
    )


@app.post("/notes")
def add_note():
    body = (request.form.get("body") or (request.json or {}).get("body") or "").strip()
    if body:
        with rw() as c:
            c.execute("INSERT INTO notes (body, pod) VALUES (%s, %s)", (body, POD))
    if request.is_json:
        return jsonify(ok=True, pod=POD), 201
    return redirect("/")


@app.get("/api/info")
def info():
    with rw() as c:
        w = db_info(c)
        count = c.execute("SELECT count(*) FROM notes").fetchone()[0]
    with ro() as c:
        r = db_info(c)
    return jsonify(pod=POD, write_db=w, read_db=r, notes=count)


@app.get("/healthz")
def healthz():
    return "ok"


@app.get("/readyz")
def readyz():
    try:
        with rw() as c:
            c.execute("SELECT 1")
        return "ready"
    except Exception as e:  # noqa: BLE001
        return f"db not ready: {e}", 503


for attempt in range(20):  # DB may still be starting: retry instead of crashing
    try:
        init_db()
        break
    except psycopg.OperationalError:
        time.sleep(3)
