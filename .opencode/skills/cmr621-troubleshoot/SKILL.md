---
name: cmr621-troubleshoot
description: Diagnose the running Naemon core and Thruk of the CMR621 monitoring. Use when checks or host groups behave unexpectedly, when the web interface shows something unexpected, or when a verification script fails on Livestatus data.
---

## Workflow

1. Establish what is really running before changing anything. The command set
   is in `references/diagnostics.md`.
2. Compare the state of the core with the repository, not only the files in
   the site. The files can be correct while the core runs an older
   configuration, because OMD starts Naemon with the precache.
3. Check the known rules of Livestatus before suspecting the configuration,
   they are listed below. Most surprises of the web interface are their
   doing, not a deployment error.

## The rules that produce most of the surprises

- A host group without a member is never returned by Livestatus. A group
  fills up only when a device of it becomes a host object, which in this
  deployment means a device with an address.
- The group authorization is strict: a group is shown only when the logged
  in user is a contact of every host of the group. The contact of the site
  has to carry the same name as the Thruk user.
- A query with a `Columns:` header loses the row of the column names. Send
  `ColumnHeaders: on` to bring it back.
- Naemon requires the notification commands and the notification periods for
  every contact. The contact points at the Telegram commands in
  `bootstrap/nagios/notifications.cfg` and the always-on period in
  `bootstrap/nagios/contacts.cfg`.
- A contact without `host_notification_options` and
  `service_notification_options` matches no state, so every alert is
  suppressed with "no contacts found for notification purposes" and
  "notifications disabled for current object state". The options live on the
  contact in `bootstrap/nagios/contacts.cfg` and have to match the
  `cmr621-generic-*` templates.

## Where the details live

- The failure modes with their causes and diagnostics:
  `../../../docs/troubleshooting.md`
- The per alert triage for the operators: `../../../docs/runbooks/`
- The operational procedures: `../../../docs/runbook.md`
- The state comparison of the core: `../../../docs/ci-cd.md` under
  "Verifying the applied configuration"
