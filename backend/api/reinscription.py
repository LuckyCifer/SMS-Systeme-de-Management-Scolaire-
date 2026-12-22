"""
api/reinscription.py — Réinscription des élèves d'une année scolaire sur la suivante.

Assistant de la page Inscriptions, en deux temps :
- proposer() : pour chaque classe de l'année source, propose à chaque élève une classe
  d'arrivée d'après sa décision de fin d'année (admis → niveau suivant, redoublant ou
  ajourné → même classe ; exclu ou fin de cycle → rien). Sans décision, la classe
  suivante est suggérée mais l'élève n'est pas coché : le personnel décide ;
- reinscrire() : crée en une transaction les inscriptions validées par le personnel et
  facture les frais de réinscription.

Tarif : un Frais de type REINSCRIPTION par école × année × niveau. Il peut changer d'une
année à l'autre : l'assistant propose celui de l'année précédente, à défaut le montant
d'inscription de la pension du niveau ; chaque inscription et sa facture gardent le
montant appliqué à leur création.
"""
import re

from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from .models import Annee, Classe, Decision, Facture, FactureDetail, Frais, Inscription

TYPE_FRAIS = 'REINSCRIPTION'

# Résultat de fin d'année → motif de la proposition (traduit par l'interface).
REDOUBLEMENT = {'REDOUBLE', 'AJOURNE'}


class ErreurReinscription(Exception):
    pass


# ── Niveaux et progression ────────────────────────────────────────────────────
def _interne_d_abord(classe):
    # Au supérieur, le parcours suit les niveaux internes de l'école (Niveau 1 → 2 → 3 :
    # BTS puis Licence…) ; avant le bac, le référentiel national (6ème → 5ème…).
    return (classe.etablissement and classe.etablissement.type_etab == 'SUPERIEUR') or not classe.niveau_scolaire_id


def cle_niveau(classe):
    """Clé du niveau de la classe, qui porte le tarif : « NS:<code> » ou « NI:<id> »."""
    if classe.code_niveau_id and _interne_d_abord(classe):
        return f'NI:{classe.code_niveau_id}'
    if classe.niveau_scolaire_id:
        return f'NS:{classe.niveau_scolaire_id}'
    return None


def lib_niveau(classe):
    if classe.code_niveau_id and _interne_d_abord(classe):
        return classe.code_niveau.lib_niveau
    return classe.niveau_scolaire.lib_niveau if classe.niveau_scolaire_id else ''


def progression(classe):
    """(filière, rang) : la classe suivante est dans la même filière, au rang immédiatement supérieur."""
    if classe.code_niveau_id and _interne_d_abord(classe):
        ni = classe.code_niveau
        chiffres = re.search(r'\d+', ni.lib_niveau or '')
        rang = int(chiffres.group()) if chiffres else ni.pk
        cycle = '' if ni.type_etab == 'SUPERIEUR' else (ni.code_cycle_id or '')
        return ('INTERNE', cycle), rang
    if classe.niveau_scolaire_id:
        ns = classe.niveau_scolaire
        return (ns.type_etab, ns.systeme, ns.code_niveau.endswith('_TECH')), ns.ordre
    return None


def _suffixe(classe):
    # Groupe de la classe (« 6ème A » → A, « 2nde C1 » → C1), conservé d'une année à l'autre.
    mots = (classe.lib_classe or '').split()
    return mots[-1].upper() if len(mots) > 1 and len(mots[-1]) <= 3 else ''


