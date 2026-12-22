import { useState, useCallback, useEffect } from 'react';
import api from '../services/api';
import { CrudTable, FormField } from '../components/CrudTable';
import { useApp } from '../context/AppContext';
import { useTr } from '../hooks/useTr';
import { useApi, useMutation } from '../hooks/useApi';
import {
  coursService, matiereService, classeService,
  enseignantService, anneeService,
} from '../services/endpoints';
import { LoadingState, ErrorState } from '../components/ApiState';
import { useEtablissement } from '../hooks/useEtablissement';
import { etabLabels } from '../utils/etabLabels';

// ── Formulaire ────────────────────────────────────────────────────────────────
const PAGE_SIZE = 50;

export function CoursForm({ item, onClose, onSave, labels }) {
  const { t } = useApp();
  const tr = useTr();
  const [f, setF] = useState({
    code_matiere:  item?.code_matiere  || '',
    code_classe:   item?.code_classe   || '',
    mle_ens:       item?.mle_ens       || '',
    semestre:      item?.semestre      || labels.semestres[0]?.value || 'S1',
    code_annee:    item?.code_annee    || '',
    quota_horaire: item?.quota_horaire ?? 20,
    credits:       item?.credits       ?? 0,
    note_elim:     item?.note_elim     ?? '',
    groupes:       item?.groupes       || '',
    ue:            item?.ue            || '',
  });
  const ch = e => setF(prev => ({ ...prev, [e.target.name]: e.target.value }));

  // Supérieur : unités d'enseignement de la classe et du semestre choisis (LMD).
  const [ues, setUes] = useState([]);
  useEffect(() => {
    if (!labels.isSuperieur || !f.code_classe || !f.semestre) { setUes([]); return; }
    api.get('/api/unites-enseignement/', { params: { code_classe: f.code_classe, semestre: f.semestre, page_size: 100 } })
      .then(r => setUes(r.data.results ?? r.data)).catch(() => setUes([]));
  }, [labels.isSuperieur, f.code_classe, f.semestre]);

  const { data: matieres }    = useApi(() => matiereService.list({ page_size: 5000 }));
  const { data: classes }     = useApi(() => classeService.list({ page_size: 5000 }));
  const { data: enseignants } = useApi(() => enseignantService.list({ page_size: 200 }));
  const { data: annees }      = useApi(() => anneeService.list({ page_size: 20 }));

  return (
    <form onSubmit={e => {
      e.preventDefault();
      onSave({ ...f, mle_ens: f.mle_ens || null, note_elim: f.note_elim === '' ? null : f.note_elim, ue: f.ue || null });
    }}>
      <div className="sms-form-row">
        <FormField
          label={t.fields.matiere} name="code_matiere" type="searchable"
          value={f.code_matiere} onChange={ch} required
          options={(matieres || []).map(m => ({
            value: m.code_matiere,
            label: `${m.code_matiere} — ${m.lib_matiere}`,
          }))}
        />
        <FormField
          label={t.fields.classe} name="code_classe" type="searchable"
          value={f.code_classe} onChange={ch} required
          options={(classes || []).map(c => ({
            value: c.code_classe,
            label: c.lib_classe || c.code_classe,
          }))}
        />
      </div>

      <div className="sms-form-row">
        <FormField
          label={t.fields.enseignant} name="mle_ens" type="searchable"
          value={f.mle_ens} onChange={ch}
          options={(enseignants || []).map(e => ({
            value: e.mle_ens,
            label: `${e.nom_ens} ${e.prenom_ens || ''}`.trim(),
          }))}
        />
        {/* Semestre au supérieur ; au primaire et au secondaire, le cours vaut pour l'année. */}
        {labels.isSuperieur && (
          <FormField
            label={labels.semestreLabel} name="semestre" type="select"
            value={f.semestre} onChange={ch} required
            options={labels.semestres}
          />
        )}
      </div>

      <div className="sms-form-row">
        <FormField
          label={t.fields.annee} name="code_annee" type="searchable"
          value={f.code_annee} onChange={ch} required
          options={(annees || []).map(a => ({
            value: a.code_annee,
            label: a.lib_annee || a.code_annee,
          }))}
        />
        <FormField
          label={t.fields.quota} name="quota_horaire" type="number"
          value={f.quota_horaire} onChange={ch} required placeholder="Ex : 30"
        />
        {/* Poids dans la moyenne générale : crédits ECTS au supérieur ; au primaire et
            au secondaire, coefficient de la grille (page Coefficients). */}
        {labels.showCredits && (
          <FormField
            label={t.fields.credits} name="credits" type="number"
            value={f.credits} onChange={ch} placeholder="Ex : 3"
          />
        )}
      </div>
      {!labels.showCredits && (
        <p style={{ fontSize: 11, color: 'var(--text-muted)', margin: '0 0 10px' }}>
          <i className="fas fa-info-circle"></i> {tr('Le coefficient de la matière se règle par niveau et par série dans la page ',
                                                      "The subject's coefficient is set by level and series on the ")}
          <strong>{t.nav.coefficients}</strong>{tr('.', ' page.')}
        </p>
      )}
      {/* Unité d'enseignement — supérieur : ce cours en est un élément constitutif (ECUE) */}
      {labels.isSuperieur && (
        <FormField
          label={tr("Unité d'enseignement (UE)", 'Teaching unit (UE)')} name="ue" type="select"
          value={f.ue} onChange={ch}
          options={ues.map(u => ({ value: u.id, label: `${u.code_ue} — ${u.lib_ue}` }))}
          help={tr("UE de la classe et du semestre (page Unités d'enseignement). Sans UE, le cours forme sa propre unité.",
                   'UE of the class and semester (Teaching units page). Without a UE, the course is a unit on its own.')}
        />
      )}
      {/* Note éliminatoire — supérieur : en dessous, pas de validation par compensation */}
      {labels.isSuperieur && (
        <FormField
          label={tr('Note éliminatoire (/20)', 'Elimination mark (/20)')} name="note_elim" type="number"
          value={f.note_elim} onChange={ch} placeholder={tr('Vide = aucune (ex : 7)', 'Empty = none (e.g. 7)')}
        />
      )}

      {/* Groupes / Amphi — supérieur uniquement */}
      {labels.showGroupes && (
        <FormField
          label={t.fields.groupes}
          name="groupes"
          value={f.groupes}
          onChange={ch}
          placeholder="Ex : GI1, GL1, IA1 — cours en Amphi A"
        />
      )}

      <div className="sms-modal-footer" style={{ padding: '14px 0 0', border: 'none' }}>
        <button type="button" className="sms-btn sms-btn-outline sms-btn-sm" onClick={onClose}>
          {t.common.cancel}
        </button>
        <button type="submit" className="sms-btn sms-btn-primary sms-btn-sm">
          <i className="fas fa-save"></i> {t.common.save}
        </button>
      </div>
    </form>
  );
}

