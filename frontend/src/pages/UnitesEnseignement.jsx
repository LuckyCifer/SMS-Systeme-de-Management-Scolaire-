/**
 * pages/UnitesEnseignement.jsx — Supérieur (LMD) : unités d'enseignement d'une classe.
 *
 * Une UE regroupe, pour une classe et un semestre, des éléments constitutifs (ECUE) : les
 * cours qui la désignent (champ « Unité d'enseignement » de la page Cours). Ses crédits sont
 * la somme de ceux de ses ECUE, pour l'année active du bandeau. Moyennes, validation et
 * capitalisation : backend api/notes.py (releve_lmd), affichées sur le relevé de notes.
 */
import { useState, useEffect, useCallback } from 'react';
import api from '../services/api';
import { CrudTable, FormField } from '../components/CrudTable';
import SearchableSelect from '../components/SearchableSelect';
import { useApp } from '../context/AppContext';
import { useTr } from '../hooks/useTr';

const SEMESTRES = [{ value: 'S1', label: 'Semestre 1' }, { value: 'S2', label: 'Semestre 2' }];
const erreurApi = err => {
  const d = err.response?.data;
  return d?.detail || d?.error || (d && typeof d === 'object' ? Object.values(d).flat().join(' ') : err.message);
};

function Form({ item, onClose, onSave, classes, classeDefaut, semestreDefaut }) {
  const { t } = useApp();
  const tr = useTr();
  const [f, setF] = useState({
    code_classe: item?.code_classe || classeDefaut || '',
    semestre:    item?.semestre    || semestreDefaut || 'S1',
    code_ue:     item?.code_ue     || '',
    lib_ue:      item?.lib_ue      || '',
    ordre:       item?.ordre       ?? 0,
  });
  const ch = e => setF(p => ({ ...p, [e.target.name]: e.target.value }));
  return (
    <form onSubmit={e => { e.preventDefault(); onSave({ ...f, id: item?.id }); }}>
      <div className="sms-form-row">
        <FormField label={`${t.fields.classe} *`} name="code_classe" type="searchable" value={f.code_classe} onChange={ch} required
          options={classes.map(c => ({ value: c.code_classe, label: c.lib_classe || c.code_classe }))} />
        <FormField label={tr('Semestre', 'Semester')} name="semestre" type="select" value={f.semestre} onChange={ch} required
          options={SEMESTRES.map(s => ({ ...s, label: tr(s.label, s.label.replace('Semestre', 'Semester')) }))} />
      </div>
      <div className="sms-form-row">
        <FormField label={`${tr('Code', 'Code')} *`} name="code_ue" value={f.code_ue} onChange={ch} required placeholder="Ex : IGL231" />
        <FormField label={`${t.fields.libelle} *`} name="lib_ue" value={f.lib_ue} onChange={ch} required
          placeholder={tr('Ex : Outils mathématiques III', 'E.g. Mathematical tools III')} />
        <FormField label={tr('Ordre sur le relevé', 'Order on the transcript')} name="ordre" type="number" value={f.ordre} onChange={ch} />
      </div>
      <p style={{ fontSize: 11, color: 'var(--text-muted)', margin: '0 0 10px' }}>
        <i className="fas fa-info-circle"></i> {tr("Les éléments constitutifs (ECUE) se rattachent à l'UE depuis la page Cours ; les crédits de l'UE sont la somme des leurs.",
                                                    'Course components (ECUE) are linked to the UE from the Courses page; the UE credits are the sum of theirs.')}
      </p>
      <div className="sms-modal-footer" style={{ padding: '14px 0 0', border: 'none' }}>
        <button type="button" className="sms-btn sms-btn-outline sms-btn-sm" onClick={onClose}>{t.common.cancel}</button>
        <button type="submit" className="sms-btn sms-btn-primary sms-btn-sm"><i className="fas fa-save"></i> {t.common.save}</button>
      </div>
    </form>
  );
}

