"""
Section d'enseignement (général / technique) : choisie à la création d'une école
secondaire, « général » par défaut, sans objet au primaire et au supérieur.
"""
from django.test import TestCase

from api.serializers import EtablissementSerializer


class SectionEtablissementTest(TestCase):
    def creer(self, **champs):
        s = EtablissementSerializer(data={'code_etab': 'X1', 'lib_etab': 'École', **champs})
        self.assertTrue(s.is_valid(), s.errors)
        return s.save()

    def test_lycee_technique(self):
        self.assertEqual(self.creer(type_etab='SECONDAIRE', section='TECHNIQUE').section, 'TECHNIQUE')

    def test_secondaire_general_par_defaut(self):
        self.assertEqual(self.creer(type_etab='SECONDAIRE').section, 'GENERAL')

    def test_pas_de_section_hors_secondaire(self):
        self.assertIsNone(self.creer(type_etab='PRIMAIRE', section='TECHNIQUE').section)

    def test_passage_au_superieur_efface_la_section(self):
        etab = self.creer(type_etab='SECONDAIRE', section='TECHNIQUE')
        s = EtablissementSerializer(etab, data={'type_etab': 'SUPERIEUR'}, partial=True)
        self.assertTrue(s.is_valid(), s.errors)
        self.assertIsNone(s.save().section)
