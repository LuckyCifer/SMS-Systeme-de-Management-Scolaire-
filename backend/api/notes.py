"""
api/notes.py — Calcul des moyennes, rangs, appréciations et délibérations.

Source de vérité unique pour tout ce qui dérive des notes : l'API (moyennes, bulletins,
génération des décisions) passe par ici, et le frontend affiche ces résultats sans
refaire de calcul de son côté.

Règles par niveau :
  - Poids d'une matière dans la moyenne générale : coefficient de la grille
    (CoefficientMatiere : établissement, année, niveau, série) au primaire et au
    secondaire, crédits LMD (Cours.credits) au supérieur. Une matière notée dans la
    classe mais non composée par un élève compte pour 0 (pas ignorée).
  - Primaire : chaque note /20 est accompagnée d'une appréciation A+/A/ECA/NA
    (00-09 NA, 10-14 ECA, 15-17 A, 18-20 A+), appliquée aussi aux moyennes. Les
    trimestres ont deux sortes de sous-périodes : les mois (carnet mensuel) et les
    séquences (bulletin par compétences) ; chaque école n'utilise que celles de son
    modèle (Etablissement.bulletin_primaire), les autres restent sans notes et ne
    comptent pas dans la moyenne du trimestre.
  - Secondaire : un trimestre peut contenir des séquences (Periode.periode_parent) ; la
    moyenne du trimestre est alors la moyenne de ses séquences.
  - Supérieur (LMD, modèle du relevé d'ESMATA) : les cours sont les éléments constitutifs
    (ECUE) d'unités d'enseignement (UE). Moyenne d'une UE = moyenne de ses ECUE ; moyenne
    du semestre = moyenne de ses UE ; moyenne annuelle = moyenne des semestres. Règle de
    passage de l'école (Etablissement.regle_lmd) : compensation (UE acquise à 10 de moyenne
    sans ECUE sous sa note éliminatoire, toutes les UE d'un semestre à 10 de moyenne) ou
    « toutes les matières » (ESMATA : 10 dans chaque ECUE, sans compensation). Une UE acquise
    reste acquise (capitalisation). Grade et MGP sur 4 : échelle GRADES_LMD (MINESUP).
"""
from collections import Counter, defaultdict

from django.db.models import Max, Q
from django.utils import timezone

from .utils import moyenne_ponderee

PRE_BAC = {'PRIMAIRE', 'SECONDAIRE'}

# Bornes des appréciations du primaire : < 10 → NA, < 15 → ECA, < 18 → A, sinon A+.
SEUIL_ECA    = 10
SEUIL_A      = 15
SEUIL_A_PLUS = 18


# ── Appréciations, mentions ───────────────────────────────────────────────────
def appreciation_depuis_note(note):
    """00-09/20 → NA, 10-14/20 → ECA, 15-17/20 → A, 18-20/20 → A+ (ex : 9,75 → NA ; 17,5 → A)."""
    if note is None:
        return None
    note = float(note)
    if note < SEUIL_ECA:
        return 'NA'
    if note < SEUIL_A:
        return 'ECA'
    if note < SEUIL_A_PLUS:
        return 'A'
    return 'A+'


def mention_depuis_moyenne(moyenne):
    if moyenne is None or moyenne < 10:
        return None
    if moyenne >= 16:
        return 'Très Bien'
    if moyenne >= 14:
        return 'Bien'
    if moyenne >= 12:
        return 'Assez Bien'
    return 'Passable'


# Appréciation d'une moyenne sur le bulletin du secondaire (matière ou moyenne générale).
ECHELLE_APPRECIATION = [(18, 'Excellent'), (16, 'Très bien'), (14, 'Bien'), (12, 'Assez bien'),
                        (10, 'Passable'), (8, 'Insuffisant'), (5, 'Faible'), (0, 'Très faible')]


def appreciation_bulletin(moyenne):
    if moyenne is None:
        return None
    return next(lib for seuil, lib in ECHELLE_APPRECIATION if moyenne >= seuil)


def type_etab_classe(code_classe_id, etablissement_id=None):
    """Type d'établissement (PRIMAIRE/SECONDAIRE/SUPERIEUR) d'une évaluation ou d'une classe."""
    from .models import Classe, Etablissement
    if etablissement_id:
        type_etab = (Etablissement.objects.filter(pk=etablissement_id)
                     .values_list('type_etab', flat=True).first())
        if type_etab:
            return type_etab
    if code_classe_id:
        return (Classe.objects.filter(pk=code_classe_id)
                .values_list('etablissement__type_etab', flat=True).first())
    return None


# ── Fiches de notes ───────────────────────────────────────────────────────────
def periode_close(code_classe, code_periode):
    """Vrai si la période — ou le trimestre qui contient cette séquence — est close pour la classe."""
    from .models import ClotureNotes, Periode
    if not code_classe or not code_periode:
        return False
    ids = [code_periode]
    parent = Periode.objects.filter(pk=code_periode).values_list('periode_parent', flat=True).first()
    if parent:
        ids.append(parent)
    return ClotureNotes.objects.filter(code_classe=code_classe, code_periode__in=ids).exists()


