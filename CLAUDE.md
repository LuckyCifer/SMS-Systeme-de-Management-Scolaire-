# CLAUDE.md — SMS (School Management System)

> Ce fichier est lu automatiquement par Claude Code à chaque nouvelle session.
> Il contient tout le contexte nécessaire pour reprendre le travail sans historique.

---

## 1. VUE D'ENSEMBLE DU PROJET

**Nom complet :** Système de Management Scolaire (SMS)
**Type :** Application web full stack de gestion d'établissements scolaires (primaire, secondaire, supérieur), plusieurs écoles dans une même instance
**Contexte :** Projet développé par Yemeya Luc (LuckyCifer) à Yaoundé, Cameroun. Soutenance de licence passée (10/09/2026).
**Phase actuelle :** finir le développement → tests → déploiement
**Dépôt GitHub :** github.com/LuckyCifer/SMS-Systeme-de-Management-Scolaire-

---

## 2. STACK TECHNIQUE

### Backend
- **Framework :** Django 5.2 + Django REST Framework
- **Authentification :** SimpleJWT (access 24 h, refresh 30 j)
- **Base de données :** MySQL 8 (conteneur Docker) via mysqlclient
- **Documentation API :** drf-spectacular — Swagger sur `/api/docs/`
- **Python :** 3.11 (IMPORTANT : ne pas utiliser Python 3.14, incompatible avec Django)

### Frontend
- **Framework :** React 18 + Vite 7
- **UI :** styles maison (classes `sms-*`, `frontend/src/styles/custom.css`), icônes Font Awesome
- **Palette de couleurs ACERFI :** `#1F3864` (bleu foncé), `#2E74B5` (bleu moyen), `#D6E4F0` (bleu clair)
- **HTTP Client :** Axios avec intercepteurs JWT (`services/api.js`)
- **État global :** contexte React (`context/AppContext.jsx` : utilisateur, langue, thème, année active)

### Base de données
- **Nom de la base :** `sms`
- **Encodage :** utf8mb4 / utf8mb4_unicode_ci
- **Accès depuis l'hôte :** `127.0.0.1:3309`, utilisateur `root`, mot de passe `smsroot` (conteneur `db` ; port 3306 dans le réseau Docker)
- ⚠️ Quelques tables importées depuis l'ancienne base (MySQL 9) sont en `utf8mb4_0900_ai_ci`. Une clé étrangère entre colonnes de collations différentes échoue (erreur 3780) : voir la migration 0022 pour la méthode de correction.

---

## 3. STRUCTURE DU PROJET

```
Projet SMS/
├── docker-compose.yml         # db (MySQL 8) + backend (Django) + frontend (Vite)
├── DOCKER.md                  # Notice d'installation pour les testeurs
├── docker/mysql-init/         # Dump SQL importé au 1er démarrage (*.sql ignorés par git)
├── backend/
│   ├── api/
│   │   ├── models.py          # Tous les modèles
│   │   ├── serializers.py     # Serializers DRF
│   │   ├── views.py           # ViewSets
│   │   ├── urls.py            # Routes API
│   │   ├── mixins.py          # Isolation par établissement (voir §7)
│   │   ├── permissions.py     # Droits d'écriture par rôle (miroir de roles.js)
│   │   ├── notes.py           # SEUL endroit des calculs de notes (voir §8)
│   │   ├── vie_scolaire.py    # Appel journalier, absences du jour, alertes (voir §8.3)
│   │   ├── horaires.py        # Pauses de l'emploi du temps : aucun cours ne les chevauche (§8.4)
│   │   ├── reinscription.py   # Réinscription d'une année sur la suivante, avec facturation (§8.5)
│   │   ├── deduction_classes.py # Déduction niveau/série depuis le libellé d'une classe
│   │   ├── utils.py           # get_client_ip, log_action, moyenne_ponderee
│   │   ├── tests/             # Tests (package) — PAS de fichier tests.py à côté
│   │   └── management/commands/ # Commandes (seeds, déductions, rattachements)
│   ├── sms_backend/           # Config Django (settings, urls, wsgi)
│   └── manage.py
├── frontend/
│   └── src/
│       ├── components/        # Composants réutilisables (CrudTable, GrilleCoefficients…)
│       ├── pages/             # Pages par module
│       ├── layouts/           # Navbar (sélecteur d'école), Sidebar
│       ├── routes/AppRoutes.jsx # Routes (le tableau de bord est `/`, pas `/dashboard`)
│       ├── services/          # api.js, endpoints.js, pdfService.js (bulletins PDF…)
│       ├── context/           # AppContext
│       ├── hooks/             # useApi, useEtablissement (école connectée)
│       ├── i18n/              # fr.js, en.js
│       └── utils/             # roles.js, etabLabels.js, notes.js
└── CLAUDE.md                  # Ce fichier
```

---

## 4. MODÈLE DE DONNÉES

« École » = rattaché à un établissement : champ `etablissement`, ou relation indiquée entre parenthèses. « Commun » = partagé par toutes les écoles (référentiel national ou technique).

