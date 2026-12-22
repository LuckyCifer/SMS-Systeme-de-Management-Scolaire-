from django.db import migrations

# ISTA et ISLT appliquent la règle de passage d'ESMATA (décision de l'établissement, 03/11/2026) :
# au moins 10/20 dans chaque matière, sans compensation ; après le rattrapage, une matière sous
# 10 fait redoubler. Les délibérations 2025-2026 sont relancées par completer_notes_superieur.

ECOLES = ['ISTA', 'ISLT']


def appliquer(apps, schema_editor):
    apps.get_model('api', 'Etablissement').objects.filter(code_etab__in=ECOLES).update(regle_lmd='TOUTES_MATIERES')


def annuler(apps, schema_editor):
    apps.get_model('api', 'Etablissement').objects.filter(code_etab__in=ECOLES).update(regle_lmd='COMPENSATION')


class Migration(migrations.Migration):

    dependencies = [
        ('api', '0043_rattrapage_regle_esmata'),
    ]

    operations = [
        migrations.RunPython(appliquer, annuler),
    ]
