"""
Réinscription d'une année sur la suivante (api/reinscription.py) : classe proposée selon
la décision de fin d'année, tarif par niveau modifiable chaque année et facturé, et
passage d'année réservé au SUPER_ADMIN (les années sont communes à toutes les écoles).
"""
from django.contrib.auth.hashers import make_password
from django.contrib.auth.models import User
from django.test import TestCase
from rest_framework.test import APIClient

from api.models import (Annee, Classe, Cycle, Decision, Departement, Etablissement, Etudiant, Facture, Frais,
                        Inscription, Niveau, NiveauScolaire, Pension, Utilisateur)

NIVEAUX = [('6EME_FR', '6ème', 1), ('5EME_FR', '5ème', 2), ('2NDE_FR', '2nde', 5),
           ('1ERE_FR', '1ère', 6), ('TLE_FR', 'Terminale', 7)]


class ReinscriptionTest(TestCase):
    def setUp(self):
        for code, lib, ordre in NIVEAUX:
            NiveauScolaire.objects.get_or_create(code_niveau=code, defaults={
                'lib_niveau': lib, 'type_etab': 'SECONDAIRE', 'systeme': 'FRANCOPHONE', 'ordre': ordre})
        self.lycee = Etablissement.objects.create(code_etab='LYC', lib_etab='Lycée', type_etab='SECONDAIRE', actif=True)
        self.autre = Etablissement.objects.create(code_etab='AUT', lib_etab='Autre', type_etab='SECONDAIRE', actif=True)
        self.a1 = Annee.objects.create(code_annee='2026-2027', statut='EN COURS')
        self.a2 = Annee.objects.create(code_annee='2027-2028', statut='PLANIFIEE')
        for code, lib, niveau in (('6A', '6ème A', '6EME_FR'), ('5A', '5ème A', '5EME_FR'), ('5B', '5ème B', '5EME_FR'),
                                  ('1C', '1ère C', '1ERE_FR'), ('TA', 'Tle A', 'TLE_FR'), ('TC', 'Tle C', 'TLE_FR')):
            Classe.objects.create(code_classe=code, lib_classe=lib, niveau_scolaire_id=niveau, etablissement=self.lycee,
                                  serie='C' if code in ('1C', 'TC') else 'A' if code == 'TA' else None)
        Classe.objects.create(code_classe='X5', lib_classe='5ème', niveau_scolaire_id='5EME_FR', etablissement=self.autre)
        eleves = {'E1': ('6A', 'ADMIS'), 'E2': ('6A', 'REDOUBLE'), 'E3': ('6A', 'EXCLU'), 'E4': ('6A', None),
                  'E5': ('TC', 'ADMIS'), 'E6': ('1C', 'ADMIS'), 'E7': ('6A', 'ADMIS')}
        for mle, (classe, resultat) in eleves.items():
            Etudiant.objects.create(mle_etudiant=mle, nom=mle, etablissement=self.lycee)
            Inscription.objects.create(mle_etudiant_id=mle, code_classe_id=classe, code_annee=self.a1, etablissement=self.lycee)
            if resultat:
                Decision.objects.create(mle_etudiant_id=mle, code_classe_id=classe, code_annee=self.a1,
                                        resultat=resultat, etablissement=self.lycee)
        # E7 est déjà inscrit l'année suivante (inscription faite à la main).
        Inscription.objects.create(mle_etudiant_id='E7', code_classe_id='5B', code_annee=self.a2, etablissement=self.lycee)
        Frais.objects.create(code_frais=1, lib_frais='Réinscription 5ème', type_frais='REINSCRIPTION', mt_frais=10000,
                             code_annee=self.a1, niveau_scolaire_id='5EME_FR', etablissement=self.lycee)
        self.client = self._client('adm', 'ADMIN', self.lycee)

    def _client(self, login, role, etab):
        Utilisateur.objects.create(login=login, passwd=make_password('x'), role=role, etablissement=etab)
        c = APIClient()
        c.force_authenticate(user=User.objects.create_user(username=login, password='x'))
        return c

    def proposition(self, client=None):
        return (client or self.client).get('/api/inscriptions/reinscription/',
                                           {'annee_source': '2026-2027', 'annee_cible': '2027-2028'})

    def reinscrire(self, lignes, tarifs=None, client=None):
        return (client or self.client).post('/api/inscriptions/reinscrire/', {
            'annee_source': '2026-2027', 'annee_cible': '2027-2028',
            'lignes': lignes, 'tarifs': tarifs or {}}, format='json')

    def test_proposition_selon_la_decision(self):
        r = self.proposition()
        self.assertEqual(r.status_code, 200, r.data)
        eleves = {e['mle_etudiant']: e for g in r.data['groupes'] for e in g['eleves']}
        self.assertEqual((eleves['E1']['proposition'], eleves['E1']['motif'], eleves['E1']['coche']), ('5A', 'ADMIS', True))
        self.assertEqual((eleves['E2']['proposition'], eleves['E2']['motif']), ('6A', 'REDOUBLE'))
        self.assertEqual((eleves['E3']['proposition'], eleves['E3']['coche']), (None, False))
        self.assertEqual((eleves['E4']['proposition'], eleves['E4']['motif'], eleves['E4']['coche']),
                         ('5A', 'SANS_DECISION', False))
        self.assertEqual((eleves['E5']['proposition'], eleves['E5']['motif']), (None, 'FIN_CYCLE'))
        self.assertEqual(eleves['E6']['proposition'], 'TC')   # même série C, pas Tle A
        self.assertEqual((eleves['E7']['motif'], eleves['E7']['coche']), ('DEJA_INSCRIT', False))
        self.assertNotIn('X5', [c['code_classe'] for c in r.data['classes']])

    def test_tarif_de_l_annee_precedente_propose(self):
        tarifs = {t['niveau']: t for t in self.proposition().data['tarifs']}
        self.assertEqual((tarifs['NS:5EME_FR']['montant'], tarifs['NS:5EME_FR']['enregistre']), (10000, False))

    def test_reinscription_et_facturation(self):
        r = self.reinscrire([{'mle_etudiant': 'E1', 'code_classe': '5A'}, {'mle_etudiant': 'E2', 'code_classe': '6A'},
                             {'mle_etudiant': 'E7', 'code_classe': '5A'}],
                            {'NS:5EME_FR': 12000, 'NS:6EME_FR': 0})
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual((r.data['inscrits'], r.data['ignores'], r.data['factures'], r.data['montant_total']), (2, 1, 1, 12000))
        insc = Inscription.objects.get(mle_etudiant='E1', code_annee=self.a2)
        self.assertEqual((insc.code_classe_id, insc.mt_inscription), ('5A', 12000))
        facture = Facture.objects.get(mle_etudiant='E1', code_annee=self.a2)
        self.assertEqual((float(facture.montant_total), facture.etablissement_id), (12000, 'LYC'))
        self.assertTrue(facture.numero_facture.startswith('REI-LYC-2728-'))
        self.assertFalse(Facture.objects.filter(mle_etudiant='E2').exists())   # tarif nul : pas de facture
        self.assertEqual(Inscription.objects.get(mle_etudiant='E7', code_annee=self.a2).code_classe_id, '5B')
        # Le tarif est enregistré pour l'année cible ; le relancer ne réinscrit personne deux fois.
        self.assertEqual(Frais.objects.get(code_annee=self.a2, niveau_scolaire='5EME_FR').mt_frais, 12000)
        self.assertEqual(self.reinscrire([{'mle_etudiant': 'E1', 'code_classe': '5A'}]).data['inscrits'], 0)

    def test_tarif_modifie_n_affecte_pas_les_factures_emises(self):
        self.reinscrire([{'mle_etudiant': 'E1', 'code_classe': '5A'}], {'NS:5EME_FR': 12000})
        self.reinscrire([{'mle_etudiant': 'E2', 'code_classe': '5B'}], {'NS:5EME_FR': 15000})
        self.assertEqual(Inscription.objects.get(mle_etudiant='E1', code_annee=self.a2).mt_inscription, 12000)
        self.assertEqual(Inscription.objects.get(mle_etudiant='E2', code_annee=self.a2).mt_inscription, 15000)
        self.assertEqual(Frais.objects.filter(code_annee=self.a2, type_frais='REINSCRIPTION').count(), 1)

    def test_refus(self):
        self.assertEqual(self.reinscrire([{'mle_etudiant': 'E1', 'code_classe': 'X5'}]).status_code, 400)
        self.assertEqual(self.reinscrire([{'mle_etudiant': 'INCONNU', 'code_classe': '5A'}]).status_code, 400)
        self.assertEqual(self.reinscrire([], {'NS:5EME_FR': -5}).status_code, 400)
        r = self.client.get('/api/inscriptions/reinscription/', {'annee_source': '2027-2028', 'annee_cible': '2026-2027'})
        self.assertEqual(r.status_code, 400)
        self.assertFalse(Inscription.objects.filter(code_annee=self.a2).exclude(mle_etudiant='E7').exists())

    def test_roles(self):
        scolarite = self._client('sco', 'SCOLARITE', self.lycee)
        self.assertEqual(self.proposition(scolarite).status_code, 200)
        enseignant = self._client('ens', 'ENSEIGNANT', self.lycee)
        self.assertEqual(self.proposition(enseignant).status_code, 403)
        self.assertEqual(self.reinscrire([{'mle_etudiant': 'E1', 'code_classe': '5A'}], client=enseignant).status_code, 403)


