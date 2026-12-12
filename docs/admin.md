# Administration and Shared Deployment

This page is for the account that maintains the shared install on 22124.
Ordinary users only need `pex88 restart` and `pex88 url`.

## 1. Install layout

```text
/data/tools/pex88/
├── current -> v0.9.9
├── v0.8.9/            previous version, kept for rollback
├── v0.9.9/            installed version
└── pex88_kb/           shared problem library
```

Version directories are `root:root`, read-only for users. The shared problem
library has a writable inbox for authorized accounts.

## 2. ACL

Deployment reads named `admins` and nonempty `accounts` grants, applies read access to the new release and site files, and checks the version and launcher as each account. Of the shared KB directories, only `inbox/` receives write grants. Review old releases and existing ACLs separately when revoking access.

Web Restart and `pex88 restart` use the running service’s queue guard. Queued, running, cancelling and finalizing extraction jobs and active automatic plans block restart. For the first upgrade from a service without this capability, stop the old service after its jobs finish, then start the new version with `pex88 restart`.

## 3. Account setup

Each account runs once:

```bash
bash /data/tools/pex88/current/install.sh
source ~/.bashrc
pex88 restart
pex88 url
```

Ports are fixed: ai_dy `8901`, dy2025 `8902`. Tokens live in `~/.pex88/` with
mode `0600`. Do not write a site-wide or user `cdsinit`; the Virtuoso menu is
loaded manually from `skill/pex88_menu.il`.

## 4. Upgrade

```bash
# build the package elsewhere, copy to /tmp, then as root:
tar xzf pex88_v<ver>_<stamp>.tar.gz -C /tmp/pex88_root_<tag>
cp -a /tmp/pex88_root_<tag>/pex88_v<ver>_<stamp> /data/tools/pex88/v<ver>
chown -R root:root /data/tools/pex88/v<ver>
chmod -R u=rwX,g=rX,o= /data/tools/pex88/v<ver>
setfacl -R -m u:ai_dy:rX,u:dy2025:rX /data/tools/pex88/v<ver>
ln -sfn v<ver> /data/tools/pex88/current
su - ai_dy -c 'source ~/.bashrc; pex88 restart'
su - dy2025 -c 'source ~/.bashrc; pex88 restart'
```

The deploy script compares the bundled and shared `causes.json` and only
overwrites when the bundled version is higher, after a timestamped backup.

## 5. Rollback

```bash
ln -sfn v<old> /data/tools/pex88/current
cp -a /data/tools/pex88/pex88_kb/causes.json.bak.<stamp> \
      /data/tools/pex88/pex88_kb/causes.json
```

Restart both accounts. Tool version and problem library roll back
independently.

## 6. Problem-library upgrade

1. `pex88 triage --since 30 --out <writable-dir>`.
2. Read `log_paths.run` and `lvs_report`; do not trust the first line alone.
3. Decide: new cause, narrow an existing rule, or record only.
4. Edit the bundled `kb/causes.json`; a new cause is a minor bump.
5. Test with a real fragment or a synthetic string; confirm old samples are
   not stolen.
6. Show the diff to the owner before deploying.
7. Deploy with a backup; verify `pex88 help --list` and the `version`.
8. Move reviewed summaries from `inbox/` to `archive/`.

## 7. Health checks

```bash
curl -sI http://127.0.0.1:8901/ | grep Server
pex88 status
pgrep -af "pex88.py serve"
```

`~/.pex88/logs/web.log` is the service log; the task log is under each job.

## 8. Configuration and state backups

`pex88 backup` keeps the small files that cannot be regenerated. A snapshot is
a plain copy taken **before** the write, so it always holds the previous value:

| Key | File |
|---|---|
| `config.json` | `~/.pex88/config.json` |
| `token` | `~/.pex88/token` |
| `stats/stage_times.json` | `~/.pex88/stats/stage_times.json` |
| `kb/...` | the shared problem library |
| `site/...` | `site/access.yaml` |

Writes through `atomic_write_json()` are snapshotted automatically. Token
writes call the same helper directly. Identical content
is skipped, so a repeated save costs nothing.

```bash
pex88 backup status                      # objects, counts, size, latest stamp
pex88 backup list --key config.json      # every snapshot of one object
pex88 backup snapshot --all --reason manual
pex88 backup snapshot --site --reason policy-edit   # before editing access.yaml
pex88 backup restore --key config.json --stamp 20261210-031000-0001
pex88 backup prune --days 360
```

Storage defaults to `/data/pex88_backup/<user>/objects/<key>` and falls back to
`~/.pex88/backup` when that path is not writable (`PEX88_BACKUP_ROOT`
overrides). Retention is 360 days and at most 500 snapshots per key.

### Health

A backup that stops working must not fail silently, so the daily run writes a
heartbeat and every failure is recorded:

```bash
pex88 backup status     # exits 1 when the store is stale or erroring
pex88 status            # backup_ok / backup_reasons / backup_heartbeat fields
```

`health()` reports a problem when no baseline has run for 48 hours, when any
snapshot failed in the last 24 hours (`<store>/errors.log`, last 200 lines), or
when the store is not writable. `pex88 status` exits 0 either way and only
prints `warning: backup: ...` to stderr, so callers never mistake a stale
backup for a broken tool.

A restore keeps the version it overwrites (`before-restore`), so a restore of
the wrong stamp is itself reversible. Job metadata, task directories, OA views
and caches are out of scope: they are regenerable or too large to copy on
every write.

Administrators install daily jobs with `tools/install_backup_cron.sh` and weekly exports with `tools/install_offsite_export.sh`. The full heartbeat includes successfully covered keys even when copies are unchanged; `--site` does not refresh it. Restore accepts only registered regular objects, preserves the current version, then replaces it atomically. Offsite exports require passing per-account heartbeat, shared-root and archive membership checks; verify on the intended host.

## 9. Host and technology profiles

Profiles are data, not code:

```text
config/technologies/*.yaml    package defaults
config/hosts/*.yaml           package defaults (22124, 22122, generic)
site/technologies/*.yaml      site overrides (optional)
site/hosts/*.yaml             site overrides (optional)
```

Host selection: `PEX88_HOST` > `host` in `~/.pex88/config.json` > hostname match
> `generic`. Inspect and validate:

```bash
pex88 config paths
pex88 config show --tech t28
pex88 config check --deep
```

`--deep` checks required files, tool commands and `version_min`. A job records
`profile.digest` in its JSON so the resolved configuration can be reproduced.

## 10. Site paths

`site/site.yaml` holds the three absolute paths the code must not carry:

```yaml
work_root: /data/Work_%s/PEX88    # %s is the account name
kb_dir: /data/tools/pex88/pex88_kb
backup_root: /data/pex88_backup
```

A missing file or a missing key falls back to an account-relative default
(`~/PEX88/<account>`, `~/.pex88/kb`, `~/pex88_backup`), and
`PEX88_BACKUP_ROOT` still overrides `backup_root`. `tools/deploy.sh` writes the
file on first install, so the package and the public tree never contain a lab
path.

## 11. Access policy

`site/access.yaml` (or the packaged `config/access.yaml`) limits which
technologies an account can submit:

```yaml
default_policy: deny
admins: [ai_dy]
accounts:
  ai_dy:  [gf45, t28, t12, gf22]
  dy2025: [t28, t12]
```

The effective list is `accounts[account] ∩ host.enabled_technologies`; admins
see every technology. Denied technologies disappear from the web form and are
rejected by `/api/run` and the CLI with 403 or an error. Existing jobs stay
readable. Check with:

```bash
pex88 access --account dy2025
```

