"""
Primaire : bulletin par compétences (modèle du bulletin F.I.B.S).

- Etablissement.bulletin_primaire : carnet mensuel (par défaut, modèle Dorcas) ou bulletin
  par compétences (notes par séquence).
- Appréciation A+ (≥ 18/20) au-dessus de A ; les notes du primaire déjà à 18 ou plus
  passent de A à A+.
- Matières du programme par compétences (codes PRC_*). Leur compétence et leur ordre
  sur le bulletin sont dans frontend/src/services/pdfService.js (COMPETENCES_PRIMAIRE),
  leur barème dans la grille des coefficients (commande passer_competences).
"""
from django.db import migrations, models

# code → (libellé, module)
MATIERES = [
    ('PRC_EXO', 'Expression orale', 'LIT'), ('PRC_LEC', 'Lecture', 'LIT'),
    ('PRC_ECR', 'Écriture / Copie', 'LIT'), ('PRC_ORT', 'Orthographe', 'LIT'),
    ('PRC_VOC', 'Vocabulaire', 'LIT'), ('PRC_DIC', 'Dictée', 'LIT'),
    ('PRC_GRA', 'Grammaire', 'LIT'), ('PRC_CNJ', 'Conjugaison', 'LIT'),
    ('PRC_PRE', "Production d'écrits", 'LIT'),
    ('PRC_LCN', 'LCN', 'LIT'),
    ('PRC_CAL', 'Calcul rapide', 'MATHS'), ('PRC_PRB', 'Problèmes', 'MATHS'),
    ('PRC_SVI', 'Sciences de la vie', 'SCI'), ('PRC_SPC', 'Sciences Phys./Chim.', 'SCI'),
    ('PRC_TEC', 'Technologie', 'SCI'), ('PRC_SAP', 'Sciences Agro./Pisc.', 'SCI'),
    ('PRC_EDD', "Éd. à l'Env./Dvpmt dur.", 'SCI'),
    ('PRC_HIS', 'Histoire', 'GEN'), ('PRC_GEO', 'Géographie', 'GEN'),
    ('PRC_MOR', 'Éducation morale', 'GEN'), ('PRC_CIV', 'Éducation civique', 'GEN'),
    ('PRC_DRD', 'Droits et devoirs', 'GEN'), ('PRC_REG', 'Règles et règlements', 'GEN'),
    ('PRC_ADO', 'Activités domestiques', 'GEN'), ('PRC_AAP', 'Activités agropast.', 'GEN'),
    ('PRC_ACA', 'Art et création art.', 'GEN'),
    ('PRC_TIT', 'TIC théorique', 'TEC'), ('PRC_TIP', 'TIC pratique', 'TEC'),
    ('PRC_EPS', 'E.P.S', 'SPO'),
    ('PRC_DES', 'Dessin', 'SPO'), ('PRC_MUS', 'Musique / Danse', 'SPO'),
    ('PRC_DRA', 'Arts dramatiques', 'SPO'),
]
MODULES = {'LIT': 'Lettres et Langues', 'MATHS': 'Mathématiques', 'SCI': 'Sciences',
           'GEN': 'Enseignement Général', 'TEC': 'Technologie', 'SPO': 'Sport et Arts'}


def creer(apps, schema_editor):
    Module = apps.get_model('api', 'Module')
    Matiere = apps.get_model('api', 'Matiere')
    Evaluation = apps.get_model('api', 'Evaluation')
    for code, lib in MODULES.items():
        Module.objects.get_or_create(code_module=code, defaults={'lib_module': lib})
    for code, lib, module in MATIERES:
        Matiere.objects.update_or_create(code_matiere=code, defaults={
            'lib_matiere': lib, 'code_module_id': module, 'type_etab': 'PRIMAIRE'})
    # Seules les notes du primaire portent une appréciation déduite de la note.
    Evaluation.objects.filter(appreciation='A', note__gte=18).update(appreciation='A+')


def annuler(apps, schema_editor):
    Evaluation = apps.get_model('api', 'Evaluation')
    Evaluation.objects.filter(appreciation='A+').update(appreciation='A')
    # Les matières PRC_* restent (elles peuvent porter des notes).


class Migration(migrations.Migration):

    dependencies = [
        ('api', '0044_regle_ista_islt'),
    ]

    operations = [
        migrations.AddField(
            model_name='etablissement',
            name='bulletin_primaire',
            field=models.CharField(choices=[('CARNET_MENSUEL', 'Carnet de notes mensuel'), ('COMPETENCES', 'Bulletin par compétences (séquences)')], default='CARNET_MENSUEL', max_length=20),
        ),
        migrations.AlterField(
            model_name='evaluation',
            name='appreciation',
            field=models.CharField(blank=True, choices=[('A+', 'Expert'), ('A', 'Acquis'), ('ECA', "En cours d'acquisition"), ('NA', 'Non acquis')], help_text='Évaluation par compétences (primaire réformé) — alternative à `note`.', max_length=3, null=True),
        ),
        migrations.AlterField(
            model_name='fichenotesdetail',
            name='appreciation',
            field=models.CharField(blank=True, choices=[('A+', 'Expert'), ('A', 'Acquis'), ('ECA', "En cours d'acquisition"), ('NA', 'Non acquis')], max_length=3, null=True),
        ),
        migrations.RunPython(creer, annuler),
    ]