class ReinscriptionSuperieurTest(TestCase):
    def test_niveau_interne_suivant_et_cycle(self):
        sup = Etablissement.objects.create(code_etab='SUP', lib_etab='Sup', type_etab='SUPERIEUR', actif=True)
        a1 = Annee.objects.create(code_annee='2026-2027', statut='EN COURS')
        Annee.objects.create(code_annee='2027-2028', statut='PLANIFIEE')
        bts = Cycle.objects.create(code_cycle='BTS', lib_cycle='BTS', etablissement=sup)
        lic = Cycle.objects.create(code_cycle='LIC', lib_cycle='Licence', etablissement=sup)
        n2 = Niveau.objects.create(lib_niveau='Niveau 2', code_cycle=bts, type_etab='SUPERIEUR', etablissement=sup)
        pension = Pension.objects.create(lib_pension='Licence', mt_pension=500000, mt_inscription=55000, etablissement=sup)
        n3 = Niveau.objects.create(lib_niveau='Niveau 3', code_cycle=lic, code_pension=pension, type_etab='SUPERIEUR',
                                   etablissement=sup)
        Classe.objects.create(code_classe='GL2', lib_classe='Génie logiciel 2', code_niveau=n2, etablissement=sup)
        Classe.objects.create(code_classe='GL3', lib_classe='Génie logiciel 3', code_niveau=n3, etablissement=sup)
        Etudiant.objects.create(mle_etudiant='S1', nom='S1', etablissement=sup)
        Inscription.objects.create(mle_etudiant_id='S1', code_classe_id='GL2', code_annee=a1, etablissement=sup)
        Decision.objects.create(mle_etudiant_id='S1', code_classe_id='GL2', code_annee=a1, resultat='ADMIS', etablissement=sup)
        Utilisateur.objects.create(login='adm', passwd=make_password('x'), role='ADMIN', etablissement=sup)
        c = APIClient()
        c.force_authenticate(user=User.objects.create_user(username='adm', password='x'))
        params = {'annee_source': '2026-2027', 'annee_cible': '2027-2028'}
        data = c.get('/api/inscriptions/reinscription/', params).data
        self.assertEqual(data['groupes'][0]['eleves'][0]['proposition'], 'GL3')
        # Sans tarif enregistré, le montant d'inscription de la pension du niveau est proposé.
        self.assertEqual({t['niveau']: t['montant'] for t in data['tarifs']}[f'NI:{n3.pk}'], 55000)
        r = c.post('/api/inscriptions/reinscrire/', {**params, 'lignes': [{'mle_etudiant': 'S1', 'code_classe': 'GL3'}],
                                                    'tarifs': {f'NI:{n3.pk}': 60000}}, format='json')
        self.assertEqual(r.status_code, 201, r.data)
        insc = Inscription.objects.get(mle_etudiant='S1', code_annee='2027-2028')
        self.assertEqual((insc.code_cycle_id, insc.mt_inscription), ('LIC', 60000))

    def test_pas_de_passage_dans_un_autre_departement(self):
        # BTS 2 de génie civil admis : l'école n'a de Licence 3 qu'en gestion → fin de cycle.
        sup = Etablissement.objects.create(code_etab='SUP', lib_etab='Sup', type_etab='SUPERIEUR', actif=True)
        a1 = Annee.objects.create(code_annee='2026-2027', statut='EN COURS')
        Annee.objects.create(code_annee='2027-2028', statut='PLANIFIEE')
        civil = Departement.objects.create(code_dep='GC', lib_dep='Génie civil', code_etab=sup)
        gestion = Departement.objects.create(code_dep='GG', lib_dep='Gestion', code_etab=sup)
        n2 = Niveau.objects.create(lib_niveau='Niveau 2', type_etab='SUPERIEUR', etablissement=sup)
        n3 = Niveau.objects.create(lib_niveau='Niveau 3', type_etab='SUPERIEUR', etablissement=sup)
        Classe.objects.create(code_classe='GC2', lib_classe='Génie civil 2', code_niveau=n2, code_dep=civil, etablissement=sup)
        Classe.objects.create(code_classe='GG2', lib_classe='Gestion 2', code_niveau=n2, code_dep=gestion, etablissement=sup)
        Classe.objects.create(code_classe='GG3', lib_classe='Gestion 3', code_niveau=n3, code_dep=gestion, etablissement=sup)
        for mle, classe in (('C1', 'GC2'), ('G1', 'GG2')):
            Etudiant.objects.create(mle_etudiant=mle, nom=mle, etablissement=sup)
            Inscription.objects.create(mle_etudiant_id=mle, code_classe_id=classe, code_annee=a1, etablissement=sup)
            Decision.objects.create(mle_etudiant_id=mle, code_classe_id=classe, code_annee=a1, resultat='ADMIS', etablissement=sup)
        Utilisateur.objects.create(login='adm', passwd=make_password('x'), role='ADMIN', etablissement=sup)
        c = APIClient()
        c.force_authenticate(user=User.objects.create_user(username='adm', password='x'))
        data = c.get('/api/inscriptions/reinscription/', {'annee_source': '2026-2027', 'annee_cible': '2027-2028'}).data
        eleves = {e['mle_etudiant']: e for g in data['groupes'] for e in g['eleves']}
        self.assertEqual((eleves['C1']['proposition'], eleves['C1']['motif']), (None, 'FIN_CYCLE'))
        self.assertEqual(eleves['G1']['proposition'], 'GG3')

    def test_classe_sans_sous_systeme_compatible(self):
        # Une classe « francophone » passe dans la classe suivante sans sous-système, même dans
        # une école bilingue ; deux sous-systèmes renseignés et différents s'excluent.
        sup = Etablissement.objects.create(code_etab='SUP', lib_etab='Sup', type_etab='SUPERIEUR',
                                           systeme='BILINGUE', actif=True)
        a1 = Annee.objects.create(code_annee='2026-2027', statut='EN COURS')
        Annee.objects.create(code_annee='2027-2028', statut='PLANIFIEE')
        n1 = Niveau.objects.create(lib_niveau='Niveau 1', type_etab='SUPERIEUR', etablissement=sup)
        n2 = Niveau.objects.create(lib_niveau='Niveau 2', type_etab='SUPERIEUR', etablissement=sup)
        Classe.objects.create(code_classe='CS1', lib_classe='Cyber 1', code_niveau=n1, systeme='FRANCOPHONE', etablissement=sup)
        Classe.objects.create(code_classe='CS2', lib_classe='Cyber 2', code_niveau=n2, etablissement=sup)
        Classe.objects.create(code_classe='CA2', lib_classe='Cyber 2 EN', code_niveau=n2, systeme='ANGLOPHONE', etablissement=sup)
        Etudiant.objects.create(mle_etudiant='S1', nom='S1', etablissement=sup)
        Inscription.objects.create(mle_etudiant_id='S1', code_classe_id='CS1', code_annee=a1, etablissement=sup)
        Decision.objects.create(mle_etudiant_id='S1', code_classe_id='CS1', code_annee=a1, resultat='ADMIS', etablissement=sup)
        Utilisateur.objects.create(login='adm', passwd=make_password('x'), role='ADMIN', etablissement=sup)
        c = APIClient()
        c.force_authenticate(user=User.objects.create_user(username='adm', password='x'))
        data = c.get('/api/inscriptions/reinscription/', {'annee_source': '2026-2027', 'annee_cible': '2027-2028'}).data
        self.assertEqual(data['groupes'][0]['eleves'][0]['proposition'], 'CS2')


