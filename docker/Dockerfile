# Monitoring image based on OMD Labs 5.70.
#
# The upstream image does not ship the htpasswd utility that OMD uses to store
# the Thruk administrator password, so the password step in the Ansible
# playbook would fail. apache2-utils provides htpasswd.
# The STP plugin of this repository calls snmpwalk and snmpget, the snmp
# package provides the net-snmp command line tools.
FROM consol/omd-labs-debian:v5.70

RUN apt-get update \
    && apt-get install -y --no-install-recommends apache2-utils snmp iputils-ping \
    && rm -rf /var/lib/apt/lists/*