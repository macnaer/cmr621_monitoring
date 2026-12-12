# Troubleshooting

The failure modes this deployment has already produced, with their causes and
their diagnostics. Every entry here was confirmed against the source of
naemon-livestatus or against a real build log.

## The core runs an old configuration

**Symptom.** The files in the site are correct, the validation of the
configuration passes, but the core exposes the objects of the previous
deployment, for example only the old host groups.

**Cause.** OMD starts Naemon with the option `-u`, so the core reads the
pre-processed object configuration from `var/naemon/objects.precache` and
not the object files in `etc/naemon/conf.d`. Writing new object files does
not change the precache.

**Fix.** The startup playbook regenerates the precache with `naemon -pv`
after it has written the configuration. The command also verifies the
configuration, so a broken configuration stops the container before the core
starts. The regeneration is conditional on `precached_object_file` being set
in the site configuration.

**Diagnostic.**

```sh
sudo docker compose -p cmr621_monitoring exec -T monitoring sh -c \
  'ps -eo cmd | grep [n]aemon; grep -E "precached_object_file|cfg_dir" /omd/sites/demo/tmp/naemon/naemon.cfg'
```

A running core with `-u` in its command line confirms the precache is in
use.

## A contact without notification commands breaks the configuration

**Symptom.** The configuration check fails with
`Contact 'omdadmin' has no service notification commands defined` and
`Contact 'omdadmin' has no host notification commands defined`, the site does
not start.

**Cause.** Naemon requires the notification commands and the notification
periods for every contact. The contact must reference a defined command, and
the command must resolve to an installed notification handler.

**Fix.** `bootstrap/nagios/contacts.cfg` points the contact at the Telegram
commands that `bootstrap/nagios/notifications.cfg` defines, and carries the
always-on period. Do not remove the commands or the period, the configuration
check fails without them.

## A contact without notification options never receives alerts

**Symptom.** The notification commands and periods exist and the contact has
notifications enabled, but no message ever reaches Telegram. The Naemon log
shows every alert as suppressed:

```
SERVICE CONTACT NOTIFICATION SUPPRESSED: omdadmin;<host>;<service>;Notifications disabled for current object state.
SERVICE NOTIFICATION SUPPRESSED: <host>;<service>;No notification sent, because no contacts were found for notification purposes.
```

**Cause.** The states and the cadence were set in the `cmr621-generic-*`
templates, but the contact `omdadmin` had no
`host_notification_options`/`service_notification_options` of its own. Naemon
filters each contact by those options, so a contact without them never matches
the current state and is dropped with "notifications disabled for current
object state" and "no contacts found".

**Fix.** Set the options on the contact itself, matching the templates:

```
host_notification_options d,u,r
service_notification_options w,u,c,r
```

`bootstrap/nagios/contacts.cfg` carries them now. Keep them in sync with the
`cmr621-generic-*` templates in `bootstrap/nagios/notifications.cfg`.

## Livestatus omits the column names when Columns: is used

**Symptom.** A script that sends `Columns: name ...` and reads the first row
of the answer as the column names fails, the first row is the first data row.

**Cause.** `parseColumnsLine` in naemon-livestatus sets
`_show_column_headers = false` as soon as a query carries a `Columns:`
header. Without `Columns:` the answer starts with the row of the column
names.

**Fix.** Send `ColumnHeaders: on` after the `Columns:` line. Both check
scripts of the repository, `check_monitored_hosts.py` and
`check_applied_state.py`, do that.

## A host group without a member is invisible

**Symptom.** A host group is defined in the configuration and passes the
validation, but the web interface does not show it.

**Cause.** The Livestatus module never returns a host group without a
member, the authorization function of the host groups table returns false
for an empty group. This is a rule of the module, not a configuration error.

**Fix.** Add a host object to the group. In this deployment every device
with an address becomes a host object, so a group fills up as soon as the
devices of the group are in the inventory. A group whose devices have no
address yet, `ip_cameras` today, stays hidden.

## The group authorization is strict

**Symptom.** A host group has members, but a logged in user does not see it.

**Cause.** `group_authorization` defaults to `strict`: a group is only shown
when the user is a contact of every host of the group. Livestatus compares
the authenticated user with the name of a contact, so the contact of the
site has to carry the same name as the Thruk user, `omdadmin` here. A host
without any contact is visible to everyone, which is why the system worked
before the contact existed, but relying on that rule is fragile.

**Fix.** Every host and service carries the contact. The visibility now
follows the explicit rule instead of the fallback.

## A stale file in the volume breaks every later start

**Symptom.** A deployment fails, the rollback to the previous revision is
performed, but the site still does not come up.

**Cause.** The site lives in the persistent volume `omd-sites`. A rollback
restores the files that the previous revision installs, but not the files
that only the failed revision installed. A broken `cmr621-contacts.cfg`
stayed in `etc/naemon/conf.d` and failed the configuration check of every
later start.

**Fix.** The startup playbook removes every `cmr621-*.cfg` file before it
installs the current ones, so the directory holds exactly the files of the
deployed revision, also after a rollback.

## The diagnostic command set

The state of the container and the site:

```sh
sudo docker compose -p cmr621_monitoring ps
sudo docker compose -p cmr621_monitoring exec -T monitoring su - demo -c 'omd status'
sudo docker logs cmr621-monitoring --tail 150
```

The configuration and the objects the core really loaded:

```sh
sudo docker compose -p cmr621_monitoring exec -T monitoring \
  su - demo -c 'cd ~ && naemon -v tmp/naemon/naemon.cfg'
sudo docker compose -p cmr621_monitoring exec -T monitoring sh -c \
  'printf "GET hostgroups\nColumns: name members\nColumnHeaders: on\nOutputFormat: json\n\n" \
   | /omd/sites/demo/bin/unixcat /omd/sites/demo/tmp/run/live'
```

The container log shows the playbook run of the last start, including the
output of `naemon -pv`, and the output of `omd start` with its configuration
check. If the site does not come up while the container stays alive, the
configuration check failed and the message is in that log.
