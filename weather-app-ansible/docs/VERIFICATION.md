# Deployment and QA evidence

Verified on **23 November 2026 (Asia/Kolkata)** against four actual RHEL 10.2 VMs on the authorized Proxmox host. No demo weather is enabled in the deployed application.

## Infrastructure and deployment

| Check | Result |
| --- | --- |
| Template available | VM 9010, `rhel10-template`; RHEL 10.2 ISO also present |
| Dedicated VMs | 120 control, 121 web, 122 database, 123 cache |
| Navigator | 25.9.0 on control node, native execution, Core 2.19.4 |
| Initial deployment | All three hosts successful, no unreachable or failed tasks |
| Second complete deployment | All three hosts `changed=0`, `failed=0`, `unreachable=0` |
| Database | PostgreSQL listening on localhost and 10.77.250.10:5432 |
| Cache | Valkey listening on localhost and 10.77.250.11:6379 |
| Firewall | Database/cache ports accept only 10.77.250.9/32 |
| SELinux | Enforcing; specific Nginx network-connect boolean managed |
| RPM signatures | Red Hat signing key imported; repository gpgcheck enabled |
| Liveness / readiness | Both HTTP 200; cache, database and configured-key checks true |

Actual second-run recap:

```text
weather-cache : ok=6  changed=0  unreachable=0  failed=0  skipped=0
weather-db    : ok=13 changed=0  unreachable=0  failed=0  skipped=1
weather-web   : ok=16 changed=0  unreachable=0  failed=0  skipped=0
```

The database schema task is skipped when the schema file and database are unchanged. After the visual refinements, the web-only run changed the source copy and restarted the application as expected.

## Live application checks

- `IN / 560001` returned real current-weather values and the provider's place label.
- An uncached `US / 10001` search returned `source=provider`, place New York, and `audit_saved=true`.
- A repeated, whitespace/case-normalized request returned `source=cache` with the same `fetched_at` and `expires_at`.
- The exact expiry window was `21600` seconds.
- PostgreSQL contained separate provider/cache lookup events and weather snapshots.
- Restarting Valkey preserved the cached New York result and its original expiry.
- Invalid postal input returned a readable validation message; the old result was hidden and the search button was re-enabled.

## Automated checks

**18 tests passed**, covering cache reuse, fixed TTL, expiry/refetch, country separation, leading zeroes, postal normalization, invalid inputs, six concurrent requests sharing one upstream fetch, non-caching of provider errors, cache outage behavior, database outage behavior, provider status handling, postal-geocode-to-coordinate requests, and HTTP/readiness contracts.

Ansible syntax and `ansible-lint --offline site.yml` passed with **zero lint failures**, at the production profile. Local lint used newer Core 2.22 and emitted upstream deprecation notices; the deployed toolchain is pinned to Core 2.19.4. Python and JavaScript syntax checks also passed.

Lint also passed on the actual RHEL control node with Core 2.19.4: zero failures and zero warnings. SHA-256 checks confirmed the deployed control-node application files and `site.yml` match the local project.

The source secret scan found no decoded API key or generated database/cache passwords in publishable files. The real Vault starts with `$ANSIBLE_VAULT;`. The Vault, password file, private key and real inventory are all ignored by Git.

## Browser QA

Used the **built-in in-app browser** against `http://127.0.0.1:8088`, an SSH tunnel to the actual Nginx web host. No external Playwright fallback was needed.

| Check | Result |
| --- | --- |
| Identity | Correct Weatherly title and URL |
| Meaningful initial page | Header, form, empty state and attribution rendered |
| Core flow | India + 560001 → real result; repeated lookup → saved-weather status |
| Country change | United States + 10001 → New York result |
| Invalid input | Clear inline message, no stale result, usable retry button |
| Console | No captured errors or warnings |
| Desktop | Native concept viewport, 1536 × 1024 |
| Mobile | 390 × 844 viewport; document scroll width exactly 390px |
| Mobile details | Stacked controls; two-column metrics; all footer/freshness content visible by scrolling |
| Accessibility basics | Explicit labels, live status, semantic headings, visible focus styles, reduced-motion CSS |

This was a visual and functional check, not a comprehensive assistive-technology audit or load test. Other browser engines and every global postal-code format were not exhaustively tested. The six-hour interval was verified through TTL assertions and simulated expiry; the test did not wait six wall-clock hours.

## Design fidelity ledger

Compared `design-concept.png` and the latest desktop/mobile screenshots directly using `view_image`.

| Comparison point | Evidence and outcome |
| --- | --- |
| Copy/order | Brand, attribution, headline, subtitle, field labels, action, metric labels and footer preserved |
| Layout | Same open header, horizontal desktop form, single wide weather panel and footer; mobile stacks cleanly |
| Palette | Off-white background, forest-green text/action and pale-sage result surface preserved |
| Typography | Large headline/temperature hierarchy and deliberate control/metric sizes preserved; native system-font rendering is an intentional portability difference |
| Spacing | Tightened initial top/panel spacing so the desktop footer fits; no overlap or horizontal mobile overflow |
| Icon | Repaired the sun/cloud overlap after the first screenshot; final vector silhouette follows the concept |
| Result content | Live provider values and place names intentionally replace sample values |
| Freshness | Dynamic “Fetched … / Refreshes in …” wording intentionally replaces static sample copy |

The implementation was faithfully verified against the design's composition and visual system. No material layout or interaction mismatches remained. The only copy deviations are the documented live-data, freshness and necessary empty/loading/error states; no unrelated navigation, forecast or dashboard sections were added.

## Screenshots

Desktop:

![Live desktop result](weather-desktop.jpg)

Mobile (full page captured at a 390 × 844 viewport):

![Live mobile result](weather-mobile.jpg)
