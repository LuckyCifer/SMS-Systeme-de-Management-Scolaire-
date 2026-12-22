/**
 * services/pdfService.js
 * Service d'export PDF utilisant html2pdf.js — dépendance npm embarquée dans le build
 * (pas de script chargé depuis un CDN à l'exécution) : l'export PDF fonctionne donc
 * même sans accès Internet, tant que l'application elle-même a été chargée une fois.
 * Génère : bulletins de notes, reçus de paiement, certificats, listes de classe.
 */
import html2pdf from 'html2pdf.js';

// ── Conversion image URL → base64 ─────────────────────────────────────────────
const fetchPhotoBase64 = async (url) => {
  try {
    const resp = await fetch(url, { mode: 'cors' });
    if (!resp.ok) return null;
    const blob = await resp.blob();
    return await new Promise((resolve) => {
      const reader = new FileReader();
      reader.onloadend = () => resolve(reader.result);
      reader.onerror   = () => resolve(null);
      reader.readAsDataURL(blob);
    });
  } catch { return null; }
};

// ── Lecture de l'établissement depuis le localStorage ─────────────────────────
const getEtabFromStorage = () => {
  try {
    const raw = localStorage.getItem('sms_etab');
    return raw ? JSON.parse(raw)?.data : null;
  } catch { return null; }
};

