# Setup

Use Python 3.12 and Microsoft ODBC Driver 18 for SQL Server. On Linux install `msodbcsql18` using Microsoft's repository for your distribution. On Windows install the driver matching your Python architecture. Confirm with `python -c "import pyodbc; print(pyodbc.drivers())"` after installing dependencies. [Microsoft ODBC installation](https://learn.microsoft.com/en-us/sql/connect/odbc/download-odbc-driver-for-sql-server)

## 1. Clone and install

Windows PowerShell

~~~powershell
git clone https://github.com/SaiPraneeth9955/cold-chain-logistics-FDE-Project.git
Set-Location cold-chain-logistics-FDE-Project
py -3.12 -m venv .venv
Copy-Item .env.example .env
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\Activate.ps1
~~~

If activation is restricted, use `.\.venv\Scripts\python.exe` in place of `python` below.

Linux

~~~bash
git clone https://github.com/SaiPraneeth9955/cold-chain-logistics-FDE-Project.git
cd cold-chain-logistics-FDE-Project
python3.12 -m venv .venv
cp .env.example .env
source .venv/bin/activate
python -m pip install -r requirements.txt
~~~

## 2. Prepare SQL Server and acquire the telemetry dataset

1. Use a SQL Server 2022 instance that accepts SQL logins over TCP. Keep TCP 1433 private or bound to localhost for a local container. Use a certificate trusted by the client and a hostname on that certificate. For an isolated localhost demo with a self-signed certificate, `SQL_TRUST_SERVER_CERTIFICATE=true` retains encryption and skips server identity verification.
2. In SQL Server Management Studio or another authorized admin client, create a database named `ColdChainLogistics` and a separate SQL Server login named `USR_FDE_RO`. Set a fresh strong password in the client's password field and a default database of `ColdChainLogistics`. Keep the login out of privileged server and database roles. If you use other names, update `SQL_DATABASE` and `SQL_AGENT_USER`.
3. Fill `SQL_ADMIN_USER` and `SQL_ADMIN_PASSWORD` with a login that can create tables, views and mapped database users and manage grants in the application database. Fill `SQL_AGENT_USER` and `SQL_AGENT_PASSWORD` with the separate runtime identity.
4. Download the dataset and extract `dynamic_supply_chain_logistics_dataset.csv` to `data/raw/`. Verify the terms on the dataset page before using it. [Kaggle dataset](https://www.kaggle.com/datasets/datasetengineer/logistics-and-supply-chain-dataset)
5. Run `python -m scripts.ingest_legacy_data`. This loads the raw data, then runs [the SQL setup script](../scripts/setup_security_and_view.sql) through SQLAlchemy with the agent login bound as a parameter. Audit table creation and grants are included. Re-running the command deliberately replaces all rows in the raw demo table, so use an isolated application database.

The loader uses the dedicated database even if an older copy exists in `master`. Provision the new database directly. Check the connection and migrate any historical audit rows separately as an administrative operation. [SQL Server login setup](https://learn.microsoft.com/en-us/sql/relational-databases/security/authentication-access/create-a-login)

## 3. Configure Pinecone and ingest procedures

1. In an existing Pinecone project, choose a **serverless dense cosine** index for your embedding profile. Create `fde-sop-index-local` with 1024 dimensions for LOCAL, or `fde-sop-index-openai` with 1536 for OPENAI. Wait for the index to become ready. Confirm your Pinecone plan before provisioning. Set `PINECONE_API_KEY` in `.env`.
2. For LOCAL, confirm the CPU host can load `BAAI/bge-m3`. An alternative model must emit 1024 dimensions and be used consistently for ingestion and retrieval. For OPENAI, set `OPENAI_API_KEY`.
3. Run `python -m scripts.ingest_sop_pinecone` to ingest the fictional policy. To use a different approved corpus, run `python -m scripts.ingest_sop_pinecone --policy path/to/approved-policy-directory`. The directory scan is nonrecursive. Files are transmitted as embeddings and indexed text, so confirm you are allowed to send them to the configured services.
4. After migrating an older deployment, re-ingest approved documents into the current namespace. The script leaves legacy default-namespace vectors alone. The cache is local; keep it across incremental runs and use one writer. If the cache is lost, present files reconcile by ID. Completely removed files require explicit cleanup using the Pinecone console.

[Pinecone index setup](https://docs.pinecone.io/guides/index-data/create-an-index)

## 4. Choose a chat model and launch

- **Ollama.** Install and start Ollama, then run `ollama pull qwen2.5:7b`. Keep `Agent_llm=OLLAMA`.
- **OpenAI.** Set `Agent_llm=OPENAI` and supply a key with access to `gpt-5-mini`.
- **DeepSeek.** Set `Agent_llm=DEEPSEEK` and supply a key with access to `deepseek-flash`.

Start with `python -m src.agent_tools` to exercise SQL, weather and retrieval independently. Start the CLI with `python -m src.orchestrator` or Streamlit with `python -m streamlit run src/ui.py`. Open `http://127.0.0.1:8501` and use the README's prompts for a test dispatch turn.

## Environment reference

The project loads `.env` from its root. Existing process environment values take precedence. Preserve the exact variable spelling on Linux and other case-sensitive systems. Provider selector values are normalized to uppercase.

| Variable | Purpose | Requirement | Safe example |
| --- | --- | --- | --- |
| `SQL_SERVER_HOST` | SQL Server hostname | Defaults to localhost | `localhost` |
| `SQL_SERVER_PORT` | SQL Server TCP port | Defaults to 1433 | `1433` |
| `SQL_DATABASE` | Dedicated application database | Defaults to ColdChainLogistics | `ColdChainLogistics` |
| `SQL_ADMIN_USER` | SQL setup and audit inspection identity | Required for ingestion and admin viewer | `coldchain_setup_admin` |
| `SQL_ADMIN_PASSWORD` | Password for the setup/admin identity | Required with admin identity | Empty in template |
| `SQL_AGENT_USER` | SQL runtime identity | Defaults to USR_FDE_RO | `USR_FDE_RO` |
| `SQL_AGENT_PASSWORD` | Password for the runtime identity | Required for SQL tools and audit writes | Empty in template |
| `SQL_TRUST_SERVER_CERTIFICATE` | Skip verification of the SQL server certificate | Defaults to false | `false` |
| `Agent_llm` | Chat provider | Defaults to OLLAMA | `OLLAMA` |
| `OPENAI_API_KEY` | OpenAI chat or embedding access | Required for either OpenAI profile | Empty in template |
| `DEEPSEEK_API_KEY` | DeepSeek chat access | Required for DEEPSEEK | Empty in template |
| `Embeddings_model` | Embedding provider for indexing and retrieval | Defaults to LOCAL | `LOCAL` |
| `Local_Embedding_Model` | Local Hugging Face model identifier | Defaults to BGE-M3, LOCAL only | `BAAI/bge-m3` |
| `PINECONE_API_KEY` | Pinecone project access | Required for retrieval and ingestion | Empty in template |
