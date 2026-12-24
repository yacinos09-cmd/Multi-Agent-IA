# Studio IA 1.2.3 · Windows 11 x64

Version pilote pour un compte Windows. Les modèles sont exécutés sur le PC. Les canaux publics transmettent les questions et les réponses au navigateur ou à Meta. Ne publier que des documents destinés aux visiteurs de chaque canal.

## Diagnostic du chat derrière un tunnel

La version 1.2.3 ouvre le flux SSE dès la réception de la demande, puis indique l’étape et le temps écoulé toutes les cinq secondes. Les passages privés ne sont pas diffusés et la réponse attend toujours la validation des sources. Une salutation précédente est retirée de la recherche. Sur erreur, relever la référence affichée et consulter **IA & GPU → Diagnostic des demandes IA**. Les erreurs de transport et les statuts HTTP du proxy sont distingués des erreurs du moteur. Le suivi ne rend pas le calcul plus rapide. Un serveur intermédiaire configuré pour mettre les réponses en tampon peut retarder les mises à jour.

## Démarrage et mise à jour

La version 1.2.2 ne lit et ne crée plus session.bin. Le raccourci signale directement au serveur déjà ouvert dans la session Windows de rouvrir sa console. Un lancement depuis un autre dossier rouvre également cette instance. Pour changer de dossier ou de version, arrêter le serveur en cours avant de lancer le suivant. Si une ancienne version bloque le démarrage, désactiver son lancement automatique dans le Gestionnaire des tâches, redémarrer Windows puis lancer la nouvelle installation. Réactiver ensuite le démarrage dans Système & données si souhaité. Ne pas créer de fichier session.bin manuellement.

Le test Windows app/check_cpu.py vérifie le signal de app/instance.py depuis le même profil et un second dossier avec espaces, puis l’arrêt. Les poids et les données restent séparés.

## Afficher le chat à la racine du domaine

Dans **Paramètres → Web & tunnel**, saisir l’origine publique HTTPS sans chemin et choisir un **Agent public d’accueil** actif. Enregistrer puis confirmer la publication. Ce choix est désactivé par défaut. Toute personne ayant accès au domaine pourra interroger cet agent sans clé. Choisir **Aucun** pour retirer cet accès. Les liens individuels sont indépendants et doivent être révoqués séparément. Un lien invalide ne donne pas accès à un autre agent.

Pour Cloudflare Tunnel, publier le nom d’hôte entier sans filtre de chemin vers HTTP sur 127.0.0.1:8765 (port public par défaut). Vérifier /health puis /. Aucun fichier à installer chez l’hébergeur et aucun widget requis pour cette page. Ne jamais publier le port privé 8766. Sur le PC, tester http://127.0.0.1:8765/ pour voir le même chat public.

## Créer son premier agent commercial

