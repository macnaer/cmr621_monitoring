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
    IMAGE          = 'cmr621/omd-labs-monitoring:1.0'
    ROLLBACK_IMAGE = 'cmr621/omd-labs-monitoring:rollback'
  }

  stages {
    stage('Checkout') {
      steps {
        checkout scm
      }
    }

    stage('Verify agent') {
      steps {
        sh 'docker version'
        sh 'docker compose version'
        sh "test -d '${SECRETS_DIR}'"
        sh "test -f '${SECRETS_DIR}/omd_admin_password'"
        sh "test -f '${SECRETS_DIR}/snmp_community'"
        // curl runs on the agent host for the Telegram notification below. The
        // notification is optional, so a missing curl must not block the build.
        sh 'command -v curl || echo "curl is missing on the agent, the Telegram notification will fail"'
      }
    }

    stage('Validate configuration') {
      steps {
        sh 'docker compose config -q'
        sh 'python3 -c "import sys, yaml; [yaml.safe_load(open(f, encoding=\'utf-8\')) for f in sys.argv[1:]]" bootstrap/playbook.yml bootstrap/inventory/devices.yml'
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

    stage('Deploy and verify') {
      when { environment name: 'IS_MAIN', value: 'true' }
      steps {
        script {
          try {
            sh "docker compose -p ${COMPOSE_PROJECT} up -d --force-recreate"
            sh """
              for i in \$(seq 1 36); do
                if docker compose -p ${COMPOSE_PROJECT} exec -T monitoring su - demo -c 'omd status' | grep -q 'naemon:.*running'; then
                  echo 'The OMD site is running'
                  exit 0
                fi
                echo "waiting for the OMD site, attempt \$i"
                sleep 5
              done
              echo 'The OMD site did not start within the timeout'
              exit 1
            """
            sh "docker compose -p ${COMPOSE_PROJECT} ps"
            sh "docker compose -p ${COMPOSE_PROJECT} exec -T monitoring su - demo -c 'omd status'"
            sh "docker compose -p ${COMPOSE_PROJECT} exec -T monitoring su - demo -c 'cd ~ && naemon -v tmp/naemon/naemon.cfg'"
            sh "docker compose -p ${COMPOSE_PROJECT} exec -T monitoring python3 /root/ansible_dropin/scripts/check_monitored_hosts.py /omd/sites/demo/tmp/run/live /root/ansible_dropin/inventory/devices.yml"
            def code = sh(
              script: "docker compose -p ${COMPOSE_PROJECT} exec -T monitoring curl -sk -o /dev/null -w '%{http_code}' https://127.0.0.1/demo/",
              returnStdout: true
            ).trim()
            echo "Thruk HTTPS status: ${code}"
            if (code.isEmpty() || code == '000') {
              error('Thruk did not answer on the HTTPS endpoint')
            }
            env.DEPLOYED = 'true'
          } catch (err) {
            echo 'Deployment verification failed, restoring the previous image'
            sh "docker image tag ${ROLLBACK_IMAGE} ${IMAGE} || true"
            sh "docker compose -p ${COMPOSE_PROJECT} up -d --force-recreate || true"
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
          def branch = env.BRANCH_NAME ?: env.GIT_BRANCH ?: 'unknown'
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
