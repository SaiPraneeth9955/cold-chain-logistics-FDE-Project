# Cold-Chain Logistics AI Assistant

**An agentic dispatch console for investigating historical fleet telemetry, current weather and cold-chain procedures.**

![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB)
![LangGraph](https://img.shields.io/badge/Orchestration-LangGraph-24534B)
![SQL Server](https://img.shields.io/badge/Data-SQL%20Server-A32323)
![Streamlit](https://img.shields.io/badge/Console-Streamlit-FF4B4B)

A dispatcher investigating a refrigeration anomaly has to reconcile sensor readings, weather and the applicable operating procedure before deciding what to escalate. This application uses a LangGraph agent to query a SQL Server semantic view, look up current Open-Meteo conditions and retrieve source-labelled procedure excerpts from Pinecone. Streamlit displays the resulting incident report and the tool interactions behind it.

**Fleet records are historical.** Weather comes from a current-conditions endpoint. The included SOP is fictional, and the application supports human review of incidents.

## Business problem

Temperature excursions can jeopardize refrigerated cargo. Dispatchers need to narrow down readings by time and location, assess environmental disruptions and find relevant escalation procedures. Legacy column names, separately managed policy documents and weather feeds make this investigation manual. The assistant assembles evidence and identifies gaps for the operator who owns the decision.

## Capabilities and evidence

| Capability | Mechanism | Operational use |
| --- | --- | --- |
| Natural-language telemetry | Generated T-SQL constrained to a semantic view | Investigate location, temperature and stored risk indicators |
| Agent tool routing | LangGraph reasoner, conditional edges and ToolNode | Gather evidence across subsystems in one turn |
| Procedure retrieval | Pinecone cosine similarity with two source-labelled chunks | Ground actions in procedure excerpts |
| Current weather | Open-Meteo coordinate lookup and wind heuristic | Add current environmental context |
| Provider selection | Ollama, OpenAI and DeepSeek chat, plus local or cloud embeddings | Choose local inference or a hosted model |
| Session memory | In-process checkpoints keyed by thread ID | Retain context across turns |
| Execution trace | Streamlit expanders expose tool arguments and results | Inspect evidence and debug routing |
| SQL audit persistence | Parameterized inserts and administrator viewer | Review recent dispatch traces |
| Incremental ingestion | Hashes, stable chunk IDs and index reconciliation | Skip unchanged documents and refresh changed chunks |

See [Validation](docs/VALIDATION.md) for local and mocked evidence and the external checks still required.

## System architecture

~~~mermaid
flowchart LR
    D["Streamlit dispatch console"] --> G["LangGraph reasoner and ToolNode"]
    C["CLI"] --> G
    G <-->|"Chat and tool calls"| L["Configured LLM"]
    G --> T["Telemetry tool"]
    T --> V["SQL Server semantic view"]
    V --> R["Historical legacy table"]
    G --> S["SOP retrieval tool"]
    S --> E["Configured query embeddings"]
    E --> P["Pinecone SOP namespace"]
    G --> W["Weather tool"]
    W --> M["Open-Meteo"]
    G --> D
    D --> A["SQL Server audit table"]
    I["Administrator audit interface"] -->|"Credential gate and SELECT"| A
~~~

Ingestion is a separate operator-run process.

~~~mermaid
flowchart LR
    CSV["Acquired historical CSV"] --> MAP["Select and rename nine columns"]
    MAP --> SQL["SQL Server raw table"]
    SQL --> VIEW["Create view and audit table, apply grants"]
    DOC["Authorized policy files"] --> PARSE["Parse and preserve source metadata"]
    PARSE --> CHUNK["Split prose or preserve tabular rows"]
    CHUNK --> EMB["Embed each chunk"]
    EMB --> IDX["Upsert into Pinecone namespace"]
    CACHE["Local hash and chunk ID cache"] <-->|"Reconcile IDs"| IDX
~~~

## Agent execution lifecycle

The CLI and Streamlit submit a human message and thread ID. LangGraph appends the message to checkpointed state. Every reasoner invocation prepends the shared system instructions. A model response with tool calls routes to ToolNode, which executes the named tools with their arguments. The resulting tool messages join state and the reasoner runs again. A response without tool calls ends the turn.

~~~mermaid
sequenceDiagram
    participant U as Dispatcher
    participant C as Console or CLI
    participant G as LangGraph
    participant K as MemorySaver
    participant M as Chat model
    participant T as ToolNode
    U->>C: Submit an incident question
    C->>G: Stream updates with thread ID and human message
    G->>K: Restore thread state if present
    G->>M: Invoke with prompt, state and tool schemas
    loop While the model emits tool calls
        M-->>G: Structured tool calls
        G->>T: Execute tools with generated arguments
        T-->>G: Tool messages
        G->>M: Invoke with updated messages
    end
    M-->>G: Final assistant response
    G->>K: Checkpoint conversation state
    G-->>C: Return node updates
    C-->>U: Present the incident report
~~~

The [system instructions](src/prompts/system_prompt.txt) request telemetry-first investigation where relevant, grounded SOP citations and a structured report. The graph routes on the presence of tool calls. The model chooses which tools to invoke and when. SQL restrictions operate independently of the prompt.

## AI and LLM architecture

| Profile | Configured model | Integration |
| --- | --- | --- |
| `OLLAMA` | `qwen2.5:7b` | `langchain-ollama` with tool binding |
| `OPENAI` | `gpt-5-mini` | ChatOpenAI and `OPENAI_API_KEY` |
| `DEEPSEEK` | `deepseek-flash` | ChatOpenAI against DeepSeek with thinking mode disabled |

The provider documentation supports these model and tool interfaces. Live account access and model performance were outside local validation. Local inference runs on the Ollama host. Pinecone and Open-Meteo still require network access, and a local embedding model may need an initial download. Cloud inference sends the conversation and tool results used for synthesis to the selected provider. [Ollama integration](https://docs.langchain.com/oss/python/integrations/chat/ollama) · [Qwen](https://ollama.com/library/qwen2.5:7b) · [OpenAI model](https://developers.openai.com/api/docs/models/gpt-5-mini) · [DeepSeek tool calls](https://api-docs.deepseek.com/guides/tool_calls/)

## SOP retrieval pipeline

The ingestion command defaults to the demo Markdown file. Use `--policy` to select one approved file or the supported files immediately inside a directory. Markdown is split by level 1–3 headings before recursive splitting at 600 characters with 60 characters of overlap. Plain text uses the same recursive splitter. PDFs are split by extracted page text and preserve a one-based page number. CSV and XLSX produce one chunk per nonempty row and preserve its zero-based data row index. Scanned PDFs require OCR outside this pipeline.

Chunks carry their source filename, format and document type. The cache is scoped to the index host, model and namespace. A skip requires a matching SHA-256 digest and matching remote chunk IDs. Changed chunks are upserted in batches before stale IDs are deleted. Use one ingestion writer per profile and retain the cache to track removed files.

| Embedding profile | Model | Pinecone index | Dimensions |
| --- | --- | --- | --- |
| `LOCAL` | `BAAI/bge-m3` by default, CPU | `fde-sop-index-local` | 1024 |
| `OPENAI` | `text-embedding-3-small` | `fde-sop-index-openai` | 1536 |

Each local model name has a separate namespace. Ingestion and runtime use the same profile. The retrieval tool requests the top two cosine similarity matches and sends source-labelled excerpts back into the conversation. [BGE-M3 model card](https://huggingface.co/BAAI/bge-m3) · [OpenAI embeddings](https://developers.openai.com/api/docs/guides/embeddings)

## Enterprise data engineering

The locally inspected Kaggle CSV contains **32,065 records and 26 columns**. On a fresh install the loader parses the timestamp as SQL Server `DATETIME2`, preserves numeric fields as floats and labels as Unicode text, and adds `SYS_INGEST_FLAG=Y` to the raw table. Source timestamp strings carry no timezone offset. Verify their time basis before using them in operational comparisons.

| CSV field | `dbo.TBL_SC_FLEET_HIST_RAW` | `FDE_VIEWS.VW_ACTIVE_FLEET` |
| --- | --- | --- |
| `timestamp` | `TS_UTC` | `Timestamp` |
| `vehicle_gps_latitude` | `V_LAT` | `Latitude` |
| `vehicle_gps_longitude` | `V_LON` | `Longitude` |
| `iot_temperature` | `IOT_TEMP_VAL_C` | `Current_Temperature_C` |
| `cargo_condition_status` | `CGO_COND_CD` | `Cargo_Condition_Code` |
| `risk_classification` | `RISK_CLS_TXT` | `Risk_Classification` |
| `delay_probability` | `DELAY_PROB_DEC` | `Delay_Probability` |
| `port_congestion_level` | `PRT_CNG_LVL` | `Port_Congestion_Level` |
| `route_risk_level` | `RT_RSK_IDX` | `Route_Risk_Index` |

A transaction refreshes the raw rows and provisions the view, audit table and access controls. The name `VW_ACTIVE_FLEET` is inherited. Its contents, including port congestion, come from the historical CSV.

## Tool architecture

| Tool and arguments | Dependency | Output and failure behavior |
| --- | --- | --- |
| `query_telemetry_db(sql_query: str)` | SQL Server via ODBC 18 | Column names and up to ten rows, or a concise rejection, empty-result or service message. A parser restricts query shape and the SQL login restricts access. |
| `fetch_corridor_conditions(latitude: float, longitude: float)` | Open-Meteo | Coordinates, reported time, external temperature, wind and a heuristic score. Invalid coordinates or unavailable weather yield a safe error message. |
| `search_compliance_sop(query: str)` | Pinecone and configured embeddings | Up to two source-labelled excerpts. Returns a concise empty-input, empty-match or retrieval message on failure. |

The corridor heuristic scores wind over **10 km/h** at **8.5/10** and other valid observations at **2.5/10**. Traffic conditions and port congestion require separate sources. [Open-Meteo API](https://open-meteo.com/en/docs)

## Security and observability

| SQL object | Agent login | Database administrator |
| --- | --- | --- |
| Semantic view | SELECT | Query and manage |
| Raw telemetry | Direct reads and mutations denied | Load, query and manage |
| Audit table | INSERT | Inspect and manage |
| Schema and privileges | No administrative grants | Provision and maintain |

The application uses a dedicated database and SQL identity, statement-shape validation, and encrypted ODBC connections with certificate verification enabled by default. The audit panel checks configured administrator credentials and uses those credentials for a bounded SQL read. Dispatcher access is scoped at the host or proxy. See [Security](docs/SECURITY.md) for permissions, TLS and data handling.

The Streamlit trace displays generated tool arguments and results. Audit rows record the session ID, node, tool, timestamp and payload for captured dispatch events, including the final response. Private model reasoning is outside the audit schema. Failed writes produce a console warning. The CLI prints turn progress without persisting audit rows.

## Technology stack

| Layer | Technology |
| --- | --- |
| Language and data processing | Python 3.12, pandas, pypdf, openpyxl |
| Agents and chat adapters | LangGraph, LangChain Core, langchain-ollama, langchain-openai |
| Embeddings and retrieval | Hugging Face sentence-transformers, OpenAI embeddings, Pinecone |
| Database | SQL Server, SQLAlchemy Core, pyodbc, ODBC Driver 18, SQLGlot |
| Interface and external data | Streamlit, Open-Meteo |
| Infrastructure and CI/CD | AWS EC2, systemd, GitHub Actions manual SSH workflow |

## Repository structure

~~~text
.
├── .env.example
├── .github/workflows/deploy.yml
├── .gitignore
├── .streamlit/config.toml
├── README.md
├── data/
│   ├── policy/demo_sop.md
│   └── source/data.txt
├── docs/
│   ├── DEPLOYMENT.md
│   ├── SECURITY.md
│   ├── SETUP.md
│   ├── VALIDATION.md
│   └── images/
│       ├── audit-interface.png
│       └── dispatch-console.png
├── requirements.txt
├── scripts/
│   ├── ingest_legacy_data.py
│   ├── ingest_sop_pinecone.py
│   └── setup_security_and_view.sql
├── src/
│   ├── agent_tools.py
│   ├── database.py
│   ├── orchestrator.py
│   ├── prompts/system_prompt.txt
│   ├── sop_store.py
│   ├── telemetry_sql.py
│   └── ui.py
└── tests/test_core.py
~~~

## Local installation and running the application

Follow [Setup](docs/SETUP.md) for Windows PowerShell and Linux. It covers Python, ODBC, environment configuration, SQL logins and database, dataset acquisition, audit setup, Pinecone and model selection. The [environment reference](docs/SETUP.md#environment-reference) lists the exact variable names and safe defaults.

Run from the repository root after activating the virtual environment and provisioning the relevant services.

~~~bash
python -m scripts.ingest_legacy_data
python -m scripts.ingest_sop_pinecone
python -m src.agent_tools
python -m src.orchestrator
python -m streamlit run src/ui.py
~~~

The dispatch console listens on `http://127.0.0.1:8501`.

## Console screenshots

The console and audit form were captured from a running local Streamlit instance. Successful incident and expanded tool-trace captures require a connected model and data services.

![Streamlit dispatch console](docs/images/dispatch-console.png)

![Administrator audit credential form](docs/images/audit-interface.png)

## Demonstration workflows

| Ask the dispatcher assistant | Evidence to inspect |
| --- | --- |
| “Show recent stored readings above 5 °C and include timestamps.” | SQL filters, ordering and historical timestamps |
| “Find historical observations within 0.4 degrees of 33.8, −118.1.” | Coordinate bounds and matching rows, if present |
| “What is the current weather at 33.77, −118.19?” | Current Open-Meteo output and wind score |
| “In the demo SOP, what triggers review and what evidence should I record?” | A cited passage from the fictional policy |
| “Look for a historical reading above 5 °C near Los Angeles. Check current weather and explain the demo escalation procedure.” | A multi-tool report that distinguishes dates, locations and policy context |

## Deployment and testing

The EC2 deployment runs Streamlit as a systemd service. GitHub Actions can manually update the checkout over SSH, install dependencies and restart the service. See [Deployment](docs/DEPLOYMENT.md) for host and secret setup. The EC2 deployment was outside the validation scope.

Run `python -m unittest discover -s tests -v` for deterministic checks. [Validation](docs/VALIDATION.md) records what ran and describes live SQL, Pinecone and LLM checks.

## Engineering trade-offs and limitations

- LangGraph supports repeated tool calls and threaded state. Each iteration can add model latency and depends on valid arguments.
- A semantic view stabilizes the SQL interface but exposes only a subset of the CSV. Even read-only queries may be expensive or irrelevant. The dataset has no shipment identifier or live fleet feed.
- Pinecone keeps longer procedures out of the fixed prompt. It adds another service and calls for retrieval and citation quality evaluation.
- Local LLMs and embeddings need model downloads and sufficient compute. Cloud profiles reduce local compute and add provider access, data-handling and possible usage charges.
- In-memory checkpoints simplify follow-ups and reset on process restart. Operational use would require per-user authentication, access controls, retention rules and monitored integrations with authoritative fleet and route feeds.

## Data sources and licensing

The telemetry CSV is available from DatasetEngineer on Kaggle. Review the terms applicable to the downloaded dataset. The repository includes the ingestion code, source link and fictional demo procedure. Redistribution rights were not established for the original policy, dataset copy, project PDFs or notes, so those inputs remain local. The repository does not declare a new software license. Follow applicable licenses and service terms for third-party packages and models. [Kaggle dataset](https://www.kaggle.com/datasets/datasetengineer/logistics-and-supply-chain-dataset)
