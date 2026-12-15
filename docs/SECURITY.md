# Security and data handling

## Database boundaries

The application connects to a dedicated SQL database. On a fresh setup, use a SQL login without privileged server or database role memberships. Owned by `dbo`, the semantic view reads the raw table via SQL Server ownership chaining. The agent receives SELECT on the view and INSERT on the audit table. It is explicitly denied reads and mutations in the raw schema and reads, changes and deletes on the audit table. Keep `public` permissions and any inherited grants under administrative review.

SQLGlot checks for a single T-SQL SELECT on the fixed two-part view name, constrains supported expression types and renders the parsed statement back as T-SQL. The SQL login remains the authorization boundary. The tool limits returned rows and imposes a driver statement timeout. These limits do not bound all database resource usage. Use a restricted workload and monitor expensive queries on any shared instance.

ODBC 18 always requests connection encryption. Certificate validation is enabled by default and can be bypassed only through the explicit local demo setting. Keep the database on a private network and use a trusted certificate with a matching hostname. [Microsoft ODBC encryption settings](https://learn.microsoft.com/en-us/sql/connect/odbc/major-version-differences)

## Secrets and audit data

- Use `.env` locally or the deployment environment's secret management. The public template carries no passwords or keys. Rotate the original demo credentials if they were ever used, and review any separately hosted history or copies where they may appear.
- Runtime integration errors return generic messages and log exception types. Agent traces may still contain generated SQL, precise locations, retrieved SOP text and synthesized responses. Limit log access and establish a retention period before using real data.
- Streamlit dispatch remains a shared demonstration interface. Put access controls in front of it. The audit viewer uses a configured database-credential check without individual identities, rate limiting or formal audit roles. The write-only agent grant is neither a tamper-evident log nor a guarantee that every event is recorded.
- Hosted chat can process tool results and conversation history. OpenAI embeddings receive embedding inputs when selected. Pinecone receives vectors, text and metadata from either embedding profile. Open-Meteo receives coordinates. Review sharing terms before connecting operational data.
- Checkpoints are in memory, scoped by session thread ID and lost on restart. Starting a new dispatch session creates a new thread ID and clears the visible transcript. It does not delete prior audit rows or purge old in-process checkpoints.

## Publication boundary

The repo excludes dotenv secrets, local app credentials, private keys, the source dataset copy, locally supplied policy, original presentation and design PDFs, scanned notes and generated ingestion state. Download the dataset from its provider. Use the included fictional policy or supply content specifically authorized for the configured retrieval services.