### 4.1 Référentiels et structure
| Modèle | Table | Portée | Description |
|---|---|---|---|
| `Etablissement` | `etablissement` | — | Écoles : `type_etab` (PRIMAIRE / SECONDAIRE / SUPERIEUR), `systeme` (FRANCOPHONE / ANGLOPHONE / BILINGUE), statut, agrément, `devise` (imprimée sur les certificats et PDF), `section` (secondaire seulement : GENERAL / TECHNIQUE / GENERAL_TECHNIQUE, choisie à la création ; elle filtre les niveaux proposés pour les classes, migration 0036), `bulletin_primaire` (primaire seulement : CARNET_MENSUEL par défaut ou COMPETENCES, migration 0045, voir §8). Certificat de scolarité : modèle propre au primaire (bilingue selon `systeme`, `pdfService.generateCertificatScolarite`) |
| `NiveauScolaire` | `niveau_scolaire` | Commun | Niveaux nationaux (6EME_FR, 1ERE_FR, LS_EN, CM2_FR, L1_SUP…). Primaire (migration 0039) : maternelle PS/MS/GS_FR et N1/N2_EN, puis SIL, CP… CM2 et Class 1 à 6 ; codes historiques conservés (`CP1_FR` = SIL, `CP2_FR` = CP, `G1_EN` = Class 1) |
| `Annee` | `annee` | Commun | Années scolaires (`code_annee`, ex. 2025-2026) |
| `Periode` | `periode` | Commun par type | Trimestres / semestres ; une séquence a un `periode_parent` (son trimestre) |
| `Jour`, `Langue`, `Module`, `Mention`, `Rapport`, `TypeEtab` | … | Commun | Tables de référence |
| `Matiere`, `TypeEvaluation` | … | Commun par type | Matières, types d'évaluation (pondération %) |
| `Batiment`, `Salle` | … | École | Bâtiments, salles |
| `Departement`, `Specialite`, `Faculte` | … | École | Filières, options, facultés. Fiche élève : filière / spécialité au supérieur seulement (`showFiliereEleve`) ; avant le bac, niveau et série viennent de la classe |
| `Cycle`, `Niveau` | … | École | Cycles et niveaux internes (ancienne structure, liés aux pensions) |
| `Classe` | `classe` | École | Classe : `niveau_scolaire`, `serie` (voir §8), `systeme` (si école bilingue), `titulaire` (primaire : maître titulaire, migration 0038) |

### 4.2 Acteurs
| Modèle | Portée | Description |
|---|---|---|
| `Etudiant` | École | Élèves / étudiants (`mle_etudiant`) |
| `Enseignant`, `Personnel` | École | Enseignants, personnel |
| `Utilisateur` | École | Comptes : `login`, `role`, `etablissement` (vide pour SUPER_ADMIN) |
| `Tuteur` / `EtudiantTuteur` | École / (élève) | Parents et liaison élève-parent |

