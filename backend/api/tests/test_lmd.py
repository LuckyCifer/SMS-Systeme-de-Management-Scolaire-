"""
Supérieur (LMD) — règles du relevé de notes d'ESMATA et de l'échelle du MINESUP :
moyenne d'UE = moyenne de ses ECUE, moyenne semestrielle = moyenne des UE, moyenne annuelle =
moyenne des semestres ; UE acquise à 10 (sauf ECUE sous sa note éliminatoire) ou par
compensation du semestre ; capitalisation ; grade et MGP sur 4 ; délibération par crédits.
"""
from datetime import datetime

from django.contrib.auth.hashers import make_password
from django.contrib.auth.models import User
from django.test import SimpleTestCase, TestCase
from rest_framework.test import APIClient

from api.models import (Annee, Classe, Cours, Cycle, Decision, Etablissement, Etudiant, Evaluation, Inscription,
                        Matiere, Module, Niveau, Periode, TypeEvaluation, UniteEnseignement, Utilisateur)
from api.notes import deliberer, grade_lmd, releve_lmd


class GradeLmdTest(SimpleTestCase):
    def test_grades_du_releve_esmata(self):
        # Moyennes et grades relevés sur le relevé de BTS 2 d'ESMATA (2023-2024).
        cas = {12.70: 'B-', 11.07: 'C+', 11.89: 'C+', 14.10: 'B+', 13.68: 'B', 13.00: 'B', 17.55: 'A',
               18.00: 'A+', 12.00: 'B-', 15.15: 'B+', 12.97: 'B-', 11.35: 'C+', 9.5: 'C-', 7.0: 'F'}
        for moyenne, grade in cas.items():
            self.assertEqual(grade_lmd(moyenne)[0], grade, moyenne)
        self.assertEqual(grade_lmd(12.97), ('B-', 2.7))   # MGP/4 du semestre 3 : 2,70
        self.assertEqual(grade_lmd(None), (None, None))


