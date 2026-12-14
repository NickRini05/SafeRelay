import pymysql
from app import app


def getConnection(autocommit=False):
    """Open a connection to the shared SafeRelay database (settings come from .env)."""
    return pymysql.connect(
        host=app.config["DB_HOST"], port=app.config["DB_PORT"],
        user=app.config["DB_USER"], password=app.config["DB_PASSWORD"],
        database=app.config["DB_NAME"],
        cursorclass=pymysql.cursors.DictCursor, autocommit=autocommit)


def query(sql, params=(), one=False):
    """Run a SELECT and return a list of dicts (or one dict if one=True)."""
    conn = getConnection(autocommit=True)
    try:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            return cur.fetchone() if one else cur.fetchall()
    finally:
        conn.close()


def execute(sql, params=()):
    """Run an INSERT/UPDATE/DELETE, save it, and return the new row id."""
    conn = getConnection(autocommit=True)
    try:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            return cur.lastrowid
    finally:
        conn.close()
