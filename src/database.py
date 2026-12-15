"""Shared SQL Server configuration for telemetry, ingestion and auditing."""

import os
from pathlib import Path
from urllib.parse import quote_plus

from dotenv import load_dotenv
from sqlalchemy import create_engine

PROJECT_ROOT = Path(__file__).resolve().parents[1]
load_dotenv(PROJECT_ROOT / ".env")


def database_engine(*, admin=False, credentials=None):
    if credentials is None:
        role = "ADMIN" if admin else "AGENT"
        credentials = (
            os.getenv(f"SQL_{role}_USER", "" if admin else "USR_FDE_RO"),
            os.getenv(f"SQL_{role}_PASSWORD"),
        )
    user, password = credentials
    if not user or not password:
        raise ValueError("Configure the SQL login and password for this operation.")

    host = os.getenv("SQL_SERVER_HOST", "localhost")
    port = int(os.getenv("SQL_SERVER_PORT", "1433"))
    database = os.getenv("SQL_DATABASE", "ColdChainLogistics")
    trust_setting = os.getenv("SQL_TRUST_SERVER_CERTIFICATE", "false").strip().lower()
    if trust_setting not in {"true", "false"}:
        raise ValueError("SQL_TRUST_SERVER_CERTIFICATE must be true or false.")
    trust = "yes" if trust_setting == "true" else "no"

    def attribute(value):
        return "{" + value.replace("}", "}}") + "}"

    connection = (
        "DRIVER={ODBC Driver 18 for SQL Server};"
        f"SERVER={attribute(f'{host},{port}')};"
        f"DATABASE={attribute(database)};"
        f"UID={attribute(user)};PWD={attribute(password)};"
        f"Encrypt=yes;TrustServerCertificate={trust};"
    )
    return create_engine(
        f"mssql+pyodbc:///?odbc_connect={quote_plus(connection)}",
        connect_args={"timeout": 5}, hide_parameters=True,
    )
