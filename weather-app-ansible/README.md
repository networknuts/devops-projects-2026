# Weatherly: a three-tier Ansible project

A country + PIN/postal-code weather app deployed to **three RHEL managed hosts from one control node**, using **one playbook, three roles, Ansible Navigator, and Ansible Vault**.

![Weatherly running on RHEL](docs/weather-desktop.jpg)

## Build it yourself: candidate lab

Follow the [step-by-step candidate guide](docs/WALKTHROUGH.md) to write the automation yourself in a new practice directory. It walks through the inventory, Vault, all **35 role tasks**, five templates, four handlers, and the single playbook. Each task includes the file to edit, the YAML to add, an explanation of its options, and verification steps for the completed role.

The application source is supplied; candidates create the Ansible roles themselves. For running the completed reference solution instead, use the deployment instructions below.

## Architecture

| Node | Software | Responsibility |
| --- | --- | --- |
| Control | Ansible Core + Ansible Navigator | Runs `site.yml` over SSH; does not serve the app |
| Web | Nginx → Gunicorn → Flask | Serves the GUI and calls OpenWeather over HTTPS |
| Database | PostgreSQL | Stores the latest fetched snapshot per location and successful lookup events |
| Cache | Valkey (Redis protocol) | Shares weather responses across customers for exactly 21,600 seconds |

The browser talks only to Nginx. Flask talks to PostgreSQL and Valkey over the private network. Database and cache firewall rules permit only the web host. Gunicorn listens on localhost. SELinux remains enforcing.

## How a search works

1. The customer chooses a country and enters a postal code. Leading zeroes are preserved.
2. The backend normalizes the country and postal code and checks `weather:v1:COUNTRY:POSTAL`.
3. On a hit, it returns the saved response. **Reading does not extend the expiry.**
4. On a miss, it acquires a short distributed lock and checks again, so simultaneous requests share one refresh.
5. It calls OpenWeather's postal geocoder, then the current-weather endpoint using the returned coordinates.
6. It saves the response in Valkey with a six-hour TTL, records a snapshot and lookup event in PostgreSQL, and returns the weather.
7. After expiry, the next search fetches new weather. The GUI shows the fetch age and time until expiry; it does not claim cached readings are live.

An upstream error is never cached. A cache outage returns a friendly 503 instead of sending every request to OpenWeather. A database outage allows weather to continue but skips the audit write, emits a warning, and makes readiness fail. The database is **not** an extra cache: its old snapshots are never served after cache expiry.

## Simple playbook structure

```text
site.yml                       # Three straightforward plays
ansible.cfg                    # Inventory, paths, SSH, Vault configuration
ansible-navigator.yml           # Navigator runs natively on the control node
inventory/
  hosts.example.yml            # Copy to ignored hosts.yml
  vault.example.yml            # Example only; outside group_vars deliberately
  group_vars/all/main.yml       # Ordinary variables
  group_vars/all/vault.yml      # Generated, encrypted, ignored
roles/
  database/{tasks,handlers,templates}
  cache/{tasks,handlers,templates}
  webserver/{tasks,handlers,templates}
app/                           # Flask backend, SQL schema, HTML/CSS/JavaScript
scripts/                       # One-time control and VM setup helpers
tests/                         # Cache, API and error-handling tests
docs/                          # Lab setup, walkthrough, operations, verification
```

Read [site.yml](site.yml) first, then each role's `tasks/main.yml` from top to bottom. The database runs first, the cache second, and the web host last. Handlers restart services only when their configuration changes. There are no nested role dependencies, dynamic role selection, or custom Ansible plugins.

## Deploy

First provision the four VMs and enable SSH/package repositories using [the lab setup guide](docs/LAB-SETUP.md). Provisioning is a one-time infrastructure prerequisite; **all application services are deployed by the single playbook**.

Get the source on the control node (install Git first if needed):

```bash
git clone https://github.com/networknuts/devops-projects-2026.git ~/devops-projects-2026
cd ~/devops-projects-2026/weather-app-ansible
```

If the repository is already cloned, enter its `weather-app-ansible` directory. The original instructor deployment used `~/ansible-weather`; substitute your checkout path when following its operations notes.

On the control node, as `student`:

