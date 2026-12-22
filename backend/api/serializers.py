"""
serializers.py — SMS (School Management System)
"""
from rest_framework import serializers
from rest_framework.validators import UniqueValidator
from django.contrib.auth.hashers import make_password
from .image_utils import process_profile_photo
from .utils import check_event_date_bounds
from . import horaires
from .models import (
    TypeEtab, Batiment, Salle, Jour, Langue, Module, Pension, Mention,
    TypeEvaluation, Rapport, Annee, Etablissement, Faculte, Departement,
    Specialite, Cycle, Niveau, Classe, MentionClasse,
    Etudiant, Enseignant, Utilisateur, Tuteur, EtudiantTuteur,
    Personnel,
    Tranche, Frais, Inscription, FraisInscription, Paiement, PaiementSalaire, Moratoire,
    Facture, FactureDetail, RapportFinancier,
    Matiere, Qualification, Cours, Periode, Evaluation,
    FicheNotes, FicheNotesDetail,
    Planning, RapportCours, Seance, Absence,
    Examen, Epreuve, Convocation, RapportStatistique, RapportAssiduite,
    Decision, Diplome, CarteEtudiant, Stage, LettreAdmission,
    BadgeAcces, DocumentGenere, AuditLog,
    NiveauScolaire, ConfigBulletin, CoefficientMatiere, ClotureNotes, Appel, UniteEnseignement,
    PauseHoraire,
)


# ── Tables de référence ───────────────────────────────────────────────────────
class TypeEtabSerializer(serializers.ModelSerializer):
    class Meta:
        model = TypeEtab
        fields = '__all__'

class BatimentSerializer(serializers.ModelSerializer):
    class Meta:
        model = Batiment
        fields = '__all__'

class SalleSerializer(serializers.ModelSerializer):
    class Meta:
        model = Salle
        fields = '__all__'

class JourSerializer(serializers.ModelSerializer):
    class Meta:
        model = Jour
        fields = '__all__'

class LangueSerializer(serializers.ModelSerializer):
    class Meta:
        model = Langue
        fields = '__all__'

class ModuleSerializer(serializers.ModelSerializer):
    class Meta:
        model = Module
        fields = '__all__'

class PensionSerializer(serializers.ModelSerializer):
    code_pension = serializers.IntegerField(
        validators=[UniqueValidator(queryset=Pension.objects.all(),
                                    message="Ce code régime est déjà utilisé.")]
    )
    class Meta:
        model = Pension
        fields = '__all__'

    def update(self, instance, validated_data):
        validated_data.pop('code_pension', None)  # PK immutable after creation
        return super().update(instance, validated_data)

class MentionSerializer(serializers.ModelSerializer):
    class Meta:
        model = Mention
        fields = '__all__'

class TypeEvaluationSerializer(serializers.ModelSerializer):
    class Meta:
        model = TypeEvaluation
        fields = '__all__'

class RapportSerializer(serializers.ModelSerializer):
    class Meta:
        model = Rapport
        fields = '__all__'


# ── Année scolaire ────────────────────────────────────────────────────────────
class AnneeSerializer(serializers.ModelSerializer):
    est_en_cours = serializers.BooleanField(read_only=True)
    class Meta:
        model = Annee
        fields = '__all__'


# ── Structure académique ──────────────────────────────────────────────────────
class EtablissementSerializer(serializers.ModelSerializer):
    lib_type          = serializers.CharField(source='code_type.lib_type', read_only=True, default=None)
    type_etab_display = serializers.CharField(source='get_type_etab_display', read_only=True)
    statut_display    = serializers.CharField(source='get_statut_display',    read_only=True)
    systeme_display   = serializers.CharField(source='get_systeme_display',   read_only=True)
    region_display    = serializers.CharField(source='get_region_display',    read_only=True)
    class Meta:
        model  = Etablissement
        fields = '__all__'

    def validate(self, attrs):
        # La section (général / technique) n'existe qu'au secondaire ; par défaut : général.
        type_etab = attrs.get('type_etab', getattr(self.instance, 'type_etab', None))
        if type_etab != 'SECONDAIRE':
            attrs['section'] = None
        elif not attrs.get('section', getattr(self.instance, 'section', None)):
            attrs['section'] = 'GENERAL'
        return attrs

# NEW: Faculte
class FaculteSerializer(serializers.ModelSerializer):
    lib_etab = serializers.CharField(source='code_etab.lib_etab', read_only=True)
    class Meta:
        model = Faculte
        fields = '__all__'

class DepartementSerializer(serializers.ModelSerializer):
    lib_etab    = serializers.CharField(source='code_etab.lib_etab',       read_only=True)
    lib_faculte = serializers.CharField(source='code_faculte.lib_faculte', read_only=True)
    class Meta:
        model = Departement
        fields = '__all__'

class SpecialiteSerializer(serializers.ModelSerializer):
    lib_dep = serializers.CharField(source='code_dep.lib_dep', read_only=True)
    class Meta:
        model = Specialite
        fields = '__all__'

class CycleSerializer(serializers.ModelSerializer):
    lib_pension = serializers.CharField(source='code_pension.lib_pension', read_only=True)
    class Meta:
        model = Cycle
        fields = '__all__'

    def validate(self, data):
        # Le BTS n'existe pas dans les universités publiques.
        from .cycles import est_bts
        from .mixins import trusted_etablissement_header
        etab = Etablissement.objects.filter(pk=trusted_etablissement_header(self.context['request'])).first()
        cycle = Cycle(code_cycle=data.get('code_cycle', getattr(self.instance, 'code_cycle', '')),
                      lib_cycle=data.get('lib_cycle', getattr(self.instance, 'lib_cycle', '')))
        if etab and etab.type_etab == 'SUPERIEUR' and etab.statut == 'PUBLIC' and est_bts(cycle):
            raise serializers.ValidationError({'code_cycle': "Le BTS n'existe pas dans les universités publiques."})
        return data

class NiveauSerializer(serializers.ModelSerializer):
    lib_cycle   = serializers.CharField(source='code_cycle.lib_cycle',     read_only=True)
    lib_pension = serializers.CharField(source='code_pension.lib_pension', read_only=True)
    class Meta:
        model = Niveau
        fields = '__all__'

