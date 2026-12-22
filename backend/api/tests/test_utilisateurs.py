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


class CompteEleveTest(TestCase):
    """Compte ÉLÈVE relié à sa fiche (Etudiant.utilisateur) depuis la page Utilisateurs, et
    commande relier_comptes_eleves pour les comptes existants."""

    def setUp(self):
        from api.models import Etudiant
        self.ecole = Etablissement.objects.create(code_etab='EC', lib_etab='École', type_etab='PRIMAIRE', actif=True)
        self.autre = Etablissement.objects.create(code_etab='AU', lib_etab='Autre', type_etab='PRIMAIRE', actif=True)
        self.e1 = Etudiant.objects.create(mle_etudiant='E1', nom='Tankeu', prenom='Sandrine', etablissement=self.ecole)
        self.e2 = Etudiant.objects.create(mle_etudiant='E2', nom='Mbarga', prenom='Jean-Pierre', etablissement=self.ecole)
        self.ailleurs = Etudiant.objects.create(mle_etudiant='X1', nom='Autre', prenom='Élève', etablissement=self.autre)
        Utilisateur.objects.create(login='adm', passwd=make_password('x'), role='ADMIN', etablissement=self.ecole)
        self.admin = APIClient()
        self.admin.force_authenticate(user=User.objects.create_user(username='adm', password='x'))

    def creer(self, login, mle, role='ETUDIANT'):
        return self.admin.post('/api/utilisateurs/', {'login': login, 'passwd': 'x', 'nom_user': login, 'role': role,
                                                      'mle_etudiant': mle}, format='json')

    def test_compte_relie_a_sa_fiche_et_voit_ses_donnees(self):
        r = self.creer('sandrine', 'E1')
        self.assertEqual(r.status_code, 201, r.content)
        self.e1.refresh_from_db()
        self.assertEqual(self.e1.utilisateur_id, 'sandrine')
        ligne = next(u for u in self.admin.get('/api/utilisateurs/').json()['results'] if u['login'] == 'sandrine')
        self.assertEqual((ligne['mle_etudiant'], ligne['nom_eleve']), ('E1', 'TANKEU Sandrine'))
        # Le compte élève voit sa propre fiche, et elle seule.
        eleve = APIClient()
        eleve.force_authenticate(user=User.objects.get_or_create(username='sandrine')[0])
        fiches = eleve.get('/api/etudiants/').json()
        self.assertEqual([e['mle_etudiant'] for e in fiches.get('results', fiches)], ['E1'])

    def test_fiche_d_une_autre_ecole_ou_deja_reliee_refusee(self):
        self.assertEqual(self.creer('pirate', 'X1').status_code, 400)
        self.creer('sandrine', 'E1')
        r = self.creer('double', 'E1')
        self.assertEqual(r.status_code, 400)
        self.assertIn('sandrine', str(r.content))
        self.assertFalse(Utilisateur.objects.filter(login='double').exists())   # rien n'est créé

    def test_changer_ou_retirer_la_fiche(self):
        self.creer('compte', 'E1')
        r = self.admin.patch('/api/utilisateurs/compte/', {'mle_etudiant': 'E2'}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        self.e1.refresh_from_db(); self.e2.refresh_from_db()
        self.assertEqual((self.e1.utilisateur_id, self.e2.utilisateur_id), (None, 'compte'))
        # Un compte qui n'est plus élève n'est plus relié à aucune fiche.
        self.admin.patch('/api/utilisateurs/compte/', {'role': 'ENSEIGNANT'}, format='json')
        self.e2.refresh_from_db()
        self.assertIsNone(self.e2.utilisateur_id)

    def test_commande_relier_comptes_eleves(self):
        from io import StringIO
        from django.core.management import call_command
        from api.models import Etudiant
        Utilisateur.objects.create(login='E2', passwd='x', nom_user='Quelconque', role='ETUDIANT', etablissement=self.ecole)
        Utilisateur.objects.create(login='sandrine', passwd='x', nom_user='TANKEU Sandrine', role='ETUDIANT',
                                   etablissement=self.ecole)
        Utilisateur.objects.create(login='inconnu', passwd='x', nom_user='Personne Inconnue', role='ETUDIANT',
                                   etablissement=self.ecole)
        out = StringIO()
        call_command('relier_comptes_eleves', stdout=out)              # aperçu : rien n'est gardé
        self.assertFalse(Etudiant.objects.filter(utilisateur__isnull=False).exists())
        call_command('relier_comptes_eleves', appliquer=True, stdout=out)
        liens = dict(Etudiant.objects.filter(utilisateur__isnull=False).values_list('pk', 'utilisateur'))
        self.assertEqual(liens, {'E2': 'E2', 'E1': 'sandrine'})           # par matricule, puis par nom
        self.assertIn('inconnu', out.getvalue())
