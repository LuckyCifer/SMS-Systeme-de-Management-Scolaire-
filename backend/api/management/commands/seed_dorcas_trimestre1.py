"""
Groupe Scolaire Bilingue Dorcas, 2026-2027 : passage au bulletin par compétences, données
fictives de la deuxième séquence et clôture du premier trimestre.

1. Modèle « bulletin par compétences » (commande passer_competences) : séquences du
   primaire, grille des niveaux SIL → CM2, cours PRC_* des classes francophones tenus par
   le maître titulaire.
2. Séquence 1 = notes d'octobre (leurs dates tombent dans la séquence) :
   - les fiches d'octobre encore soumises ou en brouillon sont validées (conseil de classe) ;
   - classes anglophones et maternelle : fiches et notes passent du mois d'octobre à la
     séquence 1, sans autre changement ;
   - classes francophones (SIL → CM2) : les notes du carnet (PRF_*) sont converties en
     sous-matières du programme par compétences, d'après le niveau de chaque élève dans la
     matière d'origine (Orthographe → Orthographe et Dictée, Mathématiques → Calcul rapide et
     Problèmes…) ; les fiches PRF d'octobre sont remplacées par des fiches PRC validées.
3. Séquence 2 : une fiche de composition validée par classe et par matière du programme
   (barème de la grille au primaire francophone : 10, Problèmes 40 ; 20 en anglophone, 10 en
   maternelle), notes cohérentes avec la séquence 1 de chaque élève, quelques absences ;
   appel journalier du lendemain du dernier appel jusqu'à la fin du trimestre.
4. Clôture du premier trimestre pour toutes les classes (ClotureNotes, par dor_admin).

Aperçu par défaut ; --appliquer pour enregistrer (sauvegarder la base avant). Refuse de
tourner deux fois.
"""
import random
from collections import defaultdict
from datetime import date, timedelta

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from api.management.commands.passer_competences import NIVEAUX, preparer
from api.management.commands.seed_mbouda_2026 import MOTIFS
from api.models import (Annee, Appel, AppelLigne, Classe, ClotureNotes, CoefficientMatiere, Cours, Etablissement,
                        Evaluation, FicheNotes, FicheNotesDetail, Inscription, Periode, TypeEvaluation)
from api.notes import generer_sequences, importer_fiche

ECOLE, ANNEE = 'ETAB003', '2026-2027'
MATERNELLE = {'PS_FR', 'MS_FR', 'GS_FR', 'N1_EN', 'N2_EN'}
# Sous-matière du programme par compétences → matières du carnet dont elle reprend le niveau.
SOURCES = {
    'PRC_EXO': ['PRF_QUE'], 'PRC_LEC': ['PRF_QUE'], 'PRC_ECR': ['PRF_PEC'], 'PRC_ORT': ['PRF_ORT'],
    'PRC_VOC': ['PRF_QUE', 'PRF_ORT'], 'PRC_DIC': ['PRF_ORT'], 'PRC_GRA': ['PRF_ORT', 'PRF_QUE'],
    'PRC_CNJ': ['PRF_ORT', 'PRF_PEC'], 'PRC_PRE': ['PRF_PEC'], 'PRC_LCN': ['PRF_QUE', 'PRF_CHA'],
    'PRC_CAL': ['PRF_MAT'], 'PRC_PRB': ['PRF_MAT'],
    'PRC_SVI': ['PRF_SCI'], 'PRC_SPC': ['PRF_SCI'], 'PRC_TEC': ['PRF_SCI', 'PRF_INF'], 'PRC_SAP': ['PRF_SCI', 'PRF_ACT'],
    'PRC_EDD': ['PRF_SCI', 'PRF_HG'], 'PRC_HIS': ['PRF_HG'], 'PRC_GEO': ['PRF_HG'],
    'PRC_MOR': ['PRF_HG', 'PRF_ACT'], 'PRC_CIV': ['PRF_HG'], 'PRC_DRD': ['PRF_HG', 'PRF_QUE'], 'PRC_REG': ['PRF_ACT', 'PRF_HG'],
    'PRC_ADO': ['PRF_ACT'], 'PRC_AAP': ['PRF_ACT', 'PRF_SCI'], 'PRC_ACA': ['PRF_DES', 'PRF_ACT'],
    'PRC_TIT': ['PRF_INF'], 'PRC_TIP': ['PRF_INF'], 'PRC_EPS': ['PRF_ACT', 'PRF_CHA'],
    'PRC_DES': ['PRF_DES'], 'PRC_MUS': ['PRF_CHA'], 'PRC_DRA': ['PRF_CHA', 'PRF_QUE'],
}