class ClasseSerializer(serializers.ModelSerializer):
    lib_dep          = serializers.CharField(source='code_dep.lib_dep',           read_only=True)
    lib_niveau       = serializers.CharField(source='code_niveau.lib_niveau',     read_only=True)
    lib_bat          = serializers.CharField(source='code_bat.lib_bat',           read_only=True)
    lib_salle        = serializers.CharField(source='code_salle.lib_salle',       read_only=True)
    lib_niv_scolaire = serializers.CharField(source='niveau_scolaire.lib_niveau', read_only=True)
    code_cycle       = serializers.CharField(source='code_niveau.code_cycle_id',  read_only=True, default=None)
    lib_cycle        = serializers.CharField(source='code_niveau.code_cycle.lib_cycle', read_only=True, default=None)
    lib_sp           = serializers.CharField(source='code_sp.lib_sp', read_only=True, default=None)
    lib_faculte      = serializers.CharField(source='code_dep.code_faculte.lib_faculte', read_only=True, default=None)
    nom_titulaire    = serializers.SerializerMethodField()
    class Meta:
        model = Classe
        fields = '__all__'

    def get_nom_titulaire(self, obj):
        t = obj.titulaire
        return f"{t.nom_ens} {t.prenom_ens or ''}".strip() if t else None

    def validate(self, data):
        # Le maître titulaire n'existe qu'au primaire, et vient de l'école de la classe.
        from .mixins import trusted_etablissement_header, type_etab_courant
        request = self.context['request']
        titulaire = data.get('titulaire')
        if type_etab_courant(request) != 'PRIMAIRE':
            data['titulaire'] = None
        elif titulaire and titulaire.etablissement_id != trusted_etablissement_header(request):
            raise serializers.ValidationError({'titulaire': "Cet enseignant n'appartient pas à l'établissement."})
        return data

    def update(self, instance, validated_data):
        # Changement de titulaire : il reprend les cours de la classe sans enseignant ou tenus
        # par l'ancien titulaire (années non clôturées) ; un spécialiste garde les siens.
        from django.db.models import Q
        ancien = instance.titulaire_id
        classe = super().update(instance, validated_data)
        if classe.titulaire_id != ancien:
            repris = Q(mle_ens__isnull=True) | Q(mle_ens_id=ancien) if ancien else Q(mle_ens__isnull=True)
            (Cours.objects.filter(code_classe=classe).exclude(code_annee__statut='CLOTUREE')
             .filter(repris).update(mle_ens=classe.titulaire))
        return classe

class MentionClasseSerializer(serializers.ModelSerializer):
    lib_mention = serializers.CharField(source='code_mention.lib_mention', read_only=True)
    lib_classe  = serializers.CharField(source='code_classe.lib_classe',   read_only=True)
    class Meta:
        model = MentionClasse
        fields = '__all__'


# ── Personnes ─────────────────────────────────────────────────────────────────
class EtudiantSerializer(serializers.ModelSerializer):
    mle_etudiant = serializers.CharField(max_length=20, required=False, allow_blank=True)
    lib_dep      = serializers.CharField(source='code_dep.lib_dep', read_only=True)
    lib_sp       = serializers.CharField(source='code_sp.lib_sp',   read_only=True)
    lib_niveau   = serializers.CharField(read_only=True, default=None)
    photo        = serializers.ImageField(required=False, allow_null=True, use_url=True)
    photo_url    = serializers.SerializerMethodField(read_only=True)

    class Meta:
        model  = Etudiant
        fields = '__all__'

    def get_photo_url(self, obj):
        if obj.photo:
            request = self.context.get('request')
            return request.build_absolute_uri(obj.photo.url) if request else obj.photo.url
        return None

    def validate_photo(self, value):
        if value is None:
            return value
        if value.size > 2 * 1024 * 1024:
            raise serializers.ValidationError("La photo ne doit pas dépasser 2 Mo.")
        allowed = {'image/jpeg', 'image/jpg', 'image/png', 'image/webp'}
        if hasattr(value, 'content_type') and value.content_type not in allowed:
            raise serializers.ValidationError("Format accepté : JPG, PNG ou WebP.")
        return value

    def _save_photo(self, instance, photo):
        if instance.photo:
            instance.photo.delete(save=False)
        processed = process_profile_photo(photo)
        instance.photo.save(f"{instance.mle_etudiant}.jpg", processed, save=True)

    def _generate_matricule(self, code_sp=None, etablissement_id=None):
        import re
        from datetime import datetime
        year = datetime.now().year
        type_abbr = 'ETU'
        if etablissement_id:
            try:
                from .models import Etablissement as _Etab
                etab = _Etab.objects.get(pk=etablissement_id)
                type_abbr = {
                    'PRIMAIRE':    'PRI',
                    'SECONDAIRE':  'SEC',
                    'SUPERIEUR':   'SUP',
                }.get(etab.type_etab, (etab.type_etab or 'ETU')[:3].upper())
            except Exception:
                pass
        prefix = f"{year}-{type_abbr}-"
        max_seq = 0
        for e in Etudiant.objects.filter(mle_etudiant__startswith=prefix):
            m = re.match(rf'^{re.escape(prefix)}(\d+)$', e.mle_etudiant)
            if m:
                max_seq = max(max_seq, int(m.group(1)))
        return f"{prefix}{str(max_seq + 1).zfill(5)}"

    def create(self, validated_data):
        photo = validated_data.pop('photo', None)
        if not validated_data.get('mle_etudiant'):
            validated_data['mle_etudiant'] = self._generate_matricule(
                validated_data.get('code_sp'),
                validated_data.get('etablissement_id'),
            )
        instance = super().create(validated_data)
        if photo:
            self._save_photo(instance, photo)
        return instance

    def update(self, instance, validated_data):
        photo = validated_data.pop('photo', None)
        instance = super().update(instance, validated_data)
        if photo:
            self._save_photo(instance, photo)
        return instance

class EtudiantPhotoSerializer(serializers.ModelSerializer):
    photo_url = serializers.SerializerMethodField(read_only=True)

    class Meta:
        model  = Etudiant
        fields = ['mle_etudiant', 'photo', 'photo_url']

    def get_photo_url(self, obj):
        if obj.photo:
            request = self.context.get('request')
            return request.build_absolute_uri(obj.photo.url) if request else obj.photo.url
        return None

class EnseignantSerializer(serializers.ModelSerializer):
    lib_dep   = serializers.CharField(source='code_dep.lib_dep', read_only=True)
    photo     = serializers.ImageField(required=False, allow_null=True, use_url=True)
    photo_url = serializers.SerializerMethodField(read_only=True)

    class Meta:
        model  = Enseignant
        fields = '__all__'

    def get_photo_url(self, obj):
        if obj.photo:
            request = self.context.get('request')
            return request.build_absolute_uri(obj.photo.url) if request else obj.photo.url
        return None

    def validate_photo(self, value):
        if value is None:
            return value
        if value.size > 2 * 1024 * 1024:
            raise serializers.ValidationError("La photo ne doit pas dépasser 2 Mo.")
        allowed = {'image/jpeg', 'image/jpg', 'image/png', 'image/webp'}
        if hasattr(value, 'content_type') and value.content_type not in allowed:
            raise serializers.ValidationError("Format accepté : JPG, PNG ou WebP.")
        return value

    def _save_photo(self, instance, photo):
        if instance.photo:
            instance.photo.delete(save=False)
        processed = process_profile_photo(photo)
        instance.photo.save(f"{instance.mle_ens}.jpg", processed, save=True)

    def create(self, validated_data):
        photo = validated_data.pop('photo', None)
        instance = super().create(validated_data)
        if photo:
            self._save_photo(instance, photo)
        return instance

    def update(self, instance, validated_data):
        photo = validated_data.pop('photo', None)
        instance = super().update(instance, validated_data)
        if photo:
            self._save_photo(instance, photo)
        return instance