### 4.3 Scolarité et finances
| Modèle | Portée | Description |
|---|---|---|
| `Pension`, `Frais` | École | Pensions (scolarité, APEE…) et frais |
| `Tranche` | (pension) | Tranches de paiement |
| `Inscription`, `Paiement`, `Moratoire`, `Facture` | École | Inscriptions, paiements, échéanciers, factures |
| `Inscription.code_cycle` | (cycle de l'école) | Supérieur : cycle choisi à l'inscription (BTS, Licence, Master…, modèle `Cycle`). Il doit accueillir la classe (`api/cycles.py`) : celui de la classe (classe → `Niveau` interne → cycle), ou une Licence en accès direct dans les niveaux qui la précèdent (le BTS n'est pas obligatoire ; cas rare). À défaut, il est déduit de la classe ; à la réinscription, l'étudiant garde son cycle si la nouvelle classe l'accueille. Le formulaire ne propose que les classes que le cycle accueille (`/api/classes/?code_cycle=`). Pas de cycle BTS dans une université publique (`statut` PUBLIC). Vide au primaire et au secondaire (migration 0034) |
| `FraisInscription`, `FactureDetail` | (inscription, facture) | Détails |
| `PaiementSalaire`, `RapportFinancier` | École | Salaires, rapports financiers |

### 4.4 Pédagogie et notes
| Modèle | Portée | Description |
|---|---|---|
| `Cours` | École | Matière × classe × année ; `semestre` = S1/S2 au supérieur, `AN` (année entière) au primaire et au secondaire ; `credits` et `note_elim` (supérieur) |
| `CoefficientMatiere` | École | Grille des coefficients (primaire / secondaire) : année × niveau × série × matière |
| `UniteEnseignement` | École | Supérieur : UE d'une classe pour un semestre (code, libellé, ordre) ; ses ECUE sont les cours qui la désignent (`Cours.ue`), ses crédits la somme des leurs (migration 0041). Page `/unites-enseignement` |
| `Evaluation` | École | Notes /20 ; au primaire, `appreciation` (A+/A/ECA/NA) déduite automatiquement |
| `FicheNotes` / `FicheNotesDetail` | École / (fiche) | Fiches de notes des enseignants |
| `Planning`, `Seance`, `Absence` | (cours) / École / (élève) | Emploi du temps, séances, absences |
| `PauseHoraire` | École | Pauses de l'emploi du temps (récréations, déjeuner) ; voir §8.4 |
| `RapportCours`, `Qualification` | (classe) / (enseignant) | Rapports de cours, qualifications |

### 4.5 Examens, décisions et documents
| Modèle | Portée | Description |
|---|---|---|
| `Examen`, `Epreuve`, `Convocation` | École / École / (élève) | Examens (dont nomenclature des examens officiels : CEP, BEPC, Bac, GCE…) |
| `Decision` | École | Décisions de fin d'année (générables automatiquement, voir §8) |
| `Diplome`, `CarteEtudiant`, `Stage`, `LettreAdmission`, `BadgeAcces`, `DocumentGenere` | École ou (élève) | Documents |
| `RapportStatistique`, `RapportAssiduite` | École | Rapports |
| `AuditLog` | École | Journal d'audit (voir §9) |

`UniteEnseignement` a été supprimé (migration 0019) ; le coefficient est dans `CoefficientMatiere`.

---

## 5. RÔLES ET PERMISSIONS

### 5.1 Rôles (`Utilisateur.ROLE_CHOICES`)
`SUPER_ADMIN`, `ADMIN` (proviseur / directeur), `SCOLARITE`, `ENSEIGNANT`, `COMPTABLE` (économe), `ETUDIANT`, `DIRECTION`, `CENSEUR`, `SURVEILLANT_GENERAL`, `APEE`.

### 5.2 Règle critique : une école à la fois
- Chaque compte (ADMIN, SCOLARITE, CENSEUR…) est lié à **une seule école** et ne voit que ses données.
- Seul le **SUPER_ADMIN** navigue d'une école à l'autre, **une à la fois**, avec le sélecteur d'école du bandeau (`layouts/Navbar.jsx` → `connectToEtab()`, puis rechargement de `/`).
- Le type d'établissement (primaire / secondaire / supérieur), qui pilote libellés et pages (`utils/etabLabels.js`), se déduit **toujours** de l'école connectée. Il n'existe plus de sélecteur ni d'en-tête « type » (l'ancien `X-Type-Etab` est supprimé).

### 5.3 Permissions
- **Pages visibles** : `frontend/src/utils/roles.js` (`ROLE_PERMISSIONS`). ADMIN et SUPER_ADMIN voient tout ; la page `coefficients` est ouverte à SCOLARITE et CENSEUR.
- **Écriture côté serveur** : `backend/api/permissions.py` (`ROLE_WRITE_PERMISSIONS`). Les deux fichiers doivent rester synchronisés.
- **Règles spécifiques** :
  - générer les décisions, modifier les coefficients, valider / rouvrir une fiche de notes, clôturer / rouvrir une période : SUPER_ADMIN, ADMIN, SCOLARITE, CENSEUR (`ROLES_GESTION_NOTES` dans views.py) ;
  - journal d'audit : ADMIN, SUPER_ADMIN ;
  - années scolaires (création, modification, passage d'année) : SUPER_ADMIN seul, car elles sont communes à toutes les écoles ;
  - réinscription : SUPER_ADMIN, ADMIN, SCOLARITE (`ROLES_REINSCRIPTION`) ;
  - un ENSEIGNANT ne voit que ses propres matières, classes, fiches et séances (`scope_queryset_to_enseignant*`) ; lien compte ↔ fiche : `Enseignant.utilisateur`. Au primaire, le maître titulaire d'une classe y a toutes les matières (`classes_titulaire`, `enseigne_dans_classe`) ; désigner un titulaire lui attribue les cours de la classe sans enseignant ou tenus par l'ancien titulaire ;
  - un ÉTUDIANT ne voit que ses propres données : lien compte ↔ fiche `Etudiant.utilisateur` (champ « Compte de connexion » de la fiche élève ; à défaut, login = matricule). Dans `SMSBaseViewSet`, `etudiant_lookup` donne le chemin vers l'élève et `interdit_etudiant` refuse les données du personnel (salaires, personnel, fiches de notes…). Un compte élève non relié ne voit rien : la page Utilisateurs relie le compte à sa fiche (champ « Fiche de l'élève », `mle_etudiant` de `UtilisateurCreateSerializer`, vérifié par `UtilisateurViewSet._fiche_eleve` : même école, une fiche par compte) et signale les comptes « Non relié ».
- **Actions de détail** (`@action(detail=True)`) : toujours commencer par `self.get_object()`, qui applique école et périmètre. Un filtre direct sur `pk` contourne l'isolation.

---

## 6. AUTHENTIFICATION JWT

- Connexion de l'application : `POST /api/auth/sms-login/` (`login`, `password`) → `access` + `refresh` + profil (rôle, école, type).
- `POST /api/auth/refresh/`, `/api/auth/verify/`, `/api/auth/sms-logout/` (blacklist du refresh).
- Axios ajoute `Authorization: Bearer <access>` et `X-Etablissement-Id` (école connectée, lu dans `localStorage.sms_etab`). Sur une erreur 401, il tente un refresh, puis renvoie vers `/login`.
- Si les erreurs 401 persistent : vider le localStorage et se reconnecter.
- **Tentatives** : 5 échecs sur un identifiant ou 20 depuis une adresse bloquent la connexion 15 minutes (429, `SmsLoginView`). Compteurs dans le cache Django en base (`CACHES`, table `sms_cache`, créée par `docker-entrypoint.sh`).
- **Adresse de l'API** côté frontend : `BASE_URL` de `services/api.js` (vide = même serveur que la page) ; les appels hors axios (exports) utilisent `BASE_URL` et `enTetesAuth()`.

---

## 7. ISOLATION PAR ÉTABLISSEMENT (`api/mixins.py`)

- **École courante** = `trusted_etablissement_header(request)` :
  - SUPER_ADMIN : `X-Etablissement-Id` s'il est valide, sinon la première école active ;
  - autres rôles : toujours leur école en base, l'en-tête est ignoré (protection IDOR).
- `EtablissementFilterMixin` (modèles avec un champ `etablissement`) :
  - filtre sur l'école courante, refus par défaut si elle est indéterminée ;
  - impose l'école à la création **et** à la modification (impossible de « déplacer » une donnée vers une autre école).
- `EtablissementParRelationMixin` (modèles sans ce champ) : `etablissement_lookups = ('mle_etudiant__etablissement', …)`, avec le même filtrage, et refus d'écrire une donnée d'une autre école.
- `type_etab_courant(request)` donne le type de l'école courante.
- **Tout nouveau ViewSet de données d'école doit utiliser l'un de ces deux mixins.** Les tests `tests/test_ecole_courante.py` et `test_isolation.py` couvrent ces règles.

---

## 8. NOTES, COEFFICIENTS ET DÉLIBÉRATIONS (`api/notes.py`)

`notes.py` est la seule source de calcul. Le frontend affiche ses résultats sans rien recalculer.

- **Endpoint unique** : `GET /api/evaluations/moyennes/?code_classe=…&code_periode=…` (ou `&code_annee=…` pour le bilan annuel ; `&mle_etudiant=…` en option). Il renvoie, par élève : moyennes par matière, poids, moyenne générale, rang (ex-aequo 1, 2, 2, 4), effectif, moyenne de classe, mention et appréciation.
- **Poids d'une matière** :
  - primaire / secondaire : coefficient de la grille `CoefficientMatiere`, selon le niveau et la série de la classe ;
  - supérieur : `Cours.credits` ;
  - une matière sans poids compte 1 et est signalée (`poids_defaut`) ;
  - une matière non composée compte 0.
- **Séries** (`Classe.serie`, `notes.NIVEAUX_AVEC_SERIE`) :
  - 4ème et 3ème : la troisième langue (ALLEMAND, ESPAGNOL, LATIN, CHINOIS) ;
  - 2nde, 1ère et Tle : A, C, D, E, TI ;
  - Lower et Upper Sixth : ARTS, SCIENCE ;
  - enseignement technique industriel (niveaux `1AN_TECH` à `4AN_TECH` jusqu'au CAP, puis `2NDE_TECH`, `1ERE_TECH`, `TLE_TECH`, créés par la migration 0033) : spécialité du CAP au premier cycle (ELEC, ELN, MACO, IS, FC, MEB), série du bac technique au second cycle (F2, F3, F4, F5, IS, IB, MEB) ;
  - aucune série en 6ème, en 5ème ni au primaire. Dans « 6ème A », la lettre désigne un groupe, pas une série.
- **Grille des coefficients** : page `/coefficients`. API `/api/coefficients/grille/`, `enregistrer-grille/` et `copier/` (copie d'une année sur l'autre).
- **Primaire** : note /20, avec l'appréciation déduite (< 10 NA, < 15 ECA, < 18 A, ≥ 18 A+) dans `Evaluation.save()` et pour les moyennes.
- **Secondaire** : moyenne d'un trimestre = moyenne de ses séquences. Le bouton « Générer les séquences » de Paramétrage crée les 6 séquences.
- **Primaire** : le carnet est mensuel ; les mois (octobre → juin, la rentrée de septembre comptée en octobre) sont des sous-périodes des trimestres (`notes.generer_mois`, bouton « Générer les mois » de Paramétrage), et la moyenne d'un trimestre est celle de ses mois. Matières du carnet : `PRF_*` (francophone) et `PRE_*` (anglophone), migration 0040 ; Melen et Biyem-Assi gardent leurs anciennes matières `PRI_*`.
- **Primaire, bulletin par compétences** (`Etablissement.bulletin_primaire = COMPETENCES`, modèle du bulletin F.I.B.S) : notes par séquence (2 par trimestre, `notes.generer_sequences(annee, 'PRIMAIRE')`, bouton « Générer les séquences » de Paramétrage pour une telle école), sous-matières `PRC_*` (migration 0045) groupées par compétence, barème = coefficient × 10 (Problèmes /40, total du CP 330). Les trimestres du primaire ont donc deux sortes de sous-périodes : mois et séquences (nommées « Séquence N », `notes.est_sequence`) ; `/api/periodes/` ne montre à une école primaire que celles de son modèle (une école passée aux compétences garde les mois des années sans séquences, et leur bulletin reste le carnet mensuel), et les sous-périodes sans notes ne comptent pas dans la moyenne du trimestre. Mise en place : commande `passer_competences`. Dorcas est au bulletin par compétences depuis le 22/12/2026 (`seed_dorcas_trimestre1`).
- **Délibération** : `POST /api/decisions/generer/` (`code_classe`, `code_annee`, `session`, `seuil`).
  - Pré-bac : ADMIS si la moyenne annuelle atteint le seuil, sinon REDOUBLE.
  - Supérieur : délibération LMD par unité d'enseignement (voir 8.6).
  - Les saisies du jury sont conservées.
- **Bulletins PDF** : `pdfService.generateBulletin(etudiant, resultat, periode, etab, contexte)`, appelé par les pages Notes, Bulletins et Mon dossier. Au secondaire, avec `contexte = { code_classe, code_periode | code_annee }`, bulletin au format officiel camerounais (`generateBulletinSecondaire`) : en-tête bilingue MINESEC, matières par groupes (selon le module) avec notes des séquences ou des trimestres, rang et moyenne de classe par matière, appréciation (`notes.appreciation_bulletin`), discipline, travail, profil de la classe (`moyenne_max`, `moyenne_min`, `taux_reussite`, calculés dans `notes.classer`) et décision du conseil. Au primaire, carnet de notes mensuel au modèle réel du GSB Dorcas (`generateBulletinPrimaire`, A4 portrait, les deux pages du carnet l'une sous l'autre, français ou anglais selon la classe) : une colonne par mois (octobre → juin), chaque matière notée sur son maximum « Sur » = coefficient × 10 (moyenne × Sur / 20), total, moyenne mensuelle, rang, moyenne trimestrielle (FR) ou moyenne de classe, demi-journées d'ouverture et absences (EN, `/api/etudiants/<mle>/assiduite/`) ; appréciation A / ECA / NA et visas par mois ; décision du conseil des maîtres (admis au…, redouble, exclu, groupe, appréciation générale). Le carnet se remplit jusqu'à la période choisie. École au bulletin par compétences : `generateBulletinCompetences`, modèle papier du G.S.B.D (A4 portrait, un bulletin par trimestre ; nom et logo de l'école, « Bulletin de notes <sigle> ») : sous-matières groupées par domaine (étiquettes verticales Communications, Mathématique…) et par compétence (`COMPETENCES_PRIMAIRE`) avec barème ; colonnes : les deux séquences du trimestre (note sur le barème, appréciation A+ / A / ECA / NA) puis le trimestre (note, appréciation, rang dans la matière) ; bilan annuel : les trois trimestres puis l'année ; total, moyenne, résultat, position, absences, prochaine rentrée, signatures des parents, de l'enseignant et du chef d'établissement. Toutes les écoles primaires (Dorcas, Melen, Biyem-Assi) sont à ce modèle depuis le 22/12/2026.

### 8.1 Fiches de notes (saisie des enseignants)
- **Circuit** : BROUILLON (l'enseignant saisit) → `soumettre/` → SOUMIS → `valider/` (censeur / administration) → VALIDE, avec report immédiat des notes dans `Evaluation` (`notes.importer_fiche`). `rouvrir/` ramène la fiche en brouillon pour correction. `importer/` est un ancien alias de `valider/`.
- **Saisie** : `POST /api/fiches-notes/<id>/saisir/` enregistre toute la fiche en une transaction (tout ou rien) ; seuls les élèves inscrits dans la classe sont acceptés.
- **Barème** : la note est saisie sur le barème de la fiche et convertie sur 20 au report (8/10 → 16/20).
- **Absences** : un absent non justifié reçoit 0. Un absent justifié donne une évaluation `dispense=True`, sans note, neutralisée dans la moyenne de l'élève (la matière sort de son total si c'est sa seule évaluation).
- **Année** : déduite de la période ; plus de saisie libre.

### 8.2 Clôture des notes (conseil de classe)
- `ClotureNotes` (classe × période) : `POST /api/clotures-notes/` clôture, `DELETE` rouvre ; bouton dans la page Notes. La clôture d'un trimestre couvre ses séquences.
- Une période close refuse toute création, modification ou suppression (y compris en masse) d'évaluation, toute saisie de fiche et tout report (`notes.verifier_periode_ouverte`).
- Chaque modification de note est tracée dans l'audit avec l'ancienne et la nouvelle valeur.

### 8.3 Vie scolaire (`api/vie_scolaire.py`, page `/vie-scolaire`)
- **Appel par séance** (`/api/seances/<id>/saisir-presences/`) : tout le monde présent par défaut ; retards en minutes (`Absence.retard_minutes`) ; l'émargement (« Signé ») n'est affiché qu'au supérieur ; la justification n'est pas modifiée par un nouvel appel.
- **Appel journalier** (`Appel`, `AppelLigne`) : par classe, matin ou après-midi, statut PRÉSENT / ABSENT / RETARD. API `/api/appels/feuille/` et `enregistrer/`. Un enseignant ne fait l'appel que dans ses classes.
- **Surveillant général** : `/api/vie-scolaire/jour/` (absences et retards du jour, deux sources), `justifier/`, `alertes/` (heures non justifiées de l'année ≥ seuil ; une demi-journée d'appel = 4 h par défaut).

### 8.4 Emploi du temps et pauses (`api/horaires.py`, page `/planning`)
- **Primaire et secondaire (francophone et anglophone) : un seul emploi du temps par classe et par année.** Les cours y sont « Année entière » (`Cours.semestre = 'AN'`, imposé par `CoursSerializer`) ; les trimestres ne servent qu'aux notes. Pas de sélecteur de période dans Planning ni de champ semestre dans Cours. Un ajustement en cours d'année = modifier les créneaux.
- Supérieur : un emploi du temps par semestre (S1 / S2), sélecteur conservé.
- Le planning affiché est filtré par classe (et semestre au supérieur), **et par l'année active du bandeau**.
- Les pauses (`PauseHoraire`, API `/api/pauses/`) sont **en base, par école**, et non plus dans le navigateur. Une pause sans jour vaut pour toute la semaine ; les pauses propres à un jour remplacent celles de la semaine ce jour-là.
- **Aucun cours ne chevauche une pause**, contrôle fait par le serveur dans les deux sens : un créneau posé sur une pause est refusé (`PlanningSerializer`), et une pause posée sur un cours aussi (`PauseHoraireSerializer`, y compris la suppression de la dernière pause d'un jour). Seules les années non clôturées comptent.
- Écriture des pauses : SUPER_ADMIN, ADMIN, SCOLARITE, CENSEUR.

### 8.6 Supérieur : LMD et relevé de notes (`notes.releve_lmd`)
Règles reprises du relevé de notes réel d'ESMATA (BTS 2) et de l'attestation du MINESUP :
- **Calcul** : moyenne d'une UE = moyenne simple de ses ECUE ; moyenne du semestre = moyenne simple de ses UE ; moyenne annuelle = moyenne des semestres. Arrondi au centième, demi supérieur (11,885 → 11,89). Les crédits servent à valider, pas à pondérer.
- **Validation** : règle de passage de l'école, `Etablissement.regle_lmd` (Paramètres de l'établissement, migration 0042) :
  - `COMPENSATION` (par défaut) : une UE est acquise à 10 de moyenne si aucune ECUE n'est sous sa note éliminatoire (`Cours.note_elim`) ; quand la moyenne du semestre atteint 10, toutes ses UE notées sont acquises ;
  - `TOUTES_MATIERES` (ESMATA, migration 0043 ; ISTA et ISLT, migration 0044) : au moins 10 dans chaque ECUE, sans compensation ; une ECUE à 10 valide ses crédits, une UE n'est acquise que si toutes ses ECUE le sont. Après le rattrapage, une matière sous 10 fait redoubler.
  - Capitalisation : une UE acquise l'année précédente dans la même classe reste acquise.
- **Rattrapage** : type d'évaluation « Rattrapage » (supérieur, migration 0043), dont la note remplace celle de la session normale (`TypeEvaluation.remplace`). Délibération de session RATTRAPAGE : ADMIS ou REDOUBLE. La session normale se juge toujours sans les notes de rattrapage (`notes.sans_rattrapage`), même relancée après.
- **Grade et MGP/4** (`GRADES_LMD`) : A+ ≥ 18 (4,0), A ≥ 16 (3,7), B+ ≥ 14 (3,3), B ≥ 13 (3,0), B- ≥ 12 (2,7), C+ ≥ 11 (2,3), C ≥ 10 (2,0), C- ≥ 9 (1,7), D ≥ 8 (1,3), F. La MGP d'un semestre ou de l'année est celle du grade de sa moyenne.
- **Décision** : ADMIS si tous les crédits de l'année sont validés, sinon AJOURNE (session normale) ou REDOUBLE (rattrapage) ; la mention est le grade de la moyenne annuelle.
- **API** : `GET /api/evaluations/releve/?code_classe=&code_annee=[&mle_etudiant=]`. Semestre 1 et 2 = les deux périodes du supérieur de l'année, par date ; numéro du semestre dans le cycle = 2 × (niveau − 1) + 1 ou 2 (Niveau 2 → semestres 3 et 4).
- **Relevé PDF** (`pdfService.generateReleveSuperieur`, via `generateBulletin` au supérieur) : en-tête MINESUP et école, « Cycle de … / Relevé de notes / Transcript », identité (domaine = faculté, mention = département, parcours = spécialité, niveau = cycle + année), UE et ECUE par semestre, synthèse du semestre, bilan et décision du jury.

### 8.5 Passage d'année et réinscription (`api/reinscription.py`, page `/reinscription`)
- **Passage d'année** (Paramétrage, SUPER_ADMIN seul) : clôture l'année EN COURS et crée la suivante, pour toutes les écoles. Il ne touche pas aux élèves.
- **Réinscription** (école par école) : `GET /api/inscriptions/reinscription/?annee_source=&annee_cible=` propose une classe d'arrivée par élève, d'après sa décision (rattrapage prioritaire) :
  - ADMIS → classe du niveau suivant de la même filière (référentiel national avant le bac, niveaux internes au supérieur), la plus proche par sous-système, série, spécialité et groupe ; au supérieur, toujours dans le même département (sinon fin de cycle) ; une classe sans sous-système est compatible avec toutes ;
  - REDOUBLE / AJOURNE → même classe ; EXCLU et fin de cycle → rien ; sans décision → classe suivante suggérée, non cochée ; déjà inscrit → ignoré.
- `POST /api/inscriptions/reinscrire/` (`lignes`, `tarifs`) : une transaction ; crée les inscriptions (cycle déduit au supérieur) et une facture `REI-<école>-<2728>-<n°>` par élève au tarif non nul. Relançable sans doublon.
- **Tarif** : `Frais` de type REINSCRIPTION par école × année × niveau (`niveau_scolaire` ou `code_niveau`, migration 0037). Proposé d'après l'année précédente, à défaut la pension du niveau ; modifiable chaque année. L'inscription (`mt_inscription`) et la facture gardent le montant appliqué.

---

## 9. AUDIT LOG

`log_action()` (utils.py) enregistre chaque action importante dans `AuditLog`, **avec l'école courante** :
`LOGIN_SUCCESS`, `LOGIN_FAILED`, `CREATE`, `UPDATE`, `DELETE`, `BULK_DELETE`, `EXPORT_CSV`, `LOGOUT`.
Un ADMIN ne voit que les traces de son école. Le SUPER_ADMIN voit aussi les traces sans école (connexions échouées de comptes inconnus, anciennes actions).

---

## 10. EXPORT CSV

Les ViewSets principaux exposent une action `GET /api/<ressource>/export-csv/`, qui respecte les filtres de la liste. Elle est implémentée dans views.py avec le module `csv`.

---

## 11. DÉMARRAGE (Docker uniquement — XAMPP n'est plus utilisé)

```bash
# Prérequis : Docker Desktop démarré (« Engine running »)
docker compose up -d            # démarre db + backend + frontend
docker compose up -d --build    # après un changement de Dockerfile / requirements / package.json
docker compose stop             # arrête sans rien perdre
# ⚠️ Ne pas utiliser « docker compose down -v » : le -v efface la base
```
- Application : http://localhost:5173 — API : http://localhost:8000 — Swagger : http://localhost:8000/api/docs/
- Les migrations sont appliquées automatiquement au démarrage du backend (`docker-entrypoint.sh`).
- Commandes Django : `docker compose exec backend python manage.py <commande>`, par exemple :
  - `migrate`, `makemigrations api` ;
  - `test api --noinput` ;
  - `deduire_niveaux_series` : niveaux et séries des classes ; aperçu par défaut, `--appliquer` pour enregistrer ;
  - `rattacher_donnees_ecoles` : rattache à leur école les données sans école ; aperçu par défaut ;
  - `configurer_ltca` : crée et paramètre le Lycée Technique Charles Atangana (sections, 45 salles et 6 ateliers, 45 classes, cours, coefficients, APEE, pauses, comptes `ltca_*`) ; aperçu par défaut, relançable ;
  - `seed_ltca` : données fictives du LTCA au niveau de Mbouda (2025-2026 et 2026-2027 : élèves, enseignants, emplois du temps, séances, notes, paiements, examens…) ; aperçu par défaut, refuse de tourner deux fois ;
  - `supprimer_etablissement CODE…` : supprime une école et toutes ses données, comptes compris (`--donnees-seulement` garde la fiche de l'école) ; aperçu par défaut, `--appliquer` pour supprimer (irréversible : sauvegarder la base avant, dans `backups/`, ignoré par git) ;
  - `grille_primaire [--annee …] [--etab]` : grille des coefficients du primaire (matières du carnet, coefficient = maximum / 10, total 240) et de la maternelle ; complète sans modifier l'existant ; aperçu par défaut ;
  - `seed_dorcas` : paramétrage et données fictives du Groupe Scolaire Bilingue Dorcas (17 classes de PS à CM2 et de Nursery 1 à Class 6, 2025-2026 et 2026-2027 avec réinscription par l'assistant, appel journalier, fiches de notes, finances, CEP / FSLC blancs ; comptes `dor_*`) ; aperçu par défaut, refuse de tourner deux fois ;
  - `completer_notes_superieur --etab CODE [--annee]` : complète les notes fictives d'une école supérieure (types d'évaluation ramenés à « Session normale », notes manquantes autour du niveau de chaque étudiant), puis session normale, rattrapage des ajournés et délibération de rattrapage ; aperçu par défaut, relançable après un changement de règle (appliquée à ESMATA, ISTA et ISLT le 03/11/2026) ;
  - `seed_superieur [--etab ISTA|ISLT]` : données fictives LMD d'ISTA (BTS 1-2 et Licence 3, les 300 étudiants existants inscrits) et d'ISLT (Licence 1-3 en génie informatique et génie civil) : programme UE/ECUE, notes 2025-2026, rattrapage, délibérations, stages, réinscription 2026-2027 par l'assistant, emploi du temps et fiches du semestre 1, paiements, cartes, comptes `ista_ens…`, `islt_ens…` ; aperçu par défaut, refuse de tourner deux fois (appliquée le 03/11/2026) ;
  - `preparer_lmd [--etab] [--deliberer]` : supérieur : semestres (doublons inutilisés retirés, chevauchement corrigé, semestres des années ouvertes créés), UE par module de matière, 30 crédits par semestre ; `--deliberer` relance la délibération LMD ; aperçu par défaut (appliquée sans `--deliberer` le 03/11/2026) ;
  - `preparer_primaire [--annee] [--etab]` : prépare l'année des écoles primaires (trimestres et mois, notes d'un trimestre rattachées à leur mois, niveau et sous-système des classes, titulaires déduits de l'an dernier, cours reconduits) ; aperçu par défaut, relançable (appliquée le 03/11/2026) ;
  - `passer_competences --etab CODE [--annee]` : passe une école primaire au bulletin par compétences (modèle, séquences du primaire, grille des niveaux SIL → CM2 avec Histoire / Géographie à partir du CE1, cours des classes francophones tenus par le titulaire) ; aperçu par défaut, relançable ;
  - `seed_dorcas_trimestre1` : Dorcas 2026-2027 : passage au bulletin par compétences, notes d'octobre devenues la séquence 1 (converties en sous-matières PRC_* dans les classes francophones), séquence 2 fictive (fiches validées, appel journalier jusqu'au 18/12) et clôture du 1er trimestre ; aperçu par défaut, refuse de tourner deux fois (appliquée le 22/12/2026, sauvegarde dans `backups/`) ;
  - `relier_comptes_eleves` : relie les comptes ÉLÈVE non reliés à leur fiche (matricule = login, sinon nom et prénom identiques et uniques dans l'école) ; signale les autres ; aperçu par défaut ;
  - `cours_annuels` : passe les cours du primaire et du secondaire en « Année entière » et fusionne les doublons S1/S2 ou T1/T2/T3 ; aperçu par défaut (appliquée le 16/10/2026). À relancer après les anciens seeds (seed_cameroun, seed_complet…), qui créent encore des cours en S1.
- **Démonstration pour des testeurs** : `docker-compose.demo.yml` (projet `sms-demo`, port 8080) : `DEBUG=False`, gunicorn, frontend compilé servi par nginx (`frontend/Dockerfile.demo`, `nginx.demo.conf`) avec l'API sur la même adresse, utilisateur MySQL dédié, sauvegarde quotidienne dans `backups/demo/`. Secrets dans `.env.demo` (modèle `.env.demo.example`, ignoré par git). Commande : `docker compose -f docker-compose.demo.yml --env-file .env.demo up -d --build`. Voir DOCKER.md §8.
- Vite tourne avec `SMS_VITE_POLLING=true` (sinon les modifications faites sous Windows ne sont pas vues dans le conteneur), et son cache est dans le volume `vite_cache`.
- Shell : Luc utilise l'Invite de commandes (cmd). Exemple de variable : `set SEED_DEMO=false`, et non `$env:…`.

---

## 12. PROBLÈMES CONNUS ET SOLUTIONS

| Problème | Cause | Solution |
|---|---|---|
| `failed to connect to the docker API` | Docker Desktop arrêté | Lancer Docker Desktop |
| Modification de code non visible dans l'app | Fichiers non détectés dans le conteneur | Vérifier `SMS_VITE_POLLING`, actualiser la page |
| « Une erreur inattendue… reading 'useState' » | Modules Vite périmés dans le navigateur | Rechargement automatique prévu (`App.jsx`) ; sinon F5, voire vider le cache |
| Erreur MySQL 3780 lors d'une migration | Collation différente (0900 vs unicode) | Aligner les collations avant d'ajouter la clé (voir migration 0022) |
| Migration à moitié appliquée | MySQL n'annule pas les changements de structure | Compléter à la main, puis `migrate --fake` |
| Token JWT expiré (401 partout) | Session expirée | Vider le localStorage, se reconnecter |
| Colonnes téléphone trop courtes | VARCHAR(15) | Utiliser VARCHAR(20) pour les numéros camerounais |

---

## 13. PROCHAINES ÉTAPES

- [ ] Données à compléter :
  - série (troisième langue) des classes de 4ème et 3ème sans langue dans leur libellé ;
  - grilles de coefficients ;
  - génération des séquences du secondaire ;
  - primaire : titulaires et cours des classes anglophones de Melen, niveau de ses classes « Kindergarten A » et « Nursery A ».
- [x] Comptes ÉLÈVE reliés à leur fiche (23/12/2026) : champ « Fiche de l'élève » de la page Utilisateurs, colonne « Élève relié » ; commande `relier_comptes_eleves` appliquée (dev et démo). Restent à relier à la main : `ista_etud` (3 élèves ABOMO Nicolas) et `Anthony` (aucun élève de ce nom à ESMATA).
- [ ] Informer les parents des absences (non traité).
- [x] Démonstration pour testeurs (22/12/2026) : `docker-compose.demo.yml`, limitation des tentatives de connexion, sauvegardes quotidiennes.
- [ ] Production réelle : nom de domaine et HTTPS, base sans données fictives, comptes élèves reliés.

---

## 14. CONVENTIONS DE CODE

- **Nommage modèles :** PascalCase français (`TypeEtab`, `FicheNotes`)
- **Nommage tables MySQL :** snake_case (`type_etab`, `fiche_notes`)
- **Clés primaires :** `code_*` pour les entités métier, auto-increment pour les transactions
- **Imports views.py :** regroupés par catégorie (DRF → Django → modèles locaux)
- **Commentaires :** en français, avec séparateurs `# ── Section ───`
- **Données d'école :** toujours via `EtablissementFilterMixin` ou `EtablissementParRelationMixin` (§7)
- **Calculs de notes :** uniquement dans `api/notes.py` (§8)
- **Recherche :** une barre de recherche doit filtrer toutes les données, pas seulement les lignes chargées. Tableau chargé par tranches = recherche serveur (`onServerSearch` → `?search=`), avec des `search_fields` couvrant les colonnes affichées. Le filtre `api/recherche.py` (`RechercheAvecLibelles`, par défaut) trouve aussi les libellés des champs à choix (« Payé » → PAYE). Recherche locale de `CrudTable` : insensible aux accents, porte sur le texte affiché, même en JSX.
- **Langues (FR / EN) :** aucun texte d'interface écrit en dur. Texte partagé → `i18n/fr.js` et `en.js` (`t`). Texte propre à une page → `const tr = useTr()` puis `tr('Texte', 'Text')` (`hooks/useTr.js`). Hors composant React (utils) → `getLang()` de `services/lang.js`. Le serveur renvoie des codes (MATIN, PAYE…), traduits par l'interface.
- **Clés de lignes :** `CrudTable` choisit un champ unique (`rowKey` pour l'imposer). Jamais de champ partagé (code_classe, mle_etudiant d'un paiement) : des lignes périmées resteraient affichées.
- **Tableaux :** pas de boutons de page, défilement infini dans un cadre de hauteur fixe (`.sms-table-wrap`, `index.css`). Avec `CrudTable` en mode serveur, la page parente charge `page_size = TAILLE × page` et `page = 1` : `onServerPage(n)` demande les n premières tranches, et un rechargement renvoie donc toutes les lignes à jour.
- **Commandes de données :** aperçu par défaut, enregistrement avec `--appliquer`
- **Tests :** dans `backend/api/tests/` ; lancer toute la suite avant de considérer un changement terminé

---

*Dernière mise à jour : 22 décembre 2026 — Luc / LuckyCifer*
