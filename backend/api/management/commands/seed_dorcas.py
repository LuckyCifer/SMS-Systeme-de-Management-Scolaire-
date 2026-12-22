"""
seed_dorcas.py — Paramétrage et données fictives du Groupe Scolaire Bilingue Dorcas (ETAB003),
école privée bilingue de Yaoundé (maternelle et primaire, sous-systèmes francophone et
anglophone), pour tester tous les modules sur une école primaire.

    python manage.py seed_dorcas              # aperçu : tout est généré puis annulé
    python manage.py seed_dorcas --appliquer  # enregistre (refuse de tourner deux fois)

Ce qui est créé :
  - structure : un bâtiment, une salle par classe, 17 classes (Petite Section → CM2 et
    Nursery 1 → Class 6), un maître titulaire par classe et un maître d'informatique ;
    matières et coefficients du carnet de notes de l'école (grille_primaire) ; pensions de la
    maternelle et du primaire (3 tranches), pauses ;
  - 2025-2026 (année clôturée) : élèves et inscriptions, cours, une composition par mois et
    par matière (carnet mensuel, d'octobre à juin), décisions de fin d'année (délibération),
    scolarité payée ;
  - 2026-2027 : réinscription des élèves avec l'assistant (api/reinscription.py, factures des
    frais de réinscription comprises ; les CM2 et Class 6 admis quittent l'école), nouveaux
    élèves, emploi du temps sans chevauchement de pause, appel journalier matin et après-midi
    depuis la rentrée, fiches de notes d'octobre (validées, soumises, en brouillon),
    paiements de scolarité, factures, échéanciers, compositions, CEP et FSLC blancs avec
    convocations, parents ;
  - personnel et comptes : dor_admin, dor_scolarite, dor_comptable, un compte par
    enseignant (dor_ens1…) et deux comptes élèves.
Tous les noms sont fictifs. Les comptes ont le mot de passe Demo2026!.
"""
import random
from collections import defaultdict
from datetime import date, datetime, time, timedelta

from django.contrib.auth.hashers import make_password
from django.contrib.auth.models import User
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from api import reinscription
from api.management.commands.grille_primaire import completer_grille, programme
from api.management.commands.preparer_primaire import creer_trimestres
from api.management.commands.seed_mbouda import NOMS_FAMILLE, PRENOMS_F_FR, PRENOMS_M_FR
from api.management.commands.seed_mbouda_2026 import JOURS, JOURS_PY, MOTIFS, tel
from api.models import (
    Annee, Appel, AppelLigne, Batiment, Classe, Convocation, Cours, Decision, Enseignant, Etablissement,
    Etudiant, EtudiantTuteur, Evaluation, Examen, Facture, FicheNotes, FicheNotesDetail, Inscription,
    Moratoire, Niveau, NiveauScolaire, Paiement, PauseHoraire, Pension, Periode, Personnel, Planning,
    Salle, Tranche, Tuteur, TypeEvaluation, Utilisateur,
)
from api.notes import deliberer, generer_mois, importer_fiche

CODE = 'ETAB003'
ANNEE, ANNEE_PREC = '2026-2027', '2025-2026'
MOT_DE_PASSE = make_password('Demo2026!')
RENTREE = date(2026, 9, 14)

# (code de classe, niveau national, effectif 2025-2026) — un groupe par niveau.
CLASSES = [
    ('DOR_PS', 'PS_FR', 18), ('DOR_MS', 'MS_FR', 20), ('DOR_GS', 'GS_FR', 22),
    ('DOR_SIL', 'CP1_FR', 26), ('DOR_CP', 'CP2_FR', 28), ('DOR_CE1', 'CE1_FR', 30),
    ('DOR_CE2', 'CE2_FR', 29), ('DOR_CM1', 'CM1_FR', 27), ('DOR_CM2', 'CM2_FR', 25),
    ('DOR_N1', 'N1_EN', 16), ('DOR_N2', 'N2_EN', 18), ('DOR_C1', 'G1_EN', 24), ('DOR_C2', 'G2_EN', 25),
    ('DOR_C3', 'G3_EN', 23), ('DOR_C4', 'G4_EN', 24), ('DOR_C5', 'G5_EN', 22), ('DOR_C6', 'G6_EN', 21),
]
ENTREES = {'DOR_PS': 18, 'DOR_N1': 15, 'DOR_SIL': 4, 'DOR_C1': 3}   # nouveaux élèves en 2026-2027
SORTIES = {'DOR_CM2': 'CEP', 'DOR_C6': 'FSLC'}                     # classes d'examen officiel

