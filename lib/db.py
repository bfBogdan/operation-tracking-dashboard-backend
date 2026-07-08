import os
import pyodbc
from dotenv import load_dotenv

TABLE = "ST_BOGDAN.INCIDENT_TICKETS"


class DbService:
    """Acces la baza de date SQL Server prin pyodbc."""

    def __init__(self):
        load_dotenv()

    def _connect(self):
        server = os.getenv("DB_SERVER")
        database = os.getenv("DB_NAME")
        username = os.getenv("DB_USER")
        password = os.getenv("DB_PASSWORD")
        driver = os.getenv("DB_DRIVER", "ODBC Driver 18 for SQL Server")

        return pyodbc.connect(
            f"DRIVER={{{driver}}};"
            f"SERVER={server};"
            f"DATABASE={database};"
            f"UID={username};"
            f"PWD={password};"
            f"TrustServerCertificate=yes;"
        )

    def fetch_all_tickets(self):
        """Returneaza toate ticketele ca lista de dict-uri.

        Filtrarea, cautarea, sortarea, paginarea si KPI-urile se fac
        in Python (vezi lib/tickets.py).
        """
        conn = self._connect()
        try:
            cursor = conn.cursor()
            cursor.execute(f"SELECT * FROM {TABLE}")
            columns = [col[0] for col in cursor.description]
            rows = [dict(zip(columns, row)) for row in cursor.fetchall()]
            cursor.close()
            return rows
        finally:
            conn.close()
