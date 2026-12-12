# Local secrets

This directory is ignored by Git except for this README and `.env.example`. Create the files locally before starting the Compose stack:

- `omd_admin_password`: password for the OMD/Thruk administrator.
- `snmp_community`: the read-only SNMPv2c community configured on all monitored Cisco and MikroTik devices.

The `snmp_community` file must contain only the exact community configured on the devices, on one line, without quotes or a `COMMUNITY=` prefix. Example format only; replace it and do not use it as a real credential:

    replace-with-the-existing-read-only-community

The initial configuration assumes one shared community. The community is stored in the container's runtime Nagios resource file and is never stored in Git. The accepted character set is letters, digits, periods, underscores, and hyphens to prevent shell interpretation in Nagios plugin commands.

## Telegram

- `.env`: the Telegram bot token and the chat id for the Jenkins build notifications and the monitoring alerts. One `KEY=value` pair per line:

      TELEGRAM_TOKEN_CMR621=...
      TELEGRAM_CHAT_ID_CMR621=...

  Use underscores in the key names. Shell tools cannot use hyphens in variable names, and the file must stay readable by ordinary shell tooling.

  The Jenkins Secret text credentials are the source of truth. During a deployment the pipeline writes this file from them. Create or update both credentials in the Jenkins credential store after every rotation.

  | `secrets/.env` key | Jenkins credential ID | Pipeline variable |
  | --- | --- | --- |
  | `TELEGRAM_TOKEN_CMR621` | `TELEGRAM_TOKEN_CMR621` | `TELEGRAM_TOKEN_CMR621` |
  | `TELEGRAM_CHAT_ID_CMR621` | `CHAT_ID_CMR621` | `TELEGRAM_CHAT_ID_CMR621` |

  The monitoring container reads this same file from the read-only mount of
  the secrets directory to send the monitoring alerts, see `../docs/checks.md`.
  The file is optional: when it is missing the monitoring alerts are simply
  disabled, the deployment still starts.

- `.env.example` shows the same format without any secret value.

Do not paste secret values into chat, commits, issues, or PRs. Restrict local file permissions to the deployment administrator.
