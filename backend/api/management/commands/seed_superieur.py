"""
seed_superieur.py — Données fictives LMD des écoles supérieures ISTA et ISLT, pour tester tout
le circuit du supérieur (UE et ECUE, notes, rattrapage, délibération, relevés, réinscription).

    python manage.py seed_superieur                 # aperçu : tout est généré puis annulé
    python manage.py seed_superieur --appliquer     # enregistre (refuse de tourner deux fois)
    python manage.py seed_superieur --etab ISTA     # une seule école

Ce qui est créé, pour chaque école :
  - classes (ISTA : BTS 1 et 2 en développement logiciel, réseaux, BTP, comptabilité-finance,
    Licence 3 en développement logiciel et comptabilité-finance ; ISLT : Licence 1 à 3 en génie
    informatique et en génie civil), salles, pauses ;
  - programme LMD : par semestre, 5 UE de 2 ECUE à 3 crédits (30 crédits), avec le stage en fin
    de BTS 2 et de Licence 3 ; cours 2025-2026 et 2026-2027 avec leurs enseignants ;
  - 2025-2026 : étudiants (les 300 étudiants existants d'ISTA, sans inscription, sont inscrits),
    notes de session normale, délibération, rattrapage des étudiants ajournés, délibération de
    rattrapage (règle de passage de l'école), stages ; paiements de scolarité ;
  - 2026-2027 : réinscription avec l'assistant (admis en année suivante, redoublants ; les
    diplômés de BTS sans Licence 3 de leur spécialité et ceux de Licence 3 partent), nouveaux
    étudiants, emploi du temps du semestre 1, fiches de notes du semestre 1, paiements,
    factures, cartes d'étudiant ; comptes enseignants et deux comptes étudiants ;
  - compléments (aussi avec --complements, pour une école déjà générée) : séances du semestre 1
    depuis la rentrée d'après l'emploi du temps, avec absences, retards et émargement ;
    paiements des frais d'inscription ; partiels du semestre 1 avec convocations.
Tous les noms sont fictifs. Les comptes créés ont le mot de passe Demo2026!.
"""
import random
from collections import defaultdict
from datetime import date, datetime, time, timedelta

from django.contrib.auth.hashers import make_password
from django.contrib.auth.models import User
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Max

from api import reinscription
from api.management.commands.seed_mbouda import NOMS_FAMILLE, PRENOMS_F_FR, PRENOMS_M_FR
from api.management.commands.seed_mbouda_2026 import JOURS, tel
from api.models import (
    Absence, Annee, CarteEtudiant, Classe, Convocation, Cours, Decision, Enseignant, Etablissement, Etudiant,
    Evaluation, Examen, Facture, Seance,
    FicheNotes, FicheNotesDetail, Inscription, Matiere, Paiement, PauseHoraire, Planning, Salle, Stage,
    TypeEvaluation, UniteEnseignement, Utilisateur,
)
from api.notes import deliberer, importer_fiche, periodes_semestres, releve_lmd

ANNEE, ANNEE_PREC = '2026-2027', '2025-2026'
MOT_DE_PASSE = make_password('Demo2026!')
ROMAINS = ['', 'I', 'II', 'III', 'IV', 'V', 'VI']

