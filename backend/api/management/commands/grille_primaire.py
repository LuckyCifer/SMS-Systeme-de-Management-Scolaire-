"""
Grille des coefficients du primaire et de la maternelle (page Coefficients), pour chaque
école primaire et chaque année demandée :
- primaire (SIL → CM2, Class 1 → Class 6) : matières du carnet de notes (modèle du Groupe
  Scolaire Bilingue Dorcas, migration 0040), francophone ou anglophone selon le niveau. Le
  carnet note chaque matière sur un maximum (Mathématiques sur 40, Histoire / Géographie sur
  50…, total sur 240) : le coefficient vaut ce maximum divisé par 10, et la moyenne sur 20 du
  carnet est exactement la moyenne pondérée de api/notes.py ;
- maternelle (Petite → Grande Section, Nursery 1 et 2) : toutes les activités 1.
Une école bilingue reçoit les niveaux des deux sous-systèmes. Un coefficient déjà saisi
n'est jamais modifié : la grille se complète, l'école l'ajuste ensuite dans la page.

Aperçu par défaut ; --appliquer pour enregistrer. Par défaut : année en cours et précédente.
"""
from django.core.management.base import BaseCommand
from django.db import transaction

from api.models import Annee, CoefficientMatiere, Etablissement, Matiere, NiveauScolaire

# Matière → maximum du carnet (« Sur »), dans l'ordre du carnet.
CARNET_FR = {'PRF_ORT': 20, 'PRF_QUE': 20, 'PRF_PEC': 20, 'PRF_MAT': 40, 'PRF_HG': 50, 'PRF_SCI': 20,
             'PRF_DES': 10, 'PRF_CHA': 20, 'PRF_ACT': 20, 'PRF_INF': 20}
CARNET_EN = {'PRE_COM': 10, 'PRE_MAT': 50, 'PRE_ENG': 50, 'PRE_HIC': 20, 'PRE_PHO': 10, 'PRE_ENV': 10,
             'PRE_GEO': 10, 'PRE_HEA': 10, 'PRE_GEN': 10, 'PRE_HOM': 10, 'PRE_MOR': 10, 'PRE_WRI': 10,
             'PRE_ART': 10, 'PRE_MUS': 10, 'PRE_DRA': 10}
COEFS_MATERNELLE = {code: 1 for code in ('MAT_EOR', 'MAT_GRP', 'MAT_CPM', 'MAT_COL', 'MAT_MUS', 'MAT_PSY',
                                         'MAT_ACT', 'MAT_AIF', 'MAT_AIA')}
NIVEAUX_MATERNELLE = {'PS_FR', 'MS_FR', 'GS_FR', 'N1_EN', 'N2_EN'}


def programme(code_niveau):
    """Matières et coefficients d'un niveau du primaire ou de la maternelle."""
    if code_niveau in NIVEAUX_MATERNELLE:
        return COEFS_MATERNELLE
    carnet = CARNET_EN if code_niveau.endswith('_EN') else CARNET_FR
    return {code: maximum // 10 for code, maximum in carnet.items()}


def completer_grille(etab, annee):
    """Crée les coefficients manquants de l'école pour l'année ; renvoie le nombre créé."""
    systemes = ['FRANCOPHONE', 'ANGLOPHONE'] if etab.systeme == 'BILINGUE' else [etab.systeme]
    matieres = set(Matiere.objects.values_list('code_matiere', flat=True))
    existants = set(CoefficientMatiere.objects.filter(etablissement=etab, code_annee=annee)
                    .values_list('niveau_scolaire_id', 'code_matiere_id'))
    nouveaux = [
        CoefficientMatiere(etablissement=etab, code_annee=annee, niveau_scolaire_id=niveau, serie='',
                           code_matiere_id=matiere, coef=coef)
        for niveau in NiveauScolaire.objects.filter(type_etab='PRIMAIRE', systeme__in=systemes)
                                            .values_list('code_niveau', flat=True)
        for matiere, coef in programme(niveau).items()
        if matiere in matieres and (niveau, matiere) not in existants
    ]
    CoefficientMatiere.objects.bulk_create(nouveaux)
    return len(nouveaux)


class Command(BaseCommand):
    help = "Grille des coefficients du primaire et de la maternelle (aperçu ; --appliquer)."

    def add_arguments(self, parser):
        parser.add_argument('--annee', action='append', help="Année (répétable). Défaut : en cours et précédente.")
        parser.add_argument('--etab', help="Limite à une école (code_etab).")
        parser.add_argument('--appliquer', action='store_true', help='Enregistre la grille.')

    def handle(self, *args, **opts):
        if opts['annee']:
            annees = list(Annee.objects.filter(code_annee__in=opts['annee']))
        else:
            courante = Annee.objects.filter(statut='EN COURS').first()
            annees = [courante] + list(Annee.objects.filter(code_annee__lt=courante.code_annee)
                                       .order_by('-code_annee')[:1]) if courante else []
        ecoles = Etablissement.objects.filter(type_etab='PRIMAIRE')
        if opts['etab']:
            ecoles = ecoles.filter(code_etab=opts['etab'])
        with transaction.atomic():
            for ecole in ecoles.order_by('code_etab'):
                for annee in annees:
                    n = completer_grille(ecole, annee)
                    self.stdout.write(f"{ecole.lib_etab} — {annee.code_annee} : {n} coefficient(s) ajouté(s)")
            if not opts['appliquer']:
                transaction.set_rollback(True)
        self.stdout.write(self.style.SUCCESS('Grille enregistrée.') if opts['appliquer']
                          else self.style.WARNING('Aperçu seulement : relancer avec --appliquer pour enregistrer.'))