// ── En-tête commun à tous les PDFs ───────────────────────────────────────────
// Affiche : logo (si disponible) | Nom + coordonnées | Titre du document
const buildEtabHeader = (etab, logoBase64, docTitle, accentColor = '#1a3c5e') => {
  const nom      = etab?.lib_etab  || 'Système de Management Scolaire';
  const sigle    = etab?.sigle     || '';
  const adresse  = etab?.adresse   || '';
  const ville    = etab?.ville     || '';
  const tel      = etab?.tel_etab  || '';
  const email    = etab?.email     || '';

  const coordonnees = [adresse, ville, tel, email].filter(Boolean).join('  •  ');

  return `
    <div style="text-align:center;border-bottom:3px solid ${accentColor};
                padding-bottom:12px;margin-bottom:16px;">
      ${logoBase64 ? `<div style="margin-bottom:8px;">
        <img src="${logoBase64}" alt="Logo"
             style="height:72px;max-width:140px;object-fit:contain;" />
      </div>` : ''}
      ${sigle ? `<div style="font-size:10px;color:${accentColor};letter-spacing:2px;
                             font-weight:700;text-transform:uppercase;margin-bottom:2px;">${sigle}</div>` : ''}
      <div style="font-size:16px;font-weight:800;color:${accentColor};
                  text-transform:uppercase;letter-spacing:1px;margin-bottom:2px;">${nom}</div>
      ${etab?.devise ? `<div style="font-size:10px;font-style:italic;color:${accentColor};margin-bottom:3px;">${etab.devise}</div>` : ''}
      ${coordonnees ? `<div style="font-size:10px;color:#666;margin-bottom:6px;">${coordonnees}</div>` : ''}
      <div style="font-size:13px;font-weight:700;color:#333;
                  letter-spacing:2px;text-transform:uppercase;">${docTitle}</div>
    </div>`;
};

// ── Titre du chef d'établissement selon le type ───────────────────────────────
// forme='fonction' → utilisé dans le corps du texte  ("Je soussigné(e), X, Proviseur(e) de…")
// forme='signature' → utilisé dans le bloc signature ("Le Proviseur / Le Principal")
const getChefEtabLabel = (typeEtab, forme = 'signature') => {
  if (forme === 'fonction') {
    switch (typeEtab) {
      case 'SECONDAIRE': return 'Proviseur(e)';
      case 'PRIMAIRE':   return 'Directeur(trice)';
      default:           return 'DAAC';
    }
  }
  switch (typeEtab) {
    case 'SECONDAIRE': return 'Le Proviseur';
    case 'PRIMAIRE':   return 'Le Directeur';
    default:           return 'Le DAAC';
  }
};

// ── Options par défaut html2pdf ───────────────────────────────────────────────
const DEFAULT_OPTIONS = {
  margin:       [10, 10, 10, 10],
  image:        { type: 'jpeg', quality: 0.98 },
  html2canvas:  { scale: 2, useCORS: true },
  jsPDF:        { unit: 'mm', format: 'a4', orientation: 'portrait' },
  pagebreak:    { mode: ['avoid-all', 'css', 'legacy'] },
};

// ── Export générique d'un élément HTML ────────────────────────────────────────
export const exportToPDF = async (element, filename = 'export.pdf', options = {}) => {
  await html2pdf()
    .set({ ...DEFAULT_OPTIONS, ...options, filename })
    .from(element)
    .save();
};

// ── Export « page unique » ────────────────────────────────────────────────────
// Dimensionne la page PDF exactement sur la hauteur réelle du contenu rendu, au lieu
// d'une page A4 fixe : un document légèrement plus haut que 297mm ne se retrouve donc
// jamais coupé avec un reliquat sur une 2e page quasi vide. S'appuie sur l'API Worker
// documentée de html2pdf.js pour ajuster le format après le rendu du canevas, sans le
// regénérer (un seul rendu html2canvas, pas de perte de performance).
//
// Retourne { blob, filename } au lieu de déclencher un téléchargement directement : les
// pages appelantes affichent d'abord un aperçu (voir context/PdfPreviewContext) et
// l'utilisateur choisit ensuite de télécharger — plutôt qu'un export immédiat et silencieux.
const exportSinglePage = async (el, filename, { scale = 2, widthMm = 210 } = {}) => {
  const worker = html2pdf().set({
    margin:      0,
    image:       { type: 'jpeg', quality: 0.98 },
    html2canvas: { scale, useCORS: true, scrollY: 0 },
    pagebreak:   { mode: ['avoid-all'] },
    // La capture prend la largeur de la page jsPDF : la donner dès maintenant (A4 paysage
    // = 297 mm), sinon elle est rognée à la largeur d'un A4 portrait.
    jsPDF:       { unit: 'mm', format: [widthMm, widthMm * 2], orientation: 'portrait' },
  }).from(el);

  await worker.toCanvas();
  const canvas   = await worker.get('canvas');
  // Arrondi au mm supérieur : une hauteur arrondie par défaut laisse une ligne de pixels
  // sur une seconde page, blanche.
  const heightMm = Math.ceil((canvas.height * widthMm) / canvas.width) + 1;

  await worker.set({
    filename,
    jsPDF: { unit: 'mm', format: [widthMm, heightMm], orientation: widthMm > heightMm ? 'landscape' : 'portrait' },
  });
  await worker.toPdf();
  const blob = await worker.outputPdf('blob');
  return { blob, filename };
};

// ── Bulletin du secondaire (format officiel des lycées et collèges camerounais) ──
// En-tête bilingue République du Cameroun / Republic of Cameroon, identité de l'élève avec
// photo, matières regroupées (littéraires, scientifiques, techniques, autres) avec les
// notes des sous-périodes (séquences d'un trimestre, ou trimestres de l'année), moyenne,
// coefficient, total, rang et appréciation, puis discipline, travail, profil de la classe
// et décision. Tous les chiffres viennent de /api/evaluations/moyennes/ (api/notes.py) ;
// seules les sommes des sous-totaux de groupe sont faites ici.
// Délégation régionale : [français (avec son article), anglais].
const REGIONS_FR_EN = {
  ADAMAOUA: ["DE L'ADAMAOUA", 'ADAMAWA'], CENTRE: ['DU CENTRE', 'CENTRE'], EST: ["DE L'EST", 'EAST'],
  EXTREME_NORD: ["DE L'EXTRÊME-NORD", 'FAR NORTH'], LITTORAL: ['DU LITTORAL', 'LITTORAL'], NORD: ['DU NORD', 'NORTH'],
  NORD_OUEST: ['DU NORD-OUEST', 'NORTH WEST'], OUEST: ["DE L'OUEST", 'WEST'], SUD: ['DU SUD', 'SOUTH'],
  SUD_OUEST: ['DU SUD-OUEST', 'SOUTH WEST'],
};
// Groupe de matières d'après le module de la matière.
const GROUPES_MATIERES = [
  { fr: '1er groupe : matières littéraires',  en: 'Group 1: Arts subjects',     modules: ['LIT', 'GEN', 'LITTECRIT', 'LITTORAL'] },
  { fr: '2e groupe : matières scientifiques', en: 'Group 2: Science subjects',  modules: ['SCI', 'MATHS', 'ARITHM', 'ALGO', 'MATINFO'] },
  { fr: 'Matières techniques et professionnelles', en: 'Technical subjects', modules: ['TEC', 'ELECTRICT', 'INDUSTRI'] },
  { fr: '3e groupe : autres matières',        en: 'Group 3: Other subjects',   modules: null },   // le reste
];

const generateBulletinSecondaire = async (etudiant, resultat, etabData, ctx) => {
  const { default: api } = await import('./api');
  const liste = r => r.data?.results ?? r.data ?? [];
  const mle = etudiant?.mle_etudiant || resultat?.mle_etudiant;

  // ── Données ──
  const [periodes, classe, matieresRef, cours, absences] = await Promise.all([
    api.get('/api/periodes/', { params: { page_size: 500 } }).then(liste).catch(() => []),
    api.get(`/api/classes/${ctx.code_classe}/`).then(r => r.data).catch(() => ({})),
    api.get('/api/matieres/', { params: { page_size: 2000 } }).then(liste).catch(() => []),
    api.get('/api/cours/', { params: { code_classe: ctx.code_classe, page_size: 500 } }).then(liste).catch(() => []),
    api.get('/api/absences/', { params: { mle_etudiant: mle, page_size: 5000 } }).then(liste).catch(() => []),
  ]);
  const periode = ctx.code_periode ? periodes.find(p => String(p.code_periode) === String(ctx.code_periode)) : null;
  const codeAnnee = ctx.code_annee || periode?.code_annee || '';
  const parDate = (a, b) => String(a.date_debut || '').localeCompare(String(b.date_debut || ''));
  // Sous-périodes affichées en colonnes : séquences d'un trimestre, ou trimestres de l'année.
  let colonnes = [];
  if (periode) colonnes = periodes.filter(p => String(p.periode_parent) === String(periode.code_periode)).sort(parDate);
  else if (codeAnnee) colonnes = periodes.filter(p => p.code_annee === codeAnnee && !p.periode_parent && p.type_etab === 'SECONDAIRE').sort(parDate);
  const notesColonnes = await Promise.all(colonnes.map(c =>
    api.get('/api/evaluations/moyennes/', { params: { code_classe: ctx.code_classe, code_periode: c.code_periode, mle_etudiant: mle } })
      .then(r => Object.fromEntries((r.data?.[0]?.matieres || []).map(m => [m.code_matiere, m.moyenne])))
      .catch(() => ({}))));
  // Coefficients de la grille (niveau et série de la classe) : affichés aussi pour les
  // matières encore sans note.
  const coefsGrille = (codeAnnee && classe?.niveau_scolaire)
    ? await api.get('/api/coefficients/', { params: { code_annee: codeAnnee, niveau_scolaire: classe.niveau_scolaire,
        serie: classe.serie || '', page_size: 500 } })
      .then(r => Object.fromEntries(liste(r).map(c => [c.code_matiere?.code_matiere || c.code_matiere, c.coef]))).catch(() => ({}))
    : {};
  const decision = ctx.code_annee
    ? await api.get('/api/decisions/', { params: { mle_etudiant: mle, code_annee: ctx.code_annee } }).then(r => liste(r)[0]).catch(() => null)
    : null;

  // ── Langue : celle de la classe (anglophone = bulletin en anglais) ──
  const anglo = classe?.systeme === 'ANGLOPHONE' || (!classe?.systeme && etabData?.systeme === 'ANGLOPHONE');
  const L = (fr, en) => (anglo ? en : fr);
  const fmt = v => (v === null || v === undefined || v === '') ? '' : Number(v).toFixed(2);
  const rangTxt = (r, ex) => r ? `${r}${anglo ? ({ 1: 'st', 2: 'nd', 3: 'rd' }[r % 10] && ![11, 12, 13].includes(r % 100) ? { 1: 'st', 2: 'nd', 3: 'rd' }[r % 10] : 'th') : (r === 1 ? 'er' : 'e')}${ex ? (anglo ? ' =' : ' ex') : ''}` : '';
  const dateFr = d => d ? new Date(String(d).slice(0, 10) + 'T00:00:00').toLocaleDateString('fr-FR') : '';

  // ── En-tête ──
  const logo  = etabData?.logo ? await fetchPhotoBase64(etabData.logo) : null;
  const photo = etudiant?.photo_url ? await fetchPhotoBase64(etudiant.photo_url) : null;
  const [regFr, regEn] = REGIONS_FR_EN[etabData?.region] || ['', ''];
  const colEntete = (lignes) => `<div style="flex:1;text-align:center;font-size:8.5px;line-height:1.35;">${lignes.join('<br/>')}</div>`;
  const entete = `
    <div style="display:flex;align-items:center;gap:8px;">
      ${colEntete(['<b>RÉPUBLIQUE DU CAMEROUN</b>', '<i>Paix – Travail – Patrie</i>', '*******',
                   '<b>MINISTÈRE DES ENSEIGNEMENTS SECONDAIRES</b>', regFr ? `DÉLÉGATION RÉGIONALE ${regFr}` : '',
                   `<b style="font-size:9.5px;">${(etabData?.lib_etab || '').toUpperCase()}</b>`])}
      <div style="width:84px;text-align:center;">
        ${logo ? `<img src="${logo}" style="height:70px;max-width:84px;object-fit:contain;"/>` : ''}
        ${etabData?.devise ? `<div style="font-size:7px;font-style:italic;color:#1F3864;margin-top:2px;">${etabData.devise}</div>` : ''}
      </div>
      ${colEntete(['<b>REPUBLIC OF CAMEROON</b>', '<i>Peace – Work – Fatherland</i>', '*******',
                   '<b>MINISTRY OF SECONDARY EDUCATION</b>', regEn ? `REGIONAL DELEGATION FOR THE ${regEn}` : '',
                   `<b style="font-size:9.5px;">${(etabData?.lib_etab || '').toUpperCase()}</b>`])}
    </div>`;

  const titre = ctx.code_annee
    ? L('BULLETIN SCOLAIRE ANNUEL', 'ANNUAL REPORT CARD')
    : periode?.periode_parent
      ? `${L('BULLETIN DE NOTES', 'REPORT CARD')} — ${(periode?.lib_periode || '').toUpperCase()}`
      : `${L('BULLETIN DE NOTES DU', 'REPORT CARD —')} ${(periode?.lib_periode || '').replace(/ SEC$/, '').toUpperCase()}`;

  // ── Identité ──
  const cellule = (lib, val) => `<td style="padding:3px 6px;border:1px solid #444;font-size:9px;">
      <span style="color:#444;">${lib} :</span> <b>${val || ''}</b></td>`;
  const fille = etudiant?.sexe === 'F';
  const identite = `
    <div style="display:flex;gap:8px;margin-top:6px;">
      <div style="width:72px;height:88px;border:1px solid #444;flex-shrink:0;display:flex;align-items:center;justify-content:center;
                  font-size:8px;color:#999;overflow:hidden;">${photo ? `<img src="${photo}" style="width:72px;height:88px;object-fit:cover;"/>` : 'Photo'}</div>
      <table style="flex:1;border-collapse:collapse;">
        <tr>${cellule(L('Nom et prénoms', 'Name'), `${(etudiant?.nom || '').toUpperCase()} ${etudiant?.prenom || ''}`)}
            ${cellule(L('Classe', 'Class'), classe?.lib_classe || etudiant?.lib_classe)}</tr>
        <tr>${cellule(L(fille ? 'Née le' : 'Né le', 'Born on'), `${dateFr(etudiant?.date_naiss)} ${etudiant?.lieu ? L('à', 'at') + ' ' + etudiant.lieu : ''}`)}
            ${cellule(L('Effectif', 'Class size'), resultat?.effectif)}</tr>
        <tr>${cellule(L('Matricule', 'Registration N°'), mle)}
            ${cellule(L('Sexe', 'Sex'), etudiant?.sexe === 'F' ? L('Féminin', 'Female') : etudiant?.sexe === 'M' ? L('Masculin', 'Male') : '')}</tr>
        <tr>${cellule(L('Parent / Tuteur', 'Parent / Guardian'), etudiant?.nom_tuteur || etudiant?.nom_pere)}
            ${cellule(L('Professeur principal', 'Class master'), '')}</tr>
      </table>
    </div>`;

  // ── Tableau des matières ──
  const moduleDe = Object.fromEntries(matieresRef.map(m => [m.code_matiere, m.code_module?.code_module || m.code_module]));
  const ensDe = Object.fromEntries(cours.filter(c => !codeAnnee || c.code_annee === codeAnnee)
    .map(c => [c.code_matiere?.code_matiere || c.code_matiere, c.nom_ens]));
  const groupeDe = code => GROUPES_MATIERES.findIndex(g => !g.modules || g.modules.includes(moduleDe[code]));
  // Toutes les matières du programme de la classe : celles qui ont des notes, puis celles qui
  // n'en ont pas encore (fiches non validées, devoirs non faits). Une matière non notée est
  // affichée avec son coefficient mais ne compte pas dans la moyenne (règle de notes.py).
  const notees = (resultat?.matieres || []).filter(m => m.poids !== null || m.moyenne !== null || m.dispense);
  const vues = new Set(notees.map(m => m.code_matiere));
  const nonNotees = [];
  cours.filter(c => !codeAnnee || c.code_annee === codeAnnee).forEach(c => {
    const code = c.code_matiere?.code_matiere || c.code_matiere;
    if (vues.has(code)) return;
    vues.add(code);
    nonNotees.push({ code_matiere: code, lib_matiere: c.lib_matiere || code, moyenne: null,
                     poids: coefsGrille[code] ?? null, nonNote: true });
  });
  const matieres = [...notees, ...nonNotees].sort((a, b) => a.lib_matiere.localeCompare(b.lib_matiere));
  const th = 'padding:3px 4px;border:1px solid #444;font-size:8.5px;background:#D6E4F0;';
  const td = 'padding:2px 4px;border:1px solid #444;font-size:9px;text-align:center;';
  const colsTitres = colonnes.map(c => `<th style="${th}">${(c.lib_periode || '').replace('Séquence ', 'Séq. ').replace('Trimestre ', 'Trim. ').replace(/ SEC$/, '')}</th>`).join('');
  let lignes = '';
  let totalCoef = 0, totalPoints = 0;
  GROUPES_MATIERES.forEach((g, gi) => {
    const duGroupe = matieres.filter(m => groupeDe(m.code_matiere) === gi);
    if (!duGroupe.length) return;
    let coefG = 0, pointsG = 0;
    duGroupe.forEach(m => {
      const coef = m.poids ?? '';
      const total = m.moyenne !== null && m.poids ? m.moyenne * m.poids : null;
      if (total !== null) { coefG += m.poids; pointsG += total; }
      lignes += `<tr>
        <td style="${td}text-align:left;"><b>${m.lib_matiere}</b>${ensDe[m.code_matiere] ? `<div style="font-size:7.5px;color:#555;">${ensDe[m.code_matiere]}</div>` : ''}</td>
        ${colonnes.map((c, ci) => `<td style="${td}">${fmt(notesColonnes[ci][m.code_matiere])}</td>`).join('')}
        <td style="${td}font-weight:700;color:${m.moyenne !== null && m.moyenne < 10 ? '#b71c1c' : '#111'};">${
          m.dispense ? 'ABS. J' : m.nonNote ? `<span style="font-weight:400;font-size:7.5px;color:#777;">${L('non noté', 'not graded')}</span>` : fmt(m.moyenne)}</td>
        <td style="${td}">${coef}</td>
        <td style="${td}">${fmt(total)}</td>
        <td style="${td}">${rangTxt(m.rang)}</td>
        <td style="${td}">${fmt(m.moyenne_classe_matiere)}</td>
        <td style="${td}text-align:left;font-size:8px;">${m.appreciation_bulletin ? L(m.appreciation_bulletin, m.appreciation_bulletin) : ''}</td>
      </tr>`;
    });
    totalCoef += coefG; totalPoints += pointsG;
    lignes += `<tr style="background:#eef3f8;font-weight:700;">
      <td style="${td}text-align:left;font-size:8.5px;">${L(g.fr, g.en)}</td>
      ${colonnes.map(() => `<td style="${td}"></td>`).join('')}
      <td style="${td}">${coefG ? fmt(pointsG / coefG) : ''}</td><td style="${td}">${coefG || ''}</td>
      <td style="${td}">${coefG ? fmt(pointsG) : ''}</td><td style="${td}" colspan="3"></td></tr>`;
  });
  const tableau = `
    <table style="width:100%;border-collapse:collapse;margin-top:6px;">
      <thead><tr>
        <th style="${th}text-align:left;">${L('Matières / Enseignants', 'Subjects / Teachers')}</th>${colsTitres}
        <th style="${th}">${L('Moy. /20', 'Avg /20')}</th><th style="${th}">Coef.</th><th style="${th}">${L('Total', 'Total')}</th>
        <th style="${th}">${L('Rang', 'Rank')}</th><th style="${th}">${L('Moy. cl.', 'Cl. avg')}</th><th style="${th}">${L('Appréciation', 'Remark')}</th>
      </tr></thead>
      <tbody>${lignes}
        <tr style="background:#1F3864;color:#fff;font-weight:700;">
          <td style="${td}text-align:left;color:#fff;">${L('TOTAL GÉNÉRAL', 'GRAND TOTAL')}</td>
          ${colonnes.map(() => `<td style="${td}"></td>`).join('')}
          <td style="${td}color:#fff;">${fmt(resultat?.moyenne_generale)}</td><td style="${td}color:#fff;">${resultat?.total_poids ?? totalCoef}</td>
          <td style="${td}color:#fff;">${fmt(resultat?.total_points ?? totalPoints)}</td>
          <td style="${td}color:#fff;">${rangTxt(resultat?.rang, resultat?.ex_aequo)}${resultat?.effectif ? '/' + resultat.effectif : ''}</td>
          <td style="${td}color:#fff;">${fmt(resultat?.moyenne_classe)}</td><td style="${td}color:#fff;">${resultat?.appreciation_travail || ''}</td>
        </tr>
      </tbody>
    </table>`;

  // ── Discipline (absences de la période) ──
  // Bornes : la période choisie, ou pour l'année du début du 1er trimestre à la fin du dernier.
  const debut = String(periode?.date_debut || colonnes[0]?.date_debut || '').slice(0, 10);
  const fin   = String(periode?.date_fin || colonnes[colonnes.length - 1]?.date_fin || '').slice(0, 10);
  const absPeriode = absences.filter(a => {
    const d = String(a.date_seance || '');
    return (!debut || d >= debut) && (!fin || d <= fin);
  });
  const heures = l => l.reduce((s, a) => s + Number(a.nb_heures || 0), 0);
  const absentes = absPeriode.filter(a => !a.present);
  const hJ  = heures(absentes.filter(a => a.justifiee));
  const hNJ = heures(absentes.filter(a => !a.justifiee));
  const retards = absPeriode.filter(a => a.present && Number(a.retard_minutes) > 0).length;
  const case_ = coche => `<span style="display:inline-block;width:9px;height:9px;border:1px solid #333;margin-right:4px;vertical-align:middle;text-align:center;line-height:8px;font-size:8px;">${coche ? '✔' : ''}</span>`;
  const bloc = (titreBloc, contenu, largeur) => `
    <div style="width:${largeur};border:1px solid #444;">
      <div style="background:#1F3864;color:#fff;font-size:8.5px;font-weight:700;padding:3px 6px;text-transform:uppercase;">${titreBloc}</div>
      <div style="padding:5px 6px;font-size:8.5px;line-height:1.7;">${contenu}</div>
    </div>`;
  const moy = resultat?.moyenne_generale;
  const discipline = bloc(L('Discipline', 'Conduct'), `
    ${L('Absences justifiées', 'Excused absences')} : <b>${hJ ? Math.round(hJ) + ' h' : '0'}</b><br/>
    ${L('Absences non justifiées', 'Unexcused absences')} : <b>${hNJ ? Math.round(hNJ) + ' h' : '0'}</b><br/>
    ${L('Retards', 'Late arrivals')} : <b>${retards}</b><br/>
    ${case_(false)}${L('Avertissement conduite', 'Conduct warning')}<br/>
    ${case_(false)}${L('Blâme conduite', 'Conduct reprimand')}<br/>
    ${case_(false)}${L('Exclusion temporaire', 'Suspension')}`, '31%');
  const travail = bloc(L("Travail de l'élève", "Student's work"), `
    ${L('Moyenne', 'Average')} : <b>${fmt(moy) || '—'}</b> / 20 &nbsp; ${L('Rang', 'Rank')} : <b>${rangTxt(resultat?.rang, resultat?.ex_aequo)}${resultat?.effectif ? ' / ' + resultat.effectif : ''}</b><br/>
    ${L('Appréciation', 'Remark')} : <b>${resultat?.appreciation_travail || '—'}</b><br/>
    ${case_(moy >= 12)}${L("Tableau d'honneur", 'Roll of honour')}<br/>
    ${case_(moy >= 14)}${L('Encouragements', 'Encouragement')}<br/>
    ${case_(moy >= 16)}${L('Félicitations', 'Congratulations')}<br/>
    ${case_(moy !== null && moy !== undefined && moy < 8)}${L('Avertissement travail', 'Work warning')}`, '33%');
  const profil = bloc(L('Profil de la classe', 'Class profile'), `
    ${L('Moyenne de la classe', 'Class average')} : <b>${fmt(resultat?.moyenne_classe)}</b><br/>
    ${L('Plus forte moyenne', 'Highest average')} : <b>${fmt(resultat?.moyenne_max)}</b><br/>
    ${L('Plus faible moyenne', 'Lowest average')} : <b>${fmt(resultat?.moyenne_min)}</b><br/>
    ${L('Taux de réussite', 'Pass rate')} : <b>${resultat?.taux_reussite ?? ''}${resultat?.taux_reussite !== null && resultat?.taux_reussite !== undefined ? ' %' : ''}</b><br/>
    ${L('Effectif classé', 'Students ranked')} : <b>${resultat?.effectif ?? ''}</b>`, '33%');

  const res = decision?.resultat;
  const decisionBloc = ctx.code_annee ? `
    <div style="margin-top:6px;border:1px solid #444;padding:5px 8px;font-size:9px;">
      <b>${L('DÉCISION DU CONSEIL DE CLASSE', 'CLASS COUNCIL DECISION')} :</b> &nbsp;
      ${case_(res === 'ADMIS')}${L('Admis(e) en classe supérieure', 'Promoted')} &nbsp;
      ${case_(res === 'REDOUBLE')}${L('Redouble', 'Repeats')} &nbsp;
      ${case_(res === 'EXCLU')}${L('Exclu(e)', 'Dismissed')}
      ${decision?.observations ? `<div style="margin-top:3px;"><i>${decision.observations}</i></div>` : ''}
    </div>` : '';
  const signatures = `
    <div style="display:flex;justify-content:space-between;margin-top:8px;font-size:9px;">
      <div style="width:30%;text-align:center;">${L('Visa du parent', "Parent's signature")}<div style="height:48px;"></div></div>
      <div style="width:30%;text-align:center;">${L('Le Professeur principal', 'The Class master')}<div style="height:48px;"></div></div>
      <div style="width:34%;text-align:center;">${etabData?.ville || ''}, ${L('le', 'on')} ${new Date().toLocaleDateString('fr-FR')}<br/>
        <b>${L('Le Proviseur / Le Principal', 'The Principal')}</b><div style="height:42px;"></div>
        <div style="font-size:8.5px;">${etabData?.directeur || ''}</div></div>
    </div>`;

  const html = `
    <div style="font-family:Arial,sans-serif;color:#111;background:#fff;width:760px;padding:16px 18px;">
      ${entete}
      <div style="text-align:center;margin:6px 0 2px;">
        <div style="font-size:14px;font-weight:800;letter-spacing:1px;color:#1F3864;">${titre}</div>
        <div style="font-size:10px;">${L('Année scolaire', 'School year')} : <b>${codeAnnee}</b></div>
      </div>
      ${identite}
      ${tableau}
      ${nonNotees.length ? `<div style="font-size:8px;color:#555;margin-top:3px;font-style:italic;">
        ${L('Non noté', 'Not graded')} : ${nonNotees.map(m => m.lib_matiere).join(', ')} —
        ${L("pas encore de note validée sur la période ; ces matières ne comptent pas dans la moyenne.",
            'no validated grade yet for the period; these subjects are not included in the average.')}</div>` : ''}
      <div style="display:flex;justify-content:space-between;gap:6px;margin-top:6px;">${discipline}${travail}${profil}</div>
      ${decisionBloc}
      ${signatures}
    </div>`;

  const el = document.createElement('div');
  el.innerHTML = html;
  document.body.appendChild(el);
  const result = await exportSinglePage(el, `bulletin_${mle || 'eleve'}.pdf`, { scale: 1.6 });
  document.body.removeChild(el);
  return result;
};

// ── Bulletin du primaire : carnet de notes mensuel ───────────────────────────
// Reprend le carnet réel des écoles primaires (modèle du Groupe Scolaire Bilingue Dorcas,
// français et anglais), sur une page A4 (les deux pages du carnet l'une sous l'autre) :
//   - en haut : une colonne par mois (octobre → juin), une ligne par matière avec son
//     maximum (« Sur » = coefficient × 10) et la note ramenée sur ce maximum, puis total,
//     moyenne mensuelle sur 20, rang, et la moyenne de chaque trimestre (carnet francophone)
//     ou la moyenne de la classe, les demi-journées d'ouverture et les absences (anglophone) ;
//   - en dessous : appréciation A / ECA / NA de chaque mois avec visas du directeur et des
//     parents, décision du conseil des maîtres, groupe, appréciation générale.
// Le carnet se remplit jusqu'à la période demandée (mois, trimestre ou année). Tous les
// chiffres viennent de /api/evaluations/moyennes/ (api/notes.py) : la note sur le maximum
// n'est que la moyenne sur 20 changée d'échelle (moyenne × maximum / 20).
const APPRECIATIONS_PRIMAIRE = {
  'A+': { fr: 'Expert',                en: 'Expert' },
  A:   { fr: 'Acquis',                 en: 'Acquired' },
  ECA: { fr: "En cours d'acquisition", en: 'Acquiring' },
  NA:  { fr: 'Non acquis',             en: 'Not acquired' },
};
// Ordre des matières du carnet (voir grille_primaire) ; les autres suivent, par coefficient.
const ORDRE_CARNET = ['PRF_ORT', 'PRF_QUE', 'PRF_PEC', 'PRF_MAT', 'PRF_HG', 'PRF_SCI', 'PRF_DES', 'PRF_CHA', 'PRF_ACT',
  'PRF_INF', 'PRE_COM', 'PRE_MAT', 'PRE_ENG', 'PRE_HIC', 'PRE_PHO', 'PRE_ENV', 'PRE_GEO', 'PRE_HEA', 'PRE_GEN',
  'PRE_HOM', 'PRE_MOR', 'PRE_WRI', 'PRE_ART', 'PRE_MUS', 'PRE_DRA'];
// Abréviations des mois en tête de colonne : [français, anglais].
const MOIS_COURTS = { Octobre: ['Oct.', 'Oct.'], Novembre: ['Nov.', 'Nov.'], Décembre: ['Déc.', 'Dec.'], Janvier: ['Janv.', 'Jan.'],
  Février: ['Févr.', 'Feb.'], Mars: ['Mars', 'March'], Avril: ['Avril', 'April'], Mai: ['Mai', 'May'], Juin: ['Juin', 'June'] };
const MOIS_EN = { Janvier: 'January', Février: 'February', Mars: 'March', Avril: 'April', Mai: 'May', Juin: 'June',
  Juillet: 'July', Août: 'August', Septembre: 'September', Octobre: 'October', Novembre: 'November', Décembre: 'December' };
// Groupe du carnet d'après l'appréciation de la moyenne annuelle (notes.appreciation_bulletin).
const GROUPES_CARNET = [
  { fr: 'Très bien', en: 'Very good', de: ['Excellent', 'Très bien'] }, { fr: 'Passable', en: 'Fair', de: ['Passable'] },
  { fr: 'Bien', en: 'Good', de: ['Bien'] }, { fr: 'Insuffisant', en: 'Insufficient', de: ['Insuffisant'] },
  { fr: 'Assez bien', en: 'Fairly good', de: ['Assez bien'] }, { fr: 'Faible', en: 'Weak', de: ['Faible', 'Très faible'] },
];

const generateBulletinPrimaire = async (etudiant, resultat, etabData, ctx) => {
  const { default: api } = await import('./api');
  const liste = r => r.data?.results ?? r.data ?? [];
  const mle = etudiant?.mle_etudiant || resultat?.mle_etudiant;
  const jour = d => String(d || '').slice(0, 10);

  // ── Périodes : mois de l'année (sous-périodes des trimestres du primaire) ──
  const [periodes, classe, cours, inscriptions] = await Promise.all([
    api.get('/api/periodes/', { params: { page_size: 500 } }).then(liste).catch(() => []),
    api.get(`/api/classes/${ctx.code_classe}/`).then(r => r.data).catch(() => ({})),
    api.get('/api/cours/', { params: { code_classe: ctx.code_classe, page_size: 500 } }).then(liste).catch(() => []),
    api.get(`/api/etudiants/${mle}/inscriptions/`).then(liste).catch(() => []),
  ]);
  const periode = ctx.code_periode ? periodes.find(p => String(p.code_periode) === String(ctx.code_periode)) : null;
  const codeAnnee = ctx.code_annee || periode?.code_annee
    || periodes.find(p => String(p.code_periode) === String(periode?.periode_parent))?.code_annee || '';
  const parDate = (a, b) => jour(a.date_debut).localeCompare(jour(b.date_debut));
  const trimestres = periodes.filter(p => p.code_annee === codeAnnee && !p.periode_parent && p.type_etab === 'PRIMAIRE'
                                          && p.type_periode !== 'EXAMENS_OFFICIELS').sort(parDate);
  const idsTrim = new Set(trimestres.map(t => String(t.code_periode)));
  const mois = periodes.filter(p => idsTrim.has(String(p.periode_parent)) && !String(p.lib_periode).startsWith('Séquence'))
    .sort(parDate);
  // Le carnet est rempli jusqu'à la fin de la période demandée (toute l'année au bilan annuel).
  const limite = ctx.code_annee ? '9999' : jour(periode?.date_fin) || '9999';
  const rempli = p => jour(p.date_debut) <= limite;

  const moyennes = (params) => api.get('/api/evaluations/moyennes/', { params: { code_classe: ctx.code_classe, mle_etudiant: mle, ...params } })
    .then(r => r.data?.[0] || null).catch(() => null);
  const [resMois, resTrim, assiduites] = await Promise.all([
    Promise.all(mois.map(m => rempli(m) ? moyennes({ code_periode: m.code_periode }) : null)),
    Promise.all(trimestres.map(t => jour(t.date_fin) <= limite ? moyennes({ code_periode: t.code_periode }) : null)),
    Promise.all(mois.map(m => rempli(m)
      ? api.get(`/api/etudiants/${mle}/assiduite/`, { params: { debut: jour(m.date_debut), fin: jour(m.date_fin) } })
          .then(r => r.data).catch(() => null)
      : null)),
  ]);
  const annuel = ctx.code_annee ? resultat : null;
  const coefsGrille = (codeAnnee && classe?.niveau_scolaire)
    ? await api.get('/api/coefficients/', { params: { code_annee: codeAnnee, niveau_scolaire: classe.niveau_scolaire,
        serie: '', page_size: 500 } })
      .then(r => Object.fromEntries(liste(r).map(c => [c.code_matiere?.code_matiere || c.code_matiere, c.coef]))).catch(() => ({}))
    : {};
  const decision = ctx.code_annee
    ? await api.get('/api/decisions/', { params: { mle_etudiant: mle, code_annee: ctx.code_annee } }).then(r => liste(r)[0]).catch(() => null)
    : null;
  // Classe de l'année suivante (« Admis(e) au … ») : celle de l'inscription suivante.
  const anneeDe = i => i.code_annee?.code_annee || i.code_annee;
  const suivante = inscriptions.filter(i => anneeDe(i) > codeAnnee).sort((a, b) => anneeDe(a).localeCompare(anneeDe(b)))[0];

  // ── Langue : celle de la classe (anglophone = carnet anglais) ──
  const anglo = classe?.systeme === 'ANGLOPHONE' || (!classe?.systeme && etabData?.systeme === 'ANGLOPHONE');
  const L = (fr, en) => (anglo ? en : fr);
  const nombre = v => (v === null || v === undefined || v === '') ? '' : String(Math.round(Number(v) * 100) / 100).replace('.', anglo ? '.' : ',');
  const fmt = v => (v === null || v === undefined || v === '') ? '' : Number(v).toFixed(2).replace('.', anglo ? '.' : ',');
  const rangTxt = r => r ? `${r}${anglo ? ({ 1: 'st', 2: 'nd', 3: 'rd' }[r % 10] && ![11, 12, 13].includes(r % 100) ? { 1: 'st', 2: 'nd', 3: 'rd' }[r % 10] : 'th') : (r === 1 ? 'er' : 'e')}` : '';
  const appreciation = code => code && APPRECIATIONS_PRIMAIRE[code] ? (anglo ? APPRECIATIONS_PRIMAIRE[code].en : code) : '';
  const annee = codeAnnee.replace('-', '/');

  // ── Matières : programme de la classe (cours) et matières notées ──
  const vues = new Map();
  [...(annuel?.matieres || []), ...resMois.flatMap(r => r?.matieres || [])].forEach(m => {
    if (!vues.has(m.code_matiere)) vues.set(m.code_matiere, { code: m.code_matiere, lib: m.lib_matiere, poids: m.poids });
  });
  cours.filter(c => !codeAnnee || c.code_annee === codeAnnee).forEach(c => {
    const code = c.code_matiere?.code_matiere || c.code_matiere;
    if (!vues.has(code)) vues.set(code, { code, lib: c.lib_matiere || code, poids: null });
  });
  const rangCarnet = code => { const i = ORDRE_CARNET.indexOf(code); return i < 0 ? 999 : i; };
  const matieres = [...vues.values()].map(m => ({ ...m, poids: m.poids ?? coefsGrille[m.code] ?? null }))
    .sort((a, b) => rangCarnet(a.code) - rangCarnet(b.code) || (b.poids || 0) - (a.poids || 0) || a.lib.localeCompare(b.lib));
  const sur = m => (m.poids ? m.poids * 10 : null);
  const surNote = (moy, m) => (moy === null || moy === undefined || !m.poids ? '' : nombre(moy * sur(m) / 20));
  const noteDe = (res, code) => res?.matieres?.find(x => x.code_matiere === code)?.moyenne;
  const totalSur = matieres.reduce((s, m) => s + (sur(m) || 0), 0);
  // Total sur le maximum : total des points (moyenne × coef) ramené au barème « coef × 10 ».
  // Mois incomplet (matières pas encore notées) : total sur le maximum des matières notées.
  const totalDe = res => {
    if (res?.total_points === undefined || res?.total_points === null) return '';
    const max = (res.total_poids || 0) * 10;
    return nombre(res.total_points / 2) + (max && max !== totalSur ? `<span style="font-weight:400;font-size:7.5px;">/${max}</span>` : '');
  };

  // ── Page de gauche : notes mensuelles ──
  const th = 'border:1px solid #333;padding:3px 2px;font-size:8.5px;text-align:center;background:#eef2f7;';
  const td = 'border:1px solid #333;padding:2px 2px;font-size:9px;text-align:center;height:15px;';
  const tdLib = `${td}text-align:left;padding-left:4px;`;
  const nomMois = m => L(m.lib_periode, MOIS_EN[m.lib_periode] || m.lib_periode);
  const cellulesMois = f => mois.map((m, i) => `<td style="${td}">${rempli(m) ? f(i) : ''}</td>`).join('');
  const ligne = (lib, surTxt, f, annuelTxt, gras) => `<tr style="${gras ? 'font-weight:700;' : ''}">
      <td style="${tdLib}">${lib}</td><td style="${td}">${surTxt ?? ''}</td>${cellulesMois(f)}<td style="${td}">${annuelTxt ?? ''}</td></tr>`;
  let lignes = matieres.map(m => ligne(m.lib, sur(m), i => surNote(noteDe(resMois[i], m.code), m),
    annuel ? surNote(noteDe(annuel, m.code), m) : '')).join('');
  lignes += ligne(L('TOTAL', 'TOTAL'), totalSur || '', i => totalDe(resMois[i]), totalDe(annuel), true);
  lignes += ligne(L('Moyenne mensuelle', 'AVERAGE'), 20, i => fmt(resMois[i]?.moyenne_generale), fmt(annuel?.moyenne_generale), true);
  if (anglo) lignes += ligne('CLASS AVERAGE', '', i => fmt(resMois[i]?.moyenne_classe), fmt(annuel?.moyenne_classe));
  lignes += ligne(L('Rang de mérite', 'POSITION'), resMois.find(Boolean)?.effectif || annuel?.effectif || '',
    i => rangTxt(resMois[i]?.rang), rangTxt(annuel?.rang));
  if (anglo) {
    lignes += ligne("N° OF TIMES SCHOOL OPENS", '', i => assiduites[i]?.demi_journees_appel ?? '', '');
    lignes += ligne('ABSENCES', '', i => {
      const a = assiduites[i];
      return a ? (a.demi_journees_justifiees || 0) + (a.demi_journees_non_justifiees || 0) : '';
    }, '');
  } else {
    lignes += ligne("Tableau d'honneur", '', () => '', '');
    // Moyenne de chaque trimestre, sous ses trois mois.
    const cellulesTrim = trimestres.map((t, ti) => {
      const n = mois.filter(m => String(m.periode_parent) === String(t.code_periode)).length;
      return n ? `<td colspan="${n}" style="${td}font-weight:700;">${fmt(resTrim[ti]?.moyenne_generale)}</td>` : '';
    }).join('');
    lignes += `<tr><td style="${tdLib}">Moyenne trimestrielle</td><td style="${td}"></td>${cellulesTrim}
      <td style="${td}font-weight:700;">${fmt(annuel?.moyenne_generale)}</td></tr>`;
  }
  const enteteGauche = `
    <div style="font-size:11px;line-height:1.9;margin-bottom:6px;">
      <div style="font-size:13px;font-weight:700;">${L('ANNÉE SCOLAIRE', 'SCHOOL YEAR')} ${annee}</div>
      <div>${L('Classe', 'Class')} : <b>${classe?.lib_classe || etudiant?.lib_classe || ''}</b></div>
      ${anglo ? '' : `<div>Institut : <b>${etabData?.sigle || etabData?.lib_etab || ''}</b></div>`}
      <div>${L('M.', 'Class Teacher')} : <b>${classe?.nom_titulaire || ''}</b>
        &nbsp; ${L("Nom de l'élève", 'Name of Pupil')} : <b>${(etudiant?.nom || '').toUpperCase()} ${etudiant?.prenom || ''}</b></div>
    </div>`;
  const pageGauche = `
    <div style="padding-bottom:12px;border-bottom:1px dashed #999;">
      ${enteteGauche}
      <table style="width:100%;border-collapse:collapse;">
        <thead><tr>
          <th style="${th}text-align:left;width:150px;">${L("MATIÈRES D'ÉDUCATION ET D'ENSEIGNEMENT", 'SUBJECTS')}</th>
          <th style="${th}width:24px;">${L('Sur', 'Max')}</th>
          ${mois.map(m => `<th style="${th}">${(MOIS_COURTS[m.lib_periode] || [m.lib_periode, nomMois(m)])[anglo ? 1 : 0]}</th>`).join('')}
          <th style="${th}">${L('Moy. annuelle', 'Annual')}</th>
        </tr></thead>
        <tbody>${lignes}</tbody>
      </table>
    </div>`;

  // ── Page de droite : appréciations mensuelles et décision ──
  const logo = etabData?.logo ? await fetchPhotoBase64(etabData.logo) : null;
  const res = decision?.resultat;
  const groupe = GROUPES_CARNET.find(g => g.de.includes(annuel?.appreciation_travail));
  const case_ = coche => `<span style="display:inline-block;width:9px;height:9px;border:1px solid #333;margin-right:4px;vertical-align:middle;text-align:center;line-height:8px;font-size:8px;">${coche ? '✔' : ''}</span>`;
  const appreciationsMois = `
    <table style="width:100%;border-collapse:collapse;margin-top:6px;">
      <thead><tr>
        <th style="${th}">${L('MOIS', 'MONTH')}</th><th style="${th}">${L("APPRÉCIATIONS DE L'INSTITUT", 'TEACHER REMARKS')}</th>
        <th style="${th}">${L('VISA DU DIRECTEUR', 'HEAD TEACHER')}</th><th style="${th}">${L('VISA DES PARENTS', 'PARENTS')}</th>
      </tr></thead>
      <tbody>${mois.map((m, i) => `<tr>
        <td style="${td}text-align:left;padding-left:5px;height:19px;">${nomMois(m)}</td>
        <td style="${td}font-weight:700;font-size:10px;">${rempli(m) ? appreciation(resMois[i]?.appreciation_generale) : ''}</td>
        <td style="${td}"></td><td style="${td}"></td></tr>`).join('')}</tbody>
    </table>`;
  const ligneDecision = (lib, valeur) => `<div style="margin:3px 0;">${lib} <span style="display:inline-block;min-width:90px;border-bottom:1px dotted #555;font-weight:700;">${valeur || ''}</span></div>`;
  const decisionBloc = `
    <div style="margin-top:8px;border:1px solid #333;">
      <div style="text-align:center;font-weight:700;font-size:11px;padding:4px;border-bottom:1px solid #333;">
        ${L('DÉCISION DU CONSEIL DES MAÎTRES', 'DISCIPLINARY COUNCIL')}</div>
      <div style="display:flex;font-size:9.5px;">
        <div style="flex:1.4;padding:5px 7px;border-right:1px solid #333;">
          ${ligneDecision(L('ADMIS(E) AU', 'PROMOTED TO'), res === 'ADMIS' ? (suivante?.lib_classe || '') : '')}
          ${ligneDecision(L('REDOUBLE LE', 'NOT PROMOTED'), res === 'REDOUBLE' ? (classe?.lib_classe || '') : '')}
          ${ligneDecision(L('EXCLU(E) POUR', 'DISMISSED FOR'), res === 'EXCLU' ? (decision?.observations || '') : '')}
          ${anglo ? '' : `<div style="text-align:center;font-weight:700;margin:5px 0 2px;">GROUPE</div>
          <div style="display:grid;grid-template-columns:1fr 1fr;gap:1px 8px;">
            ${GROUPES_CARNET.map(g => `<div>${case_(g === groupe)}${g.fr}</div>`).join('')}</div>
          ${ligneDecision('RÉSULTAT', res === 'ADMIS' ? 'Admis(e)' : res === 'REDOUBLE' ? 'Redouble' : res === 'EXCLU' ? 'Exclu(e)' : '')}`}
          ${anglo ? `<div style="margin-top:14px;">the class Teacher</div><div style="height:26px;"></div>` : ''}
        </div>
        <div style="flex:1;padding:5px 7px;text-align:center;">
          <div style="font-weight:700;">${L('APPRÉCIATION GÉNÉRALE', 'GENERAL REMARKS')}</div>
          <div style="font-size:13px;font-weight:700;margin:6px 0;">${appreciation(annuel?.appreciation_generale)}</div>
          <div style="margin-top:8px;">${L(`${(etabData?.ville || '').toUpperCase()}, le`, `${(etabData?.ville || '').toUpperCase()}, THE`)}
            ${new Date().toLocaleDateString(anglo ? 'en-GB' : 'fr-FR')}</div>
          <div style="font-weight:700;">${L('Le Directeur / La Directrice', 'The Head Teacher')}</div>
          <div style="height:34px;"></div>
          <div style="font-size:8.5px;">${etabData?.directeur || ''}</div>
        </div>
      </div>
    </div>`;
  const pageDroite = `
    <div style="padding-top:12px;">
      <div style="display:flex;align-items:center;gap:8px;">
        ${logo ? `<img src="${logo}" style="height:46px;max-width:60px;object-fit:contain;"/>` : ''}
        <div style="flex:1;">
          <div style="font-size:11px;font-weight:800;color:#1F3864;text-transform:uppercase;">${etabData?.lib_etab || ''}</div>
          ${etabData?.devise ? `<div style="font-size:8px;font-style:italic;color:#1F3864;">${etabData.devise}</div>` : ''}
          <div style="font-size:9px;letter-spacing:1px;">${L('CARNET DE NOTES', 'REPORT BOOK')}</div>
        </div>
        <div style="font-size:10px;">Division : <b>${(classe?.lib_classe || '').match(/\s([A-Z])$/)?.[1] || ''}</b></div>
      </div>
      <div style="font-size:15px;font-weight:700;margin:6px 0 2px;border-bottom:1px dotted #555;">
        ${(etudiant?.nom || '').toUpperCase()} ${etudiant?.prenom || ''}</div>
      ${appreciationsMois}
      ${decisionBloc}
    </div>`;

  const html = `
    <div style="font-family:Arial,sans-serif;color:#111;background:#fff;width:760px;padding:16px 18px;">
      ${pageGauche}${pageDroite}
    </div>`;

  const el = document.createElement('div');
  el.innerHTML = html;
  document.body.appendChild(el);
  const result = await exportSinglePage(el, `bulletin_${mle || 'eleve'}.pdf`, { scale: 1.6 });
  document.body.removeChild(el);
  return result;
};

// ── Primaire : bulletin par compétences (modèle du bulletin du G.S.B.D) ──────────
// Pour les écoles dont le modèle de bulletin est « par compétences »
// (Etablissement.bulletin_primaire, commande passer_competences). A4 portrait, un bulletin
// par trimestre comme le modèle papier : logo et nom de l'école, « Bulletin de notes
// <sigle> », classe, effectif et année ; sous-matières groupées par domaine (étiquette
// verticale « Communications », « Mathématique »…) et par compétence, avec leur barème ;
// colonnes : les deux séquences du trimestre (note sur le barème, appréciation A+ / A /
// ECA / NA), puis le trimestre (note, appréciation, rang dans la matière) ; en bas : total,
// moyenne, résultat, position, absences, prochaine rentrée et signatures. Bilan annuel :
// les trois trimestres puis l'année. Le bulletin se remplit jusqu'à la période demandée ;
// tous les chiffres viennent de /api/evaluations/moyennes/ (api/notes.py).
// Groupes du modèle : étiquette du domaine [fr, en], titre de la compétence [fr, en] (vide :
// pas de ligne de titre), sous-matières. Un groupe sans domaine a son titre sur toute la largeur.
const COMPETENCES_PRIMAIRE = [
  { domaine: ['Communications', 'Communication'], titre: null,
    matieres: ['PRC_EXO', 'PRC_LEC', 'PRC_ECR', 'PRC_ORT', 'PRC_VOC', 'PRC_DIC', 'PRC_GRA', 'PRC_CNJ', 'PRC_PRE'] },
  { domaine: ['Culture<br/>Vie', 'Culture<br/>& Life'],
    titre: ['PRATIQUER AU MOINS UNE LANGUE NATIONALE', 'PRACTISE AT LEAST ONE NATIONAL LANGUAGE'], matieres: ['PRC_LCN'] },
  { domaine: ['Mathé-<br/>matique', 'Mathe-<br/>matics'],
    titre: ['UTILISER LES NOTIONS DE BASE EN MATHÉMATIQUES', 'USE BASIC NOTIONS OF MATHEMATICS'], matieres: ['PRC_CAL', 'PRC_PRB'] },
  { domaine: ['Science', 'Science'],
    titre: ['UTILISER LES NOTIONS DE BASE EN SCIENCES ET TECHNOLOGIE', 'USE BASIC NOTIONS OF SCIENCE AND TECHNOLOGY'],
    matieres: ['PRC_SVI', 'PRC_SPC', 'PRC_TEC', 'PRC_SAP', 'PRC_EDD'] },
  { domaine: ['Culture<br/>Géo', 'Culture<br/>& Geo.'], titre: ['PRATIQUER LES VALEURS SOCIALES', 'PRACTISE SOCIAL VALUES'],
    matieres: ['PRC_HIS', 'PRC_GEO'] },
  { domaine: ['Civisme', 'Civics'], titre: ['PRATIQUER LES VALEURS CITOYENNES', 'PRACTISE CIVIC VALUES'],
    matieres: ['PRC_MOR', 'PRC_CIV', 'PRC_DRD', 'PRC_REG'] },
  { domaine: ['Activités<br/>Artist. et<br/>Entrepr.', 'Arts &<br/>Entre-<br/>preneurship'],
    titre: ["DÉMONTRER L'AUTONOMIE, L'ESPRIT D'INITIATIVE ET D'ENTREPRENEURIAT", 'DEMONSTRATE AUTONOMY, INITIATIVE AND ENTREPRENEURSHIP'],
    matieres: ['PRC_ADO', 'PRC_AAP', 'PRC_ACA'] },
  { domaine: ['TIC', 'ICT'],
    titre: ["UTILISER LES CONCEPTS DE BASE ET LES OUTILS DES TECHNOLOGIES DE L'INFORMATION ET DE LA COMMUNICATION",
            'USE BASIC CONCEPTS AND TOOLS OF INFORMATION AND COMMUNICATION TECHNOLOGIES'], matieres: ['PRC_TIT', 'PRC_TIP'] },
  { domaine: ['E.P.S', 'P.E.'], titre: ['PRATIQUER LES ACTIVITÉS PHYSIQUES ET SPORTIVES', 'PRACTISE PHYSICAL AND SPORTS ACTIVITIES'],
    matieres: ['PRC_EPS'] },
  { domaine: null, titre: ['DÉVELOPPER LES ACTIVITÉS ARTISTIQUES', 'DEVELOP ARTISTIC ACTIVITIES'],
    matieres: ['PRC_DES', 'PRC_MUS', 'PRC_DRA'] },
];
// Libellés du modèle (ceux de la base sinon) ; aussi pour les lignes sans note.
const LIBS_COMPETENCES = { PRC_EXO: 'Expression orale et écrite', PRC_LEC: 'Lecture', PRC_ECR: 'Écriture / Copie',
  PRC_ORT: 'Orthographe', PRC_VOC: 'Vocabulaire', PRC_DIC: 'Dictée', PRC_GRA: 'Grammaire', PRC_CNJ: 'Conjugaison',
  PRC_PRE: "Production d'écrits", PRC_LCN: 'L.C.N.', PRC_CAL: 'Calcul rapide', PRC_PRB: 'Problèmes',
  PRC_SVI: 'Sciences de la vie', PRC_SPC: 'Sciences Phys./Chim.', PRC_TEC: 'Technologie', PRC_SAP: 'Sciences Agro./Psc.',
  PRC_EDD: "Éd. à l'Env. / Dév. durable", PRC_HIS: 'Histoire', PRC_GEO: 'Géographie', PRC_MOR: 'Éducation morale',
  PRC_CIV: 'Éducation civique', PRC_DRD: 'Droits et devoirs', PRC_REG: 'Règles et règlements',
  PRC_ADO: 'Activités domestiques', PRC_AAP: 'Activités agropast.', PRC_ACA: 'Art et création art.',
  PRC_TIT: 'TIC théorique', PRC_TIP: 'TIC pratique', PRC_EPS: 'E.P.S', PRC_DES: 'Dessin', PRC_MUS: 'Musique / Danse',
  PRC_DRA: 'Arts dramatiques' };

const generateBulletinCompetences = async (etudiant, resultat, etabData, ctx) => {
  const { default: api } = await import('./api');
  const liste = r => r.data?.results ?? r.data ?? [];
  const mle = etudiant?.mle_etudiant || resultat?.mle_etudiant;
  const jour = d => String(d || '').slice(0, 10);

  // ── Périodes : trimestres du primaire et leurs séquences ──
  const [periodes, classe, annees, inscriptions] = await Promise.all([
    api.get('/api/periodes/', { params: { page_size: 500 } }).then(liste).catch(() => []),
    api.get(`/api/classes/${ctx.code_classe}/`).then(r => r.data).catch(() => ({})),
    api.get('/api/annees/', { params: { page_size: 100 } }).then(liste).catch(() => []),
    api.get(`/api/etudiants/${mle}/inscriptions/`).then(liste).catch(() => []),
  ]);
  const parId = id => periodes.find(p => String(p.code_periode) === String(id));
  const periode = ctx.code_periode ? parId(ctx.code_periode) : null;
  const codeAnnee = ctx.code_annee || periode?.code_annee || parId(periode?.periode_parent)?.code_annee || '';
  const parDate = (a, b) => jour(a.date_debut).localeCompare(jour(b.date_debut));
  const trimestres = periodes.filter(p => p.code_annee === codeAnnee && !p.periode_parent && p.type_etab === 'PRIMAIRE'
                                          && p.type_periode !== 'EXAMENS_OFFICIELS').sort(parDate);
  const sequencesDe = t => periodes.filter(p => String(p.periode_parent) === String(t.code_periode)
                                                && String(p.lib_periode).startsWith('Séquence')).sort(parDate);
  const numero = p => Number(String(p.lib_periode).match(/\d+/)?.[0]) || 1;
  // Année notée par mois (avant le passage de l'école aux compétences) : carnet mensuel.
  if (!trimestres.some(t => sequencesDe(t).length)) return generateBulletinPrimaire(etudiant, resultat, etabData, ctx);

  // Colonnes : les séquences du trimestre puis le trimestre ; au bilan annuel, les
  // trimestres puis l'année. Une séquence demandée seule remplit son trimestre jusqu'à elle.
  const annuelDemande = Boolean(ctx.code_annee);
  const trimestre = annuelDemande ? null
    : (periode?.periode_parent ? parId(periode.periode_parent) : periode) || trimestres[0];
  const en = n => `${n}${({ 1: 'st', 2: 'nd', 3: 'rd' })[n] || 'th'}`;
  const sous = annuelDemande
    ? trimestres.map((t, i) => ({ p: t, lib: [`${i ? `${i + 1}ème` : '1er'} Trimestre`, `${en(i + 1)} Term`] }))
    : sequencesDe(trimestre).map(s => {
        const n = numero(s);
        return { p: s, lib: [`${n === 1 ? '1ère' : `${n}ème`} Séquence`, `${en(n)} Sequence`] };
      });
  const iTrim = trimestres.indexOf(trimestre);
  const principal = annuelDemande ? { lib: ['Année', 'Year'] }
    : { p: trimestre, lib: [`${iTrim ? `${iTrim + 1}ème` : '1er'} Trimestre`, `${en(iTrim + 1)} Term`] };
  const limite = annuelDemande ? '9999' : jour(periode?.date_fin) || '9999';
  // Bilan annuel : un trimestre pas encore commencé reste vide.
  const aujourdhui = new Date().toISOString().slice(0, 10);
  const rempli = c => jour(c.p.date_debut) <= (annuelDemande ? aujourdhui : limite);

  const moyennes = params => api.get('/api/evaluations/moyennes/', { params: { code_classe: ctx.code_classe, mle_etudiant: mle, ...params } })
    .then(r => r.data?.[0] || null).catch(() => null);
  const assiduite = (debut, fin) => api.get(`/api/etudiants/${mle}/assiduite/`, { params: { debut, fin } })
    .then(r => r.data).catch(() => null);
  const borne = (a, b) => [jour(a.date_debut), jour(b.date_fin)];
  const [resSous, absSous, resPrincipal, absPrincipal] = await Promise.all([
    Promise.all(sous.map(c => rempli(c) ? moyennes({ code_periode: c.p.code_periode }) : null)),
    Promise.all(sous.map(c => rempli(c) ? assiduite(...borne(c.p, c.p)) : null)),
    annuelDemande ? resultat || moyennes({ code_annee: codeAnnee })
      : (jour(trimestre.date_fin) <= limite || jour(periode?.date_fin) === jour(trimestre.date_fin)
          ? moyennes({ code_periode: trimestre.code_periode }) : null),
    annuelDemande ? (trimestres.length ? assiduite(...borne(trimestres[0], trimestres[trimestres.length - 1])) : null)
      : (jour(trimestre.date_fin) <= limite ? assiduite(...borne(trimestre, trimestre)) : null),
  ]);
  const coefsGrille = (codeAnnee && classe?.niveau_scolaire)
    ? await api.get('/api/coefficients/', { params: { code_annee: codeAnnee, niveau_scolaire: classe.niveau_scolaire,
        serie: '', page_size: 500 } })
      .then(r => Object.fromEntries(liste(r).map(c => [c.code_matiere?.code_matiere || c.code_matiere, c.coef]))).catch(() => ({}))
    : {};
  const decision = annuelDemande
    ? await api.get('/api/decisions/', { params: { mle_etudiant: mle, code_annee: codeAnnee } }).then(r => liste(r)[0]).catch(() => null)
    : null;
  const anneeDe = i => i.code_annee?.code_annee || i.code_annee;
  const suivante = inscriptions.filter(i => anneeDe(i) > codeAnnee).sort((a, b) => anneeDe(a).localeCompare(anneeDe(b)))[0];
  // Prochaine rentrée : début du trimestre suivant, ou de l'année suivante.
  const apres = annuelDemande ? null : trimestres[iTrim + 1];
  const anneeSuivante = annees.filter(a => a.code_annee > codeAnnee).sort((a, b) => a.code_annee.localeCompare(b.code_annee))[0];
  const rentree = apres?.date_debut || anneeSuivante?.date_deb;

  // ── Langue : celle de la classe ──
  const anglo = classe?.systeme === 'ANGLOPHONE' || (!classe?.systeme && etabData?.systeme === 'ANGLOPHONE');
  const L = (fr, en) => (anglo ? en : fr);
  const LL = paire => (paire ? paire[anglo ? 1 : 0] : '');
  const virgule = s => (anglo ? s : s.replace('.', ','));
  const nombre = v => (v === null || v === undefined || v === '') ? '' : virgule(String(Math.round(Number(v) * 100) / 100));
  const fmt = v => (v === null || v === undefined || v === '') ? '' : virgule(Number(v).toFixed(2));
  const rangTxt = (r, eff) => r ? `${String(r).padStart(2, '0')}${anglo ? '' : 'e'}${eff ? `/${eff}` : ''}` : '';

  // ── Matières : compétences du modèle, puis les autres matières notées ──
  const resultats = [...resSous, resPrincipal];
  const libelles = new Map();
  resultats.flatMap(r => r?.matieres || []).forEach(m => libelles.set(m.code_matiere, m.lib_matiere));
  const dansModele = new Set(COMPETENCES_PRIMAIRE.flatMap(g => g.matieres));
  const autres = [...libelles.keys()].filter(c => !dansModele.has(c)).sort((a, b) => libelles.get(a).localeCompare(libelles.get(b)));
  // Les compétences du modèle ne s'affichent que pour une classe qui suit ce programme ; une
  // classe anglophone ou de maternelle n'a que ses propres matières.
  const suitProgramme = [...Object.keys(coefsGrille), ...libelles.keys()].some(c => dansModele.has(c));
  const groupes = [
    ...(suitProgramme ? COMPETENCES_PRIMAIRE : []),
    ...(autres.length ? [{ domaine: null, titre: suitProgramme ? ['AUTRES MATIÈRES', 'OTHER SUBJECTS'] : ['MATIÈRES', 'SUBJECTS'],
                           matieres: autres }] : []),
  ];
  const libDe = code => (anglo ? libelles.get(code) : null) || LIBS_COMPETENCES[code] || libelles.get(code) || code;
  const bar = code => (coefsGrille[code] ? coefsGrille[code] * 10 : null);
  const matDe = (res, code) => res?.matieres?.find(x => x.code_matiere === code);
  const surBar = (res, code) => {
    const m = matDe(res, code);
    return m?.moyenne === null || m?.moyenne === undefined || !bar(code) ? '' : nombre(m.moyenne * bar(code) / 20);
  };
  const totalBar = groupes.reduce((s, g) => s + g.matieres.reduce((t, c) => t + (bar(c) || 0), 0), 0);
  const totalDe = res => {
    if (res?.total_points === undefined || res?.total_points === null) return '';
    const max = (res.total_poids || 0) * 10;
    return nombre(res.total_points / 2) + (max && max !== totalBar ? `<span style="font-weight:400;font-size:7px;">/${max}</span>` : '');
  };
  const resultatDe = res => res?.moyenne_generale === null || res?.moyenne_generale === undefined ? ''
    : res.moyenne_generale >= 10 ? L('ADMIS(E)', 'PASSED') : L('ÉCHOUÉ(E)', 'FAILED');
  const decisionAnnuelle = { ADMIS: L('ADMIS(E)', 'PROMOTED'), REDOUBLE: L('REDOUBLE', 'REPEATS'), EXCLU: L('EXCLU(E)', 'DISMISSED') };
  const absencesDe = a => a ? (a.demi_journees_justifiees || 0) + (a.demi_journees_non_justifiees || 0) : '';

  // ── Tableau (couleurs du modèle : bleu nuit et bleu clair) ──
  const NUIT = '#1F3864', CLAIR = '#c9daf8';
  const B = `border:1px solid ${NUIT};`;
  const th = `${B}padding:3px 2px;font-size:9px;text-align:center;background:${CLAIR};color:${NUIT};font-weight:700;`;
  const td = `${B}padding:1px 3px;font-size:9.5px;text-align:center;height:15px;color:#111;white-space:nowrap;overflow:hidden;`;
  const tdLib = `${td}text-align:left;font-weight:600;color:${NUIT};`;
  const LARGEUR = 724, L_DOM = 32, L_MAT = 168, L_BAR = 30, L_RANG = 34;
  const nbCellules = (sous.length + 1) * 2;
  const lCell = Math.floor((LARGEUR - L_DOM - L_MAT - L_BAR - L_RANG) / nbCellules);
  const colgroup = `<colgroup><col style="width:${L_DOM}px"/><col style="width:${L_MAT}px"/><col style="width:${L_BAR}px"/>
    ${Array.from({ length: nbCellules }, (_, i) => `<col style="width:${i % 2 ? lCell + 8 : lCell - 8}px"/>`).join('')}
    <col style="width:${L_RANG}px"/></colgroup>`;
  const nbCol = 3 + nbCellules + 1;
  // Étiquette du domaine écrite de bas en haut (html2canvas ignore writing-mode : rotation).
  const vertical = texte => `<div style="position:absolute;left:50%;top:50%;transform:translate(-50%,-50%) rotate(-90deg);
      font-size:8.5px;font-weight:700;color:${NUIT};white-space:nowrap;line-height:1.05;text-align:center;">${texte}</div>`;
  const celluleSous = (res, code, i) => rempli(sous[i])
    ? `<td style="${td}">${surBar(res, code)}</td><td style="${td}">${matDe(res, code)?.appreciation || ''}</td>`
    : `<td style="${td}"></td><td style="${td}"></td>`;
  const lignesMatiere = (code, avecDomaine) => `
      <td ${avecDomaine ? '' : 'colspan="2"'} style="${tdLib}">${libDe(code)}</td>
      <td style="${td}font-weight:700;color:${NUIT};">${bar(code) ?? ''}</td>
      ${sous.map((c, i) => celluleSous(resSous[i], code, i)).join('')}
      <td style="${td}font-weight:700;">${surBar(resPrincipal, code)}</td>
      <td style="${td}">${matDe(resPrincipal, code)?.appreciation || ''}</td>
      <td style="${td}">${rangTxt(matDe(resPrincipal, code)?.rang)}</td>`;

  let corps = '';
  groupes.forEach(g => {
    const n = g.matieres.length + (g.titre ? 1 : 0);
    if (g.domaine) {
      const premiere = g.titre
        ? `<td colspan="${nbCol - 1}" style="${th}text-align:left;padding-left:6px;">${LL(g.titre)}</td>`
        : lignesMatiere(g.matieres[0], true);
      corps += `<tr><td rowspan="${n}" style="${B}background:#fff;padding:0;position:relative;">${vertical(LL(g.domaine))}</td>${premiere}</tr>`;
      (g.titre ? g.matieres : g.matieres.slice(1)).forEach(code => { corps += `<tr>${lignesMatiere(code, true)}</tr>`; });
    } else {
      corps += `<tr><td colspan="${nbCol}" style="${th}text-align:left;padding-left:6px;">${LL(g.titre)}</td></tr>`;
      g.matieres.forEach(code => { corps += `<tr>${lignesMatiere(code, false)}</tr>`; });
    }
  });
  corps += `<tr><td colspan="2" style="${tdLib}">ATTITUDE</td><td style="${td}"></td>
    ${Array.from({ length: nbCellules + 1 }, () => `<td style="${td}"></td>`).join('')}</tr>`;
  // Lignes du bas : libellé centré, puis une case par colonne de période.
  const ligneBas = (lib, barTxt, f, principalTxt) => `<tr>
      <td colspan="2" style="${td}font-weight:700;color:${NUIT};">${lib}</td>
      <td style="${td}font-weight:700;color:${NUIT};">${barTxt ?? ''}</td>
      ${sous.map((c, i) => `<td colspan="2" style="${td}font-weight:700;">${rempli(c) ? (f(resSous[i], absSous[i]) ?? '') : ''}</td>`).join('')}
      <td colspan="3" style="${td}font-weight:700;">${principalTxt ?? ''}</td></tr>`;
  const eff = r => r?.effectif;
  corps += ligneBas('TOTAL', totalBar || '', res => totalDe(res), totalDe(resPrincipal));
  corps += ligneBas(L('MOYENNE', 'AVERAGE'), 20, res => fmt(res?.moyenne_generale), fmt(resPrincipal?.moyenne_generale));
  corps += ligneBas(L('RÉSULT.', 'RESULT'), '', res => resultatDe(res),
    decision ? decisionAnnuelle[decision.resultat] || decision.resultat : resultatDe(resPrincipal));
  corps += ligneBas('POSITION', '', res => rangTxt(res?.rang, eff(res)), rangTxt(resPrincipal?.rang, eff(resPrincipal)));
  corps += ligneBas('ABSENCES', '', (res, a) => absencesDe(a), absencesDe(absPrincipal));
  const ligneLarge = (lib, contenu, hauteur) => `<tr><td colspan="3" style="${td}font-weight:700;color:${NUIT};height:${hauteur}px;">${lib}</td>
      <td colspan="${nbCellules + 1}" style="${td}text-align:left;padding-left:8px;font-weight:700;">${contenu || ''}</td></tr>`;
  const dateRentree = rentree ? new Date(rentree).toLocaleDateString(anglo ? 'en-GB' : 'fr-FR') : '';
  corps += ligneLarge(L('PROCHAINE RENTRÉE', 'NEXT TERM BEGINS'), dateRentree
    + (annuelDemande && decision?.resultat === 'ADMIS' && suivante ? ` — ${L('Admis(e) en', 'Promoted to')} ${suivante.lib_classe || ''}` : ''), 17);
  corps += ligneLarge(L('SIGNATURE DES PARENTS', 'SIGNATURE OF PARENTS'), '', 24);
  corps += ligneLarge(L("SIGNATURE DE L'ENSEIGNANT", 'SIGNATURE OF TEACHER'),
    `<span style="font-weight:400;font-size:8.5px;">${classe?.nom_titulaire || ''}</span>`, 24);

  const entete = `
    <thead>
      <tr>
        <th rowspan="2" colspan="2" style="${th}font-size:10px;">${L('DÉPARTEMENT ENSEIGNANT', 'TEACHING DEPARTMENT')}</th>
        <th rowspan="2" style="${th}">${L('Bar.', 'Max')}</th>
        ${sous.map(c => `<th colspan="2" style="${th}font-size:10px;">${LL(c.lib)}</th>`).join('')}
        <th colspan="3" style="${th}font-size:10px;">${LL(principal.lib)}</th>
      </tr>
      <tr>${sous.map(() => `<th style="${th}">Note</th><th style="${th}">${L('Appréciations', 'Remarks')}</th>`).join('')}
        <th style="${th}">Note</th><th style="${th}">${L('Appréciations', 'Remarks')}</th><th style="${th}">${L('Rang', 'Rank')}</th></tr>
    </thead>`;

  // ── En-tête du modèle : logo, nom de l'école, sigle, titre ──
  const logo = etabData?.logo ? await fetchPhotoBase64(etabData.logo) : null;
  const sigle = etabData?.sigle || '';
  const effectif = resultats.find(r => r?.effectif)?.effectif || '';
  const [annee1, annee2] = codeAnnee.split('-');
  const nomEleve = `${(etudiant?.nom || '').toUpperCase()} ${etudiant?.prenom || ''}`.trim();
  const html = `
    <div style="font-family:Arial,sans-serif;color:#111;background:#fff;width:${LARGEUR}px;padding:16px 18px;">
      <div style="display:flex;align-items:center;gap:10px;">
        <div style="width:110px;">${logo ? `<img src="${logo}" style="height:84px;max-width:108px;object-fit:contain;"/>` : ''}</div>
        <div style="flex:1;text-align:center;color:${NUIT};">
          <div style="font-size:20px;font-weight:800;text-transform:uppercase;line-height:1.15;">${etabData?.lib_etab || ''}</div>
          ${sigle ? `<div style="font-size:18px;font-weight:800;">(${sigle})</div>` : ''}
          ${etabData?.devise ? `<div style="font-size:8.5px;font-style:italic;">${etabData.devise}</div>` : ''}
          <div style="font-size:18px;font-weight:800;margin-top:5px;">${L('Bulletin de notes', 'Report card')} ${sigle}</div>
        </div>
        <div style="width:110px;"></div>
      </div>
      <div style="display:flex;justify-content:space-between;align-items:flex-end;margin:8px 0 3px;color:${NUIT};font-weight:700;font-size:11px;">
        <span style="font-size:16px;color:#2E74B5;">${classe?.lib_classe || etudiant?.lib_classe || ''}</span>
        <span>${L('EFFECTIF', 'ENROLMENT')} : ${effectif}</span>
        <span>${L('ANNÉE SCOLAIRE', 'SCHOOL YEAR')} ${annee1 || ''} / ${annee2 || ''}</span>
      </div>
      <div style="display:flex;gap:24px;font-size:10.5px;color:${NUIT};margin-bottom:5px;">
        <span>${L("Nom de l'élève", 'Name of pupil')} : <b style="color:#111;">${nomEleve}</b></span>
        <span>${L('Matricule', 'Reg. No.')} : <b style="color:#111;">${mle || ''}</b></span>
      </div>
      <table style="width:${LARGEUR}px;border-collapse:collapse;table-layout:fixed;border:2px solid ${NUIT};">
        ${colgroup}${entete}<tbody>${corps}</tbody></table>
      <table style="width:${LARGEUR}px;border-collapse:collapse;border:2px solid ${NUIT};border-top:none;">
        <tr><td style="${B}width:${L_DOM + L_MAT + L_BAR}px;height:70px;text-align:center;font-weight:700;font-size:9.5px;color:${NUIT};">
          ${L("SIGNATURE DU CHEF D'ÉTABLISSEMENT", 'SIGNATURE OF HEAD TEACHER')}</td>
          <td style="${B}vertical-align:bottom;padding:4px 8px;font-size:9px;">${etabData?.directeur || ''}</td></tr>
      </table>
      <div style="font-size:7.5px;color:#444;margin-top:3px;">
        ${L('Appréciations', 'Remarks')} : A+ ${L('Expert', 'Expert')} (18-20) · A ${L('Acquis', 'Acquired')} (15-17)
        · ECA ${L("En cours d'acquisition", 'Acquiring')} (10-14) · NA ${L('Non acquis', 'Not acquired')} (0-9)</div>
    </div>`;

  const el = document.createElement('div');
  el.innerHTML = html;
  document.body.appendChild(el);
  const result = await exportSinglePage(el, `bulletin_${mle || 'eleve'}.pdf`, { scale: 1.8 });
  document.body.removeChild(el);
  return result;
};