class UtilisateurSerializer(serializers.ModelSerializer):
    lib_etablissement = serializers.CharField(source='etablissement.lib_etab', read_only=True, default=None)
    type_etab         = serializers.CharField(source='etablissement.type_etab', read_only=True, default=None)
    # Compte ÉLÈVE : fiche reliée (Etudiant.utilisateur). Sans fiche, le compte ne voit rien.
    mle_etudiant      = serializers.CharField(source='etudiant.mle_etudiant', read_only=True, default=None)
    nom_eleve         = serializers.SerializerMethodField()
    class Meta:
        model = Utilisateur
        fields = ['login', 'nom_user', 'role', 'etablissement', 'lib_etablissement', 'type_etab',
                  'mle_etudiant', 'nom_eleve']

    def get_nom_eleve(self, obj):
        e = getattr(obj, 'etudiant', None)
        return f"{(e.nom or '').upper()} {e.prenom or ''}".strip() if e else None

class UtilisateurCreateSerializer(serializers.ModelSerializer):
    """Écriture d'un compte. L'école (et donc son type) n'est jamais choisie par le client :
    la vue l'impose (école courante, aucune pour un SUPER_ADMIN), voir UtilisateurViewSet."""
    # Compte ÉLÈVE : matricule de la fiche à relier ('' = délier). Traité par la vue
    # (UtilisateurViewSet._relier_eleve), qui vérifie l'école et l'unicité du lien.
    mle_etudiant = serializers.CharField(required=False, allow_blank=True, allow_null=True, write_only=True)

    class Meta:
        model = Utilisateur
        fields = ['login', 'passwd', 'nom_user', 'role', 'etablissement', 'mle_etudiant']
        read_only_fields = ['etablissement']
        # Mot de passe : obligatoire à la création, facultatif en modification (vide = inchangé).
        extra_kwargs = {'passwd': {'write_only': True, 'required': False, 'allow_blank': True}}

    def validate(self, data):
        if self.instance is None and not data.get('passwd'):
            raise serializers.ValidationError({'passwd': "Le mot de passe est obligatoire."})
        return data

    def create(self, validated_data):
        validated_data.pop('mle_etudiant', None)
        validated_data['passwd'] = make_password(validated_data['passwd'])
        return super().create(validated_data)

    def update(self, instance, validated_data):
        validated_data.pop('mle_etudiant', None)
        validated_data.pop('login', None)  # identifiant = clé primaire, non modifiable
        if validated_data.get('passwd'):
            validated_data['passwd'] = make_password(validated_data['passwd'])
        else:
            validated_data.pop('passwd', None)
        return super().update(instance, validated_data)

class TuteurSerializer(serializers.ModelSerializer):
    class Meta:
        model = Tuteur
        fields = '__all__'

class EtudiantTuteurSerializer(serializers.ModelSerializer):
    nom_tuteur   = serializers.CharField(source='code_tuteur.nom',          read_only=True)
    lien_parente = serializers.CharField(source='code_tuteur.lien_parente', read_only=True)
    tel_tuteur   = serializers.CharField(source='code_tuteur.tel',          read_only=True)
    class Meta:
        model = EtudiantTuteur
        fields = '__all__'


# ── Personnel administratif et de soutien ─────────────────────────────────────
class PersonnelSerializer(serializers.ModelSerializer):
    poste_display     = serializers.SerializerMethodField(read_only=True)
    categorie_display = serializers.SerializerMethodField(read_only=True)
    est_signataire    = serializers.SerializerMethodField(read_only=True)
    nom_utilisateur   = serializers.CharField(
        source='utilisateur.nom_user', read_only=True, default=None
    )
    photo     = serializers.ImageField(required=False, allow_null=True, use_url=True)
    photo_url = serializers.SerializerMethodField(read_only=True)

    class Meta:
        model  = Personnel
        fields = '__all__'

    def get_poste_display(self, obj):
        return obj.get_poste_display()

    def get_categorie_display(self, obj):
        return obj.get_categorie_display()

    def get_est_signataire(self, obj):
        return obj.est_signataire

    def get_photo_url(self, obj):
        if obj.photo:
            request = self.context.get('request')
            return request.build_absolute_uri(obj.photo.url) if request else obj.photo.url
        return None

    def validate_photo(self, value):
        if value is None:
            return value
        if value.size > 2 * 1024 * 1024:
            raise serializers.ValidationError("La photo ne doit pas dépasser 2 Mo.")
        allowed = {'image/jpeg', 'image/jpg', 'image/png', 'image/webp'}
        if hasattr(value, 'content_type') and value.content_type not in allowed:
            raise serializers.ValidationError("Format accepté : JPG, PNG ou WebP.")
        return value

    def _save_photo(self, instance, photo):
        if instance.photo:
            instance.photo.delete(save=False)
        processed = process_profile_photo(photo)
        instance.photo.save(f"{instance.mle_personnel}.jpg", processed, save=True)

    def create(self, validated_data):
        photo = validated_data.pop('photo', None)
        instance = super().create(validated_data)
        if photo:
            self._save_photo(instance, photo)
        return instance

    def update(self, instance, validated_data):
        photo = validated_data.pop('photo', None)
        instance = super().update(instance, validated_data)
        if photo:
            self._save_photo(instance, photo)
        return instance


# ── Scolarité & Paiements ─────────────────────────────────────────────────────
class TrancheSerializer(serializers.ModelSerializer):
    lib_pension = serializers.CharField(source='code_pension.lib_pension', read_only=True)
    class Meta:
        model = Tranche
        fields = '__all__'

class FraisSerializer(serializers.ModelSerializer):
    lib_annee = serializers.CharField(source='code_annee.lib_annee', read_only=True)
    class Meta:
        model = Frais
        fields = '__all__'