```bash
cd ~/devops-projects-2026/weather-app-ansible
bash scripts/bootstrap-control.sh
source ~/.venvs/ansible/bin/activate
cp inventory/hosts.example.yml inventory/hosts.yml
# Edit inventory/hosts.yml and inventory/group_vars/all/main.yml if addresses differ.
python scripts/init-vault.py
ansible-navigator inventory --list -m stdout
ansible all -m ansible.builtin.ping
ansible-navigator run site.yml --syntax-check -m stdout
ansible-navigator run site.yml -m stdout
```

`init-vault.py` prompts invisibly for the OpenWeather key, creates random database/cache passwords and a separate Vault password, and encrypts the secrets. Press Enter to deploy without a key; searches then display a configuration message. An existing vault is never overwritten by this helper.

Navigator's execution environment is disabled intentionally for this introductory lab. It still runs the real playbook through Navigator, using a pinned Python virtual environment on the RHEL control node. This avoids container registry credentials and SSH/Vault bind-mount complexity. [The walkthrough](docs/WALKTHROUGH.md) explains this choice.

Run it again to demonstrate idempotence:

```bash
ansible-navigator run site.yml -m stdout
```

## Open the GUI in this lab

On your laptop, leave this SSH tunnel running:

```bash
ssh -N -L 8088:10.77.250.9:80 root@192.168.159.6
```

Open [http://localhost:8088](http://localhost:8088). The port is on your laptop; Nginx is actually running on the RHEL web VM. The tunnel is appropriate for this private lab. For a public deployment, configure a DNS name, HTTPS, and an ingress policy before exposing it.

## Update the API key

On the control node:

```bash
source ~/.venvs/ansible/bin/activate
cd ~/devops-projects-2026/weather-app-ansible
python scripts/set-api-key.py
ansible-navigator run site.yml -m stdout --limit webserver
```

The helper uses a hidden prompt. For an existing protected key file, set `OPENWEATHER_KEY_FILE=/absolute/path/to/key` instead. Do not put the key in the command line, Git, browser JavaScript, screenshots, or an issue.

## Verify

```bash
curl -fsS http://localhost:8088/healthz/live
curl -fsS http://localhost:8088/healthz/ready
curl -fsS 'http://localhost:8088/api/weather?country=IN&postal_code=560001'
curl -fsS 'http://localhost:8088/api/weather?country=IN&postal_code=560001'
```

For an uncached location, the first response has `source: provider`; the second has `source: cache`. `fetched_at` and `expires_at` stay the same. If someone already requested that location, both will correctly be cache hits.

Local automated tests (no real API key or VMs needed):

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r app/requirements.txt -r requirements-dev.txt
PYTHONDONTWRITEBYTECODE=1 pytest -q tests
```

See [verification evidence](docs/VERIFICATION.md), [operations](docs/OPERATIONS.md), and the [teaching walkthrough](docs/WALKTHROUGH.md).

## Sharing on GitHub

This project lives in `weather-app-ansible/` within [networknuts/devops-projects-2026](https://github.com/networknuts/devops-projects-2026). Its validation workflow is at [`.github/workflows/weather-app-ansible.yml`](../.github/workflows/weather-app-ansible.yml) in the repository root and runs for changes to this project.

`.gitignore` excludes `.local/`, private keys, the local inventory, the real encrypted vault, logs, downloaded collections and virtual environments. Vault-encrypted files *can* be committed safely with a protected password, but this teaching repository deliberately publishes only an example so each learner creates independent credentials. Check ignored files with `git status --ignored` before sharing. Back up the real vault and its password separately; both are needed to recover credentials.

The provided VM template and RHEL installation media belong to the lab. Do not publish those images or repository contents. Other users need their own authorized RHEL package access.

## References

- [OpenWeather postal geocoding API](https://openweathermap.org/api/geocoding-api)
- [OpenWeather current weather API](https://openweathermap.org/current)
- [Ansible Navigator settings](https://docs.ansible.com/projects/navigator/settings/)
- [Ansible Vault](https://docs.ansible.com/ansible/latest/vault_guide/index.html)
- [RHEL 10 web and database packages, including Valkey](https://docs.redhat.com/en/documentation/red_hat_enterprise_linux/10/html/considerations_in_adopting_rhel_10/dynamic-programming-languages-web-servers-database-servers)
