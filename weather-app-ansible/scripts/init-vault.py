#!/usr/bin/env python3
"""Create secrets without echoing them; never overwrite an existing vault."""
import getpass
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[1]
vault = root / "inventory/group_vars/all/vault.yml"
password_file = root / ".local/vault-password"
if vault.exists():
    sys.exit("Vault already exists. Use ansible-vault edit inventory/group_vars/all/vault.yml")
os.umask(0o077)
password_file.parent.mkdir(mode=0o700, exist_ok=True)
if not password_file.exists():
    password_file.write_text(secrets.token_urlsafe(48) + "\n")
key_file = os.environ.get("OPENWEATHER_KEY_FILE")
key = Path(key_file).read_text().strip() if key_file else getpass.getpass("OpenWeather key (Enter to configure later): ").strip()
values = {
    "vault_openweather_api_key": key,
    "vault_database_password": secrets.token_urlsafe(36),
    "vault_cache_password": secrets.token_urlsafe(36),
}
with tempfile.NamedTemporaryFile(mode="w", dir=root / ".local") as source:
    json.dump(values, source)
    source.flush()
    subprocess.run(["ansible-vault", "encrypt", source.name, "--output", str(vault)], check=True, cwd=root)
print("Encrypted vault created. Keep .local/vault-password private and backed up separately.")
