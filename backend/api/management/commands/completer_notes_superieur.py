"""
Complète les notes fictives d'une école supérieure pour une année, puis délibère selon sa règle
de passage (Etablissement.regle_lmd) :
1. les notes de l'école saisies avec un type d'évaluation qui n'est pas du supérieur (« Devoir »,
   « Interrogation » du primaire, données importées) passent en « Session normale », pour que
   le rattrapage puisse les remplacer ;
2. chaque étudiant inscrit reçoit une note de session normale dans chaque ECUE de sa classe où
   il n'en a pas, autour de son propre niveau (moyenne de ses notes existantes) ;
3. délibération de session normale ;
4. rattrapage des étudiants ajournés dans les ECUE à repasser (sous 10 avec la règle « toutes
   les matières », ECUE des UE non acquises sinon) ; la note remplace celle de la session
   normale ;
5. délibération de rattrapage : ADMIS ou REDOUBLE.

Données fictives uniquement. Aperçu par défaut ; --appliquer pour enregistrer.

    python manage.py completer_notes_superieur --etab ETAB001
    python manage.py completer_notes_superieur --etab ETAB001 --appliquer
"""
import random
from collections import Counter, defaultdict
from datetime import datetime, timedelta

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Avg, Q

from api.models import Annee, Classe, Cours, Decision, Etablissement, Evaluation, Inscription, TypeEvaluation
from api.notes import deliberer, periodes_semestres, releve_lmd, sans_rattrapage


def simuler_rattrapage(etab, annee, niveau, type_rattrapage, date_epreuves):
    """
    Notes de rattrapage des étudiants ajournés en session normale ; renvoie le nombre d'épreuves.
    Les ECUE à repasser se jugent sur la session normale seule ; une ECUE qui a déjà sa note de
    rattrapage n'en reçoit pas d'autre (commande relancée après un changement de règle).
    """
    evals = sans_rattrapage(Evaluation.objects.filter(etablissement=etab))
    deja = set(Evaluation.objects.filter(etablissement=etab, code_type_eval=type_rattrapage)
               .values_list('mle_etudiant', 'code_matiere', 'code_periode'))
    periodes = periodes_semestres(annee.pk)
    ajournes = set(Decision.objects.filter(etablissement=etab, code_annee=annee, session='NORMALE', resultat='AJOURNE')
                   .values_list('mle_etudiant', flat=True))
    toutes = etab.regle_lmd == 'TOUTES_MATIERES'
    nouvelles = []
    for code in Classe.objects.filter(etablissement=etab).values_list('pk', flat=True):
        for r in releve_lmd(evals, code, annee.pk):
            if r['mle_etudiant'] not in ajournes:
                continue
            for s in r['semestres']:
                for u in s['ues']:
                    for e in u['ecues']:
                        a_repasser = e['moyenne'] is not None and (e['moyenne'] < 10 if toutes else not u['acquise'])
                        if a_repasser and (r['mle_etudiant'], e['code_matiere'], periodes[s['semestre']].pk) not in deja:
                            note = max(4.0, min(18.0, round(random.gauss(niveau.get(r['mle_etudiant'], 12) + 1.2, 2.0) * 4) / 4))
                            nouvelles.append(Evaluation(
                                mle_etudiant_id=r['mle_etudiant'], code_matiere_id=e['code_matiere'], code_classe_id=code,
                                note=note, date_eval=date_epreuves + timedelta(days=random.randint(0, 4)),
                                code_periode=periodes[s['semestre']], code_type_eval=type_rattrapage,
                                code_annee=annee, etablissement=etab))
    Evaluation.objects.bulk_create(nouvelles, batch_size=2000)
    return len(nouvelles)


