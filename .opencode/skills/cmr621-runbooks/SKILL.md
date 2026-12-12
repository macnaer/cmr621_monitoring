---
name: cmr621-runbooks
description: Create and update the HTML alert runbooks in docs/runbooks. Use when an alert needs an operator runbook, when a deployed check or threshold changes and its runbook no longer matches, or when the shared T2 theme and the runbook template change.
---

# Alert runbooks

An alert runbook is the operator procedure for one alert of one host. It is a
static HTML page in `docs/runbooks/`, it shares the `t2.css` theme, and an
operator opens it while working on the alert. It is not a copy of
`docs/checks.md`: it starts from the actual plugin output and ends with the
verification and the escalation path.

## Workflow

1. Collect the facts before writing anything:
   - the alert output verbatim and the state with its duration;
   - the host, the address and the host groups from
     `bootstrap/inventory/devices.yml`;
   - the command and the thresholds from `bootstrap/nagios/commands.cfg`,
     `bootstrap/templates/devices.cfg.j2` and the inventory thresholds;
   - the schedule and the attempts from the rendered service object;
   - the matching entry in `docs/checks.md`.
2. Read `references/template.md` for the page skeleton, the class names and
   the section order. Copy `sw3.academy-memory-usage.html` as the reference
   instead of designing a new layout.
3. Write `docs/runbooks/<host>-<check-slug>.html`, for example
   `sw3.academy-memory-usage.html`. The content is English, the file links
   `t2.css` and never inlines it.
4. Add the page to the index in `docs/runbooks/README.md`.
5. Validate with the script below and render the page before committing.
6. Ask for the approval of the responsible engineer before opening a pull
   request. A runbook follows the same review rules as the configuration.

## What every runbook contains

- The alert facts: host, address, service, state, duration, thresholds, the
  check command and the contact.
- The plugin output verbatim, followed by the interpretation per value. Say
  which value raises the state and which values are normal.
- What the check measures and where it is defined, so the operator can tell a
  device problem from a check problem.
- Triage that runs from the documented place: the monitoring VM, the OMD
  container or the device CLI.
- Remediation with the difference between a mitigation and a fix.
- Escalation, verification and closure.
- The hard safety limits: no reload, no counter clear, no threshold change on
  a live system without approval.

## Validation

Run the static check from the repository root:

```sh
python .opencode/skills/cmr621-runbooks/scripts/validate_runbook.py \
  docs/runbooks/sw3.academy-memory-usage.html
```

It verifies that the HTML is well formed, links the shared stylesheet, keeps
the required landmarks and carries no inline script or style. Then render it
in a browser at desktop width and at a narrow viewport; the page has to stay
readable and must not scroll horizontally.

## Rules

- Never invent an address, an OID, a command, a threshold or a timer. Every
  technical fact comes from the inventory, the Naemon objects or the vendor
  documentation.
- Never write a secret into a runbook. The SNMP community is read
  interactively into a shell variable, never printed and never committed.
- Do not present a mitigation as a fix. A reload clears the memory pools but
  does not repair a leak; a threshold change hides a symptom until it returns.
- Do not describe an action that the repository does not allow. The
  configuration is changed in Git and deployed by the pipeline, not edited on
  the VM.
- Keep the page self contained: no external fonts, scripts or images, so it
  opens offline and prints readably.
- When a check or a threshold changes, update its runbook in the same pull
  request. A runbook that contradicts the deployed object is worse than none.
