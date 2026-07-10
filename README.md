# WiZ Light Controller

The Streamlit dashboard calls a relay running on the same local network as the WiZ bulbs. This allows the dashboard to run on Streamlit Community Cloud without exposing the bulbs directly.

## Run the relay at home

In PowerShell, choose a long random value and use it for `RELAY_API_KEY`:

```powershell
$env:RELAY_API_KEY = "replace-with-a-long-random-secret"
python -m uvicorn local_relay:app --host 127.0.0.1 --port 8000
```

In a second PowerShell window, expose only that relay through ngrok:

```powershell
ngrok http 8000
```

Keep both windows running. Do not use `ngrok http 8501` when deploying the dashboard to Streamlit Community Cloud.

## Deploy the dashboard

Create a Streamlit Community Cloud app from this repository with `wiz.py` as its entrypoint. In the app's **Settings → Secrets**, add:

```toml
RELAY_URL = "https://your-ngrok-domain.ngrok-free.app"
RELAY_API_KEY = "the-same-long-random-secret"
```

The API key is required for every relay endpoint. Do not commit the real secret or the generated `.streamlit/secrets.toml` file.