class Command(BaseCommand):
    help = "Complète les notes fictives d'une école supérieure, rattrapage et délibérations (aperçu ; --appliquer)."

    def add_arguments(self, parser):
        parser.add_argument('--etab', required=True, help='Code de l\'école supérieure.')
        parser.add_argument('--annee', default='2025-2026', help='Année (défaut : 2025-2026).')
        parser.add_argument('--appliquer', action='store_true', help='Enregistre les changements.')

    def handle(self, *args, **opts):
        random.seed(20261105)
        etab = Etablissement.objects.filter(pk=opts['etab'], type_etab='SUPERIEUR').first()
        annee = Annee.objects.filter(pk=opts['annee']).first()
        if not etab or not annee:
            raise CommandError('École supérieure ou année introuvable.')
        periodes = periodes_semestres(annee.pk)
        if len(periodes) < 2:
            raise CommandError('Semestres manquants : lancer d\'abord preparer_lmd --appliquer.')
        normale = TypeEvaluation.objects.get(type_etab='SUPERIEUR', lib_type_eval='Session Normale')
        rattrapage = TypeEvaluation.objects.get(type_etab='SUPERIEUR', lib_type_eval='Rattrapage')
        lignes = [f"{etab.lib_etab} — {annee.code_annee} (règle : {etab.get_regle_lmd_display().lower()})"]
        with transaction.atomic():
            evals = Evaluation.objects.filter(etablissement=etab)
            # Notes de l'année : année renseignée, ou à défaut celle de leur période (données importées).
            de_l_annee = evals.filter(Q(code_annee=annee) | Q(code_annee__isnull=True, code_periode__code_annee=annee))
            a_retyper = list(de_l_annee.exclude(code_type_eval__type_etab='SUPERIEUR').values_list('pk', flat=True))
            n = Evaluation.objects.filter(pk__in=a_retyper).update(code_type_eval=normale)
            lignes.append(f"  {n} note(s) passées en « Session normale » (types d'évaluation d'un autre ordre d'enseignement).")
            # Niveau de chaque étudiant : moyenne de ses notes existantes.
            niveau = {m: float(v) for m, v in de_l_annee.values('mle_etudiant')
                      .annotate(v=Avg('note')).values_list('mle_etudiant', 'v') if v is not None}
            cours = defaultdict(list)
            for cl, mat, sem in Cours.objects.filter(etablissement=etab, code_annee=annee).values_list('code_classe', 'code_matiere', 'semestre'):
                if sem in periodes:
                    cours[cl].append((mat, periodes[sem]))
            notees = set(de_l_annee.values_list('mle_etudiant', 'code_matiere', 'code_periode'))
            nouvelles = []
            for mle, classe in Inscription.objects.filter(etablissement=etab, code_annee=annee).values_list('mle_etudiant', 'code_classe'):
                base = niveau.setdefault(mle, random.gauss(12.3, 2.0))
                for mat, periode in cours[classe]:
                    if (mle, mat, periode.pk) not in notees:
                        note = max(3.0, min(19.5, round(random.gauss(base + 0.6, 2.3) * 4) / 4))
                        nouvelles.append(Evaluation(mle_etudiant_id=mle, code_matiere_id=mat, code_classe_id=classe, note=note,
                                                    date_eval=periode.date_fin - timedelta(days=10), code_periode=periode,
                                                    code_type_eval=normale, code_annee=annee, etablissement=etab))
            Evaluation.objects.bulk_create(nouvelles, batch_size=2000)
            lignes.append(f"  {len(nouvelles)} note(s) de session normale ajoutée(s) dans les ECUE sans note.")
            classes = list(Classe.objects.filter(etablissement=etab, pk__in=cours).values_list('pk', flat=True))
            for code in classes:
                deliberer(evals, code, annee.pk)
            normales = Counter(Decision.objects.filter(etablissement=etab, code_annee=annee, session='NORMALE')
                               .values_list('resultat', flat=True))
            lignes.append(f"  Session normale : {normales['ADMIS']} admis, {normales['AJOURNE']} ajournés.")
            epreuves = simuler_rattrapage(etab, annee, niveau, rattrapage, datetime(int(annee.pk[-4:]), 7, 6))
            for code in classes:
                deliberer(evals, code, annee.pk, session='RATTRAPAGE')
            finales = Counter(Decision.objects.filter(etablissement=etab, code_annee=annee, session='RATTRAPAGE')
                              .values_list('resultat', flat=True))
            lignes.append(f"  Rattrapage : {epreuves} épreuve(s) ; décisions finales : {finales['ADMIS']} admis, "
                          f"{finales['REDOUBLE']} redoublants.")
            if not opts['appliquer']:
                transaction.set_rollback(True)
        for ligne in lignes:
            self.stdout.write(ligne)
        self.stdout.write(self.style.SUCCESS('Changements enregistrés.') if opts['appliquer']
                          else self.style.WARNING('Aperçu seulement : relancer avec --appliquer pour enregistrer.'))
