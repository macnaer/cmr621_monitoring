---
description: Create or update a CMR621 alert runbook
---

Load the `cmr621-runbooks` skill and follow it.

Create or update the operator runbook for this alert:

$ARGUMENTS

First restate the alert facts (host, address, service, state, duration and the
plugin output verbatim) and list every fact that is missing. Read
`bootstrap/inventory/devices.yml`, `bootstrap/nagios/commands.cfg`,
`bootstrap/templates/devices.cfg.j2` and `docs/checks.md` before writing.
Never invent an address, an OID, a command or a threshold.

Write the page as `docs/runbooks/<host>-<check-slug>.html`, link the shared
`t2.css`, update the index in `docs/runbooks/README.md`, then validate:

```sh
python .opencode/skills/cmr621-runbooks/scripts/validate_runbook.py \
  docs/runbooks/<host>-<check-slug>.html
```

Report the validation output and the diff. Do not commit or open a pull
request without explicit approval.