def verifier_periode_ouverte(code_classe, code_periode):
    """Lève PermissionDenied si les notes de cette classe sur cette période sont verrouillées."""
    from rest_framework.exceptions import PermissionDenied
    if periode_close(code_classe, code_periode):
        raise PermissionDenied("Cette période est clôturée pour cette classe (conseil de classe tenu) : "
                               "les notes ne peuvent plus être modifiées. Demandez sa réouverture "
                               "au censeur ou à l'administration.")


def note_sur_20(note, bareme):
    """Convertit une note saisie sur `bareme` en note sur 20 (ex : 8/10 → 16/20)."""
    if note is None:
        return None
    bareme = float(bareme or 20)
    return round(float(note) * 20 / bareme, 2)


def importer_fiche(fiche):
    """
    Reporte les notes d'une fiche dans Evaluation :
      - note saisie sur le barème de la fiche → convertie sur 20 ;
      - absent non justifié → 0 ;
      - absent justifié → évaluation « dispensée », neutralisée dans la moyenne.
    Une ligne sans rien de saisi est ignorée. Retourne le nombre d'évaluations écrites.
    """
    from .models import Evaluation, FicheNotesDetail
    n = 0
    for d in FicheNotesDetail.objects.filter(code_fiche=fiche):
        if d.absent:
            valeurs = {'note': None, 'dispense': True, 'obs_eval': 'Absence justifiée'} if d.justifie \
                else {'note': 0, 'dispense': False, 'obs_eval': 'Absent'}
        elif d.note is not None:
            valeurs = {'note': note_sur_20(d.note, fiche.bareme), 'dispense': False,
                       'obs_eval': (d.observation or '')[:45] or None}
        elif d.appreciation:
            valeurs = {'note': None, 'appreciation': d.appreciation, 'dispense': False,
                       'obs_eval': (d.observation or '')[:45] or None}
        else:
            continue
        Evaluation.objects.update_or_create(
            mle_etudiant=d.mle_etudiant, code_matiere=fiche.code_matiere,
            code_classe=fiche.code_classe, code_periode=fiche.code_periode,
            code_type_eval=fiche.code_type_eval,
            defaults={**valeurs, 'date_eval': fiche.date_evaluation,
                      'etablissement': fiche.etablissement, 'code_annee': fiche.code_annee},
        )
        n += 1
    return n


# ── Séries et grille des coefficients ─────────────────────────────────────────
SERIES_LANGUES      = ['ALLEMAND', 'ESPAGNOL', 'LATIN', 'CHINOIS']   # 4ème / 3ème
SERIES_FRANCOPHONES = ['A', 'C', 'D', 'E', 'TI']
SERIES_ANGLOPHONES  = ['ARTS', 'SCIENCE']
# Enseignement technique industriel : spécialité du CAP au premier cycle, série du
# baccalauréat technique au second cycle.
SERIES_TECH_CAP     = ['ELEC', 'ELN', 'MACO', 'IS', 'FC', 'MEB']
SERIES_TECH_BAC     = ['F2', 'F3', 'F4', 'F5', 'IS', 'IB', 'MEB']
NIVEAUX_AVEC_SERIE  = {
    '4EME_FR': SERIES_LANGUES, '3EME_FR': SERIES_LANGUES,
    '2NDE_FR': SERIES_FRANCOPHONES, '1ERE_FR': SERIES_FRANCOPHONES, 'TLE_FR': SERIES_FRANCOPHONES,
    'LS_EN': SERIES_ANGLOPHONES, 'US_EN': SERIES_ANGLOPHONES,
    '1AN_TECH': SERIES_TECH_CAP, '2AN_TECH': SERIES_TECH_CAP, '3AN_TECH': SERIES_TECH_CAP, '4AN_TECH': SERIES_TECH_CAP,
    '2NDE_TECH': SERIES_TECH_BAC, '1ERE_TECH': SERIES_TECH_BAC, 'TLE_TECH': SERIES_TECH_BAC,
}


def series_du_niveau(code_niveau):
    """Séries proposées pour un niveau ; [''] = niveau sans série (une seule colonne)."""
    return NIVEAUX_AVEC_SERIE.get(code_niveau, [''])


def coefficients_classe(code_classe, code_annee, matieres):
    """
    Coefficients de la grille pour une classe : {matière: coef} pour les matières
    trouvées (niveau et série de la classe, année donnée). Les matières absentes de la
    grille ne figurent pas dans le résultat.
    """
    from .models import Classe, CoefficientMatiere
    classe = Classe.objects.filter(pk=code_classe).values('etablissement_id', 'niveau_scolaire_id', 'serie').first()
    if not classe or not classe['niveau_scolaire_id'] or not matieres:
        return {}
    rows = CoefficientMatiere.objects.filter(
        etablissement_id=classe['etablissement_id'], code_annee=code_annee,
        niveau_scolaire_id=classe['niveau_scolaire_id'], serie=classe['serie'] or '',
        code_matiere__in=matieres,
    ).values_list('code_matiere', 'coef')
    return dict(rows)


