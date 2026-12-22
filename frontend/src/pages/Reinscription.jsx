/**
 * pages/Reinscription.jsx — Assistant de réinscription d'une année scolaire sur la suivante.
 *
 * 1. Le serveur propose une classe d'arrivée à chaque élève de l'année d'origine, d'après
 *    sa décision de fin d'année (admis → niveau suivant, redoublant → même classe ; exclus,
 *    fins de cycle et élèves sans décision ne sont pas cochés).
 * 2. Le personnel ajuste : décoche les départs, change une classe d'arrivée, une classe
 *    entière d'un coup, et fixe le tarif de réinscription de chaque niveau pour l'année.
 * 3. La validation crée toutes les inscriptions et une facture par élève (tarif non nul).
 * Logique et contrôles côté serveur : backend/api/reinscription.py.
 */
import { useState, useEffect, useMemo } from 'react';
import { createPortal } from 'react-dom';
import api from '../services/api';
import { useApp } from '../context/AppContext';
import { useTr } from '../hooks/useTr';
import { useEtablissement } from '../hooks/useEtablissement';
import { LoadingState } from '../components/ApiState';

const fcfa = n => `${Number(n || 0).toLocaleString('fr-FR')} FCFA`;
const sansAccents = s => String(s ?? '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase();
const erreurApi = (err, t) => err.response?.data?.detail || err.response?.data?.error || t.errors.saving;

const MOTIFS = {
  ADMIS:         { badge: 'badge-success',   fr: 'Admis : niveau suivant',            en: 'Passed: next level' },
  REDOUBLE:      { badge: 'badge-warning',   fr: 'Redouble : même classe',            en: 'Repeats: same class' },
  EXCLU:         { badge: 'badge-danger',    fr: 'Exclu : pas de réinscription',      en: 'Excluded: not re-enrolled' },
  FIN_CYCLE:     { badge: 'badge-info',      fr: "Fin de cycle : quitte l'école",     en: 'End of cycle: leaves the school' },
  SANS_DECISION: { badge: 'badge-secondary', fr: 'Sans décision : à vérifier',        en: 'No decision: to be checked' },
  DEJA_INSCRIT:  { badge: 'badge-info',      fr: 'Déjà inscrit',                      en: 'Already enrolled' },
};
const RESULTATS = {
  ADMIS: ['Admis', 'Passed'], REDOUBLE: ['Redoublant', 'Repeats'], AJOURNE: ['Ajourné', 'Failed'],
  EXCLU: ['Exclu', 'Excluded'], EN_ATTENTE: ['En attente', 'Pending'],
};

export default function Reinscription() {
  const { t, toast, annees, anneeActive } = useApp();
  const tr = useTr();
  // Élève(s) avant le bac, étudiant(s) au supérieur.
  const sup = useEtablissement().typeEtab === 'SUPERIEUR';
  const el = (pre, post) => sup ? post : pre;
  const [source, setSource] = useState('');
  const [cible,  setCible]  = useState('');
  const [data,   setData]   = useState(null);
  const [loading, setLoading] = useState(false);
  const [erreur,  setErreur]  = useState('');
  const [lignes,  setLignes]  = useState({});    // mle → { coche, classe }
  const [tarifs,  setTarifs]  = useState({});    // clé de niveau → montant
  const [ouverts, setOuverts] = useState({});    // classes d'origine dépliées
  const [recherche, setRecherche] = useState('');
  const [confirmer, setConfirmer] = useState(false);
  const [saving,  setSaving]  = useState(false);

  // Années : origine = année active par défaut, cible = première année suivante non clôturée.
  const triees = useMemo(() => [...(annees || [])].sort((a, b) => a.code_annee.localeCompare(b.code_annee)), [annees]);
  const cibles = source ? triees.filter(a => a.code_annee > source && a.statut !== 'CLOTUREE') : [];
  useEffect(() => {
    if (!source && triees.length) setSource(anneeActive?.code_annee || triees[triees.length - 1].code_annee);
  }, [triees, anneeActive, source]);
  useEffect(() => {
    if (!cibles.some(a => a.code_annee === cible)) setCible(cibles[0]?.code_annee || '');
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [source, triees]);

  // Rechargé quand les années changent, et après une validation (version + 1).
  const [version, setVersion] = useState(0);
  const coupleValide = cibles.some(a => a.code_annee === cible);
  useEffect(() => {
    setErreur('');
    if (!coupleValide) { setData(null); return undefined; }
    let actif = true;   // ignore la réponse d'un couple d'années qui n'est plus affiché
    setLoading(true);
    api.get('/api/inscriptions/reinscription/', { params: { annee_source: source, annee_cible: cible } })
      .then(r => {
        if (!actif) return;
        setData(r.data);
        const l = {};
        r.data.groupes.forEach(g => g.eleves.forEach(e => { l[e.mle_etudiant] = { coche: e.coche, classe: e.proposition || '' }; }));
        setLignes(l);
        setTarifs(Object.fromEntries(r.data.tarifs.map(x => [x.niveau, x.montant])));
      })
      .catch(err => { if (actif) { setData(null); setErreur(erreurApi(err, t)); } })
      .finally(() => { if (actif) setLoading(false); });
    return () => { actif = false; };
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [source, cible, coupleValide, version]);

  const classes = useMemo(() => Object.fromEntries((data?.classes || []).map(c => [c.code_classe, c])), [data]);
  const tarifDe = code => Number(tarifs[classes[code]?.niveau] || 0);
  const modifiable = e => e.motif !== 'DEJA_INSCRIT';
  const retenue = e => modifiable(e) && lignes[e.mle_etudiant]?.coche && lignes[e.mle_etudiant]?.classe;

  // Bilan : élèves retenus, factures, montant, classes au-delà de leur effectif maximal.
  const bilan = useMemo(() => {
    const b = { eleves: 0, factures: 0, montant: 0, effectifs: {} };
    (data?.groupes || []).forEach(g => g.eleves.forEach(e => {
      if (!retenue(e)) return;
      const code = lignes[e.mle_etudiant].classe;
      const m = tarifDe(code);
      b.eleves += 1; b.montant += m; if (m) b.factures += 1;
      b.effectifs[code] = (b.effectifs[code] || 0) + 1;
    }));
    b.surcharges = Object.entries(b.effectifs)
      .map(([code, n]) => ({ ...classes[code], total: n + (classes[code]?.effectif || 0) }))
      .filter(c => c.eff_max && c.total > c.eff_max);
    return b;
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [data, lignes, tarifs, classes]);

  const filtre = e => !recherche || sansAccents(`${e.mle_etudiant} ${e.nom} ${e.prenom}`).includes(sansAccents(recherche));
  const groupes = (data?.groupes || []).map(g => ({ ...g, visibles: g.eleves.filter(filtre) })).filter(g => g.visibles.length);

  const majLigne = (mle, champs) => setLignes(l => ({ ...l, [mle]: { ...l[mle], ...champs } }));
  const majGroupe = (g, champs) => setLignes(l => {
    const n = { ...l };
    g.visibles.filter(modifiable).forEach(e => { n[e.mle_etudiant] = { ...n[e.mle_etudiant], ...champs }; });
    return n;
  });

  const valider = async () => {
    setSaving(true);
    const choisies = [];
    data.groupes.forEach(g => g.eleves.forEach(e => {
      if (retenue(e)) choisies.push({ mle_etudiant: e.mle_etudiant, code_classe: lignes[e.mle_etudiant].classe });
    }));
    try {
      const r = await api.post('/api/inscriptions/reinscrire/', {
        annee_source: source, annee_cible: cible, lignes: choisies,
        tarifs: Object.fromEntries(Object.entries(tarifs).map(([k, v]) => [k, Number(v || 0)])),
      });
      toast.success(tr(`${r.data.inscrits} ${el('élève(s)', 'étudiant(s)')} réinscrit(s), ${r.data.factures} facture(s) émise(s) pour ${fcfa(r.data.montant_total)}.`,
                       `${r.data.inscrits} student(s) re-enrolled, ${r.data.factures} invoice(s) issued for ${fcfa(r.data.montant_total)}.`));
      setConfirmer(false);
      setVersion(v => v + 1);
    } catch (err) {
      toast.error(erreurApi(err, t));
    } finally {
      setSaving(false);
    }
  };

  const optionsClasses = (data?.classes || []).map(c => <option key={c.code_classe} value={c.code_classe}>{c.lib_classe}</option>);

  return (
    <div>
      <div className="page-header">
        <div>
          <h1 className="page-title"><i className="fas fa-user-graduate text-green" style={{ marginRight: 10, fontSize: 22 }}></i>{tr('Réinscriptions', 'Re-enrolment')}</h1>
          <p className="page-subtitle">{tr(`Passage des ${el('élèves', 'étudiants')} d'une année à la suivante, avec facturation des frais de réinscription`,
                                           'Moving students from one year to the next, with re-enrolment fees invoiced')}</p>
        </div>
      </div>

      {/* Années */}
      <div className="sms-card" style={{ padding: '14px 18px', marginBottom: 16, display: 'flex', gap: 12, flexWrap: 'wrap', alignItems: 'flex-end' }}>
        <div style={{ minWidth: 200 }}>
          <label className="sms-label">{tr("Année d'origine", 'From year')}</label>
          <select className="sms-input" value={source} onChange={e => setSource(e.target.value)}>
            {triees.map(a => <option key={a.code_annee} value={a.code_annee}>{a.lib_annee || a.code_annee}</option>)}
          </select>
        </div>
        <i className="fas fa-arrow-right" style={{ marginBottom: 12, color: 'var(--text-muted)' }}></i>
        <div style={{ minWidth: 200 }}>
          <label className="sms-label">{tr('Année de réinscription', 'Re-enrolment year')}</label>
          <select className="sms-input" value={cible} onChange={e => setCible(e.target.value)} disabled={!cibles.length}>
            {cibles.map(a => <option key={a.code_annee} value={a.code_annee}>{a.lib_annee || a.code_annee}</option>)}
          </select>
        </div>
      </div>

      {source && !cibles.length && (
        <div className="sms-card" style={{ padding: 24, color: 'var(--warning)' }}>
          <i className="fas fa-info-circle"></i>{' '}
          {tr(`Aucune année ouverte après ${source}. Le super administrateur la crée dans Paramétrage (« Passage d'année »).`,
              `No open year after ${source}. The super administrator creates it in Settings ("Year transition").`)}
        </div>
      )}
      {erreur && <div className="sms-card" style={{ padding: 24, color: 'var(--danger)' }}>{erreur}</div>}
      {loading && <LoadingState />}

      {data && !loading && (
        <>
          {/* Tarifs */}
          <div className="sms-card" style={{ marginBottom: 16 }}>
            <div className="sms-card-header">
              <span className="sms-card-title"><i className="fas fa-coins"></i> {tr(`Frais de réinscription ${cible}`, `Re-enrolment fees ${cible}`)}</span>
            </div>
            <div style={{ padding: '12px 18px' }}>
              <p style={{ fontSize: 12, color: 'var(--text-muted)', marginTop: 0 }}>
                {tr("Montant par niveau d'arrivée. Les montants non encore enregistrés reprennent ceux de l'année précédente ; modifiez-les si le tarif change. Ils sont enregistrés à la validation, et chaque facture garde le montant appliqué.",
                    "Amount per destination level. Amounts not yet saved are taken from the previous year; change them if the fee changes. They are saved on validation, and each invoice keeps the amount applied.")}
              </p>
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(190px, 1fr))', gap: 10 }}>
                {data.tarifs.map(x => (
                  <div key={x.niveau}>
                    <label className="sms-label">
                      {x.lib_niveau}{!x.enregistre && <span style={{ color: 'var(--warning)', marginLeft: 4 }} title={tr('Non enregistré pour cette année', 'Not saved for this year')}>*</span>}
                    </label>
                    <input type="number" min="0" step="500" className="sms-input" value={tarifs[x.niveau] ?? 0}
                      onChange={e => setTarifs(s => ({ ...s, [x.niveau]: e.target.value }))} />
                  </div>
                ))}
              </div>
            </div>
          </div>

          {/* Bilan et validation */}
          <div className="sms-card" style={{ padding: '14px 18px', marginBottom: 16, display: 'flex', gap: 16, flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between' }}>
            <div style={{ fontSize: 13 }}>
              <strong>{bilan.eleves}</strong> {tr(`${el('élève(s)', 'étudiant(s)')} à réinscrire`, 'student(s) to re-enrol')} ·{' '}
              <strong>{bilan.factures}</strong> {tr('facture(s)', 'invoice(s)')} · <strong>{fcfa(bilan.montant)}</strong>
              {bilan.surcharges.length > 0 && (
                <div style={{ color: 'var(--warning)', fontSize: 12, marginTop: 4 }}>
                  <i className="fas fa-exclamation-triangle"></i>{' '}
                  {tr('Effectif maximal dépassé : ', 'Maximum size exceeded: ')}
                  {bilan.surcharges.map(c => `${c.lib_classe} (${c.total}/${c.eff_max})`).join(', ')}
                </div>
              )}
            </div>
            <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
              <div className="sms-search" style={{ minWidth: 240 }}>
                <i className="fas fa-search"></i>
                <input type="text" value={recherche} onChange={e => setRecherche(e.target.value)}
                  placeholder={tr(`Rechercher un ${el('élève', 'étudiant')}…`, 'Search for a student…')} />
              </div>
              <button className="sms-btn sms-btn-primary sms-btn-sm" disabled={!bilan.eleves} onClick={() => setConfirmer(true)}>
                <i className="fas fa-check"></i> {tr('Valider la réinscription', 'Confirm re-enrolment')}
              </button>
            </div>
          </div>

          {!groupes.length && (
            <div className="sms-card" style={{ padding: 40, textAlign: 'center', color: 'var(--text-muted)' }}>
              {recherche ? tr('Aucun résultat', 'No results')
                         : tr(`Aucun ${el('élève', 'étudiant')} inscrit en ${source}.`, `No student enrolled in ${source}.`)}
            </div>
          )}

          {/* Une carte par classe d'origine, repliée par défaut (dépliée pendant une recherche) */}
          {groupes.map(g => {
            const ouvert = recherche || ouverts[g.code_classe];
            const nbRetenus = g.eleves.filter(retenue).length;
            const sansDecision = g.eleves.filter(e => e.motif === 'SANS_DECISION').length;
            const modifiables = g.visibles.filter(modifiable);
            const tousCoches = modifiables.length > 0 && modifiables.every(e => lignes[e.mle_etudiant]?.coche);
            return (
              <div key={g.code_classe} className="sms-card" style={{ marginBottom: 10 }}>
                <div className="sms-card-header" style={{ display: 'flex', gap: 10, flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between', cursor: 'pointer' }}
                  onClick={() => setOuverts(o => ({ ...o, [g.code_classe]: !o[g.code_classe] }))}>
                  <span className="sms-card-title">
                    <i className={`fas fa-chevron-${ouvert ? 'down' : 'right'}`} style={{ width: 14 }}></i> {g.lib_classe}
                    <span style={{ fontWeight: 400, fontSize: 12, color: 'var(--text-muted)', marginLeft: 8 }}>
                      {nbRetenus} / {g.eleves.length} {tr('retenu(s)', 'selected')}
                    </span>
                    {sansDecision > 0 && (
                      <span className="sms-badge badge-secondary" style={{ marginLeft: 8 }}>
                        {sansDecision} {tr('sans décision', 'without decision')}
                      </span>
                    )}
                  </span>
                  {ouvert && (
                    <div style={{ display: 'flex', gap: 8, alignItems: 'center' }} onClick={e => e.stopPropagation()}>
                      <span style={{ fontSize: 12 }}>{tr('Envoyer tous vers', 'Send all to')}</span>
                      <select className="sms-input" style={{ height: 30, fontSize: 12, minWidth: 150 }} value=""
                        onChange={e => e.target.value && majGroupe(g, { classe: e.target.value, coche: true })}>
                        <option value="">—</option>
                        {optionsClasses}
                      </select>
                    </div>
                  )}
                </div>
                {ouvert && (
                  <div className="sms-table-wrap">
                    <table className="sms-table" style={{ fontSize: 12 }}>
                      <thead>
                        <tr>
                          <th style={{ width: 32 }}>
                            <input type="checkbox" checked={tousCoches} onChange={e => majGroupe(g, { coche: e.target.checked })}
                              title={tr('Tout cocher', 'Select all')} />
                          </th>
                          <th>{t.fields.matricule}</th>
                          <th>{t.fields.nom}</th>
                          <th>{tr('Décision', 'Decision')}</th>
                          <th>{tr("Classe d'arrivée", 'Destination class')}</th>
                          <th style={{ textAlign: 'right' }}>{tr('Frais', 'Fee')}</th>
                        </tr>
                      </thead>
                      <tbody>
                        {g.visibles.map(e => {
                          const l = lignes[e.mle_etudiant] || {};
                          const m = MOTIFS[e.motif];
                          const res = RESULTATS[e.resultat];
                          return (
                            <tr key={e.mle_etudiant} style={{ opacity: modifiable(e) && !l.coche ? 0.6 : 1 }}>
                              <td>
                                <input type="checkbox" disabled={!modifiable(e)} checked={!!l.coche && modifiable(e)}
                                  onChange={ev => majLigne(e.mle_etudiant, { coche: ev.target.checked })} />
                              </td>
                              <td>{e.mle_etudiant}</td>
                              <td><strong>{e.nom}</strong> {e.prenom}</td>
                              <td>
                                {res ? tr(res[0], res[1]) : '—'}
                                {e.moyenne != null && <span style={{ color: 'var(--text-muted)' }}> ({Number(e.moyenne).toFixed(2)})</span>}
                                <div><span className={`sms-badge ${m.badge}`} style={{ fontSize: 10 }}>{tr(m.fr, m.en)}</span></div>
                              </td>
                              <td>
                                {modifiable(e) ? (
                                  <select className="sms-input" style={{ height: 30, fontSize: 12, minWidth: 150 }} value={l.classe || ''}
                                    onChange={ev => majLigne(e.mle_etudiant, { classe: ev.target.value, coche: !!ev.target.value })}>
                                    <option value="">—</option>
                                    {optionsClasses}
                                  </select>
                                ) : (classes[e.proposition]?.lib_classe || e.proposition)}
                              </td>
                              <td style={{ textAlign: 'right' }}>{retenue(e) ? fcfa(tarifDe(l.classe)) : '—'}</td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>
            );
          })}
        </>
      )}

      {/* Confirmation (portail : la page, très longue, ne doit pas porter la superposition) */}
      {confirmer && createPortal(
        <div className="sms-overlay" onClick={() => !saving && setConfirmer(false)}>
          <div className="sms-modal" style={{ maxWidth: 480 }} onClick={e => e.stopPropagation()}>
            <div className="sms-modal-header">
              <h3 className="sms-modal-title">{tr('Confirmer la réinscription', 'Confirm re-enrolment')}</h3>
            </div>
            <div className="sms-modal-body" style={{ fontSize: 13 }}>
              <ul style={{ paddingLeft: 18, margin: 0, lineHeight: 1.8 }}>
                <li>{tr(`${bilan.eleves} ${el('élève(s)', 'étudiant(s)')} inscrit(s) en ${cible}`, `${bilan.eleves} student(s) enrolled in ${cible}`)}</li>
                <li>{tr(`${bilan.factures} facture(s) de réinscription, ${fcfa(bilan.montant)} au total`,
                        `${bilan.factures} re-enrolment invoice(s), ${fcfa(bilan.montant)} in total`)}</li>
                <li>{tr(`Tarifs par niveau enregistrés pour ${cible}`, `Fees per level saved for ${cible}`)}</li>
              </ul>
            </div>
            <div className="sms-modal-footer">
              <button className="sms-btn sms-btn-outline sms-btn-sm" disabled={saving} onClick={() => setConfirmer(false)}>{t.common.cancel}</button>
              <button className="sms-btn sms-btn-primary sms-btn-sm" disabled={saving} onClick={valider}>
                {saving ? <><div className="sms-spinner" style={{ width: 14, height: 14 }}></div> {t.common.loading}</>
                        : <><i className="fas fa-check"></i> {tr('Valider', 'Confirm')}</>}
              </button>
            </div>
          </div>
        </div>,
        document.body,
      )}
    </div>
  );
}
