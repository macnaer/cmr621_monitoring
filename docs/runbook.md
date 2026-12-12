# Runbook

The operational procedures of the CMR621 monitoring stack. The deployment
itself is described in [ci-cd.md](ci-cd.md), the failures and their causes
are in [troubleshooting.md](troubleshooting.md).

## Alert runbooks

The operator runbook for an individual alert lives in `runbooks/`, one HTML
page per alert and host, for example
[runbooks/sw3.academy-memory-usage.html](runbooks/sw3.academy-memory-usage.html)
for the Memory usage warning of the switch. The pages share the `t2.css`
theme, open offline and print readably. Add or update one with the
`cmr621-runbooks` skill; the index and the conventions are in
[runbooks/README.md](runbooks/README.md).

## Deploy

The normal path is the Jenkins pipeline: a merge to `main` is deployed by the
next build. The pipeline validates the deployment in a scratch container
before it touches the production volume, see [ci-cd.md](ci-cd.md).

The manual path, when the pipeline is not available:

1. Make approved changes in Git; do not edit the live Naemon configuration
   independently on the VM.
2. On the VM, pull the approved commit.
3. Validate the Naemon configuration before restarting the core:

   ```sh
   docker compose exec monitoring su - demo -c 'cd ~ && naemon -v tmp/naemon/naemon.cfg'
   ```

   The runtime configuration lives in `tmp/naemon/naemon.cfg` and uses paths
   relative to the site home, so the command has to run from that directory.
   The raw file in `etc/naemon/naemon.cfg` only holds the site overrides and
   cannot be validated on its own.
4. Restart the core after a successful validation:

   ```sh
   docker compose exec monitoring su - demo -c 'omd restart naemon'
   ```

5. Review the Thruk UI and the container logs.

Keep a known-good Git commit available for rollback.

## Verify the deployed state

The revision of the running configuration:

```sh
docker compose -p cmr621_monitoring exec -T monitoring \
  head -1 /omd/sites/demo/etc/naemon/conf.d/cmr621-devices.cfg
```

The recorded revision of the last successful deployment, on the VM:

```sh
cat /home/master/cmr621_monitoring/.deployed-revision
```

The state of the core compared with the inventory:

```sh
docker compose -p cmr621_monitoring exec -T monitoring \
  su - demo -c 'cd ~ && naemon -v tmp/naemon/naemon.cfg'

docker compose -p cmr621_monitoring exec -T monitoring python3 \
  /root/ansible_dropin/scripts/check_monitored_hosts.py \
  /omd/sites/demo/tmp/run/live /root/ansible_dropin/inventory/devices.yml

docker compose -p cmr621_monitoring exec -T monitoring python3 \
  /root/ansible_dropin/scripts/check_applied_state.py \
  /omd/sites/demo/tmp/run/live /root/ansible_dropin/inventory/devices.yml \
  /omd/sites/demo/etc/naemon/conf.d/cmr621-hostgroups.cfg
```

## Rollback

The configuration is not part of the Docker image, so restoring an image tag
alone does not restore a configuration. The rollback restores the Git revision:

```sh
cd /home/master/nagios/workspace/CMR621_minitoring
git checkout <known-good-revision> -- bootstrap
docker compose -p cmr621_monitoring up -d --force-recreate
sh bootstrap/scripts/wait_for_site.sh cmr621_monitoring
git checkout origin/main -- bootstrap
```

The playbook removes the `cmr621-*.cfg` files of previous deployments before
it installs the current ones, so a rollback no longer stumbles over a file
that a newer revision removed.

## Rotate the Thruk password

The password lives in `secrets/omd_admin_password` on the VM and is applied
to the site on every container start:

```sh
NEW=$(openssl rand -base64 24 | tr -dc 'A-Za-z0-9' | head -c 24)
printf '%s' "$NEW" | sudo tee /home/master/cmr621_monitoring/secrets/omd_admin_password >/dev/null
sudo chmod 600 /home/master/cmr621_monitoring/secrets/omd_admin_password
echo "$NEW"
sudo docker compose -p cmr621_monitoring up -d --force-recreate
```

Verify the current password without printing it:

```sh
sudo docker compose -p cmr621_monitoring exec -T monitoring \
  su - demo -c 'htpasswd -vb /omd/sites/demo/etc/htpasswd omdadmin "$(cat /run/secrets/omd_admin_password)"'
```

## Recover access after a lockout

Thruk locks an account after ten failed logins and keeps the lock until the
stored state is removed, so a correct password is rejected in the meantime:

```sh
sudo docker compose -p cmr621_monitoring exec -T monitoring \
  su - demo -c 'rm -f /omd/sites/demo/var/thruk/users/omdadmin'
```

After that, log in with the user name and the current password.

## Rotate the SNMP community

1. Configure the new read-only community on the devices. The accepted
   character set is letters, digits, periods, underscores and hyphens, so
   that the value cannot break the shell of a check command.
2. Write it to the file on the VM, one line, without quotes or a prefix:

   ```sh
   sudo tee /home/master/cmr621_monitoring/secrets/snmp_community >/dev/null
   sudo chmod 600 /home/master/cmr621_monitoring/secrets/snmp_community
   ```

3. Recreate the container, the playbook stores the community in the runtime
   resource file on every start:

   ```sh
   sudo docker compose -p cmr621_monitoring up -d --force-recreate
   ```

SNMPv2c sends the community unencrypted on the network. Restrict UDP/161 on
the devices to the monitoring server, and use a high-entropy value.

## Rotate the Telegram bot token and chat id

The monitoring alerts and the Jenkins build notifications share the same
Telegram bot and chat. The token and the chat id live in the Jenkins Secret
text credentials `TELEGRAM_TOKEN_CMR621` and `CHAT_ID_CMR621`. During a
deployment the pipeline writes them to `secrets/.env` on the VM, which the
monitoring container reads from the read-only mount of the secrets directory.
A missing or stale credential only disables the alerts, it never blocks the
deployment.

To rotate, update the bot with BotFather and change the two Jenkins Secret
text credentials. Deploy `main` again; the pipeline regenerates `secrets/.env`
from the new credentials on the next build. A manual `secrets/.env` is
otherwise only a local convenience copy and is overwritten on every
deployment.

## The persistent volume

The site lives in the named Docker volume `omd-sites`. Everything under
`/omd/sites/demo` survives a container recreation: the configuration, the
runtime state and the files that earlier deployments wrote. Two consequences:

- A configuration change needs a container recreation, not just a restart of
  the image, so that the startup playbook runs and applies the mounted
  configuration.
- A file that a revision removed is only removed by the cleanup step of the
  playbook. Never leave a stale file in `etc/naemon/conf.d`, it breaks the
  configuration check of every later start.
