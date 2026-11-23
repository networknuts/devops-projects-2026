#!/usr/bin/env python3
"""Update only the API key in an existing encrypted vault, without displaying it."""
import getpass
import json
import os
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
vault = root / "inventory/group_vars/all/vault.yml"
password_file = root / ".local/vault-password"
os.umask(0o077)
content = subprocess.run(["ansible-vault", "view", str(vault)], check=True, capture_output=True, text=True, cwd=root).stdout
# init-vault.py writes JSON, which is valid YAML; preserve hand-edited YAML too.
import yaml
values = yaml.safe_load(content)
key_file = os.environ.get("OPENWEATHER_KEY_FILE")
key = Path(key_file).read_text().strip() if key_file else getpass.getpass("OpenWeather API key: ").strip()
if not key:
    raise SystemExit("No key supplied; vault left unchanged.")
values["vault_openweather_api_key"] = key
with tempfile.NamedTemporaryFile(mode="w", dir=root / ".local") as source:
    json.dump(values, source)
    source.flush()
    encrypted = str(root / ".local/vault.updated")
    subprocess.run(["ansible-vault", "encrypt", source.name, "--output", encrypted], check=True, cwd=root)
    os.replace(encrypted, vault)
print("API key encrypted. Run ansible-navigator run site.yml -m stdout --limit webserver")