# Emploi du temps : maternelle le matin seulement, primaire jusqu'à 15 h (pauses entre les créneaux).
CRENEAUX = [(time(7, 30), time(8, 30)), (time(8, 30), time(9, 30)), (time(10, 0), time(11, 0)),
            (time(11, 0), time(12, 0)), (time(13, 0), time(14, 0)), (time(14, 0), time(15, 0))]
PAUSES = [('Récréation', time(9, 30), time(10, 0)), ('Pause déjeuner', time(12, 0), time(13, 0))]
# Créneaux hebdomadaires : 30 au primaire (répartis selon les coefficients), 20 à la maternelle.
CRENEAUX_PRIMAIRE = 30
HEURES_MAT = {'MAT_EOR': 3, 'MAT_GRP': 3, 'MAT_CPM': 3, 'MAT_COL': 2, 'MAT_MUS': 2, 'MAT_PSY': 3,
              'MAT_ACT': 2, 'MAT_AIF': 1, 'MAT_AIA': 1}
# Informatique : un maître spécialisé passe dans toutes les classes du primaire.
INFORMATIQUE = {'PRF_INF', 'PRE_COM'}


def repartir(coefs, total):
    """Créneaux par matière proportionnels aux coefficients (au moins 1, somme = total)."""
    somme = sum(coefs.values())
    parts = {m: max(1, int(c * total / somme)) for m, c in coefs.items()}
    restes = sorted(coefs, key=lambda m: -(coefs[m] * total / somme - int(coefs[m] * total / somme)))
    i = 0
    while sum(parts.values()) < total:
        parts[restes[i % len(restes)]] += 1
        i += 1
    return parts

PENSIONS = {   # libellé, scolarité, inscription, tranches
    'MATERNELLE': ('Scolarité maternelle', 75000, 10000, [30000, 25000, 20000]),
    'PRIMAIRE':   ('Scolarité primaire',   90000, 10000, [35000, 30000, 25000]),
}
PERSONNEL = [
    ('DOR_P01', 'Aoudou',  'Christian', 'M', 'DIRECTEUR',     'DIRECTION', 'TITULAIRE'),
    ('DOR_P02', 'Nkolo',   'Bernadette', 'F', 'DIRECTEUR_ADJ', 'DIRECTION', 'TITULAIRE'),
    ('DOR_P03', 'Fouda',   'Pascaline', 'F', 'SECRETAIRE',    'ADMIN',     'CONTRACTUEL'),
    ('DOR_P04', 'Tchinda', 'Roger',     'M', 'ECONOME',       'ADMIN',     'CONTRACTUEL'),
    ('DOR_P05', 'Bella',   'Odile',     'F', 'ENTRETIEN',     'SOUTIEN',   'CONTRACTUEL'),
    ('DOR_P06', 'Ngah',    'Simon',     'M', 'GARDIEN',       'SOUTIEN',   'CONTRACTUEL'),
]
PRENOMS_F_EN = ['Mary', 'Grace', 'Blessing', 'Joy', 'Faith', 'Gladys', 'Precious', 'Mercy', 'Esther', 'Linda']
PRENOMS_M_EN = ['John', 'Peter', 'Emmanuel', 'Brandon', 'Kelvin', 'Samuel', 'Godwill', 'Prince', 'Divine', 'Eric']


