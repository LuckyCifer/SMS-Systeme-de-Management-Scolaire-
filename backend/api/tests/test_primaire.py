"""
Primaire : maître titulaire (accès à toutes les matières de sa classe, reprise des cours),
délibération, niveaux officiels (SIL, CP… ; maternelle avant le primaire).
"""
from django.contrib.auth.hashers import make_password
from django.contrib.auth.models import User
from django.test import TestCase
from rest_framework.test import APIClient

from api.mixins import classes_titulaire, enseigne_dans_classe
from api.models import (Annee, Classe, Cours, Decision, Enseignant, Etablissement, Etudiant, Evaluation, Inscription,
                        Matiere, Module, NiveauScolaire, Periode, TypeEvaluation, Utilisateur)


class PrimaireTest(TestCase):
    def setUp(self):
        self.ecole = Etablissement.objects.create(code_etab='EPX', lib_etab='École', type_etab='PRIMAIRE', actif=True)
        self.lycee = Etablissement.objects.create(code_etab='LYX', lib_etab='Lycée', type_etab='SECONDAIRE', actif=True)
        self.annee = Annee.objects.create(code_annee='2026-2027', statut='EN COURS')
        self.periode = Periode.objects.create(lib_periode='Trimestre 1', code_annee=self.annee, type_etab='PRIMAIRE')
        self.type_eval = TypeEvaluation.objects.create(lib_type_eval='Composition')
        module = Module.objects.create(code_module='PRI', lib_module='Primaire')
        self.fra = Matiere.objects.create(code_matiere='FRA', lib_matiere='Français', code_module=module)
        self.mat = Matiere.objects.create(code_matiere='MAT', lib_matiere='Mathématiques', code_module=module)
        self.titulaire = Enseignant.objects.create(mle_ens='T1', nom_ens='Essama', etablissement=self.ecole)
        self.anglais = Enseignant.objects.create(mle_ens='T2', nom_ens='Smith', etablissement=self.ecole)
        self.etranger = Enseignant.objects.create(mle_ens='T3', nom_ens='Autre', etablissement=self.lycee)
        self.ce1a = Classe.objects.create(code_classe='CE1A', lib_classe='CE1 A', niveau_scolaire_id='CE1_FR',
                                          etablissement=self.ecole, titulaire=self.titulaire)
        self.ce1b = Classe.objects.create(code_classe='CE1B', lib_classe='CE1 B', niveau_scolaire_id='CE1_FR',
                                          etablissement=self.ecole)
        for i, classe in enumerate((self.ce1a, self.ce1b)):
            e = Etudiant.objects.create(mle_etudiant=f'E{i}', nom=f'E{i}', etablissement=self.ecole)
            Inscription.objects.create(mle_etudiant=e, code_classe=classe, code_annee=self.annee, etablissement=self.ecole)
            for matiere, note in ((self.fra, 12), (self.mat, 8 + 6 * i)):
                Evaluation.objects.create(mle_etudiant=e, code_matiere=matiere, code_classe=classe, note=note,
                                          code_periode=self.periode, code_type_eval=self.type_eval,
                                          code_annee=self.annee, etablissement=self.ecole)
        self.admin = self._client('adm', 'ADMIN', self.ecole)
        self.maitre = self._client('maitre', 'ENSEIGNANT', self.ecole, self.titulaire)

    def _client(self, login, role, etab, enseignant=None):
        u = Utilisateur.objects.create(login=login, passwd=make_password('x'), role=role, etablissement=etab)
        if enseignant:
            enseignant.utilisateur = u
            enseignant.save()
        c = APIClient()
        c.force_authenticate(user=User.objects.create_user(username=login, password='x'))
        return c

    # ── Maître titulaire ─────────────────────────────────────────────────────
    def test_titulaire_voit_toutes_les_matieres_de_sa_classe_seulement(self):
        self.assertEqual(classes_titulaire(self.titulaire), ['CE1A'])
        self.assertTrue(enseigne_dans_classe(self.titulaire, 'CE1A'))
        self.assertFalse(enseigne_dans_classe(self.titulaire, 'CE1B'))
        r = self.maitre.get('/api/evaluations/', {'page_size': 50})
        vues = {(e['code_classe'], e['code_matiere']) for e in r.data['results']}
        self.assertEqual(vues, {('CE1A', 'FRA'), ('CE1A', 'MAT')})

    def test_titulaire_sans_effet_au_secondaire(self):
        classe = Classe.objects.create(code_classe='6A', lib_classe='6ème A', etablissement=self.lycee,
                                       titulaire=self.etranger)
        self.assertEqual(classes_titulaire(self.etranger), [])
        self.assertFalse(enseigne_dans_classe(self.etranger, classe.code_classe))

    def test_changement_de_titulaire_reprend_ses_cours(self):
        sans_enseignant = Cours.objects.create(code_matiere=self.mat, code_classe=self.ce1b, code_annee=self.annee,
                                               semestre='AN', etablissement=self.ecole)
        specialiste = Cours.objects.create(code_matiere=self.fra, code_classe=self.ce1b, code_annee=self.annee,
                                           semestre='AN', mle_ens=self.anglais, etablissement=self.ecole)
        r = self.admin.patch('/api/classes/CE1B/', {'titulaire': 'T1'}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data['nom_titulaire'], 'Essama')
        sans_enseignant.refresh_from_db(); specialiste.refresh_from_db()
        self.assertEqual((sans_enseignant.mle_ens_id, specialiste.mle_ens_id), ('T1', 'T2'))

    def test_titulaire_d_une_autre_ecole_refuse(self):
        r = self.admin.patch('/api/classes/CE1B/', {'titulaire': 'T3'}, format='json')
        self.assertEqual(r.status_code, 400)

    def test_cours_sans_enseignant_revient_au_titulaire(self):
        r = self.admin.post('/api/cours/', {'code_matiere': 'MAT', 'code_classe': 'CE1A', 'code_annee': '2026-2027',
                                           'semestre': 'AN'},
                            format='json')
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(Cours.objects.get(pk=r.data['id']).mle_ens_id, 'T1')

    # ── Délibération ─────────────────────────────────────────────────────────
    def test_deliberation_au_primaire(self):
        r = self.admin.post('/api/decisions/generer/', {'code_classe': 'CE1A', 'code_annee': '2026-2027'}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(Decision.objects.get(mle_etudiant='E0').resultat, 'ADMIS')   # (12 + 8) / 2 = 10
        # Les documents (carnet, bulletin, relevé) lisent la décision d'UN élève : le filtre doit agir.
        self.admin.post('/api/decisions/generer/', {'code_classe': 'CE1B', 'code_annee': '2026-2027'}, format='json')
        r = self.admin.get('/api/decisions/', {'mle_etudiant': 'E1', 'code_annee': '2026-2027'})
        self.assertEqual([d['mle_etudiant'] for d in r.data['results']], ['E1'])
        r = self.admin.get('/api/inscriptions/', {'mle_etudiant': 'E1'})   # « Mon dossier »
        self.assertEqual([i['mle_etudiant'] for i in r.data['results']], ['E1'])

    # ── Tableau de bord ──────────────────────────────────────────────────────
    def test_repartition_par_niveau_au_tableau_de_bord(self):
        r = self.admin.get('/api/dashboard/stats/', {'code_annee': '2026-2027'})
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual([(d['lib_dep'], d['nb_et']) for d in r.data['repartition_deps']], [('CE1', 2)])

    # ── Niveaux officiels ────────────────────────────────────────────────────
    def test_niveaux_officiels(self):
        libelles = lambda systeme: list(NiveauScolaire.objects.filter(type_etab='PRIMAIRE', systeme=systeme)
                                        .order_by('ordre').values_list('lib_niveau', flat=True))
        self.assertEqual(libelles('FRANCOPHONE'), ['Petite Section', 'Moyenne Section', 'Grande Section',
                                                   'SIL', 'CP', 'CE1', 'CE2', 'CM1', 'CM2'])
        self.assertEqual(libelles('ANGLOPHONE'), ['Nursery 1', 'Nursery 2'] + [f'Class {i}' for i in range(1, 7)])


class GrilleEtAssiduiteTest(TestCase):
    def setUp(self):
        self.ecole = Etablissement.objects.create(code_etab='EPB', lib_etab='École', type_etab='PRIMAIRE',
                                                  systeme='BILINGUE', actif=True)
        self.annee = Annee.objects.create(code_annee='2026-2027', statut='EN COURS')
        module = Module.objects.create(code_module='PRI', lib_module='Primaire')
        for code in ('PRF_MAT', 'PRF_HG', 'PRF_DES', 'PRE_ENG', 'PRE_DRA', 'MAT_EOR'):
            Matiere.objects.get_or_create(code_matiere=code, defaults={'lib_matiere': code, 'code_module': module})

    def test_grille_primaire(self):
        from api.management.commands.grille_primaire import completer_grille
        from api.models import CoefficientMatiere
        self.assertGreater(completer_grille(self.ecole, self.annee), 0)
        self.assertEqual(completer_grille(self.ecole, self.annee), 0)   # rien en double
        coef = lambda niveau, matiere: CoefficientMatiere.objects.get(
            etablissement=self.ecole, niveau_scolaire=niveau, code_matiere=matiere).coef
        # Carnet : coefficient = maximum « Sur » / 10 (Mathématiques sur 40, Hist / Géo sur 50…).
        self.assertEqual((coef('CE1_FR', 'PRF_MAT'), coef('CE1_FR', 'PRF_HG'), coef('CE1_FR', 'PRF_DES')), (4, 5, 1))
        self.assertEqual((coef('G4_EN', 'PRE_ENG'), coef('G4_EN', 'PRE_DRA')), (5, 1))
        self.assertFalse(CoefficientMatiere.objects.filter(niveau_scolaire='G4_EN', code_matiere='PRF_MAT').exists())
        self.assertEqual(coef('PS_FR', 'MAT_EOR'), 1)

    def test_assiduite_eleve(self):
        from datetime import date
        from api.models import Appel, AppelLigne
        from api.vie_scolaire import assiduite_eleve
        classe = Classe.objects.create(code_classe='CE1', lib_classe='CE1', etablissement=self.ecole)
        e = Etudiant.objects.create(mle_etudiant='E1', nom='E1', etablissement=self.ecole)
        for jour, creneau, statut, justifiee in ((5, 'MATIN', 'ABSENT', True), (5, 'APRES_MIDI', 'ABSENT', False),
                                                 (6, 'MATIN', 'RETARD', False), (20, 'MATIN', 'ABSENT', False)):
            appel = Appel.objects.create(etablissement=self.ecole, code_classe=classe, date=date(2026, 10, jour), creneau=creneau)
            AppelLigne.objects.create(appel=appel, mle_etudiant=e, statut=statut, justifiee=justifiee)
        self.assertEqual(assiduite_eleve('E1', '2026-10-01', '2026-10-15'),
                         {'demi_journees_appel': 3, 'demi_journees_justifiees': 1, 'demi_journees_non_justifiees': 1,
                          'retards': 1})


class MoisPrimaireTest(TestCase):
    def test_generer_mois(self):
        from datetime import datetime
        from api.notes import generer_mois
        annee = Annee.objects.create(code_annee='2026-2027', statut='EN COURS')
        for debut, fin in (((2026, 9, 14), (2026, 12, 18)), ((2027, 1, 4), (2027, 3, 26)), ((2027, 4, 5), (2027, 6, 11))):
            Periode.objects.create(lib_periode='Trimestre', code_annee=annee, type_etab='PRIMAIRE',
                                   date_debut=datetime(*debut), date_fin=datetime(*fin))
        self.assertEqual(generer_mois('2026-2027'), 9)
        self.assertEqual(generer_mois('2026-2027'), 0)   # déjà faits
        mois = list(Periode.objects.filter(periode_parent__isnull=False).order_by('date_debut'))
        self.assertEqual([m.lib_periode for m in mois],
                         ['Octobre', 'Novembre', 'Décembre', 'Janvier', 'Février', 'Mars', 'Avril', 'Mai', 'Juin'])
        # La rentrée de septembre est rattachée à octobre.
        self.assertEqual((mois[0].date_debut.date().isoformat(), mois[0].date_fin.date().isoformat()),
                         ('2026-09-14', '2026-10-31'))