class PassageAnneeTest(TestCase):
    def setUp(self):
        self.ecole = Etablissement.objects.create(code_etab='LYC', lib_etab='Lycée', type_etab='SECONDAIRE', actif=True)
        Annee.objects.create(code_annee='2026-2027', statut='EN COURS')

    def client_role(self, role):
        Utilisateur.objects.create(login=role.lower(), passwd=make_password('x'), role=role,
                                   etablissement=None if role == 'SUPER_ADMIN' else self.ecole)
        c = APIClient()
        c.force_authenticate(user=User.objects.create_user(username=role.lower(), password='x'))
        return c

    def test_admin_d_une_ecole_ne_change_pas_l_annee_de_toutes(self):
        admin = self.client_role('ADMIN')
        self.assertEqual(admin.post('/api/annees/passage-annee/').status_code, 403)
        self.assertEqual(admin.post('/api/annees/', {'code_annee': '2030-2031'}).status_code, 403)
        self.assertEqual(admin.get('/api/annees/').status_code, 200)
        self.assertEqual(Annee.objects.get(code_annee='2026-2027').statut, 'EN COURS')

    def test_super_admin(self):
        r = self.client_role('SUPER_ADMIN').post('/api/annees/passage-annee/')
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(Annee.objects.get(code_annee='2027-2028').statut, 'PLANIFIEE')
