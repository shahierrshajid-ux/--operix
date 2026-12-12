# OPERIX Google sign-in

These files update shahierrshajid-ux/--operix. Keep operix-logo.webp in place. All approved users can view and edit the same business data. Start with only your own email.

1. In Google Cloud, configure the OAuth consent screen and create a Web application OAuth client. Add your Google account as a test user if the project is in testing. Register the exact authorized redirect URI shown below with your actual app hostname.
2. In Streamlit Community Cloud, open your app settings and edit Secrets. Preserve existing keys. Add these sections once, replacing all example values. Generate a private random cookie secret with python -c "import secrets; print(secrets.token_urlsafe(48))". Keep credentials out of GitHub and chat.

```toml
[auth]
redirect_uri = "https://YOUR-APP.streamlit.app/oauth2callback"
cookie_secret = "REPLACE_WITH_RANDOM_SECRET"
client_id = "YOUR_GOOGLE_CLIENT_ID"
client_secret = "YOUR_GOOGLE_CLIENT_SECRET"
server_metadata_url = "https://accounts.google.com/.well-known/openid-configuration"

[access]
allowed_emails = ["you@example.com"]
```

3. Extract the ZIP and upload operix.py and requirements.txt to a new branch of --operix. Review the changes before merging into the deployed branch. Without configuration the updated app blocks access.
4. After redeployment, test in a private window. Verify the approved address opens Overview, Log out returns to sign-in, and an unlisted address cannot enter. Close other open app tabs on shared computers. Logout ends the current Operix session and does not sign you out of Google.

For local use, install requirements with python -m pip install -r requirements.txt and run python -m streamlit run operix.py. Use .streamlit/secrets.toml locally and register http://localhost:8501/oauth2callback for local testing. Never commit that file.

https://docs.streamlit.io/develop/api-reference/user/st.login
