"""
Met les écoles du supérieur en conformité avec le LMD (modèle du relevé de notes d'ESMATA) :
- semestres : retire les semestres en double qui ne servent à rien, corrige un semestre 1
  qui déborde sur le semestre 2, crée les semestres des années ouvertes qui n'en ont pas
  (dates de l'année précédente décalées d'un an) ;
- unités d'enseignement : regroupe les cours de chaque classe et de chaque semestre qui
  n'ont pas d'UE, par module de matière (une UE par module : « Système d'Information »,
  « Mathématiques »…) ; ces cours deviennent les ECUE de l'UE ;
- crédits : ramène chaque semestre de chaque classe à 30 crédits, en gardant les
  proportions entre ses cours (au moins 1 crédit par cours) ;
- délibération (avec --deliberer) : relance la délibération (session normale) des classes
  qui ont déjà des décisions, pour appliquer les règles LMD (crédits validés par UE). Les
  observations du jury sont conservées. Sans cette option, les décisions ne changent pas.

Aperçu par défaut ; --appliquer pour enregistrer. Relançable : rien n'est créé en double.
"""
from collections import defaultdict
from datetime import timedelta

from django.core.management.base import BaseCommand
from django.db import transaction
from django.db.models import Count

from api.models import (Annee, ClotureNotes, Cours, Decision, Etablissement, Evaluation, Examen, FicheNotes,
                        Periode, RapportAssiduite, UniteEnseignement)
from api.notes import deliberer, rang_niveau

CREDITS_SEMESTRE = 30


def repartir_credits(credits, total=CREDITS_SEMESTRE):
    """Crédits entiers proportionnels (au moins 1 par cours), de somme `total`."""
    base = [c or 1 for c in credits]
    somme = sum(base)
    exacts = [b * total / somme for b in base]
    parts = [max(1, int(x)) for x in exacts]
    ordre = sorted(range(len(base)), key=lambda i: -(exacts[i] - int(exacts[i])))
    i = 0
    while sum(parts) < total:
        parts[ordre[i % len(ordre)]] += 1
        i += 1
    while sum(parts) > total:   # trop de cours à 1 crédit minimum : on retire aux plus gros
        j = max(range(len(parts)), key=lambda k: parts[k])
        parts[j] -= 1
    return parts


