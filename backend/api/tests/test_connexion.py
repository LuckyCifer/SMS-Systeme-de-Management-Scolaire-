"""
Limitation des tentatives de connexion (SmsLoginView) : après 5 échecs sur un identifiant,
ou 20 depuis une même adresse, la connexion est refusée (429) pendant 15 minutes, même avec
le bon mot de passe ; une connexion réussie remet à zéro le compteur de l'identifiant.
"""
from django.contrib.auth.hashers import make_password
from django.core.cache import cache
from django.test import TestCase
from rest_framework.test import APIClient

from api.models import Etablissement, Utilisateur
from api.views import ECHECS_MAX_IDENTIFIANT, ECHECS_MAX_IP

URL = '/api/auth/sms-login/'


class LimitationConnexionTest(TestCase):
    def setUp(self):
        cache.clear()
        ecole = Etablissement.objects.create(code_etab='EC', lib_etab='École', type_etab='PRIMAIRE', actif=True)
        for login in ('maitre', 'autre'):
            Utilisateur.objects.create(login=login, passwd=make_password('bon-mdp'), role='ENSEIGNANT', etablissement=ecole)
        self.client = APIClient()

    def essai(self, login, mdp, ip='10.0.0.1'):
        return self.client.post(URL, {'login': login, 'password': mdp}, format='json', REMOTE_ADDR=ip).status_code

    def test_blocage_apres_echecs_sur_un_identifiant(self):
        for _ in range(ECHECS_MAX_IDENTIFIANT):
            self.assertEqual(self.essai('maitre', 'faux'), 401)
        # Bloqué, même avec le bon mot de passe et depuis une autre adresse.
        self.assertEqual(self.essai('maitre', 'bon-mdp', ip='10.0.0.2'), 429)
        # Les autres comptes ne sont pas touchés.
        self.assertEqual(self.essai('autre', 'bon-mdp', ip='10.0.0.2'), 200)

    def test_connexion_reussie_remet_a_zero(self):
        for _ in range(ECHECS_MAX_IDENTIFIANT - 1):
            self.essai('maitre', 'faux')
        self.assertEqual(self.essai('maitre', 'bon-mdp'), 200)
        for _ in range(ECHECS_MAX_IDENTIFIANT - 1):
            self.assertEqual(self.essai('maitre', 'faux'), 401)
        self.assertEqual(self.essai('maitre', 'bon-mdp'), 200)

    def test_blocage_d_une_adresse(self):
        # Identifiants inconnus tous différents : seule la limite par adresse s'applique.
        for i in range(ECHECS_MAX_IP):
            self.assertEqual(self.essai(f'inconnu{i}', 'x', ip='10.9.9.9'), 401)
        self.assertEqual(self.essai('maitre', 'bon-mdp', ip='10.9.9.9'), 429)
        self.assertEqual(self.essai('maitre', 'bon-mdp', ip='10.0.0.3'), 200)
