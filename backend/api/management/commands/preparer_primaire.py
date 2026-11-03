"""
Prépare une année scolaire pour les écoles primaires :
- trimestres du primaire de l'année (dates des trimestres du secondaire de la même année,
  à défaut celles du primaire de l'année précédente décalées d'un an) et leurs mois, d'octobre
  à juin (carnet mensuel, notes.generer_mois), pour l'année et la précédente ; les notes et
  fiches saisies directement sur un trimestre sont rattachées au mois de leur date ;
- niveau des classes qui n'en ont pas (maternelle : Petite Section, Nursery 1…) et
  sous-système (francophone / anglophone) des classes d'une école bilingue, d'après leur niveau ;
- maître titulaire, quand un seul enseignant tenait tous les cours de la classe l'an dernier ;
- cours de l'année, reconduits depuis l'année précédente (même matière, même enseignant ;
  à défaut d'enseignant, le titulaire).

Aperçu par défaut ; --appliquer pour enregistrer. Relançable : rien n'est créé en double.
"""
from collections import defaultdict
from datetime import timedelta

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from api.deduction_classes import deduire_niveau_serie
from api.models import Annee, Classe, Cours, Etablissement, Evaluation, FicheNotes, NiveauScolaire, Periode
from api.notes import generer_mois


def creer_trimestres(annee, precedente):
    """
    Crée les trois trimestres du primaire de l'année s'ils n'existent pas (dates des
    trimestres du secondaire de l'année, à défaut celles du primaire de l'année précédente
    décalées d'un an). Renvoie les lignes du bilan.
    """
    existants = Periode.objects.filter(code_annee=annee, type_etab='PRIMAIRE', periode_parent__isnull=True)
    if existants.exists():
        return [f"Trimestres du primaire {annee.code_annee} : déjà présents ({existants.count()})."]
    modele = list(Periode.objects.filter(code_annee=annee, type_etab='SECONDAIRE', periode_parent__isnull=True,
                                         type_periode='ORDINAIRE').order_by('date_debut'))[:3]
    decalage = timedelta(0)
    if len(modele) < 3 and precedente:
        modele = list(Periode.objects.filter(code_annee=precedente, type_etab='PRIMAIRE', periode_parent__isnull=True,
                                             type_periode='ORDINAIRE').order_by('date_debut'))[:3]
        decalage = timedelta(days=364)   # même jour de la semaine, un an plus tard
    if len(modele) < 3:
        return [f"Trimestres du primaire {annee.code_annee} : aucun modèle de dates, à créer dans Paramétrage."]
    lignes = []
    for i, p in enumerate(modele, 1):
        Periode.objects.create(
            lib_periode=f'Trimestre {i} PRI', code_annee=annee, type_etab='PRIMAIRE', type_periode='ORDINAIRE',
            date_debut=p.date_debut + decalage if p.date_debut else None,
            date_fin=p.date_fin + decalage if p.date_fin else None,
        )
        lignes.append(f"Trimestre {i} PRI {annee.code_annee} créé "
                      f"({(p.date_debut + decalage):%d/%m/%Y} → {(p.date_fin + decalage):%d/%m/%Y}).")
    return lignes