def poids_matieres(code_classe, code_annee, matieres, type_etab):
    """
    Retourne ({matière: poids}, {matière: note éliminatoire}, {matières sans poids défini}).
    Poids = coefficient de la grille (pré-bac) ou crédits du cours (supérieur) ; 1 quand
    il n'est pas renseigné — ces matières sont signalées pour que l'oubli se voie.
    """
    from .models import Cours
    poids  = {m: 1 for m in matieres}
    elims  = {}
    if not matieres:
        return poids, elims, set()
    if type_etab in PRE_BAC:
        coefs = coefficients_classe(code_classe, code_annee, matieres)
        poids.update(coefs)
        return poids, elims, set(matieres) - set(coefs)

    rows = (Cours.objects
            .filter(code_classe=code_classe, code_annee=code_annee, code_matiere__in=matieres)
            .values('code_matiere')
            .annotate(poids=Max('credits'), note_elim=Max('note_elim')))
    definis = set()
    for r in rows:
        if r['poids']:
            poids[r['code_matiere']] = r['poids']
            definis.add(r['code_matiere'])
        if r['note_elim'] is not None:
            elims[r['code_matiere']] = float(r['note_elim'])
    return poids, elims, set(matieres) - definis


# ── Périodes ──────────────────────────────────────────────────────────────────
def periodes_racines(code_periode=None, code_annee=None, code_classe=None, evaluations=None):
    """
    Retourne (racines, enfants) :
      - racines : périodes de premier niveau à prendre en compte ;
      - enfants : {racine: [sous-périodes]} (séquences d'un trimestre).
    Avec code_periode : cette seule période (et ses séquences ; une séquence seule est
    traitée comme une racine sans enfants). Avec code_annee : les périodes de premier
    niveau ordinaires sur lesquelles la classe a des notes (bilan annuel).
    """
    from .models import Periode
    if code_periode:
        periode = Periode.objects.get(pk=code_periode)
        enfants = {periode.pk: list(periode.sous_periodes.values_list('pk', flat=True))}
        return [periode.pk], enfants

    ids_notes = set(evaluations.values_list('code_periode', flat=True).distinct())
    periodes  = Periode.objects.filter(pk__in=ids_notes).exclude(type_periode='EXAMENS_OFFICIELS')
    racines   = sorted({p.periode_parent_id or p.pk for p in periodes})
    enfants   = defaultdict(list)
    for pid, parent in Periode.objects.filter(periode_parent__in=racines).values_list('pk', 'periode_parent'):
        enfants[parent].append(pid)
    return racines, dict(enfants)


def _moyenne_periode(evals_par_periode, racine, enfants):
    """
    Moyenne d'une matière sur une période. Si la période a des séquences, moyenne des
    séquences notées ; des notes saisies directement sur le trimestre comptent comme une
    séquence de plus.
    """
    sous = enfants.get(racine, [])
    if not sous:
        return moyenne_ponderee(evals_par_periode.get(racine, []))
    valeurs = [moyenne_ponderee(evals_par_periode.get(p, [])) for p in [*sous, racine]]
    valeurs = [v for v in valeurs if v is not None]
    return round(sum(valeurs) / len(valeurs), 2) if valeurs else None