1. Avant la mise à jour, créer une sauvegarde depuis Système & données, arrêter le serveur et installer dans le même dossier. Les tables supplémentaires sont créées au démarrage. Les choix enregistrés et les index existants sont conservés.
2. Dans **Créer un agent**, cliquer sur **Commercial & marketing**, **Support client** ou **Formation** pour préremplir la fiche. Chaque profil se modifie avant enregistrement. Sur un agent existant, un profil remplace certains champs du formulaire. Vérifier la mission, le public, la consigne, le ton, le format, les questions suggérées et le nombre d’échanges mémorisés.
3. Pour un agent commercial, décrire le secteur, l’offre, les règles de prix et le public visé. Importer ensemble plusieurs PDF, DOCX ou autres fichiers puis une page HTTPS par ligne. Les contenus web publics sont copiés à l’import et relus avec **Actualiser la page**. Une URL importe une seule page HTML statique de 4 Mo maximum. Pas de connexion, d’exécution JavaScript ni d’exploration des liens. Importer les PDF comme fichiers. Éviter les URL signées, privées ou contenant des secrets.
4. Tester par exemple « Propose une campagne pour un nouveau produit », puis « Adapte cette campagne à un public étudiant ». La création de contenus autorise des idées sans source documentaire. Pour une politique documentaire stricte, désactiver la création de contenus et la culture générale. Ne pas prendre une suggestion pour un tarif, une promesse commerciale ou un engagement contractuel. L’assistant prépare du texte et ne publie aucune campagne.
5. **Ouvrir le chat sur ce PC** donne accès aux agents actifs sans clé API, par défaut sur http://127.0.0.1:8766/chat. Ce port est destiné au seul PC, accessible aux autres utilisateurs locaux. Ne jamais le publier. Le navigateur conserve localement jusqu’à 20 discussions de 80 messages par agent et lien. La mémoire envoyée au moteur est limitée à 0–6 échanges récents, raccourcis selon la fenêtre disponible. Les réponses validées sont découpées en événements SSE. Effacer les conversations sur les postes partagés.
6. **Lien web** crée un accès révocable limité à l’agent sélectionné. Enregistrer dans Web & tunnel une origine publique HTTPS dédiée, servie à la racine et dirigée vers le seul port public (8765 par défaut). Copier le lien complet, y compris son fragment. Utilisable sur mobile via HTTPS. Les clés de widget sont indépendantes. Toute personne disposant du lien peut consulter les réponses de l’agent. Aucun contrôle d’identité individuel. Pour un contenu privé, ajouter une authentification en amont.
7. **Lien WhatsApp** génère un lien wa.me avec message prérempli. Dans WhatsApp, renseigner le numéro international en chiffres seuls, distinct du Phone Number ID, puis configurer Meta et le webhook. Le client envoie le message Agent prérempli sans le modifier. Une seule conversation WhatsApp par numéro, le dernier lien envoyé choisit le service. La session est propre à l’expéditeur et expire après 24 h d’inactivité. Envoyer /reset pour revenir à l’agent par défaut. Après expiration ou révocation, les messages sans code vont à l’agent par défaut s’il est configuré. Réserver ce rôle à un agent d’accueil public.

## Architecture et arborescence

```text
.github/workflows/windows.yml
.gitignore
README.md
requirements.txt
app/
  instance.py       signal Windows pour rouvrir la console active
  main.py           console privée, cycle de vie et sauvegarde
  db.py             modèles Pydantic, SQLite et protection DPAPI
  schema.sql        tables et contraintes
  hardware.py       DXGI, pilotes et choix du palier
  engine.py         téléchargement et deux processus llama-server
  catalog.json      URL publiques, empreintes et tailles
  rag.py            recherche cosinus et validation des preuves
  ingest.py         file d’indexation et extraction
  pages.py          import des pages HTML publiques
  chat.html         discussion privée et partagée
  chat.js           historique et flux SSE
  channels.py       HTTP public et file de livraison
  admin.html        page de la console
  admin.js          commandes et contrôles
  widget.js         intégration publique
  check_cpu.py      essai réel sur machine de validation
  Studio.exe        généré par NSIS
  runtime/          Python embarqué et dépendances générées
  engines/          archives et moteurs vérifiés au lancement
build/
  launcher.nsi
  setup.nsi
  build.py
tests/
  test_studio.py
models/             GGUF et téléchargements .part
data/
  studio.db         WAL et SHM pendant le fonctionnement
  documents/        noms internes aléatoires
  tessdata/         OCR anglais et français à la demande
  logs/engine.log
  backups/
```

Le build génère aussi python-embed.zip et Studio-Setup.exe à la racine. La session crée configured après installation des modèles, location.txt si le profil change et startup.log en cas d’erreur. Seuls les sources et les tests sont versionnés. L'installation crée app, models et data sous le répertoire choisi, par défaut %LOCALAPPDATA%\\StudioIA.

### Schéma relationnel

Le DDL exécutable se trouve dans [app/schema.sql](app/schema.sql). Une seule instance de l'application par session Windows.