class InscriptionSerializer(serializers.ModelSerializer):
    nom_etudiant        = serializers.CharField(source='mle_etudiant.nom',                           read_only=True)
    lib_classe          = serializers.CharField(source='code_classe.lib_classe',                     read_only=True)
    lib_annee           = serializers.CharField(source='code_annee.lib_annee',                       read_only=True)
    lib_niv_scolaire    = serializers.CharField(source='code_classe.code_niveau.lib_niveau',         read_only=True)
    # Niveau national de la classe (6ème, CM1…) : le niveau interne est vide avant le bac.
    lib_niveau_scolaire = serializers.CharField(source='code_classe.niveau_scolaire.lib_niveau', read_only=True, default=None)
    lib_cycle           = serializers.CharField(source='code_cycle.lib_cycle',                       read_only=True)
    statut_paiement     = serializers.SerializerMethodField()
    mt_paye_inscription = serializers.SerializerMethodField()

    def _paiements_insc(self, obj):
        return Paiement.objects.filter(
            mle_etudiant=obj.mle_etudiant,
            code_annee=obj.code_annee,
            type_paiement='INSCRIPTION',
        )

    def get_mt_paye_inscription(self, obj):
        from django.db.models import Sum
        return self._paiements_insc(obj).aggregate(s=Sum('mt_paiement'))['s'] or 0

    def get_statut_paiement(self, obj):
        total = self.get_mt_paye_inscription(obj)
        attendu = obj.mt_inscription or 0
        if total == 0:
            return 'EN_ATTENTE'
        if attendu > 0 and total >= attendu:
            return 'PAYE'
        return 'PARTIEL'

    class Meta:
        model = Inscription
        fields = '__all__'

    def validate(self, data):
        # Supérieur : le cycle (BTS, Licence, Master…) est choisi à l'inscription. Il doit
        # appartenir à l'école et accueillir la classe (la sienne, ou une Licence en accès
        # direct dans les niveaux du BTS : api/cycles.py) ; sans choix, il est déduit de la
        # classe. Le primaire et le secondaire n'en ont pas.
        from .mixins import trusted_etablissement_header, type_etab_courant
        request = self.context['request']
        get = lambda field: data.get(field, getattr(self.instance, field, None))
        classe, cycle = get('code_classe'), get('code_cycle')
        if type_etab_courant(request) != 'SUPERIEUR':
            data['code_cycle'] = None
            return data
        cycle_classe = classe.code_niveau.code_cycle if classe and classe.code_niveau_id else None
        if cycle and cycle.etablissement_id and cycle.etablissement_id != trusted_etablissement_header(request):
            raise serializers.ValidationError({'code_cycle': "Ce cycle n'appartient pas à l'établissement."})
        from .cycles import cycle_accepte_classe
        if cycle and cycle_classe and not cycle_accepte_classe(cycle, classe):
            raise serializers.ValidationError({'code_classe':
                f"La classe {classe.lib_classe} appartient au cycle {cycle_classe.lib_cycle}, pas au cycle {cycle.lib_cycle}."})
        if not cycle:
            if not cycle_classe:
                raise serializers.ValidationError({'code_cycle': 'Choisissez le cycle (BTS, Licence, Master…).'})
            data['code_cycle'] = cycle_classe
        return data

class FraisInscriptionSerializer(serializers.ModelSerializer):
    lib_frais = serializers.CharField(source='code_frais.lib_frais', read_only=True)
    class Meta:
        model = FraisInscription
        fields = '__all__'

class PaiementSerializer(serializers.ModelSerializer):
    nom_etudiant    = serializers.CharField(source='mle_etudiant.nom',              read_only=True)
    prenom_etudiant = serializers.CharField(source='mle_etudiant.prenom',           read_only=True)
    email_etudiant  = serializers.CharField(source='mle_etudiant.email',            read_only=True)
    lib_tranche     = serializers.CharField(source='code_tranche.lib_tranche',      read_only=True)
    mt_tranche      = serializers.IntegerField(source='code_tranche.mt_tranche',    read_only=True)
    lib_annee       = serializers.CharField(source='code_annee.lib_annee',          read_only=True)
    lib_dep         = serializers.CharField(source='mle_etudiant.code_dep.lib_dep', read_only=True)
    lib_sp          = serializers.CharField(source='mle_etudiant.code_sp.lib_sp',   read_only=True)
    mt_total    = serializers.SerializerMethodField()
    lib_pension = serializers.SerializerMethodField()
    lib_classe  = serializers.SerializerMethodField()
    total_paye  = serializers.SerializerMethodField()

    def _get_inscription(self, obj):
        key = f'_insc_{obj.pk}'
        if not hasattr(self, key):
            from .models import Inscription
            insc = Inscription.objects.filter(
                mle_etudiant=obj.mle_etudiant,
                code_annee=obj.code_annee,
            ).select_related('code_classe__code_niveau__code_pension').first()
            setattr(self, key, insc)
        return getattr(self, key)

    def get_lib_classe(self, obj):
        insc = self._get_inscription(obj)
        if insc and insc.code_classe:
            return insc.code_classe.lib_classe
        return None

    def _get_pension(self, obj):
        insc = self._get_inscription(obj)
        if insc and insc.code_classe and insc.code_classe.code_niveau:
            return insc.code_classe.code_niveau.code_pension
        return None

    def get_mt_total(self, obj):
        # Inscription : montant figé sur l'inscription (le tarif peut changer d'une année à l'autre).
        insc = self._get_inscription(obj)
        if obj.type_paiement == 'INSCRIPTION' and insc and insc.mt_inscription:
            return insc.mt_inscription
        p = self._get_pension(obj)
        if p:
            return p.mt_inscription if obj.type_paiement == 'INSCRIPTION' else p.mt_pension
        return None

    def get_lib_pension(self, obj):
        p = self._get_pension(obj)
        return p.lib_pension if p else None

    def get_total_paye(self, obj):
        from django.db.models import Sum
        result = Paiement.objects.filter(
            mle_etudiant=obj.mle_etudiant,
            code_annee=obj.code_annee,
            type_paiement=obj.type_paiement,
        ).aggregate(total=Sum('mt_paiement'))
        return result['total'] or 0

    class Meta:
        model = Paiement
        fields = '__all__'

class PaiementSalaireSerializer(serializers.ModelSerializer):
    nom_beneficiaire  = serializers.SerializerMethodField()
    type_beneficiaire = serializers.SerializerMethodField()
    poste_beneficiaire = serializers.SerializerMethodField()

    class Meta:
        model  = PaiementSalaire
        fields = '__all__'

    def get_nom_beneficiaire(self, obj):
        if obj.enseignant_id:
            return f"{obj.enseignant.nom_ens} {obj.enseignant.prenom_ens or ''}".strip()
        if obj.personnel_id:
            return f"{obj.personnel.nom} {obj.personnel.prenom or ''}".strip()
        return None

    def get_type_beneficiaire(self, obj):
        return 'ENSEIGNANT' if obj.enseignant_id else 'PERSONNEL' if obj.personnel_id else None

    def get_poste_beneficiaire(self, obj):
        if obj.enseignant_id:
            return obj.enseignant.get_statut_display() if obj.enseignant.statut else None
        if obj.personnel_id:
            return obj.personnel.get_poste_display()
        return None

    def validate(self, data):
        enseignant = data.get('enseignant', getattr(self.instance, 'enseignant', None))
        personnel  = data.get('personnel',  getattr(self.instance, 'personnel',  None))
        if bool(enseignant) == bool(personnel):
            raise serializers.ValidationError(
                "Le bénéficiaire doit être soit un enseignant, soit un membre du personnel."
            )
        return data