# ── Calcul principal ──────────────────────────────────────────────────────────
def calculer_resultats(evaluations, code_classe, code_periode=None, code_annee=None):
    """
    Moyennes par matière et générale, rang (ex-aequo), effectif et moyenne de classe pour
    chaque élève d'une classe, sur une période (code_periode) ou sur l'année (code_annee).

    `evaluations` : queryset d'Evaluation déjà restreint aux droits de l'utilisateur.
    Retourne une liste triée par rang (élèves sans moyenne en dernier).
    """
    from .models import Periode
    type_etab = type_etab_classe(code_classe)
    evaluations = evaluations.filter(code_classe=code_classe)

    if code_periode:
        racines, enfants = periodes_racines(code_periode=code_periode)
        code_annee = code_annee or Periode.objects.filter(pk=code_periode).values_list('code_annee', flat=True).first()
    else:
        # L'année d'une note est souvent vide (saisies historiques) : celle de sa période
        # (ou du trimestre de sa séquence) fait foi.
        evaluations = evaluations.filter(
            Q(code_annee=code_annee)
            | Q(code_annee__isnull=True, code_periode__code_annee=code_annee)
            | Q(code_annee__isnull=True, code_periode__periode_parent__code_annee=code_annee)
        )
        racines, enfants = periodes_racines(code_annee=code_annee, evaluations=evaluations)

    ids_periodes = set(racines) | {p for sous in enfants.values() for p in sous}
    evaluations = evaluations.filter(code_periode__in=ids_periodes).select_related(
        'mle_etudiant', 'code_matiere', 'code_type_eval', 'code_type_eval__remplace',
    ).order_by('pk')

    # élève → matière → période → [évaluations]
    par_etudiant    = {}
    matieres_notees = set()
    for e in evaluations:
        etud = par_etudiant.setdefault(e.mle_etudiant_id, {
            'mle_etudiant': e.mle_etudiant_id,
            'nom_etudiant': str(e.mle_etudiant),
            'matieres':     {},
        })
        mat = etud['matieres'].setdefault(e.code_matiere_id, {
            'lib_matiere': e.code_matiere.lib_matiere,
            'periodes':    defaultdict(list),
            'evaluations': [],
            'dispense':    False,
        })
        if e.dispense:
            mat['dispense'] = True
        mat['periodes'][e.code_periode_id].append(e)
        mat['evaluations'].append(e)
        if e.note is not None:
            matieres_notees.add(e.code_matiere_id)

    poids, _, sans_poids = poids_matieres(code_classe, code_annee, matieres_notees, type_etab)
    primaire = type_etab == 'PRIMAIRE'

    resultats = []
    for data in par_etudiant.values():
        matieres, moy_par_matiere, neutralisees = [], {}, set()
        for code_mat, mat in data['matieres'].items():
            valeurs = [_moyenne_periode(mat['periodes'], r, enfants) for r in racines]
            valeurs = [v for v in valeurs if v is not None]
            moy = round(sum(valeurs) / len(valeurs), 2) if valeurs else None
            moy_par_matiere[code_mat] = moy
            # Absence justifiée sans aucune note dans la matière : la matière est retirée
            # de la moyenne de CET élève (ni 0, ni poids), au lieu de compter 0.
            if moy is None and mat['dispense']:
                neutralisees.add(code_mat)
            if primaire and moy is not None:
                appreciation = appreciation_depuis_note(moy)
            else:
                # Appréciation saisie seule, sans note (saisies historiques du primaire).
                saisies = [e.appreciation for e in mat['evaluations'] if e.appreciation]
                appreciation = saisies[-1] if saisies else None
            matieres.append({
                'code_matiere': code_mat,
                'lib_matiere':  mat['lib_matiere'],
                'moyenne':      moy,
                'poids':        poids.get(code_mat, 1) if code_mat in matieres_notees else None,
                # Coefficient (ou crédits) absent : la matière compte pour 1 par défaut.
                'poids_defaut': code_mat in sans_poids,
                'nb_evals':     len(mat['evaluations']),
                'appreciation': appreciation,
                'dispense':     code_mat in neutralisees,
            })

        comptees     = matieres_notees - neutralisees
        total_poids  = sum(poids[m] for m in comptees)
        total_points = sum((moy_par_matiere.get(m) or 0) * poids[m] for m in comptees)
        moyenne_gen  = round(total_points / total_poids, 2) if total_poids else None
        matieres.sort(key=lambda m: m['lib_matiere'])
        resultats.append({
            'mle_etudiant':          data['mle_etudiant'],
            'nom_etudiant':          data['nom_etudiant'],
            'matieres':              matieres,
            'moyenne_generale':      moyenne_gen,
            'total_points':          round(total_points, 2),
            'total_poids':           total_poids,
            'mention':               mention_depuis_moyenne(moyenne_gen),
            'appreciation_generale': appreciation_depuis_note(moyenne_gen) if primaire else None,
        })

    classer(resultats)
    return resultats


def classer(resultats):
    """
    Rang « olympique » : deux élèves à égalité ont le même rang et le suivant saute
    (1, 2, 2, 4). Ajoute aussi l'effectif et la moyenne de classe à chaque ligne.
    """
    notes   = [r for r in resultats if r['moyenne_generale'] is not None]
    egalites = Counter(r['moyenne_generale'] for r in notes)
    notes.sort(key=lambda r: (-r['moyenne_generale'], r['nom_etudiant']))
    rang_prec, moy_prec = None, None
    for i, r in enumerate(notes):
        rang = rang_prec if r['moyenne_generale'] == moy_prec else i + 1
        r['rang'], r['ex_aequo'] = rang, egalites[r['moyenne_generale']] > 1
        rang_prec, moy_prec = rang, r['moyenne_generale']

    sans_moyenne = sorted((r for r in resultats if r['moyenne_generale'] is None),
                          key=lambda r: r['nom_etudiant'])
    for r in sans_moyenne:
        r['rang'], r['ex_aequo'] = None, False

    moy_classe = (round(sum(r['moyenne_generale'] for r in notes) / len(notes), 2)
                  if notes else None)
    # Profil de la classe (bulletin) : plus forte et plus faible moyenne, part des élèves
    # ayant au moins 10.
    moyennes = [r['moyenne_generale'] for r in notes]
    profil = {
        'moyenne_max':   max(moyennes) if moyennes else None,
        'moyenne_min':   min(moyennes) if moyennes else None,
        'taux_reussite': round(100 * sum(m >= 10 for m in moyennes) / len(moyennes), 1) if moyennes else None,
    }
    resultats[:] = notes + sans_moyenne
    for r in resultats:
        r['effectif']       = len(notes)
        r['moyenne_classe'] = moy_classe
        r['appreciation_travail'] = appreciation_bulletin(r['moyenne_generale'])
        r.update(profil)
    classer_matieres(resultats)
    return resultats


def classer_matieres(resultats):
    """
    Pour chaque matière : rang de l'élève dans la classe (même règle « olympique » que le
    rang général), effectif noté et moyenne de la classe dans la matière.
    """
    par_matiere = {}
    for r in resultats:
        for m in r.get('matieres', []):
            par_matiere.setdefault(m['code_matiere'], []).append(m)
    for lignes in par_matiere.values():
        notees = sorted((m for m in lignes if m.get('moyenne') is not None), key=lambda m: -m['moyenne'])
        moy = round(sum(m['moyenne'] for m in notees) / len(notees), 2) if notees else None
        rang_prec, moy_prec = None, None
        for i, m in enumerate(notees):
            rang = rang_prec if m['moyenne'] == moy_prec else i + 1
            m['rang'], rang_prec, moy_prec = rang, rang, m['moyenne']
        for m in lignes:
            m.setdefault('rang', None)
            m['effectif_matiere'] = len(notees)
            m['moyenne_classe_matiere'] = moy
            m['appreciation_bulletin'] = appreciation_bulletin(m.get('moyenne'))