| Table | Identité et contenu | Règle |
| --- | --- | --- |
| settings | id = 1, payload | Configuration JSON chiffrée par DPAPI utilisateur |
| agents | id, config, widget | Configuration par agent et clé de publication révocable unique |
| documents | id, agent_id, name, ocr, state, error | Suppression en cascade depuis agents |
| chunks | agent_id, doc_id, seq, section, body, embedding, vector | Clé composée, référence au couple agent et document, SHA du modèle et vecteur float32 normalisé |
| pages | doc_id, url | Origine du texte web |
| links | agent_id, channel, token | Liens web et WhatsApp révocables |
| wa_sessions | peer, token, ts, context | Session par expéditeur pour le numéro partagé |
| messages | id, agent_id, payload, state, ts | Une ligne par identifiant Meta, contenu DPAPI effacé après traitement |
| events | ts, kind, detail | Journal structuré, expiration horaire suivant la rétention réglée |

La recherche filtre d'abord l'agent et la version d'embedding en SQL. NumPy calcule le produit scalaire sur ces vecteurs uniquement. Le coût est linéaire avec le volume de l'agent. Ce choix permet de réindexer et de supprimer les vecteurs dans la même transaction SQLite. Un changement d'embeddings rend les anciens passages inéligibles jusqu'à réindexation.

### Sécurité et limites

- La console utilise un port aléatoire sur la boucle locale. Elle exige un jeton aléatoire fourni dans le fragment de l'URL puis dans un en-tête. Ne jamais transmettre ce lien ou le profil utilisateur. La console s'ouvre dans une fenêtre Edge ou dans le navigateur par défaut. Fermer la fenêtre laisse le serveur actif.
- L'API publique est un autre serveur, sans administration. Publier uniquement son port via un proxy HTTPS. Désactiver les journaux de requêtes contenant le Verify Token. Les clés de widget et Origin sont des contrôles de publication, pas des identifiants privés. Un client HTTP peut fabriquer Origin. Pour des données privées, ajouter une authentification en amont et un contrôle d'accès par utilisateur.
- Les salutations courantes sont locales et immédiates. Pour une question documentaire, le modèle sélectionne au plus deux passages, puis rédige une réponse. Le serveur ajoute les références vérifiées. Les passages bruts restent accessibles dans le volet d’inspection de la console. La reformulation peut être inexacte malgré des citations valides.
- L’option **Autoriser la culture générale** est activée par défaut, y compris sur les anciens agents. Sans preuve pertinente, les réponses générales portent la mention « Culture générale · IA locale ». Elles ne sont pas vérifiées en ligne. Le filtrage des questions internes est heuristique. Pour une politique strictement documentaire, décocher cette option et enregistrer. Les salutations restent disponibles. La consigne par défaut de la version 1.0 est remplacée à la lecture. Les consignes personnalisées restent inchangées.
- Le catalogue est une source de confiance pour les exécutables. Vérifier les empreintes indépendamment avant tout changement. SHA-256 est contrôlé avant installation et les téléchargements interrompus reprennent par requête Range si le serveur le permet. Les pilotes restent à fournir par Windows ou le constructeur.
- DPAPI protège la configuration et le contenu des messages en attente. Les documents, les vecteurs, les prompts, les sauvegardes et les journaux techniques peuvent contenir des données en clair. Utiliser un compte dédié, un disque chiffré et des permissions NTFS privées. Le journal des événements expire, le fichier de diagnostic du moteur est à surveiller séparément. Les identifiants de déduplication sont conservés. Le chat garde son historique dans le navigateur. Le contexte WhatsApp des liens est chiffré par DPAPI dans wa_sessions.
- Le moteur écoute uniquement sur la boucle locale avec une clé de processus. Les téléchargements de composants nécessitent Internet. L’inférence fonctionne ensuite hors ligne. WhatsApp, le tunnel et les tests externes nécessitent Internet.
- Les dépendances tierces, notamment PyMuPDF et les poids Qwen, ont leurs propres conditions de licence. Examiner ces conditions, les mises à jour de sécurité et la signature de code avant redistribution. L’installateur produit par ce dépôt est non signé.

## Installation et mise en service