class MoratoireSerializer(serializers.ModelSerializer):
    nom_etudiant = serializers.CharField(source='mle_etudiant.nom', read_only=True)
    class Meta:
        model = Moratoire
        fields = '__all__'

class FactureDetailSerializer(serializers.ModelSerializer):
    class Meta:
        model = FactureDetail
        fields = '__all__'

class FactureSerializer(serializers.ModelSerializer):
    nom_etudiant    = serializers.CharField(source='mle_etudiant.nom', read_only=True)
    montant_restant = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    lignes          = FactureDetailSerializer(source='facturedetail_set', many=True, read_only=True)
    class Meta:
        model = Facture
        fields = '__all__'

class RapportFinancierSerializer(serializers.ModelSerializer):
    total_impaye      = serializers.DecimalField(max_digits=14, decimal_places=2, read_only=True)
    taux_recouvrement = serializers.FloatField(read_only=True)
    class Meta:
        model = RapportFinancier
        fields = '__all__'


# ── Pédagogie ─────────────────────────────────────────────────────────────────
class MatiereSerializer(serializers.ModelSerializer):
    lib_module = serializers.CharField(source='code_module.lib_module', read_only=True)
    class Meta:
        model = Matiere
        fields = '__all__'

class QualificationSerializer(serializers.ModelSerializer):
    lib_matiere = serializers.CharField(source='code_matiere.lib_matiere', read_only=True)
    nom_ens     = serializers.CharField(source='mle_ens.nom_ens',          read_only=True)
    class Meta:
        model = Qualification
        fields = '__all__'

class UniteEnseignementSerializer(serializers.ModelSerializer):
    """Unité d'enseignement (LMD) ; ses crédits sont la somme de ceux de ses ECUE (cours)."""
    lib_classe = serializers.CharField(source='code_classe.lib_classe', read_only=True)
    nb_ecues   = serializers.SerializerMethodField()
    credits    = serializers.SerializerMethodField()

    class Meta:
        model  = UniteEnseignement
        fields = '__all__'

    def _ecues(self, obj):
        annee = self.context['request'].query_params.get('code_annee') if 'request' in self.context else None
        ecues = obj.ecues.all()
        return [c for c in ecues if not annee or c.code_annee_id == annee]

    def get_nb_ecues(self, obj):
        return len(self._ecues(obj))

    def get_credits(self, obj):
        return sum(c.credits or 0 for c in self._ecues(obj))

    def validate(self, data):
        from .mixins import trusted_etablissement_header
        classe = data.get('code_classe', getattr(self.instance, 'code_classe', None))
        if classe and classe.etablissement_id != trusted_etablissement_header(self.context['request']):
            raise serializers.ValidationError({'code_classe': "Cette classe n'appartient pas à l'établissement."})
        return data


class CoursSerializer(serializers.ModelSerializer):
    lib_matiere = serializers.CharField(source='code_matiere.lib_matiere', read_only=True)
    code_ue     = serializers.CharField(source='ue.code_ue', read_only=True, default=None)
    lib_ue      = serializers.CharField(source='ue.lib_ue', read_only=True, default=None)
    lib_classe  = serializers.CharField(source='code_classe.lib_classe',   read_only=True)
    nom_ens     = serializers.CharField(source='mle_ens.nom_ens',          read_only=True)
    lib_annee   = serializers.CharField(source='code_annee.lib_annee',     read_only=True)
    class Meta:
        model = Cours
        fields = '__all__'
        extra_kwargs = {'semestre': {'required': False}}

    def validate(self, data):
        # Primaire / secondaire : un seul emploi du temps par classe et par année, le cours
        # vaut pour l'année entière. Supérieur : semestre 1 ou 2.
        from .mixins import type_etab_courant
        type_etab = type_etab_courant(self.context['request'])
        if type_etab in ('PRIMAIRE', 'SECONDAIRE'):
            data['semestre'] = 'AN'
        else:
            semestre = data.get('semestre', getattr(self.instance, 'semestre', None))
            if semestre not in ('S1', 'S2'):
                raise serializers.ValidationError({'semestre': "Choisissez le semestre 1 ou 2."})
        classe = data.get('code_classe', getattr(self.instance, 'code_classe', None))
        # Supérieur : l'UE d'un cours (ECUE) est une UE de sa classe et de son semestre.
        ue = data.get('ue', getattr(self.instance, 'ue', None))
        if ue is not None and type_etab != 'SUPERIEUR':
            data['ue'] = None
        elif ue is not None and (ue.code_classe_id != getattr(classe, 'pk', None)
                                 or ue.semestre != data.get('semestre', getattr(self.instance, 'semestre', None))):
            raise serializers.ValidationError({'ue': "Choisissez une UE de la même classe et du même semestre."})
        # Primaire : un cours sans enseignant revient au maître titulaire de la classe.
        if type_etab == 'PRIMAIRE' and classe and classe.titulaire_id and not data.get('mle_ens', getattr(self.instance, 'mle_ens', None)):
            data['mle_ens'] = classe.titulaire
        return data

class PeriodeSerializer(serializers.ModelSerializer):
    lib_annee  = serializers.CharField(source='code_annee.lib_annee', read_only=True)
    lib_parent = serializers.CharField(source='periode_parent.lib_periode', read_only=True, default=None)
    class Meta:
        model = Periode
        fields = '__all__'

    def validate(self, data):
        # Un seul niveau d'imbrication (trimestre → séquences), dans la même année.
        get = lambda field: data.get(field, getattr(self.instance, field, None))
        parent = get('periode_parent')
        if parent is not None:
            if self.instance is not None and parent.pk == self.instance.pk:
                raise serializers.ValidationError({'periode_parent': "Une période ne peut pas être son propre parent."})
            if parent.periode_parent_id is not None:
                raise serializers.ValidationError({'periode_parent': "Le parent doit être un trimestre, pas une séquence."})
            if self.instance is not None and self.instance.sous_periodes.exists():
                raise serializers.ValidationError({'periode_parent': "Cette période a déjà des séquences : elle ne peut pas devenir une séquence."})
            if get('code_annee') and parent.code_annee_id and parent.code_annee_id != get('code_annee').pk:
                raise serializers.ValidationError({'periode_parent': "La séquence et son trimestre doivent être dans la même année."})
        return data

