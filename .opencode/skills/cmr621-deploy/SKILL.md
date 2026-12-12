---
name: cmr621-deploy
description: Deploy, roll back and recover the CMR621 monitoring stack. Use when a deployment is prepared or fails, when a rollback is needed, when the OMD site does not come up, or when the user asks about the Jenkins pipeline deploying to the monitoring VM.
---

## Workflow

1. Read `references/recovery.md` for the failure modes and the recovery
   procedures before touching the production container.
2. Never deploy without validation. The Jenkins pipeline validates the whole
   playbook in a scratch container before the production deployment; a manual
   deployment has to run `naemon -v` from the site directory first.
3. The configuration is not part of the Docker image. It is mounted from the
   workspace into the container and applied by the Ansible playbook when the
   container starts. Restoring an image tag alone does not restore a
   configuration.
4. After any deployment, verify the running state, not only the files. The
   commands are in `../../../docs/runbook.md` under "Verify the deployed
   state".

## Rules

- Only the `main` branch deploys. Other branches are validated but never
  deployed.
- Keep a known-good Git revision available for rollback. The pipeline records
   the deployed revision in `/home/master/cmr621_monitoring/.deployed-revision`.
- The site lives in the persistent volume `omd-sites`. A stale file in
  `etc/naemon/conf.d` breaks every later start, the playbook removes the
  `cmr621-*.cfg` files of previous deployments before it installs the current
  ones. Never leave a file behind that the deployed revision does not define.
- Report exactly which checks ran. Do not claim a deployment or a validation
  passed unless it actually ran.
- The deploy stage writes `secrets/.env` from the `TELEGRAM_TOKEN_CMR621` and
  `CHAT_ID_CMR621` Jenkins credentials before Compose starts the container. A
  missing or broken credential only warns and leaves the monitoring alerts
  disabled, it never blocks the deployment.

## Where the details live

- The pipeline stages and the verification:
  `../../../docs/ci-cd.md`
- The operational procedures, rotation and rollback:
  `../../../docs/runbook.md`
- The failure modes with their causes: `../../../docs/troubleshooting.md`
