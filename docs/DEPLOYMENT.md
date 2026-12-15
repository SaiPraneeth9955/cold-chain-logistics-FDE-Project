# AWS EC2 deployment

The manual GitHub Actions workflow expects Ubuntu, Python 3.12, Git, Microsoft ODBC Driver 18, an existing private SQL Server endpoint and the provider configuration in [Setup](SETUP.md). The workflow was not deployed during validation.

1. Use a private database and keep Streamlit bound to loopback. Add an authenticated HTTPS reverse proxy or use an SSH tunnel for authorized access. Restrict SSH ingress to the intended deploy path.
2. Clone the publication repository into `/home/ubuntu/cold-chain-logistics-FDE-Project` as the service user. Create `.venv` with Python 3.12, install the requirements and put a private `.env` in the checkout. Set file mode `0600` and keep its contents out of the workflow.
3. Install `/etc/systemd/system/streamlit.service` with the following content. Adapt account and paths together if the deployment uses a different service identity.

~~~ini
[Unit]
Description=Cold-Chain Dispatch Console
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=ubuntu
WorkingDirectory=/home/ubuntu/cold-chain-logistics-FDE-Project
ExecStart=/home/ubuntu/cold-chain-logistics-FDE-Project/.venv/bin/python -m streamlit run src/ui.py --server.headless true
Restart=on-failure
NoNewPrivileges=true
PrivateTmp=true
UMask=0077

[Install]
WantedBy=multi-user.target
~~~

~~~bash
git clone https://github.com/SaiPraneeth9955/cold-chain-logistics-FDE-Project.git /home/ubuntu/cold-chain-logistics-FDE-Project
sudo systemctl daemon-reload
sudo systemctl enable --now streamlit
~~~

Complete the virtual environment, dotenv and unit setup before running the systemctl commands. For loopback access from a workstation, use `ssh -L 8501:127.0.0.1:8501 ubuntu@your-ec2-host`.

## Manual GitHub Actions rollout

Create a protected GitHub environment with the secrets below. Give the SSH identity the minimum server rights needed for the checkout and permission to run the exact `systemctl restart streamlit` command through noninteractive sudo. Set the server fingerprint from a trusted copy of the SSH host key.

| Secret | Purpose |
| --- | --- |
| `EC2_HOST` | Reachable SSH endpoint |
| `EC2_USER` | Deployment identity |
| `EC2_SSH_KEY` | Private deploy key |
| `EC2_HOST_FINGERPRINT` | Verified server SSH host key fingerprint |

Dispatch [Deploy to EC2](../.github/workflows/deploy.yml) on `main` and select the configured environment. It fast-forwards the checkout, installs dependencies and restarts Streamlit. If a rollout fails, inspect the workflow and service logs and restore the last validated checkout and environment through the server's release procedure. The workflow performs no schema migration, policy ingestion or automatic rollback.
