# Failure Triage and the Shared Problem Library

PEX88 writes a small summary when a job fails. The shared library groups those
summaries into known causes, so the next user does not start from the raw log.

## 1. For users

```bash
pex88 triage --since 30      # group the last 30 days
pex88 help --list            # list all known causes
pex88 help calibre_rule_compile
```

`triage` writes a Markdown and JSON report. `help <cause_id>` prints the cause,
the likely fix and the stage. The Web **View details** window shows the same
cause and a short log excerpt.

## 2. What is stored

```text
/opt/pex88/pex88_kb/
├── causes.json      rules, versioned
├── inbox/           one summary per failed job
├── pending/         triage reports
└── archive/         reviewed summaries
```

A summary contains the job id, cell, corner, stage, error line and log paths.
It does not contain design data or netlists.

## 3. Rules

`causes.json` uses three-part versions. The current shared version is 3.1.0
(20 causes); the new `calibre_rule_compile` covers Calibre rule compilation
and missing INCLUDE files.

Each cause has `id`, `title`, `stage`, `any`/`all`/`none` patterns, `cause`,
`fix`, `tags` and `added`. The matcher prefers the cause with the most matched
patterns.

## 4. Privacy and opt-out

Summaries are written by the account that ran the job. A user can disable
reporting in `~/.pex88/config.json`:

```json
{"kb_report": false}
```

The inbox is sticky (`1770`): a user can delete only their own summaries.
`kb_dir` can point the library at another shared root.

## 5. Reporting a new failure

If the diagnosis says `unknown`:

1. Keep the task directory; do not delete the log.
2. Run `pex88 triage --since 7` and find the signature.
3. Send the maintainer the job id, the first ERROR line and the stage.
4. The maintainer follows [Administration → problem-library upgrade](admin.md#problem-library-upgrade).

Historical summaries keep their original classification; a new rule does not
rewrite them.
