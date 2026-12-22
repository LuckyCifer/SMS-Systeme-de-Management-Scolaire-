import { useState, useCallback, useEffect } from 'react';
import { CrudTable, FormField } from '../components/CrudTable';
import { useApp } from '../context/AppContext';
import { useApi, useMutation } from '../hooks/useApi';
import { utilisateurService, etudiantService } from '../services/endpoints';
import AutocompleteField from '../components/AutocompleteField';
import { LoadingState, ErrorState } from '../components/ApiState';
import { useEtablissement } from '../hooks/useEtablissement';
import { etabLabels } from '../utils/etabLabels';
import { useTr } from '../hooks/useTr';

// Défilement infini : tranches de 50 comptes, recherche faite par le serveur.
const PAGE_SIZE = 50;

const R_STYLE = {
  SUPER_ADMIN:'badge-purple', ADMIN:'badge-danger', SCOLARITE:'badge-info', ENSEIGNANT:'badge-success',
  ETUDIANT:'badge-secondary', COMPTABLE:'badge-warning', DIRECTION:'badge-primary',
  CENSEUR:'badge-info', SURVEILLANT_GENERAL:'badge-warning', APEE:'badge-purple',
};

// Un compte appartient toujours à l'école connectée (le serveur l'impose) ; son type
// d'établissement s'en déduit. Un SUPER_ADMIN n'appartient à aucune école.
function Form({ item, onClose, onSave, typeEtab, nomEcole }) {
  const { t, lang } = useApp();
  const tr = useTr();
  const [f, setF] = useState({
    login:    item?.login    || '',
    passwd:   '',
    role:     item?.role     || '',
    nom_user: item?.nom_user || '',
    mle_etudiant: item?.mle_etudiant || '',
  });
  const ch = e => setF({ ...f, [e.target.name]: e.target.value });
  const isSuperAdmin = f.role === 'SUPER_ADMIN';
  const formLabels = etabLabels(item?.type_etab || typeEtab, 'FRANCOPHONE', lang);
  const ROLES = [
    { value:'SUPER_ADMIN', label: 'Super Administrateur' },
    { value:'ADMIN',       label: t.roles.admin },
    { value:'SCOLARITE',   label: t.roles.scolarite },
    { value:'ENSEIGNANT',  label: t.roles.enseignant },
    { value:'ETUDIANT',    label: formLabels.studentLabel },
    { value:'COMPTABLE',   label: t.roles.comptable },
    { value:'DIRECTION',   label: 'Direction' },
    { value:'CENSEUR',             label: t.roles.censeur },
    { value:'SURVEILLANT_GENERAL', label: t.roles.surveillantGeneral },
    { value:'APEE',                label: t.roles.apee },
  ];
  return (
    <form onSubmit={e => {
      e.preventDefault();
      // La fiche n'est envoyée que pour un compte élève (le serveur délie les autres rôles).
      const { mle_etudiant, ...reste } = f;
      onSave(f.role === 'ETUDIANT' ? { ...reste, mle_etudiant: mle_etudiant || '' } : reste);
    }}>
      <FormField label={t.fields.nomComplet} name="nom_user" value={f.nom_user} onChange={ch} required placeholder="Ex : Jean Dupont" />
      <div className="sms-form-row">
        <FormField label={t.fields.identifiant} name="login"  value={f.login}  onChange={ch} required placeholder="Ex : j.dupont" disabled={!!item} />
        <FormField label={item ? t.fields.mdpOpt : t.fields.mdp} name="passwd" type="password" value={f.passwd} onChange={ch} required={!item} placeholder="••••••••" />
      </div>
      <div className="sms-form-row">
        <FormField label={t.fields.role} name="role" type="select" value={f.role} onChange={ch} options={ROLES} required />
        {!isSuperAdmin && (
          <div style={{ fontSize: 11, color: 'var(--text-muted)', alignSelf: 'flex-end', paddingBottom: 8 }}>
            <i className="fas fa-school" style={{ marginRight: 5 }}></i>
            {tr('École', 'School')} : {item?.lib_etablissement || nomEcole || '—'}
          </div>
        )}
        {isSuperAdmin && (
          <div style={{ fontSize: 11, color: 'var(--text-muted)', alignSelf: 'flex-end', paddingBottom: 8 }}>
            <i className="fas fa-shield-alt" style={{ marginRight: 5, color: '#c4b5fd' }}></i>
            {t.pages.users.allTypesAccess}
          </div>
        )}
      </div>
      {/* Compte élève : relié à sa fiche, sans quoi il ne voit aucune donnée. */}
      {f.role === 'ETUDIANT' && (
        <>
          <AutocompleteField
            label={tr("Fiche de l'élève", "Pupil's record")} name="mle_etudiant" value={f.mle_etudiant} onChange={ch}
            service={etudiantService} required
            labelFn={e => `${(e.nom || '').toUpperCase()} ${e.prenom || ''} — ${e.mle_etudiant}`}
            valueFn={e => e.mle_etudiant}
            initialLabel={item?.mle_etudiant ? `${item.nom_eleve || ''} — ${item.mle_etudiant}` : ''}
            placeholder={tr('Nom ou matricule…', 'Name or registration number…')} />
          <small style={{ display:'block', marginTop:-6, marginBottom:8, fontSize:11, color:'var(--text-muted)' }}>
            {tr("Le compte ne voit que les notes, absences et paiements de cet élève.",
                "The account only sees this pupil's grades, absences and payments.")}
          </small>
        </>
      )}
      <div className="sms-modal-footer" style={{ padding:'14px 0 0', border:'none' }}>
        <button type="button" className="sms-btn sms-btn-outline sms-btn-sm" onClick={onClose}>{t.common.cancel}</button>
        <button type="submit"  className="sms-btn sms-btn-primary sms-btn-sm"><i className="fas fa-save"></i> {t.common.save}</button>
      </div>
    </form>
  );
}

