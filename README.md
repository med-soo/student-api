# Student API – Docker Deployment

## 1. Présentation du projet

Student API est une application web développée avec Python et Flask.

Ce projet utilise Docker pour faciliter le déploiement et permettre aux membres du groupe d'exécuter la même version de l'application sur leurs ordinateurs.

**Technologies utilisées :**
- Python
- Flask
- Docker
- Docker Hub
- Docker Compose
- Gunicorn

## 2. Image Docker

L'image de notre application est publiée sur Docker Hub.

- **Repository :** `medsii003/student-api`
- **Version :** `v2`
- **Image :** `medsii003/student-api:v2`

## 3. Prérequis

Avant de commencer, il faut installer :

1. Windows 10/11 ou un système compatible.
2. Docker Desktop.
3. Docker Compose (inclus dans Docker Desktop).

Vérifier l'installation avec :

```powershell
docker --version
docker compose version
```

## 4. Installation et lancement

### Étape 1 : Récupérer le projet

Télécharger ou récupérer le fichier `docker-compose.yml` fourni par le groupe.

Créer un dossier pour le projet et placer ce fichier à l'intérieur.

### Étape 2 : Lancer l'application

Ouvrir PowerShell dans le dossier contenant `docker-compose.yml`.

Exécuter :

```powershell
docker compose up -d
```

Docker Compose téléchargera automatiquement l'image si elle n'est pas déjà présente sur l'ordinateur, puis créera et démarrera le conteneur.

### Étape 3 : Vérifier le conteneur

```powershell
docker compose ps
```

### Étape 4 : Accéder à l'application

Ouvrir le navigateur à l'adresse :

http://localhost:5000

Identifiants de démonstration :

- Username : `admin`
- Password : `admin123`

## 5. Commandes Docker Compose utiles

| Commande | Description |
|---|---|
| `docker compose up -d` | Démarrer l'application |
| `docker compose down` | Arrêter et supprimer le conteneur |
| `docker compose ps` | Vérifier l'état du conteneur |
| `docker compose logs` | Consulter les logs |
| `docker compose restart` | Redémarrer l'application |
| `docker compose pull` | Télécharger l'image |

## 6. Configuration

Le fichier `docker-compose.yml` contient les paramètres suivants :

- Port : `5000`
- Container : `student-container`
- Image : `medsii003/student-api:v2`
- ADMIN_USERNAME : `admin`
- ADMIN_PASSWORD : `admin123`
- SECRET_KEY : variable de configuration Flask

**Important :** les identifiants ci-dessus sont uniquement destinés à la démonstration. Ils doivent être remplacés par des valeurs sécurisées pour toute utilisation réelle.

## 7. Mise à jour de l'application

Pour récupérer une nouvelle version de l'image publiée sur Docker Hub :

```powershell
docker compose pull
docker compose up -d
```

## 8. Dépannage

**Problème : le port 5000 est déjà utilisé.**

Arrêter l'ancien conteneur qui utilise ce port ou modifier le port dans `docker-compose.yml`.

**Problème : Docker Desktop n'est pas démarré.**

Ouvrir Docker Desktop et attendre que le moteur Docker soit opérationnel.

**Problème : l'application ne répond pas.**

Consulter les logs :

```powershell
docker compose logs
```

## 9. Arrêter l'application

Pour arrêter l'application :

```powershell
docker compose down
```

## 10. Auteur et équipe

Projet académique : Student API – DevOps

Déploiement réalisé avec Docker et Docker Hub.

Version actuelle : v2