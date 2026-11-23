# Build the Weatherly Ansible Project: Candidate Lab Guide

In this guide, you will write the Ansible automation yourself. You will create an inventory, variables, an encrypted Vault, three roles, their templates and handlers, and one deployment playbook.

The weather application's Python, HTML, CSS and JavaScript are supplied as application source. Your job is to automate its deployment on RHEL. You will not copy the completed roles from the reference solution.

Every task below follows the same sequence: understand what is needed, open the named file, add the task, and understand the options. Follow the sections in order. The complete result uses the same tasks and configuration templates as the tested reference project.

Use these links to resume a section:

- [Prepare the lab](#2-prepare-your-lab-and-keep-the-values-consistent)
- [Create the project and install tools](#3-create-an-empty-practice-directory)
- [Create inventory and configuration](#6-create-the-inventory)
- [Create the Vault](#10-create-the-vault-and-protect-local-files)
- [Write the database role](#12-write-the-database-role)
- [Write the cache role](#13-write-the-cache-role)
- [Write the webserver role](#14-write-the-webserver-role)
- [Write and deploy the playbook](#15-write-the-single-deployment-playbook)
- [Verify the GUI and cache](#21-open-the-gui-from-your-laptop)
- [Troubleshoot](#25-troubleshoot-in-the-order-the-request-travels)
- [Prepare for GitHub](#26-prepare-your-work-for-github)

## 1. Understand What You Are Building

We need one control node and three managed hosts:

| Machine | Example address | What runs here |
| --- | --- | --- |
| Control node | `10.77.250.8` | Ansible Core and Ansible Navigator |
| Web host | `10.77.250.9` | Nginx, Gunicorn and the Flask weather application |
| Database host | `10.77.250.10` | PostgreSQL |
| Cache host | `10.77.250.11` | Valkey, using the Redis protocol |

The customer selects a country and enters a PIN/postal code. The backend checks the cache first. If no saved result exists, it calls OpenWeather and saves the successful response for six hours. PostgreSQL stores a weather snapshot and a record of each successful lookup.

The control node only deploys the application. Customer traffic does not go through Ansible Navigator.

| Connection | Port/protocol | Purpose |
| --- | --- | --- |
| Control → managed hosts | TCP 22 | SSH and Ansible |
| Browser/tunnel → web | TCP 80 | GUI and application API |
| Nginx → Gunicorn on the web host | `127.0.0.1:8000` | Local reverse proxy |
| Web → database | TCP 5432 | PostgreSQL queries |
| Web → cache | TCP 6379 | Cache reads/writes |
| Web → OpenWeather | HTTPS 443 | Postal geocoding and weather retrieval |

## 2. Prepare Your Lab and Keep the Values Consistent

Before writing roles, have the instructor prepare four RHEL 10 VMs with working network access. See [LAB-SETUP.md](LAB-SETUP.md) for the Proxmox provisioning procedure. The reference uses RHEL 10.2 clones of template 9010.

Use the addresses above only if those machines have been assigned to your lab. Each candidate needs an assigned set of managed hosts. Two candidates deploying different Vault passwords to the same machines will overwrite each other's service configuration.

Record these values before starting:

| Setting | Value used in this guide |
| --- | --- |
| SSH account | `student` |
| Control-node SSH private key | `/home/student/.ssh/weather_lab` |
| Candidate project directory | `/home/student/weatherly-practice` |
| Supplied reference project | `/home/student/ansible-weather` |
| Database name | `weather` |
| Database login | `weather` |
| Application directory on web host | `/opt/weather` |
| Cache memory budget | `256mb` |
| Weather cache lifetime | `21600` seconds, set in the supplied application |

All shell commands in this guide run **on the control node as `student`**, unless a step explicitly says laptop, database host, cache host, or web host. File paths such as `roles/database/tasks/main.yml` are relative to `/home/student/weatherly-practice`.

The managed hosts need Python 3, SSH, working RHEL BaseOS/AppStream repositories and passwordless sudo for `student`. Keep SELinux enforcing. The web host also needs outbound HTTPS access for Python packages and OpenWeather. The control node needs access to PyPI and Ansible Galaxy.

Verify the SSH key exists and its permissions are correct:

```bash
ls -l ~/.ssh/weather_lab
chmod 700 ~/.ssh
chmod 600 ~/.ssh/weather_lab
```

The instructor must already have installed the matching public key on your assigned managed hosts. If you use your own key, have its public half installed there first. Never copy a private key into Git.

Connect to each managed host from the control node:

```bash
ssh -i ~/.ssh/weather_lab student@10.77.250.9 'hostname; python3 --version; sudo -n true'
ssh -i ~/.ssh/weather_lab student@10.77.250.10 'hostname; python3 --version; sudo -n true'
ssh -i ~/.ssh/weather_lab student@10.77.250.11 'hostname; python3 --version; sudo -n true'
```

On the first connection, compare the host-key fingerprint with the instructor's recorded fingerprint before accepting it. Successful connections also populate `~/.ssh/known_hosts`. Ansible will use those host keys later.

Expected result: each command prints the host name and Python version; `sudo -n true` exits without asking for a password. Fix SSH or sudo failures before continuing.

## 3. Create an Empty Practice Directory

Use a new directory so you can build the automation yourself while keeping the supplied reference solution available. If `weatherly-practice` already contains work, resume that work or choose another new directory instead of replacing its files.

Run:

```bash
mkdir ~/weatherly-practice
cd ~/weatherly-practice
mkdir -p inventory/group_vars/all collections .local
chmod 700 .local
cp -R ~/ansible-weather/app ./app
cp -R ~/ansible-weather/scripts ./scripts
```

The instructor supplies `~/ansible-weather`. If you cloned `networknuts/devops-projects-2026` instead, the source is `~/devops-projects-2026/weather-app-ansible`: replace `~/ansible-weather` in the two copy commands with that path. Copy only `app/` and `scripts/` at this step. You will write the roles, templates, handlers, inventory and playbook yourself.

The scripts are optional secret-management and setup helpers. We will perform the setup and Vault creation explicitly below so you understand the steps. Keeping the helpers available also makes the reference playbook's troubleshooting message usable.

Check the supplied application files:

```bash
ls app
ls app/static
cat app/requirements.txt
```

You should see `weather.py`, `requirements.txt`, `schema.sql`, and `static/`. The static directory contains `index.html`, `style.css`, and `app.js`.

| Supplied file | Why the deployment needs it |
| --- | --- |
| `app/weather.py` | Validates searches, calls OpenWeather, accesses the cache and database |
| `app/requirements.txt` | Lists the Python packages the web role must install |
| `app/schema.sql` | Defines the PostgreSQL tables the database role must create |
| `app/static/` | Contains the GUI served by Flask through Nginx |

## 4. Install Ansible and Ansible Navigator

The control node needs the automation tools; the managed hosts do not need Ansible installed.

Install the control-node prerequisites:

```bash
sudo dnf install -y python3 python3-pip git openssh-clients
```

Create `requirements-control.txt` in the practice directory with this content:

```text
ansible-core==2.19.4
ansible-navigator==25.9.0
```

Now create a Python virtual environment and install the pinned tools:

```bash
python3 -m venv ~/.venvs/ansible
source ~/.venvs/ansible/bin/activate
python -m pip install -r requirements-control.txt
ansible --version
ansible-navigator --version
```

Expected versions: Ansible Core `2.19.4` and Ansible Navigator `25.9.0`. If the instructor already installed this environment, activate it and check the versions instead of creating a second environment.

In a new shell, activate it again with `source ~/.venvs/ansible/bin/activate`. The virtual environment belongs to the control node. Later, the web role will create a different virtual environment for the application.

## 5. Install the Required Ansible Collections

Most tasks use `ansible.builtin`, which is included with Ansible Core. Firewall/SELinux tasks and PostgreSQL administration use two additional collections.

Create `collections/requirements.yml`:

```yaml
---
collections:
  - name: ansible.posix
    version: 2.1.0
  - name: community.postgresql
    version: 4.1.0
```

Install them into the project:

```bash
ansible-galaxy collection install -r collections/requirements.yml -p collections
ansible-galaxy collection list -p collections
```

Expected result: `ansible.posix` version `2.1.0` and `community.postgresql` version `4.1.0` appear in the list.

The collection is the Ansible code that runs a task. It is different from the software installed on a managed host. For example, the PostgreSQL collection runs on behalf of Ansible, while `python3-psycopg2` lets its module connect to PostgreSQL on the database host.

## 6. Create the Inventory

Create `inventory/hosts.yml` and add:

```yaml
---
all:
  vars:
    ansible_user: student
    ansible_ssh_private_key_file: ~/.ssh/weather_lab
  children:
    webserver:
      hosts:
        weather-web:
          ansible_host: 10.77.250.9
    database:
      hosts:
        weather-db:
          ansible_host: 10.77.250.10
    cache:
      hosts:
        weather-cache:
          ansible_host: 10.77.250.11
```

The group names `webserver`, `database`, and `cache` will match `hosts:` in our playbook. Each group contains one host. `weather-web` is an inventory name; `ansible_host` is the address Ansible connects to.

The control node is intentionally absent from this inventory: it runs the playbook rather than receiving one of the application roles.

If your instructor assigned different IPs or an SSH key path, change them here. You must also update the private service addresses in the next section. Changing the inventory alone does not change the application's database/cache connection settings.

## 7. Create the Ordinary Variables

Create `inventory/group_vars/all/main.yml`:

```yaml
---
# Service addresses must be reachable from the web host.
web_private_ip: 10.77.250.9
database_private_ip: 10.77.250.10
cache_private_ip: 10.77.250.11
database_name: weather
database_user: weather
app_directory: /opt/weather
cache_memory: 256mb
# RHEL 10 ships Valkey, a Redis-compatible cache.
cache_package: valkey
cache_service: valkey
cache_config_path: /etc/valkey/valkey.conf
```

Ansible automatically loads this file for every inventory host because it is under `group_vars/all/`. We put shared, nonsecret settings here rather than repeating values in multiple roles.

For example, `database_private_ip` is used both when PostgreSQL chooses its listening address and when the web application chooses where to connect.

On RHEL 10 the package and service used in this project are called `valkey`. The application uses the Redis-compatible client protocol. Keep these package/path values when using the tested RHEL 10 image.

## 8. Create the Ansible Configuration

Create `ansible.cfg` in the project root:

```ini
[defaults]
inventory = inventory/hosts.yml
local_tmp = .local/ansible-tmp
roles_path = roles
collections_path = ./collections:~/.ansible/collections:/usr/share/ansible/collections
host_key_checking = True
retry_files_enabled = False
interpreter_python = /usr/bin/python3
vault_password_file = .local/vault-password

[privilege_escalation]
become = True

[ssh_connection]
pipelining = True
```

The important settings are:

| Setting | What it does |
| --- | --- |
| `inventory` | Selects our inventory without requiring `-i` every time |
| `local_tmp` | Keeps Ansible's local temporary files in the private project directory |
| `roles_path` | Tells Ansible where our three roles will live |
| `collections_path` | Includes the collections installed into this project |
| `host_key_checking` | Keeps SSH server identity checking enabled |
| `interpreter_python` | Uses the managed host's RHEL Python interpreter |
| `vault_password_file` | Points to the password used to decrypt the Vault |
| `become` | Allows tasks to use sudo for system administration |
| `pipelining` | Reduces SSH transfers when executing modules |

We have configured the Vault password file before creating it. Create that file in section 10 **before running inventory or playbook commands**, otherwise Ansible may report that its configured password file is missing.

## 9. Configure Ansible Navigator

Create `ansible-navigator.yml`:

```yaml
---
ansible-navigator:
  mode: stdout
  execution-environment:
    # Native mode keeps this introductory lab simple: tools run on the control VM.
    enabled: false
  playbook-artifact:
    enable: false
  logging:
    level: warning
    file: .local/ansible-navigator.log
```

We will deploy using `ansible-navigator run site.yml -m stdout`.

`execution-environment.enabled: false` means Navigator uses the control node's Python environment directly. This keeps the first lab focused on roles, tasks, templates, handlers and Vault. It does not require Podman, an execution-environment image, registry credentials or volume mounts.

`mode: stdout` gives a straightforward task-by-task output. Playbook artifacts are disabled, and the Navigator log is kept under `.local/`.

## 10. Create the Vault and Protect Local Files

### 10.1 Create a private Vault password file

The Vault password unlocks the encrypted variables file. It is separate from the database password, cache password and OpenWeather API key.

On a new practice project, run the following once:

```bash
umask 077
python3 - <<'PY'
from pathlib import Path
import secrets
path = Path('.local/vault-password')
with path.open('x') as file:
    file.write(secrets.token_urlsafe(48) + '\n')
PY
chmod 600 .local/vault-password
```

The `x` file mode refuses to overwrite an existing password file. Do not regenerate this file after creating your Vault: the new password would not decrypt the existing Vault. Keep a separate protected backup.

The restrictive `umask` affects files created in this shell. It is suitable for building a project that contains secrets; Ansible will explicitly set the required file modes on the managed hosts.

### 10.2 Generate database and cache passwords

Run this command twice, using one result for each service:

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(36))"
```

Copy the first generated value into the database password field and the second into the cache password field in the next step. Each must be at least 32 characters. These are new credentials for your assigned lab, not the instructor's credentials.

### 10.3 Create the encrypted variables file

Run:

```bash
EDITOR=vi ansible-vault create inventory/group_vars/all/vault.yml
```

Ansible opens an editor and will encrypt the file when you save and exit. In `vi`, press `i` to enter insert mode. Add this structure, replacing all three placeholders with your own values:

```yaml
---
vault_openweather_api_key: "<your-openweather-api-key>"
vault_database_password: "<generated-database-password>"
vault_cache_password: "<generated-cache-password>"
```

Press Escape, type `:wq`, and press Enter to save and exit. Ansible uses `.local/vault-password` because we configured it in `ansible.cfg`.

Use the actual API key, not its Base64 representation. If your key is not ready, set `vault_openweather_api_key: ""`; the infrastructure can still be deployed, but real searches will report that configuration is needed.

Confirm the file is encrypted without displaying its secret contents:

```bash
head -n 1 inventory/group_vars/all/vault.yml
```

Expected result: a line beginning with `$ANSIBLE_VAULT;`. To change a value later, use:

```bash
EDITOR=vi ansible-vault edit inventory/group_vars/all/vault.yml
```

Do not use a normal text editor on the encrypted ciphertext. Keep example Vault files outside `inventory/group_vars/all/`, because Ansible automatically loads variable files from that directory.

### 10.4 Create `.gitignore`

Create `.gitignore` in the project root:

```gitignore
.local/
.venv/
__pycache__/
.pytest_cache/
*.pyc
*.log
*.retry
.DS_Store
.env
.vault-password*
inventory/group_vars/all/vault.yml
inventory/hosts.yml
artifacts/
collections/ansible_collections/
node_modules/
```

This lab publishes examples rather than real credentials. Both the encrypted Vault and its password are excluded from Git, as are the local inventory and temporary files.

### 10.5 Verify the inventory and SSH before writing roles

Run:

```bash
ansible-navigator inventory --list -m stdout
ansible all -m ansible.builtin.ping
```

Expected result: three managed hosts in the inventory, and `"ping": "pong"` for each host. This checks SSH and Python execution. It is not an ICMP ping.

If a host is unreachable, return to the SSH checks in section 2. If the Vault cannot be decrypted, check that you are in the correct project directory and using the matching `.local/vault-password`.

## 11. Create the Three Empty Roles

We will use a small role structure containing only tasks, handlers and templates. Create it yourself:

```bash
mkdir -p roles/database/tasks roles/database/handlers roles/database/templates
mkdir -p roles/cache/tasks roles/cache/handlers roles/cache/templates
mkdir -p roles/webserver/tasks roles/webserver/handlers roles/webserver/templates
```

The directories have different responsibilities:

| Directory | Purpose |
| --- | --- |
| `tasks/` | Ordered instructions to execute on the managed host |
| `handlers/` | Service actions triggered when a task changes something |
| `templates/` | Configuration files containing Jinja variables |

For each role, create `tasks/main.yml` containing only the following line to begin with:

```yaml
---
```

The files to create are:

- `roles/database/tasks/main.yml`
- `roles/cache/tasks/main.yml`
- `roles/webserver/tasks/main.yml`

When the guide says **append a task**, add that block underneath the existing tasks in the named file. Do not replace earlier tasks, wrap them in a second `tasks:` key, or repeat `---` before every task. Every `- name:` in a role task file starts at the left edge. Use spaces, not tabs.

We will write all three roles before running the final playbook. A saved task is not executed merely because it was added to a file.

## 12. Write the Database Role

All tasks in this section go into `roles/database/tasks/main.yml`, in the order shown. They will run on the `database` inventory group.

The PostgreSQL role must install the server, initialize storage, configure authentication, create an application user/database/tables, and allow the web host through the firewall.

### 12.1 Install PostgreSQL and its Python dependencies

Now we need to install PostgreSQL and its Python dependencies. We also need a firewall and ACL support for tasks that run as the PostgreSQL operating-system user. For this, we will create our first database task.

Append this task to `roles/database/tasks/main.yml`:

```yaml
- name: Install PostgreSQL and its Python driver
  ansible.builtin.dnf:
    name:
      - postgresql-server
      - python3-psycopg2
      - firewalld
      - acl
    state: present
```

What each package is for:

| Package | Purpose |
| --- | --- |
| `postgresql-server` | Installs the PostgreSQL server and its initialization tools |
| `python3-psycopg2` | Allows the PostgreSQL Ansible modules to connect to the database |
| `firewalld` | Manages which hosts may connect to port 5432 |
| `acl` | Supports permission handling when Ansible becomes another unprivileged user |

`ansible.builtin.dnf` installs packages on RHEL. `state: present` means “ensure these packages are installed.” It does not reinstall them on every run. This Python driver is for Ansible database administration; the weather application installs its own dependencies on the web host.

### 12.2 Initialize PostgreSQL storage once

Installing the package does not create the database cluster's data files. We need to run the RHEL initialization command, but only on a new installation.

Append this task to `roles/database/tasks/main.yml`:

```yaml
- name: Initialize the database directory once
  ansible.builtin.command: postgresql-setup --initdb
  args:
    creates: /var/lib/pgsql/data/PG_VERSION
```

`creates` makes this command conditional: if `/var/lib/pgsql/data/PG_VERSION` exists, Ansible skips it. That protects an existing database from unnecessary initialization. Do not delete the data directory or this marker to force a rerun.

### 12.3 Create the PostgreSQL restart handler

The next tasks edit PostgreSQL configuration. When those files change, PostgreSQL must restart. Create `roles/database/handlers/main.yml` with:

```yaml
---
- name: Restart PostgreSQL
  ansible.builtin.service:
    name: postgresql
    state: restarted
```

A handler does not run merely because it exists. A task must notify it by its exact name, `Restart PostgreSQL`. Several changed tasks can notify the same handler; it normally runs once at the next handler flush.

We create the handler now so the upcoming `notify:` references already have a matching definition.

### 12.4 Set the database listening addresses

By default, PostgreSQL may only accept local connections. The web application is on another VM, so PostgreSQL must also listen on its private service address.

Append this task to `roles/database/tasks/main.yml`:

```yaml
- name: Listen on localhost and the private database address
  ansible.builtin.lineinfile:
    path: /var/lib/pgsql/data/postgresql.conf
    regexp: '^#?listen_addresses\s*='
    line: "listen_addresses = '127.0.0.1,{{ database_private_ip }}'"
  notify: Restart PostgreSQL
```

`lineinfile` replaces the matching configuration line or adds it if absent. The regular expression matches both a commented and an active `listen_addresses` setting. With our variables, the resulting line listens on `127.0.0.1` and `10.77.250.10`.

The task notifies the restart handler only when the file changes. Listening on an address does not by itself grant login access; we configure authentication and the firewall next.

### 12.5 Select SCRAM password storage

We will use SCRAM authentication for the application's database login. Configure PostgreSQL to store newly assigned passwords using SCRAM.

Append this task to `roles/database/tasks/main.yml`:

```yaml
- name: Use SCRAM password encryption
  ansible.builtin.lineinfile:
    path: /var/lib/pgsql/data/postgresql.conf
    regexp: '^#?password_encryption\s*='
    line: "password_encryption = 'scram-sha-256'"
  notify: Restart PostgreSQL
```

This setting governs password storage when passwords are assigned. It does not create the application user yet. The restart handler will apply this setting before the later user-creation task.

### 12.6 Create the PostgreSQL authentication template

PostgreSQL's `pg_hba.conf` determines who may authenticate and from where. We want local administration through the `postgres` OS account, and password-authenticated application access only from the web host.

Create `roles/database/templates/pg_hba.conf.j2` with:

```jinja
# Local administration uses Unix peer authentication.
local all postgres peer
local all all peer
host {{ database_name }} {{ database_user }} {{ web_private_ip }}/32 scram-sha-256
host all all 0.0.0.0/0 reject
host all all ::/0 reject
```

The first two rules apply to local Unix-socket connections and use `peer` authentication. The next rule allows the `weather` database user to connect to the `weather` database from the web host's single IPv4 address (`/32`). The last two rules reject other IPv4 and IPv6 network database connections.

The rule order matters because PostgreSQL uses the first matching rule. This file replaces authentication rules for the dedicated lab database; it is not intended for an unrelated shared PostgreSQL server.

The `.j2` suffix indicates a Jinja template. Ansible fills `{{ database_name }}`, `{{ database_user }}` and `{{ web_private_ip }}` from our variables.

### 12.7 Deploy the authentication template

Now we need Ansible to render that template and place the resulting file in PostgreSQL's data directory.

Append this task to `roles/database/tasks/main.yml`:

```yaml
- name: Allow the application user from the web host only
  ansible.builtin.template:
    src: pg_hba.conf.j2
    dest: /var/lib/pgsql/data/pg_hba.conf
    owner: postgres
    group: postgres
    mode: '0600'
  notify: Restart PostgreSQL
```

`src` is relative to this role's `templates/` directory on the control node. `dest` is an absolute path on the database host. Ownership is `postgres:postgres`, and mode `0600` means only the owner can read/write the file. Quote permission modes in YAML.

This task also notifies `Restart PostgreSQL` when its rendered content changes.

### 12.8 Start PostgreSQL and enable it at boot

The package and configuration are in place. We now need a running PostgreSQL service.

Append this task to `roles/database/tasks/main.yml`:

```yaml
- name: Enable and start PostgreSQL
  ansible.builtin.service:
    name: postgresql
    state: started
    enabled: true
```

`state: started` starts the service if it is stopped. `enabled: true` enables it after VM reboots. These are separate concepts: starting a service now does not automatically enable it at boot.

### 12.9 Apply pending database configuration changes

The configuration tasks may have queued a restart. We need those settings applied before we create the application login.

Append this task to `roles/database/tasks/main.yml`:

```yaml
- name: Apply database configuration before creating users
  ansible.builtin.meta: flush_handlers
```

`meta: flush_handlers` runs notified handlers at this point instead of waiting until the end of the play. If no preceding task changed anything, no restart is queued. This task is an ordering instruction, not a shell command.

### 12.10 Create the application's PostgreSQL login

Now create a dedicated database login for the application. It should not be a PostgreSQL superuser.

Append this task to `roles/database/tasks/main.yml`:

```yaml
- name: Create the application database user
  become: true
  become_user: postgres
  community.postgresql.postgresql_user:
    name: "{{ database_user }}"
    password: "{{ vault_database_password }}"
    role_attr_flags: NOSUPERUSER,NOCREATEDB,NOCREATEROLE
  no_log: true
```

`become: true` and `become_user: postgres` run this task as the PostgreSQL OS account, which can administer the local server through peer authentication.

The login name comes from `database_user`, and the password comes from the encrypted Vault. `NOSUPERUSER`, `NOCREATEDB`, and `NOCREATEROLE` avoid granting cluster-administration privileges. The application will own its own database and tables.

`no_log: true` hides this task's arguments and result from normal Ansible output because they contain a password. It is separate from Vault encryption.

### 12.11 Create the application database

The login exists. Next, create the `weather` database and make that login its owner.

Append this task to `roles/database/tasks/main.yml`:

```yaml
- name: Create the application database
  become: true
  become_user: postgres
  community.postgresql.postgresql_db:
    name: "{{ database_name }}"
    owner: "{{ database_user }}"
  register: database_created
```

`register: database_created` saves the module's result for later use. In particular, `database_created.changed` tells us whether this run created or changed the database. We will use it when deciding whether to apply the table schema.

### 12.12 Inspect the supplied table schema

Open `app/schema.sql` on the control node. It should contain:

```sql
CREATE TABLE IF NOT EXISTS weather_snapshots (
    country char(2) NOT NULL,
    postal_code varchar(12) NOT NULL,
    payload jsonb NOT NULL,
    fetched_at timestamptz NOT NULL,
    PRIMARY KEY (country, postal_code)
);
CREATE TABLE IF NOT EXISTS lookup_events (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    country char(2) NOT NULL,
    postal_code varchar(12) NOT NULL,
    source text NOT NULL CHECK (source IN ('provider', 'cache')),
    requested_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS lookup_events_requested_at_idx ON lookup_events (requested_at);
```

`weather_snapshots` stores the latest provider response for each country/postal-code pair. Its primary key prevents duplicate snapshot rows for the same pair. `lookup_events` records successful lookups and whether their source was `provider` or `cache`.

These tables support audit/history inspection. The application does not read old PostgreSQL snapshots as a second cache when the six-hour cache entry expires.

`IF NOT EXISTS` makes this initial schema safe to apply again. It is not a full migration system: changing the definition of an existing column later requires a planned database migration.

### 12.13 Copy the schema to the database host

The SQL file is currently on the control node. Copy it to a path the PostgreSQL OS account can read.

Append this task to `roles/database/tasks/main.yml`:

```yaml
- name: Copy the database schema
  ansible.builtin.copy:
    src: "{{ playbook_dir }}/app/schema.sql"
    dest: /var/lib/pgsql/weather-schema.sql
    owner: postgres
    group: postgres
    mode: '0600'
  register: database_schema
```

`playbook_dir` is the directory containing `site.yml`. This makes the source path independent of where the role itself lives. `register: database_schema` records whether the copied SQL file changed.

### 12.14 Create the tables as the application owner

Now run the SQL file against the application database. We should do this when the schema file changes or when the database is newly created.

Append this task to `roles/database/tasks/main.yml`:

```yaml
- name: Create application tables as their owner
  become: true
  become_user: postgres
  community.postgresql.postgresql_script:
    login_db: "{{ database_name }}"
    path: /var/lib/pgsql/weather-schema.sql
    session_role: "{{ database_user }}"
  when: database_schema.changed or database_created.changed
```

`login_db` chooses the target database. The task authenticates locally as `postgres`, then `session_role` runs the SQL as the application role so the application owns the tables and identity sequence.

The `when:` expression uses the two registered results. On an ordinary unchanged second run, both are false and this task is skipped. Including `database_created.changed` also handles a database recreated while the copied schema file remains unchanged.

### 12.15 Start the firewall

We installed `firewalld` earlier. Now start and enable it before applying a rule to the running firewall.

Append this task to `roles/database/tasks/main.yml`:

```yaml
- name: Enable and start the firewall
  ansible.builtin.service:
    name: firewalld
    state: started
    enabled: true
```

Starting the firewall first allows the next task to change both its saved configuration and its active configuration. On this lab image, the default zone already permits SSH; confirm the image's SSH access before starting a firewall on a different base image.

### 12.16 Permit PostgreSQL access from the web host

The application needs to reach port 5432. Allow only the web host's private address to connect.

Append this task to `roles/database/tasks/main.yml`:

```yaml
- name: Allow PostgreSQL traffic from the web host
  ansible.posix.firewalld:
    rich_rule: 'rule family="ipv4" source address="{{ web_private_ip }}/32" port port="5432" protocol="tcp" accept'
    permanent: true
    immediate: true
    state: enabled
```

The rich rule combines a source address and destination port. `/32` means exactly one IPv4 address. `permanent: true` saves the rule for reboot; `immediate: true` applies it now. `state: enabled` ensures the rule exists.

Do not replace this with a broad `5432/tcp` opening to every host. The database role is now complete: 13 tasks, one template and one handler.

## 13. Write the Cache Role

All tasks in this section go into `roles/cache/tasks/main.yml`, in order. They run on the `cache` group.

The cache must listen privately, require a password, persist entries across normal restarts and accept requests from the web host.

### 13.1 Install the cache server and firewall

Now we need to install Valkey and the firewall package. Use the package name from our shared variables.

Append this task to `roles/cache/tasks/main.yml`:

```yaml
- name: Install the cache server and firewall
  ansible.builtin.dnf:
    name:
      - "{{ cache_package }}"
      - firewalld
    state: present
```

`cache_package` resolves to `valkey` on our RHEL 10 hosts. This is a server package on the cache VM; the application's Redis client library is installed separately on the web VM.

### 13.2 Create the cache configuration template

Create `roles/cache/templates/valkey.conf.j2`:

```jinja
bind 127.0.0.1 {{ cache_private_ip }}
protected-mode yes
port 6379
requirepass {{ vault_cache_password | to_json }}
daemonize no
supervised systemd
logfile ""
dir /var/lib/valkey
maxmemory {{ cache_memory }}
# Preserve every entry until its TTL expires; fail explicitly if memory is full.
maxmemory-policy noeviction
# Persist cached weather across service restarts; expiration timestamps survive.
appendonly yes
appendfsync everysec
save ""
```

Read the important settings before continuing:

| Setting | Why we use it |
| --- | --- |
| `bind` | Listen on localhost and the private cache IP |
| `protected-mode yes` | Keep the server's protected mode enabled |
| `requirepass` | Require the password stored in Vault |
| `daemonize no` / `supervised systemd` | Let systemd supervise the server process |
| `dir` | Store cache persistence files in the package's data directory |
| `maxmemory` | Set the 256 MiB cache budget from our variable |
| `maxmemory-policy noeviction` | Avoid silently evicting unexpired entries when memory is full |
| `appendonly yes` | Record changes so cache entries survive normal restarts |
| `appendfsync everysec` | Flush the append-only log approximately every second |
| `save ""` | Disable scheduled snapshot persistence; this lab uses the append-only log |

`to_json` quotes/escapes the password in the generated configuration. Keep it in the template rather than typing the actual password into the file.

The six-hour TTL is **not** configured as a global server setting here. The application sets `ex=21600` when it writes a successful weather response. Reads do not reset that expiry.

`noeviction` preserves existing entries but makes new writes fail if the memory budget is exhausted. Increase capacity for a larger workload. A sudden crash may lose approximately the last second of changes with this persistence setting.

### 13.3 Create the cache restart handler

Create `roles/cache/handlers/main.yml`:

```yaml
---
- name: Restart cache
  ansible.builtin.service:
    name: "{{ cache_service }}"
    state: restarted
```

The next task will notify this handler when the cache configuration changes.

### 13.4 Deploy the protected cache configuration

Render the template into the configuration path used by the RHEL Valkey service.

Append this task to `roles/cache/tasks/main.yml`:

```yaml
- name: Configure the private password-protected cache
  ansible.builtin.template:
    src: valkey.conf.j2
    dest: "{{ cache_config_path }}"
    owner: root
    group: valkey
    mode: '0640'
  no_log: true
  notify: Restart cache
```

The configuration is owned by root and readable by the `valkey` group. Mode `0640` prevents other users from reading its password. `no_log` suppresses secret-bearing template task output, and `notify` schedules a restart if the file changes.

### 13.5 Start and enable the cache service

Now start the cache service and make it start after a reboot.

Append this task to `roles/cache/tasks/main.yml`:

```yaml
- name: Enable and start the cache
  ansible.builtin.service:
    name: "{{ cache_service }}"
    state: started
    enabled: true
```

`cache_service` resolves to `valkey`. This task does not restart an already-running service unnecessarily; configuration changes are handled by the restart handler.

### 13.6 Start and enable the firewall

Start the cache host's firewall before applying its runtime rule.

Append this task to `roles/cache/tasks/main.yml`:

```yaml
- name: Enable and start the firewall
  ansible.builtin.service:
    name: firewalld
    state: started
    enabled: true
```

The rule in the next task needs the running firewall for `immediate: true`. As with the database host, the base image must allow the SSH administration path.

### 13.7 Permit cache access from the web host

The web application connects to port 6379. Restrict that port to the web host's private address.

Append this task to `roles/cache/tasks/main.yml`:

```yaml
- name: Allow cache traffic from the web host
  ansible.posix.firewalld:
    rich_rule: 'rule family="ipv4" source address="{{ web_private_ip }}/32" port port="6379" protocol="tcp" accept'
    permanent: true
    immediate: true
    state: enabled
```

The source address comes from the same `web_private_ip` variable used in the database role. Both runtime and saved firewall rules are updated. The control node does not need network access to the cache protocol: it manages the host through SSH.

### 13.8 Apply cache changes before deploying the application

If the cache configuration changed, restart it before the playbook moves on to the web host.

Append this task to `roles/cache/tasks/main.yml`:

```yaml
- name: Apply cache configuration before the next play
  ansible.builtin.meta: flush_handlers
```

This flushes any queued `Restart cache` handler. The cache role is now complete: six tasks, one template and one handler.

## 14. Write the Webserver Role

All tasks in this section go into `roles/webserver/tasks/main.yml`, in order. They run on the `webserver` group.

Nginx accepts the browser's HTTP requests. It forwards them to Gunicorn on localhost. Gunicorn runs the Flask application, which talks to the database, cache and OpenWeather.

### 14.1 Install the web and Python packages

Now we need Nginx, Python, pip, SELinux management support and a firewall on the web host.

Append this task to `roles/webserver/tasks/main.yml`:

```yaml
- name: Install Nginx, Python and security tools
  ansible.builtin.dnf:
    name:
      - nginx
      - python3
      - python3-pip
      - python3-libselinux
      - python3-libsemanage
      - policycoreutils-python-utils
      - firewalld
    state: present
```

`nginx` is the web entry point. `python3` runs the backend and creates its virtual environment. `python3-pip` installs the application's Python requirements.

The SELinux libraries and `policycoreutils-python-utils` support managing the required security configuration while leaving SELinux enforcing. `firewalld` manages HTTP access.

### 14.2 Create an unprivileged application account

The weather process should have its own OS account rather than run as root. Create a service account named `weather`.

Append this task to `roles/webserver/tasks/main.yml`:

```yaml
- name: Create a service account without a login shell
  ansible.builtin.user:
    name: weather
    system: true
    create_home: false
    shell: /sbin/nologin
```

`system: true` creates a system account. `create_home: false` avoids creating an unused home directory. `/sbin/nologin` prevents interactive shell logins. The RHEL user module creates the matching primary group for this new account; the following tasks use that group for file permissions.

### 14.3 Create the application directory

Now create the directory where the web host will store the application source and its virtual environment.

Append this task to `roles/webserver/tasks/main.yml`:

```yaml
- name: Create the application directory
  ansible.builtin.file:
    path: "{{ app_directory }}"
    state: directory
    owner: root
    group: weather
    mode: '0755'
```

`app_directory` resolves to `/opt/weather`. Root owns the deployed code, while the application can read and traverse it. The service account does not need permission to rewrite its own program files.

### 14.4 Create the web role handlers

The source, requirements, secrets and service definition can all require an application restart. Nginx configuration changes require a reload.

Create `roles/webserver/handlers/main.yml`:

```yaml
---
- name: Restart weather application
  ansible.builtin.systemd_service:
    name: weather
    state: restarted
    daemon_reload: true

- name: Reload Nginx
  ansible.builtin.service:
    name: nginx
    state: reloaded
```

`daemon_reload: true` asks systemd to reread unit files before restarting the application. The Nginx handler reloads its configuration without using an application restart. The upcoming tasks notify these handlers by their exact names.

### 14.5 Copy the supplied application source

The application source is in the practice project's `app/` directory. We need to copy it from the control node to the web host.

Append this task to `roles/webserver/tasks/main.yml`:

```yaml
- name: Copy the application source
  ansible.builtin.copy:
    src: "{{ playbook_dir }}/app/"
    dest: "{{ app_directory }}/"
    owner: root
    group: weather
    mode: '0644'
    directory_mode: '0755'
  notify: Restart weather application
```

The trailing slash in `src` copies the contents of `app/` into `/opt/weather/`, producing `/opt/weather/weather.py`, `/opt/weather/requirements.txt` and `/opt/weather/static/`.

Files get mode `0644`; directories get `0755`. Keep virtual environments, local secrets and test artifacts outside the supplied `app/` directory so this copy task does not deploy them. If source files change, the task notifies the application restart handler.

### 14.6 Install Python requirements into an application virtual environment

Now install Flask, Gunicorn, the database/cache clients and the other packages listed in `app/requirements.txt`. Give the application its own Python environment.

Append this task to `roles/webserver/tasks/main.yml`:

```yaml
- name: Install the application dependencies in a virtual environment
  ansible.builtin.pip:
    requirements: "{{ app_directory }}/requirements.txt"
    virtualenv: "{{ app_directory }}/venv"
    virtualenv_command: /usr/bin/python3 -m venv
  notify: Restart weather application
```

The requirements file now exists on the **web host** because the previous task copied it. The `pip` module creates `/opt/weather/venv` with the RHEL Python interpreter if needed, then installs the pinned requirements there.

This environment is different from `~/.venvs/ansible` on the control node. System Python remains available for Ansible modules. The service will use the Gunicorn executable inside the application environment.

### 14.7 Create a protected configuration directory

The application needs its API key and service passwords at runtime. Store the rendered configuration separately from application source.

Append this task to `roles/webserver/tasks/main.yml`:

```yaml
- name: Create the protected configuration directory
  ansible.builtin.file:
    path: /etc/weather
    state: directory
    owner: root
    group: weather
    mode: '0750'
```

Mode `0750` allows root and the `weather` group to traverse this directory; other users cannot access it. In the next steps we will render the secrets into a `0640` configuration file inside it.

### 14.8 Create the application configuration template

Create `roles/webserver/templates/config.json.j2`:

```jinja
{
  "openweather_api_key": {{ vault_openweather_api_key | to_json }},
  "database": {
    "host": {{ database_private_ip | to_json }},
    "port": 5432,
    "dbname": {{ database_name | to_json }},
    "user": {{ database_user | to_json }},
    "password": {{ vault_database_password | to_json }}
  },
  "cache": {
    "host": {{ cache_private_ip | to_json }},
    "port": 6379,
    "password": {{ vault_cache_password | to_json }}
  }
}
```

The nonsecret settings come from `main.yml`; the passwords and API key come from `vault.yml`. Ansible decrypts the Vault on the control node and renders this file over SSH to the web host.

`to_json` produces correctly escaped JSON values, including quotes where required. Do not add another pair of quotes around these expressions or paste real passwords into the template.

Vault protects the stored variables file. The running application still needs a readable runtime configuration, which is why we protect the destination with filesystem permissions and keep it out of the web static directory.

### 14.9 Deploy the runtime secrets file

Now render the JSON configuration and make it readable only by root and the application group.

Append this task to `roles/webserver/tasks/main.yml`:

```yaml
- name: Write the vaulted application secrets
  ansible.builtin.template:
    src: config.json.j2
    dest: /etc/weather/config.json
    owner: root
    group: weather
    mode: '0640'
  no_log: true
  notify: Restart weather application
```

Mode `0640` lets the `weather` process read the file but not modify it. `no_log` prevents the task from displaying the rendered secrets. Updating a secret notifies the application restart handler so the process reads the new configuration.

### 14.10 Create the systemd service template

We need the backend to keep running after an SSH session ends and start automatically after reboot. Create `roles/webserver/templates/weather.service.j2`:

```ini
[Unit]
Description=Weatherly weather application
After=network-online.target
Wants=network-online.target

[Service]
User=weather
Group=weather
WorkingDirectory={{ app_directory }}
Environment=WEATHER_CONFIG=/etc/weather/config.json
Environment=PYTHONDONTWRITEBYTECODE=1
ExecStart={{ app_directory }}/venv/bin/gunicorn --bind 127.0.0.1:8000 --workers 2 --threads 4 --timeout 60 --access-logfile /dev/null 'weather:create_app()'
Restart=on-failure
RestartSec=3
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=strict
ProtectHome=true
UMask=0077

[Install]
WantedBy=multi-user.target
```

Read these settings carefully:

| Setting | Purpose |
| --- | --- |
| `User` / `Group` | Run as the unprivileged `weather` account |
| `WorkingDirectory` | Make the application module available to Gunicorn |
| `WEATHER_CONFIG` | Tell the application where to read its protected JSON settings |
| `PYTHONDONTWRITEBYTECODE` | Avoid writing Python bytecode into the read-only code directory |
| `ExecStart` | Start Gunicorn with the Flask application factory `weather:create_app()` |
| `--bind 127.0.0.1:8000` | Accept backend connections only from this web host |
| `--workers 2 --threads 4` | Allow multiple requests to be served |
| `Restart=on-failure` | Restart the process if it exits unsuccessfully |
| `ProtectSystem=strict` | Make the filesystem read-only to the service, apart from allowed private areas |
| `ProtectHome` / `NoNewPrivileges` | Restrict access to home directories and additional privileges |

Keep the `ExecStart` command on one line in the file. The network dependencies are on other VMs, so their availability is checked by the application readiness endpoint rather than by local systemd service dependencies.

### 14.11 Install the application service definition

Render that systemd unit on the web host.

Append this task to `roles/webserver/tasks/main.yml`:

```yaml
- name: Install the application service
  ansible.builtin.template:
    src: weather.service.j2
    dest: /etc/systemd/system/weather.service
    owner: root
    group: root
    mode: '0644'
  notify: Restart weather application
```

The unit file itself contains a configuration-file path, not the actual API key or passwords. If it changes, the application handler reloads systemd's unit definitions and restarts the service.

### 14.12 Allow the reverse proxy connection under SELinux

Nginx must connect to Gunicorn on port 8000. Even though that connection is local, SELinux policy must permit it.

Append this task to `roles/webserver/tasks/main.yml`:

```yaml
- name: Allow Nginx to connect to the local application under SELinux
  ansible.posix.seboolean:
    name: httpd_can_network_connect
    state: true
    persistent: true
```

This enables the `httpd_can_network_connect` boolean, allowing the web-server SELinux domain to initiate network connections. `persistent: true` keeps it enabled across reboots. This boolean permits more than just port 8000, but it does not disable SELinux; Gunicorn still binds only to localhost.

### 14.13 Create the Nginx configuration template

Create `roles/webserver/templates/nginx.conf.j2`:

```nginx
user nginx;
worker_processes auto;
error_log /var/log/nginx/error.log warn;
pid /run/nginx.pid;
include /usr/share/nginx/modules/*.conf;
events { worker_connections 1024; }
http {
    include /etc/nginx/mime.types;
    default_type application/octet-stream;
    server_tokens off;
    sendfile on;
    # Log the path without query strings (no country/postal data in access logs).
    log_format weather '$remote_addr $request_method $uri $status';
    access_log /var/log/nginx/access.log weather;
    limit_req_zone $binary_remote_addr zone=weather:10m rate=10r/m;
    server {
        listen 80 default_server;
        server_name _;
        client_max_body_size 2k;
        add_header X-Content-Type-Options nosniff always;
        add_header X-Frame-Options DENY always;
        add_header Referrer-Policy no-referrer always;
        add_header Content-Security-Policy "default-src 'self'; style-src 'self'; script-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'" always;
        location = /api/weather {
            limit_req zone=weather burst=10 nodelay;
            limit_req_status 429;
            error_page 429 = @rate_limited;
            proxy_pass http://127.0.0.1:8000;
            proxy_read_timeout 45s;
            proxy_set_header Host $host;
        }
        location @rate_limited {
            default_type application/json;
            return 429 '{"error":"Too many searches. Please wait a minute and try again."}';
        }
        location / {
            proxy_pass http://127.0.0.1:8000;
            proxy_set_header Host $host;
        }
    }
}
```

What this configuration does:

- Listens on HTTP port 80 for the private lab.
- Forwards `/` and static requests to the Flask application at `127.0.0.1:8000`.
- Handles `/api/weather` separately so searches can be rate-limited.
- Allows an average of 10 searches per minute per source IP, with a burst of 10.
- Returns a JSON error for rate-limited searches so the GUI can show a useful message.
- Adds browser security headers and permits scripts/styles from the application itself.
- Records the request path rather than its query string in the access log.

This is the complete Nginx configuration for a dedicated lab web host. We are replacing `/etc/nginx/nginx.conf`, not adding a fragment inside an existing `http` block.

The lab uses an SSH tunnel for laptop access. A public deployment would need its own DNS, HTTPS and ingress configuration. Do not put the API key into Nginx or frontend JavaScript.

### 14.14 Deploy and validate Nginx configuration

Render the Nginx template, but first check that the proposed configuration is valid.

Append this task to `roles/webserver/tasks/main.yml`:

```yaml
- name: Configure Nginx as the web entry point
  ansible.builtin.template:
    src: nginx.conf.j2
    dest: /etc/nginx/nginx.conf
    owner: root
    group: root
    mode: '0644'
    validate: /usr/sbin/nginx -t -c %s
  notify: Reload Nginx
```

`validate` runs `nginx -t -c` against the temporary rendered file before Ansible replaces the destination. Ansible substitutes the temporary file path for `%s`. A syntax error stops this task rather than installing the invalid configuration.

When the file changes, the role queues `Reload Nginx`.

### 14.15 Start and enable the backend

The source, dependencies, configuration and service unit are ready. Start the application service now.

Append this task to `roles/webserver/tasks/main.yml`:

```yaml
- name: Enable and start the application
  ansible.builtin.systemd_service:
    name: weather
    state: started
    enabled: true
    daemon_reload: true
```

`daemon_reload` ensures systemd knows about the new unit. `state: started` starts it, and `enabled: true` starts it after VM reboots. A queued handler may restart it once later in the initial deployment to apply all notified changes together.

### 14.16 Start and enable Nginx

The backend is running. Start Nginx so it can accept customer HTTP requests and forward them to the backend.

Append this task to `roles/webserver/tasks/main.yml`:

```yaml
- name: Enable and start Nginx
  ansible.builtin.service:
    name: nginx
    state: started
    enabled: true
```

Nginx and the application are separate services on the same web host. Starting one does not automatically start the other, which is why we have an explicit task for each.

### 14.17 Start and enable the web host firewall

Start the firewall before opening HTTP in its active configuration.

Append this task to `roles/webserver/tasks/main.yml`:

```yaml
- name: Enable and start the firewall
  ansible.builtin.service:
    name: firewalld
    state: started
    enabled: true
```

This follows the same pattern as the database and cache roles. SSH remains the administration path, while HTTP will be the customer's entry point.

### 14.18 Permit HTTP traffic

Now allow access to the Nginx HTTP service.

Append this task to `roles/webserver/tasks/main.yml`:

```yaml
- name: Allow HTTP to the web host
  ansible.posix.firewalld:
    service: http
    permanent: true
    immediate: true
    state: enabled
```

The predefined firewalld service `http` represents TCP port 80. The rule is applied now and saved for reboot. We do not open port 8000: the backend is deliberately reachable only through Nginx on this host.

### 14.19 Apply pending restarts and reloads

The source/configuration tasks may have queued service handlers. Apply them before checking whether the final application is healthy.

Append this task to `roles/webserver/tasks/main.yml`:

```yaml
- name: Apply pending service changes before verification
  ansible.builtin.meta: flush_handlers
```

This prevents a health check from checking an old running version while a restart is still queued. Only notified handlers run.

### 14.20 Verify the application through Nginx

Finally, make an HTTP request from the web host through its local Nginx listener to the application's liveness endpoint.

Append this task to `roles/webserver/tasks/main.yml`:

```yaml
- name: Verify the application responds through Nginx
  ansible.builtin.uri:
    url: http://127.0.0.1/healthz/live
    status_code: 200
  register: webserver_health
  retries: 10
  delay: 3
  until: webserver_health.status == 200
```

Because this task runs on the web host, `127.0.0.1` refers to that host, not the control node. A response of HTTP 200 proves Nginx can reach the running Flask app.

The registered result is checked by `until`. Ansible retries with a three-second delay if the service is still starting. This is a liveness check; we will separately verify database/cache readiness and a real OpenWeather search after deployment.

The web role is complete: 16 tasks, three templates and two handlers.

## 15. Write the Single Deployment Playbook

Now connect the three roles to their inventory groups. Create `site.yml` in the project root with:

```yaml
---
# Run from the control node: ansible-navigator run site.yml -m stdout
# Dependencies first, then the web application. Exactly three roles.
- name: Set up the database host
  hosts: database
  become: true
  pre_tasks:
    - name: Check that strong passwords were supplied through Vault
      ansible.builtin.assert:
        that:
          - vault_database_password | default('') | length >= 32
          - vault_cache_password | default('') | length >= 32
        fail_msg: Run scripts/init-vault.py before deploying.
      no_log: true
  roles:
    - database

- name: Set up the cache host
  hosts: cache
  become: true
  roles:
    - cache

- name: Set up the web host
  hosts: webserver
  become: true
  roles:
    - webserver
```

There are three plays and three role calls:

1. The first play runs `database` on the database host.
2. The second play runs `cache` on the cache host.
3. The last play runs `webserver` on the web host.

`become: true` enables sudo for each play. Individual database-administration tasks override the target account with `become_user: postgres`.

The first play also checks that both service passwords have at least 32 characters. `default('')` makes missing values fail the check. `no_log` prevents secret-bearing assertion output from being displayed.

If this check fails and you already created the Vault manually, use `ansible-vault edit inventory/group_vars/all/vault.yml` and fix the passwords. The message mentions the supplied initialization helper for students who have not created a Vault yet; that helper will not overwrite an existing Vault.

The playbook is the entry point. The ordered task files contain the implementation. We are not using a separate deployment playbook for each service.

## 16. Check the Completed File Structure

Before running the playbook, confirm you have created every required file:

```text
weatherly-practice/
├── ansible.cfg
├── ansible-navigator.yml
├── requirements-control.txt
├── site.yml
├── .gitignore
├── .local/
│   └── vault-password
├── collections/
│   ├── requirements.yml
│   └── ansible_collections/            # Downloaded by ansible-galaxy
├── inventory/
│   ├── hosts.yml
│   └── group_vars/all/
│       ├── main.yml
│       └── vault.yml                   # Encrypted
├── roles/
│   ├── database/
│   │   ├── tasks/main.yml
│   │   ├── handlers/main.yml
│   │   └── templates/pg_hba.conf.j2
│   ├── cache/
│   │   ├── tasks/main.yml
│   │   ├── handlers/main.yml
│   │   └── templates/valkey.conf.j2
│   └── webserver/
│       ├── tasks/main.yml
│       ├── handlers/main.yml
│       └── templates/
│           ├── config.json.j2
│           ├── weather.service.j2
│           └── nginx.conf.j2
├── app/                               # Supplied application source
└── scripts/                           # Supplied optional helpers
```

```bash
find roles -type f | sort
ansible-navigator run site.yml --syntax-check -m stdout
ansible-navigator run site.yml --list-hosts -m stdout
ansible-navigator run site.yml --list-tasks -m stdout
```

Expected results:

- Syntax check completes without a YAML/module error.
- The three plays target their corresponding hosts.
- Tasks appear in the same order you wrote them.

A syntax check does not prove that a service starts or a password works. It catches structural problems before making changes.

Common authoring errors at this point are tabs, a misindented `notify`, missing quotes around a value that starts with `{{`, a misspelled handler name, an uninstalled collection, or saving a template in `tasks/` instead of `templates/`.

## 17. Deploy Using Ansible Navigator

From the practice directory on the control node, run:

```bash
source ~/.venvs/ansible/bin/activate
cd ~/weatherly-practice
ansible-navigator run site.yml -m stdout
```

The plays run in dependency order: database, cache, then webserver. Package downloads and the first Python dependency installation can take several minutes.

Read the task output:

| Result | Meaning |
| --- | --- |
| `ok` | The desired state already exists |
| `changed` | Ansible changed the host to reach the desired state |
| `skipped` | A condition said the task was not needed |
| `failed` | A task could not complete; inspect the first failure |
| `unreachable` | Ansible could not connect to the host |

At the end, inspect `PLAY RECAP`. All three hosts should have `failed=0` and `unreachable=0`. On a fresh set of hosts, many tasks should show changes. On hosts that already have the same configuration, fewer changes are expected.

If a task fails, fix its cause and run the same playbook again. The modules and the initialization guard let already-completed tasks safely converge on the desired state. Do not reset the database to retry a package or web configuration failure.

For focused troubleshooting after all files have been written, you can run a play against one group using the same playbook:

```bash
ansible-navigator run site.yml --limit database -m stdout
ansible-navigator run site.yml --limit cache -m stdout
ansible-navigator run site.yml --limit webserver -m stdout
```

These are optional troubleshooting commands, not additional playbooks. A new deployment still needs all three groups. Updating database/cache passwords requires coordinating all three roles so the web app receives matching credentials.

## 18. Verify the Database Role

Connect from the control node:

```bash
ssh -i ~/.ssh/weather_lab student@10.77.250.10
```

On the **database host**, run:

```bash
sudo systemctl is-active postgresql
sudo systemctl is-enabled postgresql
sudo -u postgres psql -d weather -c '\dt'
sudo firewall-cmd --list-rich-rules
sudo ss -lnt | grep 5432
getenforce
```

Expected results:

- PostgreSQL is `active` and `enabled`.
- The `weather_snapshots` and `lookup_events` tables exist and are owned by `weather`.
- A rich rule permits `10.77.250.9/32` to TCP port 5432.
- PostgreSQL listens on localhost and its private address.
- SELinux reports `Enforcing`.

Type `exit` to return to the control node. Do not test PostgreSQL directly from the control node's network address and assume it should be allowed: the application firewall rule permits only the web host.

## 19. Verify the Cache Role

From the control node, connect:

```bash
ssh -i ~/.ssh/weather_lab student@10.77.250.11
```

On the **cache host**, run:

```bash
sudo systemctl is-active valkey
sudo systemctl is-enabled valkey
sudo firewall-cmd --list-rich-rules
sudo ss -lnt | grep 6379
getenforce
```

Expected results: Valkey is active/enabled, it listens on localhost and `10.77.250.11:6379`, the rich rule permits only the web host, and SELinux remains enforcing.

Do not print the whole Valkey configuration during a classroom demo because it contains the rendered password. Type `exit` to return to the control node.

## 20. Verify the Web Role and Dependency Readiness

From the control node, connect:

```bash
ssh -i ~/.ssh/weather_lab student@10.77.250.9
```

On the **web host**, run:

```bash
sudo systemctl is-active nginx weather
sudo nginx -t
sudo ss -lnt | grep -E ':80 |:8000 '
getsebool httpd_can_network_connect
getenforce
curl -sS http://127.0.0.1/healthz/live
curl -sS -w '\nHTTP %{http_code}\n' http://127.0.0.1/healthz/ready
```

Expected liveness response:

```json
{"status":"ok"}
```

Expected readiness response, followed by HTTP 200:

```json
{"api_key_configured":true,"cache":true,"database":true}
```

Readiness checks database/cache connections and whether a key is present. It does not call OpenWeather to validate the key. A real search in the next section verifies that.

If you deliberately left the API key blank, readiness returns HTTP 503 with `api_key_configured: false`. Edit the Vault on the control node and rerun the webserver play after supplying your key.

Type `exit` to return to the control node.

## 21. Open the GUI from Your Laptop

The lab addresses are private. For the supplied Proxmox setup, open a **laptop terminal**, not a control-node shell, and run:

```bash
ssh -N -L 8088:10.77.250.9:80 root@192.168.159.6
```

Leave that terminal open. `-N` means no remote shell command; `-L` forwards your laptop's port 8088 to port 80 on the web host through Proxmox.

If your instructor uses a different jump host or assigned web address, substitute those values. Then open [http://localhost:8088](http://localhost:8088) in your laptop browser.

You should see the Weatherly heading, country selector, PIN/postal-code field and Find weather button. Choose India, enter `560001`, and click **Find weather**.

Expected result: a location label, temperature, description, feels-like temperature, humidity, wind and visibility. Values depend on the provider response; do not expect the exact numbers in a screenshot.

OpenWeather may name a postal result after a nearby administrative area. In the verified reference run, `IN / 560001` returned “Devanahalli taluk”. The application preserves the provider's label and coordinates.

If you see an API configuration message, verify the key in Vault and rerun the web role. An expired/unactivated key can fail a real lookup even when the readiness endpoint says a key is configured.

## 22. Prove the Six-Hour Cache Works

### 22.1 Make two identical searches

On the **control node**, run these two requests against the private web address:

```bash
curl -sS 'http://10.77.250.9/api/weather?country=US&postal_code=10001' | python3 -m json.tool
curl -sS 'http://10.77.250.9/api/weather?country=US&postal_code=10001' | python3 -m json.tool
```

For a location that is not already cached:

1. The first response has `"source": "provider"`.
2. The second response has `"source": "cache"`.
3. Both have the same weather values, `fetched_at`, and `expires_at`.
4. `expires_at - fetched_at` is exactly `21600` seconds.
5. `audit_saved` is `true` when the database write succeeds.

If someone has already requested New York, the first request can correctly be a cache hit too. Use a different valid country/postal-code pair to observe a miss; do not clear another learner's cache.

### 22.2 Inspect the decreasing TTL

Connect to the **web host** from the control node, then run:

```bash
sudo /opt/weather/venv/bin/python - <<'PY'
import json
import redis
with open('/etc/weather/config.json') as file:
    config = json.load(file)
cache = redis.Redis(**config['cache'])
print(cache.ttl('weather:v1:US:10001'))
PY
```

This reads the password from the protected runtime file and prints only the remaining TTL. Immediately after a fresh fetch it should be close to 21600. Run the same customer search again, then rerun the TTL check: it should keep decreasing rather than reset to six hours.

`-2` means the entry does not exist. `-1` would mean an entry has no expiry and would be unexpected for this application's weather entries.

The key includes both country and postal code. This avoids treating the same postal text in two countries as the same location.

### 22.3 Verify database lookup records

On the **database host**, run:

```bash
sudo -u postgres psql -d weather -c   "SELECT country, postal_code, source, requested_at FROM lookup_events ORDER BY id DESC LIMIT 10;"
sudo -u postgres psql -d weather -c   "SELECT country, postal_code, fetched_at FROM weather_snapshots;"
```

You should see successful requests with `provider` and `cache` sources. The latest snapshot is replaced on a new provider fetch, while successful lookup events accumulate.

### 22.4 Explain where the TTL is implemented

On the **control node**, inspect the supplied backend:

```bash
grep -nE 'CACHE_SECONDS|self.cache.set|self.cache.lock' app/weather.py
```

The application defines `CACHE_SECONDS = 21600` and passes it as the expiry when it sets a weather entry. A distributed lock combines simultaneous misses for the same location into one provider refresh. The response shows a fetch time and expiry so customers can see that saved weather is older than a newly fetched result.

Do not lower the deployed TTL just to speed up the lesson. The supplied automated tests simulate expiry; verifying the TTL and source change demonstrates the live behavior without waiting six hours.

## 23. Run the Same Playbook Again

Return to the **control node** and run:

```bash
cd ~/weatherly-practice
source ~/.venvs/ansible/bin/activate
ansible-navigator run site.yml -m stdout
```

If you have not changed files, variables or managed-host state, all three hosts should report `changed=0`, `failed=0` and `unreachable=0`.

This is idempotence: repeated runs maintain the desired state without repeatedly reinstalling packages, reinitializing PostgreSQL or restarting unchanged services. The schema execution task should be skipped when its file and database are unchanged.

To observe an intentional configuration change in your own lab, edit `cache_memory` in `inventory/group_vars/all/main.yml` from `256mb` to `320mb`, then run the same playbook. The cache template should change and the cache handler should run. Restore `256mb` and rerun to return to the original configuration. Keep the memory setting within your VM's capacity.

## 24. Practice Reading Failures

Start with a safe customer-input test: enter an invalid postal code such as `<script>` in the GUI. The application should show a validation error, hide the old result and allow another search. It should not call OpenWeather for an invalid format.

For infrastructure failure demonstrations, use only the candidate's assigned disposable lab and restore the service immediately afterward.

### 24.1 Observe a cache outage

On the **cache host**:

```bash
sudo systemctl stop valkey
```

Make a search in the browser. Expect a friendly unavailable message. The application does not bypass the failed cache and flood the upstream API with every request.

Restore the cache on the **cache host**:

```bash
sudo systemctl start valkey
```

Repeat the search and check readiness. The append-only persistence should retain previously written entries with their original expiry.

### 24.2 Observe a database outage

On the **database host**:

```bash
sudo systemctl stop postgresql
```

Request a valid cached location. Weather can still be returned, but its response will have `audit_saved: false`, the web service logs a warning, and readiness reports a failed database check. Audit events missed during the outage are not replayed automatically.

Restore PostgreSQL on the **database host**:

```bash
sudo systemctl start postgresql
```

Verify readiness becomes healthy and new successful lookups are recorded again. Do not use real API-key changes or destructive database operations just to demonstrate an error.

## 25. Troubleshoot in the Order the Request Travels

| Symptom | First checks |
| --- | --- |
| `ansible-navigator: command not found` | Activate `~/.venvs/ansible` on the control node |
| Module/collection not found | Install `collections/requirements.yml`; check `collections_path` |
| Vault password-file error | Run from the practice directory; confirm the matching `.local/vault-password` exists |
| SSH unreachable | Verify inventory IP, key, host-key trust, network and `sudo -n true` |
| DNF failure | Check authorized RHEL BaseOS/AppStream repositories and the lab mirror |
| Permission error becoming `postgres` | Confirm the `acl` package and the task's `become` settings |
| Handler not found | Match `notify` exactly to a handler's `name` |
| Nginx validation failure | Run `sudo nginx -t` and inspect the template's braces/semicolons |
| HTTP 502 | Check `weather.service`, the virtual environment and localhost port 8000 |
| Readiness has `cache: false` | Check Valkey, the password, bind address and web-only firewall rule |
| Readiness has `database: false` | Check PostgreSQL, login/database names, password, `pg_hba.conf` and firewall |
| Lookup says configuration failure | Confirm a valid activated OpenWeather key is in Vault, then deploy the web role |
| Postal code not found | Check the country/code pair and OpenWeather geocoder coverage |
| HTTP 429 | Wait before searching again; the lab has a search rate limit |
| Browser page unreachable | Check the laptop tunnel and Nginx on the assigned web VM |

Useful commands on the **web host**:

```bash
sudo journalctl -u weather -n 50 --no-pager
sudo tail -n 50 /var/log/nginx/error.log
sudo ausearch -m AVC -ts recent
```

Useful commands on the **database host**:

```bash
sudo journalctl -u postgresql -n 50 --no-pager
```

Useful commands on the **cache host**:

```bash
sudo journalctl -u valkey -n 50 --no-pager
```

If a task uses `no_log`, Ansible intentionally hides details that may contain secrets. Check variable names, file ownership and service logs rather than removing the protection and publishing passwords in a screenshot.

Do not turn off SELinux to work around a web error. Check the AVC log and the configured boolean. Do not print `/etc/weather/config.json` or the cache password in classroom output.

See [OPERATIONS.md](OPERATIONS.md) for backups, credential rotation, retention and capacity planning.

## 26. Prepare Your Work for GitHub

Create public examples on the **control node**:

```bash
cp inventory/hosts.yml inventory/hosts.example.yml
```

Review the example inventory and replace lab-specific addresses/key paths if needed. Create `inventory/vault.example.yml` manually using placeholders:

```yaml
---
vault_openweather_api_key: ""
vault_database_password: "REPLACE_WITH_A_RANDOM_PASSWORD"
vault_cache_password: "REPLACE_WITH_A_RANDOM_PASSWORD"
```

Keep that example outside `group_vars/all/`. Never create it by decrypting and copying your real Vault values.

When you are ready to track this practice directory locally:

```bash
git init
git status --short --ignored
git check-ignore .local/vault-password inventory/group_vars/all/vault.yml inventory/hosts.yml
git add .gitignore ansible.cfg ansible-navigator.yml requirements-control.txt site.yml
git add roles app scripts collections/requirements.yml
git add inventory/hosts.example.yml inventory/vault.example.yml inventory/group_vars/all/main.yml
git diff --cached --stat
```

Review staged file contents before committing. The real Vault, its password, private keys, runtime configuration, local inventory and downloaded environments should not be staged. This guide does not publish a repository automatically.

Add your own README explaining the architecture, how to run the playbook, how secrets are created, and how you verified cache hits. Keep a separate protected backup of your actual Vault and its password.

## 27. Candidate Completion Checklist

- [ ] I can explain why there is one control node and three managed hosts.
- [ ] I created the inventory and verified SSH/Python connectivity.
- [ ] I created shared variables and encrypted my own service credentials with Vault.
- [ ] I wrote all 13 database tasks, its template and handler.
- [ ] I wrote all six cache tasks, its template and handler.
- [ ] I wrote all 16 webserver tasks, its three templates and two handlers.
- [ ] I created one `site.yml` that calls the three roles in dependency order.
- [ ] I deployed through Ansible Navigator and checked all three recap entries.
- [ ] I verified liveness, dependency readiness and a real weather lookup.
- [ ] I demonstrated a cache hit with unchanged fetch/expiry timestamps.
- [ ] I inspected successful lookup records in PostgreSQL.
- [ ] I reran the playbook and observed zero unnecessary changes.
- [ ] I can explain `register`, `when`, `notify`, `flush_handlers`, `become_user` and `no_log` using tasks I wrote.
- [ ] I reviewed what will be shared on GitHub and excluded real secrets.

## Reference Material

- [Reference AWS deployment guide supplied for instructional style](https://github.com/networknuts/aws-project-image-gen/blob/main/openai-image-aws-poc/AWS_GUI_DEPLOYMENT_GUIDE.md)
- [Lab VM setup](LAB-SETUP.md)
- [Operations and troubleshooting](OPERATIONS.md)
- [Reference deployment verification](VERIFICATION.md)
- [Project README](../README.md)