class EvaluationSerializer(serializers.ModelSerializer):
    nom_etudiant    = serializers.CharField(source='mle_etudiant.nom',              read_only=True)
    prenom_etudiant = serializers.CharField(source='mle_etudiant.prenom',           read_only=True)
    lib_matiere     = serializers.CharField(source='code_matiere.lib_matiere',      read_only=True)
    lib_classe      = serializers.CharField(source='code_classe.lib_classe',        read_only=True)
    lib_periode     = serializers.CharField(source='code_periode.lib_periode',      read_only=True)
    lib_type_eval   = serializers.CharField(source='code_type_eval.lib_type_eval',  read_only=True)
    lib_annee       = serializers.CharField(source='code_annee.lib_annee',          read_only=True)
    class Meta:
        model = Evaluation
        fields = '__all__'

    def validate(self, data):
        get = lambda field: data.get(field, getattr(self.instance, field, None))
        date_eval, annee, periode = get('date_eval'), get('code_annee'), get('code_periode')
        erreur = check_event_date_bounds(date_eval, annee, periode)
        if erreur:
            raise serializers.ValidationError({'date_eval': f"La date de l'évaluation est {erreur}."})
        return data

class FicheNotesDetailSerializer(serializers.ModelSerializer):
    nom_etudiant    = serializers.CharField(source='mle_etudiant.nom',    read_only=True)
    prenom_etudiant = serializers.CharField(source='mle_etudiant.prenom', read_only=True)
    class Meta:
        model = FicheNotesDetail
        fields = '__all__'

    def validate(self, data):
        get = lambda field: data.get(field, getattr(self.instance, field, None))
        fiche, note = get('code_fiche'), get('note')
        if get('absent'):
            data['note'] = None
        elif note is not None and fiche is not None and not 0 <= float(note) <= float(fiche.bareme):
            raise serializers.ValidationError({'note': f'La note doit être comprise entre 0 et {fiche.bareme} (barème de la fiche).'})
        if not get('absent'):
            data['justifie'] = False
        return data

class FicheNotesSerializer(serializers.ModelSerializer):
    lib_matiere   = serializers.CharField(source='code_matiere.lib_matiere',      read_only=True)
    lib_classe    = serializers.CharField(source='code_classe.lib_classe',         read_only=True)
    nom_ens       = serializers.CharField(source='mle_ens.nom_ens',               read_only=True)
    lib_periode   = serializers.CharField(source='code_periode.lib_periode',       read_only=True)
    lib_type_eval = serializers.CharField(source='code_type_eval.lib_type_eval',   read_only=True)
    lib_annee     = serializers.CharField(source='code_annee.lib_annee',           read_only=True)
    notes         = FicheNotesDetailSerializer(source='fichenotesdetail_set', many=True, read_only=True)
    class Meta:
        model = FicheNotes
        fields = '__all__'
        # L'année se déduit de la période ; le statut ne change que par les actions dédiées.
        extra_kwargs = {'code_annee': {'required': False}, 'statut': {'read_only': True}}

    def validate(self, data):
        get = lambda field: data.get(field, getattr(self.instance, field, None))
        periode = get('code_periode')
        if not get('code_annee') and periode is not None:
            data['code_annee'] = periode.code_annee or (
                periode.periode_parent.code_annee if periode.periode_parent_id else None)
        if not data.get('code_annee', get('code_annee')):
            raise serializers.ValidationError({'code_annee': "Année introuvable : la période choisie n'est rattachée à aucune année."})
        bareme = get('bareme')
        if bareme is not None and float(bareme) <= 0:
            raise serializers.ValidationError({'bareme': 'Le barème doit être supérieur à 0.'})
        date_evaluation, annee, periode = get('date_evaluation'), get('code_annee'), get('code_periode')
        erreur = check_event_date_bounds(date_evaluation, annee, periode)
        if erreur:
            raise serializers.ValidationError({'date_evaluation': f"La date d'évaluation est {erreur}."})
        return data


# ── Planning & Rapports ───────────────────────────────────────────────────────
class PlanningSerializer(serializers.ModelSerializer):
    lib_matiere   = serializers.CharField(source='code_cours.code_matiere.lib_matiere', read_only=True)
    code_classe   = serializers.CharField(source='code_cours.code_classe.code_classe',  read_only=True)
    lib_classe    = serializers.CharField(source='code_cours.code_classe.lib_classe',   read_only=True)
    nom_ens       = serializers.CharField(source='code_cours.mle_ens.nom_ens',          read_only=True)
    lib_jour      = serializers.CharField(source='code_jour.lib_jour',                  read_only=True)
    lib_salle     = serializers.CharField(source='code_salle.lib_salle',                read_only=True)
    semestre      = serializers.CharField(source='code_cours.semestre',                 read_only=True)
    lib_annee     = serializers.CharField(source='code_cours.code_annee.lib_annee',     read_only=True)
    groupes       = serializers.CharField(source='code_cours.groupes',                  read_only=True)
    class Meta:
        model = Planning
        fields = '__all__'

    def validate(self, data):
        get = lambda field: data.get(field, getattr(self.instance, field, None))
        type_planning = get('type_planning') or 'HEBDO'
        code_jour     = get('code_jour')
        date_debut    = get('date_debut')
        date_fin      = get('date_fin')
        h_debut       = get('h_debut')
        h_fin         = get('h_fin')
        code_cours    = get('code_cours')
        code_salle    = get('code_salle')

        if type_planning == 'HEBDO' and not code_jour:
            raise serializers.ValidationError(
                {'code_jour': "Le jour de la semaine est requis pour un planning hebdomadaire."})
        if type_planning == 'INTENSIF' and (not date_debut or not date_fin):
            raise serializers.ValidationError(
                {'date_debut': "Les dates de début et de fin sont requises pour un planning intensif."})
        if date_debut and date_fin and date_debut > date_fin:
            raise serializers.ValidationError({'date_fin': "La date de fin doit être après la date de début."})
        if h_debut and h_fin and h_debut >= h_fin:
            raise serializers.ValidationError({'h_fin': "L'heure de fin doit être après l'heure de début."})
        if type_planning == 'INTENSIF' and date_debut and date_fin and code_cours:
            annee = code_cours.code_annee if code_cours.code_annee_id else None
            erreur_deb = check_event_date_bounds(date_debut, annee)
            erreur_fin = check_event_date_bounds(date_fin, annee)
            if erreur_deb:
                raise serializers.ValidationError({'date_debut': f"La date de début est {erreur_deb}."})
            if erreur_fin:
                raise serializers.ValidationError({'date_fin': f"La date de fin est {erreur_fin}."})

        # Détection de conflits : une classe, un enseignant ou une salle ne peuvent pas être
        # occupés sur deux créneaux qui se chevauchent, sur la même récurrence (HEBDO : même
        # jour de la semaine ; INTENSIF : semaines qui se recoupent) ET la même période
        # (semestre + année). Deux semestres ne se déroulent jamais en même temps dans l'année :
        # un créneau de S1 et un créneau de S2 au même jour/heure ne sont pas un vrai conflit.
        if code_cours and h_debut and h_fin:
            conflits = Planning.objects.filter(
                type_planning=type_planning,
                code_cours__semestre=code_cours.semestre,
                code_cours__code_annee_id=code_cours.code_annee_id,
            )
            if self.instance:
                conflits = conflits.exclude(pk=self.instance.pk)
            if type_planning == 'HEBDO':
                conflits = conflits.filter(code_jour=code_jour) if code_jour else Planning.objects.none()
            else:
                conflits = (
                    conflits.filter(date_debut__lte=date_fin, date_fin__gte=date_debut)
                    if date_debut and date_fin else Planning.objects.none()
                )
            conflits = conflits.filter(h_debut__lt=h_fin, h_fin__gt=h_debut)

            if conflits.filter(code_cours__code_classe=code_cours.code_classe_id).exists():
                raise serializers.ValidationError(
                    {'code_cours': "Cette classe a déjà un cours programmé sur ce créneau."})
            if code_cours.mle_ens_id and conflits.filter(code_cours__mle_ens=code_cours.mle_ens_id).exists():
                raise serializers.ValidationError(
                    {'code_cours': "Cet enseignant a déjà un cours programmé sur ce créneau."})
            if code_salle and conflits.filter(code_salle=code_salle).exists():
                raise serializers.ValidationError(
                    {'code_salle': "Cette salle est déjà occupée sur ce créneau."})

        # Un cours ne chevauche jamais une pause de son école (années non clôturées).
        if code_cours and h_debut and h_fin and code_cours.code_annee.statut != 'CLOTUREE':
            pause = horaires.pause_chevauchee(
                code_cours.etablissement_id,
                code_jour.pk if (type_planning == 'HEBDO' and code_jour) else None,
                h_debut, h_fin,
            )
            if pause:
                raise serializers.ValidationError({'h_debut': horaires.message_pause(pause)})

        return data


