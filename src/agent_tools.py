"""External tools exposed to the LangGraph reasoner."""

import logging
from functools import lru_cache
from math import isfinite

import requests
from langchain_core.tools import tool

from src.database import database_engine
from src.sop_store import get_sop_retriever
from src.telemetry_sql import validate_telemetry_sql

logger = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def telemetry_engine():
    return database_engine()


@tool
def query_telemetry_db(sql_query: str) -> str:
    """Read historical telemetry using T-SQL SELECT on FDE_VIEWS.VW_ACTIVE_FLEET.

    Columns: Timestamp, Latitude, Longitude, Current_Temperature_C,
    Cargo_Condition_Code, Risk_Classification, Delay_Probability,
    Port_Congestion_Level, Route_Risk_Index.
    Use simple projections, filters, grouping, aggregates and ordering.
    Use TOP and ORDER BY when requesting a small, deterministic result.
    """
    try:
        safe_query = validate_telemetry_sql(sql_query)
    except ValueError as error:
        return f"Telemetry query rejected: {error}"

    try:
        with telemetry_engine().connect() as conn:
            conn.connection.driver_connection.timeout = 15
            result = conn.exec_driver_sql(safe_query)
            columns = list(result.keys())
            rows = result.fetchmany(10)
        if not rows:
            return "No records matched the query criteria."
        return "\n".join([f"COLUMNS: {', '.join(columns)}", *(str(tuple(row)) for row in rows)])
    except Exception as error:
        logger.warning("Telemetry database request failed (%s)", type(error).__name__)
        return "Telemetry database request failed. Check service setup and permissions."


@tool
def fetch_corridor_conditions(latitude: float, longitude: float) -> str:
    """Fetch current Open-Meteo weather for GPS coordinates and compute a wind-based risk heuristic."""
    if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
        return "Invalid GPS coordinates. Latitude must be within ±90 and longitude within ±180."
    try:
        response = requests.get(
            "https://api.open-meteo.com/v1/forecast",
            params={"latitude": latitude, "longitude": longitude, "current_weather": "true"},
            timeout=6,
        )
        response.raise_for_status()
        weather = response.json()["current_weather"]
        temperature = float(weather["temperature"])
        wind = float(weather["windspeed"])
        if not (isfinite(temperature) and isfinite(wind) and wind >= 0):
            raise ValueError("Invalid weather values.")
    except (requests.RequestException, KeyError, TypeError, ValueError) as error:
        logger.warning("Current weather unavailable (%s)", type(error).__name__)
        return "Current weather unavailable. Corridor risk could not be estimated."

    risk = 8.5 if wind > 10.0 else 2.5
    return (
        f"CURRENT WEATHER | GPS: {latitude}, {longitude} | "
        f"Observation time: {weather.get('time', 'unavailable')}\n"
        f"External temperature: {temperature} °C | Wind speed: {wind} km/h\n"
        f"Weather-based corridor risk heuristic: {risk}/10 (wind threshold: 10 km/h)."
    )


@tool
def search_compliance_sop(query: str) -> str:
    """Retrieve source-labelled excerpts from indexed cold-chain procedures."""
    if not query.strip():
        return "Supply a non-empty compliance question."
    try:
        matches = get_sop_retriever().invoke(query)
        if not matches:
            return "No matching compliance clauses found."
        excerpts = []
        for doc in matches:
            metadata = doc.metadata
            source = metadata.get("source_file", "SOP")
            location = " > ".join(
                metadata[key] for key in ("Header_1", "Header_2", "Header_3") if key in metadata
            )
            if "page_number" in metadata:
                location = f"page {metadata['page_number']}"
            if "row_index" in metadata:
                location = f"data row {metadata['row_index']}"
            label = f"{source} | {metadata.get('file_format', 'RAW')}"
            if location:
                label += f" | {location}"
            excerpts.append(f"[Source: {label}]\n{doc.page_content}")
        return "\n\n".join(excerpts)
    except Exception as error:
        logger.warning("SOP retrieval failed (%s)", type(error).__name__)
        return "SOP retrieval failed. Check the index, embedding profile and credentials."


if __name__ == "__main__":
    print(query_telemetry_db.invoke(
        "SELECT TOP 2 Latitude, Longitude, Current_Temperature_C FROM FDE_VIEWS.VW_ACTIVE_FLEET"
    ))
    print(fetch_corridor_conditions.invoke({"latitude": 33.77, "longitude": -118.19}))
    print(search_compliance_sop.invoke("What triggers a review in the demo procedure?"))
