# CI/CD

The `Jenkinsfile` in the repository root describes the pipeline. It runs on
the `remote-docker` agent, which is the monitoring VM, so the container is
rebuilt and restarted in place.

## Pipeline stages

1. Checkout the repository on the agent.
2. Verify the agent: Docker, Docker Compose, and the presence of the secret
   files.
3. Validate the Compose file and parse the Ansible playbook and inventory
   YAML.
4. Check that the built commit belongs to `main`.
5. Keep the currently running image as the rollback image.
6. Build the image.
7. Run an Ansible syntax check inside the built image.
8. Run the whole playbook in a scratch container against the demo site of the
   image. The container is thrown away, the production volume is not touched.
   A broken configuration fails the build here, before the production
   deployment.
9. Deploy with `docker compose -p cmr621_monitoring up -d --force-recreate`,
   wait until the OMD site reports the core as running, and verify it:
   container state, OMD status, validation of the runtime Naemon
   configuration, the list of hosts known to the core, the state of the core
   compared with the inventory, an HTTPS request to the Thruk endpoint, and
   the check that the running configuration really comes from the deployed
   revision.

The scratch container of stage 8 gets the two secret files mounted read-only,
because the playbook reads them. The values do not reach the workspace or
the log, the playbook tasks that touch them run with `no_log`.

## Pull request validation (GitHub Actions)

Every pull request and every push to `main` is validated by the GitHub Actions
workflow `.github/workflows/validate.yml`, before Jenkins deploys anything:

1. `docker compose config -q` validates the Compose file.
2. The YAML of the playbook and the inventory is parsed.
3. The Docker image is built.
4. `ansible-playbook --syntax-check` checks the playbook.
5. The playbook runs in a throwaway container against the demo site of the
   image, ending in `naemon -pv`. That is the real syntax check of the Naemon
   object configuration, including the asserts of the playbook.

The workflow uses placeholder secret files in `ci-secrets/` (fake values), so
no real credential is needed in CI and nothing secret is committed.

To make the check a merge gate for `main`, enable
`Settings → Branches → protect main → Require status checks to pass` and mark
`Validate configuration` as required. The workflow is independent of the
Jenkins pipeline: GitHub Actions validates, Jenkins deploys.

## Branch policy

Only commits that belong to `main` are deployed. The check uses the branch
name when the job runs as a multibranch pipeline and
`git merge-base --is-ancestor HEAD origin/main` otherwise, because the branch
condition does not apply to a plain Pipeline job. Other branches are
validated and built but never deployed.

## Verifying the applied configuration

The configuration has to reach the core in two steps, and both of them are
checked.

**The files.** Every deployment carries the Git revision into the container
through `CMR621_REVISION` in the Compose environment. The playbook reads it
and records it in the generated configuration:

```
# Generated from the Git inventory at revision 8f1c2d3e....
```

`bootstrap/scripts/verify_applied_config.sh` compares the generated file in
the container, it has to carry the revision of the build, and the copied
files in the container, they have to be byte identical to the ones in the
workspace.

**The precached object configuration.** Naemon is started by OMD with the
option `-u`, it reads the pre-processed object configuration from
`var/naemon/objects.precache` instead of the object files in
`etc/naemon/conf.d`. The playbook regenerates that file with `naemon -pv`
after it has written the configuration, and the command also verifies it, so
a broken configuration stops the container before the core starts. Without
this step the core keeps the configuration of the previous deployment.

**The running state.** The files in the site can be correct while the core
runs something else, so the pipeline reads the state of the core from the
Livestatus API and compares it with the repository.
`bootstrap/scripts/check_applied_state.py` checks that

- every device of the inventory is known by the core,
- its host groups match the inventory,
- the active checks are enabled exactly for the enabled devices,
- the contact of the inventory is assigned to the host,
- every host group of the configuration is loaded by the core.

A host group without a member is reported as a note, it is invisible in the
web interface until one of its devices is enabled.

`bootstrap/scripts/check_monitored_hosts.py` checks the same state from the
perspective of the enabled devices: every enabled device has to be known and
to have its active checks enabled. The devices that are known but not
monitored are reported separately and are not an error.

Both checks fail the build when the configuration was not applied, and the
rollback then restores the previous revision.

## Immediate checks after a deployment

After a restart the core spreads the first checks of new services over their
check interval, so a new service stays PENDING until its first scheduled
check. After
the verification the pipeline runs `bootstrap/scripts/schedule_checks.py`,
which sends `SCHEDULE_FORCED_HOST_CHECK` and
`SCHEDULE_FORCED_HOST_SVC_CHECKS` through Livestatus for every enabled device,
the same as Force Check in Thruk. Every service reports a real state within
seconds. The step is optional, a failure only prints a warning and never
fails or rolls back the deployment.

## Rollback

The configuration is not part of the Docker image. `docker/Dockerfile` only
adds `apache2-utils` to the upstream OMD image, so the image changes only
when the Dockerfile changes. The configuration is mounted from the workspace
into the container at `/root/ansible_dropin` and applied by the Ansible
playbook when the container starts.

