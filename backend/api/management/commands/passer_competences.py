"""
Passe une école primaire au bulletin par compétences (modèle du bulletin F.I.B.S) :

- Etablissement.bulletin_primaire = COMPETENCES (réglable aussi dans Paramètres de
  l'établissement) : le bulletin PDF devient le bulletin par compétences, et l'école ne voit
  plus que les séquences des trimestres (plus les mois) ;
- séquences du primaire (2 par trimestre, notes.generer_sequences) pour chaque année ;
- grille des coefficients des niveaux francophones (SIL → CM2) : chaque matière PRC_* est
  notée sur un barème (10, Problèmes 40) et son coefficient vaut ce barème / 10, si bien que
  la moyenne /20 du bulletin (total / total des barèmes × 20) est exactement la moyenne
  pondérée de api/notes.py. Histoire et Géographie à partir du CE1 (non notées au SIL ni au
  CP, comme sur le bulletin de CP du modèle). Un coefficient existant n'est jamais modifié ;
- cours « Année entière » de ces matières pour chaque classe francophone de l'école, tenus
  par le maître titulaire de la classe.

Les classes anglophones gardent leurs matières : le programme par compétences du modèle est
francophone. Aperçu par défaut ; --appliquer pour enregistrer. Relançable sans doublon.
"""
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from api.models import Annee, Classe, CoefficientMatiere, Cours, Etablissement, Matiere
from api.notes import generer_sequences

# Matière → barème, dans l'ordre du bulletin.
BAREMES = {
    'PRC_EXO': 10, 'PRC_LEC': 10, 'PRC_ECR': 10, 'PRC_ORT': 10, 'PRC_VOC': 10, 'PRC_DIC': 10,
    'PRC_GRA': 10, 'PRC_CNJ': 10, 'PRC_PRE': 10, 'PRC_LCN': 10, 'PRC_CAL': 10, 'PRC_PRB': 40,
    'PRC_SVI': 10, 'PRC_SPC': 10, 'PRC_TEC': 10, 'PRC_SAP': 10, 'PRC_EDD': 10,
    'PRC_HIS': 10, 'PRC_GEO': 10, 'PRC_MOR': 10, 'PRC_CIV': 10, 'PRC_DRD': 10, 'PRC_REG': 10,
    'PRC_ADO': 10, 'PRC_AAP': 10, 'PRC_ACA': 10, 'PRC_TIT': 10, 'PRC_TIP': 10, 'PRC_EPS': 10,
    'PRC_DES': 10, 'PRC_MUS': 10, 'PRC_DRA': 10,
}
NIVEAUX = ['CP1_FR', 'CP2_FR', 'CE1_FR', 'CE2_FR', 'CM1_FR', 'CM2_FR']   # SIL → CM2
SANS_HISTOIRE_GEO = {'CP1_FR', 'CP2_FR'}


def programme(code_niveau):
    """Matières et coefficients du bulletin par compétences pour un niveau (total CP : 330 / 10)."""
    return {code: bareme // 10 for code, bareme in BAREMES.items()
            if not (code in ('PRC_HIS', 'PRC_GEO') and code_niveau in SANS_HISTOIRE_GEO)}


def preparer(ecole, annee):
    """Grille et cours de l'école pour l'année ; renvoie (coefficients créés, cours créés)."""
    existants = set(CoefficientMatiere.objects.filter(etablissement=ecole, code_annee=annee)
                    .values_list('niveau_scolaire_id', 'code_matiere_id'))
    coefs = [CoefficientMatiere(etablissement=ecole, code_annee=annee, niveau_scolaire_id=niveau, serie='',
                                code_matiere_id=matiere, coef=coef)
             for niveau in NIVEAUX for matiere, coef in programme(niveau).items()
             if (niveau, matiere) not in existants]
    CoefficientMatiere.objects.bulk_create(coefs)

    cours_existants = set(Cours.objects.filter(etablissement=ecole, code_annee=annee)
                          .values_list('code_classe_id', 'code_matiere_id'))
    cours = [Cours(code_matiere_id=matiere, code_classe=classe, mle_ens_id=classe.titulaire_id, semestre='AN',
                   code_annee=annee, etablissement=ecole)
             for classe in Classe.objects.filter(etablissement=ecole, niveau_scolaire__in=NIVEAUX)
             for matiere in programme(classe.niveau_scolaire_id)
             if (classe.pk, matiere) not in cours_existants]
    Cours.objects.bulk_create(cours)
    return len(coefs), len(cours)


class Command(BaseCommand):
    help = "Passe une école primaire au bulletin par compétences (aperçu ; --appliquer)."

    def add_arguments(self, parser):
        parser.add_argument('--etab', required=True, action='append', help="École (code_etab), répétable.")
        parser.add_argument('--annee', action='append', help="Année (répétable). Défaut : l'année en cours.")
        parser.add_argument('--appliquer', action='store_true', help='Enregistre les changements.')

    def handle(self, *args, **opts):
        ecoles = list(Etablissement.objects.filter(code_etab__in=opts['etab'], type_etab='PRIMAIRE'))
        inconnues = set(opts['etab']) - {e.code_etab for e in ecoles}
        if inconnues:
            raise CommandError(f"École(s) primaire(s) introuvable(s) : {', '.join(sorted(inconnues))}")
        annees = (list(Annee.objects.filter(code_annee__in=opts['annee'])) if opts['annee']
                  else list(Annee.objects.filter(statut='EN COURS')))
        if not annees:
            raise CommandError('Aucune année.')
        manquantes = set(BAREMES) - set(Matiere.objects.filter(code_matiere__in=BAREMES).values_list('pk', flat=True))
        if manquantes:
            raise CommandError(f"Matières absentes (migration 0045 non appliquée ?) : {', '.join(sorted(manquantes))}")

        with transaction.atomic():
            for annee in annees:
                n = generer_sequences(annee.pk, 'PRIMAIRE')
                self.stdout.write(f"{annee.code_annee} : {n} séquence(s) du primaire créée(s)")
            for ecole in ecoles:
                ecole.bulletin_primaire = 'COMPETENCES'
                ecole.save(update_fields=['bulletin_primaire'])
                for annee in annees:
                    nc, nk = preparer(ecole, annee)
                    self.stdout.write(f"{ecole.lib_etab} — {annee.code_annee} : {nc} coefficient(s), {nk} cours ajouté(s)")
                sans_niveau = Classe.objects.filter(etablissement=ecole, niveau_scolaire__isnull=True).count()
                if sans_niveau:
                    self.stdout.write(self.style.WARNING(
                        f"  {sans_niveau} classe(s) sans niveau : pas de cours (voir deduire_niveaux_series)."))
            if not opts['appliquer']:
                transaction.set_rollback(True)
        self.stdout.write(self.style.SUCCESS('Enregistré.') if opts['appliquer']
                          else self.style.WARNING('Aperçu seulement : relancer avec --appliquer pour enregistrer.'))