# Thèmes d'UE par domaine : (libellé de l'UE, [ECUE], module de matière).
DOMAINES = {
    'INFO': [('Algorithmique et programmation', ['Algorithmique', 'Programmation C'], 'ALGO'),
             ('Bases de données', ['Modélisation des données', 'Langage SQL'], 'SYNFO'),
             ('Développement web', ['HTML, CSS et JavaScript', 'Programmation PHP'], 'PGR1'),
             ('Systèmes et réseaux', ["Systèmes d'exploitation", 'Réseaux informatiques'], 'SYNFO'),
             ('Génie logiciel', ['Méthode UML', 'Gestion de projet informatique'], 'CONCLOG'),
             ('Programmation orientée objet', ['Programmation Java', 'Programmation Python'], 'PGR1'),
             ('Outils mathématiques', ['Analyse mathématique', 'Algèbre et logique'], 'MATHS'),
             ('Développement mobile', ['Programmation Android', 'Interfaces homme-machine'], 'TPLOG')],
    'RESEAU': [('Réseaux et protocoles', ['Architecture des réseaux', 'Protocoles TCP/IP'], 'SYNFO'),
               ('Télécommunications', ['Transmission du signal', 'Réseaux mobiles'], 'TEC'),
               ('Administration système', ['Administration Linux', 'Administration Windows Server'], 'SYNFO'),
               ('Sécurité informatique', ['Sécurité des réseaux', 'Cryptographie'], 'SYNFO'),
               ('Électronique', ['Électronique numérique', 'Électronique analogique'], 'ELECTRICT'),
               ('Programmation', ['Algorithmique', 'Programmation Python'], 'ALGO'),
               ('Outils mathématiques', ['Analyse mathématique', 'Probabilités'], 'MATHS'),
               ('Câblage et maintenance', ['Câblage structuré', 'Maintenance informatique'], 'MATINFO')],
    'BTP': [('Résistance des matériaux', ['Résistance des matériaux', 'Mécanique des structures'], 'TEC'),
            ('Dessin technique', ['Dessin de bâtiment', 'DAO (AutoCAD)'], 'TEC'),
            ('Topographie', ['Topographie', 'Métré et devis'], 'TEC'),
            ('Matériaux de construction', ['Matériaux de construction', 'Béton armé'], 'TEC'),
            ('Géotechnique', ['Mécanique des sols', 'Fondations'], 'TEC'),
            ('Organisation de chantier', ['Organisation de chantier', 'Sécurité sur les chantiers'], 'GESTION'),
            ('Outils mathématiques', ['Analyse mathématique', 'Statistiques'], 'MATHS'),
            ('Hydraulique', ['Hydraulique générale', 'Assainissement'], 'TEC')],
    'GESTION': [('Comptabilité générale', ['Comptabilité générale', 'Opérations courantes'], 'COMPTA'),
                ('Comptabilité analytique', ["Coûts et prix de revient", 'Contrôle de gestion'], 'COMPTA'),
                ('Finance', ['Mathématiques financières', "Analyse financière"], 'GESTION'),
                ('Fiscalité', ['Fiscalité des entreprises', 'Droit fiscal'], 'DROIT'),
                ('Gestion des entreprises', ['Économie générale', "Gestion des ressources humaines"], 'ECON'),
                ('Informatique de gestion', ['Tableur et bureautique', 'Logiciel comptable'], 'SYNFO'),
                ('Outils mathématiques', ['Statistiques descriptives', 'Probabilités'], 'MATHS'),
                ('Droit des affaires', ['Droit des affaires OHADA', 'Droit du travail'], 'DROIT')],
    'GENIECIVIL': [('Mécanique', ['Mécanique générale', 'Résistance des matériaux'], 'TEC'),
                   ('Structures', ['Béton armé', 'Construction métallique'], 'TEC'),
                   ('Géotechnique', ['Mécanique des sols', 'Géologie'], 'TEC'),
                   ('Routes et ouvrages', ['Routes', "Ouvrages d'art"], 'TEC'),
                   ('Hydraulique', ['Hydraulique générale', 'Hydrologie'], 'TEC'),
                   ('Dessin et topographie', ['Dessin technique', 'Topographie'], 'TEC'),
                   ('Outils mathématiques', ['Analyse mathématique', 'Algèbre linéaire'], 'MATHS'),
                   ('Gestion de projet', ['Planification des travaux', 'Économie de la construction'], 'GESTION')],
}
TRANSVERSALES = [('Expression et communication', ['Expression française', 'Anglais technique'], 'LIT'),
                 ("Droit et création d'entreprise", ['Droit et éthique', "Création d'entreprise"], 'DROIT'),
                 ('Culture professionnelle', ['Méthodologie du travail', 'Informatique bureautique'], 'TRONC')]
STAGE = ('Épreuve professionnelle', ['Stage en entreprise', 'Rapport et soutenance de stage'], 'TRONC')
ENTREPRISES = ['Orange Cameroun', 'MTN Cameroon', 'Camtel', 'ENEO', 'SABC', 'Afriland First Bank', 'SCB Cameroun',
               'Razel-Bec', 'Sogea-Satom', 'Mairie de Yaoundé III', 'Dangote Cement', 'Express Union']

ECOLES = {
    # code de classe, libellé, niveau interne (code), département, spécialité, domaine, effectif 2025-2026
    'ISTA': {'mle': 'IS', 'regle': 'COMPENSATION', 'classes': [
        ('ISTB1DL', 'Développement Logiciel - BTS 1', 73, 'IST_GI', 'SP_DL', 'INFO', 30),
        ('ISTB2DL', 'Développement Logiciel - BTS 2', 74, 'IST_GI', 'SP_DL', 'INFO', 26),
        ('ISTB1RT', 'Réseaux et Télécommunications - BTS 1', 73, 'IST_GI', 'SP_RT', 'RESEAU', 26),
        ('ISTB2RT', 'Réseaux et Télécommunications - BTS 2', 74, 'IST_GI', 'SP_RT', 'RESEAU', 22),
        ('ISTB1BTP', 'Bâtiment et Travaux Publics - BTS 1', 73, 'IST_GCB', 'SP_BTP', 'BTP', 24),
        ('ISTB2BTP', 'Bâtiment et Travaux Publics - BTS 2', 74, 'IST_GCB', 'SP_BTP', 'BTP', 20),
        ('ISTB1CF', 'Comptabilité et Finance - BTS 1', 73, 'IST_GCG', 'SP_CF', 'GESTION', 30),
        ('ISTB2CF', 'Comptabilité et Finance - BTS 2', 74, 'IST_GCG', 'SP_CF', 'GESTION', 26),
        ('ISTL3DL', 'Développement Logiciel - Licence 3', 77, 'IST_GI', 'SP_DL', 'INFO', 18),
        ('ISTL3CF', 'Comptabilité et Finance - Licence 3', 77, 'IST_GCG', 'SP_CF', 'GESTION', 16),
    ]},
    'ISLT': {'mle': 'ISL', 'regle': 'COMPENSATION', 'classes': [
        ('ISLT_L1GI', 'L1 — Génie Informatique', 94, 'DEP_GI', 'SP_LGI', 'INFO', 28),
        ('ISLT_L2GI', 'L2 — Génie Informatique', 95, 'DEP_GI', 'SP_LGI', 'INFO', 24),
        ('ISLT_L3GI', 'L3 — Génie Informatique', 96, 'DEP_GI', 'SP_LGI', 'INFO', 20),
        ('ISLT_L1GC', 'L1 — Génie Civil', 94, 'DEP_GC', 'SP_LGC', 'GENIECIVIL', 24),
        ('ISLT_L2GC', 'L2 — Génie Civil', 95, 'DEP_GC', 'SP_LGC', 'GENIECIVIL', 20),
        ('ISLT_L3GC', 'L3 — Génie Civil', 96, 'DEP_GC', 'SP_LGC', 'GENIECIVIL', 16),
    ]},
}
CRENEAUX = [(time(8, 0), time(10, 0)), (time(10, 15), time(12, 15)), (time(13, 30), time(15, 30)), (time(15, 45), time(17, 45))]
PAUSES = [('Pause', time(10, 0), time(10, 15)), ('Pause déjeuner', time(12, 15), time(13, 30)), ('Pause', time(15, 30), time(15, 45))]


