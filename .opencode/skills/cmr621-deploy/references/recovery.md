# Deployment recovery

The failure modes of a deployment, what each one means and how to recover.
The causes are explained in `../../../docs/troubleshooting.md`, this file
carries the procedures.

## The site does not come up after a deployment

The container is alive but the core does not run. The startup playbook ran,
`omd start` performed its configuration check and refused to start the core.
The exact message is in the container log:

```sh
sudo docker logs cmr621-monitoring --tail 150
```

Recovery:

1. Find the failing object in the log, it is a configuration error.
2. Remove or fix the file that carries it. The files of this project in the
   site are `cmr621-hostgroups.cfg`, `cmr621-commands.cfg`,
   `cmr621-contacts.cfg` and `cmr621-devices.cfg` under
   `/omd/sites/demo/etc/naemon/conf.d/`.
3. Recreate the container so the playbook installs the corrected
   configuration and regenerates the precache:

   ```sh
   sudo docker compose -p cmr621_monitoring up -d --force-recreate
   sh bootstrap/scripts/wait_for_site.sh cmr621_monitoring
   ```

## The container exits repeatedly after a deployment

The startup playbook itself failed, `start.sh` exits and the container
restarts. The playbook output with the failing task is in the container log.
A playbook failure is a repository problem, fix it in Git and let the
pipeline deploy again. The production site is down while this lasts, so the
fastest interim recovery is the rollback below.

## Rollback to the last good revision

```sh
cd /home/master/nagios/workspace/CMR621_minitoring
git checkout <known-good-revision> -- bootstrap
docker compose -p cmr621_monitoring up -d --force-recreate
sh bootstrap/scripts/wait_for_site.sh cmr621_monitoring
git checkout origin/main -- bootstrap
```

The revision of the last successful deployment is recorded in
`/home/master/cmr621_monitoring/.deployed-revision`.

The rollback only works because the playbook removes the `cmr621-*.cfg`
files of previous deployments before it installs the current ones. If the
known-good revision predates that cleanup step, remove the stale project
files from the site manually first:

```sh
sudo docker compose -p cmr621_monitoring exec -T monitoring \
  su - demo -c 'rm -f ~/etc/naemon/conf.d/cmr621-*.cfg'
```

## The rollback did not bring the site back

The persistent volume holds a file that the rolled back revision does not
know, and its configuration check fails on every start. Identify the file in
the container log, remove it from the site and recreate the container. The
manual removal above covers the project files; a file of the OMD site itself
is a different incident and needs its own analysis.

## After every recovery

Verify the running state against the inventory, the commands are in
`../../../docs/runbook.md` under "Verify the deployed state", and confirm
that the revision stamp in the site matches the revision that is supposed to
run:

```sh
sudo docker compose -p cmr621_monitoring exec -T monitoring \
  head -1 /omd/sites/demo/etc/naemon/conf.d/cmr621-devices.cfg
```