class Command(BaseCommand):
    help = "Prépare l'année des écoles primaires : trimestres, niveaux, titulaires, cours (aperçu ; --appliquer)."

    def add_arguments(self, parser):
        parser.add_argument('--annee', help="Année à préparer (par défaut : l'année en cours).")
        parser.add_argument('--etab', help="Limite à une école (code_etab).")
        parser.add_argument('--appliquer', action='store_true', help='Enregistre les changements.')

    def handle(self, *args, **opts):
        annee = (Annee.objects.filter(code_annee=opts['annee']).first() if opts['annee']
                 else Annee.objects.filter(statut='EN COURS').first())
        if not annee:
            raise CommandError("Année introuvable.")
        precedente = Annee.objects.filter(code_annee__lt=annee.code_annee).order_by('-code_annee').first()
        ecoles = Etablissement.objects.filter(type_etab='PRIMAIRE')
        if opts['etab']:
            ecoles = ecoles.filter(code_etab=opts['etab'])
        self.lignes = []

        with transaction.atomic():
            self._trimestres(annee, precedente)
            for a in filter(None, (precedente, annee)):
                self._mois(a, ecoles)
            for ecole in ecoles.order_by('code_etab'):
                self.lignes.append(f"\n── {ecole.lib_etab} ({ecole.code_etab})")
                self._classes(ecole)
                self._titulaires(ecole, precedente)
                self._cours(ecole, annee, precedente)
            if not opts['appliquer']:
                transaction.set_rollback(True)

        for ligne in self.lignes:
            self.stdout.write(ligne)
        self.stdout.write(self.style.SUCCESS('\nChangements enregistrés.') if opts['appliquer']
                          else self.style.WARNING('\nAperçu seulement : relancer avec --appliquer pour enregistrer.'))

    # ── Trimestres ────────────────────────────────────────────────────────────
    def _trimestres(self, annee, precedente):
        self.lignes += creer_trimestres(annee, precedente)

    # ── Mois (carnet mensuel) ─────────────────────────────────────────────────
    def _mois(self, annee, ecoles):
        n = generer_mois(annee.pk)
        self.lignes.append(f"Mois du primaire {annee.code_annee} : {n} créé(s).")
        deplacees = 0
        for trimestre in Periode.objects.filter(code_annee=annee, type_etab='PRIMAIRE', periode_parent__isnull=True):
            for mois in trimestre.sous_periodes.all():
                debut, fin = mois.date_debut.date(), mois.date_fin.date()
                deplacees += Evaluation.objects.filter(
                    code_periode=trimestre, etablissement__in=ecoles,
                    date_eval__date__gte=debut, date_eval__date__lte=fin).update(code_periode=mois)
                deplacees += FicheNotes.objects.filter(
                    code_periode=trimestre, etablissement__in=ecoles,
                    date_evaluation__gte=debut, date_evaluation__lte=fin).update(code_periode=mois)
        if deplacees:
            self.lignes.append(f"  {deplacees} note(s) et fiche(s) du trimestre rattachée(s) à leur mois.")

    # ── Niveau et sous-système des classes ───────────────────────────────────
    def _classes(self, ecole):
        niveaux = {n.code_niveau: n for n in NiveauScolaire.objects.filter(type_etab='PRIMAIRE')}
        for classe in Classe.objects.filter(etablissement=ecole).order_by('lib_classe'):
            changes = []
            if not classe.niveau_scolaire_id:
                d = deduire_niveau_serie(classe.lib_classe)
                if d['niveau'] in niveaux:
                    classe.niveau_scolaire_id = d['niveau']
                    changes.append(f"niveau {niveaux[d['niveau']].lib_niveau}")
                else:
                    self.lignes.append(f"  {classe.lib_classe} : niveau non déduit ({d['remarque']}), à choisir dans Classes.")
            niveau = niveaux.get(classe.niveau_scolaire_id)
            if ecole.systeme == 'BILINGUE' and not classe.systeme and niveau:
                classe.systeme = niveau.systeme
                changes.append('anglophone' if niveau.systeme == 'ANGLOPHONE' else 'francophone')
            if changes:
                classe.save(update_fields=['niveau_scolaire', 'systeme'])
                self.lignes.append(f"  {classe.lib_classe} : {', '.join(changes)}.")

    # ── Maîtres titulaires ────────────────────────────────────────────────────
    def _titulaires(self, ecole, precedente):
        if not precedente:
            return
        par_classe = defaultdict(set)
        for code_classe, mle_ens in Cours.objects.filter(etablissement=ecole, code_annee=precedente) \
                .values_list('code_classe_id', 'mle_ens_id'):
            par_classe[code_classe].add(mle_ens)
        for classe in Classe.objects.filter(etablissement=ecole, titulaire__isnull=True).select_related():
            enseignants = par_classe.get(classe.code_classe, set())
            if len(enseignants) == 1 and None not in enseignants:
                classe.titulaire_id = enseignants.pop()
                classe.save(update_fields=['titulaire'])
                self.lignes.append(f"  {classe.lib_classe} : titulaire {classe.titulaire.nom_ens} "
                                   f"{classe.titulaire.prenom_ens or ''}".rstrip() + '.')
        sans = Classe.objects.filter(etablissement=ecole, titulaire__isnull=True).count()
        if sans:
            self.lignes.append(f"  {sans} classe(s) sans titulaire : à désigner dans Classes.")

    # ── Cours de l'année ──────────────────────────────────────────────────────
    def _cours(self, ecole, annee, precedente):
        deja = set(Cours.objects.filter(etablissement=ecole, code_annee=annee)
                   .values_list('code_classe_id', 'code_matiere_id'))
        crees, classes = 0, set()
        if precedente:
            for c in Cours.objects.filter(etablissement=ecole, code_annee=precedente).select_related('code_classe'):
                if (c.code_classe_id, c.code_matiere_id) in deja:
                    continue
                deja.add((c.code_classe_id, c.code_matiere_id))
                Cours.objects.create(
                    code_matiere_id=c.code_matiere_id, code_classe_id=c.code_classe_id, code_annee=annee,
                    semestre='AN', mle_ens_id=c.mle_ens_id or c.code_classe.titulaire_id,
                    quota_horaire=c.quota_horaire, etablissement=ecole,
                )
                crees += 1
                classes.add(c.code_classe_id)
        self.lignes.append(f"  Cours {annee.code_annee} : {crees} reconduit(s) dans {len(classes)} classe(s).")
        sans = Classe.objects.filter(etablissement=ecole).exclude(
            code_classe__in={k[0] for k in deja}).values_list('lib_classe', flat=True)
        if sans:
            self.lignes.append(f"  Classes sans aucun cours en {annee.code_annee} : {', '.join(sorted(sans))}.")