// ── Supérieur : relevé de notes LMD (modèle du relevé d'ESMATA) ────────────────
// En-tête République du Cameroun / MINESUP et école, identité bilingue (domaine, mention,
// parcours, niveau), puis pour chaque semestre les UE et leurs éléments constitutifs (ECUE)
// avec moyenne, crédits, grade et année, la synthèse du semestre (crédits validés sur 30,
// moyenne semestrielle, grade, MGP sur 4), et le bilan annuel avec la décision du jury.
// Tous les chiffres viennent de /api/evaluations/releve/ (notes.releve_lmd). Une période
// (semestre) choisie limite le relevé à ce semestre.
// Cycle d'après son libellé (les codes diffèrent d'une école à l'autre : BTS, CYC_BTS…) :
// [motif, sigle du niveau, intitulé anglais, intitulé français].
const CYCLES_LMD = [[/bts|brevet/i, 'BTS', 'HIGHER NATIONAL DIPLOMA', 'BREVET DE TECHNICIEN SUPÉRIEUR'],
                    [/licence|bachelor|\bL[1-3]\b/i, 'Licence', "BACHELOR'S DEGREE", 'LICENCE'],
                    [/master|\bM[12]\b/i, 'Master', "MASTER'S DEGREE", 'MASTER']];
const DECISIONS_JURY = {
  ADMIS: ['ADMIS(E)', 'PASSED'], AJOURNE: ['AJOURNÉ(E)', 'FAILED'], REDOUBLE: ['REDOUBLE', 'REPEATS'],
  EXCLU: ['EXCLU(E)', 'DISMISSED'],
};