# ── Délibération ──────────────────────────────────────────────────────────────
def deliberer(evaluations, code_classe, code_annee, session='NORMALE', seuil=10):
    """
    Crée ou met à jour la décision de fin d'année de chaque élève noté de la classe.

    - Primaire / secondaire : ADMIS si moyenne annuelle ≥ seuil, sinon REDOUBLE.
    - Supérieur (LMD) : crédits validés par unité d'enseignement (voir releve_lmd). ADMIS
      si tous les crédits de l'année sont validés, sinon AJOURNE (session normale) ou
      REDOUBLE (rattrapage) ; la mention est le grade de la moyenne annuelle.

    Les champs saisis par le jury (président, observations existantes) sont conservés.
    Retourne {'crees', 'mis_a_jour', 'sans_notes', 'type_etab'}.
    """
    from .models import Classe, Decision
    classe    = Classe.objects.get(pk=code_classe)
    type_etab = type_etab_classe(code_classe)
    if type_etab == 'SUPERIEUR':
        return _deliberer_lmd(evaluations, classe, code_annee, session)
    resultats = calculer_resultats(evaluations, code_classe, code_annee=code_annee)
    matieres  = {m['code_matiere'] for r in resultats for m in r['matieres']}
    _, elims, _ = poids_matieres(code_classe, code_annee, matieres, type_etab)

    crees = mis_a_jour = sans_notes = 0
    for r in resultats:
        moy = r['moyenne_generale']
        if moy is None:
            sans_notes += 1
            continue
        total_credits = credits_valides = 0
        observations  = None
        if type_etab == 'SUPERIEUR':
            notees = [m for m in r['matieres'] if m['poids'] is not None]
            total_credits = sum(m['poids'] for m in notees)
            compensation = moy >= seuil and all(
                m['moyenne'] is not None and m['moyenne'] >= elims.get(m['code_matiere'], 0)
                for m in notees
            )
            credits_valides = total_credits if compensation else sum(
                m['poids'] for m in notees if (m['moyenne'] or 0) >= 10)
            if credits_valides == total_credits:
                resultat = 'ADMIS'
                if any((m['moyenne'] or 0) < 10 for m in notees):
                    observations = 'Admis par compensation.'
            else:
                resultat = 'AJOURNE' if session == 'NORMALE' else 'REDOUBLE'
        else:
            resultat = 'ADMIS' if moy >= seuil else 'REDOUBLE'
            if r['appreciation_generale']:
                observations = f"Appréciation générale : {r['appreciation_generale']}."

        champs = {
            'code_classe':       classe,
            'moyenne_annuelle':  moy,
            'total_credits':     total_credits,
            'credits_valides':   credits_valides,
            'resultat':          resultat,
            'mention':           r['mention'],
            'rang':              r['rang'],
            'effectif':          r['effectif'],
            'date_deliberation': timezone.now(),
            'etablissement_id':  classe.etablissement_id,
        }
        _, cree = Decision.objects.update_or_create(
            mle_etudiant_id=r['mle_etudiant'], code_annee_id=code_annee, session=session,
            defaults=champs, create_defaults={**champs, 'observations': observations},
        )
        if cree:
            crees += 1
        else:
            mis_a_jour += 1

    return {'crees': crees, 'mis_a_jour': mis_a_jour, 'sans_notes': sans_notes, 'type_etab': type_etab}


# ── Supérieur : relevé de notes LMD ───────────────────────────────────────────
# (moyenne minimale, grade, points sur 4) — échelle du MINESUP (attestations de réussite) :
# A+ = 4,0 ; A = [3,7 ; 4,0[ ; B+ = [3,3 ; 3,7[ … D = [1,3 ; 1,7[. Les bornes sur 20 sont celles
# des relevés d'ESMATA (12,70 → B- ; 11,07 → C+ ; 17,55 → A ; 18,00 → A+). Sous 9 (C-, D, F) :
# bornes usuelles, absentes des documents.
GRADES_LMD = [(18, 'A+', 4.0), (16, 'A', 3.7), (14, 'B+', 3.3), (13, 'B', 3.0), (12, 'B-', 2.7),
              (11, 'C+', 2.3), (10, 'C', 2.0), (9, 'C-', 1.7), (8, 'D', 1.3), (0, 'F', 0.0)]
SEUIL_UE = 10


def grade_lmd(moyenne):
    """(grade, points sur 4) d'une moyenne sur 20 ; (None, None) sans moyenne."""
    if moyenne is None:
        return None, None
    for seuil, grade, points in GRADES_LMD:
        if moyenne >= seuil:
            return grade, points
    return 'F', 0.0