class Command(BaseCommand):
    help = "Données fictives LMD d'ISTA et d'ISLT (aperçu par défaut ; --appliquer)."

    def add_arguments(self, parser):
        parser.add_argument('--etab', choices=sorted(ECOLES), help='Une seule école.')
        parser.add_argument('--complements', action='store_true',
                            help="École déjà générée : ajoute seulement séances, paiements d'inscription et partiels.")
        parser.add_argument('--appliquer', action='store_true', help='Enregistre les données.')

    def handle(self, *args, **opts):
        random.seed(20261104)
        self.today = date.today()
        self.annee, self.annee_prec = Annee.objects.get(pk=ANNEE), Annee.objects.get(pk=ANNEE_PREC)
        self.semestres = {a: periodes_semestres(a) for a in (ANNEE, ANNEE_PREC)}
        if any(len(s) < 2 for s in self.semestres.values()):
            raise CommandError('Semestres manquants : lancer d\'abord preparer_lmd --appliquer.')
        self.types = {t: TypeEvaluation.objects.get(type_etab='SUPERIEUR', lib_type_eval=t)
                      for t in ('Session Normale', 'Rattrapage', 'Devoir')}
        codes = [opts['etab']] if opts['etab'] else sorted(ECOLES)
        self.bilan = []
        with transaction.atomic():
            for code in codes:
                etab = Etablissement.objects.get(pk=code)
                deja = Inscription.objects.filter(etablissement=etab, code_annee=self.annee).exists()
                self.bilan.append(f'\n── {etab.lib_etab} ({code})')
                if opts['complements']:
                    if not deja:
                        raise CommandError(f'{code} : aucune donnée {ANNEE}, lancer d\'abord la génération complète.')
                    Ecole(self, etab, ECOLES[code]).completer()
                    continue
                if deja:
                    raise CommandError(f'{code} a déjà des inscriptions en {ANNEE} : génération déjà faite.')
                Ecole(self, etab, ECOLES[code]).generer()
            if not opts['appliquer']:
                transaction.set_rollback(True)
        for ligne in self.bilan:
            self.stdout.write(ligne)
        self.stdout.write(self.style.SUCCESS('\nDonnées enregistrées (mot de passe des comptes : Demo2026!).') if opts['appliquer']
                          else self.style.WARNING("\nAperçu uniquement : rien n'a été enregistré. Relancer avec --appliquer."))