const generateReleveSuperieur = async (etudiant, etabData, ctx) => {
  const { default: api } = await import('./api');
  const liste = r => r.data?.results ?? r.data ?? [];
  const mle = etudiant?.mle_etudiant;
  const periodes = ctx.code_periode ? await api.get('/api/periodes/', { params: { page_size: 500 } }).then(liste).catch(() => []) : [];
  const periode = periodes.find(p => String(p.code_periode) === String(ctx.code_periode));
  const codeAnnee = ctx.code_annee || periode?.code_annee || '';
  const [classe, releves, decisions, inscriptions] = await Promise.all([
    api.get(`/api/classes/${ctx.code_classe}/`).then(r => r.data).catch(() => ({})),
    api.get('/api/evaluations/releve/', { params: { code_classe: ctx.code_classe, code_annee: codeAnnee, mle_etudiant: mle } })
      .then(r => r.data || []).catch(() => []),
    api.get('/api/decisions/', { params: { mle_etudiant: mle, code_annee: codeAnnee } }).then(liste).catch(() => []),
    api.get(`/api/etudiants/${mle}/inscriptions/`).then(liste).catch(() => []),
  ]);
  const releve = releves[0] || { semestres: [] };
  // Cycle de l'étudiant : celui de son inscription (un étudiant entré directement en Licence
  // suit une classe de niveau 1 du BTS), à défaut celui de la classe.
  const inscription = inscriptions.find(i => (i.code_annee?.code_annee || i.code_annee) === codeAnnee);
  const autreCycle = inscription?.lib_cycle && inscription.lib_cycle !== classe?.lib_cycle;
  const libCycleSource = inscription?.lib_cycle || classe?.lib_cycle || '';
  const semestres = periode ? releve.semestres.filter(s => String(s.code_periode) === String(periode.code_periode)) : releve.semestres;
  const decision = decisions.find(d => d.session === 'RATTRAPAGE') || decisions.find(d => d.session === 'NORMALE');

  const n2 = v => (v === null || v === undefined || v === '') ? '' : Number(v).toFixed(2).replace('.', ',');
  const dateFr = d => d ? new Date(String(d).slice(0, 10) + 'T00:00:00').toLocaleDateString('fr-FR') : '';
  const logo = etabData?.logo ? await fetchPhotoBase64(etabData.logo) : null;
  const sigle = etabData?.sigle || etabData?.lib_etab || '';
  const rang = semestres[0] ? Math.ceil(semestres[0].numero / 2) : '';
  // Intitulé du cycle sans son sigle (« BTS – Brevet de… » → « Brevet de… »), et niveau : le
  // niveau interne s'il est parlant (« BTS 2 », « Licence 3 (L3) »), sinon sigle + année.
  // Le niveau fait foi quand il est parlant : un cycle « Licence-Master-Doctorat » contient les deux.
  const niveauParlant = !autreCycle && classe?.lib_niveau && !/^niveau\b/i.test(classe.lib_niveau) ? classe.lib_niveau : '';
  const trouve = texte => CYCLES_LMD.find(([motif]) => motif.test(texte || ''));
  const cycleLmd = trouve(niveauParlant) || trouve(libCycleSource) || [];
  const libCycle = /\blmd\b/i.test(libCycleSource) && cycleLmd[3]
    ? cycleLmd[3] : libCycleSource.split(/\s+[—–-]\s+/).pop();
  const niveau = niveauParlant || `${cycleLmd[1] || (classe?.code_cycle || '').replace(/^CYC_/, '')} ${rang}`;
  const bi = (fr, en) => `${fr} <i style="font-weight:400;color:#555;font-size:7.5px;">/ ${en}</i>`;

  // ── En-tête ──
  const entete = `
    <div style="display:flex;justify-content:space-between;align-items:flex-start;">
      <div style="font-size:7.5px;line-height:1.35;color:#333;">
        <b>RÉPUBLIQUE DU CAMEROUN</b><br/><i>Paix – Travail – Patrie</i><br/><b>REPUBLIC OF CAMEROON</b><br/>
        <i>Peace – Work – Fatherland</i><br/>MINISTÈRE DE L'ENSEIGNEMENT SUPÉRIEUR<br/>MINISTRY OF HIGHER EDUCATION
      </div>
      <div style="text-align:right;">
        ${logo ? `<img src="${logo}" style="height:52px;max-width:140px;object-fit:contain;"/>` : ''}
        <div style="font-size:12px;font-weight:800;color:#1F3864;">${sigle}</div>
        <div style="font-size:7.5px;color:#555;max-width:220px;">${etabData?.lib_etab || ''}</div>
      </div>
    </div>
    <div style="text-align:center;margin:6px 0 4px;">
      <div style="font-size:15px;font-weight:800;letter-spacing:.5px;">CYCLE DE ${libCycle.toUpperCase()}</div>
      ${cycleLmd[2] ? `<div style="font-size:12px;font-weight:700;font-style:italic;">${cycleLmd[2]}</div>` : ''}
      <div style="font-size:11px;font-weight:700;">RELEVÉ DE NOTES / <i>TRANSCRIPT</i></div>
      <div style="font-size:8.5px;color:#444;">N° ${mle || ''}/${sigle}/SCO${codeAnnee}</div>
    </div>`;

  // ── Identité ──
  const ligneId = (lib, en, val) => `<tr><td style="padding:1px 4px;font-size:9px;white-space:nowrap;"><b>${lib}</b>
      <i style="font-size:7.5px;color:#555;">/ ${en}</i></td><td style="padding:1px 4px;font-size:9.5px;">: ${val || ''}</td></tr>`;
  const identite = `
    <div style="display:flex;gap:10px;margin:4px 0 6px;">
      <table style="border-collapse:collapse;flex:1.5;">
        ${ligneId('Nom(s) et Prénom(s)', 'Name & surname', `<b>${(etudiant?.nom || '').toUpperCase()} ${etudiant?.prenom || ''}</b>`)}
        ${ligneId('Date de naissance', 'Born on', dateFr(etudiant?.date_naiss))}
        ${ligneId('Matricule', 'Registration code', mle)}
        ${ligneId('Domaine', 'Area', (classe?.lib_faculte || '').toUpperCase())}
        ${ligneId('Mention', 'Specialisation', (classe?.lib_dep || '').toUpperCase())}
        ${ligneId('Parcours', 'Major', (classe?.lib_sp || '').toUpperCase())}
      </table>
      <table style="border-collapse:collapse;flex:1;">
        ${ligneId('À', 'At', (etudiant?.lieu || '').toUpperCase())}
        ${ligneId('Année académique', 'Academic year', codeAnnee)}
        ${ligneId('Niveau', 'Level', niveau)}
      </table>
    </div>`;

  // ── Tableau : UE et ECUE par semestre ──
  const th = 'border:1px solid #555;padding:2px 4px;font-size:8px;background:#e8edf3;';
  const td = 'border:1px solid #999;padding:1px 4px;font-size:8.5px;';
  const c = 'text-align:center;';
  let lignes = '';
  semestres.forEach(s => {
    s.ues.forEach(u => {
      u.ecues.forEach(e => {
        lignes += `<tr><td style="${td}">${e.code_matiere}</td><td style="${td}">${(e.lib_matiere || '').toUpperCase()}</td>
          <td style="${td}${c}${e.moyenne !== null && !e.valide ? 'color:#b71c1c;' : ''}">${n2(e.moyenne)}</td><td style="${td}${c}">${n2(e.credits)}</td>
          <td style="${td}${c}">${e.grade || ''}</td><td style="${td}${c}">${e.annee || ''}</td></tr>`;
      });
      lignes += `<tr style="font-weight:700;background:#f6f8fb;"><td style="${td}text-align:right;">UE :</td>
        <td style="${td}${c}">${(u.lib_ue || '').toUpperCase()}${u.capitalisee ? ' *' : ''}</td>
        <td style="${td}${c}${u.acquise ? '' : 'color:#b71c1c;'}">${n2(u.moyenne)}</td><td style="${td}${c}">${n2(u.credits)}</td>
        <td style="${td}${c}">${u.grade || ''}</td><td style="${td}${c}">${u.annee || ''}</td></tr>`;
    });
    lignes += `<tr style="font-weight:700;background:#dfe6ee;">
      <td style="${td}font-size:9.5px;">SEMESTRE ${s.numero}</td>
      <td style="${td}" colspan="5"><div style="display:flex;justify-content:space-between;gap:6px;font-size:8.5px;">
        <span>Total des crédits sur ${s.credits_total} : ${n2(s.credits_valides)}<br/><i style="font-weight:400;font-size:7px;">Total number of credits</i></span>
        <span>Moyenne semestrielle / 20 : ${n2(s.moyenne)}<br/><i style="font-weight:400;font-size:7px;">Grade point average</i></span>
        <span>Mention : ${s.grade || ''}<br/><i style="font-weight:400;font-size:7px;">Grade</i></span>
        <span>MGP/4 : ${n2(s.mgp)}<br/><i style="font-weight:400;font-size:7px;">GPA/4</i></span>
      </div></td></tr>`;
  });
  const tableau = `
    <table style="width:100%;border-collapse:collapse;">
      <thead><tr>
        <th style="${th}width:70px;">${bi('CODE', 'code')}</th><th style="${th}">${bi('ÉLÉMENTS CONSTITUTIFS', 'course components')}</th>
        <th style="${th}width:56px;">${bi('MOY/20', 'Mark')}</th><th style="${th}width:56px;">${bi('CRÉDIT', 'Credit')}</th>
        <th style="${th}width:50px;">${bi('GRADE', 'Grade')}</th><th style="${th}width:50px;">${bi('ANNÉE', 'Year')}</th>
      </tr></thead>
      <tbody>${lignes || `<tr><td colspan="6" style="${td}${c}color:#777;padding:10px;">Aucune note pour cette période.</td></tr>`}</tbody>
    </table>`;

  // ── Bilan annuel ──
  const res = decision?.resultat || releve.resultat;
  const [decFr, decEn] = DECISIONS_JURY[res] || ['', ''];
  const bilan = periode ? '' : `
    <div style="text-align:center;font-weight:700;font-size:10px;margin-top:8px;border:1px solid #555;border-bottom:none;padding:2px;">
      BILAN <i style="font-weight:400;">/ Overall result</i></div>
    <table style="width:100%;border-collapse:collapse;font-size:9.5px;">
      <tr><td style="${td}font-size:9.5px;"><b>Moyenne annuelle</b> <i style="font-size:7.5px;">/ Grade point average</i> : <b>${n2(releve.moyenne)}</b></td>
          <td style="${td}font-size:9.5px;"><b>Mention</b> <i style="font-size:7.5px;">/ Grade</i> : <b>${releve.grade || ''}</b></td>
          <td style="${td}font-size:9.5px;"><b>MGP/4</b> <i style="font-size:7.5px;">/ GPA</i> : <b>${n2(releve.mgp)}</b></td></tr>
      <tr><td style="${td}font-size:9.5px;"><b>Total des crédits validés</b> <i style="font-size:7.5px;">/ Total number of credits</i> :
            <b>${n2(releve.credits_valides)}</b></td>
          <td style="${td}font-size:9.5px;" colspan="2"><b>Décision du jury</b> <i style="font-size:7.5px;">/ Decision</i> :
            <b>${decFr}</b>${decEn ? ` <i style="font-size:8px;">(${decEn})</i>` : ''}</td></tr>
    </table>`;
  const capitalisees = semestres.some(s => s.ues.some(u => u.capitalisee));
  const pied = `
    ${capitalisees ? `<div style="font-size:7.5px;color:#555;margin-top:3px;">* UE capitalisée : acquise une année précédente (voir la colonne Année).</div>` : ''}
    <div style="text-align:right;font-size:9.5px;margin-top:8px;">Fait le : <b>${new Date().toLocaleDateString('fr-FR')}</b></div>
    <div style="display:flex;justify-content:space-between;align-items:flex-start;margin-top:6px;font-size:9.5px;">
      <div><b>Pour extrait conforme au procès-verbal du jury</b><br/><i style="font-size:8px;">Conforms with deliberations of the examination jury</i></div>
      <div style="text-align:center;min-width:200px;"><b>Le Responsable de l'${sigle}</b><br/><i style="font-size:8px;">The ${sigle} Official</i>
        <div style="height:46px;"></div><div style="font-size:8.5px;">${etabData?.directeur || ''}</div></div>
    </div>
    <div style="font-size:7.5px;color:#444;margin-top:10px;border-top:1px solid #bbb;padding-top:3px;display:flex;justify-content:space-between;gap:8px;">
      <span>${etabData?.numero_autorisation ? `N° création & ouverture / Creation and opening order : ${etabData.numero_autorisation}` : ''}</span>
      <span>${[etabData?.telephone || etabData?.tel, etabData?.email, etabData?.site_web].filter(Boolean).join(' · ')}</span>
    </div>
    <div style="font-size:7px;color:#666;margin-top:2px;">NB : Il n'est délivré qu'un exemplaire de ce relevé ; le titulaire peut en obtenir autant de copies certifiées conformes que nécessaire.
      <i>/ The owner can make as many certified true copies as he may need.</i></div>`;

  const html = `
    <div style="font-family:Arial,sans-serif;color:#111;background:#fff;width:760px;padding:16px 20px;">
      ${entete}${identite}${tableau}${bilan}${pied}
    </div>`;
  const el = document.createElement('div');
  el.innerHTML = html;
  document.body.appendChild(el);
  const result = await exportSinglePage(el, `releve_${mle || 'etudiant'}.pdf`, { scale: 1.6 });
  document.body.removeChild(el);
  return result;
};