def _moyenne_simple(valeurs):
    """Moyenne arrondie au centième supérieur à partir de 5, comme le relevé (11,885 → 11,89)."""
    from decimal import Decimal, ROUND_HALF_UP
    valeurs = [v for v in valeurs if v is not None]
    if not valeurs:
        return None
    return float(Decimal(str(sum(valeurs) / len(valeurs))).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP))


def periodes_semestres(code_annee):
    """{'S1': période, 'S2': période} : les deux semestres du supérieur de l'année, par date."""
    from .models import Periode
    semestres = list(Periode.objects.filter(code_annee=code_annee, type_etab='SUPERIEUR', periode_parent__isnull=True)
                     .exclude(type_periode='EXAMENS_OFFICIELS').order_by('date_debut')[:2])
    return dict(zip(('S1', 'S2'), semestres))


def rang_niveau(classe):
    """Année d'études de la classe (Niveau 2 → 2), pour numéroter les semestres du cycle."""
    import re
    if classe.code_niveau_id:
        chiffres = re.search(r'\d+', classe.code_niveau.lib_niveau or '')
        if chiffres:
            return int(chiffres.group())
    return classe.niveau_scolaire.ordre if classe.niveau_scolaire_id else 1


def _donnees_annee(evaluations, classe, code_annee):
    """Structure des UE de l'année (semestre → UE → ECUE), moyennes par semestre, étudiants."""
    from .models import Cours, Inscription
    periodes = periodes_semestres(code_annee)
    cours = (Cours.objects.filter(code_classe=classe, code_annee=code_annee)
             .select_related('code_matiere', 'ue').order_by('semestre', 'ue__ordre', 'ue__code_ue', 'code_matiere'))
    structure = {}
    for c in cours:
        # Un cours sans UE forme à lui seul son unité.
        ue = structure.setdefault(c.semestre, {}).setdefault(c.ue_id or f'cours-{c.pk}', {
            'ue_id': c.ue_id, 'code_ue': c.ue.code_ue if c.ue_id else c.code_matiere_id,
            'lib_ue': c.ue.lib_ue if c.ue_id else c.code_matiere.lib_matiere, 'ecues': []})
        ue['ecues'].append(c)
    moyennes = {}
    for sem, periode in periodes.items():
        resultats = calculer_resultats(evaluations, classe.code_classe, code_periode=periode.pk)
        moyennes[sem] = {
            'notees': {m['code_matiere'] for r in resultats for m in r['matieres'] if m['moyenne'] is not None},
            'eleves': {r['mle_etudiant']: {m['code_matiere']: m for m in r['matieres']} for r in resultats},
        }
    eleves = set(Inscription.objects.filter(code_classe=classe, code_annee=code_annee)
                 .values_list('mle_etudiant', flat=True))
    for sem in moyennes.values():
        eleves |= set(sem['eleves'])
    return structure, moyennes, periodes, eleves


def _releves(classe, code_annee, structure, moyennes, periodes, eleves, acquises_avant):
    fin_annee = str(code_annee).split('-')[-1]
    rang = rang_niveau(classe)
    # Règle de l'école (Etablissement.regle_lmd) : « toutes les matières » = 10 dans chaque
    # ECUE, sans compensation ; sinon compensation dans l'UE et dans le semestre.
    toutes = bool(classe.etablissement_id) and classe.etablissement.regle_lmd == 'TOUTES_MATIERES'
    resultats = []
    for mle in sorted(eleves):
        semestres = []
        for sem in ('S1', 'S2'):
            if sem not in structure:
                continue
            notes = moyennes.get(sem, {'notees': set(), 'eleves': {}})
            siennes = notes['eleves'].get(mle, {})
            ues = []
            for ue in structure[sem].values():
                ecues, sous_elim = [], False
                for c in ue['ecues']:
                    m = siennes.get(c.code_matiere_id)
                    if m is not None and m['dispense']:
                        moy = None              # absence justifiée : neutralisée
                    elif m is not None and m['moyenne'] is not None:
                        moy = m['moyenne']
                    else:                       # notée dans la classe, non composée : 0
                        moy = 0.0 if c.code_matiere_id in notes['notees'] else None
                    elim = moy is not None and c.note_elim is not None and moy < float(c.note_elim)
                    sous_elim = sous_elim or elim
                    ecues.append({'code_matiere': c.code_matiere_id, 'lib_matiere': c.code_matiere.lib_matiere,
                                  'moyenne': moy, 'credits': c.credits, 'grade': grade_lmd(moy)[0],
                                  'annee': fin_annee if moy is not None else '',
                                  'valide': moy is not None and moy >= SEUIL_UE and not elim})
                moy_ue = _moyenne_simple(e['moyenne'] for e in ecues)
                acquise = (all(e['valide'] for e in ecues) if toutes
                           else moy_ue is not None and moy_ue >= SEUIL_UE and not sous_elim)
                ligne = {'ue_id': ue['ue_id'], 'code_ue': ue['code_ue'], 'lib_ue': ue['lib_ue'], 'ecues': ecues,
                         'moyenne': moy_ue, 'credits': sum(e['credits'] or 0 for e in ecues),
                         'grade': grade_lmd(moy_ue)[0], 'annee': fin_annee if moy_ue is not None else '',
                         'acquise': bool(ecues) and acquise, 'sous_elim': sous_elim, 'capitalisee': False}
                # Capitalisation : UE acquise l'an dernier dans la classe, non acquise cette année.
                avant = acquises_avant.get((mle, ue['ue_id']))
                if avant and not ligne['acquise']:
                    ligne.update({k: avant[k] for k in ('moyenne', 'grade', 'annee', 'ecues')},
                                 acquise=True, sous_elim=False, capitalisee=True)
                ues.append(ligne)
            moy_sem = _moyenne_simple(u['moyenne'] for u in ues)
            # Compensation : moyenne du semestre ≥ 10 et aucune ECUE sous sa note éliminatoire.
            compense = (not toutes and moy_sem is not None and moy_sem >= SEUIL_UE
                        and not any(u['sous_elim'] for u in ues))
            if compense:
                for u in ues:
                    u['acquise'] = u['acquise'] or u['moyenne'] is not None
            # Crédits validés : ceux des UE acquises ; avec la règle « toutes les matières »,
            # aussi ceux des ECUE à 10 d'une UE incomplète.
            for u in ues:
                if u['acquise']:
                    for e in u['ecues']:
                        e['valide'] = True
                u['credits_valides'] = (u['credits'] if u['acquise'] else
                                        sum(e['credits'] or 0 for e in u['ecues'] if e['valide']) if toutes else 0)
            grade, mgp = grade_lmd(moy_sem)
            semestres.append({
                'semestre': sem, 'numero': 2 * (rang - 1) + (1 if sem == 'S1' else 2),
                'code_periode': periodes[sem].pk if sem in periodes else None, 'ues': ues,
                'moyenne': moy_sem, 'grade': grade, 'mgp': mgp, 'compense': compense,
                'credits_total': sum(u['credits'] for u in ues),
                'credits_valides': sum(u['credits_valides'] for u in ues),
            })
        moy = _moyenne_simple(s['moyenne'] for s in semestres)
        grade, mgp = grade_lmd(moy)
        total = sum(s['credits_total'] for s in semestres)
        valides = sum(s['credits_valides'] for s in semestres)
        resultats.append({
            'mle_etudiant': mle, 'semestres': semestres, 'moyenne': moy, 'grade': grade, 'mgp': mgp,
            'credits_total': total, 'credits_valides': valides,
            'resultat': None if moy is None else 'ADMIS' if total and valides >= total else 'AJOURNE',
        })
    return resultats