class Command(BaseCommand):
    help = "Met les écoles du supérieur en conformité LMD : semestres, UE, crédits, délibération (aperçu ; --appliquer)."

    def add_arguments(self, parser):
        parser.add_argument('--etab', help="Limite à une école (code_etab).")
        parser.add_argument('--deliberer', action='store_true', help='Relance aussi la délibération (règles LMD).')
        parser.add_argument('--appliquer', action='store_true', help='Enregistre les changements.')

    def handle(self, *args, **opts):
        ecoles = Etablissement.objects.filter(type_etab='SUPERIEUR')
        if opts['etab']:
            ecoles = ecoles.filter(code_etab=opts['etab'])
        self.lignes = []
        with transaction.atomic():
            self._semestres()
            for ecole in ecoles.order_by('code_etab'):
                self.lignes.append(f"\n── {ecole.lib_etab} ({ecole.code_etab})")
                self._ues_et_credits(ecole)
                if opts['deliberer']:
                    self._deliberations(ecole)
            if not opts['appliquer']:
                transaction.set_rollback(True)
        for ligne in self.lignes:
            self.stdout.write(ligne)
        self.stdout.write(self.style.SUCCESS('\nChangements enregistrés.') if opts['appliquer']
                          else self.style.WARNING('\nAperçu seulement : relancer avec --appliquer pour enregistrer.'))

    # ── Semestres ─────────────────────────────────────────────────────────────
    @staticmethod
    def _utilisee(periode):
        return any(m.objects.filter(code_periode=periode).exists()
                   for m in (Evaluation, FicheNotes, Examen, ClotureNotes, RapportAssiduite))

    def _semestres(self):
        semestres = lambda annee: list(Periode.objects.filter(code_annee=annee, type_etab='SUPERIEUR',
                                                              periode_parent__isnull=True).order_by('date_debut'))
        for annee in Annee.objects.order_by('code_annee'):
            liste = semestres(annee)
            # Semestres en surnombre et inutilisés (copies au nom d'une école).
            for p in list(liste):
                if len(liste) > 2 and not self._utilisee(p) and p.lib_periode not in ('Semestre 1', 'Semestre 2'):
                    self.lignes.append(f"{annee.code_annee} : semestre « {p.lib_periode} » inutilisé, retiré.")
                    p.delete()
                    liste.remove(p)
            if len(liste) >= 2 and liste[0].date_fin and liste[1].date_debut and liste[0].date_fin >= liste[1].date_debut:
                liste[0].date_fin = liste[1].date_debut - timedelta(days=1)
                liste[0].save(update_fields=['date_fin'])
                self.lignes.append(f"{annee.code_annee} : « {liste[0].lib_periode} » finit désormais le "
                                   f"{liste[0].date_fin:%d/%m/%Y} (il chevauchait « {liste[1].lib_periode} »).")
        for annee in Annee.objects.exclude(statut='CLOTUREE').order_by('code_annee'):
            if semestres(annee):
                continue
            precedente = Annee.objects.filter(code_annee__lt=annee.code_annee).order_by('-code_annee').first()
            modele = semestres(precedente)[:2] if precedente else []
            if len(modele) < 2:
                self.lignes.append(f"{annee.code_annee} : aucun semestre, à créer dans Paramétrage.")
                continue
            for i, p in enumerate(modele, 1):
                Periode.objects.create(lib_periode=f'Semestre {i}', code_annee=annee, type_etab='SUPERIEUR',
                                       type_periode='ORDINAIRE', date_debut=p.date_debut + timedelta(days=364),
                                       date_fin=p.date_fin + timedelta(days=364))
            self.lignes.append(f"{annee.code_annee} : semestres 1 et 2 créés.")

    # ── Unités d'enseignement et crédits ──────────────────────────────────────
    def _ues_et_credits(self, ecole):
        groupes = defaultdict(list)
        for c in (Cours.objects.filter(etablissement=ecole).exclude(semestre__in=('AN', 'T1', 'T2', 'T3'))
                  .select_related('code_matiere__code_module', 'code_classe__code_niveau', 'code_classe__niveau_scolaire')):
            groupes[(c.code_classe_id, c.code_annee_id, c.semestre)].append(c)
        n_ues = n_rattaches = n_semestres = 0
        for (code_classe, _annee, semestre), cours in sorted(groupes.items()):
            classe = cours[0].code_classe
            numero = 2 * (rang_niveau(classe) - 1) + (1 if semestre == 'S1' else 2)
            # UE par module, dans l'ordre alphabétique des modules.
            par_module = defaultdict(list)
            for c in cours:
                if not c.ue_id:
                    par_module[c.code_matiere.code_module].append(c)
            existantes = {u.lib_ue: u for u in UniteEnseignement.objects.filter(code_classe=classe, semestre=semestre)}
            for i, (module, ecues) in enumerate(sorted(par_module.items(), key=lambda x: x[0].lib_module), 1):
                ue = existantes.get(module.lib_module)
                if not ue:
                    ue = UniteEnseignement.objects.create(
                        etablissement=ecole, code_classe=classe, semestre=semestre, lib_ue=module.lib_module,
                        code_ue=f'{code_classe}{numero}{len(existantes) + 1}'[:20], ordre=len(existantes) + 1)
                    existantes[ue.lib_ue] = ue
                    n_ues += 1
                for c in ecues:
                    c.ue = ue
                    c.save(update_fields=['ue'])
                    n_rattaches += 1
            credits = [c.credits for c in cours]
            if sum(credits) != CREDITS_SEMESTRE:
                for c, nouveau in zip(cours, repartir_credits(credits)):
                    if c.credits != nouveau:
                        c.credits = nouveau
                        c.save(update_fields=['credits'])
                n_semestres += 1
        self.lignes.append(f"  {n_ues} UE créée(s), {n_rattaches} cours rattaché(s) à leur UE ; "
                           f"{n_semestres} semestre(s) ramené(s) à {CREDITS_SEMESTRE} crédits.")

    # ── Délibérations ─────────────────────────────────────────────────────────
    def _deliberations(self, ecole):
        evaluations = Evaluation.objects.filter(etablissement=ecole)
        decisions = Decision.objects.filter(etablissement=ecole, session='NORMALE')
        paires = set(decisions.values_list('code_classe_id', 'code_annee_id'))
        for code_classe, code_annee in sorted(paires):
            deliberer(evaluations, code_classe, code_annee)
        if paires:
            bilan = decisions.values('resultat').annotate(n=Count('pk')).order_by('resultat')
            self.lignes.append(f"  Délibération relancée pour {len(paires)} classe(s) : "
                               + ', '.join(f"{r['n']} {r['resultat'].lower()}" for r in bilan))