// ── Bulletin de notes ─────────────────────────────────────────────────────────
// `resultat` : ligne de l'élève renvoyée par /api/evaluations/moyennes/ (api/notes.py) —
// moyennes par matière, poids (coefficient ou crédits), moyenne générale, rang, effectif,
// moyenne de classe, appréciations du primaire. Aucun calcul de moyenne ici : le bulletin
// affiche exactement les mêmes chiffres que les relevés et les délibérations.
//
// `contexte` ({ code_classe, code_periode | code_annee }) : au secondaire, il permet le
// bulletin au format officiel (voir generateBulletinSecondaire) ; sans lui, bulletin simple.
export const generateBulletin = async (etudiant, resultat, periode, etab, contexte = null) => {
  // Établissement (paramètre ou localStorage)
  const etabData   = etab || getEtabFromStorage();
  if (etabData?.type_etab === 'SECONDAIRE' && contexte?.code_classe) {
    return generateBulletinSecondaire(etudiant, resultat, etabData, contexte);
  }
  if (etabData?.type_etab === 'PRIMAIRE' && contexte?.code_classe) {
    // Modèle de l'école lu à jour (le cache local peut dater d'avant un changement).
    const { default: api } = await import('./api');
    const modele = await api.get('/api/etablissements/current/').then(r => r.data?.bulletin_primaire).catch(() => null);
    return (modele || etabData.bulletin_primaire) === 'COMPETENCES'
      ? generateBulletinCompetences(etudiant, resultat, etabData, contexte)
      : generateBulletinPrimaire(etudiant, resultat, etabData, contexte);
  }
  if (etabData?.type_etab === 'SUPERIEUR' && contexte?.code_classe) {
    return generateReleveSuperieur(etudiant, etabData, contexte);
  }
  const logoBase64 = etabData?.logo ? await fetchPhotoBase64(etabData.logo) : null;

  // Photo de profil étudiant
  const photoBase64 = etudiant?.photo_url ? await fetchPhotoBase64(etudiant.photo_url) : null;
  const photoHtml   = photoBase64
    ? `<img src="${photoBase64}" alt="Photo"
           style="width:99px;height:127px;object-fit:cover;display:block;border:1px solid #111;" />`
    : `<div style="width:99px;height:127px;display:flex;align-items:center;
                   justify-content:center;border:1px solid #999;
                   background:#f9f9f9;font-size:10px;color:#aaa;">Photo</div>`;

  const classeLib  = etudiant?.lib_classe || etudiant?.classe || '—';
  const nomComplet = [(etudiant?.nom || '').toUpperCase(), etudiant?.prenom || '']
    .filter(Boolean).join(' ') || resultat?.nom_etudiant || '—';

  const today    = new Date().toLocaleDateString('fr-FR');
  const heureStr = new Date().toLocaleTimeString('fr-FR', { hour: '2-digit', minute: '2-digit' });
  const typeEtabBulletin = etabData?.type_etab || 'SUPERIEUR';
  const chefSignatureBulletin = typeEtabBulletin === 'SUPERIEUR'
    ? `${getChefEtabLabel(typeEtabBulletin, 'signature')} des Études`
    : getChefEtabLabel(typeEtabBulletin, 'signature');

  // Primaire : chaque moyenne /20 est accompagnée de son appréciation A/ECA/NA.
  // Pré-bac : coefficients et points (moyenne × coef) ; supérieur : crédits LMD.
  const isPrimaire = typeEtabBulletin === 'PRIMAIRE';
  const isPreBac   = typeEtabBulletin !== 'SUPERIEUR';
  const poidsLabel = isPreBac ? 'Coef.' : 'Crédits';
  const APPRECIATION_LABEL = { A: 'Acquis', ECA: "En cours d'acquisition", NA: 'Non acquis' };
  const APPRECIATION_COLOR = { A: '#1b5e20', ECA: '#e65100', NA: '#b71c1c' };
  const fmt = v => (v === null || v === undefined) ? '—' : Number(v).toFixed(2);
  const mentionMatiere = moy => moy >= 16 ? 'Très Bien' : moy >= 14 ? 'Bien' : moy >= 12 ? 'Assez Bien' : moy >= 10 ? 'Passable' : 'Insuffisant';

  const matieres = resultat?.matieres || [];
  const moyenneGenerale = resultat?.moyenne_generale ?? null;
  const rang        = resultat?.rang ?? null;
  const totalEleves = resultat?.effectif ?? null;
  const classMoyenne = resultat?.moyenne_classe ?? null;
  const rangTexte = rang !== null
    ? `${rang}<sup>${rang === 1 ? 'er' : 'e'}</sup>${resultat?.ex_aequo ? ' ex æquo' : ''}${totalEleves ? ' / ' + totalEleves : ''}`
    : null;

  const appreciationHtml = (appre, taille = 11) => appre
    ? `<span style="font-weight:700;color:${APPRECIATION_COLOR[appre]};font-size:${taille}px;">${appre}</span>
       <span style="color:${APPRECIATION_COLOR[appre]};font-size:${taille - 1}px;"> — ${APPRECIATION_LABEL[appre]}</span>`
    : '—';

  const lignesMatieres = matieres.map((m, i) => {
    const bg    = i % 2 === 0 ? '#fff' : '#f9f9f9';
    const moy   = m.moyenne;
    const color = moy === null ? '#999' : moy >= 10 ? '#1b5e20' : '#b71c1c';
    const points = (isPreBac && moy !== null && m.poids) ? (moy * m.poids).toFixed(2) : '—';
    return `
      <tr style="background:${bg};border-bottom:1px solid #eee;">
        <td style="padding:5px 9px;font-size:11px;">${m.lib_matiere}</td>
        <td style="padding:5px 9px;text-align:center;color:#777;font-size:11px;">${m.nb_evals ?? '—'}</td>
        <td style="padding:5px 9px;text-align:center;color:#555;font-size:11px;">${m.poids ?? '—'}</td>
        <td style="padding:5px 9px;text-align:center;font-weight:700;color:${color};font-size:12px;">${moy !== null ? fmt(moy) + '/20' : (m.dispense ? 'Abs. justifiée' : '—')}</td>
        ${isPreBac ? `<td style="padding:5px 9px;text-align:center;color:#555;font-size:11px;">${points}</td>` : ''}
        <td style="padding:5px 9px;text-align:center;font-size:11px;color:${color};">
          ${isPrimaire ? appreciationHtml(m.appreciation) : (moy !== null ? mentionMatiere(moy) : '—')}
        </td>
      </tr>`;
  }).join('');

  // Ligne des totaux (pré-bac) : Σ coefficients et Σ points, comme sur les bulletins officiels.
  const totauxHtml = (isPreBac && resultat?.total_poids) ? `
      <tr style="background:#e8f5e9;font-weight:700;border-top:2px solid #2e7d32;">
        <td style="padding:6px 9px;font-size:11px;" colspan="2">TOTAUX</td>
        <td style="padding:6px 9px;text-align:center;font-size:11px;">${resultat.total_poids}</td>
        <td style="padding:6px 9px;text-align:center;font-size:11px;"></td>
        <td style="padding:6px 9px;text-align:center;font-size:11px;">${fmt(resultat.total_points)}</td>
        <td style="padding:6px 9px;"></td>
      </tr>` : '';

  const rangHtml = rangTexte ? `
    <div style="background:#1a3c5e;color:#fff;padding:8px 16px;border-radius:6px;
                text-align:center;min-width:110px;">
      <div style="font-size:10px;opacity:.8;text-transform:uppercase;letter-spacing:1px;">Rang</div>
      <div style="font-size:18px;font-weight:700;margin-top:1px;">${rangTexte}</div>
    </div>` : '';

  const classMoyHtml = classMoyenne !== null ? `
    <div style="background:#e8f5e9;border:1px solid #a5d6a7;padding:8px 16px;
                border-radius:6px;text-align:center;min-width:130px;">
      <div style="font-size:10px;color:#2e7d32;text-transform:uppercase;letter-spacing:1px;">Moy. classe</div>
      <div style="font-size:18px;font-weight:700;color:#2e7d32;margin-top:1px;">${fmt(classMoyenne)}/20</div>
    </div>` : '';

  const appreciationGeneraleHtml = (isPrimaire && resultat?.appreciation_generale) ? `
    <div style="background:#fff;border:2px solid ${APPRECIATION_COLOR[resultat.appreciation_generale]};
                padding:8px 16px;border-radius:6px;text-align:center;min-width:150px;">
      <div style="font-size:10px;color:#555;text-transform:uppercase;letter-spacing:1px;">Appréciation</div>
      <div style="margin-top:3px;">${appreciationHtml(resultat.appreciation_generale, 14)}</div>
    </div>` : '';

  const periodeLabel = periode || `${new Date().getFullYear()}/${new Date().getFullYear() + 1}`;

  const html = `
    <div style="font-family:Arial,sans-serif;padding:12px 16px;color:#111;
                max-width:700px;margin:0 auto;box-sizing:border-box;">

      ${buildEtabHeader(etabData, logoBase64, `BULLETIN DE NOTES — ${periodeLabel}`, '#2e7d32')}

      <!-- Infos élève -->
      <div style="display:flex;align-items:flex-start;gap:12px;
                  background:#f5f5f5;padding:8px 12px;border-radius:6px;
                  margin-bottom:10px;border-left:4px solid #2e7d32;">
        <div style="flex:1;">
          <div style="font-size:10px;color:#888;text-transform:uppercase;margin-bottom:2px;">Élève</div>
          <div style="font-size:14px;font-weight:700;">${nomComplet}</div>
          <div style="font-size:11px;color:#666;">Matricule : ${etudiant?.mle_etudiant || resultat?.mle_etudiant || '—'}</div>
          <div style="font-size:11px;color:#2e7d32;font-weight:600;margin-top:3px;">
            Moyenne : ${fmt(moyenneGenerale)}/20${isPrimaire && resultat?.appreciation_generale ? ` (${resultat.appreciation_generale})` : ''}
          </div>
        </div>
        <div style="text-align:right;flex:1;">
          <div style="font-size:10px;color:#888;text-transform:uppercase;margin-bottom:2px;">Classe</div>
          <div style="font-size:13px;font-weight:700;">${classeLib}</div>
          <div style="font-size:11px;color:#666;">Date : ${today}</div>
          ${rangTexte ? `<div style="font-size:11px;color:#1a3c5e;font-weight:600;margin-top:3px;">Rang : ${rangTexte}</div>` : ''}
        </div>
        <div style="flex-shrink:0;">${photoHtml}</div>
      </div>

      <!-- Tableau des matières -->
      <table style="width:100%;border-collapse:collapse;margin-bottom:10px;">
        <thead>
          <tr style="background:#2e7d32;color:#fff;">
            <th style="padding:7px 9px;text-align:left;font-size:11px;">Matière</th>
            <th style="padding:7px 9px;text-align:center;font-size:11px;">Nb éval.</th>
            <th style="padding:7px 9px;text-align:center;font-size:11px;">${poidsLabel}</th>
            <th style="padding:7px 9px;text-align:center;font-size:11px;">Moyenne</th>
            ${isPreBac ? '<th style="padding:7px 9px;text-align:center;font-size:11px;">Points</th>' : ''}
            <th style="padding:7px 9px;text-align:center;font-size:11px;">Appréciation</th>
          </tr>
        </thead>
        <tbody>${lignesMatieres}${totauxHtml}</tbody>
      </table>

      <!-- Statistiques -->
      <div style="display:flex;justify-content:flex-end;gap:10px;margin-bottom:12px;align-items:stretch;">
        ${classMoyHtml}
        ${rangHtml}
        ${appreciationGeneraleHtml}
        <div style="background:#2e7d32;color:#fff;padding:8px 18px;
                    border-radius:6px;text-align:center;min-width:130px;">
          <div style="font-size:10px;opacity:.85;text-transform:uppercase;letter-spacing:1px;">Ma moyenne</div>
          <div style="font-size:22px;font-weight:700;margin-top:2px;">${fmt(moyenneGenerale)}/20</div>
        </div>
      </div>

      <!-- Signature -->
      <div style="padding-top:10px;border-top:1px solid #ddd;margin-top:2px;text-align:center;">
        <p style="font-size:11px;color:#666;margin:0 0 24px;">${chefSignatureBulletin}</p>
        <div style="border-top:1px solid #aaa;padding-top:3px;font-size:10px;color:#aaa;
                    max-width:220px;margin:0 auto;">Signature et cachet</div>
      </div>

      <!-- Pied de page -->
      <div style="text-align:center;margin-top:10px;font-size:9px;color:#bbb;">
        Généré le ${today} à ${heureStr} — SMS v2.0
      </div>
    </div>`;

  const el = document.createElement('div');
  el.innerHTML = html;
  document.body.appendChild(el);
  const result = await exportSinglePage(el, `bulletin_${etudiant?.mle_etudiant || resultat?.mle_etudiant || 'eleve'}.pdf`, { scale: 1.5 });
  document.body.removeChild(el);
  return result;
};

