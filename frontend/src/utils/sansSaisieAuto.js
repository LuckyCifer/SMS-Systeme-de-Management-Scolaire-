/**
 * utils/sansSaisieAuto.js — Aucun formulaire ne s'ouvre prérempli par le navigateur.
 *
 * Le gestionnaire de mots de passe du navigateur (Chrome, Edge…) remplit de lui-même
 * les identifiants enregistrés dès qu'un formulaire contient un champ mot de passe :
 * le nom et le mot de passe du compte connecté apparaissaient dans « Ajouter un
 * utilisateur ». Chaque champ qui ne déclare pas son propre `autocomplete` reçoit donc :
 *   - `new-password` pour un mot de passe (seule valeur que Chrome respecte toujours) ;
 *   - `off` pour les autres champs.
 * Valable aussi pour la page de connexion (identifiants saisis à la main).
 */
const SELECTEUR = 'input, textarea, select';

function neutraliser(champ) {
  // Valeur déclarée par le code (page de connexion…) : respectée. `data-sms-ac` marque
  // les valeurs posées ici, recalculées si le champ change de type (afficher / masquer).
  if (champ.hasAttribute('autocomplete') && !champ.hasAttribute('data-sms-ac')) return;
  champ.setAttribute('autocomplete', champ.type === 'password' ? 'new-password' : 'off');
  champ.setAttribute('data-sms-ac', '');
}

function parcourir(noeud) {
  if (!(noeud instanceof Element)) return;
  if (noeud.matches(SELECTEUR)) neutraliser(noeud);
  noeud.querySelectorAll(SELECTEUR).forEach(neutraliser);
}

export function desactiverSaisieAuto(racine = document.body) {
  parcourir(racine);
  new MutationObserver(mutations => {
    for (const m of mutations) {
      if (m.type === 'attributes') neutraliser(m.target);  // champ passé en type="password"
      else m.addedNodes.forEach(parcourir);
    }
  }).observe(racine, { childList: true, subtree: true, attributes: true, attributeFilter: ['type'] });
}
