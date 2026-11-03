from django.db import migrations

# Matières du carnet de notes du primaire (modèle du Groupe Scolaire Bilingue Dorcas), dans
# l'ordre du carnet. Le maximum de chaque matière (« Sur ») vaut dix fois son coefficient :
# Mathématiques sur 40 → coefficient 4 ; total du carnet sur 240 (voir grille_primaire).
MATIERES = [
    # code,      libellé,                      module
    ('PRF_ORT', 'Orthographe',                 'LIT'),
    ('PRF_QUE', 'Questions',                   'LIT'),
    ('PRF_PEC', 'Production écrite / Copie',   'LIT'),
    ('PRF_MAT', 'Mathématiques',               'SCI'),
    ('PRF_HG',  'Histoire / Géographie',       'GEN'),
    ('PRF_SCI', 'Sciences',                    'SCI'),
    ('PRF_DES', 'Dessin / Couture',            'SPO'),
    ('PRF_CHA', 'Chant / Récitation',          'SPO'),
    ('PRF_ACT', 'Activités dirigées',          'SPO'),
    ('PRF_INF', 'Informatique',                'SCI'),
    ('PRE_COM', 'Computer sciences',           'SCI'),
    ('PRE_MAT', 'Mathematics',                 'SCI'),
    ('PRE_ENG', 'English',                     'LIT'),
    ('PRE_HIC', 'History-civics',              'GEN'),
    ('PRE_PHO', 'Phonetics',                   'LIT'),
    ('PRE_ENV', 'Environmental Education',     'GEN'),
    ('PRE_GEO', 'Geography',                   'GEN'),
    ('PRE_HEA', 'Health Education',            'GEN'),
    ('PRE_GEN', 'General Knowledge',           'GEN'),
    ('PRE_HOM', 'Home Education',              'GEN'),
    ('PRE_MOR', 'Moral Education',             'GEN'),
    ('PRE_WRI', 'Writing',                     'LIT'),
    ('PRE_ART', 'Art and Craft',               'SPO'),
    ('PRE_MUS', 'Music / Rhyme',               'SPO'),
    ('PRE_DRA', 'Drawing',                     'SPO'),
]


def creer(apps, schema_editor):
    Matiere = apps.get_model('api', 'Matiere')
    Module = apps.get_model('api', 'Module')
    for code_module in {m[2] for m in MATIERES}:
        Module.objects.get_or_create(code_module=code_module, defaults={'lib_module': code_module})
    for code, lib, module in MATIERES:
        Matiere.objects.update_or_create(code_matiere=code, defaults={
            'lib_matiere': lib, 'code_module_id': module, 'type_etab': 'PRIMAIRE'})


def retirer(apps, schema_editor):
    apps.get_model('api', 'Matiere').objects.filter(code_matiere__in=[m[0] for m in MATIERES]).delete()


class Migration(migrations.Migration):

    dependencies = [
        ('api', '0039_niveaux_primaire'),
    ]

    operations = [
        migrations.RunPython(creer, retirer),
    ]