// ── Reçu de paiement ──────────────────────────────────────────────────────────
export const generateRecu = async (paiement, user, etab) => {
  // Établissement (paramètre ou localStorage)
  const etabData   = etab || getEtabFromStorage();
  const logoBase64 = etabData?.logo ? await fetchPhotoBase64(etabData.logo) : null;

  const nomComplet = `${paiement?.nom_etudiant || ''} ${paiement?.prenom_etudiant || ''}`.trim() || '—';
  const matricule  = typeof paiement?.mle_etudiant === 'object'
    ? paiement.mle_etudiant?.mle_etudiant
    : paiement?.mle_etudiant || '—';

  const TYPE_MOTIFS = {
    SCOLARITE:          `Frais de scolarité${paiement?.lib_tranche ? ' — ' + paiement.lib_tranche : ''}`,
    INSCRIPTION:        "Frais d'inscription",
    EXAMEN_BTS:         "Frais d'examen BTS",
    SOUTENANCE_BTS:     'Frais de soutenance BTS',
    SOUTENANCE_LICENCE: 'Frais de soutenance Licence',
    SOUTENANCE_MASTER:  'Frais de soutenance Master',
  };
  const TYPE_TOTAL_LABEL = {
    SCOLARITE:   'Scolarité totale',
    INSCRIPTION: "Frais d'inscription (total)",
  };

  const typePaiement = paiement?.type_paiement || 'SCOLARITE';
  const showTotaux   = ['SCOLARITE', 'INSCRIPTION'].includes(typePaiement);
  const motif        = TYPE_MOTIFS[typePaiement] || typePaiement;
  const labelTotal   = TYPE_TOTAL_LABEL[typePaiement] || 'Total';
  const labelReste   = typePaiement === 'INSCRIPTION' ? 'Reste à payer (inscription)' : 'Reste à payer (scolarité totale)';

  const mtPaye      = Number(paiement?.mt_paiement || 0);
  const mtTotal     = showTotaux ? Number(paiement?.mt_total   || 0) : 0;
  const totalPaye   = showTotaux ? Number(paiement?.total_paye || 0) : 0;
  const resteAPayer = mtTotal > 0 ? Math.max(mtTotal - totalPaye, 0) : 0;

  const rawDate  = paiement?.date_paiement?.slice(0, 10);
  const dateStr  = rawDate
    ? new Date(rawDate + 'T00:00:00').toLocaleDateString('fr-FR')
    : new Date().toLocaleDateString('fr-FR');
  const heureStr = new Date().toLocaleTimeString('fr-FR', { hour: '2-digit', minute: '2-digit' });

  const etabliPar = user?.nom_user || user?.login || '—';
  const numRecu   = `PAY-${String(paiement?.code_paiement || '0').padStart(4, '0')}`;

  const row = (label, value, bold = false) => `
    <div style="display:flex;justify-content:space-between;align-items:baseline;
                padding:9px 0;border-bottom:1px solid #f0f0f0;">
      <span style="color:#666;font-size:12px;min-width:140px;">${label}</span>
      <span style="font-size:13px;${bold ? 'font-weight:bold;' : ''}text-align:right;">${value}</span>
    </div>`;

  const html = `
    <div style="font-family:Arial,sans-serif;padding:30px;color:#111;max-width:620px;margin:0 auto;">

      ${buildEtabHeader(etabData, logoBase64, 'REÇU DE PAIEMENT', '#2e7d32')}

      <!-- N° reçu + date -->
      <div style="display:flex;justify-content:space-between;margin-bottom:18px;font-size:12px;color:#555;">
        <div><strong>N° Reçu :</strong> ${numRecu}</div>
        <div><strong>Date :</strong> ${dateStr} &nbsp;|&nbsp; <strong>Heure d'émission :</strong> ${heureStr}</div>
      </div>

      <!-- Bloc étudiant -->
      <div style="background:#f0f7f0;border-left:4px solid #2e7d32;border-radius:4px;
                  padding:12px 16px;margin-bottom:18px;">
        <div style="font-size:11px;color:#2e7d32;font-weight:700;text-transform:uppercase;
                    letter-spacing:.5px;margin-bottom:8px;">Informations étudiant</div>
        ${row('Matricule', matricule, true)}
        ${row('Nom complet', nomComplet, true)}
        ${row('Niveau / Classe', paiement?.lib_classe || '—')}
        ${row('Filière', paiement?.lib_dep || '—')}
        ${row('Spécialité', paiement?.lib_sp || '—')}
      </div>

      <!-- Bloc paiement -->
      <div style="background:#f9f9f9;border:1px solid #ddd;border-radius:8px;
                  padding:16px 18px;margin-bottom:18px;">
        <div style="font-size:11px;color:#555;font-weight:700;text-transform:uppercase;
                    letter-spacing:.5px;margin-bottom:8px;">Détails du paiement</div>
        ${row('Motif', motif)}
        ${row('Année scolaire', paiement?.lib_annee || paiement?.code_annee || '—')}
        ${paiement?.obs_paiement ? row('Observations', paiement.obs_paiement) : ''}
        ${mtTotal > 0 ? row(labelTotal, `${mtTotal.toLocaleString('fr-FR')} FCFA`) : ''}
        ${mtTotal > 0 ? row('Total déjà payé', `${totalPaye.toLocaleString('fr-FR')} FCFA`) : ''}
        <div style="display:flex;justify-content:space-between;align-items:baseline;
                    padding:11px 0 0;margin-top:6px;border-top:2px solid #2e7d32;">
          <span style="font-size:14px;font-weight:bold;color:#2e7d32;">MONTANT PAYÉ</span>
          <span style="font-size:20px;font-weight:bold;color:#2e7d32;">
            ${mtPaye.toLocaleString('fr-FR')} FCFA
          </span>
        </div>
        ${mtTotal > 0 ? `
        <div style="display:flex;justify-content:space-between;align-items:baseline;
                    padding:6px 0 0;margin-top:4px;">
          <span style="font-size:12px;font-weight:600;
                       color:${resteAPayer > 0 ? '#c62828' : '#2e7d32'};">${labelReste}</span>
          <span style="font-size:14px;font-weight:bold;
                       color:${resteAPayer > 0 ? '#c62828' : '#2e7d32'};">
            ${resteAPayer.toLocaleString('fr-FR')} FCFA
          </span>
        </div>` : ''}
      </div>

      <!-- Signatures -->
      <div style="display:flex;justify-content:space-between;margin-top:36px;gap:20px;">
        <div style="text-align:center;flex:1;border:1px solid #e0e0e0;border-radius:6px;padding:14px;">
          <div style="font-size:11px;color:#888;text-transform:uppercase;letter-spacing:.5px;margin-bottom:4px;">Encaissé par</div>
          <div style="font-size:13px;font-weight:bold;margin-bottom:44px;">${etabliPar}</div>
          <div style="border-top:1px solid #bbb;padding-top:4px;font-size:10px;color:#aaa;">Signature et cachet</div>
        </div>
        <div style="text-align:center;flex:1;border:1px solid #e0e0e0;border-radius:6px;padding:14px;">
          <div style="font-size:11px;color:#888;text-transform:uppercase;letter-spacing:.5px;margin-bottom:4px;">Paiement effectué par</div>
          <div style="font-size:13px;font-weight:bold;margin-bottom:44px;">${nomComplet}</div>
          <div style="border-top:1px solid #bbb;padding-top:4px;font-size:10px;color:#aaa;">Signature du payeur</div>
        </div>
      </div>

      <!-- Pied de page -->
      <div style="text-align:center;margin-top:22px;padding-top:12px;
                  border-top:1px solid #eee;font-size:10px;color:#aaa;">
        Document généré le ${new Date().toLocaleDateString('fr-FR')} à ${heureStr} — SMS v2.0
      </div>
    </div>`;

  const el = document.createElement('div');
  el.innerHTML = html;
  document.body.appendChild(el);
  const result = await exportSinglePage(el, `recu_paiement_${paiement?.code_paiement || 'xxx'}.pdf`);
  document.body.removeChild(el);
  return result;
};