1. Dans GitHub Actions, ouvrir une exécution Windows x64, récupérer l'artefact Studio-Windows-x64, décompresser et lancer l'installateur. Utiliser un répertoire dédié accessible en écriture. Fermer une instance précédente avec **Arrêter le serveur** avant mise à jour.
2. Ouvrir **Paramètres → IA & GPU**. Sélectionner le chemin des modèles et cliquer sur **Enregistrer et installer**. Le bouton déclenche le téléchargement automatique et le contrôle des fichiers. Les ouvertures suivantes vérifient le cache. Patienter jusqu’à **Prêt**, puis utiliser **Tester le modèle**. Un port occupé, un pilote absent ou un incident réseau apparaît dans l’état ou les journaux.
3. Créer un agent, enregistrer sa configuration puis importer un fichier. Formats PDF, DOCX, Markdown, TXT et CSV. Texte UTF-8, 50 Mio maximum, 2 000 pages PDF et 20 000 passages par fichier. Pour un scan, cocher OCR avant l'import. L’OCR est essayé sur les pages pauvres en texte. Les tableaux DOCX et les lignes CSV sont repérés individuellement. L'indexation CPU découpe les sections par fenêtres de 620 caractères avec 100 de recouvrement.
4. Attendre l'état ready et essayer une question présente, une question absente et une demande de divulgation. Inspecter scores et passages. Dupliquer un agent copie son paramétrage sans documents ni clé. Un agent désactivé refuse les consultations.
5. Dans **Système & données**, choisir le démarrage à l’ouverture de session pour le fonctionnement en arrière-plan. Ce mode dépend de la session Windows. Redémarrer l’application après modification des ports. Le chemin du moteur est une URL HTTP locale avec deux ports consécutifs disponibles, réservés à la génération et aux embeddings.

| VRAM de la carte principale | Modèle Q4 par défaut | Contexte plafond initial |
| --- | --- | --- |
| CPU ou moins de 6 Gio | Qwen2.5 1,5B | 3 072 |
| 6 à moins de 12 Gio | Qwen2.5 3B | 4 096 |
| 12 à moins de 24 Gio | Qwen2.5 7B | 8 192 |
| 24 Gio et plus | Qwen2.5 14B | 32 768 |

DXGI estime le budget disponible par processus. Une carte NVIDIA unique peut fournir la mémoire libre via nvidia-smi. La détection des bibliothèques indique une compatibilité potentielle. La répartition effective entre cartes est celle du moteur. Le mode automatique préfère CUDA sur NVIDIA et Vulkan sur AMD et Intel. ROCm et SYCL sont sélectionnables. L'archive CUDA comporte aussi ses bibliothèques. En cas d'échec du moteur accéléré, le repli réduit le contexte et recharge le même modèle sur CPU. Prévoir assez de RAM ou choisir un modèle plus petit. Le profil CPU initial télécharge environ 1,16 Go et limite la génération à une requête à la fois. L'indexation utilise Nomic sur CPU par défaut. Mesurer la pertinence en français avant publication.

### Web et WhatsApp