def borner(note):
    return max(1.0, min(20.0, note))


def sur_bareme(note20, bareme):
    """Note /20 → note saisie sur le barème de la fiche, au demi-point."""
    return round(note20 * bareme / 20 * 2) / 2


class Command(BaseCommand):
    help = "Dorcas 2026-2027 : bulletin par compétences, séquence 2 et clôture du 1er trimestre (aperçu ; --appliquer)."

    def add_arguments(self, parser):
        parser.add_argument('--appliquer', action='store_true', help='Enregistre les données.')

    def handle(self, *args, **opts):
        random.seed(20261222)
        self.etab = Etablissement.objects.get(pk=ECOLE)
        self.annee = Annee.objects.get(pk=ANNEE)
        self.t1 = Periode.objects.filter(code_annee=ANNEE, type_etab='PRIMAIRE', periode_parent__isnull=True,
                                         type_periode='ORDINAIRE').order_by('date_debut').first()
        self.octobre = Periode.objects.get(periode_parent=self.t1, lib_periode='Octobre')
        self.compo = TypeEvaluation.objects.get(type_etab='PRIMAIRE', lib_type_eval='Composition')
        if ClotureNotes.objects.filter(etablissement=self.etab, code_periode=self.t1).exists():
            raise CommandError('Le premier trimestre de Dorcas est déjà clos : commande déjà appliquée.')
        self.bilan = []
        with transaction.atomic():
            self._modele()
            self._sequence_1()
            self._sequence_2()
            self._appels()
            self._cloture()
            if not opts['appliquer']:
                transaction.set_rollback(True)
        for ligne in self.bilan:
            self.stdout.write(f'- {ligne}')
        self.stdout.write(self.style.SUCCESS('Enregistré.') if opts['appliquer']
                          else self.style.WARNING('Aperçu seulement : relancer avec --appliquer pour enregistrer.'))

    # ── 1. Modèle de bulletin ─────────────────────────────────────────────────
    def _modele(self):
        n = generer_sequences(ANNEE, 'PRIMAIRE')
        self.etab.bulletin_primaire = 'COMPETENCES'
        self.etab.save(update_fields=['bulletin_primaire'])
        nc, nk = preparer(self.etab, self.annee)
        self.s1, self.s2 = Periode.objects.filter(periode_parent=self.t1, lib_periode__startswith='Séquence') \
                                          .order_by('date_debut')[:2]
        if FicheNotes.objects.filter(etablissement=self.etab, code_periode=self.s2).exists():
            raise CommandError('La séquence 2 de Dorcas a déjà des fiches de notes : commande déjà appliquée.')
        self.classes = {c.pk: c for c in Classe.objects.filter(etablissement=self.etab).select_related('titulaire')}
        self.eleves = defaultdict(list)
        for i in Inscription.objects.filter(etablissement=self.etab, code_annee=ANNEE).select_related('mle_etudiant'):
            self.eleves[i.code_classe_id].append(i.mle_etudiant)
        self.bilan.append(f'Bulletin par compétences : {n} séquence(s) du primaire créée(s), {nc} coefficient(s), '
                          f'{nk} cours PRC ajouté(s)')

    def _francophone(self, classe):
        return classe.niveau_scolaire_id in NIVEAUX

    def _grille(self, classe):
        """Sous-matière PRC_* → coefficient pour une classe francophone (grille de l'année)."""
        return dict(CoefficientMatiere.objects.filter(etablissement=self.etab, code_annee=self.annee,
                                                      niveau_scolaire=classe.niveau_scolaire_id, serie='',
                                                      code_matiere__code_matiere__startswith='PRC_')
                    .values_list('code_matiere', 'coef'))

    def _fiche(self, classe, matiere, periode, bareme, jour, notes):
        """Fiche validée de la classe : notes {élève: note /20 | 'ABS' | 'ABS_J'}, reportée dans Evaluation."""
        fiche = FicheNotes.objects.create(
            code_matiere_id=matiere, code_classe=classe, mle_ens_id=classe.titulaire_id, code_periode=periode,
            code_annee=self.annee, code_type_eval=self.compo, bareme=bareme, statut='VALIDE',
            date_evaluation=jour, etablissement=self.etab)
        FicheNotesDetail.objects.bulk_create([
            FicheNotesDetail(code_fiche=fiche, mle_etudiant=e, absent=True, justifie=(n == 'ABS_J'))
            if n in ('ABS', 'ABS_J') else FicheNotesDetail(code_fiche=fiche, mle_etudiant=e, note=sur_bareme(n, bareme))
            for e, n in notes.items()])
        return importer_fiche(fiche)

    # ── 2. Séquence 1 : notes d'octobre ───────────────────────────────────────
    def _sequence_1(self):
        fiches = FicheNotes.objects.filter(etablissement=self.etab, code_periode=self.octobre)
        en_attente = fiches.exclude(statut='VALIDE')
        validees = en_attente.count()
        for fiche in en_attente:
            importer_fiche(fiche)
        en_attente.update(statut='VALIDE')

        franco = [c for c in self.classes.values() if self._francophone(c)]
        # Classes anglophones et maternelle : même matières, la période change.
        autres = [c.pk for c in self.classes.values() if not self._francophone(c)]
        n_evals = Evaluation.objects.filter(etablissement=self.etab, code_periode=self.octobre,
                                            code_classe__in=autres).update(code_periode=self.s1)
        n_fiches = fiches.filter(code_classe__in=autres).update(code_periode=self.s1)

        # Classes francophones : conversion PRF → PRC, élève par élève.
        convertis, fiches_prc = 0, 0
        for classe in franco:
            source = defaultdict(dict)        # élève → matière PRF → note /20 | 'ABS' | 'ABS_J'
            for e in Evaluation.objects.filter(code_classe=classe, code_periode=self.octobre):
                source[e.mle_etudiant_id][e.code_matiere_id] = 'ABS_J' if e.dispense else float(e.note or 0)
            grille = self._grille(classe)
            jours = {m: f.date_evaluation for m, f in
                     ((f.code_matiere_id, f) for f in fiches.filter(code_classe=classe))}
            for matiere, coef in grille.items():
                notes = {}
                for eleve in self.eleves[classe.pk]:
                    s = source.get(eleve.pk, {})
                    chiffres = [v for v in s.values() if isinstance(v, float)]
                    moyenne = sum(chiffres) / len(chiffres) if chiffres else 11.0
                    origines = [s[m] for m in SOURCES[matiere] if m in s]
                    if origines and all(o == 'ABS_J' for o in origines):
                        notes[eleve] = 'ABS_J'
                        continue
                    base = [o for o in origines if isinstance(o, float)]
                    niveau = (0.7 * sum(base) / len(base) + 0.3 * moyenne) if base else moyenne
                    notes[eleve] = borner(niveau + random.gauss(0, 1.3))
                jour = jours.get(SOURCES[matiere][0]) or date(2026, 10, 23)
                convertis += self._fiche(classe, matiere, self.s1, coef * 10, jour, notes)
                fiches_prc += 1
        prf = FicheNotes.objects.filter(etablissement=self.etab, code_periode=self.octobre,
                                        code_classe__in=[c.pk for c in franco])
        supprimees_evals = Evaluation.objects.filter(code_periode=self.octobre,
                                                     code_classe__in=[c.pk for c in franco]).delete()[0]
        supprimees_fiches = prf.count()
        prf.delete()
        self.bilan.append(f'Séquence 1 : {validees} fiche(s) d\'octobre en attente validée(s) ; anglophone et maternelle : '
                          f'{n_fiches} fiches et {n_evals} notes passées d\'octobre à la séquence 1 ; francophone : '
                          f'{supprimees_fiches} fiches et {supprimees_evals} notes du carnet remplacées par '
                          f'{fiches_prc} fiches et {convertis} notes par compétences')

    # ── 3. Séquence 2 ─────────────────────────────────────────────────────────
    def _niveaux_s1(self):
        """Élève → (moyenne générale /20, {matière: note /20}) de la séquence 1."""
        par_eleve = defaultdict(dict)
        for e in Evaluation.objects.filter(etablissement=self.etab, code_periode=self.s1, note__isnull=False):
            par_eleve[e.mle_etudiant_id][e.code_matiere_id] = float(e.note)
        return {mle: (sum(n.values()) / len(n), n) for mle, n in par_eleve.items()}

    def _sequence_2(self):
        niveaux = self._niveaux_s1()
        # Progression propre à chaque élève sur le trimestre (la plupart progressent un peu).
        progres = {e.pk: random.gauss(0.3, 0.9) for v in self.eleves.values() for e in v}
        nb_fiches, nb_notes, absences = 0, 0, 0
        for classe in self.classes.values():
            if self._francophone(classe):
                programme = {m: c * 10 for m, c in self._grille(classe).items()}
            else:
                bareme = 10 if classe.niveau_scolaire_id in MATERNELLE else 20
                programme = {m: bareme for m in Cours.objects.filter(code_classe=classe, code_annee=self.annee)
                             .values_list('code_matiere', flat=True).distinct()}
            for matiere, bareme in programme.items():
                notes = {}
                for eleve in self.eleves[classe.pk]:
                    if random.random() < 0.02:
                        notes[eleve] = 'ABS_J' if random.random() < 0.5 else 'ABS'
                        absences += 1
                        continue
                    moyenne, par_matiere = niveaux.get(eleve.pk, (11.5, {}))
                    precedente = par_matiere.get(matiere, moyenne)
                    niveau = 0.55 * precedente + 0.45 * moyenne + progres.get(eleve.pk, 0)
                    notes[eleve] = borner(niveau + random.gauss(0, 1.6))
                jour = date(2026, 12, 7) + timedelta(days=random.choice([0, 1, 2, 3, 4, 7, 8]))
                nb_notes += self._fiche(classe, matiere, self.s2, bareme, jour, notes)
                nb_fiches += 1
        self.bilan.append(f'Séquence 2 : {nb_fiches} fiches de composition validées (du 7 au 15/12/2026), '
                          f'{nb_notes} notes reportées, {absences} absences aux compositions')

    # ── Appel journalier de la séquence 2 ─────────────────────────────────────
    def _appels(self):
        dernier = Appel.objects.filter(etablissement=self.etab).order_by('-date').values_list('date', flat=True).first()
        debut = (dernier or self.s2.date_debut.date()) + timedelta(days=1)
        fin = min(self.t1.date_fin.date(), date.today())
        # Les élèves les plus souvent absents jusqu'ici le restent.
        absences = defaultdict(int)
        for mle in AppelLigne.objects.filter(appel__etablissement=self.etab, statut='ABSENT') \
                                     .values_list('mle_etudiant', flat=True):
            absences[mle] += 1
        absenteistes = set(sorted(absences, key=absences.get, reverse=True)[:4])
        appels, lignes_total, jour = 0, 0, debut
        while jour <= fin:
            if jour.weekday() < 5:
                for classe in self.classes.values():
                    creneaux = ['MATIN'] if classe.niveau_scolaire_id in MATERNELLE else ['MATIN', 'APRES_MIDI']
                    for creneau in creneaux:
                        appel = Appel.objects.create(etablissement=self.etab, code_classe=classe, date=jour,
                                                     creneau=creneau, fait_par=classe.titulaire_id or '')
                        lignes = []
                        for e in self.eleves[classe.pk]:
                            r = random.random()
                            seuil = 0.18 if e.pk in absenteistes else 0.025
                            statut = 'ABSENT' if r < seuil else 'RETARD' if r < seuil + 0.03 else 'PRESENT'
                            justifiee = statut == 'ABSENT' and e.pk not in absenteistes and random.random() < 0.6
                            lignes.append(AppelLigne(appel=appel, mle_etudiant=e, statut=statut, justifiee=justifiee,
                                                     motif=random.choice(MOTIFS) if justifiee else None,
                                                     minutes_retard=random.choice([5, 10, 15, 20]) if statut == 'RETARD' else 0))
                        AppelLigne.objects.bulk_create(lignes)
                        appels += 1
                        lignes_total += len(lignes)
            jour += timedelta(days=1)
        self.bilan.append(f'Appel journalier du {debut:%d/%m/%Y} au {fin:%d/%m/%Y} : {appels} appels, {lignes_total} lignes')

    # ── 4. Clôture du premier trimestre ───────────────────────────────────────
    def _cloture(self):
        ClotureNotes.objects.bulk_create([
            ClotureNotes(etablissement=self.etab, code_classe=c, code_periode=self.t1, cloturee_par='dor_admin')
            for c in self.classes.values()])
        self.bilan.append(f'Premier trimestre clos pour les {len(self.classes)} classes (séquences 1 et 2 comprises)')