class PauseHoraireSerializer(serializers.ModelSerializer):
    lib_jour = serializers.CharField(source='code_jour.lib_jour', read_only=True)

    class Meta:
        model = PauseHoraire
        fields = '__all__'
        read_only_fields = ('etablissement',)

    def validate(self, data):
        from .mixins import trusted_etablissement_header
        get = lambda field: data.get(field, getattr(self.instance, field, None))
        h_debut, h_fin, jour = get('h_debut'), get('h_fin'), get('code_jour')
        if h_debut and h_fin and h_debut >= h_fin:
            raise serializers.ValidationError({'h_fin': "L'heure de fin doit être après l'heure de début."})
        etab_id = trusted_etablissement_header(self.context['request'])
        exclure = self.instance.pk if self.instance else None
        code_jour = jour.pk if jour else None

        # Pas deux pauses qui se chevauchent sur la même portée (un jour, ou toute la semaine).
        voisines = PauseHoraire.objects.filter(
            etablissement_id=etab_id, code_jour_id=code_jour, h_debut__lt=h_fin, h_fin__gt=h_debut,
        ).exclude(pk=exclure)
        if voisines.exists():
            v = voisines.first()
            raise serializers.ValidationError(
                {'h_debut': f"Cette pause chevauche « {v.libelle} » ({v.h_debut:%H:%M} – {v.h_fin:%H:%M})."})

        # Pas de pause sur un cours déjà programmé.
        jours = horaires.jours_ou_la_pause_s_applique(etab_id, code_jour, exclure_pk=exclure)
        cours = horaires.cours_chevauches(etab_id, jours, h_debut, h_fin).first()
        if cours:
            raise serializers.ValidationError({'h_debut': horaires.message_cours(cours)})
        return data

class RapportCoursSerializer(serializers.ModelSerializer):
    lib_matiere = serializers.CharField(source='code_matiere.lib_matiere', read_only=True)
    lib_classe  = serializers.CharField(source='code_classe.lib_classe',   read_only=True)
    lib_rapport = serializers.CharField(source='code_rapport.lib_rapport', read_only=True)
    nom_ens     = serializers.CharField(source='mle_ens.nom_ens',          read_only=True)
    class Meta:
        model = RapportCours
        fields = '__all__'

class SeanceSerializer(serializers.ModelSerializer):
    lib_matiere = serializers.CharField(source='code_matiere.lib_matiere', read_only=True)
    lib_classe  = serializers.CharField(source='code_classe.lib_classe',   read_only=True)
    nom_ens     = serializers.CharField(source='mle_ens.nom_ens',          read_only=True)
    lib_annee   = serializers.CharField(source='code_annee.lib_annee',     read_only=True)
    class Meta:
        model = Seance
        fields = '__all__'

    def validate(self, data):
        get = lambda field: data.get(field, getattr(self.instance, field, None))
        erreur = check_event_date_bounds(get('date_seance'), get('code_annee'))
        if erreur:
            raise serializers.ValidationError({'date_seance': f"La date de la séance est {erreur}."})
        return data

class AbsenceSerializer(serializers.ModelSerializer):
    nom_etudiant = serializers.CharField(source='mle_etudiant.nom', read_only=True)
    lib_matiere  = serializers.CharField(source='code_seance.code_matiere.lib_matiere', read_only=True)
    date_seance  = serializers.DateField(source='code_seance.date_seance', read_only=True)
    nb_heures    = serializers.FloatField(source='code_seance.nb_heures_effectuees', read_only=True, default=None)
    class Meta:
        model = Absence
        fields = '__all__'


# ── Gestion interne ───────────────────────────────────────────────────────────
class ExamenSerializer(serializers.ModelSerializer):
    lib_matiere = serializers.CharField(source='code_matiere.lib_matiere', read_only=True)
    lib_classe  = serializers.CharField(source='code_classe.lib_classe',   read_only=True)
    lib_annee   = serializers.CharField(source='code_annee.lib_annee',     read_only=True)
    class Meta:
        model = Examen
        fields = '__all__'

    def validate(self, data):
        get = lambda field: data.get(field, getattr(self.instance, field, None))
        date_examen, code_annee, code_periode = get('date_examen'), get('code_annee'), get('code_periode')
        if code_periode and code_annee and code_periode.code_annee_id and code_periode.code_annee_id != code_annee.pk:
            raise serializers.ValidationError(
                {'code_periode': "Cette période n'appartient pas à l'année scolaire sélectionnée."})
        erreur = check_event_date_bounds(date_examen, code_annee, code_periode)
        if erreur:
            raise serializers.ValidationError({'date_examen': f"La date de l'examen est {erreur}."})
        return data