export default function UnitesEnseignement() {
  const { t, toast, anneeActive } = useApp();
  const tr = useTr();
  const [classes, setClasses] = useState([]);
  const [classe, setClasse]   = useState('');
  const [semestre, setSemestre] = useState('');
  const [ues, setUes]         = useState([]);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    api.get('/api/classes/', { params: { page_size: 1000 } }).then(r => setClasses(r.data.results ?? r.data)).catch(() => {});
  }, []);

  const charger = useCallback(() => {
    if (!classe) { setUes([]); return; }
    setLoading(true);
    api.get('/api/unites-enseignement/', { params: { code_classe: classe, ...(semestre ? { semestre } : {}),
                                                     code_annee: anneeActive?.code_annee, page_size: 200 } })
      .then(r => setUes(r.data.results ?? r.data)).catch(() => setUes([])).finally(() => setLoading(false));
  }, [classe, semestre, anneeActive?.code_annee]);
  useEffect(() => { charger(); }, [charger]);

  const enregistrer = async (d, message) => {
    try {
      const { id, ...corps } = d;
      if (id) await api.put(`/api/unites-enseignement/${id}/`, corps);
      else await api.post('/api/unites-enseignement/', corps);
      toast.success(message);
      charger();
    } catch (err) { toast.error(erreurApi(err)); }
  };

  const COLS = [
    { accessor: 'code_ue', label: tr('Code', 'Code'), bold: true },
    { accessor: 'lib_ue',  label: t.fields.libelle },
    { key: 'sem', label: tr('Semestre', 'Semester'), searchValue: r => r.semestre,
      render: r => <span className="sms-badge badge-info">{r.semestre}</span> },
    { key: 'ecues', label: 'ECUE', render: r => r.nb_ecues },
    { key: 'credits', label: tr('Crédits', 'Credits'), render: r => r.credits },
  ];
  const totaux = ['S1', 'S2'].map(s => [s, ues.filter(u => u.semestre === s).reduce((n, u) => n + (u.credits || 0), 0)]);

  return (
    <CrudTable
      title={tr("Unités d'enseignement", 'Teaching units')}
      subtitle={tr('UE de chaque classe et de chaque semestre, avec leurs éléments constitutifs (ECUE) et leurs crédits',
                   'Teaching units of each class and semester, with their course components (ECUE) and credits')}
      icon="fas fa-layer-group" columns={COLS} data={ues} loading={loading} rowKey="id"
      addLabel={t.common.add}
      filters={
        <div style={{ display: 'flex', gap: 10, alignItems: 'flex-end', flexWrap: 'wrap' }}>
          <div style={{ minWidth: 280 }}>
            <SearchableSelect label={t.fields.classe} name="classe" value={classe} onChange={e => setClasse(e.target.value)}
              placeholder={tr('Choisir une classe', 'Choose a class')}
              options={classes.map(c => ({ value: c.code_classe, label: c.lib_classe || c.code_classe }))} />
          </div>
          <select className="sms-input" style={{ height: 36, minWidth: 150 }} value={semestre} onChange={e => setSemestre(e.target.value)}>
            <option value="">{tr('Les deux semestres', 'Both semesters')}</option>
            {SEMESTRES.map(s => <option key={s.value} value={s.value}>{tr(s.label, s.label.replace('Semestre', 'Semester'))}</option>)}
          </select>
          {classe && (
            <span style={{ fontSize: 12, color: 'var(--text-muted)' }}>
              {totaux.map(([s, n]) => `${s} : ${n} / 30 ${tr('crédits', 'credits')}`).join(' · ')}
              {anneeActive?.code_annee ? ` (${anneeActive.code_annee})` : ''}
            </span>
          )}
        </div>
      }
      onAdd={d => enregistrer(d, t.toast.added)}
      onEdit={d => enregistrer(d, t.toast.updated)}
      onDelete={async d => {
        try { await api.delete(`/api/unites-enseignement/${d.id}/`); toast.success(t.toast.deleted); charger(); }
        catch (err) { toast.error(erreurApi(err)); }
      }}
      renderForm={p => <Form {...p} classes={classes} classeDefaut={classe} semestreDefaut={semestre} />}
    />
  );
}
