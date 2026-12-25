"""SQLite connections used by the Flask application."""
import sqlite3

def connect(path):
    connection = sqlite3.connect(path, timeout=5)
    try:
        connection.execute('PRAGMA trusted_schema=OFF')
        if hasattr(connection,'setconfig') and hasattr(sqlite3,'SQLITE_DBCONFIG_DEFENSIVE'):
            connection.setconfig(sqlite3.SQLITE_DBCONFIG_DEFENSIVE,True)
        connection.row_factory = sqlite3.Row
        connection.execute('PRAGMA busy_timeout=5000')
        connection.execute('PRAGMA journal_mode=WAL')
        connection.execute('PRAGMA synchronous=NORMAL')
        connection.execute('PRAGMA foreign_keys=ON')
        return connection
    except Exception:
        connection.close()
        raise
