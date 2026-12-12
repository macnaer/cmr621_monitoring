---
description: Verify the deployed CMR621 monitoring state
---

Load the `cmr621-deploy` skill.

Verify the deployed state of the CMR621 monitoring stack. Revision or extra
context: $ARGUMENTS

Follow `docs/ci-cd.md` under "Verifying the applied configuration" and
`docs/runbook.md` under "Verify the deployed state". Run read-only commands
only. Report every command with its output, and state exactly what could not
be checked and why. Never claim a deployment or a check passed unless it
actually ran.