// ── Page ──────────────────────────────────────────────────────────────────────
export default function Cours() {
  const { t, toast, anneeActive, lang } = useApp();
  const tr = useTr();
  const { typeEtab, systeme } = useEtablissement();
  const labels = etabLabels(typeEtab, systeme, lang);

  // Filtre par filière/spécialité (supérieur) ou par classe (secondaire/primaire)
  const [depFilter,    setDepFilter]    = useState('');
  const [spFilter,     setSpFilter]     = useState('');
  const [classeFilter, setClasseFilter] = useState('');
  const [departements, setDepartements] = useState([]);
  const [specialites,  setSpecialites]  = useState([]);
  const [filteredSp,   setFilteredSp]   = useState([]);
  const [classes,      setClasses]      = useState([]);

  useEffect(() => {
    if (labels.isSuperieur) {
      Promise.all([
        api.get('/api/departements/?page_size=100'),
        api.get('/api/specialites/?page_size=200'),
      ]).then(([dR, sR]) => {
        setDepartements(dR.data.results ?? dR.data);
        const sps = sR.data.results ?? sR.data;
        setSpecialites(sps);
        setFilteredSp(sps);
      }).catch(() => {});
    } else {
      api.get('/api/classes/?page_size=5000').then(r => {
        setClasses(r.data.results ?? r.data);
      }).catch(() => {});
    }
  }, [typeEtab]);

  useEffect(() => {
    if (!depFilter) {
      setFilteredSp(specialites);
      setSpFilter('');
    } else {
      const f = specialites.filter(s => {
        const d = typeof s.code_dep === 'object' ? s.code_dep?.code_dep : s.code_dep;
        return d === depFilter;
      });
      setFilteredSp(f);
      if (spFilter && !f.some(s => s.code_sp === spFilter)) setSpFilter('');
    }
  }, [depFilter, specialites]);

  // Défilement infini et recherche côté serveur : tous les cours, pas seulement les premiers.
  const [page,         setPage]         = useState(1);
  const [serverSearch, setServerSearch] = useState('');
  useEffect(() => { setPage(1); }, [anneeActive, depFilter, spFilter, classeFilter, serverSearch]);
  const { data, count, loading, error, reload } = useApi(
    () => coursService.list({
      page_size: PAGE_SIZE * page, page: 1,
      ...(anneeActive    ? { code_annee:  anneeActive.code_annee } : {}),
      ...(depFilter      ? { code_dep:    depFilter   } : {}),
      ...(spFilter       ? { code_sp:     spFilter    } : {}),
      ...(classeFilter   ? { code_classe: classeFilter} : {}),
      ...(serverSearch   ? { search:      serverSearch } : {}),
    }),
    [anneeActive, depFilter, spFilter, classeFilter, page, serverSearch]
  );
  const { mutate: create } = useMutation(useCallback(d => coursService.create(d), []));
  const { mutate: update } = useMutation(useCallback(d => coursService.update(d.id, d), []));
  const { mutate: remove } = useMutation(useCallback(d => coursService.delete(d.id), []));

  const COLS = [
    { key: 'mat', label: t.common.colCode,    render: r => r.code_matiere?.code_matiere || r.code_matiere },
    { key: 'lib', label: t.fields.matiere,     bold: true, render: r => r.lib_matiere || '—' },
    { key: 'cls', label: t.fields.classe,      render: r => r.lib_classe || r.code_classe },
    { key: 'ens', label: t.fields.enseignant,  render: r => r.nom_ens || '—' },
    ...(labels.isSuperieur ? [{ key: 'sem', label: labels.semestreLabel, searchValue: r => r.semestre, render: r => (
      <span className="sms-badge badge-info">{r.semestre || '—'}</span>
    )}, { key: 'ue', label: 'UE', searchValue: r => `${r.code_ue || ''} ${r.lib_ue || ''}`,
          render: r => r.lib_ue ? <span title={r.code_ue}>{r.lib_ue}</span> : <span style={{ color: 'var(--text-muted)' }}>—</span> }] : []),
    { key: 'ann', label: t.common.colYear,     render: r => r.lib_annee || r.code_annee || '—' },
    { key: 'qh',  label: t.pages.courses.quotaCol, render: r => r.quota_horaire ?? '—' },
    // Poids : crédits et note éliminatoire (supérieur) ; coefficients dans Paramétrage
    ...(labels.showCredits ? [{
      key: 'cr', label: t.fields.credits, render: r => r.credits ?? '—',
    }, {
      key: 'elim', label: tr('Note élim.', 'Elim. mark'), render: r => r.note_elim ?? '—',
    }] : []),
    // Groupes amphi — supérieur uniquement
    ...(labels.showGroupes ? [{
      key: 'grp', label: t.pages.courses.groupesCol, searchValue: r => r.groupes || '',
      render: r => r.groupes
        ? <span style={{ fontSize:11, color:'var(--warning)', fontStyle:'italic' }}>
            <i className="fas fa-users" style={{ marginRight:4 }}></i>{r.groupes}
          </span>
        : <span style={{ color:'var(--text-muted)' }}>—</span>,
    }] : []),
  ];

  // ── Filtres conditionnels ──────────────────────────────────────────────────
  const filtersNode = labels.isSuperieur ? (
    <div className="flex gap-2 items-center" style={{ flexWrap: 'wrap' }}>
      <select className="sms-input" style={{ height: 34, minWidth: 180, fontSize: 12 }}
        value={depFilter} onChange={e => setDepFilter(e.target.value)}>
        <option value="">{t.common.allDepts}</option>
        {departements.map(d => <option key={d.code_dep} value={d.code_dep}>{d.lib_dep}</option>)}
      </select>
      <select className="sms-input" style={{ height: 34, minWidth: 180, fontSize: 12 }}
        value={spFilter} onChange={e => setSpFilter(e.target.value)} disabled={!depFilter}>
        <option value="">{t.common.allSp}</option>
        {filteredSp.map(s => <option key={s.code_sp} value={s.code_sp}>{s.lib_sp}</option>)}
      </select>
      {(depFilter || spFilter) && (
        <button className="sms-btn-icon" onClick={() => { setDepFilter(''); setSpFilter(''); }} title={t.common.reset}>
          <i className="fas fa-times"></i>
        </button>
      )}
    </div>
  ) : (
    <div className="flex gap-2 items-center" style={{ flexWrap: 'wrap' }}>
      <select className="sms-input" style={{ height: 34, minWidth: 200, fontSize: 12 }}
        value={classeFilter} onChange={e => setClasseFilter(e.target.value)}>
        <option value="">{t.common.allClasses || 'Toutes les classes'}</option>
        {classes.map(c => <option key={c.code_classe} value={c.code_classe}>{c.lib_classe}</option>)}
      </select>
      {classeFilter && (
        <button className="sms-btn-icon" onClick={() => setClasseFilter('')} title={t.common.reset}>
          <i className="fas fa-times"></i>
        </button>
      )}
    </div>
  );

  if (loading) return <LoadingState />;
  if (error)   return <ErrorState message={error} onRetry={reload} />;

  return (
    <CrudTable
      title={t.pages.courses.title}
      subtitle={t.pages.courses.subtitle}
      icon="fas fa-book-open"
      columns={COLS}
      data={data || []}
      totalCount={count} serverSide serverPage={page}
      serverPages={Math.max(1, Math.ceil((count || 0) / PAGE_SIZE))}
      onServerPage={setPage} onServerSearch={setServerSearch}
      addLabel={t.pages.courses.addLabel}
      filters={filtersNode}
      onAdd={async d => {
        try { await create(d); toast.success(t.toast.added); reload(); }
        catch (e) { toast.error(e.message); }
      }}
      onEdit={async d => {
        try { await update(d); toast.success(t.toast.updated); reload(); }
        catch (e) { toast.error(e.message); }
      }}
      onDelete={async d => {
        try { await remove(d); toast.success(t.toast.deleted); reload(); }
        catch (e) { toast.error(e.message); }
      }}
      renderForm={p => <CoursForm {...p} labels={labels} />}
    />
  );
}