def releve_lmd(evaluations, code_classe, code_annee):
    """
    Relevé de notes LMD de chaque étudiant de la classe pour l'année : par semestre, les UE
    et leurs ECUE (moyenne, crédits, grade, année), les crédits validés, la moyenne
    semestrielle, son grade et sa MGP ; puis le bilan annuel, le rang et le résultat
    (ADMIS si tous les crédits de l'année sont validés, sinon AJOURNE).
    """
    from .models import Annee, Classe, Etudiant
    classe = Classe.objects.select_related('code_niveau', 'niveau_scolaire', 'etablissement').get(pk=code_classe)
    # Capitalisation : UE acquises l'année précédente dans la même classe (redoublants).
    precedente = (Annee.objects.filter(code_annee__lt=code_annee).order_by('-code_annee')
                  .values_list('code_annee', flat=True).first())
    acquises_avant = {}
    if precedente:
        for r in _releves(classe, precedente, *_donnees_annee(evaluations, classe, precedente), {}):
            for sem in r['semestres']:
                for ue in sem['ues']:
                    if ue['ue_id'] and ue['acquise']:
                        acquises_avant[(r['mle_etudiant'], ue['ue_id'])] = ue
    donnees = _donnees_annee(evaluations, classe, code_annee)
    resultats = _releves(classe, code_annee, *donnees, acquises_avant)
    noms = {e.pk: str(e) for e in Etudiant.objects.filter(pk__in=donnees[3])}
    for r in resultats:
        r['nom_etudiant'] = noms.get(r['mle_etudiant'], r['mle_etudiant'])
        r['moyenne_generale'], r['matieres'] = r['moyenne'], []
    classer(resultats)   # rang ex-aequo, effectif, moyenne de la classe
    for r in resultats:
        for cle in ('matieres', 'moyenne_generale', 'appreciation_travail', 'moyenne_max', 'moyenne_min', 'taux_reussite'):
            r.pop(cle, None)
    return resultats


def sans_rattrapage(evaluations):
    """Évaluations de la session normale : sans celles d'un type qui en remplace un autre (rattrapage)."""
    return evaluations.filter(Q(code_type_eval__isnull=True) | Q(code_type_eval__remplace__isnull=True))