// ── Certificat de scolarité du primaire ──────────────────────────────────────
// Modèle des écoles primaires camerounaises (« School attendance certificate / Certificat de
// scolarité ») : la directrice ou le directeur atteste que l'élève, né(e) le … à …, fils/fille
// de … et de …, est inscrit(e) en classe de … pour l'année scolaire …. La langue suit le
// système de l'école : bilingue = anglais avec le français en italique dessous, comme sur les
// certificats papier ; francophone ou anglophone = une seule langue.
const generateCertificatPrimaire = async (etudiant, inscription, etabData, user) => {
  const logoBase64 = etabData?.logo ? await fetchPhotoBase64(etabData.logo) : null;
  const systeme = etabData?.systeme || 'FRANCOPHONE';
  const fille   = etudiant?.sexe === 'F';
  const fmtDate = d => (d ? new Date(String(d).slice(0, 10) + 'T00:00:00').toLocaleDateString('fr-FR') : '……………');
  const vide    = '……………………………………';

  // Libellé d'une rubrique selon la langue de l'école.
  const rubrique = (en, fr) => {
    if (systeme === 'ANGLOPHONE') return `<div style="font-size:12px;color:#333;">${en}</div>`;
    if (systeme === 'FRANCOPHONE') return `<div style="font-size:12px;color:#333;">${fr}</div>`;
    return `<div style="font-size:12px;color:#333;">${en}</div>
            <div style="font-size:11px;color:#555;font-style:italic;">${fr}</div>`;
  };
  const ligne = (en, fr, valeur, grand = false) => `
    <div style="display:flex;align-items:flex-end;gap:16px;margin:0 0 16px;">
      <div style="width:190px;flex-shrink:0;">${rubrique(en, fr)}</div>
      <div style="flex:1;border-bottom:1px dotted #999;padding-bottom:2px;font-family:'Times New Roman',serif;
                  font-size:${grand ? 17 : 15}px;${grand ? 'font-weight:700;letter-spacing:.5px;' : ''}color:#0b2a55;">
        ${valeur || vide}
      </div>
    </div>`;

  const nomComplet = `${etudiant?.nom || ''} ${etudiant?.prenom || ''}`.trim().toUpperCase();
  const directeur  = etabData?.directeur || '';
  const etabNom    = etabData?.lib_etab || '';
  const ville      = etabData?.ville || '';
  const classe     = inscription?.lib_classe || inscription?.code_classe || '';
  const annee      = (inscription?.code_annee || inscription?.lib_annee || '').toString().replace('-', '/');
  const aujourdhui = new Date().toLocaleDateString('fr-FR');
  const coordonnees = [etabData?.adresse, ville, etabData?.telephone || etabData?.tel, etabData?.email]
    .filter(Boolean).join('  •  ');

  const titre = systeme === 'ANGLOPHONE' ? ['SCHOOL ATTENDANCE CERTIFICATE', '']
    : systeme === 'FRANCOPHONE' ? ['CERTIFICAT DE SCOLARITÉ', '']
    : ['SCHOOL ATTENDANCE CERTIFICATE', 'CERTIFICAT DE SCOLARITÉ'];
  const phrase = (en, fr) => systeme === 'ANGLOPHONE' ? `<div>${en}</div>`
    : systeme === 'FRANCOPHONE' ? `<div>${fr}</div>`
    : `<div>${en}</div><div style="font-style:italic;color:#444;">${fr}</div>`;

  const html = `
    <div style="font-family:Arial,sans-serif;padding:34px 44px;color:#111;background:#fff;width:700px;margin:0 auto;">
      <div style="display:flex;align-items:center;gap:18px;border-bottom:3px solid #1F3864;padding-bottom:12px;">
        ${logoBase64 ? `<img src="${logoBase64}" alt="Logo" style="height:78px;max-width:110px;object-fit:contain;" />` : ''}
        <div style="flex:1;text-align:center;">
          <div style="font-size:19px;font-weight:800;color:#1F3864;text-transform:uppercase;letter-spacing:.5px;">${etabNom}</div>
          ${etabData?.sigle ? `<div style="font-size:12px;font-weight:700;color:#2E74B5;">(${etabData.sigle})</div>` : ''}
          ${coordonnees ? `<div style="font-size:10px;color:#555;margin-top:3px;">${coordonnees}</div>` : ''}
        </div>
      </div>
      ${etabData?.devise ? `<div style="background:#1F3864;color:#fff;text-align:center;font-size:11px;font-weight:700;
                                        letter-spacing:1px;text-transform:uppercase;padding:4px 8px;">${etabData.devise}</div>` : ''}

      <div style="text-align:center;margin:26px 0 30px;">
        <div style="font-size:15px;font-weight:700;text-decoration:underline;letter-spacing:1px;">${titre[0]}</div>
        ${titre[1] ? `<div style="font-size:15px;font-style:italic;font-family:'Times New Roman',serif;margin-top:4px;">${titre[1]}</div>` : ''}
      </div>

      ${ligne('I, the undersigned', 'Je soussigné(e)', directeur)}
      ${ligne('Head teacher of', 'Directeur (Directrice) de', etabNom)}
      ${ligne('Certify that', 'Atteste que', nomComplet, true)}
      ${ligne(`Born on`, fille ? 'Née le' : 'Né le',
              `${fmtDate(etudiant?.date_naiss)} &nbsp;<span style="font-family:Arial;font-size:12px;color:#333;">${
                systeme === 'FRANCOPHONE' ? 'à' : systeme === 'ANGLOPHONE' ? 'at' : 'at / à'}</span>&nbsp; ${etudiant?.lieu || '……………'}`)}
      ${ligne('Admission N°', 'N° de matricule', etudiant?.mle_etudiant)}
      ${ligne(fille ? 'Daughter of' : 'Son of', fille ? 'Fille de' : 'Fils de', etudiant?.nom_pere)}
      ${ligne('And of', 'Et de', etudiant?.nom_mere)}
      ${ligne('Is (was) a pupil in class', `Est (a été) régulièrement inscrit${fille ? 'e' : ''} en classe de`, classe)}
      ${ligne('For the academic year', "Pour l'année scolaire", annee)}

      <div style="font-size:12px;line-height:1.6;margin:22px 0 26px;">
        ${phrase('This attendance certificate is issued to serve where ever need be.',
                 'En foi de quoi nous lui délivrons le présent certificat de scolarité pour servir et valoir ce que de droit.')}
      </div>

      <div style="display:flex;justify-content:flex-end;">
        <div style="text-align:center;width:300px;">
          <div style="font-size:13px;margin-bottom:6px;">
            ${systeme === 'ANGLOPHONE' ? `${ville}, the ${aujourdhui}` : systeme === 'FRANCOPHONE' ? `Fait à ${ville}, le ${aujourdhui}`
              : `${ville}, the / le ${aujourdhui}`}
          </div>
          <div style="font-size:12px;font-weight:700;">
            ${systeme === 'ANGLOPHONE' ? 'The Head Teacher' : systeme === 'FRANCOPHONE' ? 'Le Directeur / La Directrice'
              : 'The Head Teacher / Le Directeur (La Directrice)'}
          </div>
          <div style="height:90px;"></div>
          <div style="border-top:1px solid #999;padding-top:4px;font-size:11px;color:#666;">
            ${directeur ? `${directeur} — ` : ''}${systeme === 'ANGLOPHONE' ? 'Signature and stamp' : 'Signature et cachet'}
          </div>
        </div>
      </div>

      <div style="text-align:center;margin-top:26px;padding-top:8px;border-top:1px solid #eee;font-size:9px;color:#aaa;">
        CERT-${etudiant?.mle_etudiant || ''}-${new Date().getFullYear()} — ${user?.nom_user || user?.login || ''} — SMS
      </div>
    </div>`;

  const el = document.createElement('div');
  el.innerHTML = html;
  document.body.appendChild(el);
  const result = await exportSinglePage(el, `certificat_scolarite_${etudiant?.mle_etudiant || 'eleve'}.pdf`);
  document.body.removeChild(el);
  return result;
};

// ── Certificat de scolarité ───────────────────────────────────────────────────
export const generateCertificatScolarite = async (etudiant, inscription, etablissement, user) => {
  const etabData   = etablissement || getEtabFromStorage();
  if (etabData?.type_etab === 'PRIMAIRE') return generateCertificatPrimaire(etudiant, inscription, etabData, user);
  const logoBase64 = etabData?.logo ? await fetchPhotoBase64(etabData.logo) : null;

  const nom       = `${etudiant?.nom || ''} ${etudiant?.prenom || ''}`.trim();
  const matricule = etudiant?.mle_etudiant || '—';
  const classe    = inscription?.lib_classe || inscription?.code_classe || '—';
  const annee     = inscription?.lib_annee  || inscription?.code_annee  || '—';
  const dateNaiss = etudiant?.date_naiss
    ? new Date(etudiant.date_naiss + 'T00:00:00').toLocaleDateString('fr-FR')
    : '—';
  const lieuNaiss  = etudiant?.lieu || '—';
  const numCert    = `CERT-${matricule}-${new Date().getFullYear()}`;
  const dateEmis   = new Date().toLocaleDateString('fr-FR', { day:'2-digit', month:'long', year:'numeric' });
  const etabNom    = etabData?.lib_etab || 'L\'établissement';
  const etabVille  = etabData?.ville    || '';
  const directeur  = etabData?.directeur || '________________';
  const emetteur   = user?.nom_user || user?.login || '—';
  const typeEtabCert   = etabData?.type_etab || 'SUPERIEUR';
  const chefFonction   = getChefEtabLabel(typeEtabCert, 'fonction');
  const chefSignature  = getChefEtabLabel(typeEtabCert, 'signature');

  const certCoordonnees = [etabData?.adresse, etabData?.ville, etabData?.telephone || etabData?.tel_etab, etabData?.email]
    .filter(Boolean).join('  •  ');

  const html = `
    <div style="font-family:Arial,sans-serif;padding:40px;color:#111;max-width:700px;margin:0 auto;">

      <!-- En-tête centré avec logo au-dessus du texte -->
      <div style="text-align:center;border-bottom:3px solid #1a3c5e;padding-bottom:14px;margin-bottom:16px;">
        ${logoBase64 ? `<div style="margin-bottom:10px;"><img src="${logoBase64}" alt="Logo"
          style="height:80px;max-width:160px;object-fit:contain;" /></div>` : ''}
        ${etabData?.sigle ? `<div style="font-size:10px;color:#1a3c5e;letter-spacing:2px;font-weight:700;text-transform:uppercase;margin-bottom:2px;">${etabData.sigle}</div>` : ''}
        <div style="font-size:16px;font-weight:800;color:#1a3c5e;text-transform:uppercase;letter-spacing:1px;margin-bottom:2px;">${etabNom}</div>
        ${etabData?.devise ? `<div style="font-size:10px;font-style:italic;color:#1a3c5e;margin-bottom:3px;">${etabData.devise}</div>` : ''}
        ${certCoordonnees ? `<div style="font-size:10px;color:#666;margin-bottom:6px;">${certCoordonnees}</div>` : ''}
        <div style="font-size:13px;font-weight:700;color:#333;letter-spacing:2px;text-transform:uppercase;">CERTIFICAT DE SCOLARITÉ</div>
      </div>

      <!-- Numéro + date -->
      <div style="display:flex;justify-content:space-between;font-size:12px;color:#666;margin-bottom:28px;">
        <span><strong>N° :</strong> ${numCert}</span>
        <span><strong>Délivré le :</strong> ${dateEmis}</span>
      </div>

      <!-- Corps -->
      <p style="font-size:14px;line-height:1.9;color:#222;text-align:justify;">
        Je soussigné(e), <strong>${directeur}</strong>, ${chefFonction} de
        <strong>${etabNom}</strong>${etabVille ? ` à <strong>${etabVille}</strong>` : ''}, certifie que l'étudiant(e) :
      </p>

      <!-- Bloc étudiant -->
      <div style="background:#f4f8fc;border-left:5px solid #1a3c5e;border-radius:4px;
                  padding:18px 24px;margin:20px 0;font-size:14px;line-height:2;">
        <div><strong>Nom et Prénom :</strong> &nbsp; ${nom.toUpperCase()}</div>
        <div><strong>Matricule :</strong> &nbsp; ${matricule}</div>
        <div><strong>Date de naissance :</strong> &nbsp; ${dateNaiss} à ${lieuNaiss}</div>
        <div><strong>Classe :</strong> &nbsp; ${classe}</div>
        <div><strong>Année académique :</strong> &nbsp; ${annee}</div>
      </div>

      <p style="font-size:14px;line-height:1.9;color:#222;text-align:justify;margin-bottom:30px;">
        est régulièrement inscrit(e) dans notre établissement pour l'année académique
        <strong>${annee}</strong>, et suit les cours à plein temps.
      </p>

      <p style="font-size:14px;color:#222;font-style:italic;text-align:justify;margin-bottom:40px;">
        En foi de quoi le présent document est établi pour servir et valoir ce que de droit.
      </p>

      <!-- Signatures -->
      <div style="display:flex;justify-content:space-between;margin-top:50px;">
        <div style="text-align:center;width:45%;">
          <p style="font-size:12px;color:#444;margin-bottom:4px;">L'étudiant(e)</p>
          <div style="height:60px;"></div>
          <div style="border-top:1px solid #999;padding-top:4px;font-size:11px;color:#aaa;">Signature</div>
        </div>
        <div style="text-align:center;width:45%;">
          <p style="font-size:12px;color:#444;margin-bottom:4px;">${chefSignature}</p>
          <div style="height:60px;"></div>
          <div style="border-top:1px solid #999;padding-top:4px;font-size:11px;color:#aaa;">
            ${directeur} — Signature et cachet
          </div>
        </div>
      </div>

      <!-- Pied de page -->
      <div style="text-align:center;margin-top:30px;padding-top:12px;
                  border-top:1px solid #eee;font-size:10px;color:#bbb;">
        Document généré le ${dateEmis} par ${emetteur} — SMS v2.0
      </div>
    </div>`;

  const el = document.createElement('div');
  el.innerHTML = html;
  document.body.appendChild(el);
  const result = await exportSinglePage(el, `certificat_scolarite_${matricule}.pdf`);
  document.body.removeChild(el);
  return result;
};

// ── Liste de classe ───────────────────────────────────────────────────────────
export const generateListeClasse = async (classe, etudiants, etab) => {
  const etabData   = etab || getEtabFromStorage();
  const logoBase64 = etabData?.logo ? await fetchPhotoBase64(etabData.logo) : null;

  const classeLib = classe?.lib_classe || classe?.code_classe || '';
  const today     = new Date().toLocaleDateString('fr-FR');
  const heureStr  = new Date().toLocaleTimeString('fr-FR', { hour: '2-digit', minute: '2-digit' });

  const html = `
    <div style="font-family:Arial,sans-serif;padding:20px;color:#111;">

      ${buildEtabHeader(etabData, logoBase64, `LISTE DE CLASSE — ${classeLib}`, '#2e7d32')}

      <p style="font-size:12px;color:#666;margin:0 0 16px;text-align:center;">
        ${etudiants.length} étudiant(s) inscrit(s)
      </p>

      <table style="width:100%;border-collapse:collapse;font-size:12px;">
        <thead>
          <tr style="background:#2e7d32;color:#fff;">
            <th style="padding:8px 10px;text-align:center;width:40px;">N°</th>
            <th style="padding:8px 10px;text-align:left;">Matricule</th>
            <th style="padding:8px 10px;text-align:left;">Nom et Prénom</th>
            <th style="padding:8px 10px;text-align:left;">Date naissance</th>
            <th style="padding:8px 10px;text-align:left;">Téléphone</th>
          </tr>
        </thead>
        <tbody>
          ${etudiants.map((e, i) => `
            <tr style="background:${i % 2 === 0 ? '#fff' : '#f9f9f9'};border-bottom:1px solid #eee;">
              <td style="padding:7px 10px;text-align:center;color:#666;">${i + 1}</td>
              <td style="padding:7px 10px;font-weight:500;">${e.mle_etudiant || '—'}</td>
              <td style="padding:7px 10px;">${e.nom || ''} ${e.prenom || ''}</td>
              <td style="padding:7px 10px;color:#666;">${e.date_naiss?.slice(0, 10) || '—'}</td>
              <td style="padding:7px 10px;color:#666;">${e.tel || '—'}</td>
            </tr>`).join('')}
        </tbody>
      </table>

      <div style="text-align:center;margin-top:20px;font-size:10px;color:#aaa;">
        Imprimé le ${today} à ${heureStr} — SMS v2.0
      </div>
    </div>`;

  const el = document.createElement('div');
  el.innerHTML = html;
  document.body.appendChild(el);
  const result = await exportSinglePage(el, `liste_${classe?.code_classe || 'classe'}.pdf`);
  document.body.removeChild(el);
  return result;
};