def classe_suivante(classe, classes):
    """Classe du niveau suivant la plus proche (même sous-système, série, filière, groupe) ;
    au supérieur, toujours dans le même département."""
    prog = progression(classe)
    if not prog:
        return None
    famille, rang = prog
    suivantes = [(p[1], c) for p, c in ((progression(c), c) for c in classes)
                 if p and p[0] == famille and p[1] > rang
                 # Sous-système : seuls deux sous-systèmes renseignés et différents s'excluent
                 # (une classe sans sous-système suit celui de l'école).
                 and not (classe.systeme and c.systeme and c.systeme != classe.systeme)]
    # Supérieur : on continue dans son département (filière). Sans niveau suivant dans le
    # département, c'est une fin de cycle, et non un passage dans une autre filière.
    if classe.code_dep_id and classe.etablissement.type_etab == 'SUPERIEUR':
        suivantes = [(r, c) for r, c in suivantes if c.code_dep_id == classe.code_dep_id]
    if not suivantes:
        return None
    rang_suivant = min(r for r, _ in suivantes)
    niveau_suivant = [c for r, c in suivantes if r == rang_suivant]

    def score(c):
        return ((c.systeme or '') == (classe.systeme or '')) * 16 \
            + bool(classe.serie and c.serie == classe.serie) * 8 \
            + bool(classe.code_sp_id and c.code_sp_id == classe.code_sp_id) * 4 \
            + bool(classe.code_dep_id and c.code_dep_id == classe.code_dep_id) * 2 \
            + bool(_suffixe(classe) and _suffixe(c) == _suffixe(classe))
    return sorted(niveau_suivant, key=lambda c: (-score(c), c.code_classe))[0]


# ── Années et tarifs ──────────────────────────────────────────────────────────
def annees(code_source, code_cible):
    source = Annee.objects.filter(code_annee=code_source).first()
    cible = Annee.objects.filter(code_annee=code_cible).first()
    if not source or not cible:
        raise ErreurReinscription("Année scolaire introuvable.")
    if cible.code_annee <= source.code_annee:
        raise ErreurReinscription("L'année de réinscription doit suivre l'année d'origine.")
    if cible.statut == 'CLOTUREE':
        raise ErreurReinscription(f"L'année {cible.code_annee} est clôturée.")
    return source, cible


def _filtre_niveau(cle):
    genre, valeur = cle.split(':', 1)
    return {'niveau_scolaire_id': valeur} if genre == 'NS' else {'code_niveau_id': int(valeur)}


def tarifs_enregistres(etab_id, annee):
    """{clé de niveau: montant} des tarifs de réinscription de l'école pour cette année."""
    tarifs = {}
    for f in Frais.objects.filter(etablissement_id=etab_id, code_annee=annee, type_frais=TYPE_FRAIS):
        cle = f'NS:{f.niveau_scolaire_id}' if f.niveau_scolaire_id else f'NI:{f.code_niveau_id}' if f.code_niveau_id else None
        if cle:
            tarifs[cle] = int(f.mt_frais or 0)
    return tarifs


def enregistrer_tarifs(etab, annee, tarifs, libelles):
    """Crée ou met à jour le tarif de chaque niveau pour l'année (montant modifiable chaque année)."""
    for cle, montant in tarifs.items():
        frais = Frais.objects.filter(etablissement=etab, code_annee=annee, type_frais=TYPE_FRAIS,
                                     **_filtre_niveau(cle)).first()
        if frais:
            if int(frais.mt_frais or 0) != montant:
                frais.mt_frais = montant
                frais.save(update_fields=['mt_frais'])
            continue
        code = (Frais.objects.aggregate(m=Max('code_frais'))['m'] or 0) + 1
        Frais.objects.create(
            code_frais=code, lib_frais=f'Réinscription {libelles.get(cle, "")}'.strip()[:30],
            type_frais=TYPE_FRAIS, mt_frais=montant, code_annee=annee,
            type_etab=etab.type_etab, etablissement=etab, **_filtre_niveau(cle),
        )


# ── Proposition ───────────────────────────────────────────────────────────────
def _classes_ecole(etab_id):
    return list(Classe.objects.filter(etablissement_id=etab_id)
                .select_related('niveau_scolaire', 'code_niveau__code_pension', 'etablissement')
                .order_by('code_classe'))


def _decisions(etab_id, annee):
    """Décision retenue par élève : celle du rattrapage si elle existe."""
    retenues = {}
    for d in Decision.objects.filter(etablissement_id=etab_id, code_annee=annee).order_by('session'):
        if d.mle_etudiant_id not in retenues or d.session == 'RATTRAPAGE':
            retenues[d.mle_etudiant_id] = d
    return retenues