Restoring the image alone therefore leaves the new configuration in place.
After every successful deployment the pipeline records the deployed revision
in `/home/master/cmr621_monitoring/.deployed-revision`. When the verification
fails, it restores the rollback image, checks the recorded revision out into
the workspace, recreates the container and waits for the site. The
configuration of the previous revision is live again, and the workspace is
then restored to the new revision. The rollback passes the recorded revision
into the container as well, so a configuration that carries the stamp shows
the revision that is really running.

If the recorded revision is not in the workspace, for example after the agent
was reinstalled, the pipeline cannot restore the configuration and prints
the manual recovery command, see [runbook.md](runbook.md).

The waiting for the site lives in
`bootstrap/scripts/wait_for_site.sh`. It is used by the deployment and by the
rollback, because a running core also means that the startup playbook
finished.

## Jenkins job configuration

- Job type: Pipeline, script from SCM.
- SCM: Git, `https://github.com/macnaer/cmr621_monitoring`, branch `main`.
- Trigger: poll the repository on a schedule, for example `*/5 * * * *`. The
  repository is public, so no credentials are needed.
- The job must be restricted to the `remote-docker` node. The agent user
  needs membership in the `docker` group and a Docker Compose v2 installation.
- The compose project name is pinned in `compose.yaml`
  (`name: cmr621_monitoring`) so the `omd-sites` volume keeps its name
  regardless of the working directory.

## Jenkins workspace

The agent clones the repository into the workspace that Jenkins manages for
the job, under the agent remote root (`/home/master/nagios/workspace`). That
root must exist and be writable by the agent user, otherwise Jenkins cannot
create the job workspace and the checkout fails with
`Failed to exec spawn helper`:

```sh
sudo mkdir -p /home/master/nagios/workspace
sudo chown -R master:master /home/master/nagios
```

Do not use the deployment directory that holds the secret files as the
workspace. The Git plugin removes untracked files before checkout, which
would delete the secrets. The secrets stay in
`/home/master/cmr621_monitoring/secrets` and are read from there through
`SECRETS_DIR`.

## Secrets during a pipeline run

Secret values stay on the server and are never copied into the workspace or
printed. `compose.yaml` reads them from `${SECRETS_DIR:-./secrets}`, and the
pipeline sets `SECRETS_DIR=/home/master/cmr621_monitoring/secrets` on the
agent. The pipeline checks that the two secret files exist and only warns
when `secrets/.env` is absent, because a missing `.env` disables the
monitoring alerts but does not stop the deployment. The deploy stage writes
`secrets/.env` from the `TELEGRAM_TOKEN_CMR621` and `CHAT_ID_CMR621`
credentials on every deployment, so the file needs no manual maintenance.

Keep the secret files readable by the deployment administrator only:

```sh
chmod 600 /home/master/cmr621_monitoring/secrets/omd_admin_password
chmod 600 /home/master/cmr621_monitoring/secrets/snmp_community
chmod 600 /home/master/cmr621_monitoring/secrets/.env
```

## Telegram build notifications

The pipeline reports its own build results to Telegram. The `post` block
sends a message after every build, for successful, failed and aborted runs
alike. The message contains the job name, the build number, the branch, the
short commit hash, the build result and whether the build was deployed to the
monitoring VM.

The bot token and the chat id come from the Jenkins credential store as two
Secret text credentials:

| Credential ID | Content |
| --- | --- |
| `TELEGRAM_TOKEN_CMR621` | the Telegram bot token |
| `CHAT_ID_CMR621` | the chat id that receives the messages |

The pipeline binds them to the variables `TELEGRAM_TOKEN_CMR621` and
`TELEGRAM_CHAT_ID_CMR621`.

`secrets/.env` keeps the same two values as a local copy for the deployment
administrator, under the keys `TELEGRAM_TOKEN_CMR621` and
`TELEGRAM_CHAT_ID_CMR621`. The pipeline never reads that file, so create or
update both Jenkins credentials whenever the values change.

The notification never influences the build result. A missing credential, a
wrong token or an unreachable Telegram API only adds a
`Telegram notification failed` warning to the build log.

The token is not passed as a command line argument. The request URL is
written to a temporary file with mode 0600 and handed to curl through
`--config`; the file is removed when the step ends, also when the request
fails.

The `Verify agent` stage checks that curl is available on the agent host,
because the notification runs on the host and not inside the monitoring
container. A missing curl only produces a warning there and never blocks the
build.

## Recovery after a failed or foreign deployment

Only this pipeline deploys to the monitoring VM, and only from `main`. A job
that recreates the `monitoring` container from another branch bypasses the
validation and the rollback of this pipeline.

When the configuration in the container is broken, the playbook stops the
container before the core starts. Thruk on port 8443 then answers with
`ERR_CONNECTION_REFUSED`: the VM is reachable, but nothing listens on the
port.

To restore the service, deploy `main` again:

- run the pipeline with **Build Now**, or
- merge any commit into `main`, the pipeline starts at the next SCM poll.

The pipeline recreates the container from `main`, verifies the applied
configuration and schedules all checks. When it fails, its console output
shows the reason in the stage `Deploy and verify`.

When Jenkins itself is unavailable, inspect the container on the VM:

    cd /home/master/cmr621_monitoring
    docker compose -p cmr621_monitoring ps -a
    docker compose -p cmr621_monitoring logs --tail=100 monitoring
    cat .deployed-revision

A broken object definition shows up in the log as an error of the Naemon
configuration check, for example an unexpected start of an object
definition.
