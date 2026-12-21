# Connexion web et jetons d’API

Cette fonction appartient au code en développement. Les archives publiées
1.0.11 et 1.1.0rc2 ne la contiennent pas. Voir le [guide complet](authentication.md)
pour les commandes, les formats et les limites opérationnelles.

Avec le complément `auth`, Atraxis utilise les comptes, sessions et jetons
d’HTTPdis dans une base SQLite privée. Les mots de passe utilisent Argon2id.
Le nom d’utilisateur reste celui des correspondances existantes : les droits
d’inventaire, d’organisation et de règles ne sont pas modifiés.


Le code en développement exige Sonicprobe 0.3.68, qui conserve le correctif 0.3.67 des délais
d’attente SQLite sur Python 3.15. Installer ensemble les dépendances déclarées.
## Préparer la transition

1. Installer le code relu avec `python -m pip install '.[auth]'` sous l’utilisateur
   Unix du service, puis créer une base avec `atraxis auth init`. Le mot de passe
   est demandé sans affichage. La commande refuse de remplacer une base existante.
2. Créer explicitement chaque compte avec son nom actuel. Les anciens fichiers
   htpasswd et les droits restent conservés ; leurs mots de passe ne sont pas
   importés automatiquement.
3. Utiliser `atraxis auth configure` pour prévisualiser une nouvelle configuration
   dans le même répertoire que l’ancienne. `--write` crée ce nouveau fichier,
   sans écraser l’ancien ni redémarrer le service. Conserver Basic au début.
4. Après vérification des connexions et des droits, préparer séparément la
   configuration avec `--disable-basic`. Le retour à l’ancien fichier reste
   possible. Conserver la nouvelle base lors d’un retour arrière.

L’origine doit être l’adresse HTTPS publique exacte, sans chemin ni barre finale.
Les origines des écrans d’écriture doivent correspondre. Le proxy doit transmettre
Host, Cookie et Authorization et ne pas imposer une seconde connexion Basic sur
les routes de session. Le mode HTTP est réservé aux adresses loopback de test.

Une installation native neuve crée par défaut le compte pour la connexion web et
les jetons Bearer. Le plan accepte `plan.access_mode: bearer` ou, sur demande,
`plan.access_mode: basic`. L’image Compose guidée actuelle exige ce choix explicite
de Basic. Chaque source amont conserve son propre mode d’accès.

La base privée `.auth-<installation>.sqlite` se trouve à la racine des installations.
Les opérations de maintenance la conservent, ainsi que les révocations. Arrêter le
service avant sa sauvegarde à froid. Au démarrage, un seul avertissement indique
combien de comptes Basic restent sans compte natif actif. Vérifier la migration
des clients avant de retirer Basic.

## Utilisation

La page `/auth` permet de se connecter, de se déconnecter et de créer ou révoquer
ses propres jetons. Les sessions durent au maximum huit heures, avec trente minutes
d’inactivité. Les cookies sont HttpOnly, SameSite=Strict et Secure sur HTTPS.
Les jetons créés depuis le navigateur expirent après 24 heures et sont affichés
une seule fois. Ni le jeton ni le secret de session n’est stocké dans le stockage
web accessible au JavaScript.

Les jetons permettent uniquement de lire l’inventaire autorisé, avec le droit
`inventory:read`. Le client CLI et Textual accepte `auth_mode: bearer` et un
`credentials_file` contenant le jeton. L’administration locale permet également
de changer un mot de passe, désactiver un compte ou révoquer un jeton. Un changement
de mot de passe révoque les sessions et jetons natifs ; un accès Basic maintenu
doit être révoqué séparément dans son fichier htpasswd.

L’installateur accepte désormais une source Monit-Docker en Bearer : sélectionner
ce mode et fournir un jeton dédié `status:read`. La connexion HTTPS est testée
avec ce jeton, sans repli sur Basic. Les sources CertLord conservent Basic. Les sources Bearer fonctionnent en
préparation et en installation native systemd. Le mode Compose guidé les refuse
tant que son image qualifiée plus ancienne reste sélectionnée.

Les images compilées depuis ce code incluent les dépendances nécessaires, mais
les anciennes images publiées restent inchangées. Prévoir un répertoire persistant
accessible en écriture pour la base SQLite et son journal. OAuth, SSO et MFA ne
sont pas ajoutés par cette migration.
