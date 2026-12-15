# Validation

## Executed during repository preparation

| Layer | Check | Evidence |
| --- | --- | --- |
| Dependencies | Resolved and installed the direct requirements on Windows with Python 3.12.14 | The requirements file pins the direct versions used for validation. Transitive packages remain resolver-selected. |
| Python | Compiled application, ingestion and test modules | Syntax compilation completed successfully. |
| Dataset | Counted source rows and headers, then loaded the local CSV through the transformation | 32,065 source rows × 26 columns. The legacy dataframe has 32,065 rows × 10 columns, including the ingestion flag. |
| SQL restrictions | Exercised accepted and rejected statement shapes in isolation | SQLGlot validation accepted the intended view queries and rejected disallowed statements. |
| Agent runtime | Bound tools to the local Ollama adapter and exercised a real graph with a mocked reasoner and weather tool dependency | Verified shared prompt insertion, conditional tool execution, tool-message return and subsequent-turn state. |
| Tool and ingestion behavior | Ran the deterministic unittest suite | Covered weather validation and failures, source metadata, re-ingestion when remote IDs are missing, and cache behavior on failed upserts. |
| Browser | Started Streamlit and captured the dispatch landing page and audit credential form | [Dispatch console](images/dispatch-console.png) · [Audit interface](images/audit-interface.png) |
| Weather | Made one live Open-Meteo request at the demo coordinates | The tool received and formatted current weather. |
| Markdown and workflow | Checked local links, parsed three Mermaid diagrams and validated the manual-only workflow YAML | No deployment triggered. |
| Publication | Reviewed the publication set and scanned it for secrets | Credential-bearing instructions were replaced and local inputs excluded. |

## Repeat the local checks

From the repository root with dependencies installed:

~~~bash
python -m compileall -q src scripts tests
python -m unittest discover -s tests -v
python -m pip check
python -m scripts.ingest_sop_pinecone --help
python -m streamlit run src/ui.py
~~~

## Live checks with provisioned services

1. Authenticate to the dedicated database as the **agent login**. Confirm it can query `FDE_VIEWS.VW_ACTIVE_FLEET` and can write an audit row through the app. Confirm direct legacy-table and audit-table reads are denied, then sign in to the viewer as an administrator and confirm that the event appears.
2. Ingest the demo SOP twice using a provisioned serverless index. Allow for Pinecone indexing delay. The second run should skip after the expected IDs become visible. Confirm that the SOP tool returns the demo source and heading.
3. Ask a combined incident question in Streamlit and inspect arguments, return values, timestamps and the citation. Ask a follow-up in the same session to verify context. Repeat using the configured CLI profile where applicable.

Live SQL Server permission enforcement, audit persistence, Pinecone embedding and retrieval, LLM-driven incident analysis and EC2 deployment were outside this validation. No incident-response or expanded tool-trace images were captured without those services.
