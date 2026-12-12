// CI/CD pipeline for the CMR621 network monitoring system.
//
// Runs on the remote-docker agent, which is the monitoring VM itself. The
// repository is public, so the checkout needs no credentials.
//
// Deployment policy:
//   * only commits that belong to main are deployed to production;
//   * other branches are validated and built but never deployed;
//   * secrets are never read into the workspace or logged; the container reads
//     them from the server directory listed in SECRETS_DIR;
//   * a failed smoke test restores the previously running image.

pipeline {
  agent { label 'remote-docker' }

  options {
    timestamps()
    disableConcurrentBuilds()
    buildDiscarder(logRotator(numToKeepStr: '20'))
    skipDefaultCheckout()
    timeout(time: 30, unit: 'MINUTES')
  }

  environment {
    COMPOSE_PROJECT = 'cmr621_monitoring'
    SECRETS_DIR    = '/home/master/cmr621_monitoring/secrets'
    DEPLOY_DIR     = '/home/master/cmr621_monitoring'
    DEPLOY_MARKER  = '/home/master/cmr621_monitoring/.deployed-revision'
    IMAGE          = 'cmr621/omd-labs-monitoring:1.0'
    ROLLBACK_IMAGE = 'cmr621/omd-labs-monitoring:rollback'
  }

  stages {
    stage('Checkout') {
      steps {
        script {
          // skipDefaultCheckout() means Jenkins does not export the Git
          // variables to env, so keep the branch from the checkout result for
          // the Telegram notification.
          def scmVars = checkout scm
          env.GIT_BRANCH = scmVars?.GIT_BRANCH ?: ''
        }
      }
    }

    stage('Verify agent') {
      steps {
        sh 'docker version'
        sh 'docker compose version'
        sh "test -d '${SECRETS_DIR}'"
        sh "test -f '${SECRETS_DIR}/omd_admin_password'"
        sh "test -f '${SECRETS_DIR}/snmp_community'"
        // The monitoring alerts read secrets/.env when it is present. A missing
        // file only disables the alerts, so it never blocks the build.
        sh "test -f '${SECRETS_DIR}/.env' || echo 'WARNING: ${SECRETS_DIR}/.env is missing, the monitoring Telegram alerts are disabled'"
        // curl runs on the agent host for the Telegram notification below. The
        // notification is optional, so a missing curl must not block the build.
        sh 'command -v curl || echo "curl is missing on the agent, the Telegram notification will fail"'
      }
    }

    stage('Validate configuration') {
      steps {
        sh 'docker compose config -q'
        sh 'python3 -c "import sys, yaml; [yaml.safe_load(open(f, encoding=\'utf-8\')) for f in sys.argv[1:]]" bootstrap/playbook.yml bootstrap/inventory/devices.yml'
        sh 'python3 -m unittest discover -s tests -v'
      }
    }

    stage('Check branch') {
      steps {
        script {
          def onMain
          if (env.BRANCH_NAME) {
            onMain = env.BRANCH_NAME == 'main'
          } else {
            onMain = sh(script: 'git merge-base --is-ancestor HEAD origin/main', returnStatus: true) == 0
          }
          env.IS_MAIN = onMain.toString()
          echo "Commit belongs to main: ${env.IS_MAIN}"
        }
      }
    }

    stage('Keep rollback image') {
      when { environment name: 'IS_MAIN', value: 'true' }
      steps {
        sh "docker image tag ${IMAGE} ${ROLLBACK_IMAGE} || true"
      }
    }

    stage('Build image') {
      steps {
        sh 'docker compose build'
      }
    }

    stage('Validate playbook') {
      steps {
        sh 'docker compose run --rm --no-deps --entrypoint ansible-playbook monitoring --syntax-check /root/ansible_dropin/playbook.yml'
      }
    }

    // The deployment runs the playbook in the production container. A broken
    // configuration would stop the site and the rollback cannot always repair
    // the volume. This stage runs the playbook in a scratch container first,
    // against the demo site of the image. The container is thrown away, the
    // production volume is not touched. A failure here stops the build before
    // the production deployment.
    stage('Validate deployment in a scratch container') {
      steps {
        sh """
          docker run --rm \\
            -e CMR621_REVISION=scratch \\
            -v "\${PWD}/bootstrap:/root/ansible_dropin:ro" \\
            -v "\${SECRETS_DIR}/omd_admin_password:/run/secrets/omd_admin_password:ro" \\
            -v "\${SECRETS_DIR}/snmp_community:/run/secrets/snmp_community:ro" \\
            --entrypoint ansible-playbook \\
            \${IMAGE} -i localhost, -c local /root/ansible_dropin/playbook.yml
        """
      }
    }

    stage('Deploy and verify') {
      when { environment name: 'IS_MAIN', value: 'true' }
      steps {
        script {
          def revision = sh(script: 'git rev-parse HEAD', returnStdout: true).trim()
          def previousRevision = ''
          if (fileExists(DEPLOY_MARKER)) {
            previousRevision = readFile(DEPLOY_MARKER).trim()
          }
          if (previousRevision && !(previousRevision ==~ /[0-9a-f]{40}/)) {
            echo "The recorded revision ${previousRevision} is not a commit hash, it is ignored"
            previousRevision = ''
          }
          echo "Deploying revision ${revision}. The deployed revision is ${previousRevision ?: 'none'}"
          // Refresh secrets/.env from the Jenkins credentials before the
          // deploy, so the monitoring container always gets the current bot
          // token and chat id. A failure only warns and never blocks the
          // deployment; a missing .env just leaves the alerts disabled.
          try {
            withCredentials([
              string(credentialsId: 'TELEGRAM_TOKEN_CMR621', variable: 'TELEGRAM_TOKEN_CMR621'),
              string(credentialsId: 'CHAT_ID_CMR621', variable: 'TELEGRAM_CHAT_ID_CMR621')
            ]) {
              sh(label: 'Write secrets/.env from the Jenkins credentials', script: """
                set -eu
                umask 077
                env_file="\${SECRETS_DIR}/.env"
                tmp_file="\$(mktemp "\${env_file}.XXXXXX")"
                printf 'TELEGRAM_TOKEN_CMR621=%s\\nTELEGRAM_CHAT_ID_CMR621=%s\\n' "\$TELEGRAM_TOKEN_CMR621" "\$TELEGRAM_CHAT_ID_CMR621" > "\$tmp_file"
                chmod 600 "\$tmp_file"
                mv "\$tmp_file" "\$env_file"
              """)
            }
          } catch (err) {
            echo "WARNING: could not write ${SECRETS_DIR}/.env, the monitoring Telegram alerts stay disabled: ${err}"
          }
          try {
            // The revision reaches the container through the Compose
            // environment, the playbook records it in the generated
            // configuration and the verification compares it afterwards.
            withEnv(["CMR621_REVISION=${revision}"]) {
              sh "docker compose -p ${COMPOSE_PROJECT} up -d --force-recreate"
              sh "sh '${WORKSPACE}/bootstrap/scripts/wait_for_site.sh' ${COMPOSE_PROJECT}"
              sh "docker compose -p ${COMPOSE_PROJECT} ps"
              sh "docker compose -p ${COMPOSE_PROJECT} exec -T monitoring su - demo -c 'omd status'"
              sh "docker compose -p ${COMPOSE_PROJECT} exec -T monitoring su - demo -c 'cd ~ && naemon -v tmp/naemon/naemon.cfg'"
              sh "docker compose -p ${COMPOSE_PROJECT} exec -T monitoring python3 /root/ansible_dropin/scripts/check_monitored_hosts.py /omd/sites/demo/tmp/run/live /root/ansible_dropin/inventory/devices.yml"
              sh "docker compose -p ${COMPOSE_PROJECT} exec -T monitoring python3 /root/ansible_dropin/scripts/check_applied_state.py /omd/sites/demo/tmp/run/live /root/ansible_dropin/inventory/devices.yml /omd/sites/demo/etc/naemon/conf.d/cmr621-hostgroups.cfg"
              def code = sh(
                script: "docker compose -p ${COMPOSE_PROJECT} exec -T monitoring curl -sk -o /dev/null -w '%{http_code}' https://127.0.0.1/demo/",
                returnStdout: true
              ).trim()
              echo "Thruk HTTPS status: ${code}"
              if (code.isEmpty() || code == '000') {
                error('Thruk did not answer on the HTTPS endpoint')
              }
              sh "sh '${WORKSPACE}/bootstrap/scripts/verify_applied_config.sh' ${COMPOSE_PROJECT} ${revision} '${WORKSPACE}'"
              // Run every check now instead of spreading the first checks of new
              // services over their interval. Optional, a failure only warns.
              sh "docker compose -p ${COMPOSE_PROJECT} exec -T monitoring python3 /root/ansible_dropin/scripts/schedule_checks.py /omd/sites/demo/tmp/run/live /root/ansible_dropin/inventory/devices.yml || echo 'Could not schedule the immediate checks'"
            }
            env.DEPLOYED = 'true'
            sh "printf '%s\\n' '${revision}' > '${DEPLOY_MARKER}' || echo 'Could not record the deployed revision in ${DEPLOY_MARKER}'"
          } catch (err) {
            echo 'Deployment verification failed, restoring the previous image and configuration'
            sh "docker image tag ${ROLLBACK_IMAGE} ${IMAGE} || true"
            // The configuration is not part of the image, it is mounted from the
            // workspace. Restoring the image alone would leave the new
            // configuration in place, so the previous revision is checked out
            // before the container is recreated.
            boolean configurationRestored = false
            if (previousRevision) {
              def known = sh(
                script: "git cat-file -e '${previousRevision}^{commit}'",
                returnStatus: true
              ) == 0
              if (known) {
                sh "git checkout '${previousRevision}' -- bootstrap"
                withEnv(["CMR621_REVISION=${previousRevision}"]) {
                  sh "docker compose -p ${COMPOSE_PROJECT} up -d --force-recreate || true"
                  sh "sh '${WORKSPACE}/bootstrap/scripts/wait_for_site.sh' ${COMPOSE_PROJECT} || echo 'The OMD site did not come back after the rollback'"
                }
                // The workspace holds the new revision again, the running
                // container keeps the configuration of the previous revision.
                sh "git checkout HEAD -- bootstrap"
                configurationRestored = true
                echo "Restored the configuration of revision ${previousRevision}"
              } else {
                echo "The revision ${previousRevision} is not in the workspace, the configuration was not restored"
                echo "Recover manually: git -C ${DEPLOY_DIR} checkout ${previousRevision} && docker compose -p ${COMPOSE_PROJECT} up -d --force-recreate"
              }
            } else {
              echo 'No deployed revision was recorded, only the image was restored'
            }
            if (!configurationRestored) {
              withEnv(["CMR621_REVISION=unknown"]) {
                sh "docker compose -p ${COMPOSE_PROJECT} up -d --force-recreate || true"
                sh "sh '${WORKSPACE}/bootstrap/scripts/wait_for_site.sh' ${COMPOSE_PROJECT} || echo 'The OMD site did not come back after the rollback'"
              }
            }
            throw err
          }
        }
      }
    }
  }

  // Telegram notification about the build result.
  //
  // The bot token and the chat id come from the Jenkins credential store as
  // Secret text credentials with the ids TELEGRAM_TOKEN_CMR621 and
  // CHAT_ID_CMR621. The notification never influences the build result: a
  // missing credential or an unreachable Telegram API only produces a warning
  // in the build log.
  post {
    always {
      script {
        try {
          def result = currentBuild.result ?: 'SUCCESS'
          def icon = result == 'SUCCESS' ? '✅' : (result == 'ABORTED' ? '⚠️' : '❌')
          // Branch: multibranch name, then the checkout result, then Git itself
          def branch = env.BRANCH_NAME ?: env.GIT_BRANCH ?: ''
          if (!branch) {
            try {
              branch = sh(script: "git name-rev --name-only --refs='refs/remotes/*' HEAD 2>/dev/null || true", returnStdout: true).trim()
            } catch (branchError) {
              echo "Could not read the branch name: ${branchError}"
            }
          }
          // Strip refs/heads/, refs/remotes/<remote>/, origin/ and ~N / ^N suffixes
          branch = (branch ?: '').replaceFirst(/^(refs\/)?(heads\/|remotes\/[^\/]+\/|origin\/)/, '').replaceAll(/[~^].*$/, '')
          if (!branch || branch == 'undefined') {
            branch = 'unknown'
          }
          def commit = 'unknown'
          try {
            commit = sh(script: 'git rev-parse --short HEAD', returnStdout: true).trim() ?: 'unknown'
          } catch (gitError) {
            echo "Could not read the commit hash: ${gitError}"
          }
          def deploy = env.DEPLOYED == 'true' ? 'deployed' : 'not deployed'
          withCredentials([
            string(credentialsId: 'TELEGRAM_TOKEN_CMR621', variable: 'TELEGRAM_TOKEN_CMR621'),
            string(credentialsId: 'CHAT_ID_CMR621', variable: 'TELEGRAM_CHAT_ID_CMR621')
          ]) {
            withEnv([
              "TELEGRAM_ICON=${icon}",
              "TELEGRAM_JOB=${env.JOB_NAME}",
              "TELEGRAM_BUILD=${env.BUILD_NUMBER}",
              "TELEGRAM_BRANCH=${branch}",
              "TELEGRAM_COMMIT=${commit}",
              "TELEGRAM_RESULT=${result}",
              "TELEGRAM_DEPLOY=${deploy}"
            ]) {
              // The token must not appear in the process arguments, so the
              // request URL is passed to curl through a private config file.
              sh(label: 'Notify Telegram', script: """
                set -eu
                message_file="\$(mktemp)"
                config_file="\$(mktemp)"
                trap 'rm -f "\$message_file" "\$config_file"' EXIT
                chmod 600 "\$config_file"
                printf '%s %s #%s\\nBranch: %s\\nCommit: %s\\nResult: %s\\nDeploy: %s\\n' \\
                  "\$TELEGRAM_ICON" "\$TELEGRAM_JOB" "\$TELEGRAM_BUILD" \\
                  "\$TELEGRAM_BRANCH" "\$TELEGRAM_COMMIT" "\$TELEGRAM_RESULT" \\
                  "\$TELEGRAM_DEPLOY" > "\$message_file"
                printf 'url = "https://api.telegram.org/bot%s/sendMessage"\\ndata-urlencode = "chat_id=%s"\\n' \\
                  "\$TELEGRAM_TOKEN_CMR621" "\$TELEGRAM_CHAT_ID_CMR621" > "\$config_file"
                curl -sS -f --max-time 20 --config "\$config_file" \\
                  --data-urlencode "text@\$message_file"
              """)
            }
          }
        } catch (err) {
          echo "Telegram notification failed: ${err}"
        }
      }
    }
  }
}
