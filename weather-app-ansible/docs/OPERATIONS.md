# Operations and troubleshooting

Run Ansible commands from `/home/student/ansible-weather` on the control node after `source ~/.venvs/ansible/bin/activate`.

## Health and logs

| Check | Meaning |
| --- | --- |
| `/healthz/live` → 200 | Nginx can reach the running app |
| `/healthz/ready` → 200 | Cache and PostgreSQL respond and an API key is configured |
| `/healthz/ready` → 503 | One dependency is unavailable, or no key is configured |
| Search → 400 | Invalid country or postal-code format |
| Search → 404 | OpenWeather cannot resolve that country/postal-code pair |
| Search → 429 | Nginx request limit reached |
| Search → 503 | Provider/configuration/cache failure or a refresh still in progress |

Readiness does not make a paid weather request: `api_key_configured` checks presence, not validity or subscription entitlement. Perform an actual search to validate the provider credential. New OpenWeather keys may require provider-side activation, and some postal codes/countries are not covered by its geocoder.

Location labels are returned by OpenWeather's postal geocoder and can name an administrative area rather than the city you expect. For example, the verified `IN / 560001` lookup returned “Devanahalli taluk”. The app preserves the provider's result instead of silently relabeling or substituting coordinates.

On the corresponding managed host:

```bash
sudo systemctl status weather nginx     # web
sudo journalctl -u weather -n 50 --no-pager
sudo tail -n 50 /var/log/nginx/error.log
sudo systemctl status postgresql       # database
sudo journalctl -u postgresql -n 50 --no-pager
sudo systemctl status valkey           # cache
sudo journalctl -u valkey -n 50 --no-pager
sudo firewall-cmd --list-all
getenforce
```

API keys are not included in application error messages. Provider request URLs are not logged because their query strings contain the key. Nginx's access log excludes query strings; it does retain client addresses for normal operational use. Successful lookup records contain country, postal code, source and time, not customer identities.

## Inspect database activity

On the database host:

```bash
sudo -u postgres psql -d weather -c \
  "SELECT country, postal_code, source, requested_at FROM lookup_events ORDER BY id DESC LIMIT 10;"
sudo -u postgres psql -d weather -c \
  "SELECT country, postal_code, fetched_at FROM weather_snapshots;"
```

These are operational records, not a complete historical-weather archive. A snapshot is replaced by the next successful provider fetch for that same location. PostgreSQL stores no API key.

## Inspect cache TTL without putting a password in your shell history

On the web host, this reads its protected configuration and prints only the TTL:

```bash
sudo /opt/weather/venv/bin/python - <<'PY'
import json, redis
config = json.load(open('/etc/weather/config.json'))
cache = redis.Redis(**config['cache'])
print(cache.ttl('weather:v1:IN:560001'))
PY
```

A newly fetched response is close to `21600`. A repeat lookup decreases this value rather than resetting it. `-2` means there is no entry. Do not run `FLUSHALL` on a shared cache. To demonstrate expiry without changing live entries, run the automated tests.

## Reconfigure and update

Edit ordinary variables or application source, then run:

```bash
ansible-navigator run site.yml -m stdout
```

Use `--limit webserver` for an application-only update. A fresh environment must run all three plays first. A clean second run should show `changed=0` on all hosts. `--check` is useful after an initial deployment, but it is not a replacement for deploying or testing runtime behavior; fresh database/user tasks require initialized services.

For database/cache password rotation, edit the Vault and run the **whole** playbook in a maintenance window. The dependency roles update first, then the web app restarts with matching credentials, so there can be a brief outage. The API-key helper changes only the OpenWeather key.

## Backup and restore

On the database host:

```bash
sudo -u postgres pg_dump -Fc weather > weather-backup.dump
```

The shell writes this backup as your current user. Keep it private and copy it to your backup location. Restore with `pg_restore` into a prepared database during a maintenance window; do not overwrite a live database casually.

Valkey persists its cache under `/var/lib/valkey`. Cache loss is recoverable through new provider calls; it is not the system of record. For a consistent cache backup, stop the cache service or use a supported Valkey backup workflow. A missing cache may increase provider usage after restart.

Keep a separate, access-controlled backup of the encrypted Vault and the Vault password. If either is lost, rotate the application credentials. A copy of both in the same unprotected location defeats Vault's purpose.

## Data retention and capacity

The teaching deployment retains successful lookup events until an administrator removes them. For a long-running instance, choose and document an appropriate retention policy. Example maintenance SQL, after confirming your policy and taking a backup:

```sql
DELETE FROM lookup_events WHERE requested_at < now() - interval '30 days';
```

Cache capacity is 256 MiB with `noeviction`: successful unexpired entries remain available until TTL expiry. Memory exhaustion fails new cache writes. Monitor memory and increase the cache budget/RAM for larger workloads. Ordinary cache reads still work when memory is full. The VM's main filesystem and PostgreSQL event table also need capacity monitoring.

## Common issues

- **SSH unreachable:** verify VM power, `labsvc` bridge, fixed IP, firewall, and the control key. The default private addresses are not directly routable from the laptop; use Proxmox as the SSH jump host.
- **DNF cannot reach repos:** check the existing `10.77.250.2` mirror and `networknuts.repo`, or configure your own subscribed RHEL repositories.
- **Pip cannot download:** check DNS/default route and `weather-lab-egress.service` on Proxmox. VM egress uses NAT through `192.168.159.6`.
- **Nginx 502:** inspect `weather.service`, then check `/etc/weather/config.json` permissions and Gunicorn on `127.0.0.1:8000`. Do not paste that file into logs or chat.
- **SELinux denial:** check `sudo ausearch -m AVC -ts recent`; the role enables `httpd_can_network_connect`. Keep SELinux enforcing.
- **Cache auth or DB auth error after editing Vault:** rerun all roles, not only the web role.
- **Country/postcode not found:** check both fields. The app deliberately does not substitute city search or invented weather.
- **Many tunnel users hit rate limits:** through a single SSH tunnel, requests share the tunnel source address. The lab limit is 10 searches/minute with burst 10. Adjust the Nginx template for your deployment's ingress model.

## Security scope

This is a private educational lab, not a public multi-tenant service. The default public-facing application protocol is HTTP inside an SSH tunnel. PostgreSQL and Valkey traffic is authenticated but not encrypted on the private bridge. For an untrusted network or Internet deployment, add TLS for ingress and service connections, restricted administrative accounts, monitored backups, resource limits, and provider quota monitoring appropriate to that environment.
