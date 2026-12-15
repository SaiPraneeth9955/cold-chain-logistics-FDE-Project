"""Streamlit dispatch console and credential-gated audit viewer."""

import hmac
import json
import logging
import os
import sys
import uuid
from pathlib import Path

import pandas as pd
import streamlit as st
from langchain_core.messages import HumanMessage, ToolMessage
from sqlalchemy import text

root = Path(__file__).resolve().parents[1]
if str(root) not in sys.path:
    sys.path.insert(0, str(root))

from src.database import database_engine
from src.orchestrator import AGENT_LLM_SETTING, build_agent, build_reasoner

logger = logging.getLogger(__name__)


@st.cache_resource(show_spinner=False)
def agent_runtime():
    return build_agent(build_reasoner())


@st.cache_resource(show_spinner=False)
def audit_engine():
    return database_engine()


def write_audit_log(session_id, node_name, tool_name, content):
    try:
        with audit_engine().begin() as connection:
            connection.execute(text("""
                INSERT INTO FDE_VIEWS.AgentAuditLog (SessionID, NodeExecuted, ToolName, Content)
                VALUES (:session_id, :node_name, :tool_name, :content)
            """), dict(session_id=session_id, node_name=node_name, tool_name=tool_name, content=content))
        return True
    except Exception as error:
        logger.warning("Audit write failed (%s)", type(error).__name__)
        return False


def render_trace(trace):
    kind, name, payload = trace
    if kind == "tool_input":
        with st.expander(f"Generated input · {name}"):
            st.json(payload)
    else:
        with st.expander(f"Tool output · {name}"):
            st.code(payload, language="text")


def dispatch():
    st.title("Cold-Chain Incident Control Dashboard")
    st.caption("Historical fleet records, current weather and SOP evidence")
    for entry in st.session_state.ui_messages:
        with st.chat_message(entry["role"]):
            for trace in entry.get("traces", []):
                render_trace(trace)
            st.markdown(entry["content"])

    prompt = st.chat_input("Investigate a temperature reading, location or SOP threshold")
    if not prompt:
        return
    messages = st.session_state.ui_messages
    session_id = st.session_state.thread_id
    messages.append({"role": "user", "content": prompt})
    with st.chat_message("user"):
        st.markdown(prompt)

    final_response = ""
    traces = []
    audit_ok = True
    with st.chat_message("assistant"):
        with st.status("Running agent workflow") as status:
            try:
                events = agent_runtime().stream(
                    {"messages": [HumanMessage(content=prompt)]},
                    config={"configurable": {"thread_id": session_id}}, stream_mode="updates",
                )
                for event in events:
                    if "reasoner" in event:
                        message = event["reasoner"]["messages"][-1]
                        for call in message.tool_calls:
                            trace = ("tool_input", call["name"], call["args"])
                            traces.append(trace)
                            render_trace(trace)
                            audit_ok &= write_audit_log(
                                session_id, "reasoner", call["name"], json.dumps(call["args"]),
                            )
                        if message.content and not message.tool_calls:
                            final_response = message.text
                            audit_ok &= write_audit_log(
                                session_id, "reasoner_final", "LLM Text Synthesis", final_response,
                            )
                    if "tools" in event:
                        for message in event["tools"].get("messages", []):
                            if isinstance(message, ToolMessage):
                                payload = message.content
                                if not isinstance(payload, str):
                                    payload = json.dumps(payload)
                                trace = ("tool_output", message.name, payload)
                                traces.append(trace)
                                render_trace(trace)
                                audit_ok &= write_audit_log(session_id, "tools", message.name, payload)
            except Exception as error:
                logger.warning("Agent run failed (%s)", type(error).__name__)
                final_response = ""
                st.session_state.thread_id = str(uuid.uuid4())
                status.update(label="Agent execution failed", state="error")
            else:
                status.update(label="Agent workflow complete", state="complete", expanded=False)
        if not audit_ok:
            st.warning("Some audit entries could not be saved. Check SQL Server setup and permissions.")
        if final_response:
            st.markdown(final_response)
            messages.append({"role": "assistant", "content": final_response, "traces": traces})
        else:
            st.error("The agent returned no report. Check the model and connected services.")


def audit_view():
    st.title("Agent Audit Trail")
    st.caption("View the most recent 200 SQL Server audit records")
    with st.form("admin_auth_form"):
        user = st.text_input("SQL administrator username")
        password = st.text_input("SQL administrator password", type="password")
        submitted = st.form_submit_button("Authenticate and load logs")
    if not submitted:
        return

    expected_user = os.getenv("SQL_ADMIN_USER", "")
    expected_password = os.getenv("SQL_ADMIN_PASSWORD", "")
    if not expected_user or not expected_password:
        st.error("Audit inspection is unavailable until an administrator is configured.")
        return
    valid_user = hmac.compare_digest(user.encode(), expected_user.encode())
    valid_password = hmac.compare_digest(password.encode(), expected_password.encode())
    if not (valid_user and valid_password):
        st.error("Invalid administrator credentials.")
        return

    engine = None
    try:
        engine = database_engine(admin=True, credentials=(user, password))
        with engine.connect() as connection:
            records = pd.read_sql(text("""
                SELECT TOP (200) LogID, [Timestamp], SessionID, NodeExecuted, ToolName, Content
                FROM FDE_VIEWS.AgentAuditLog
                ORDER BY LogID DESC
            """), connection)
    except Exception as error:
        logger.warning("Audit read failed (%s)", type(error).__name__)
        st.error("The audit records could not be loaded. Check database access.")
        return
    finally:
        if engine is not None:
            engine.dispose()
    if records.empty:
        st.info("No audit records found.")
    else:
        st.dataframe(records, hide_index=True, height=600)


st.set_page_config(page_title="FDE Supply Chain Dispatch Console", page_icon="🧊", layout="wide")
if "thread_id" not in st.session_state:
    st.session_state.thread_id = str(uuid.uuid4())
    st.session_state.ui_messages = []

with st.sidebar:
    st.title("FDE Command Center")
    mode = st.radio("System mode", ["Dispatch Console", "Security & Audit Logs"])
    st.caption(f"Session {st.session_state.thread_id[:8]} · {AGENT_LLM_SETTING}")
    if st.button("Start a new dispatch session"):
        st.session_state.thread_id = str(uuid.uuid4())
        st.session_state.ui_messages = []
        st.rerun()

if mode == "Dispatch Console":
    dispatch()
else:
    audit_view()
