# Student API — Jenkins

## Intégration

Intégrer Jenkinsfile, .gitattributes et ci/ à la racine de med-soo/student-api. Conserver le Dockerfile Flask et docker-compose.yml. Les règles de fin de ligne LF sont nécessaires à Bash.

Utiliser un agent dédié avec Docker, Git, Bash et les extensions Jenkins Git, Pipeline, Credentials Binding et JUnit. Sous Windows, utiliser Docker Desktop en mode Linux et Git Bash dans C:\Program Files\Git. Sous Linux, pour installer Jenkins sur une VM de TP dédiée, depuis la racine du dépôt :

~~~bash
export DOCKER_GID=$(stat -c '%g' /var/run/docker.sock)
docker compose -f ci/compose.yaml up -d --build
docker compose -f ci/compose.yaml exec jenkins cat /var/jenkins_home/secrets/initialAdminPassword
~~~

Dans ce cas terminer la configuration sur http://localhost:8080. Le socket Docker donne le contrôle de la VM. Limiter cette installation aux projets de confiance et protéger main.

## Tests

Créer un job Pipeline avec Pipeline script from SCM, Git, https://github.com/med-soo/student-api.git, branche */ci/jenkins-student-api avant fusion ou */main après fusion, chemin Jenkinsfile. Le premier lancement active la recherche de changements toutes les cinq minutes. Jenkins construit l’image, exécute pytest dans un conteneur temporaire, vérifie / et /health avec le client Flask et publie le rapport JUnit.

## Livraison

Avant tout déploiement, vérifier les adresses dans remote.sh et deploy.sh. Sauvegarder SQLite et prévoir un stockage persistant si les données doivent être conservées. Le manifeste fourni ne monte aucun volume sur /data. Vérifier aussi les valeurs du Secret student-api-secret sans les publier.

Le responsable AWS ajoute uniquement la clé publique Jenkins aux clés autorisées de ubuntu sur le master et autorise SSH depuis le poste Jenkins. Vérifier sudo -n k3s kubectl -n default get deployment student-api, python3 et curl sur le master. Demander la clé publique d’hôte vérifiée via la console AWS pour créer un fichier known_hosts contenant sur une seule ligne 13.61.183.117 puis un espace et la clé ssh-ed25519 complète.

Dans Jenkins, limiter ces identifiants au job de confiance sur main, sans accès aux branches non revues.

| ID | Type | Valeur |
|---|---|---|
| dockerhub-student | Username with password | Compte autorisé sur medsii003/student-api et jeton en écriture |
| k3s-ssh | SSH Username with private key | ubuntu et clé privée Jenkins dédiée sans phrase secrète |
| k3s-hosts | Secret file | Fichier known_hosts vérifié |

Après fusion sur main et validation des prérequis, lancer Build with Parameters avec DEPLOY coché. Pour automatiser ensuite les livraisons à chaque changement, passer defaultValue à true pour DEPLOY sur main et relancer une fois le job pour actualiser ses paramètres.

Jenkins publie le tag SHA-numéro de build puis actualise le Deployment student-api, attend le rollout et vérifie le NodePort 30500. Si la validation échoue, le script tente de restaurer la référence précédente. Ce retour arrière ne restaure pas SQLite. Éviter de réappliquer le manifeste Ansible figé sur v2.

Pour la soutenance, conserver les résultats Jenkins, le tag Docker Hub, la sortie de sudo k3s kubectl -n default get deployment student-api -o wide et la réponse de curl -fsS http://13.61.183.117:30500/health depuis un poste autorisé.