export default function Users() {
  const { t, toast, lang } = useApp();
  const tr = useTr();
  const { typeEtab, etab } = useEtablissement();
  const [page,         setPage]         = useState(1);
  const [serverSearch, setServerSearch] = useState('');
  useEffect(() => { setPage(1); }, [serverSearch]);
  const { data, count, loading, error, reload } = useApi(
    () => utilisateurService.list({
      page_size: PAGE_SIZE * page, page: 1,
      ...(serverSearch ? { search: serverSearch } : {}),
    }),
    [page, serverSearch]
  );
  const { mutate: create } = useMutation(useCallback((d) => utilisateurService.create(d), []));
  const { mutate: update } = useMutation(useCallback((d) => utilisateurService.update(d.login, d), []));
  const { mutate: remove } = useMutation(useCallback((d) => utilisateurService.delete(d.login), []));

  // Le rôle ETUDIANT se traduit par le libellé du TYPE D'ÉTABLISSEMENT DE CE COMPTE (pas
  // celui de l'établissement actuellement connecté) — un SUPER_ADMIN peut lister des
  // comptes de plusieurs établissements de types différents dans le même tableau.
  const ROLE_LABELS = {
    SUPER_ADMIN: 'Super Administrateur', ADMIN: t.roles.admin, SCOLARITE: t.roles.scolarite,
    ENSEIGNANT: t.roles.enseignant, COMPTABLE: t.roles.comptable, DIRECTION: 'Direction',
    CENSEUR: t.roles.censeur, SURVEILLANT_GENERAL: t.roles.surveillantGeneral, APEE: t.roles.apee,
  };
  const roleLabel = r => r.role === 'ETUDIANT'
    ? etabLabels(r.type_etab || typeEtab, 'FRANCOPHONE', lang).studentLabel
    : (ROLE_LABELS[r.role] || r.role || '—');

  const COLS = [
    { key:'av', label:'', render: r => (
      <div className="sms-avatar" style={{ width:28, height:28, fontSize:10 }}>
        {(r.nom_user||r.login).slice(0,2).toUpperCase()}
      </div>
    )},
    { accessor:'login',    label: t.fields.identifiant, bold:true },
    { accessor:'nom_user', label: t.fields.nomComplet },
    { key:'role', label: t.fields.role, searchValue: r => r.role || '', render: r => (
      <span className={`sms-badge ${R_STYLE[r.role]||'badge-secondary'}`}>{roleLabel(r)}</span>
    )},
    { key:'eleve', label: tr('Élève relié', 'Linked pupil'),
      searchValue: r => `${r.nom_eleve || ''} ${r.mle_etudiant || ''}`,
      render: r => r.role !== 'ETUDIANT' ? <span style={{ color:'var(--text-muted)' }}>—</span>
        : r.mle_etudiant
          ? <span style={{ fontSize:11 }}>{r.nom_eleve} <span style={{ color:'var(--text-muted)' }}>({r.mle_etudiant})</span></span>
          : <span className="sms-badge badge-warning" title={tr("Ce compte ne voit aucune donnée tant qu'il n'est pas relié à une fiche.",
                "This account sees no data until it is linked to a record.")}>
              <i className="fas fa-exclamation-triangle" style={{ marginRight:4 }}></i>{tr('Non relié', 'Not linked')}
            </span>
    },
    { key:'ecole', label: tr('École', 'School'), searchValue: r => r.lib_etablissement || '',
      render: r => r.lib_etablissement
        ? <span style={{ fontSize:11 }}>{r.lib_etablissement}</span>
        : <span style={{ fontSize:10, color:'var(--text-muted)', fontStyle:'italic' }}>{tr('Toutes', 'All')}</span>
    },
  ];

  if (loading && !data) return <LoadingState />;
  if (error && !data) return <ErrorState message={error} onRetry={reload} />;

  return (
    <CrudTable
      title={t.pages.users.title} subtitle={t.pages.users.subtitle}
      icon="fas fa-users-cog" columns={COLS} data={data || []} addLabel={t.common.add}
      totalCount={count}
      serverSide serverPage={page}
      serverPages={Math.max(1, Math.ceil((count || 0) / PAGE_SIZE))}
      onServerPage={setPage} onServerSearch={setServerSearch}
      rowKey="login"
      onAdd={async (d) => { try { await create(d); toast.success(t.toast.saved); reload(); } catch (e) { toast.error(e.message); } }}
      onEdit={async (d) => { try { await update(d); toast.success(t.toast.updated); reload(); } catch (e) { toast.error(e.message); } }}
      onDelete={async (d) => { try { await remove(d); toast.success(t.toast.deleted); reload(); } catch (e) { toast.error(e.message); } }}
      renderForm={p => <Form {...p} typeEtab={typeEtab} nomEcole={etab?.lib_etab} />}
    />
  );
}