class Command(BaseCommand):
    help = "Paramétrage et données fictives du Groupe Scolaire Bilingue Dorcas (aperçu par défaut)."

    def add_arguments(self, parser):
        parser.add_argument('--appliquer', action='store_true', help='Enregistre les données.')

    def handle(self, *args, **opts):
        random.seed(20261103)
        self.today = date.today()
        self.etab = Etablissement.objects.filter(pk=CODE).first()
        if not self.etab:
            raise CommandError(f"L'établissement {CODE} n'existe pas.")
        if Inscription.objects.filter(etablissement=self.etab).exists():
            raise CommandError('Des inscriptions existent déjà pour Dorcas : génération déjà faite.')
        self.annee = Annee.objects.get(pk=ANNEE)
        self.annee_prec = Annee.objects.get(pk=ANNEE_PREC)
        self.niveaux = {n.code_niveau: n for n in NiveauScolaire.objects.filter(type_etab='PRIMAIRE')}
        self.bilan, self.num, self.nb_ens = [], 0, 0
        with transaction.atomic():
            self._structure()
            self._enseignants()
            self._annee_precedente()
            self._reinscription()
            self._emploi_du_temps()
            self._appels()
            self._fiches_de_notes()
            self._parents()
            self._finances()
            self._examens()
            self._personnel_et_comptes()
            if not opts['appliquer']:
                transaction.set_rollback(True)
        for ligne in self.bilan:
            self.stdout.write('  ' + ligne)
        self.stdout.write(self.style.SUCCESS(
            '\nDonnées enregistrées (mot de passe des comptes : Demo2026!).' if opts['appliquer']
            else "\nAperçu uniquement : rien n'a été enregistré. Relancer avec --appliquer."))

    # ── Structure ───────────────────────────────────────────────────────────────
    def _maternelle(self, niveau):
        return niveau in ('PS_FR', 'MS_FR', 'GS_FR', 'N1_EN', 'N2_EN')

    def _structure(self):
        etab = self.etab
        Batiment.objects.update_or_create(code_bat='DORB', defaults={'lib_bat': 'Bâtiment principal', 'etablissement': etab})
        self.pensions = {}
        for cle, (lib, montant, inscription, tranches) in PENSIONS.items():
            pension = Pension.objects.create(lib_pension=lib, mt_pension=montant, mt_inscription=inscription,
                                             nb_tranche=len(tranches), type_etab='PRIMAIRE', etablissement=etab)
            for i, mt in enumerate(tranches, start=1):
                Tranche.objects.create(code_pension=pension, lib_tranche=f'Tranche {i}', mt_tranche=mt)
            niveau = Niveau.objects.create(lib_niveau=cle.capitalize(), code_pension=pension, type_etab='PRIMAIRE',
                                           etablissement=etab)
            self.pensions[cle] = (pension, niveau)
        self.classes = {}
        for i, (code, niveau, _) in enumerate(CLASSES, start=1):
            ns = self.niveaux[niveau]
            salle = Salle.objects.create(code_salle=f'DS{i:02d}', lib_salle=f'Salle {ns.lib_niveau}'[:15],
                                         obs_salle='Bâtiment principal', etablissement=etab)
            self.classes[code] = Classe.objects.create(
                code_classe=code, lib_classe=ns.lib_niveau, niveau_scolaire=ns, systeme=ns.systeme,
                code_bat_id='DORB', code_salle=salle, eff_max=35, etablissement=etab,
                code_niveau=self.pensions['MATERNELLE' if self._maternelle(niveau) else 'PRIMAIRE'][1])
        PauseHoraire.objects.bulk_create([PauseHoraire(etablissement=etab, libelle=lib, h_debut=d, h_fin=f)
                                          for lib, d, f in PAUSES])
        n = completer_grille(etab, self.annee_prec) + completer_grille(etab, self.annee)
        self.trimestres, self.mois = {}, {}
        for annee, precedente in ((self.annee_prec, None), (self.annee, self.annee_prec)):
            creer_trimestres(annee, precedente)
            generer_mois(annee.pk)
            self.trimestres[annee.pk] = list(Periode.objects.filter(
                code_annee=annee, type_etab='PRIMAIRE', periode_parent__isnull=True,
                type_periode='ORDINAIRE').order_by('date_debut'))
            self.mois[annee.pk] = list(Periode.objects.filter(
                code_annee=annee, type_etab='PRIMAIRE', periode_parent__isnull=False).order_by('date_debut'))
        self.bilan.append(f'Structure : {len(self.classes)} classes et salles, 2 pensions (3 tranches), '
                          f'{len(PAUSES)} pauses, {n} coefficients (2025-2026 et 2026-2027)')

    # ── Enseignants ─────────────────────────────────────────────────────────────
    def _nouvel_enseignant(self, anglo):
        self.nb_ens += 1
        sexe = random.choice('FFFM')   # le corps enseignant du primaire est surtout féminin
        prenoms = (PRENOMS_F_EN if sexe == 'F' else PRENOMS_M_EN) if anglo else (PRENOMS_F_FR if sexe == 'F' else PRENOMS_M_FR)
        nom, prenom = random.choice(NOMS_FAMILLE), random.choice(prenoms)
        return Enseignant.objects.create(
            mle_ens=f'DOR_E{self.nb_ens:02d}', nom_ens=nom, prenom_ens=prenom, sexe=sexe, statut='PERMANENT',
            etablissement=self.etab, tel_ens=tel(), email_ens=f'{prenom.lower()}.{nom.lower()}{self.nb_ens}@dorcas.cm')

    def _enseignants(self):
        for code, classe in self.classes.items():
            classe.titulaire = self._nouvel_enseignant(classe.systeme == 'ANGLOPHONE')
            classe.save(update_fields=['titulaire'])
        self.informaticien = self._nouvel_enseignant(False)
        self.bilan.append(f'Enseignants : {self.nb_ens} ({len(self.classes)} titulaires et un maître d\'informatique '
                          f'pour toutes les classes du primaire)')

    def _enseignant_de(self, classe, matiere):
        return self.informaticien if matiere in INFORMATIQUE else classe.titulaire

    def _cours(self, annee):
        cours = [Cours(code_matiere_id=matiere, code_classe=classe, mle_ens=self._enseignant_de(classe, matiere),
                       semestre='AN', code_annee=annee, quota_horaire=33 * self._heures(classe)[matiere],
                       etablissement=self.etab)
                 for classe in self.classes.values() for matiere in programme(classe.niveau_scolaire_id)]
        Cours.objects.bulk_create(cours)
        return list(Cours.objects.filter(etablissement=self.etab, code_annee=annee).select_related('code_classe'))

    def _heures(self, classe):
        if self._maternelle(classe.niveau_scolaire_id):
            return HEURES_MAT
        return repartir(programme(classe.niveau_scolaire_id), CRENEAUX_PRIMAIRE)

    # ── Élèves ──────────────────────────────────────────────────────────────────
    def _nouvel_eleve(self, classe, annee_scolaire):
        self.num += 1
        anglo = classe.systeme == 'ANGLOPHONE'
        sexe = random.choice('MF')
        prenoms = (PRENOMS_M_EN if sexe == 'M' else PRENOMS_F_EN) if anglo else (PRENOMS_M_FR if sexe == 'M' else PRENOMS_F_FR)
        # Âge d'entrée : 3 ans en Petite Section / Nursery 1, puis un an par niveau.
        age = 2 + self.niveaux[classe.niveau_scolaire_id].ordre
        naissance = annee_scolaire - age
        nom = random.choice(NOMS_FAMILLE)
        return Etudiant.objects.create(
            mle_etudiant=f'DOR{self.num:04d}', nom=nom, prenom=random.choice(prenoms), sexe=sexe,
            date_naiss=date(naissance, random.randint(1, 12), random.randint(1, 28)), lieu='Yaoundé',
            region_or=random.choice(['CENTRE', 'OUEST', 'NORD_OUEST', 'SUD_OUEST', 'LITTORAL']), nationalite='Camerounaise',
            nom_tuteur=f'{nom} {random.choice(PRENOMS_M_EN if anglo else PRENOMS_M_FR)}', tel=tel(), etablissement=self.etab)

    def _mt_inscription(self, classe):
        return int(self.pensions['MATERNELLE' if self._maternelle(classe.niveau_scolaire_id) else 'PRIMAIRE'][0].mt_inscription)

    def _annee_precedente(self):
        self.eleves_prec = {code: [self._nouvel_eleve(self.classes[code], 2025) for _ in range(n)] for code, _, n in CLASSES}
        Inscription.objects.bulk_create([
            Inscription(code_classe=self.classes[code], mle_etudiant=e, code_annee=self.annee_prec,
                        date_inscription=datetime(2025, 9, random.randint(1, 12)),
                        mt_inscription=self._mt_inscription(self.classes[code]), etablissement=self.etab)
            for code, eleves in self.eleves_prec.items() for e in eleves])
        self.niveau_eleve = {e.pk: random.gauss(12.6, 2.9) for v in self.eleves_prec.values() for e in v}
        cours = self._cours(self.annee_prec)
        compo = TypeEvaluation.objects.get(type_etab='PRIMAIRE', lib_type_eval='Composition')
        # Carnet mensuel : une composition par matière à la fin de chaque mois.
        evaluations = []
        for c in cours:
            for i, mois in enumerate(self.mois[ANNEE_PREC]):
                progres = (i - 4) * 0.15   # léger progrès au fil de l'année
                for e in self.eleves_prec[c.code_classe_id]:
                    note = max(2.0, min(19.5, round((self.niveau_eleve[e.pk] + progres + random.gauss(0, 2.2)) * 2) / 2))
                    evaluations.append(Evaluation(
                        mle_etudiant=e, code_matiere_id=c.code_matiere_id, code_classe_id=c.code_classe_id, note=note,
                        date_eval=mois.date_fin - timedelta(days=4), code_periode=mois,
                        code_type_eval=compo, code_annee=self.annee_prec, etablissement=self.etab))
        Evaluation.objects.bulk_create(evaluations, batch_size=2000)
        # Délibération de fin d'année, comme le ferait la page Délibérations.
        evals = Evaluation.objects.filter(etablissement=self.etab)
        for code in self.classes:
            deliberer(evals, code, ANNEE_PREC, seuil=10)
        decisions = Decision.objects.filter(etablissement=self.etab, code_annee=self.annee_prec)
        # Scolarité 2025-2026 : presque tout le monde a soldé.
        paiements = []
        for code, eleves in self.eleves_prec.items():
            pension = self.classes[code].code_niveau.code_pension
            for e in eleves:
                tranches = list(pension.tranche_set.order_by('code_tranche'))
                verse = tranches if random.random() < 0.9 else tranches[:2]
                paiements += [Paiement(mle_etudiant=e, code_annee=self.annee_prec, code_tranche=t, type_paiement='SCOLARITE',
                                       mt_paiement=t.mt_tranche, statut='PAYE', mode_paiement=random.choice(['ESPECES', 'MOBILE_MONEY']),
                                       date_paiement=datetime(2025, 9 + 3 * k, random.randint(1, 25)) if k < 2
                                       else datetime(2026, 3, random.randint(1, 25)),
                                       obs_paiement='Scolarité', etablissement=self.etab) for k, t in enumerate(verse)]
        Paiement.objects.bulk_create(paiements)
        n = sum(len(v) for v in self.eleves_prec.values())
        self.bilan.append(f'{ANNEE_PREC} : {n} élèves, {len(cours)} cours, {len(evaluations)} notes (une composition par mois), '
                          f'{decisions.filter(resultat="ADMIS").count()} admis et {decisions.filter(resultat="REDOUBLE").count()} '
                          f'redoublants (délibération), {len(paiements)} paiements de scolarité')

    # ── 2026-2027 : réinscription avec l'assistant, puis nouveaux élèves ───────────
    def _reinscription(self):
        proposition = reinscription.proposer(CODE, self.annee_prec, self.annee)
        lignes, partis = [], 0
        for groupe in proposition['groupes']:
            for e in groupe['eleves']:
                # Quelques départs (déménagement, autre école) parmi les élèves proposés.
                if e['coche'] and random.random() > 0.04:
                    lignes.append({'mle_etudiant': e['mle_etudiant'], 'code_classe': e['proposition']})
                else:
                    partis += 1
        tarifs = {t['niveau']: t['montant'] for t in proposition['tarifs']}
        bilan = reinscription.reinscrire(self.etab, self.annee_prec, self.annee, lignes, tarifs)
        nouveaux = []
        for code, nombre in ENTREES.items():
            for _ in range(nombre):
                e = self._nouvel_eleve(self.classes[code], 2026)
                nouveaux.append(Inscription(code_classe=self.classes[code], mle_etudiant=e, code_annee=self.annee,
                                            date_inscription=datetime(2026, 9, random.randint(1, 12)),
                                            mt_inscription=self._mt_inscription(self.classes[code]), etablissement=self.etab))
                self.niveau_eleve[e.pk] = random.gauss(12.4, 2.9)
        Inscription.objects.bulk_create(nouveaux)
        self.repartition = defaultdict(list)
        for i in Inscription.objects.filter(etablissement=self.etab, code_annee=self.annee).select_related('mle_etudiant'):
            self.repartition[i.code_classe_id].append(i.mle_etudiant)
        self.eleves = [e for v in self.repartition.values() for e in v]
        self.bilan.append(f'{ANNEE} : {bilan["inscrits"]} élèves réinscrits par l\'assistant ({bilan["factures"]} factures '
                          f'de réinscription, {bilan["montant_total"]} FCFA), {len(nouveaux)} nouveaux, {partis} départs '
                          f'(dont CM2 et Class 6 admis) ; {len(self.eleves)} élèves au total')

    # ── Emploi du temps 2026-2027 ───────────────────────────────────────────────
    def _emploi_du_temps(self):
        self.cours = self._cours(self.annee)
        par_classe = defaultdict(dict)
        for c in self.cours:
            par_classe[c.code_classe_id][c.code_matiere_id] = c
        occupe_ens = defaultdict(set)
        plannings = []
        for code, classe in self.classes.items():
            maternelle = self._maternelle(classe.niveau_scolaire_id)
            creneaux = [(j, k) for j in JOURS for k in range(4 if maternelle else 6)]
            libres = set(creneaux)
            heures = self._heures(classe)
            # Le maître d'informatique d'abord : il passe dans toutes les classes.
            ordre = sorted(heures, key=lambda m: (self._enseignant_de(classe, m) == classe.titulaire, -heures[m]))
            for matiere in ordre:
                cours = par_classe[code][matiere]
                ens = cours.mle_ens_id
                dispo = [s for s in creneaux if s in libres and s not in occupe_ens[ens]]
                # Répartir sur la semaine : un jour différent tant que possible, le matin pour les matières lourdes.
                choisis = []
                for s in sorted(dispo, key=lambda s: (sum(1 for x in choisis if x[0] == s[0]), s[1], JOURS.index(s[0]))):
                    if len(choisis) == heures[matiere]:
                        break
                    if sum(1 for x in choisis if x[0] == s[0]) < 2:
                        choisis.append(s)
                for jour, k in choisis:
                    libres.discard((jour, k))
                    occupe_ens[ens].add((jour, k))
                    plannings.append(Planning(code_cours=cours, type_planning='HEBDO', type_seance='CM', code_jour_id=jour,
                                              h_debut=CRENEAUX[k][0], h_fin=CRENEAUX[k][1], code_salle_id=classe.code_salle_id))
        Planning.objects.bulk_create(plannings)
        self.bilan.append(f'Emploi du temps {ANNEE} : {len(self.cours)} cours, {len(plannings)} créneaux hebdomadaires '
                          f'(maternelle le matin, primaire jusqu\'à 15 h ; pauses 9 h 30 et 12 h)')

    # ── Appel journalier ────────────────────────────────────────────────────────
    def _appels(self):
        absenteistes = set(random.sample([e.pk for e in self.eleves], 4))
        lignes_total, appels, jour = 0, 0, RENTREE
        while jour <= self.today:
            if jour.weekday() < 5:
                for code, classe in self.classes.items():
                    creneaux = ['MATIN'] if self._maternelle(classe.niveau_scolaire_id) else ['MATIN', 'APRES_MIDI']
                    for creneau in creneaux:
                        appel = Appel.objects.create(etablissement=self.etab, code_classe=classe, date=jour,
                                                     creneau=creneau, fait_par=classe.titulaire.mle_ens)
                        appels += 1
                        lignes = []
                        for e in self.repartition[code]:
                            r = random.random()
                            seuil = 0.20 if e.pk in absenteistes else 0.025
                            statut = 'ABSENT' if r < seuil else 'RETARD' if r < seuil + 0.03 else 'PRESENT'
                            justifiee = statut == 'ABSENT' and e.pk not in absenteistes and random.random() < 0.6
                            lignes.append(AppelLigne(appel=appel, mle_etudiant=e, statut=statut, justifiee=justifiee,
                                                     motif=random.choice(MOTIFS) if justifiee else None,
                                                     minutes_retard=random.choice([5, 10, 15, 20]) if statut == 'RETARD' else 0))
                        AppelLigne.objects.bulk_create(lignes)
                        lignes_total += len(lignes)
            jour += timedelta(days=1)
        self.bilan.append(f'Appel journalier du {RENTREE:%d/%m/%Y} au {self.today:%d/%m/%Y} : {appels} appels, '
                          f'{lignes_total} lignes ; 4 élèves souvent absents')

    # ── Fiches de notes d'octobre (premier mois du carnet) ─────────────────────
    def _fiches_de_notes(self):
        octobre = self.mois[ANNEE][0]
        compo = TypeEvaluation.objects.get(type_etab='PRIMAIRE', lib_type_eval='Composition')
        statuts, reportees = defaultdict(int), 0
        for cours in self.cours:
            r = random.random()
            statut = 'VALIDE' if r < 0.65 else 'SOUMIS' if r < 0.85 else 'BROUILLON'
            bareme = 10 if cours.code_matiere_id.startswith('MAT_') else 20
            fiche = FicheNotes.objects.create(
                code_matiere_id=cours.code_matiere_id, code_classe_id=cours.code_classe_id, mle_ens_id=cours.mle_ens_id,
                code_periode=octobre, code_annee=self.annee, code_type_eval=compo, bareme=bareme, statut='BROUILLON',
                date_evaluation=date(2026, 10, 19) + timedelta(days=random.randint(0, 9)), etablissement=self.etab)
            details = []
            for e in self.repartition[cours.code_classe_id]:
                if random.random() < 0.02:
                    details.append(FicheNotesDetail(code_fiche=fiche, mle_etudiant=e, absent=True, justifie=random.random() < 0.5))
                else:
                    n = max(2.0, min(19.5, self.niveau_eleve.get(e.pk, 12) + random.gauss(0, 2.2)))
                    details.append(FicheNotesDetail(code_fiche=fiche, mle_etudiant=e, note=round(n * bareme / 20 * 2) / 2))
            FicheNotesDetail.objects.bulk_create(details)
            if statut == 'VALIDE':
                reportees += importer_fiche(fiche)
            fiche.statut = statut
            fiche.save(update_fields=['statut'])
            statuts[statut] += 1
        self.bilan.append(f'Fiches de notes (octobre) : {statuts["VALIDE"]} validées, {statuts["SOUMIS"]} soumises, '
                          f'{statuts["BROUILLON"]} en brouillon ; {reportees} notes reportées')

    # ── Parents ─────────────────────────────────────────────────────────────────
    def _parents(self):
        tous = {e.pk: e for v in self.eleves_prec.values() for e in v}
        tous.update({e.pk: e for e in self.eleves})
        for e in tous.values():
            lien = random.choice(['Père', 'Mère', 'Mère', 'Tante', 'Oncle'])
            t = Tuteur.objects.create(nom=e.nom, prenom=random.choice(PRENOMS_F_FR if lien in ('Mère', 'Tante') else PRENOMS_M_FR),
                                      lien_parente=lien, tel=tel(), adresse='Yaoundé', etablissement=self.etab)
            EtudiantTuteur.objects.create(mle_etudiant=e, code_tuteur=t, est_contact_principal=True)
        self.bilan.append(f'Parents : {len(tous)} créés et reliés à leur enfant')

    # ── Finances 2026-2027 ──────────────────────────────────────────────────────
    def _finances(self):
        paiements, factures, moratoires = [], [], []
        for i, e in enumerate(self.eleves, start=1):
            code = next(c for c, v in self.repartition.items() if e in v)
            pension = self.classes[code].code_niveau.code_pension
            tranches = list(pension.tranche_set.order_by('code_tranche'))
            r = random.random()
            verse = ([(t, t.mt_tranche, 'PAYE') for t in tranches[:2]] if r < 0.35 else
                     [(tranches[0], tranches[0].mt_tranche, 'PAYE')] if r < 0.80 else
                     [(tranches[0], tranches[0].mt_tranche // 2, 'PARTIEL')] if r < 0.90 else [])
            for t, montant, statut in verse:
                paiements.append(Paiement(mle_etudiant=e, code_annee=self.annee, code_tranche=t, type_paiement='SCOLARITE',
                                          mt_paiement=montant, statut=statut, mode_paiement=random.choice(['ESPECES', 'MOBILE_MONEY']),
                                          ref_paiement=f'SCO-DOR-{i:04d}-{t.pk}', obs_paiement='Scolarité',
                                          date_paiement=datetime(2026, random.choice([9, 10]), random.randint(1, 25)),
                                          etablissement=self.etab))
            # Frais d'inscription ou de réinscription réglés par la plupart des familles.
            insc = Inscription.objects.get(mle_etudiant=e, code_annee=self.annee)
            if insc.mt_inscription and random.random() < 0.85:
                paiements.append(Paiement(mle_etudiant=e, code_annee=self.annee, type_paiement='INSCRIPTION',
                                          mt_paiement=insc.mt_inscription, statut='PAYE', mode_paiement='ESPECES',
                                          ref_paiement=f'INS-DOR-{i:04d}', obs_paiement='Inscription',
                                          date_paiement=datetime(2026, 9, random.randint(1, 12)), etablissement=self.etab))
            paye = sum(m for _, m, _ in verse)
            factures.append(Facture(numero_facture=f'DOR-2627-{i:04d}', mle_etudiant=e, code_annee=self.annee,
                                    date_emission=RENTREE, montant_total=pension.mt_pension, montant_paye=paye,
                                    statut='SOLDEE' if paye >= pension.mt_pension else 'PARTIELLEMENT_PAYEE' if paye else 'EN_ATTENTE',
                                    observations=pension.lib_pension, etablissement=self.etab))
            if paye < tranches[0].mt_tranche:
                moratoires.append(Moratoire(lib_mor=f'Échéancier scolarité {ANNEE}', date_effet=date(2026, 10, 15),
                                            date_exp=date(2026, 12, 15), mle_etudiant=e, etablissement=self.etab))
        Paiement.objects.bulk_create(paiements)
        Facture.objects.bulk_create(factures)
        Moratoire.objects.bulk_create(moratoires)
        self.bilan.append(f'Finances {ANNEE} : {len(paiements)} paiements (scolarité, inscriptions), '
                          f'{len(factures)} factures de scolarité, {len(moratoires)} échéanciers')

    # ── Examens et convocations ─────────────────────────────────────────────────
    def _examens(self):
        t1 = self.trimestres[ANNEE][0]
        examens = []
        for code, classe in self.classes.items():
            if self._maternelle(classe.niveau_scolaire_id):
                continue
            langue, maths = ('PRE_ENG', 'PRE_MAT') if classe.systeme == 'ANGLOPHONE' else ('PRF_PEC', 'PRF_MAT')
            for j, matiere in enumerate([langue, maths]):
                examens.append(Examen(lib_examen='Composition du 1er trimestre', code_matiere_id=matiere, code_classe=classe,
                                      code_annee=self.annee, code_periode=t1, code_salle=classe.code_salle_id,
                                      date_examen=datetime(2026, 12, 7 + j, 8, 0), duree_minutes=120, type_examen='ECRIT',
                                      organisme='INTERNE', etablissement=self.etab))
            if code in SORTIES:
                officiel = SORTIES[code]
                examens.append(Examen(lib_examen=f'{officiel} blanc', code_matiere_id=langue, code_classe=classe,
                                      code_annee=self.annee, code_salle=classe.code_salle_id,
                                      date_examen=datetime(2027, 3, 15, 8, 0), duree_minutes=180, type_examen='ECRIT',
                                      type_officiel=officiel, organisme='INTERNE', etablissement=self.etab))
        Examen.objects.bulk_create(examens)
        convocations = [
            Convocation(type_convocation='EXAMEN', destinataire_type='ETUDIANT', mle_etudiant=e, code_examen=ex,
                        objet=f'Convocation — {ex.lib_examen}', date_evenement=ex.date_examen,
                        lieu='Groupe Scolaire Bilingue Dorcas', statut='ENVOYEE',
                        message="Se présenter à 7 h 30 avec son matériel (stylos, règle, ardoise).")
            for ex in Examen.objects.filter(etablissement=self.etab, code_annee=self.annee, type_officiel__isnull=False)
            for e in self.repartition[ex.code_classe_id]]
        Convocation.objects.bulk_create(convocations)
        Examen.objects.filter(pk__in={c.code_examen_id for c in convocations}).update(convocation_envoyee=True)
        self.bilan.append(f'Examens : {len(examens)} (compositions du 1er trimestre, CEP et FSLC blancs) ; '
                          f'{len(convocations)} convocations')

    # ── Personnel et comptes ────────────────────────────────────────────────────
    def _compte(self, login, role, nom_user):
        u, _ = Utilisateur.objects.update_or_create(login=login, defaults={
            'passwd': MOT_DE_PASSE, 'role': role, 'etablissement': self.etab, 'nom_user': nom_user})
        User.objects.get_or_create(username=login, defaults={'is_active': True})
        return u

    def _personnel_et_comptes(self):
        for mle, nom, prenom, sexe, poste, categorie, contrat in PERSONNEL:
            Personnel.objects.update_or_create(mle_personnel=mle, defaults={
                'nom': nom, 'prenom': prenom, 'sexe': sexe, 'etablissement': self.etab, 'poste': poste,
                'categorie': categorie, 'type_contrat': contrat, 'date_embauche': date(2012, 9, 1), 'actif': True, 'tel': tel()})
        self._compte('dor_admin', 'ADMIN', 'Christian Aoudou')
        self._compte('dor_scolarite', 'SCOLARITE', 'Pascaline Fouda')
        self._compte('dor_comptable', 'COMPTABLE', 'Roger Tchinda')
        n_ens = 0
        for ens in Enseignant.objects.filter(etablissement=self.etab, utilisateur__isnull=True).order_by('mle_ens'):
            n_ens += 1
            ens.utilisateur = self._compte(f'dor_ens{n_ens}', 'ENSEIGNANT', f'{ens.prenom_ens} {ens.nom_ens}')
            ens.save(update_fields=['utilisateur'])
        comptes_eleves = []
        for i, code in enumerate(['DOR_CM1', 'DOR_C4'], start=1):
            e = self.repartition[code][0]
            e.utilisateur = self._compte(f'dor_eleve{i}', 'ETUDIANT', f'{e.prenom} {e.nom}')
            e.save(update_fields=['utilisateur'])
            comptes_eleves.append(f'dor_eleve{i} ({self.classes[code].lib_classe})')
        self.bilan.append(f'Personnel : {len(PERSONNEL)} agents ; comptes : dor_admin, dor_scolarite, dor_comptable, '
                          f'{n_ens} enseignants (dor_ens1…), élèves : {", ".join(comptes_eleves)}')
