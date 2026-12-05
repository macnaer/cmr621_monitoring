# Diagnostics

The command set for diagnosing the running core, in the order that answers
the most questions with the least effort. All commands run on the
monitoring VM.

## 1. The container and the site

```sh
sudo docker compose -p cmr621_monitoring ps
sudo docker compose -p cmr621_monitoring exec -T monitoring su - demo -c 'omd status'
```

A container that is up while the core is not means the configuration check
of `omd start` failed. The message is in the container log:

```sh
sudo docker logs cmr621-monitoring --tail 150
```

## 2. What the core really loaded

The configuration check reads the object files and the precache summary:

```sh
sudo docker compose -p cmr621_monitoring exec -T monitoring \
  su - demo -c 'cd ~ && naemon -v tmp/naemon/naemon.cfg'
```

The interesting numbers are the counts: hosts, services, contacts, host
groups. When they are lower than the inventory expects, the core runs an
older configuration, see the precache entry in
`../../../docs/troubleshooting.md`.

Whether the precache is in use at all:

```sh
sudo docker compose -p cmr621_monitoring exec -T monitoring sh -c \
  'ps -eo cmd | grep [n]aemon; grep -E "precached_object_file|cfg_dir" /omd/sites/demo/tmp/naemon/naemon.cfg'
```

## 3. The state of the core through Livestatus

The host groups with their members:

```sh
sudo docker compose -p cmr621_monitoring exec -T monitoring sh -c \
  'printf "GET hostgroups\nColumns: name members\nColumnHeaders: on\nOutputFormat: json\n\n" \
   | /omd/sites/demo/bin/unixcat /omd/sites/demo/tmp/run/live'
```

The hosts with their groups, their check flag and their contacts:

```sh
sudo docker compose -p cmr621_monitoring exec -T monitoring sh -c \
  'printf "GET hosts\nColumns: name groups active_checks_enabled contacts\nColumnHeaders: on\nOutputFormat: json\n\n" \
   | /omd/sites/demo/bin/unixcat /omd/sites/demo/tmp/run/live'
```

Both scripts of the repository wrap these queries and compare the result
with the inventory:

```sh
sudo docker compose -p cmr621_monitoring exec -T monitoring python3 \
  /root/ansible_dropin/scripts/check_monitored_hosts.py \
  /omd/sites/demo/tmp/run/live /root/ansible_dropin/inventory/devices.yml

sudo docker compose -p cmr621_monitoring exec -T monitoring python3 \
  /root/ansible_dropin/scripts/check_applied_state.py \
  /omd/sites/demo/tmp/run/live /root/ansible_dropin/inventory/devices.yml \
  /omd/sites/demo/etc/naemon/conf.d/cmr621-hostgroups.cfg
```

## 4. Which revision is running

```sh
sudo docker compose -p cmr621_monitoring exec -T monitoring \
  head -1 /omd/sites/demo/etc/naemon/conf.d/cmr621-devices.cfg

cat /home/master/cmr621_monitoring/.deployed-revision
```

The first line shows the revision the configuration was generated from, the
second the revision of the last successful deployment. They have to match.