class Ecole:
    def __init__(self, cmd, etab, conf):
        self.cmd, self.etab, self.conf = cmd, etab, conf
        self.bilan = cmd.bilan.append
        self.matieres = {}

    def generer(self):
        self.etab.regle_lmd = self.conf['regle']
        self.etab.save(update_fields=['regle_lmd'])
        self._structure()
        self._enseignants()
        self._programme()
        self._annee_precedente()
        self._reinscription()
        self._emploi_du_temps()
        self._fiches_de_notes()
        self._finances()
        self._cartes_et_comptes()
        self._complements()

    def completer(self):
        """École déjà générée : recharge son état puis ajoute les compléments."""
        self.classes = {c.code_classe: c for c in Classe.objects.filter(etablissement=self.etab)}
        self.repartition = defaultdict(list)
        for i in Inscription.objects.filter(etablissement=self.etab, code_annee=self.cmd.annee).select_related('mle_etudiant'):
            self.repartition[i.code_classe_id].append(i.mle_etudiant)
        self.cours = list(Cours.objects.filter(etablissement=self.etab, code_annee=self.cmd.annee).select_related('code_classe'))
        self._complements()

    def _complements(self):
        if Seance.objects.filter(etablissement=self.etab, code_annee=self.cmd.annee).exists():
            self.bilan('Compléments déjà présents (séances) : rien à faire')
            return
        self._seances()
        self._paiements_inscription()
        self._partiels()

    # ── Séances du semestre 1 et présences ──────────────────────────────────────
    def _seances(self):
        rentree, aujourdhui = self.cmd.semestres[ANNEE]['S1'].date_debut.date(), self.cmd.today
        jours_py = {'LUN': 0, 'MAR': 1, 'MER': 2, 'JEU': 3, 'VEN': 4, 'SAM': 5}
        plannings = list(Planning.objects.filter(code_cours__etablissement=self.etab, code_cours__code_annee=self.cmd.annee)
                         .select_related('code_cours', 'code_salle'))
        seances, jour = [], max(rentree, date(2026, 9, 14))
        while jour <= aujourdhui:
            for pl in plannings:
                if jours_py.get(pl.code_jour_id) == jour.weekday():
                    c = pl.code_cours
                    seances.append(Seance(code_matiere_id=c.code_matiere_id, code_classe_id=c.code_classe_id,
                                          mle_ens_id=c.mle_ens_id, code_annee=self.cmd.annee, date_seance=jour,
                                          h_debut=pl.h_debut, h_fin=pl.h_fin, nb_heures_effectuees=2,
                                          salle=pl.code_salle.lib_salle if pl.code_salle_id else None,
                                          statut='TENU', etablissement=self.etab))
            jour += timedelta(days=1)
        Seance.objects.bulk_create(seances, batch_size=2000)
        absents = set(random.sample([e.pk for v in self.repartition.values() for e in v], 4))
        absences = []
        for s in Seance.objects.filter(etablissement=self.etab, code_annee=self.cmd.annee).only('pk', 'code_classe_id'):
            for e in self.repartition[s.code_classe_id]:
                r = random.random()
                seuil = 0.2 if e.pk in absents else 0.03
                if r < seuil:
                    justifiee = e.pk not in absents and random.random() < 0.5
                    absences.append(Absence(code_seance=s, mle_etudiant=e, present=False, justifiee=justifiee,
                                            motif=random.choice(['Maladie', 'Rendez-vous médical', 'Deuil familial']) if justifiee else None))
                elif r < seuil + 0.03:
                    absences.append(Absence(code_seance=s, mle_etudiant=e, present=True, signe=True,
                                            retard_minutes=random.choice([10, 15, 20, 30])))
        Absence.objects.bulk_create(absences, batch_size=2000)
        self.bilan(f'Séances du semestre 1 ({rentree:%d/%m} → {aujourdhui:%d/%m/%Y}) : {len(seances)}, '
                   f'{len(absences)} absences et retards ; 4 étudiants souvent absents')

    def _paiements_inscription(self):
        paiements, soldees = [], 0
        factures = {f.mle_etudiant_id: f for f in Facture.objects.filter(etablissement=self.etab, code_annee=self.cmd.annee,
                                                                         numero_facture__startswith='REI-')}
        for i in Inscription.objects.filter(etablissement=self.etab, code_annee=self.cmd.annee, mt_inscription__gt=0):
            if random.random() < 0.82:
                paiements.append(Paiement(mle_etudiant_id=i.mle_etudiant_id, code_annee=self.cmd.annee, type_paiement='INSCRIPTION',
                                          mt_paiement=i.mt_inscription, statut='PAYE', mode_paiement=random.choice(['ESPECES', 'MOBILE_MONEY']),
                                          ref_paiement=f'INS-{self.etab.code_etab}-{i.pk}', obs_paiement='Frais d\'inscription',
                                          date_paiement=datetime(2026, 9, random.randint(1, 20)), etablissement=self.etab))
                f = factures.get(i.mle_etudiant_id)
                if f:
                    f.montant_paye, f.statut = f.montant_total, 'SOLDEE'
                    f.save(update_fields=['montant_paye', 'statut'])
                    soldees += 1
        Paiement.objects.bulk_create(paiements)
        self.bilan(f"Frais d'inscription : {len(paiements)} paiements ({soldees} factures de réinscription soldées)")

    def _partiels(self):
        s1 = self.cmd.semestres[ANNEE]['S1']
        examens = []
        for code, classe in self.classes.items():
            principaux = sorted((c for c in self.cours if c.code_classe_id == code and c.semestre == 'S1'),
                                key=lambda c: c.code_matiere_id)[:2]
            for j, c in enumerate(principaux):
                examens.append(Examen(lib_examen='Partiel du semestre 1', code_matiere_id=c.code_matiere_id, code_classe=classe,
                                      code_annee=self.cmd.annee, code_periode=s1, code_salle=classe.code_salle_id,
                                      date_examen=datetime(2027, 1, 18 + j, 8, 0), duree_minutes=180, type_examen='ECRIT',
                                      organisme='INTERNE', etablissement=self.etab))
        Examen.objects.bulk_create(examens)
        convocations = [
            Convocation(type_convocation='EXAMEN', destinataire_type='ETUDIANT', mle_etudiant=e, code_examen=ex,
                        objet=f'Convocation — {ex.lib_examen}', date_evenement=ex.date_examen, lieu=self.etab.lib_etab,
                        statut='ENVOYEE', message="Se présenter 30 minutes avant l'épreuve, muni de sa carte d'étudiant.")
            for ex in Examen.objects.filter(etablissement=self.etab, code_annee=self.cmd.annee)
            for e in self.repartition[ex.code_classe_id]]
        Convocation.objects.bulk_create(convocations)
        Examen.objects.filter(pk__in={c.code_examen_id for c in convocations}).update(convocation_envoyee=True)
        self.bilan(f'Partiels du semestre 1 : {len(examens)} épreuves, {len(convocations)} convocations')

    # ── Classes, salles, pauses ─────────────────────────────────────────────────
    def _structure(self):
        self.classes, self.domaine = {}, {}
        for i, (code, lib, niveau, dep, sp, domaine, _) in enumerate(self.conf['classes'], 1):
            salle, _ = Salle.objects.get_or_create(code_salle=f"{self.etab.code_etab[:3]}{i:02d}",
                                                   defaults={'lib_salle': f'Salle {i}', 'etablissement': self.etab})
            classe, _ = Classe.objects.update_or_create(code_classe=code, defaults={
                'lib_classe': lib, 'code_niveau_id': niveau, 'code_dep_id': dep, 'code_sp_id': sp,
                'code_salle': salle, 'eff_max': 40, 'etablissement': self.etab})
            self.classes[code], self.domaine[code] = classe, domaine
        if not PauseHoraire.objects.filter(etablissement=self.etab).exists():
            PauseHoraire.objects.bulk_create([PauseHoraire(etablissement=self.etab, libelle=l, h_debut=d, h_fin=f)
                                              for l, d, f in PAUSES])
        self.bilan(f'{len(self.classes)} classes et salles, pauses de l\'emploi du temps ; règle de passage : '
                   f'{self.etab.get_regle_lmd_display().lower()}')

    def _enseignants(self):
        self.pool = list(Enseignant.objects.filter(etablissement=self.etab))
        manque = 14 - len(self.pool)
        for i in range(max(0, manque)):
            sexe = random.choice('MF')
            nom, prenom = random.choice(NOMS_FAMILLE), random.choice(PRENOMS_M_FR if sexe == 'M' else PRENOMS_F_FR)
            self.pool.append(Enseignant.objects.create(
                mle_ens=f'{self.etab.code_etab}_E{i + 1:02d}', nom_ens=nom.upper(), prenom_ens=prenom, sexe=sexe,
                statut=random.choice(['PERMANENT', 'VACATAIRE']), etablissement=self.etab, tel_ens=tel(),
                email_ens=f'{prenom.lower()}.{nom.lower()}@{self.etab.code_etab.lower()}.cm'))
        self.bilan(f'Enseignants : {len(self.pool)} ({max(0, manque)} créés)')

    # ── Programme LMD : UE et ECUE de chaque classe ─────────────────────────────
    def _matiere(self, lib, module):
        if lib not in self.matieres:
            code = f'{self.etab.code_etab}M{len(self.matieres) + 1:03d}'
            self.matieres[lib], _ = Matiere.objects.get_or_create(code_matiere=code, defaults={
                'lib_matiere': lib, 'code_module_id': module, 'type_etab': 'SUPERIEUR'})
        return self.matieres[lib]

    def _programme(self):
        self.programme = {}   # (classe, semestre) → [(UE, [(matière, crédits)])]
        n_ue = 0
        for code, classe in self.classes.items():
            rang = int(''.join(ch for ch in classe.code_niveau.lib_niveau if ch.isdigit())[:1] or 1)
            themes = DOMAINES[self.domaine[code]]
            fin_de_cycle = classe.code_niveau.lib_niveau.startswith(('BTS 2', 'Licence 3'))
            for k, sem in enumerate(('S1', 'S2')):
                numero = 2 * (rang - 1) + k + 1
                choisis = [themes[(numero * 2 + j) % len(themes)] for j in range(4)]
                if fin_de_cycle and sem == 'S2':
                    choisis[-1] = STAGE
                choisis.append(TRANSVERSALES[numero % len(TRANSVERSALES)])
                ues = []
                for ordre, (lib, ecues, module) in enumerate(choisis, 1):
                    suffixe = '' if (lib, ecues, module) == STAGE else f' {ROMAINS[min(numero, 6)]}'
                    ue, _ = UniteEnseignement.objects.get_or_create(
                        code_classe=classe, semestre=sem, code_ue=f'{code[-6:]}{numero}{ordre}',
                        defaults={'lib_ue': f'{lib}{suffixe}', 'ordre': ordre, 'etablissement': self.etab})
                    credits = [4, 2] if (lib, ecues, module) == STAGE else [3, 3]
                    ues.append((ue, [(self._matiere(f'{e}{suffixe}', module), cr) for e, cr in zip(ecues, credits)]))
                    n_ue += 1
                self.programme[(code, sem)] = ues
        self.bilan(f'Programme : {n_ue} UE de 2 ECUE (30 crédits par semestre), {len(self.matieres)} matières')

    def _cours(self, annee):
        cours, i = [], 0
        for (code, sem), ues in self.programme.items():
            for ue, ecues in ues:
                for matiere, credits in ecues:
                    i += 1
                    cours.append(Cours(code_matiere=matiere, code_classe=self.classes[code], semestre=sem, code_annee=annee,
                                       ue=ue, credits=credits, quota_horaire=credits * 10, etablissement=self.etab,
                                       mle_ens=self.pool[(sum(map(ord, matiere.lib_matiere)) + i // 7) % len(self.pool)]))
        Cours.objects.bulk_create(cours)
        return list(Cours.objects.filter(etablissement=self.etab, code_annee=annee).select_related('code_classe'))

    # ── Étudiants ───────────────────────────────────────────────────────────────
    def _nouvel_etudiant(self, classe, entree):
        prefixe = self.conf['mle']
        dernier = (Etudiant.objects.filter(mle_etudiant__startswith=prefixe, etablissement=self.etab)
                   .aggregate(m=Max('mle_etudiant'))['m'])
        n = int(''.join(ch for ch in (dernier or '0') if ch.isdigit()) or 0) + 1
        sexe = random.choice('MF')
        nom = random.choice(NOMS_FAMILLE)
        rang = int(''.join(ch for ch in classe.code_niveau.lib_niveau if ch.isdigit())[:1] or 1)
        return Etudiant.objects.create(
            mle_etudiant=f'{prefixe}{n:04d}', nom=nom.upper(), prenom=random.choice(PRENOMS_M_FR if sexe == 'M' else PRENOMS_F_FR),
            sexe=sexe, date_naiss=date(entree - 18 - rang, random.randint(1, 12), random.randint(1, 28)), lieu='Yaoundé',
            region_or=random.choice(['CENTRE', 'OUEST', 'LITTORAL', 'SUD', 'NORD_OUEST']), nationalite='Camerounaise',
            nom_tuteur=f'{nom} {random.choice(PRENOMS_M_FR)}', tel=tel(), etablissement=self.etab,
            code_dep_id=classe.code_dep_id, code_sp_id=classe.code_sp_id)

    def _inscrire(self, etudiant, classe, annee, jour):
        pension = classe.code_niveau.code_pension
        return Inscription(code_classe=classe, mle_etudiant=etudiant, code_annee=annee, etablissement=self.etab,
                           date_inscription=jour, mt_inscription=int(pension.mt_inscription or 0) if pension else 0,
                           code_cycle_id=classe.code_niveau.code_cycle_id)

    def _annee_precedente(self):
        cmd = self.cmd
        deja = {i.mle_etudiant_id: i.code_classe_id for i in
                Inscription.objects.filter(etablissement=self.etab, code_annee=cmd.annee_prec)}
        # Étudiants existants sans inscription (ISTA : 300 fiches importées).
        libres = list(Etudiant.objects.filter(etablissement=self.etab).exclude(pk__in=deja)
                      .exclude(inscription__isnull=False).order_by('mle_etudiant'))
        self.repart_prec, nouvelles = defaultdict(list), []
        for code, *_reste, effectif in self.conf['classes']:
            classe = self.classes[code]
            self.repart_prec[code] = [Etudiant.objects.get(pk=m) for m, c in deja.items() if c == code]
            while len(self.repart_prec[code]) < effectif:
                e = libres.pop(0) if libres else self._nouvel_etudiant(classe, 2025)
                if libres is not None and e.code_dep_id is None:
                    Etudiant.objects.filter(pk=e.pk).update(code_dep_id=classe.code_dep_id, code_sp_id=classe.code_sp_id)
                self.repart_prec[code].append(e)
                nouvelles.append(self._inscrire(e, classe, cmd.annee_prec, datetime(2025, 9, random.randint(1, 12))))
        Inscription.objects.bulk_create(nouvelles)
        self.niveau = {e.pk: random.gauss(12.1, 2.3) for v in self.repart_prec.values() for e in v}
        cours = self._cours(cmd.annee_prec)
        normale, rattrapage = cmd.types['Session Normale'], cmd.types['Rattrapage']
        periodes = cmd.semestres[ANNEE_PREC]
        evaluations = []
        for c in cours:
            p = periodes[c.semestre]
            for e in self.repart_prec[c.code_classe_id]:
                note = max(3.0, min(19.5, round((self.niveau[e.pk] + random.gauss(0, 2.3)) * 4) / 4))
                evaluations.append(Evaluation(mle_etudiant=e, code_matiere_id=c.code_matiere_id, code_classe_id=c.code_classe_id,
                                              note=note, date_eval=p.date_fin - timedelta(days=12), code_periode=p,
                                              code_type_eval=normale, code_annee=cmd.annee_prec, etablissement=self.etab))
        Evaluation.objects.bulk_create(evaluations, batch_size=2000)
        evals = Evaluation.objects.filter(etablissement=self.etab)
        for code in self.classes:
            deliberer(evals, code, ANNEE_PREC)
        ajournes = set(Decision.objects.filter(etablissement=self.etab, code_annee=cmd.annee_prec, session='NORMALE',
                                               resultat='AJOURNE').values_list('mle_etudiant', flat=True))
        # Rattrapage : chaque étudiant ajourné repasse les ECUE de ses UE non acquises (ou sous 10).
        retakes = []
        for code in self.classes:
            for r in releve_lmd(evals, code, ANNEE_PREC):
                if r['mle_etudiant'] not in ajournes:
                    continue
                for s in r['semestres']:
                    p = periodes[s['semestre']]
                    for u in s['ues']:
                        for e in u['ecues']:
                            if e['moyenne'] is not None and (not u['acquise'] or e['moyenne'] < 10):
                                note = max(4.0, min(18.0, round((e['moyenne'] + random.gauss(2.0, 2.4)) * 4) / 4))
                                retakes.append(Evaluation(
                                    mle_etudiant_id=r['mle_etudiant'], code_matiere_id=e['code_matiere'], code_classe_id=code,
                                    note=note, date_eval=datetime(2026, 7, 6) + timedelta(days=random.randint(0, 4)),
                                    code_periode=p, code_type_eval=rattrapage, code_annee=cmd.annee_prec,
                                    etablissement=self.etab))
        Evaluation.objects.bulk_create(retakes, batch_size=2000)
        for code in self.classes:
            deliberer(evals, code, ANNEE_PREC, session='RATTRAPAGE')
        finales = dict(Decision.objects.filter(etablissement=self.etab, code_annee=cmd.annee_prec, session='RATTRAPAGE')
                       .values_list('mle_etudiant', 'resultat'))
        # Stages de fin de cycle (BTS 2, Licence 3) et scolarité payée.
        stages, paiements = [], []
        for code, eleves in self.repart_prec.items():
            classe = self.classes[code]
            fin = classe.code_niveau.lib_niveau.startswith(('BTS 2', 'Licence 3', 'L3'))
            tranches = list(classe.code_niveau.code_pension.tranche_set.order_by('code_tranche')) \
                if classe.code_niveau.code_pension_id else []
            for e in eleves:
                if fin:
                    stages.append(Stage(mle_etudiant=e, code_annee=cmd.annee_prec, entreprise=random.choice(ENTREPRISES),
                                        adresse_entreprise='Yaoundé', tuteur_entreprise=f'M. {random.choice(NOMS_FAMILLE)}',
                                        date_debut=date(2026, 3, 2), date_fin=date(2026, 5, 29),
                                        sujet=f'Stage de fin de cycle — {classe.code_sp.lib_sp}',
                                        type_stage='PFE' if 'Licence' in classe.code_niveau.lib_niveau else 'PROFESSIONNEL',
                                        note_stage=round(random.uniform(11, 17.5), 2), statut='VALIDE', etablissement=self.etab))
                for k, t in enumerate(tranches if random.random() < 0.9 else tranches[:-1]):
                    paiements.append(Paiement(mle_etudiant=e, code_annee=cmd.annee_prec, code_tranche=t, type_paiement='SCOLARITE',
                                              mt_paiement=t.mt_tranche, statut='PAYE', mode_paiement=random.choice(['ESPECES', 'MOBILE_MONEY', 'VIREMENT']),
                                              date_paiement=datetime(2025 + (k > 0), [10, 1, 4][k % 3], random.randint(1, 25)),
                                              obs_paiement='Scolarité', etablissement=self.etab))
        Stage.objects.bulk_create(stages)
        Paiement.objects.bulk_create(paiements)
        n = sum(len(v) for v in self.repart_prec.values())
        compte = lambda r: sum(1 for v in finales.values() if v == r)
        self.bilan(f'{ANNEE_PREC} : {n} étudiants inscrits, {len(cours)} cours (ECUE), {len(evaluations)} notes de session '
                   f'normale ; {len(ajournes)} ajournés au rattrapage ({len(retakes)} épreuves) ; décisions finales : '
                   f'{compte("ADMIS")} admis, {compte("REDOUBLE")} redoublants ; {len(stages)} stages, {len(paiements)} paiements')

    # ── 2026-2027 : réinscription avec l'assistant, puis nouveaux étudiants ───────
    def _reinscription(self):
        cmd = self.cmd
        proposition = reinscription.proposer(self.etab.code_etab, cmd.annee_prec, cmd.annee)
        lignes, partis = [], 0
        for groupe in proposition['groupes']:
            source = self.classes.get(groupe['code_classe'])
            for e in groupe['eleves']:
                cible = self.classes.get(e['proposition'])
                # Après le BTS, seuls ceux qui ont une Licence 3 de leur spécialité continuent (60 %).
                change_de_cycle = cible and source and cible.code_niveau.code_cycle_id != source.code_niveau.code_cycle_id
                garde = (e['coche'] and cible and cible.code_sp_id == source.code_sp_id
                         and (not change_de_cycle or random.random() < 0.6) and random.random() > 0.03)
                if garde:
                    lignes.append({'mle_etudiant': e['mle_etudiant'], 'code_classe': e['proposition']})
                else:
                    partis += 1
        bilan = reinscription.reinscrire(self.etab, cmd.annee_prec, cmd.annee, lignes,
                                         {t['niveau']: t['montant'] for t in proposition['tarifs']})
        nouveaux = []
        for code, classe in self.classes.items():
            lib = classe.code_niveau.lib_niveau
            if lib.startswith(('BTS 1', 'Licence 1', 'L1')):
                for _ in range(random.randint(22, 30)):
                    e = self._nouvel_etudiant(classe, 2026)
                    self.niveau[e.pk] = random.gauss(12.1, 2.3)
                    nouveaux.append(self._inscrire(e, classe, cmd.annee, datetime(2026, 9, random.randint(1, 14))))
        Inscription.objects.bulk_create(nouveaux)
        self.repartition = defaultdict(list)
        for i in Inscription.objects.filter(etablissement=self.etab, code_annee=cmd.annee).select_related('mle_etudiant'):
            self.repartition[i.code_classe_id].append(i.mle_etudiant)
            self.niveau.setdefault(i.mle_etudiant_id, random.gauss(12.1, 2.3))
        total = sum(len(v) for v in self.repartition.values())
        self.bilan(f'{ANNEE} : {bilan["inscrits"]} réinscrits par l\'assistant ({bilan["factures"]} factures de réinscription), '
                   f'{len(nouveaux)} nouveaux, {partis} départs (diplômés, redoublants partis) ; {total} étudiants')

    # ── Emploi du temps du semestre 1 ───────────────────────────────────────────
    def _emploi_du_temps(self):
        self.cours = self._cours(self.cmd.annee)
        occupe_ens, plannings = defaultdict(set), []
        for code, classe in self.classes.items():
            libres = [(j, k) for j in JOURS for k in range(len(CRENEAUX))]
            for c in [c for c in self.cours if c.code_classe_id == code and c.semestre == 'S1']:
                besoin = 2 if c.credits >= 3 else 1
                for s in [s for s in libres if s not in occupe_ens[c.mle_ens_id]][:besoin]:
                    libres.remove(s)
                    occupe_ens[c.mle_ens_id].add(s)
                    plannings.append(Planning(code_cours=c, type_planning='HEBDO', type_seance='CM', code_jour_id=s[0],
                                              h_debut=CRENEAUX[s[1]][0], h_fin=CRENEAUX[s[1]][1], code_salle_id=classe.code_salle_id))
        Planning.objects.bulk_create(plannings)
        self.bilan(f'Emploi du temps du semestre 1 : {len(plannings)} créneaux hebdomadaires (2 h), sans chevauchement de pause')

    def _fiches_de_notes(self):
        s1 = self.cmd.semestres[ANNEE]['S1']
        devoir = self.cmd.types['Devoir']
        statuts, reportees = defaultdict(int), 0
        for c in [c for c in self.cours if c.semestre == 'S1']:
            r = random.random()
            statut = 'VALIDE' if r < 0.6 else 'SOUMIS' if r < 0.8 else 'BROUILLON'
            fiche = FicheNotes.objects.create(
                code_matiere_id=c.code_matiere_id, code_classe_id=c.code_classe_id, mle_ens_id=c.mle_ens_id, code_periode=s1,
                code_annee=self.cmd.annee, code_type_eval=devoir, bareme=20, statut='BROUILLON', etablissement=self.etab,
                date_evaluation=date(2026, 10, 19) + timedelta(days=random.randint(0, 10)))
            FicheNotesDetail.objects.bulk_create([
                FicheNotesDetail(code_fiche=fiche, mle_etudiant=e,
                                 note=max(3.0, min(19.5, round((self.niveau[e.pk] + random.gauss(0, 2)) * 4) / 4)))
                for e in self.repartition[c.code_classe_id]])
            if statut == 'VALIDE':
                reportees += importer_fiche(fiche)
            fiche.statut = statut
            fiche.save(update_fields=['statut'])
            statuts[statut] += 1
        self.bilan(f'Fiches de notes (devoir du semestre 1) : {statuts["VALIDE"]} validées, {statuts["SOUMIS"]} soumises, '
                   f'{statuts["BROUILLON"]} en brouillon ; {reportees} notes reportées')

    # ── Finances 2026-2027 ──────────────────────────────────────────────────────
    def _finances(self):
        paiements, factures = [], []
        sequence = Facture.objects.filter(numero_facture__startswith=f'{self.etab.code_etab}-2627-').count()
        for code, eleves in self.repartition.items():
            pension = self.classes[code].code_niveau.code_pension
            if not pension:
                continue
            tranches = list(pension.tranche_set.order_by('code_tranche'))
            for e in eleves:
                r = random.random()
                verse = tranches[:1] if r < 0.75 else [] if r > 0.92 else tranches[:2]
                paye = sum(t.mt_tranche for t in verse)
                for t in verse:
                    paiements.append(Paiement(mle_etudiant=e, code_annee=self.cmd.annee, code_tranche=t, type_paiement='SCOLARITE',
                                              mt_paiement=t.mt_tranche, statut='PAYE', mode_paiement=random.choice(['ESPECES', 'MOBILE_MONEY', 'VIREMENT']),
                                              date_paiement=datetime(2026, random.choice([9, 10]), random.randint(1, 25)),
                                              obs_paiement='Scolarité', etablissement=self.etab))
                sequence += 1
                factures.append(Facture(numero_facture=f'{self.etab.code_etab}-2627-{sequence:04d}', mle_etudiant=e,
                                        code_annee=self.cmd.annee, date_emission=date(2026, 9, 14), montant_total=pension.mt_pension,
                                        montant_paye=paye, statut='PARTIELLEMENT_PAYEE' if paye else 'EN_ATTENTE',
                                        observations=pension.lib_pension, etablissement=self.etab))
        Paiement.objects.bulk_create(paiements)
        Facture.objects.bulk_create(factures)
        self.bilan(f'Finances {ANNEE} : {len(paiements)} paiements de scolarité, {len(factures)} factures')

    # ── Cartes et comptes ───────────────────────────────────────────────────────
    def _compte(self, login, role, nom_user):
        u, _ = Utilisateur.objects.update_or_create(login=login, defaults={
            'passwd': MOT_DE_PASSE, 'role': role, 'etablissement': self.etab, 'nom_user': nom_user})
        User.objects.get_or_create(username=login, defaults={'is_active': True})
        return u

    def _cartes_et_comptes(self):
        eleves = [e for v in self.repartition.values() for e in v]
        CarteEtudiant.objects.bulk_create([
            CarteEtudiant(mle_etudiant=e, code_annee=self.cmd.annee, numero_carte=f'{self.etab.code_etab}-2627-{e.pk}'[:30],
                          date_emission=date(2026, 10, 1), date_expiration=date(2027, 9, 30), statut='ACTIVE',
                          etablissement=self.etab) for e in eleves
            if not CarteEtudiant.objects.filter(mle_etudiant=e, code_annee=self.cmd.annee).exists()])
        prefixe = self.etab.code_etab.lower()
        n = 0
        for ens in [e for e in self.pool if not e.utilisateur_id]:
            n += 1
            ens.utilisateur = self._compte(f'{prefixe}_ens{n}', 'ENSEIGNANT', f'{ens.prenom_ens or ""} {ens.nom_ens}'.strip())
            ens.save(update_fields=['utilisateur'])
        comptes = []
        for i, code in enumerate(list(self.repartition)[:2], start=1):
            e = self.repartition[code][0]
            if not e.utilisateur_id:
                e.utilisateur = self._compte(f'{prefixe}_etu{i}', 'ETUDIANT', f'{e.prenom} {e.nom}')
                e.save(update_fields=['utilisateur'])
                comptes.append(f'{prefixe}_etu{i}')
        self.bilan(f'{len(eleves)} cartes d\'étudiant ; comptes : {n} enseignants ({prefixe}_ens1…), étudiants : '
                   f'{", ".join(comptes) or "—"}')
