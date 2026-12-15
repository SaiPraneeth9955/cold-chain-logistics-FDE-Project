import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import requests
from langchain_core.documents import Document
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from streamlit.testing.v1 import AppTest

from scripts.ingest_sop_pinecone import parse_and_chunk_document, sync_files
from src.agent_tools import fetch_corridor_conditions, search_compliance_sop
from src.orchestrator import build_agent, build_reasoner
from src.telemetry_sql import validate_telemetry_sql


class SqlTests(unittest.TestCase):
    def test_supported_queries(self):
        for query in (
            "SELECT TOP 4 Latitude FROM FDE_VIEWS.VW_ACTIVE_FLEET ORDER BY Timestamp DESC",
            "SELECT Cargo_Condition_Code, AVG(Current_Temperature_C) AS average_temp "
            "FROM FDE_VIEWS.VW_ACTIVE_FLEET WHERE Current_Temperature_C BETWEEN 2 AND 5 "
            "GROUP BY Cargo_Condition_Code",
        ):
            with self.subTest(query=query):
                self.assertIn("VW_ACTIVE_FLEET", validate_telemetry_sql(query))

    def test_restricts_statement_shape_and_table(self):
        for query in (
            "SELECT * FROM dbo.TBL_SC_FLEET_HIST_RAW",
            "SELECT * FROM FDE_VIEWS.AgentAuditLog",
            "SELECT Latitude FROM FDE_VIEWS.VW_ACTIVE_FLEET; SELECT 2",
            "UPDATE FDE_VIEWS.VW_ACTIVE_FLEET SET Latitude = 1",
        ):
            with self.subTest(query=query), self.assertRaises(ValueError):
                validate_telemetry_sql(query)


class ToolTests(unittest.TestCase):
    @patch("src.agent_tools.requests.get")
    def test_weather_validates_before_network(self, get):
        result = fetch_corridor_conditions.invoke({"latitude": 91, "longitude": 0})
        self.assertIn("Invalid GPS", result)
        get.assert_not_called()

    @patch("src.agent_tools.requests.get")
    def test_weather_score_and_missing_data(self, get):
        response = get.return_value
        for wind, score in ((10, "2.5/10"), (11, "8.5/10")):
            response.json.return_value = {"current_weather": {"temperature": 18, "windspeed": wind}}
            self.assertIn(score, fetch_corridor_conditions.invoke({"latitude": 34, "longitude": -118}))
        response.json.return_value = {}
        self.assertIn("unavailable", fetch_corridor_conditions.invoke({"latitude": 34, "longitude": -118}))

    @patch("src.agent_tools.requests.get", side_effect=requests.Timeout("private endpoint"))
    def test_weather_timeout_uses_safe_message(self, _):
        response = fetch_corridor_conditions.invoke({"latitude": 34, "longitude": -118})
        self.assertIn("unavailable", response)
        self.assertNotIn("private endpoint", response)

    @patch("src.agent_tools.get_sop_retriever")
    def test_retrieval_metadata_and_safe_errors(self, retriever):
        retriever.return_value.invoke.return_value = [
            Document(page_content="Example rule", metadata={
                "source_file": "rules.md", "file_format": "MD", "Header_2": "Escalation",
            })
        ]
        response = search_compliance_sop.invoke("escalation")
        self.assertIn("[Source: rules.md | MD | Escalation]", response)
        retriever.side_effect = RuntimeError("private endpoint")
        self.assertIn("SOP retrieval failed", search_compliance_sop.invoke("escalation"))
        self.assertNotIn("private endpoint", search_compliance_sop.invoke("escalation"))


class IngestionTests(unittest.TestCase):
    def test_markdown_retains_heading_metadata(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "rules.md"
            path.write_text("# Manual\n\n## Escalation\nContact the dispatcher.\n", encoding="utf-8")
            chunk, = parse_and_chunk_document(path)
            self.assertEqual(chunk.metadata, {"Header_1": "Manual", "Header_2": "Escalation"})

    def test_remote_presence_controls_skip_and_rebuild(self):
        index, store = MagicMock(), MagicMock()
        index.list.return_value = []
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "rules.csv"
            path.write_text("section,action\nEscalation,Call the shift lead\n", encoding="utf-8")
            files = {path.name: path}
            cache = sync_files(files, {}, index, store, "scope")
            ids = cache[path.name]["ids"]
            added, = store.add_documents.call_args.args
            self.assertEqual(added[0].metadata["row_index"], 0)
            self.assertEqual(added[0].metadata["source_file"], path.name)
            store.reset_mock()
            index.list.return_value = [ids]
            self.assertEqual(sync_files(files, cache, index, store, "scope"), cache)
            store.add_documents.assert_not_called()
            index.list.return_value = []
            self.assertEqual(sync_files(files, cache, index, store, "scope"), cache)
            store.add_documents.assert_called_once()

    def test_failed_writes_do_not_advance_cache(self):
        index, store = MagicMock(), MagicMock()
        index.list.return_value = [["old-id"]]
        store.add_documents.side_effect = RuntimeError("unavailable")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "rules.txt"
            path.write_text("Call the shift lead.", encoding="utf-8")
            cache = {path.name: {"digest": "old", "ids": ["old-id"]}}
            with self.assertRaises(RuntimeError):
                sync_files({path.name: path}, cache, index, store, "scope")
            self.assertEqual(cache[path.name]["digest"], "old")
            index.delete.assert_not_called()


class RuntimeTests(unittest.TestCase):
    @patch("src.orchestrator.AGENT_LLM_SETTING", "OLLAMA")
    def test_ollama_supports_tool_binding(self):
        self.assertEqual(len(build_reasoner().kwargs["tools"]), 3)

    @patch("src.agent_tools.requests.get")
    def test_graph_shares_system_prompt_and_checkpoints_tool_results(self, get):
        get.return_value.json.return_value = {"current_weather": {"temperature": 18, "windspeed": 11}}
        reasoner = MagicMock()
        reasoner.invoke.side_effect = [
            AIMessage(content="", tool_calls=[{
                "name": "fetch_corridor_conditions", "args": {"latitude": 34, "longitude": -118},
                "id": "test-weather",
            }]),
            AIMessage(content="Weather retrieved"),
            AIMessage(content="Follow-up"),
        ]
        agent = build_agent(reasoner)
        config = {"configurable": {"thread_id": "test"}}
        agent.invoke({"messages": [HumanMessage(content="Check current weather")]}, config)
        agent.invoke({"messages": [HumanMessage(content="Summarize")]}, config)
        invocations = [call.args[0] for call in reasoner.invoke.call_args_list]
        self.assertTrue(all(isinstance(messages[0], SystemMessage) for messages in invocations))
        self.assertIsInstance(invocations[1][-1], ToolMessage)
        self.assertIn("8.5/10", invocations[1][-1].content)
        self.assertIn("Weather retrieved", [message.content for message in invocations[2]])

    @patch.dict(os.environ, {"SQL_ADMIN_USER": "", "SQL_ADMIN_PASSWORD": ""})
    def test_streamlit_dispatch_and_unconfigured_audit_gate(self):
        app = AppTest.from_file(Path(__file__).resolve().parents[1] / "src/ui.py").run()
        self.assertFalse(app.exception)
        self.assertTrue(any("Cold-Chain" in element.value for element in app.title))
        app.radio[0].set_value("Security & Audit Logs").run()
        next(button for button in app.button if button.label == "Authenticate and load logs").click().run()
        self.assertFalse(app.exception)
        self.assertIn("unavailable", app.error[0].value)


if __name__ == "__main__":
    unittest.main()
