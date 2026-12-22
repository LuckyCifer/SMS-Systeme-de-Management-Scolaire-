"""
Relie à leur fiche les comptes ÉLÈVE qui ne le sont pas (Etudiant.utilisateur). Sans ce lien,
un compte élève ne voit aucune donnée (voir mixins.get_etudiant_profile).

Pour chaque compte non relié, dans l'école du compte et parmi les élèves sans compte :
  1. l'élève dont le matricule est le login ;
  2. sinon, l'élève dont le nom et le prénom sont exactement ceux du nom complet du compte,
     s'il est seul dans ce cas.
Plusieurs élèves possibles, ou aucun : le compte est laissé tel quel et signalé ; on le relie
alors dans la page Utilisateurs (champ « Fiche de l'élève »).

Aperçu par défaut ; --appliquer pour enregistrer. Relançable.
"""
import unicodedata

from django.core.management.base import BaseCommand
from django.db import transaction
from django.db.models import Q

from api.models import Etudiant, Utilisateur


def _mots(texte):
    """Mots d'un nom, sans accents ni casse ni tirets : « MBARGA Jean-Pierre » → {mbarga, jean, pierre}."""
    texte = unicodedata.normalize('NFKD', str(texte or '')).encode('ascii', 'ignore').decode().lower()
    return set(texte.replace('-', ' ').split())


class Command(BaseCommand):
    help = "Relie les comptes ÉLÈVE à leur fiche (aperçu ; --appliquer)."

    def add_arguments(self, parser):
        parser.add_argument('--appliquer', action='store_true', help='Enregistre les liens.')

    def handle(self, *args, **opts):
        relies, a_voir = [], []
        with transaction.atomic():
            for compte in Utilisateur.objects.filter(role='ETUDIANT', etudiant__isnull=True).order_by('etablissement_id', 'login'):
                libres = Etudiant.objects.filter(etablissement_id=compte.etablissement_id, utilisateur__isnull=True)
                fiche = libres.filter(pk=compte.login).first()
                if not fiche:
                    mots = _mots(compte.nom_user)
                    proches = Q()
                    for mot in mots:
                        proches |= Q(nom__icontains=mot)
                    candidats = [e for e in libres.filter(proches)
                                 if mots and _mots(f'{e.nom} {e.prenom}') == mots] if mots else []
                    if len(candidats) == 1:
                        fiche = candidats[0]
                    else:
                        raison = f'{len(candidats)} élèves portent ce nom' if candidats else 'aucun élève de ce nom'
                        a_voir.append(f'{compte.login} ({compte.nom_user}, {compte.etablissement_id}) : {raison}')
                        continue
                fiche.utilisateur = compte
                fiche.save(update_fields=['utilisateur'])
                relies.append(f'{compte.login} → {fiche.pk} {fiche.nom} {fiche.prenom or ""} ({compte.etablissement_id})')
            if not opts['appliquer']:
                transaction.set_rollback(True)

        self.stdout.write(f'{len(relies)} compte(s) relié(s) :')
        for ligne in relies:
            self.stdout.write(f'  - {ligne}')
        if a_voir:
            self.stdout.write(self.style.WARNING(f'{len(a_voir)} compte(s) à relier à la main (page Utilisateurs) :'))
            for ligne in a_voir:
                self.stdout.write(f'  - {ligne}')
        self.stdout.write(self.style.SUCCESS('Enregistré.') if opts['appliquer']
                          else self.style.WARNING('Aperçu seulement : relancer avec --appliquer pour enregistrer.'))
