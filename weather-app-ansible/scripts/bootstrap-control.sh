#!/usr/bin/env bash
# Run as student on the RHEL control VM, from the project directory.
set -euo pipefail
sudo dnf install -y python3 python3-pip git openssh-clients
python3 -m venv "$HOME/.venvs/ansible"
"$HOME/.venvs/ansible/bin/pip" install -r requirements-control.txt
"$HOME/.venvs/ansible/bin/ansible-galaxy" collection install -r collections/requirements.yml -p collections
printf '\nActivate the tools with: source ~/.venvs/ansible/bin/activate\n'
