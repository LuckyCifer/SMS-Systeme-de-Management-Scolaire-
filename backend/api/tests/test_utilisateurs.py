"""
Comptes utilisateurs : un compte est rattaché à l'école connectée (son type s'en déduit,
le client ne le choisit pas) ; seul un SUPER_ADMIN gère les comptes SUPER_ADMIN.
"""
from django.contrib.auth.hashers import check_password, make_password
from django.contrib.auth.models import User
from django.test import TestCase
from rest_framework.test import APIClient

from api.models import Etablissement, Utilisateur


class UtilisateursTest(TestCase):
    def setUp(self):
        self.lycee = Etablissement.objects.create(code_etab='LYC', lib_etab='Lycée', type_etab='SECONDAIRE', actif=True)
        self.autre = Etablissement.objects.create(code_etab='AUT', lib_etab='Autre', type_etab='PRIMAIRE', actif=True)
        self.admin = self._client('adm', 'ADMIN', self.lycee)
        self.sa = self._client('sa', 'SUPER_ADMIN', None)

    def _client(self, login, role, etab):
        Utilisateur.objects.create(login=login, passwd=make_password('x'), role=role, etablissement=etab)
        c = APIClient()
        c.force_authenticate(user=User.objects.create_user(username=login, password='x'))
        return c

    def test_admin_cree_un_compte_eleve_dans_son_ecole(self):
        # L'ancien formulaire envoyait type_etab='SECONDAIRE' et une autre école : ignorés.
        r = self.admin.post('/api/utilisateurs/', {
            'login': 'eleve1', 'passwd': 'secret', 'nom_user': 'Élève Un', 'role': 'ETUDIANT',
            'type_etab': 'SECONDAIRE', 'etablissement': 'AUT'}, format='json')
        self.assertEqual(r.status_code, 201, r.content)
        u = Utilisateur.objects.get(login='eleve1')
        self.assertEqual(u.etablissement_id, 'LYC')
        self.assertTrue(check_password('secret', u.passwd))
        liste = self.admin.get('/api/utilisateurs/').json()
        liste = liste.get('results', liste) if isinstance(liste, dict) else liste
        ligne = next(x for x in liste if x['login'] == 'eleve1')
        self.assertEqual(ligne['type_etab'], 'SECONDAIRE')
        self.assertEqual(ligne['lib_etablissement'], 'Lycée')

    def test_super_admin_cree_dans_l_ecole_connectee(self):
        r = self.sa.post('/api/utilisateurs/', {'login': 'ens1', 'passwd': 'x', 'role': 'ENSEIGNANT'},
                         format='json', HTTP_X_ETABLISSEMENT_ID='AUT')
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(Utilisateur.objects.get(login='ens1').etablissement_id, 'AUT')
        r = self.sa.post('/api/utilisateurs/', {'login': 'sa2', 'passwd': 'x', 'role': 'SUPER_ADMIN'},
                         format='json', HTTP_X_ETABLISSEMENT_ID='AUT')
        self.assertEqual(r.status_code, 201, r.content)
        self.assertIsNone(Utilisateur.objects.get(login='sa2').etablissement_id)

    def test_mot_de_passe_obligatoire_a_la_creation_seulement(self):
        r = self.admin.post('/api/utilisateurs/', {'login': 'e2', 'passwd': '', 'role': 'ETUDIANT'}, format='json')
        self.assertEqual(r.status_code, 400)
        self.admin.post('/api/utilisateurs/', {'login': 'e2', 'passwd': 'p1', 'role': 'ETUDIANT'}, format='json')
        r = self.admin.put('/api/utilisateurs/e2/', {'login': 'e2', 'passwd': '', 'nom_user': 'Deux',
                                                     'role': 'ETUDIANT'}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        u = Utilisateur.objects.get(login='e2')
        self.assertTrue(check_password('p1', u.passwd))
        self.assertEqual(u.nom_user, 'Deux')

    def test_admin_ne_gere_pas_les_super_admins(self):
        r = self.admin.post('/api/utilisateurs/', {'login': 'pirate', 'passwd': 'x', 'role': 'SUPER_ADMIN'},
                            format='json')
        self.assertEqual(r.status_code, 403)
        r = self.admin.put('/api/utilisateurs/sa/', {'login': 'sa', 'passwd': 'nouveau', 'role': 'SUPER_ADMIN'},
                           format='json')
        self.assertEqual(r.status_code, 403)
        self.assertTrue(check_password('x', Utilisateur.objects.get(login='sa').passwd))
        self.assertEqual(self.admin.delete('/api/utilisateurs/sa/').status_code, 403)
        # Promotion d'un compte de l'école en SUPER_ADMIN : refusée aussi.
        self.admin.post('/api/utilisateurs/', {'login': 'e3', 'passwd': 'x', 'role': 'ETUDIANT'}, format='json')
        r = self.admin.patch('/api/utilisateurs/e3/', {'role': 'SUPER_ADMIN'}, format='json')
        self.assertEqual(r.status_code, 403)

    def test_liste_et_recherche_serveur(self):
        # Plus de comptes qu'une page (20) : tous accessibles, et la recherche porte sur la base.
        for i in range(25):
            Utilisateur.objects.create(login=f'u{i:02d}', passwd='x', nom_user=f'Personne {i}',
                                       role='ENSEIGNANT', etablissement=self.lycee)
        Utilisateur.objects.create(login='Sandrine', passwd='x', nom_user='TANKEU', role='ETUDIANT',
                                   etablissement=self.lycee)
        r = self.admin.get('/api/utilisateurs/', {'page_size': 100}).json()
        self.assertIn('Sandrine', [u['login'] for u in r['results']])
        r = self.admin.get('/api/utilisateurs/', {'search': 'tankeu'}).json()
        self.assertEqual([u['login'] for u in r['results']], ['Sandrine'])
        for terme in ('élève', 'Pupil', 'étudiant'):
            r = self.admin.get('/api/utilisateurs/', {'search': terme}).json()
            self.assertEqual([u['login'] for u in r['results']], ['Sandrine'], terme)
