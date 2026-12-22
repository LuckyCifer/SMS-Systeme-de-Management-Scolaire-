"""
Comptages du tableau de bord et de la page Paiements : jamais plus d'inscriptions que
d'élèves, et une scolarité ou une inscription payée en plusieurs tranches compte pour
un seul paiement (un dossier par élève × année × type).
"""
from django.contrib.auth.hashers import make_password
from django.contrib.auth.models import User
from django.test import TestCase
from rest_framework.test import APIClient

from api.models import Annee, Classe, Etablissement, Etudiant, Inscription, Paiement, Utilisateur


class ComptagesTest(TestCase):
    def setUp(self):
        self.ecole = Etablissement.objects.create(code_etab='SUP', lib_etab='École', type_etab='SUPERIEUR', actif=True)
        self.a1 = Annee.objects.create(code_annee='2025-2026', statut='CLOTUREE')
        self.a2 = Annee.objects.create(code_annee='2026-2027', statut='EN COURS')
        Classe.objects.create(code_classe='L1', lib_classe='Licence 1', etablissement=self.ecole)
        Classe.objects.create(code_classe='L2', lib_classe='Licence 2', etablissement=self.ecole)
        for mle in ('E1', 'E2', 'E3'):
            Etudiant.objects.create(mle_etudiant=mle, nom=mle, etablissement=self.ecole)
            Inscription.objects.create(mle_etudiant_id=mle, code_classe_id='L1', code_annee=self.a1,
                                       etablissement=self.ecole)
        # E1 et E2 sont réinscrits l'année suivante.
        for mle in ('E1', 'E2'):
            Inscription.objects.create(mle_etudiant_id=mle, code_classe_id='L2', code_annee=self.a2,
                                       etablissement=self.ecole)

        def payer(mle, type_paiement, statut, montant=10000):
            Paiement.objects.create(mle_etudiant_id=mle, code_annee=self.a1, type_paiement=type_paiement,
                                    statut=statut, mt_paiement=montant, etablissement=self.ecole)
        # E1 : inscription en deux tranches payées, scolarité en trois tranches payées.
        payer('E1', 'INSCRIPTION', 'PAYE'); payer('E1', 'INSCRIPTION', 'PAYE')
        payer('E1', 'SCOLARITE', 'PAYE'); payer('E1', 'SCOLARITE', 'PAYE'); payer('E1', 'SCOLARITE', 'PAYE')
        # E2 : inscription payée, scolarité : une tranche payée, une impayée → partiel.
        payer('E2', 'INSCRIPTION', 'PAYE')
        payer('E2', 'SCOLARITE', 'PAYE'); payer('E2', 'SCOLARITE', 'IMPAYE')
        # E3 : scolarité en deux tranches impayées, plus une tranche annulée (ignorée).
        payer('E3', 'SCOLARITE', 'IMPAYE'); payer('E3', 'SCOLARITE', 'IMPAYE'); payer('E3', 'SCOLARITE', 'ANNULE')

        Utilisateur.objects.create(login='adm', passwd=make_password('x'), role='ADMIN', etablissement=self.ecole)
        self.client = APIClient()
        self.client.force_authenticate(user=User.objects.create_user(username='adm', password='x'))

    def test_tableau_de_bord_inscriptions_de_l_annee(self):
        s = self.client.get('/api/dashboard/stats/', {'code_annee': '2026-2027'}).json()
        self.assertEqual(s['nb_etudiants'], 3)
        self.assertEqual(s['nb_inscriptions'], 2)
        self.assertLessEqual(s['nb_inscriptions'], s['nb_etudiants'])
        s = self.client.get('/api/dashboard/stats/', {'code_annee': '2025-2026'}).json()
        self.assertEqual(s['nb_inscriptions'], 3)

    def test_tableau_de_bord_impayes_par_dossier(self):
        s = self.client.get('/api/dashboard/stats/', {'code_annee': '2025-2026'}).json()
        # Seul E3 n'a rien payé de sa scolarité (deux tranches impayées = un dossier).
        self.assertEqual(s['nb_impayes'], 1)

    def test_stats_paiements_par_dossier(self):
        s = self.client.get('/api/paiements/stats/', {'code_annee': '2025-2026'}).json()
        # Dossiers payés : inscription E1, scolarité E1, inscription E2.
        self.assertEqual(s['nb_payes'], 3)
        self.assertEqual(s['nb_partiels'], 1)
        self.assertEqual(s['nb_impayes'], 1)
        self.assertEqual(s['nb_inscriptions'], 2)
        self.assertEqual(s['total_encaisse'], 70000)