class ReleveLmdTest(TestCase):
    def setUp(self):
        self.ecole = Etablissement.objects.create(code_etab='SUP', lib_etab='École sup', type_etab='SUPERIEUR', actif=True)
        self.a1 = Annee.objects.create(code_annee='2025-2026', statut='CLOTUREE')
        self.a2 = Annee.objects.create(code_annee='2026-2027', statut='EN COURS')
        self.periodes = {}
        for annee, an in ((self.a1, 2025), (self.a2, 2026)):
            self.periodes[(annee.pk, 'S1')] = Periode.objects.create(lib_periode='Semestre 1', code_annee=annee, type_etab='SUPERIEUR',
                                                                     date_debut=datetime(an, 9, 15), date_fin=datetime(an + 1, 1, 31))
            self.periodes[(annee.pk, 'S2')] = Periode.objects.create(lib_periode='Semestre 2', code_annee=annee, type_etab='SUPERIEUR',
                                                                     date_debut=datetime(an + 1, 2, 1), date_fin=datetime(an + 1, 6, 30))
        cycle = Cycle.objects.create(code_cycle='BTSX', lib_cycle='BTS', etablissement=self.ecole)
        niveau = Niveau.objects.create(lib_niveau='Niveau 2', code_cycle=cycle, type_etab='SUPERIEUR', etablissement=self.ecole)
        self.classe = Classe.objects.create(code_classe='GL2', lib_classe='Génie logiciel 2', code_niveau=niveau,
                                            etablissement=self.ecole)
        module = Module.objects.create(code_module='MX', lib_module='Module')
        self.type_eval = TypeEvaluation.objects.create(lib_type_eval='Examen', type_etab='SUPERIEUR')
        self.ues = {}
        # S1 : UE A (2 ECUE, 3 + 2 crédits), UE B (1 ECUE, 5 crédits) ; S2 : UE C (4), UE D (6).
        for code, sem in (('A', 'S1'), ('B', 'S1'), ('C', 'S2'), ('D', 'S2')):
            self.ues[code] = UniteEnseignement.objects.create(etablissement=self.ecole, code_classe=self.classe, semestre=sem,
                                                              code_ue=f'UE{code}', lib_ue=f'Unité {code}')
        self.ecues = [('a1', 'A', 3), ('a2', 'A', 2), ('b1', 'B', 5), ('c1', 'C', 4), ('d1', 'D', 6)]
        for code, _, _ in self.ecues:
            Matiere.objects.create(code_matiere=code, lib_matiere=code.upper(), code_module=module)
        Etudiant.objects.create(mle_etudiant='E1', nom='E1', etablissement=self.ecole)
        self.cours(self.a1)
        Inscription.objects.create(mle_etudiant_id='E1', code_classe=self.classe, code_annee=self.a1, etablissement=self.ecole)

    def cours(self, annee, elim=None):
        for code, ue, credits in self.ecues:
            Cours.objects.create(code_matiere_id=code, code_classe=self.classe, code_annee=annee, credits=credits,
                                 semestre=self.ues[ue].semestre, ue=self.ues[ue], etablissement=self.ecole,
                                 note_elim=elim if code == 'c1' else None)

    def noter(self, annee, notes):
        for code, note in notes.items():
            ue = next(u for c, u, _ in self.ecues if c == code)
            Evaluation.objects.create(mle_etudiant_id='E1', code_matiere_id=code, code_classe=self.classe, note=note,
                                      code_periode=self.periodes[(annee.pk, self.ues[ue].semestre)],
                                      code_type_eval=self.type_eval, code_annee=annee, etablissement=self.ecole)

    def releve(self, annee):
        return releve_lmd(Evaluation.objects.all(), 'GL2', annee.pk)[0]

    def test_moyennes_compensation_et_credits(self):
        self.noter(self.a1, {'a1': 12.70, 'a2': 11.07, 'b1': 8, 'c1': 9, 'd1': 14})
        r = self.releve(self.a1)
        s1, s2 = r['semestres']
        ue_a, ue_b = s1['ues']
        # UE = moyenne simple de ses ECUE (relevé ESMATA : 12,70 et 11,07 → 11,89), crédits additionnés.
        self.assertEqual((ue_a['moyenne'], ue_a['credits'], ue_a['grade'], ue_a['acquise']), (11.89, 5, 'C+', True))
        self.assertEqual((ue_b['moyenne'], ue_b['acquise']), (8.0, False))
        # Semestre = moyenne simple des UE ; Niveau 2 → semestres 3 et 4 du cycle.
        self.assertEqual((s1['numero'], s1['moyenne'], s1['credits_valides'], s1['credits_total']), (3, 9.95, 5, 10))
        self.assertFalse(s1['compense'])
        # S2 : moyenne 11,5 ≥ 10 → l'UE C (9) est acquise par compensation.
        self.assertEqual((s2['numero'], s2['moyenne'], s2['compense'], s2['credits_valides']), (4, 11.5, True, 10))
        self.assertEqual((r['moyenne'], r['grade'], r['mgp'], r['credits_valides'], r['credits_total'], r['resultat']),
                         (10.73, 'C', 2.0, 15, 20, 'AJOURNE'))   # (9,95 + 11,5) / 2 = 10,725

    def test_note_eliminatoire_bloque_la_compensation(self):
        Cours.objects.filter(code_matiere='c1').update(note_elim=10)
        self.noter(self.a1, {'a1': 12, 'a2': 12, 'b1': 12, 'c1': 9, 'd1': 14})
        s2 = self.releve(self.a1)['semestres'][1]
        self.assertFalse(s2['compense'])
        self.assertEqual(s2['credits_valides'], 6)

    def test_capitalisation_des_ue_acquises(self):
        self.noter(self.a1, {'a1': 14, 'a2': 13, 'b1': 6, 'c1': 6, 'd1': 6})   # ajourné : seule l'UE A est acquise
        self.cours(self.a2)
        Inscription.objects.create(mle_etudiant_id='E1', code_classe=self.classe, code_annee=self.a2, etablissement=self.ecole)
        self.noter(self.a2, {'b1': 12, 'c1': 12, 'd1': 12})                     # l'UE A n'est pas repassée
        r = self.releve(self.a2)
        ue_a = r['semestres'][0]['ues'][0]
        self.assertEqual((ue_a['acquise'], ue_a['capitalisee'], ue_a['moyenne'], ue_a['annee']), (True, True, 13.5, '2026'))
        self.assertEqual((r['credits_valides'], r['resultat']), (20, 'ADMIS'))

    def test_deliberation_lmd(self):
        self.noter(self.a1, {'a1': 12.70, 'a2': 11.07, 'b1': 8, 'c1': 9, 'd1': 14})
        deliberer(Evaluation.objects.all(), 'GL2', '2025-2026')
        d = Decision.objects.get(mle_etudiant='E1')
        self.assertEqual((d.resultat, d.total_credits, d.credits_valides, d.mention, float(d.moyenne_annuelle)),
                         ('AJOURNE', 20, 15, 'C', 10.73))

    def test_endpoint_releve(self):
        self.noter(self.a1, {'a1': 12, 'a2': 12, 'b1': 12, 'c1': 12, 'd1': 12})
        Etudiant.objects.create(mle_etudiant='E2', nom='E2', etablissement=self.ecole)
        Inscription.objects.create(mle_etudiant_id='E2', code_classe=self.classe, code_annee=self.a1, etablissement=self.ecole)
        u = Utilisateur.objects.create(login='e1', passwd=make_password('x'), role='ETUDIANT', etablissement=self.ecole)
        Etudiant.objects.filter(pk='E1').update(utilisateur=u)
        c = APIClient()
        c.force_authenticate(user=User.objects.create_user(username='e1', password='x'))
        self.assertEqual(c.get('/api/evaluations/releve/', {'code_classe': 'GL2'}).status_code, 400)
        r = c.get('/api/evaluations/releve/', {'code_classe': 'GL2', 'code_annee': '2025-2026'})
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual([x['mle_etudiant'] for x in r.data], ['E1'])   # un étudiant ne voit que son relevé
        self.assertEqual((r.data[0]['credits_valides'], r.data[0]['resultat']), (20, 'ADMIS'))