def proposer(etab_id, source, cible):
    classes = _classes_ecole(etab_id)
    par_code = {c.code_classe: c for c in classes}
    decisions = _decisions(etab_id, source)
    deja = {i.mle_etudiant_id: i.code_classe_id for i in
            Inscription.objects.filter(etablissement_id=etab_id, code_annee=cible)}
    effectifs = {}
    for code in deja.values():
        effectifs[code] = effectifs.get(code, 0) + 1

    groupes = {}
    inscriptions = (Inscription.objects.filter(etablissement_id=etab_id, code_annee=source)
                    .select_related('mle_etudiant').order_by('mle_etudiant__nom', 'mle_etudiant__prenom'))
    for insc in inscriptions:
        classe = par_code.get(insc.code_classe_id)
        if not classe:
            continue
        e = insc.mle_etudiant
        d = decisions.get(e.pk)
        resultat = d.resultat if d else None
        proposition, motif = None, 'SANS_DECISION'
        if e.pk in deja:
            proposition, motif = deja[e.pk], 'DEJA_INSCRIT'
        elif resultat == 'ADMIS':
            suivante = classe_suivante(classe, classes)
            proposition, motif = (suivante.code_classe, 'ADMIS') if suivante else (None, 'FIN_CYCLE')
        elif resultat in REDOUBLEMENT:
            proposition, motif = classe.code_classe, 'REDOUBLE'
        elif resultat == 'EXCLU':
            motif = 'EXCLU'
        else:
            # Sans décision (ex. primaire sans délibération) : classe suivante suggérée, non cochée.
            suivante = classe_suivante(classe, classes)
            proposition = suivante.code_classe if suivante else None
        groupe = groupes.setdefault(classe.code_classe, {
            'code_classe': classe.code_classe, 'lib_classe': classe.lib_classe, 'eleves': []})
        groupe['eleves'].append({
            'mle_etudiant': e.pk, 'nom': e.nom, 'prenom': e.prenom or '',
            'resultat': resultat, 'moyenne': d.moyenne_annuelle if d else None,
            'proposition': proposition, 'motif': motif,
            'coche': motif in ('ADMIS', 'REDOUBLE'),
        })

    def ordre(c):
        p = progression(c)
        return (str(p[0]), p[1], c.code_classe) if p else ('~', 0, c.code_classe)

    classes_triees = sorted(classes, key=ordre)
    enregistres = tarifs_enregistres(etab_id, cible)
    precedents = tarifs_enregistres(etab_id, source)
    tarifs, vus = [], set()
    for c in classes_triees:
        cle = cle_niveau(c)
        if cle and cle not in vus:
            vus.add(cle)
            pension = c.code_niveau.code_pension if c.code_niveau_id and c.code_niveau.code_pension_id else None
            defaut = int(pension.mt_inscription or 0) if pension else 0
            tarifs.append({'niveau': cle, 'lib_niveau': lib_niveau(c),
                           'montant': enregistres.get(cle, precedents.get(cle, defaut)),
                           'enregistre': cle in enregistres})
    rang = {c.code_classe: i for i, c in enumerate(classes_triees)}
    return {
        'annee_source': source.code_annee, 'annee_cible': cible.code_annee,
        'classes': [{'code_classe': c.code_classe, 'lib_classe': c.lib_classe, 'niveau': cle_niveau(c),
                     'eff_max': c.eff_max, 'effectif': effectifs.get(c.code_classe, 0)} for c in classes_triees],
        'tarifs': tarifs,
        'groupes': sorted(groupes.values(), key=lambda g: rang.get(g['code_classe'], 0)),
    }


# ── Validation ────────────────────────────────────────────────────────────────
def cycle_de(ancienne, classe):
    """
    Supérieur : cycle de la nouvelle inscription. Celui de l'année précédente s'il accueille
    la classe (un étudiant entré directement en Licence y reste), sinon celui de la classe
    (le titulaire d'un BTS qui entre en Licence change de cycle).
    """
    from .cycles import cycle_accepte_classe
    if ancienne.code_cycle_id and cycle_accepte_classe(ancienne.code_cycle, classe):
        return ancienne.code_cycle
    return classe.code_niveau.code_cycle if classe.code_niveau_id else None

