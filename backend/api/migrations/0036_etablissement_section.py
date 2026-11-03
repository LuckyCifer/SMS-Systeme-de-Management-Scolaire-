from django.db import migrations, models


def deduire_sections(apps, schema_editor):
    """Section des écoles secondaires existantes, d'après les niveaux de leurs classes."""
    Etablissement = apps.get_model('api', 'Etablissement')
    Classe = apps.get_model('api', 'Classe')
    for etab in Etablissement.objects.filter(type_etab='SECONDAIRE'):
        niveaux = set(Classe.objects.filter(etablissement=etab)
                      .exclude(niveau_scolaire__isnull=True)
                      .values_list('niveau_scolaire_id', flat=True))
        technique = any(n.endswith('_TECH') for n in niveaux)
        general = any(not n.endswith('_TECH') for n in niveaux)
        etab.section = ('GENERAL_TECHNIQUE' if technique and general
                        else 'TECHNIQUE' if technique else 'GENERAL')
        etab.save(update_fields=['section'])


class Migration(migrations.Migration):

    dependencies = [
        ('api', '0035_etablissement_devise'),
    ]

    operations = [
        migrations.AddField(
            model_name='etablissement',
            name='section',
            field=models.CharField(blank=True, choices=[('GENERAL', 'Enseignement général'), ('TECHNIQUE', 'Enseignement technique'), ('GENERAL_TECHNIQUE', 'Général et technique')], max_length=20, null=True),
        ),
        migrations.RunPython(deduire_sections, migrations.RunPython.noop),
    ]