class RegleToutesMatieresTest(ReleveLmdTest):
    """ESMATA : au moins 10 dans chaque matière, sans compensation ; le rattrapage remplace la note."""
    def setUp(self):
        super().setUp()
        Etablissement.objects.filter(pk='SUP').update(regle_lmd='TOUTES_MATIERES')
        self.rattrapage = TypeEvaluation.objects.create(lib_type_eval='Rattrapage', type_etab='SUPERIEUR',
                                                        remplace=self.type_eval)

    def test_moyennes_compensation_et_credits(self):
        # Sans compensation : UE A (12,70 / 11,07) acquise, UE B (8) non ; le S2 (9 et 14) n'est
        # plus compensé, seule l'ECUE d1 y valide ses crédits.
        self.noter(self.a1, {'a1': 12.70, 'a2': 11.07, 'b1': 8, 'c1': 9, 'd1': 14})
        r = self.releve(self.a1)
        s1, s2 = r['semestres']
        self.assertEqual((s1['credits_valides'], s2['credits_valides'], s2['compense']), (5, 6, False))
        self.assertEqual((r['credits_valides'], r['resultat']), (11, 'AJOURNE'))

    def test_une_matiere_sous_10_dans_une_ue_a_10(self):
        self.noter(self.a1, {'a1': 14, 'a2': 9, 'b1': 12, 'c1': 12, 'd1': 12})   # UE A : 11,5 de moyenne
        ue_a = self.releve(self.a1)['semestres'][0]['ues'][0]
        self.assertEqual((ue_a['moyenne'], ue_a['acquise'], ue_a['credits_valides']), (11.5, False, 3))

    def test_rattrapage_puis_redoublement(self):
        self.noter(self.a1, {'a1': 14, 'a2': 9, 'b1': 8, 'c1': 12, 'd1': 12})
        deliberer(Evaluation.objects.all(), 'GL2', '2025-2026')
        self.assertEqual(Decision.objects.get(session='NORMALE').resultat, 'AJOURNE')
        # Rattrapage : a2 remonte à 12 (la note remplace celle de la session normale), b1 reste à 9.
        for code, note in (('a2', 12), ('b1', 9)):
            ue = next(u for c, u, _ in self.ecues if c == code)
            Evaluation.objects.create(mle_etudiant_id='E1', code_matiere_id=code, code_classe=self.classe, note=note,
                                      code_periode=self.periodes[('2025-2026', self.ues[ue].semestre)],
                                      code_type_eval=self.rattrapage, code_annee=self.a1, etablissement=self.ecole)
        ue_a = self.releve(self.a1)['semestres'][0]['ues'][0]
        self.assertEqual((ue_a['ecues'][1]['moyenne'], ue_a['acquise']), (12.0, True))
        deliberer(Evaluation.objects.all(), 'GL2', '2025-2026', session='RATTRAPAGE')
        self.assertEqual(Decision.objects.get(session='RATTRAPAGE').resultat, 'REDOUBLE')
        # b1 réussi au rattrapage : admis.
        Evaluation.objects.filter(code_matiere='b1', code_type_eval=self.rattrapage).update(note=11)
        deliberer(Evaluation.objects.all(), 'GL2', '2025-2026', session='RATTRAPAGE')
        self.assertEqual(Decision.objects.get(session='RATTRAPAGE').resultat, 'ADMIS')
        # La session normale relancée après le rattrapage ne compte pas ses notes : toujours ajourné.
        deliberer(Evaluation.objects.all(), 'GL2', '2025-2026')
        self.assertEqual(Decision.objects.get(session='NORMALE').resultat, 'AJOURNE')

    # Tests de la classe mère dont le résultat dépend de la compensation : sans objet ici.
    test_note_eliminatoire_bloque_la_compensation = None
    test_deliberation_lmd = None
    test_capitalisation_des_ue_acquises = None
    test_endpoint_releve = None
