from django.db import migrations

# Niveaux du primaire camerounais (MINEDUB), avec la maternelle avant eux :
# - francophone : Petite, Moyenne et Grande Section, puis SIL, CP, CE1, CE2, CM1, CM2 ;
# - anglophone : Nursery 1 et 2, puis Class 1 à Class 6.
# Les codes existants sont conservés (CP1_FR = SIL, CP2_FR = CP, G1_EN = Class 1…) : classes,
# coefficients et tarifs y font référence. L'ordre place la maternelle avant le primaire,
# ce qui permet la réinscription de Grande Section en SIL et de Nursery 2 en Class 1.
NIVEAUX = [
    # code,    libellé,            libellé anglais,   système,       ordre
    ('PS_FR',  'Petite Section',   'Petite Section',  'FRANCOPHONE', 1),
    ('MS_FR',  'Moyenne Section',  'Moyenne Section', 'FRANCOPHONE', 2),
    ('GS_FR',  'Grande Section',   'Grande Section',  'FRANCOPHONE', 3),
    ('CP1_FR', 'SIL',              'SIL',             'FRANCOPHONE', 4),
    ('CP2_FR', 'CP',               'CP',              'FRANCOPHONE', 5),
    ('CE1_FR', 'CE1',              'CE1',             'FRANCOPHONE', 6),
    ('CE2_FR', 'CE2',              'CE2',             'FRANCOPHONE', 7),
    ('CM1_FR', 'CM1',              'CM1',             'FRANCOPHONE', 8),
    ('CM2_FR', 'CM2',              'CM2',             'FRANCOPHONE', 9),
    ('N1_EN',  'Nursery 1',        'Nursery 1',       'ANGLOPHONE',  1),
    ('N2_EN',  'Nursery 2',        'Nursery 2',       'ANGLOPHONE',  2),
    ('G1_EN',  'Class 1',          'Class 1',         'ANGLOPHONE',  3),
    ('G2_EN',  'Class 2',          'Class 2',         'ANGLOPHONE',  4),
    ('G3_EN',  'Class 3',          'Class 3',         'ANGLOPHONE',  5),
    ('G4_EN',  'Class 4',          'Class 4',         'ANGLOPHONE',  6),
    ('G5_EN',  'Class 5',          'Class 5',         'ANGLOPHONE',  7),
    ('G6_EN',  'Class 6',          'Class 6',         'ANGLOPHONE',  8),
]
NOUVEAUX = ['PS_FR', 'MS_FR', 'GS_FR', 'N1_EN', 'N2_EN']

# Libellés et ordres d'avant, pour annuler la migration.
ANCIENS = {
    'CP1_FR': ('CP1', 'Grade 1', 1), 'CP2_FR': ('CP2', 'Grade 2', 2), 'CE1_FR': ('CE1', 'Grade 3', 3),
    'CE2_FR': ('CE2', 'Grade 4', 4), 'CM1_FR': ('CM1', 'Grade 5', 5), 'CM2_FR': ('CM2', 'Grade 6', 6),
    **{f'G{i}_EN': (f'Grade {i}', f'Grade {i}', i) for i in range(1, 7)},
}


def appliquer(apps, schema_editor):
    NiveauScolaire = apps.get_model('api', 'NiveauScolaire')
    for code, lib, lib_en, systeme, ordre in NIVEAUX:
        NiveauScolaire.objects.update_or_create(code_niveau=code, defaults={
            'lib_niveau': lib, 'lib_en': lib_en, 'type_etab': 'PRIMAIRE', 'systeme': systeme, 'ordre': ordre,
        })


def annuler(apps, schema_editor):
    NiveauScolaire = apps.get_model('api', 'NiveauScolaire')
    NiveauScolaire.objects.filter(code_niveau__in=NOUVEAUX).delete()
    for code, (lib, lib_en, ordre) in ANCIENS.items():
        NiveauScolaire.objects.filter(code_niveau=code).update(lib_niveau=lib, lib_en=lib_en, ordre=ordre)


class Migration(migrations.Migration):

    dependencies = [
        ('api', '0038_classe_titulaire'),
    ]

    operations = [
        migrations.RunPython(appliquer, annuler),
    ]
