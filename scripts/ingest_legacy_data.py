"""Load the historical CSV and apply the semantic view and agent permissions."""

import logging
import os
import re

import pandas as pd
from sqlalchemy import Float, Unicode
from sqlalchemy.dialects.mssql import DATETIME2

from src.database import PROJECT_ROOT, database_engine

SOURCE = PROJECT_ROOT / "data/raw/dynamic_supply_chain_logistics_dataset.csv"
SECURITY_SQL = PROJECT_ROOT / "scripts/setup_security_and_view.sql"
TABLE = "TBL_SC_FLEET_HIST_RAW"
COLUMN_MAP = {
    "timestamp": "TS_UTC",
    "vehicle_gps_latitude": "V_LAT",
    "vehicle_gps_longitude": "V_LON",
    "iot_temperature": "IOT_TEMP_VAL_C",
    "cargo_condition_status": "CGO_COND_CD",
    "risk_classification": "RISK_CLS_TXT",
    "delay_probability": "DELAY_PROB_DEC",
    "port_congestion_level": "PRT_CNG_LVL",
    "route_risk_level": "RT_RSK_IDX",
}


def load_csv(path):
    frame = pd.read_csv(path, usecols=COLUMN_MAP).rename(columns=COLUMN_MAP)
    if frame.empty:
        raise ValueError("The telemetry CSV has no records.")
    frame["TS_UTC"] = pd.to_datetime(frame["TS_UTC"], format="%Y-%m-%d %H:%M:%S")
    frame["SYS_INGEST_FLAG"] = "Y"
    return frame


def ingest():
    if not SOURCE.is_file():
        raise SystemExit(f"Acquire the telemetry CSV and save it to {SOURCE.relative_to(PROJECT_ROOT)}.")
    agent = os.getenv("SQL_AGENT_USER", "USR_FDE_RO")
    if not agent or agent.casefold() in {"dbo", "guest", "public", "sa", os.getenv("SQL_ADMIN_USER", "").casefold()}:
        raise SystemExit("Configure a dedicated non-administrative SQL_AGENT_USER.")
    frame = load_csv(SOURCE)
    database = os.getenv("SQL_DATABASE", "ColdChainLogistics")
    if database.casefold() in {"master", "model", "msdb", "tempdb"}:
        raise SystemExit("Configure a dedicated, pre-created application database.")
    batches = re.split(r"^GO\s*$", SECURITY_SQL.read_text(encoding="utf-8"), flags=re.MULTILINE)
    dtype = dict.fromkeys(
        ("V_LAT", "V_LON", "IOT_TEMP_VAL_C", "DELAY_PROB_DEC", "PRT_CNG_LVL", "RT_RSK_IDX"),
        Float(),
    )
    dtype.update(TS_UTC=DATETIME2(), CGO_COND_CD=Unicode(64), RISK_CLS_TXT=Unicode(64), SYS_INGEST_FLAG=Unicode(1))

    engine = database_engine(admin=True)
    try:
        with engine.begin() as conn:
            conn.exec_driver_sql("SET XACT_ABORT ON")
            conn.exec_driver_sql(
                "IF OBJECT_ID(N'dbo.TBL_SC_FLEET_HIST_RAW', N'U') IS NOT NULL "
                "DELETE FROM dbo.TBL_SC_FLEET_HIST_RAW"
            )
            frame.to_sql(TABLE, conn, if_exists="append", index=False, schema="dbo", dtype=dtype)
            for batch in batches[:-1]:
                conn.exec_driver_sql(batch)
            conn.exec_driver_sql(batches[-1], (agent,))
    finally:
        engine.dispose()
    print(f"Loaded {len(frame):,} historical records and configured the semantic view and audit table.")


if __name__ == "__main__":
    try:
        ingest()
    except Exception as error:
        logging.error("Legacy setup failed (%s). Check CSV, database, login and TLS settings.", type(error).__name__)
        raise SystemExit(1) from None
