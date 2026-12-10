# Local HTTP API

The Web service exposes a JSON API on `127.0.0.1:<port>`. It is intended for
local automation, not for remote clients. Every request needs the per-user
token, either as `?token=...` or as the cookie set by opening `pex88 url`.

## 1. Authentication

```bash
URL=$(pex88 url)
TOKEN=${URL##*token=}
curl -s "http://127.0.0.1:8901/api/config?token=$TOKEN"
```

Missing or stale tokens return `401` with
`PEX88: unauthorized. Open the URL printed by: pex88 url`.

## 2. GET endpoints

| Path | Returns |
|---|---|
| `/api/config` | Version, ports, paths, KB version, preferences |
| `/api/docs`, `/api/docs/<id>` | Documentation bundle and one page, `?lang=en/zh` |
| `/api/jobs` | Job list |
| `/api/jobs/<id>` | One job record |
| `/api/jobs/<id>/details` | Steps, setup, outputs, totals, failure diagnosis |
| `/api/jobs/<id>/log?offset=N` | Log text from a byte offset |
| `/api/parasitics/<id>` | Parasitic analysis (`?net=`, `?refresh=1`) |
| `/api/reduction/<id>/plans` | Cached and running plans |
| `/api/reduction/<id>/plans/<file>` | Metadata of one cached plan (no per-net records) |
| `/api/browse?path=...` | Directory listing for the file picker |
| `/api/infer-tech?lib=...&cdslib=...` | Technology inference |
| `/api/memory` | Web service RSS (MiB), pid, running and queued job counts |

## 3. POST endpoints

| Path | Body / purpose |
|---|---|
| `/api/run` | Submit a job; same fields as the Web form |
| `/api/prefs` | Save form preferences |
| `/api/lvs` | Save LVS virtual-connect settings |
| `/api/detect` | Detect pins/power nets from a CDL |
| `/api/extract` | Export GDS/CDL from a library |
| `/api/export-cdl` | Export a CDL from a library |
| `/api/reduction/<id>/plan` | Build a plan |
| `/api/reduction/<id>/plans/delete` | Delete a cached plan |
| `/api/reduction/<id>/check-view` | Check whether a target view exists |
| `/api/reduction/<id>/generate` | Generate the reduced view |
| `/api/reduction/batch/generate` | Generate views for several jobs |
| `/api/jobs/<id>/cancel` | Cancel a queued/running job |
| `/api/jobs/<id>/open-folder` | Open the task directory on the desktop |
| `/api/jobs/<id>/create-view` | Create a post-sim view |
| `/api/jobs/<id>/check-view` | Check a post-sim view name |
| `/api/restart` | Restart this account's web service (`pex88 restart`); returns the running/queued counts |

## 4. Example

```bash
curl -s -X POST "http://127.0.0.1:8901/api/run?token=$TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"technology":"t28","cell":"INV_X2",
       "gds":"/work/me/in/INV_X2.gds",
       "cdl":"/work/me/in/INV_X2.cdl",
       "power_nets":"VDD VSS","corner":"nominal",
       "temp":27,"threads":16,"format":"dspf","level":"gate"}'
```

The response is the job record with `id`. Poll `/api/jobs/<id>` or read
`/api/jobs/<id>/details`.

## 5. Notes

- The service binds loopback only. Do not expose the port to the network.
- Request bodies are limited to 8 MiB.
- Long operations return immediately and report progress through the job
  record; `details` is the stable polling endpoint.
- The API is versioned with PEX88; fields may be added, but existing keys keep
  their meaning.