- Le bouton **Copier la configuration Caddy** génère un bloc pour un proxy Caddy local à partir de l’origine HTTPS enregistrée. Configurer un tunnel ou reverse proxy HTTPS vers la cible locale indiquée par **Web & tunnel**. Renseigner son URL publique sans barre finale. Désactiver la mise en tampon des réponses SSE et prévoir un délai adapté à l'inférence CPU. Tester GET /health. La terminaison TLS et le DNS sont gérés par l'opérateur.
- Pour distinguer les visiteurs derrière un proxy, faire remplacer X-Real-IP par celui-ci avec l'IP réelle et activer la confiance dans cet en-tête uniquement si le proxy local en garantit la provenance. Par défaut la limite porte sur l'adresse de connexion directe.
- Activer les widgets. Sur la fiche agent, enregistrer les origines HTTPS exactes, une par ligne, sans chemin ni barre finale. Générer une clé et copier le script dans le site. Le widget POSTe sur /chat/{clé}. Les événements SSE découpent uniquement la réponse validée, une fois la sélection terminée. Vérifier le blocage depuis une autre origine et tester la révocation.
- Configurer les deux identifiants Meta, le jeton d'accès, le secret d'application, le jeton de vérification et l'agent. Une ligne WhatsApp par profil, partagée entre les agents. Enregistrer puis tester la connexion. Le bouton de test du webhook envoie le jeton de vérification à l'URL publique configurée. Vérifier cette URL auparavant.
- Dans Meta, déclarer le chemin /webhook avec le même jeton et souscrire aux messages. GET vérifie le challenge. POST valide le HMAC SHA-256 du corps brut et filtre le compte et le numéro. Les textes seuls sont traités. L'accusé 200 suit l'enregistrement durable. La file prépare la réponse et appelle Graph. Un envoi interrompu à l'état sending devient uncertain au redémarrage. Contrôler ce cas manuellement pour éviter un double envoi.
- Sauvegarder sous **Système & données**. Suspendre les modifications pendant l'export. Pour restaurer, arrêter le serveur, conserver une copie de l'ancien dossier, extraire la base et documents dans un dossier vide puis ajuster location.txt avec le chemin absolu UTF-8 sous le même compte et sur le même poste. Ne pas restaurer une file ancienne sans examiner les envois en attente. Le changement de dossier dans l'interface ouvre un profil vide. Les poids restent séparés. Une désinstallation conserve les données et les modèles.

## Tests et construction par étape

Dans PowerShell depuis la racine avec Python 3.12 x64, Node pour les contrôles JS et NSIS 3 pour le paquet. Utiliser un clone propre pour compiler. Les tests automatisés isolent leur base temporaire, simulent Graph et les réponses du modèle. Sous Linux, installer aussi cryptography pour le substitut de test. La protection en exploitation requiert Windows.

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m unittest discover -s tests -v
node --check app/admin.js
node --check app/widget.js
node --check app/chat.js
.venv\Scripts\python.exe build/build.py
app\runtime\python.exe app\main.py --check
Get-FileHash .\Studio-Setup.exe -Algorithm SHA256
```

| Étape | Chemins | Vérification depuis la racine avec l'environnement actif |
| --- | --- | --- |
| 1 | app/main.py, app/db.py, app/schema.sql, app/hardware.py, app/rag.py | python -m unittest discover -s tests -v puis python app/main.py --check sur Windows |
| 2 | app/pages.py | python -m unittest discover -s tests -k html_sources |
| 3 | app/chat.html, app/chat.js | node --check app/chat.js et python -m unittest discover -s tests -k links |
| 2 | app/ingest.py | python -m unittest discover -s tests -k extract puis répéter avec -k isolation |
| 3 | app/channels.py, app/widget.js | python -m unittest discover -s tests -k webhook puis -k widget et node --check app/widget.js |
| 4 | app/admin.html, app/admin.js | node --check app/admin.js puis python app/main.py et créer un agent dans la console |
| 4 | app/engine.py, app/catalog.json, app/check_cpu.py | python -m json.tool app/catalog.json puis python -m unittest discover -s tests -k reprise et app\\runtime\\python.exe app\\check_cpu.py sur poste de test |
| 5 | build/build.py, build/setup.nsi, build/launcher.nsi, requirements.txt | python build/build.py puis app\\runtime\\python.exe app\\main.py --check |
| 5 | tests/test_studio.py, .github/workflows/windows.yml | python -m unittest discover -s tests -v puis exécution Windows x64 sur GitHub Actions |
| 5 | .gitignore, README.md | git status --ignored et aperçu Markdown du dépôt |

Le test CPU réel télécharge temporairement le petit modèle et les embeddings et conserve le moteur dans app/engines. Utiliser des ports libres. Valider séparément l'installation sur Windows 11, la reprise sur un réseau interrompu, l'OCR d'un scan représentatif, les pilotes, une saturation VRAM contrôlée et un aller-retour Meta avec un numéro de test avant une mise en production.
