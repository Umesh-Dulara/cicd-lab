import sys
import os
import time

import pg8000.dbapi
from flask import Flask, jsonify

app = Flask(__name__)
#envs
DB_HOST = os.getenv("DB_HOST", "db")
DB_NAME = os.getenv("DB_NAME", "counter_db")
DB_USER = os.getenv("DB_USER", "postgres")
DB_PASS = os.getenv("DB_PASS", "postgres")
DB_PORT = os.getenv("DB_PORT", "5432")

#class
class DatabaseUnavailableError(Exception):
    """Raised when PostgreSQL is still unreachable after all retries."""

    def __init__(self):
        super().__init__("Could not connect to PostgreSQL after multiple retries.")


def get_db_connection():
    retries = 5
    while retries > 0:
        try:
            conn = pg8000.dbapi.connect(
                host=DB_HOST,
                database=DB_NAME,
                user=DB_USER,
                password=DB_PASS,
                port=int(DB_PORT),
            )
        except pg8000.dbapi.OperationalError:
            retries -= 1
            time.sleep(2)
        else:
            return conn
    raise DatabaseUnavailableError


@app.route("/")
def visit():
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("""
        UPDATE visitor_count 
        SET count = count + 1 
        WHERE id = 1 
        RETURNING count;
    """)
    current_count = cur.fetchone()[0]
    conn.commit()
    cur.close()
    conn.close()
    return jsonify({"message": "Welcome!", "total_visits": current_count}), 200


@app.route("/health")
def health():
    return jsonify({"status": "healthy"}), 200


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
