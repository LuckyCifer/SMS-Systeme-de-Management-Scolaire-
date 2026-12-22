"""
api/cycles.py — Cycles du supérieur (BTS, Licence, Master…) et classes qu'ils accueillent.

Dans un institut supérieur de formation professionnelle, les deux premières années (niveaux 1
et 2) sont celles du BTS, puis la Licence (niveau 3). Le BTS n'est pas obligatoire : un
étudiant peut entrer directement en Licence dès le niveau 1, dans les mêmes classes que les
étudiants de BTS (cas rare). Une classe accueille donc les étudiants de son cycle, et aussi
ceux d'une Licence dont elle précède le premier niveau. Le BTS n'existe pas dans les
universités publiques.
"""
import re


def est_bts(cycle):
    return bool(re.search(r'\bbts\b|brevet', f'{cycle.code_cycle} {cycle.lib_cycle}', re.I))


def est_licence(cycle):
    texte = f'{cycle.code_cycle} {cycle.lib_cycle}'
    return bool(re.search(r'licence|\blic\b', texte, re.I)) and not re.search(r'master|doctorat', texte, re.I)


def rang(lib_niveau):
    """Année d'études d'un niveau interne (« Niveau 2 », « BTS 2 », « Licence 3 (L3) » → 2, 2, 3)."""
    chiffres = re.search(r'\d+', lib_niveau or '')
    return int(chiffres.group()) if chiffres else None


def premier_rang(cycle):
    from .models import Niveau
    rangs = [r for r in (rang(lib) for lib in Niveau.objects.filter(code_cycle=cycle).values_list('lib_niveau', flat=True))
             if r is not None]
    return min(rangs) if rangs else None


def cycle_accepte_classe(cycle, classe):
    """Vrai si un étudiant inscrit dans `cycle` peut suivre la classe (voir le module)."""
    cycle_classe = classe.code_niveau.code_cycle if classe.code_niveau_id else None
    if cycle_classe is None or cycle.pk == cycle_classe.pk:
        return True
    if est_licence(cycle):
        debut, r = premier_rang(cycle), rang(classe.code_niveau.lib_niveau)
        return debut is not None and r is not None and r < debut
    return False
