properties([
    disableConcurrentBuilds(),
    buildDiscarder(logRotator(numToKeepStr: '10')),
    pipelineTriggers([pollSCM('H/5 * * * *')]),
    parameters([booleanParam(name: 'DEPLOY', defaultValue: false,
        description: 'Publier sur Docker Hub et déployer sur le master K3s depuis main')])
])

def runScript(String file) {
    if (isUnix()) {
        sh "bash ci/${file}"
    } else {
        bat "@set MSYS_NO_PATHCONV=1\r\n@\"C:\\Program Files\\Git\\bin\\bash.exe\" ci/${file}"
    }
}

node {
    timeout(time: 25, unit: 'MINUTES') {
        def source
        stage('GitHub') {
            deleteDir()
            source = checkout scm
            env.IMAGE = "medsii003/student-api:${source.GIT_COMMIT.take(12)}-${env.BUILD_NUMBER}"
        }
        stage('Build Docker') {
            if (isUnix()) {
                sh 'docker build -t "$IMAGE" .'
            } else {
                bat 'docker build -t "%IMAGE%" .'
            }
        }
        stage('Tests Flask et HTTP') {
            try {
                runScript('test.sh')
            } finally {
                junit 'pytest.xml'
            }
        }
        if (params.DEPLOY) {
            if (source.GIT_BRANCH != 'origin/main' || currentBuild.currentResult != 'SUCCESS') {
                error('Publication réservée aux builds réussis de main')
            }
            stage('Docker Hub') {
                withCredentials([usernamePassword(credentialsId: 'dockerhub-student',
                    usernameVariable: 'DH_USER', passwordVariable: 'DH_TOKEN')]) {
                    runScript('publish.sh')
                }
            }
            stage('K3s et santé') {
                withCredentials([
                    sshUserPrivateKey(credentialsId: 'k3s-ssh', keyFileVariable: 'KEY', usernameVariable: 'LOGIN'),
                    file(credentialsId: 'k3s-hosts', variable: 'HOSTS')
                ]) {
                    runScript('remote.sh')
                }
            }
        }
    }
}