def _deliberer_lmd(evaluations, classe, code_annee, session):
    """Délibération du supérieur à partir du relevé LMD (crédits validés par UE)."""
    from .models import Decision
    if session == 'NORMALE':
        # La session normale se juge sans les notes qui en remplacent d'autres (rattrapage),
        # même si elle est relancée après le rattrapage.
        evaluations = sans_rattrapage(evaluations)
    crees = mis_a_jour = sans_notes = 0
    for r in releve_lmd(evaluations, classe.code_classe, code_annee):
        if r['moyenne'] is None:
            sans_notes += 1
            continue
        resultat = r['resultat'] if r['resultat'] == 'ADMIS' or session == 'NORMALE' else 'REDOUBLE'
        compensee = any(u['acquise'] and (u['moyenne'] or 0) < SEUIL_UE for s in r['semestres'] for u in s['ues'])
        champs = {
            'code_classe': classe, 'moyenne_annuelle': r['moyenne'], 'total_credits': r['credits_total'],
            'credits_valides': r['credits_valides'], 'resultat': resultat, 'mention': r['grade'],
            'rang': r['rang'], 'effectif': r['effectif'], 'date_deliberation': timezone.now(),
            'etablissement_id': classe.etablissement_id,
        }
        observations = 'Admis par compensation.' if resultat == 'ADMIS' and compensee else None
        _, cree = Decision.objects.update_or_create(
            mle_etudiant_id=r['mle_etudiant'], code_annee_id=code_annee, session=session,
            defaults=champs, create_defaults={**champs, 'observations': observations},
        )
        if cree:
            crees += 1
        else:
            mis_a_jour += 1
    return {'crees': crees, 'mis_a_jour': mis_a_jour, 'sans_notes': sans_notes, 'type_etab': 'SUPERIEUR'}


# ── Séquences ─────────────────────────────────────────────────────────────────
PREFIXE_SEQUENCE = 'Séquence'


def est_sequence(lib_periode):
    """Une sous-période nommée « Séquence N » (les autres sous-périodes du primaire sont des mois)."""
    return str(lib_periode or '').startswith(PREFIXE_SEQUENCE)


def generer_sequences(code_annee, type_etab='SECONDAIRE'):
    """
    Crée les 6 séquences (2 par trimestre) du secondaire, ou du primaire pour le bulletin
    par compétences, pour une année, en partageant les dates de chaque trimestre en deux
    moitiés. Les trimestres qui ont déjà des séquences sont laissés tels quels (au primaire,
    leurs mois n'empêchent pas la création). Retourne le nombre de séquences créées.
    """
    from .models import Periode
    trimestres = (Periode.objects
                  .filter(code_annee=code_annee, type_etab=type_etab,
                          periode_parent__isnull=True, type_periode='ORDINAIRE')
                  .order_by('date_debut', 'lib_periode'))
    creees = 0
    for i, trimestre in enumerate(trimestres):
        sous = trimestre.sous_periodes.all()
        if type_etab == 'PRIMAIRE':
            sous = sous.filter(lib_periode__startswith=PREFIXE_SEQUENCE)
        if sous.exists():
            continue
        milieu = None
        if trimestre.date_debut and trimestre.date_fin:
            milieu = trimestre.date_debut + (trimestre.date_fin - trimestre.date_debut) / 2
        bornes = [(trimestre.date_debut, milieu), (milieu, trimestre.date_fin)]
        for j, (debut, fin) in enumerate(bornes):
            Periode.objects.create(
                lib_periode=f'{PREFIXE_SEQUENCE} {2 * i + j + 1}',
                date_debut=debut, date_fin=fin,
                type_etab=type_etab, type_periode='ORDINAIRE',
                code_annee_id=code_annee, periode_parent=trimestre,
            )
            creees += 1
    return creees


MOIS = ['Janvier', 'Février', 'Mars', 'Avril', 'Mai', 'Juin',
        'Juillet', 'Août', 'Septembre', 'Octobre', 'Novembre', 'Décembre']


def generer_mois(code_annee):
    """
    Primaire : crée les mois de chaque trimestre (sous-périodes, comme les séquences du
    secondaire), d'octobre à juin : le carnet de notes du primaire est mensuel et la moyenne
    d'un trimestre est celle de ses mois. Les jours de septembre de la rentrée sont rattachés
    à octobre. Les trimestres qui ont déjà des mois sont laissés tels quels (leurs séquences
    n'empêchent pas la création). Retourne le nombre de mois créés.
    """
    import datetime
    from .models import Periode
    trimestres = Periode.objects.filter(code_annee=code_annee, type_etab='PRIMAIRE', periode_parent__isnull=True,
                                        type_periode='ORDINAIRE').order_by('date_debut')
    creees = 0
    for trimestre in trimestres:
        if (trimestre.sous_periodes.exclude(lib_periode__startswith=PREFIXE_SEQUENCE).exists()
                or not (trimestre.date_debut and trimestre.date_fin)):
            continue
        tranches, debut = [], trimestre.date_debut
        while debut <= trimestre.date_fin:
            suivant = (debut.replace(day=1) + datetime.timedelta(days=32)).replace(day=1)
            fin = min(suivant - datetime.timedelta(seconds=1), trimestre.date_fin)
            if tranches and tranches[-1][2] == 9:     # septembre (rentrée) → octobre
                tranches[-1] = (tranches[-1][0], fin, debut.month)
            else:
                tranches.append((debut, fin, debut.month))
            debut = suivant
        for debut, fin, mois in tranches:
            Periode.objects.create(lib_periode=MOIS[mois - 1], date_debut=debut, date_fin=fin, type_etab='PRIMAIRE',
                                   type_periode='ORDINAIRE', code_annee_id=code_annee, periode_parent=trimestre)
            creees += 1
    return creees
