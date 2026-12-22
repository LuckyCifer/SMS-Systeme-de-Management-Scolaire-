"""
Primaire, bulletin par compétences (modèle F.I.B.S) : appréciation A+, séquences du
primaire à côté des mois, périodes visibles selon le modèle de l'école, moyenne d'un
trimestre noté par séquences, et commande passer_competences.
"""
from datetime import datetime
from io import StringIO

from django.contrib.auth.hashers import make_password
from django.contrib.auth.models import User
from django.core.management import call_command
from django.test import TestCase
from rest_framework.test import APIClient

from api.models import (Annee, Classe, CoefficientMatiere, Cours, Enseignant, Etablissement, Etudiant, Evaluation,
                        Inscription, Periode, TypeEvaluation, Utilisateur)
from api.notes import appreciation_depuis_note, generer_mois, generer_sequences


class BulletinCompetencesTest(TestCase):
    def setUp(self):
        self.dorcas = Etablissement.objects.create(code_etab='DOR', lib_etab='Dorcas', type_etab='PRIMAIRE', actif=True)
        self.fibs = Etablissement.objects.create(code_etab='FIBS', lib_etab='FIBS', type_etab='PRIMAIRE', actif=True,
                                                 bulletin_primaire='COMPETENCES')
        self.annee = Annee.objects.create(code_annee='2026-2027', statut='EN COURS')
        self.t1 = Periode.objects.create(lib_periode='Trimestre 1', code_annee=self.annee, type_etab='PRIMAIRE',
                                         type_periode='ORDINAIRE', date_debut=datetime(2026, 9, 14),
                                         date_fin=datetime(2026, 12, 18))
        self.type_eval = TypeEvaluation.objects.create(lib_type_eval='Composition')
        self.maitre = Enseignant.objects.create(mle_ens='M1', nom_ens='Ngono', etablissement=self.fibs)
        self.cp = Classe.objects.create(code_classe='CPB', lib_classe='CP B', niveau_scolaire_id='CP2_FR',
                                        etablissement=self.fibs, titulaire=self.maitre)
        self.cm2 = Classe.objects.create(code_classe='CM2A', lib_classe='CM2 A', niveau_scolaire_id='CM2_FR',
                                         etablissement=self.fibs)

    def _client(self, login, etab):
        Utilisateur.objects.create(login=login, passwd=make_password('x'), role='ADMIN', etablissement=etab)
        c = APIClient()
        c.force_authenticate(user=User.objects.create_user(username=login, password='x'))
        return c

    def test_appreciation_a_plus(self):
        self.assertEqual([appreciation_depuis_note(n) for n in (9.99, 10, 14.99, 15, 17.99, 18, 20)],
                         ['NA', 'ECA', 'ECA', 'A', 'A', 'A+', 'A+'])

    def test_sequences_et_mois_coexistent(self):
        self.assertEqual(generer_sequences('2026-2027', 'PRIMAIRE'), 2)
        self.assertEqual(generer_mois('2026-2027'), 3)          # les séquences n'empêchent pas les mois
        self.assertEqual(generer_sequences('2026-2027', 'PRIMAIRE'), 0)   # relançable
        self.assertEqual(generer_mois('2026-2027'), 0)
        libs = sorted(self.t1.sous_periodes.values_list('lib_periode', flat=True))
        self.assertEqual(libs, ['Décembre', 'Novembre', 'Octobre', 'Séquence 1', 'Séquence 2'])

    def test_periodes_selon_le_modele_de_l_ecole(self):
        generer_sequences('2026-2027', 'PRIMAIRE')
        generer_mois('2026-2027')
        libs = lambda c: {p['lib_periode'] for p in c.get('/api/periodes/', {'page_size': 50}).json()['results']}
        self.assertEqual(libs(self._client('adm_dor', self.dorcas)), {'Trimestre 1', 'Octobre', 'Novembre', 'Décembre'})
        self.assertEqual(libs(self._client('adm_fibs', self.fibs)), {'Trimestre 1', 'Séquence 1', 'Séquence 2'})

    def test_generer_sequences_du_primaire_par_l_api(self):
        r = self._client('adm_fibs', self.fibs).post('/api/periodes/generer-sequences/', {'code_annee': '2026-2027'},
                                                     format='json')
        self.assertEqual(r.json()['creees'], 2)
        self.assertEqual(self.t1.sous_periodes.filter(type_etab='PRIMAIRE').count(), 2)

    def test_trimestre_note_par_sequences(self):
        generer_sequences('2026-2027', 'PRIMAIRE')
        generer_mois('2026-2027')                 # mois sans notes : ignorés
        call_command('passer_competences', etab=['FIBS'], appliquer=True, stdout=StringIO())
        eleve = Etudiant.objects.create(mle_etudiant='E1', nom='Atangana', etablissement=self.fibs)
        Inscription.objects.create(mle_etudiant=eleve, code_classe=self.cp, code_annee=self.annee, etablissement=self.fibs)
        s1, s2 = self.t1.sous_periodes.filter(lib_periode__startswith='Séquence').order_by('date_debut')
        for periode, lecture, problemes in ((s1, 20, 18), (s2, 16, 14)):
            for matiere, note in (('PRC_LEC', lecture), ('PRC_PRB', problemes)):
                Evaluation.objects.create(mle_etudiant=eleve, code_matiere_id=matiere, code_classe=self.cp, note=note,
                                          code_periode=periode, code_type_eval=self.type_eval, code_annee=self.annee,
                                          etablissement=self.fibs)
        self.assertEqual(Evaluation.objects.get(code_periode=s1, code_matiere='PRC_LEC').appreciation, 'A+')
        client = self._client('adm_fibs', self.fibs)
        r = client.get('/api/evaluations/moyennes/', {'code_classe': 'CPB', 'code_periode': self.t1.pk}).json()[0]
        moy = {m['code_matiere']: m['moyenne'] for m in r['matieres']}
        self.assertEqual(moy, {'PRC_LEC': 18.0, 'PRC_PRB': 16.0})
        # Lecture /10 (coef 1) et Problèmes /40 (coef 4) : (18 × 1 + 16 × 4) / 5.
        self.assertEqual(r['moyenne_generale'], 16.4)
        self.assertEqual(r['total_points'] / 2, 41.0)   # 9/10 + 32/40 sur le bulletin
        self.assertEqual(r['appreciation_generale'], 'A')

    def test_passer_competences(self):
        out = StringIO()
        call_command('passer_competences', etab=['FIBS'], stdout=out)          # aperçu : rien n'est gardé
        self.fibs.refresh_from_db(fields=['bulletin_primaire'])
        self.assertFalse(CoefficientMatiere.objects.exists())
        call_command('passer_competences', etab=['DOR'], appliquer=True, stdout=out)
        self.dorcas.refresh_from_db()
        self.assertEqual(self.dorcas.bulletin_primaire, 'COMPETENCES')
        call_command('passer_competences', etab=['FIBS'], appliquer=True, stdout=out)
        grille = lambda niveau: dict(CoefficientMatiere.objects.filter(etablissement=self.fibs, niveau_scolaire=niveau)
                                     .values_list('code_matiere', 'coef'))
        cp, cm2 = grille('CP2_FR'), grille('CM2_FR')
        self.assertEqual(sum(cp.values()) * 10, 330)               # total du bulletin de CP du modèle
        self.assertEqual(cp['PRC_PRB'], 4)
        self.assertNotIn('PRC_HIS', cp)
        self.assertEqual(cm2['PRC_HIS'], 1)
        cours_cp = Cours.objects.filter(code_classe=self.cp, code_annee=self.annee)
        self.assertEqual(cours_cp.count(), len(cp))
        self.assertEqual(set(cours_cp.values_list('mle_ens', flat=True)), {'M1'})
        self.assertEqual(set(cours_cp.values_list('semestre', flat=True)), {'AN'})
        avant = (CoefficientMatiere.objects.count(), Cours.objects.count())
        call_command('passer_competences', etab=['FIBS'], appliquer=True, stdout=out)   # relançable sans doublon
        self.assertEqual((CoefficientMatiere.objects.count(), Cours.objects.count()), avant)

    def test_annee_sans_sequences_garde_ses_mois(self):
        # Année d'avant le passage aux compétences : notée par mois, ses mois restent visibles.
        ancienne = Annee.objects.create(code_annee='2025-2026', statut='CLOTUREE')
        t = Periode.objects.create(lib_periode='Trimestre 1', code_annee=ancienne, type_etab='PRIMAIRE',
                                   type_periode='ORDINAIRE', date_debut=datetime(2025, 9, 8), date_fin=datetime(2025, 12, 19))
        generer_mois('2025-2026')
        generer_sequences('2026-2027', 'PRIMAIRE')
        generer_mois('2026-2027')
        client = self._client('adm_fibs', self.fibs)
        libs = lambda annee: {p['lib_periode'] for p in client.get('/api/periodes/', {'page_size': 50, 'code_annee': annee})
                              .json()['results']}
        self.assertEqual(libs('2025-2026'), {'Trimestre 1', 'Octobre', 'Novembre', 'Décembre'})
        self.assertEqual(libs('2026-2027'), {'Trimestre 1', 'Séquence 1', 'Séquence 2'})
        self.assertEqual(t.sous_periodes.count(), 3)
