from django.db import migrations

# Supérieur :
# - type d'évaluation « Rattrapage », dont la note remplace celle de la session normale dans la
#   moyenne de l'ECUE (TypeEvaluation.remplace, voir utils.moyenne_ponderee) ;
# - ESMATA (ETAB001) exige au moins 10/20 dans chaque matière pour passer (règle donnée par
#   l'école : sans compensation ; après le rattrapage, une matière sous 10 fait redoubler).


def appliquer(apps, schema_editor):
    TypeEvaluation = apps.get_model('api', 'TypeEvaluation')
    normale = (TypeEvaluation.objects.filter(type_etab='SUPERIEUR', lib_type_eval='Session Normale').first()
               or TypeEvaluation.objects.create(type_etab='SUPERIEUR', lib_type_eval='Session Normale'))
    if not TypeEvaluation.objects.filter(type_etab='SUPERIEUR', lib_type_eval='Rattrapage').exists():
        TypeEvaluation.objects.create(type_etab='SUPERIEUR', lib_type_eval='Rattrapage', remplace=normale,
                                      obs_type_eval='Remplace la note de session normale')
    apps.get_model('api', 'Etablissement').objects.filter(code_etab='ETAB001').update(regle_lmd='TOUTES_MATIERES')


def annuler(apps, schema_editor):
    apps.get_model('api', 'TypeEvaluation').objects.filter(type_etab='SUPERIEUR', lib_type_eval='Rattrapage').delete()
    apps.get_model('api', 'Etablissement').objects.filter(code_etab='ETAB001').update(regle_lmd='COMPENSATION')


class Migration(migrations.Migration):

    dependencies = [
        ('api', '0042_etablissement_regle_lmd'),
    ]

    operations = [
        migrations.RunPython(appliquer, annuler),
    ]