class EpreuveSerializer(serializers.ModelSerializer):
    lib_examen    = serializers.CharField(source='examen.lib_examen', read_only=True)
    lib_matiere   = serializers.CharField(source='examen.code_matiere.lib_matiere', read_only=True)
    lib_classe    = serializers.CharField(source='examen.code_classe.lib_classe',   read_only=True)
    date_examen   = serializers.DateTimeField(source='examen.date_examen', read_only=True)
    nom_enseignant = serializers.SerializerMethodField(read_only=True)
    valide_par_login = serializers.CharField(source='valide_par.login', read_only=True)
    fichier_url   = serializers.SerializerMethodField(read_only=True)

    class Meta:
        model  = Epreuve
        fields = '__all__'
        read_only_fields = [
            'statut', 'soumis_par', 'date_soumission',
            'valide_par', 'date_validation', 'commentaire_validation',
            'etablissement',
        ]

    def get_nom_enseignant(self, obj):
        if obj.soumis_par:
            return f"{obj.soumis_par.nom_ens} {obj.soumis_par.prenom_ens or ''}".strip()
        return None

    def get_fichier_url(self, obj):
        if obj.fichier:
            request = self.context.get('request')
            return request.build_absolute_uri(obj.fichier.url) if request else obj.fichier.url
        return None


class ConvocationSerializer(serializers.ModelSerializer):
    nom_etudiant = serializers.CharField(source='mle_etudiant.nom', read_only=True)
    nom_ens      = serializers.CharField(source='mle_ens.nom_ens',  read_only=True)
    class Meta:
        model = Convocation
        fields = '__all__'

class RapportStatistiqueSerializer(serializers.ModelSerializer):
    taux_reussite     = serializers.FloatField(read_only=True)
    taux_feminisation = serializers.FloatField(read_only=True)
    lib_classe        = serializers.CharField(source='code_classe.lib_classe',     read_only=True)
    lib_dep           = serializers.CharField(source='code_dep.lib_dep',           read_only=True)
    lib_sp            = serializers.CharField(source='code_sp.lib_sp',             read_only=True)
    lib_faculte       = serializers.CharField(source='code_faculte.lib_faculte',   read_only=True)
    class Meta:
        model = RapportStatistique
        fields = '__all__'

class RapportAssiduiteSerializer(serializers.ModelSerializer):
    taux_absence             = serializers.FloatField(read_only=True)
    taux_absence_injustifiee = serializers.FloatField(read_only=True)
    taux_presence            = serializers.FloatField(read_only=True)
    lib_annee                = serializers.CharField(source='code_annee.lib_annee',     read_only=True)
    lib_periode              = serializers.CharField(source='code_periode.lib_periode', read_only=True)
    lib_classe               = serializers.CharField(source='code_classe.lib_classe',   read_only=True)
    lib_sp                   = serializers.CharField(source='code_sp.lib_sp',           read_only=True)
    lib_dep                  = serializers.CharField(source='code_dep.lib_dep',         read_only=True)
    lib_faculte              = serializers.CharField(source='code_faculte.lib_faculte', read_only=True)
    class Meta:
        model = RapportAssiduite
        fields = '__all__'


# ── Documents avancés ─────────────────────────────────────────────────────────
class DecisionSerializer(serializers.ModelSerializer):
    nom_etudiant = serializers.CharField(source='mle_etudiant.nom',       read_only=True)
    lib_classe   = serializers.CharField(source='code_classe.lib_classe', read_only=True)
    lib_annee    = serializers.CharField(source='code_annee.lib_annee',   read_only=True)
    class Meta:
        model = Decision
        fields = '__all__'

class DiplomeSerializer(serializers.ModelSerializer):
    nom_etudiant = serializers.CharField(source='mle_etudiant.nom', read_only=True)
    class Meta:
        model = Diplome
        fields = '__all__'

class CarteEtudiantSerializer(serializers.ModelSerializer):
    nom_etudiant = serializers.CharField(source='mle_etudiant.nom', read_only=True)
    class Meta:
        model = CarteEtudiant
        fields = '__all__'

class StageSerializer(serializers.ModelSerializer):
    nom_etudiant = serializers.CharField(source='mle_etudiant.nom', read_only=True)
    class Meta:
        model = Stage
        fields = '__all__'

class LettreAdmissionSerializer(serializers.ModelSerializer):
    nom_etudiant = serializers.CharField(source='mle_etudiant.nom', read_only=True)
    class Meta:
        model = LettreAdmission
        fields = '__all__'

class BadgeAccesSerializer(serializers.ModelSerializer):
    nom_etudiant = serializers.CharField(source='mle_etudiant.nom', read_only=True)
    nom_ens      = serializers.CharField(source='mle_ens.nom_ens',  read_only=True)
    class Meta:
        model = BadgeAcces
        fields = '__all__'

class DocumentGenereSerializer(serializers.ModelSerializer):
    nom_etudiant = serializers.CharField(source='mle_etudiant.nom',       read_only=True)
    lib_classe   = serializers.CharField(source='code_classe.lib_classe', read_only=True)
    lib_annee    = serializers.CharField(source='code_annee.lib_annee',   read_only=True)
    class Meta:
        model = DocumentGenere
        fields = '__all__'


# ── Journal d'audit ───────────────────────────────────────────────────────────
class AuditLogSerializer(serializers.ModelSerializer):
    class Meta:
        model = AuditLog
        fields = '__all__'
        read_only_fields = ['date_action']


# ── Multi-établissement ───────────────────────────────────────────────────────
class NiveauScolaireSerializer(serializers.ModelSerializer):
    class Meta:
        model  = NiveauScolaire
        fields = '__all__'

class CoefficientMatiereSerializer(serializers.ModelSerializer):
    lib_matiere = serializers.CharField(source='code_matiere.lib_matiere', read_only=True)
    class Meta:
        model  = CoefficientMatiere
        fields = '__all__'
        read_only_fields = ['etablissement']

class ClotureNotesSerializer(serializers.ModelSerializer):
    lib_classe  = serializers.CharField(source='code_classe.lib_classe',   read_only=True)
    lib_periode = serializers.CharField(source='code_periode.lib_periode', read_only=True)
    class Meta:
        model  = ClotureNotes
        fields = '__all__'
        read_only_fields = ['etablissement', 'cloturee_le', 'cloturee_par']

class AppelSerializer(serializers.ModelSerializer):
    lib_classe = serializers.CharField(source='code_classe.lib_classe', read_only=True)
    class Meta:
        model  = Appel
        fields = '__all__'
        read_only_fields = ['etablissement', 'fait_par']

class ConfigBulletinSerializer(serializers.ModelSerializer):
    class Meta:
        model  = ConfigBulletin
        fields = '__all__'