def _prefixe_facture(etab, annee):
    # REI-<école>-2728 pour 2027-2028
    return f"REI-{etab.code_etab}-{''.join(p[-2:] for p in annee.code_annee.split('-'))}-"


@transaction.atomic
def reinscrire(etab, source, cible, lignes, tarifs):
    """
    lignes : [{mle_etudiant, code_classe}] validées par le personnel ;
    tarifs : {clé de niveau: montant} de l'année cible, enregistrés pour les prochaines fois.
    Un élève déjà inscrit sur l'année cible est ignoré (l'assistant peut être relancé).
    """
    classes = {c.code_classe: c for c in _classes_ecole(etab.code_etab)}
    libelles = {cle_niveau(c): lib_niveau(c) for c in classes.values() if cle_niveau(c)}
    propres = {}
    for cle, montant in (tarifs or {}).items():
        if cle not in libelles:
            raise ErreurReinscription(f"Niveau inconnu dans les tarifs : {cle}.")
        try:
            montant = int(montant)
        except (TypeError, ValueError):
            raise ErreurReinscription(f"Montant invalide pour {libelles[cle]}.")
        if montant < 0:
            raise ErreurReinscription(f"Montant négatif pour {libelles[cle]}.")
        propres[cle] = montant
    enregistrer_tarifs(etab, cible, propres, libelles)
    tarif = tarifs_enregistres(etab.code_etab, cible)

    anciens = {i.mle_etudiant_id: i for i in Inscription.objects.filter(etablissement=etab, code_annee=source)
               .select_related('mle_etudiant', 'code_cycle')}
    deja = set(Inscription.objects.filter(code_annee=cible).values_list('mle_etudiant_id', flat=True))
    vus, a_creer = set(), []
    for ligne in lignes or []:
        mle, code_classe = ligne.get('mle_etudiant'), ligne.get('code_classe')
        if mle not in anciens:
            raise ErreurReinscription(f"{mle} n'était pas inscrit dans l'école en {source.code_annee}.")
        if code_classe not in classes:
            raise ErreurReinscription(f"Classe inconnue : {code_classe}.")
        if mle in vus:
            raise ErreurReinscription(f"{mle} figure deux fois dans la liste.")
        vus.add(mle)
        if mle not in deja:
            a_creer.append((anciens[mle].mle_etudiant, classes[code_classe]))

    prefixe = _prefixe_facture(etab, cible)
    numeros = set(Facture.objects.filter(numero_facture__startswith=prefixe).values_list('numero_facture', flat=True))
    sequence = len(numeros)
    maintenant, total, nb_factures = timezone.now(), 0, 0
    for etudiant, classe in a_creer:
        montant = tarif.get(cle_niveau(classe), 0)
        Inscription.objects.create(
            mle_etudiant=etudiant, code_classe=classe, code_annee=cible, etablissement=etab,
            date_inscription=maintenant, mt_inscription=montant,
            code_cycle=cycle_de(anciens[etudiant.pk], classe) if etab.type_etab == 'SUPERIEUR' else None,
        )
        if montant:
            sequence += 1
            while f'{prefixe}{sequence:05d}' in numeros:
                sequence += 1
            facture = Facture.objects.create(
                numero_facture=f'{prefixe}{sequence:05d}', mle_etudiant=etudiant, code_annee=cible,
                date_emission=maintenant.date(), montant_total=montant, statut='EN_ATTENTE',
                observations=f'Frais de réinscription {cible.code_annee}', etablissement=etab,
            )
            FactureDetail.objects.create(code_facture=facture, type_frais='INSCRIPTION', montant=montant,
                                         libelle=f'Frais de réinscription — {lib_niveau(classe)}'[:100])
            total += montant
            nb_factures += 1
    return {'inscrits': len(a_creer), 'ignores': len(vus) - len(a_creer),
            'factures': nb_factures, 'montant_total': total}
