/*
 * FrameDeck card: one Samsung The Frame TV on a dashboard.
 *
 *   type: custom:framedeck-card
 *   entity: media_player.living_room_frame
 *
 * Plain JavaScript, no build step, no dependency: this file is served as it is by the integration.
 * Everything it knows comes from Home Assistant (framedeck/gallery, framedeck/artgallery/browse and the
 * framedeck.* actions); it never talks to the TV by itself. Gallery thumbnails come from Labwyze's content server.
 */
const VERSION = "0.2.0";

const TEXT = {
  en: {
    gallery: "On this TV", museums: "Gallery", send: "Send",
    art_mode: "Art Mode", brightness: "Brightness", tone: "Colour tone", warm: "Warm", cool: "Cool", slideshow: "Slideshow", shuffle: "Shuffle",
    previous: "Previous", next: "Next", random: "Random", favorite: "Favorite", refresh: "Read the TV again",
    off: "The TV is off", watching: "Someone is watching TV", unavailable: "The TV does not answer",
    wake: "Show the art", not_found: "This entity is not a FrameDeck TV.", choose: "Choose a FrameDeck TV in the card's settings.",
    empty: "No picture of yours on this TV yet. Send one from the Send tab, or pick a work in the Gallery.",
    untitled: "Untitled", art_store: "Art Store picture", from_ha: "Sent by Home Assistant",
    show: "Show", remove: "Delete", sure: "Delete for good?", cancel: "Cancel", matte: "Matte",
    search: "Monet, sunflowers, winter…", go: "Search", daily: "Picture of the day", more: "More", all: "All", send_it: "Send to the TV", close: "Close", count: "{n} public-domain masterpieces in 4K, free.",
    paintings: "Paintings", everything: "Everything", nothing: "Nothing found.", sending: "Sending…",
    source: "File, folder, web address or camera", source_hint: "/media/photos · https://… · camera.front_door",
    fit: "Layout", frame: "Seasonal frame", effect: "Effect", caption: "Caption", title: "Title",
    check: "Check", send_now: "Send to the TV", quality: "Quality", sharpness: "Sharpness", cropped: "Lost if cropped",
    suggested: "Suggested layout", sent: "On the TV", reused: "Already on the TV: shown", deleted: "Deleted",
    refused: "The TV refused", none: "None",
    rot: { 0: "Off", 3: "3 min", 15: "15 min", 60: "1 hour", 720: "12 hours", 1440: "1 day", 10080: "1 week" },
    fits: { auto: "Automatic", keep: "As it is", fill: "Fill the screen", fit: "Whole, plain bars", fit_blur: "Whole, blurred background", framed: "Framed, dark blurred background" },
    effects: { original: "None", mist: "Mist", sunwash: "Sunwash", ember: "Ember", noir: "Noir", fade: "Fade" },
    q: { low: "Low", fair: "Fair", good: "Good", excellent: "Excellent" },
    sharp: { sharp: "Sharp", fine: "Fine", soft: "Soft", blurry: "Blurry" },
  },
  fr: {
    gallery: "Sur ce téléviseur", museums: "Galerie", send: "Envoyer",
    art_mode: "Mode Art", brightness: "Luminosité", tone: "Ton des couleurs", warm: "Chaud", cool: "Froid", slideshow: "Diaporama", shuffle: "Aléatoire",
    previous: "Précédente", next: "Suivante", random: "Au hasard", favorite: "Favori", refresh: "Relire le téléviseur",
    off: "Le téléviseur est éteint", watching: "Quelqu'un regarde la télé", unavailable: "Le téléviseur ne répond pas",
    wake: "Afficher l'art", not_found: "Cette entité n'est pas un téléviseur FrameDeck.", choose: "Choisissez un téléviseur FrameDeck dans les réglages de la carte.",
    empty: "Aucune image à vous sur ce téléviseur. Envoyez-en une depuis l'onglet Envoyer, ou choisissez une œuvre dans la Galerie.",
    untitled: "Sans titre", art_store: "Image de l'Art Store", from_ha: "Envoyée par Home Assistant",
    show: "Afficher", remove: "Supprimer", sure: "Supprimer pour de bon ?", cancel: "Annuler", matte: "Passe-partout",
    search: "Monet, tournesols, hiver…", go: "Chercher", daily: "L’œuvre du jour", more: "Plus", all: "Toutes", send_it: "Envoyer au téléviseur", close: "Fermer", count: "{n} chefs-d’œuvre du domaine public en 4K, gratuits.",
    paintings: "Peintures", everything: "Tout", nothing: "Rien trouvé.", sending: "Envoi…",
    source: "Fichier, dossier, adresse web ou caméra", source_hint: "/media/photos · https://… · camera.entree",
    fit: "Mise en page", frame: "Cadre de saison", effect: "Effet", caption: "Cartel", title: "Titre",
    check: "Vérifier", send_now: "Envoyer au téléviseur", quality: "Qualité", sharpness: "Netteté", cropped: "Perdu si recadrée",
    suggested: "Mise en page conseillée", sent: "Sur le téléviseur", reused: "Déjà sur le téléviseur : affichée", deleted: "Supprimée",
    refused: "Le téléviseur a refusé", none: "Aucun",
    rot: { 0: "Arrêté", 3: "3 min", 15: "15 min", 60: "1 heure", 720: "12 heures", 1440: "1 jour", 10080: "1 semaine" },
    fits: { auto: "Automatique", keep: "Telle quelle", fill: "Remplir l'écran", fit: "Entière, bandes unies", fit_blur: "Entière, fond flou", framed: "Encadrée, fond flou sombre" },
    effects: { original: "Aucun", mist: "Brume", sunwash: "Soleil", ember: "Braise", noir: "Noir et blanc", fade: "Délavé" },
    q: { low: "Faible", fair: "Passable", good: "Bonne", excellent: "Excellente" },
    sharp: { sharp: "Nette", fine: "Correcte", soft: "Douce", blurry: "Floue" },
  },
};

const STYLE = `
:host { display: block; }
ha-card { overflow: hidden; position: relative; container: card / inline-size; }
* { box-sizing: border-box; }
button, select, input { font: inherit; color: inherit; }
[hidden] { display: none !important; }
.busy { position: absolute; inset: 0 0 auto 0; height: 3px; overflow: hidden; opacity: 0; transition: opacity .2s; z-index: 3; }
.busy.on { opacity: 1; }
.busy::before { content: ""; position: absolute; inset: 0; width: 40%; background: var(--primary-color); animation: run 1.1s linear infinite; }
@keyframes run { from { transform: translateX(-100%); } to { transform: translateX(250%); } }

.stage { padding: 28px 28px 14px; text-align: center;
  background: radial-gradient(120% 100% at 50% 0%,
    color-mix(in srgb, var(--primary-text-color) 9%, var(--card-background-color, #fff)) 0%,
    var(--card-background-color, #fff) 75%); }
.tv { position: relative; margin: 0 auto; max-width: 100%; aspect-ratio: 16 / 9; background: #0c0c0e;
  border: 7px solid #17171a; border-radius: 3px; overflow: hidden;
  box-shadow: 0 1px 0 1px rgba(255,255,255,.06) inset, 0 22px 38px -20px rgba(0,0,0,.6), 0 2px 6px rgba(0,0,0,.25); }
.tv.portrait { aspect-ratio: 9 / 16; max-height: 420px; }
.tv img { width: 100%; height: 100%; object-fit: cover; display: block; transition: opacity .5s; }
.tv.dim img { opacity: .18; filter: grayscale(.6); }
.veil { position: absolute; inset: 0; display: none; flex-direction: column; gap: 10px; align-items: center; justify-content: center;
  color: #e9e9ea; font-size: 14px; padding: 12px; }
.tv.dim .veil { display: flex; }
.veil button { background: rgba(255,255,255,.14); color: #fff; border: 1px solid rgba(255,255,255,.3); border-radius: 999px;
  padding: 7px 16px; cursor: pointer; }
.plaque { margin-top: 14px; min-height: 40px; }
.plaque .t { font-size: 16px; font-weight: 500; color: var(--primary-text-color); overflow-wrap: anywhere; }
.plaque .s { font-size: 12px; color: var(--secondary-text-color); margin-top: 2px; overflow-wrap: anywhere; }
.name { font-size: 11px; letter-spacing: .12em; text-transform: uppercase; color: var(--secondary-text-color); margin-bottom: 12px; }

.bar { display: flex; align-items: center; gap: 4px; padding: 4px 12px 8px; flex-wrap: wrap; }
.bar .grow { flex: 1; }
.ic { width: 40px; height: 40px; border-radius: 50%; border: 0; background: none; cursor: pointer; display: inline-flex;
  align-items: center; justify-content: center; color: var(--primary-text-color); }
.ic:hover { background: color-mix(in srgb, var(--primary-text-color) 8%, transparent); }
.ic:disabled { opacity: .35; cursor: default; }
.ic.on { color: var(--accent-color, #f5a623); }
.toggle { display: inline-flex; flex-direction: row !important; align-items: center; gap: 8px; font-size: 14px; cursor: pointer;
  user-select: none; padding: 0 6px; color: var(--primary-text-color); }
.toggle input { position: absolute; opacity: 0; pointer-events: none; }
.toggle i { width: 36px; height: 20px; border-radius: 999px; background: color-mix(in srgb, var(--primary-text-color) 28%, transparent);
  position: relative; transition: background .2s; flex: none; }
.toggle i::after { content: ""; position: absolute; top: 2px; left: 2px; width: 16px; height: 16px; border-radius: 50%; background: #fff;
  transition: transform .2s; box-shadow: 0 1px 2px rgba(0,0,0,.3); }
.toggle input:checked + i { background: var(--primary-color); }
.toggle input:checked + i::after { transform: translateX(16px); }
.toggle input:focus-visible + i { outline: 2px solid var(--primary-color); outline-offset: 2px; }
.toggle input:disabled + i { opacity: .4; }

.settings { display: grid; grid-template-columns: 1fr 1fr; gap: 10px 18px; padding: 4px 20px 14px; }
.settings > label, .settings > .field, .form > label { display: flex; flex-direction: column; gap: 4px; font-size: 12px; color: var(--secondary-text-color); min-width: 0; }
.settings .row { display: flex; align-items: center; gap: 10px; color: var(--primary-text-color); font-size: 14px; min-height: 36px; }
input[type=range] { flex: 1; min-width: 0; accent-color: var(--primary-color); }
select, input[type=text], input[type=search] { width: 100%; min-width: 0; padding: 8px 10px; border-radius: 8px; font-size: 14px;
  border: 1px solid var(--divider-color, #ccc); background: var(--card-background-color, #fff); color: var(--primary-text-color); }
select:disabled, input:disabled { opacity: .5; }

.tabs { display: flex; border-top: 1px solid var(--divider-color); border-bottom: 1px solid var(--divider-color); }
.tabs button { flex: 1; padding: 12px 6px; border: 0; background: none; cursor: pointer; font-size: 14px; color: var(--secondary-text-color);
  border-bottom: 2px solid transparent; margin-bottom: -1px; }
.tabs button.on { color: var(--primary-color); border-bottom-color: var(--primary-color); font-weight: 500; }
.panel { padding: 14px 16px 18px; }
.grid { display: grid; grid-template-columns: repeat(var(--cols, 4), 1fr); gap: 8px; max-height: var(--max-h, 420px); overflow-y: auto; }
/* more below: the last visible row fades out instead of being sliced by the edge of the list */
.grid.more { -webkit-mask-image: linear-gradient(#000 calc(100% - 44px), transparent); mask-image: linear-gradient(#000 calc(100% - 44px), transparent); }
.tile { position: relative; aspect-ratio: 16 / 9; border-radius: 6px; overflow: hidden;
  background: color-mix(in srgb, var(--primary-text-color) 8%, transparent);
  border: 0; padding: 0; cursor: pointer; outline: 2px solid transparent; outline-offset: -2px; }
.tile img { width: 100%; height: 100%; object-fit: cover; display: block; }
.tile.now { outline-color: var(--primary-color); }
.tile.sel { outline-color: var(--accent-color, #f5a623); }
.tile .star { position: absolute; top: 4px; left: 6px; color: #ffd24a; font-size: 14px; text-shadow: 0 1px 2px #000; }
.tile .cap { position: absolute; inset: auto 0 0 0; padding: 18px 6px 5px; font-size: 11px; line-height: 1.25; color: #fff; text-align: left;
  background: linear-gradient(transparent, rgba(0,0,0,.6) 45%, rgba(0,0,0,.85)); text-shadow: 0 1px 2px rgba(0,0,0,.8); }
/* the clamp sits on an inner element: on a padded one, the cut line shows through the padding */
.tile .cap b { font-weight: 400; display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 1; overflow: hidden; }
.tile.museum-tile .cap b { -webkit-line-clamp: 2; }
.tile .dots { position: absolute; top: 2px; right: 2px; width: 26px; height: 26px; border-radius: 50%; cursor: pointer;
  background: rgba(0,0,0,.45); color: #fff; line-height: 26px; font-size: 16px; text-align: center; }
.museum .tile { aspect-ratio: 16 / 9; }
.museum .tile.portrait img { object-fit: contain; background: #111; }
.day { display: grid; grid-template-columns: minmax(0, 1.4fr) minmax(0, 1fr); gap: 12px; align-items: center; margin-bottom: 12px; padding: 8px;
  border-radius: 10px; background: color-mix(in srgb, var(--primary-text-color) 6%, transparent); cursor: pointer; border: 0; text-align: left; color: inherit; font: inherit; width: 100%; }
.day img { width: 100%; aspect-ratio: 16 / 9; object-fit: cover; border-radius: 6px; display: block; }
.day.portrait img { object-fit: contain; background: #111; }
.day small { display: block; font-size: 11px; text-transform: uppercase; letter-spacing: .06em; color: var(--secondary-text-color); }
.day b { display: block; font-size: 15px; margin: 2px 0; }
.day span { font-size: 12px; color: var(--secondary-text-color); }
.work .wk { width: 112px; aspect-ratio: 16 / 9; object-fit: cover; border-radius: 6px; flex: none; }
.work p { font-size: 13px; line-height: 1.45; margin: 6px 0 0; color: var(--primary-text-color); flex-basis: 100%; }
.chips.cols { flex-wrap: nowrap; overflow-x: auto; padding-bottom: 4px; }
.chips.cols .chip { flex: none; }
.tone .ends { display: flex; justify-content: space-between; font-size: 11px; color: var(--secondary-text-color); }
.sheet { margin-top: 10px; padding: 10px 12px; border-radius: 10px; background: color-mix(in srgb, var(--primary-text-color) 6%, transparent);
  display: flex; gap: 8px; align-items: center; flex-wrap: wrap; font-size: 13px; }
.sheet .what { flex: 1 1 140px; min-width: 0; overflow-wrap: anywhere; }
.sheet .what small { display: block; color: var(--secondary-text-color); }
.btn { padding: 8px 14px; border-radius: 999px; border: 1px solid var(--divider-color, #ccc); background: none; cursor: pointer; font-size: 13px;
  color: var(--primary-text-color); white-space: nowrap; }
.btn.main { background: var(--primary-color); border-color: var(--primary-color); color: var(--text-primary-color, #fff); }
.btn.danger { color: var(--error-color, #c62828); border-color: var(--error-color, #c62828); }
.btn:disabled { opacity: .45; cursor: default; }
.searchrow { display: flex; gap: 8px; margin-bottom: 10px; flex-wrap: wrap; }
.searchrow input { flex: 1 1 160px; }
.chips { display: flex; gap: 6px; flex-wrap: wrap; margin-bottom: 12px; }
.chip { padding: 5px 11px; border-radius: 999px; border: 1px solid var(--divider-color, #ccc); background: none; font-size: 12px; cursor: pointer;
  color: var(--secondary-text-color); }
.chip.on { background: color-mix(in srgb, var(--primary-color) 16%, transparent); border-color: var(--primary-color); color: var(--primary-text-color); }
.form { display: grid; grid-template-columns: 1fr 1fr; gap: 12px 14px; }
.form .wide { grid-column: 1 / -1; }
.form .actions { grid-column: 1 / -1; display: flex; gap: 8px; justify-content: flex-end; flex-wrap: wrap; align-items: center; }
.form > label.check { flex-direction: row; align-items: center; gap: 8px; color: var(--primary-text-color); font-size: 14px; line-height: 1; }
.form > label.check input { margin: 0; width: 16px; height: 16px; accent-color: var(--primary-color); }
.report { grid-column: 1 / -1; display: grid; grid-template-columns: repeat(auto-fit, minmax(84px, 1fr)); gap: 8px; }
.report div { padding: 8px 10px; border-radius: 8px; background: color-mix(in srgb, var(--primary-text-color) 6%, transparent); font-size: 13px; }
.report div:last-child { grid-column: 1 / -1; }
.report small { display: block; font-size: 11px; color: var(--secondary-text-color); }
.note { color: var(--secondary-text-color); font-size: 13px; padding: 10px 2px; }
.toast { position: absolute; left: 12px; right: 12px; bottom: 12px; padding: 10px 14px; border-radius: 10px; font-size: 13px; z-index: 4;
  background: var(--primary-text-color); color: var(--card-background-color, #fff); box-shadow: 0 6px 20px rgba(0,0,0,.3);
  transform: translateY(20px); opacity: 0; pointer-events: none; transition: all .25s; overflow-wrap: anywhere; }
.toast.on { transform: none; opacity: 1; }
.toast.err { background: var(--error-color, #c62828); color: #fff; }
.missing { padding: 24px; color: var(--secondary-text-color); }
@container card (max-width: 380px) { .settings, .form { grid-template-columns: 1fr; } .stage { padding: 18px 16px 10px; } }
`;

const signed = (n) => (n > 0 ? `+${n}` : String(n));
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

class FrameDeckCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._tab = "gallery";
    this._gallery = null;
    this._selected = null;
    this._confirm = false;
    this._museum = { query: "", collection: null, items: [], page: 0, more: false, searched: false, error: "", day: null, collections: [], count: 0, open: null, busy: false };
    this._pending = 0;
    this._signature = "";
    this.shadowRoot.addEventListener("click", (e) => this._onClick(e));
    // scroll does not bubble: listened to on the way down
    this.shadowRoot.addEventListener("scroll", (e) => this._fade(e.target), true);
    this.shadowRoot.addEventListener("change", (e) => this._onChange(e));
    this.shadowRoot.addEventListener("input", (e) => {
      if (e.target.dataset?.do === "brightness") this.$(".bv").textContent = e.target.value;
      if (e.target.dataset?.do === "tone") this.$(".tv-tone").textContent = signed(-Number(e.target.value));
    });
    // "error" does not bubble: listen on the way down. A gallery tile whose thumbnail cannot be loaded is left out.
    this.shadowRoot.addEventListener("error", (e) => {
      const img = e.target;
      if (img.tagName !== "IMG") return;
      const tile = img.closest(".museum-tile");
      if (tile) {
        this._museum.items = this._museum.items.filter((x) => x.key !== tile.dataset.work);
        tile.remove();
      } else img.hidden = true;
    }, true);
    this.shadowRoot.addEventListener("keydown", (e) => {
      if (e.key === "Enter" && e.target.matches?.("[data-field=query]")) this._search(0);
      if (e.key === "Escape" && this._museum.open) { this._museum.open = null; this._paintMuseums(); }
    });
  }

  // ------------------------------------------------------------------ what Home Assistant asks of a card
  static getStubConfig(hass) {
    const mine = Object.values(hass?.entities || {}).find((e) => e.platform === "framedeck" && e.entity_id.startsWith("media_player."));
    return { entity: mine ? mine.entity_id : "" };
  }

  static getConfigForm() {
    const fr = (document.documentElement.lang || "").startsWith("fr");
    const labels = fr
      ? { entity: "Téléviseur", title: "Titre", columns: "Colonnes de la galerie", max_height: "Hauteur maximale de la galerie (px)",
          show_settings: "Luminosité, ton et diaporama", show_museums: "Onglet Galerie", show_send: "Onglet Envoyer" }
      : { entity: "TV", title: "Title", columns: "Gallery columns", max_height: "Gallery maximum height (px)",
          show_settings: "Brightness, tone and slideshow", show_museums: "Gallery tab", show_send: "Send tab" };
    return {
      schema: [
        { name: "entity", required: true, selector: { entity: { filter: { integration: "framedeck", domain: "media_player" } } } },
        { name: "title", selector: { text: {} } },
        { type: "grid", name: "", schema: [
          { name: "columns", selector: { number: { min: 2, max: 8, mode: "box" } } },
          { name: "max_height", selector: { number: { min: 120, max: 2000, mode: "box" } } },
        ] },
        { type: "grid", name: "", schema: [
          { name: "show_settings", selector: { boolean: {} } },
          { name: "show_museums", selector: { boolean: {} } },
          { name: "show_send", selector: { boolean: {} } },
        ] },
      ],
      computeLabel: (s) => labels[s.name] || s.name,
    };
  }

  setConfig(config) {
    if (!config || typeof config !== "object") throw new Error("Invalid configuration");
    this._config = { columns: 4, max_height: 420, show_settings: true, show_museums: true, show_send: true, ...config };
    this._built = false;
    this._gallery = null;
    this._signature = "";
    if (this._hass) this._sync();
  }

  set hass(hass) {
    this._hass = hass;
    this._sync();
  }

  getCardSize() { return 9; }
  getGridOptions() { return { columns: 12, min_columns: 6, rows: "auto" }; }

  // ------------------------------------------------------------------ helpers
  get _t() { return TEXT[(this._hass?.language || "en").slice(0, 2)] || TEXT.en; }
  get _player() { return this._hass?.states[this._config?.entity]; }
  _state(name) { const id = this._gallery?.entities?.[name]; return id ? this._hass.states[id] : undefined; }
  _url(path) { return path && path.startsWith("/") ? this._hass.hassUrl(path) : path; }
  $(sel) { return this.shadowRoot.querySelector(sel); }

  _toast(text, error = false) {
    const el = this.$(".toast");
    if (!el) return;
    el.textContent = text;
    el.className = `toast on${error ? " err" : ""}`;
    clearTimeout(this._toastTimer);
    this._toastTimer = setTimeout(() => { el.className = "toast"; }, error ? 7000 : 3200);
  }

  /** Runs one action; shows the progress line, and the reason when it fails. */
  async _run(fn) {
    this._pending += 1;
    this.$(".busy")?.classList.add("on");
    try {
      return await fn();
    } catch (err) {
      this._toast(err?.message || String(err), true);
      return undefined;
    } finally {
      this._pending -= 1;
      if (!this._pending) this.$(".busy")?.classList.remove("on");
    }
  }

  _call(domain, service, data = {}, response = false) {
    return this._hass.callService(domain, service, data, undefined, false, response).then((r) => (response ? r?.response : r));
  }

  _action(service, data = {}, response = true) {
    return this._call("framedeck", service, { entity_id: this._config.entity, ...data }, response);
  }

  // ------------------------------------------------------------------ data
  _sync() {
    if (!this._config) return;
    if (!this._built) this._build();
    const player = this._player;
    if (!this._config.entity || !player) {
      this.$(".missing").hidden = false;
      this.$(".missing").textContent = this._config.entity ? this._t.not_found : this._t.choose;
      this.$(".body").hidden = true;
      return;
    }
    const a = player.attributes;
    const signature = [player.state, a.content_id, a.artworks, a.art_mode, a.favorite, a.matte, a.media_title].join("|");
    if (signature !== this._signature || (!this._gallery && !this._error)) {
      this._signature = signature;
      this._load();
    }
    this._paintLive();
  }

  async _load() {
    if (this._loading) { this._again = true; return; }
    this._loading = true;
    try {
      this._gallery = await this._hass.callWS({ type: "framedeck/gallery", entity_id: this._config.entity });
      this._error = null;
    } catch (err) {
      this._error = err?.message || String(err);
    }
    this._loading = false;
    if (this._again) { this._again = false; this._load(); return; }
    this._paint();
  }

  // ------------------------------------------------------------------ skeleton (built once per configuration)
  _build() {
    const t = this._t;
    const c = this._config;
    this.shadowRoot.innerHTML = `
      <style>${STYLE}</style>
      <ha-card>
        <div class="busy"></div>
        <div class="missing" hidden></div>
        <div class="body">
          <div class="stage">
            <div class="name"></div>
            <div class="tv"><img alt="" hidden><div class="veil"><span></span><button data-do="wake">${esc(t.wake)}</button></div></div>
            <div class="plaque"><div class="t"></div><div class="s"></div></div>
          </div>
          <div class="bar">
            <button class="ic" data-do="previous" title="${esc(t.previous)}" aria-label="${esc(t.previous)}"><ha-icon icon="mdi:chevron-left"></ha-icon></button>
            <button class="ic" data-do="random" title="${esc(t.random)}" aria-label="${esc(t.random)}"><ha-icon icon="mdi:shuffle-variant"></ha-icon></button>
            <button class="ic" data-do="next" title="${esc(t.next)}" aria-label="${esc(t.next)}"><ha-icon icon="mdi:chevron-right"></ha-icon></button>
            <button class="ic" data-do="favorite" title="${esc(t.favorite)}" aria-label="${esc(t.favorite)}"><ha-icon icon="mdi:star-outline"></ha-icon></button>
            <button class="ic" data-do="refresh" title="${esc(t.refresh)}" aria-label="${esc(t.refresh)}"><ha-icon icon="mdi:refresh"></ha-icon></button>
            <span class="grow"></span>
            <label class="toggle"><span>${esc(t.art_mode)}</span><input type="checkbox" data-do="art_mode"><i></i></label>
          </div>
          <div class="settings" ${c.show_settings ? "" : "hidden"}>
            <label>${esc(t.brightness)}<span class="row"><input type="range" min="1" max="10" step="1" data-do="brightness"><b class="bv"></b></span></label>
            <label class="tone" hidden>${esc(t.tone)}<span class="row"><input type="range" min="-5" max="5" step="1" data-do="tone"><b class="tv-tone"></b></span>
              <span class="ends"><span>${esc(t.warm)}</span><span>${esc(t.cool)}</span></span></label>
            <div class="field"><label for="rot">${esc(t.slideshow)}</label><span class="row"><select id="rot" data-do="rotation"></select>
              <label class="toggle"><input type="checkbox" data-do="shuffle"><i></i><span>${esc(t.shuffle)}</span></label></span></div>
          </div>
          <div class="tabs">
            <button data-tab="gallery"></button>
            ${c.show_museums ? `<button data-tab="museums">${esc(t.museums)}</button>` : ""}
            ${c.show_send ? `<button data-tab="send">${esc(t.send)}</button>` : ""}
          </div>
          <div class="panel" data-panel="gallery"></div>
          <div class="panel museum" data-panel="museums" hidden></div>
          <div class="panel" data-panel="send" hidden></div>
        </div>
        <div class="toast" role="status"></div>
      </ha-card>`;
    this.style.setProperty("--cols", String(c.columns));
    this.style.setProperty("--max-h", `${c.max_height}px`);
    this._built = true;
    if (this._tab === "museums" && !c.show_museums) this._tab = "gallery";
    if (this._tab === "send" && !c.show_send) this._tab = "gallery";
    this._paintMuseums();
    this._paintSend();
    this._showTab(this._tab);
  }

  _showTab(tab) {
    this._tab = tab;
    this.shadowRoot.querySelectorAll("[data-tab]").forEach((b) => b.classList.toggle("on", b.dataset.tab === tab));
    this.shadowRoot.querySelectorAll("[data-panel]").forEach((p) => { p.hidden = p.dataset.panel !== tab; });
    // a list measured while its tab was hidden has no height: measure it now that it shows
    this.shadowRoot.querySelectorAll("[data-panel]:not([hidden]) .grid").forEach((g) => this._fade(g));
    if (tab === "museums" && !this._museum.searched && !this._museum.busy && this._hass) this._search(0);
  }

  // ------------------------------------------------------------------ painting
  /** What changes with every state update: cheap, never rebuilds a list. */
  _paintLive() {
    const t = this._t;
    const player = this._player;
    const g = this._gallery;
    this.$(".missing").hidden = true;
    this.$(".body").hidden = false;
    const a = player.attributes;
    const unavailable = player.state === "unavailable";
    const off = player.state === "off";
    const watching = !unavailable && !off && a.art_mode === false;

    this.$(".name").textContent = this._config.title || a.friendly_name || "";
    const tv = this.$(".tv");
    tv.classList.toggle("dim", unavailable || off || watching);
    tv.classList.toggle("portrait", !!g && g.target[0] < g.target[1]);
    this.$(".veil span").textContent = unavailable ? t.unavailable : off ? t.off : t.watching;
    this.$("[data-do=wake]").hidden = unavailable;

    const image = this._state("image");
    const current = g?.artworks.find((x) => x.content_id === a.content_id);
    const src = image?.attributes.entity_picture || current?.thumb || "";
    const img = this.$(".tv img");
    if (src && img.dataset.src !== src) { img.dataset.src = src; img.src = this._url(src); }
    img.hidden = !src;

    // the TV only has ids: a picture nobody named is "Untitled", not "MY_F0012"
    const named = a.media_title && a.media_title !== a.content_id ? a.media_title : current?.title;
    const title = named || (a.content_id ? (a.content_id.startsWith("MY_F") ? t.untitled : t.art_store) : "");
    this.$(".plaque .t").textContent = unavailable ? "" : title;
    this.$(".plaque .s").textContent = unavailable ? "" : (a.media_artist || current?.subtitle || "");

    const awake = !unavailable && !off;
    for (const name of ["previous", "next", "random"]) this.$(`[data-do=${name}]`).disabled = !awake || !(g?.artworks.length);
    const fav = this.$("[data-do=favorite]");
    fav.disabled = !awake || !current;
    fav.classList.toggle("on", !!a.favorite);
    fav.querySelector("ha-icon").setAttribute("icon", a.favorite ? "mdi:star" : "mdi:star-outline");
    this.$("[data-do=refresh]").disabled = unavailable;

    const art = this.$("[data-do=art_mode]");
    art.checked = !!a.art_mode && awake;
    art.disabled = unavailable;

    const b = this._state("brightness");
    const slider = this.$("[data-do=brightness]");
    const known = !!b && b.state !== "" && !Number.isNaN(Number(b.state));
    slider.disabled = !known;
    if (known && this.shadowRoot.activeElement !== slider) { slider.value = b.state; this.$(".bv").textContent = b.state; }
    if (!known) this.$(".bv").textContent = "–";

    // colour tone: warm on the left like the FrameDeck apps; the TV's own scale is the other way round
    const tn = this._state("tone");
    const toneKnown = !!tn && tn.state !== "" && !Number.isNaN(Number(tn.state));
    this.$(".tone").hidden = !toneKnown;
    const ts = this.$("[data-do=tone]");
    if (toneKnown && this.shadowRoot.activeElement !== ts) { ts.value = String(-Number(tn.state)); this.$(".tv-tone").textContent = signed(-Number(ts.value)); }

    const rot = this.$("[data-do=rotation]");
    if (g && rot.dataset.filled !== "1") {
      rot.innerHTML = g.rotation.choices.map((m) => `<option value="${m}">${esc(t.rot[m] ?? `${m} min`)}</option>`).join("");
      rot.dataset.filled = "1";
    }
    if (g && this.shadowRoot.activeElement !== rot) rot.value = String(g.rotation.minutes);
    rot.disabled = !awake;
    const sh = this.$("[data-do=shuffle]");
    sh.checked = this._state("shuffle")?.state === "on";
    sh.disabled = !awake;
  }

  /** After the gallery was read again. */
  _paint() {
    if (!this._built || !this._player) return;
    this._paintLive();
    this._paintGallery();
    this._fillSendChoices();
  }

  _paintGallery() {
    const t = this._t;
    const g = this._gallery;
    const panel = this.$("[data-panel=gallery]");
    this.$("[data-tab=gallery]").textContent = g ? `${t.gallery} (${g.artworks.length})` : t.gallery;
    if (!g) { panel.innerHTML = `<div class="note">${esc(this._error || "")}</div>`; return; }
    if (!g.artworks.length) { panel.innerHTML = `<div class="note">${esc(t.empty)}</div>`; return; }
    if (this._selected && !g.artworks.some((x) => x.content_id === this._selected)) this._selected = null;
    const scroll = panel.querySelector(".grid")?.scrollTop || 0;
    const tiles = g.artworks.map((x) => `
      <button class="tile${x.content_id === g.current ? " now" : ""}${x.content_id === this._selected ? " sel" : ""}"
              data-show="${esc(x.content_id)}" title="${esc(x.title || x.content_id)}">
        <img loading="lazy" alt="${esc(x.title || x.content_id)}" src="${esc(this._url(x.thumb))}">
        ${x.favorite ? '<span class="star">★</span>' : ""}
        ${x.title ? `<span class="cap"><b>${esc(x.title)}</b></span>` : ""}
        <span class="dots" role="button" data-select="${esc(x.content_id)}" aria-label="…">⋯</span>
      </button>`).join("");
    panel.innerHTML = `<div class="grid">${tiles}</div>${this._sheet()}`;
    panel.querySelector(".grid").scrollTop = scroll;
    this._fade(panel.querySelector(".grid"));
  }

  /** Marks a list that continues below what is visible. */
  _fade(grid) {
    if (!grid?.classList?.contains("grid")) return;
    grid.classList.toggle("more", grid.scrollHeight - grid.scrollTop - grid.clientHeight > 8);
  }

  _sheet() {
    const t = this._t;
    const x = this._gallery?.artworks.find((y) => y.content_id === this._selected);
    if (!x) return "";
    const size = x.width && x.height ? `${x.width} × ${x.height}` : "";
    const origin = x.sent_by_home_assistant ? t.from_ha : "";
    const remove = this._confirm
      ? `<button class="btn danger" data-do="delete_yes">${esc(t.sure)}</button><button class="btn" data-do="delete_no">${esc(t.cancel)}</button>`
      : `<button class="btn danger" data-do="delete">${esc(t.remove)}</button>`;
    return `<div class="sheet">
      <div class="what"><b>${esc(x.title || x.content_id)}</b><small>${esc([x.subtitle, size, origin].filter(Boolean).join(" · "))}</small></div>
      <button class="btn main" data-show="${esc(x.content_id)}">${esc(t.show)}</button>
      <button class="btn" data-do="fav_selected">${x.favorite ? "★" : "☆"} ${esc(t.favorite)}</button>
      ${remove}</div>`;
  }

  _paintMuseums() {
    const t = this._t;
    const m = this._museum;
    const panel = this.$("[data-panel=museums]");
    if (!panel) return;
    const lang = this._t === TEXT.fr ? "fr" : "en";
    const chips = [`<button class="chip${m.collection ? "" : " on"}" data-col="">${esc(t.all)}</button>`]
      .concat(m.collections.map((c) => `<button class="chip${m.collection === c.id ? " on" : ""}" data-col="${esc(c.id)}">${esc(c.name)}</button>`)).join("");
    const by = (x) => [x.artist, x.year].filter(Boolean).join(" · ");
    const tiles = m.items.map((x) => `
      <button class="tile museum-tile${x.orientation === "portrait" ? " portrait" : ""}" data-work="${esc(x.key)}" title="${esc([x.title, by(x)].filter(Boolean).join(" · "))}">
        <img loading="lazy" referrerpolicy="no-referrer" alt="${esc(x.title)}" src="${esc(x.thumb_url)}">
        <span class="cap"><b>${esc(x.title || x.artist || x.key)}</b></span>
      </button>`).join("");
    const d = m.day;
    const day = d ? `<button class="day${d.orientation === "portrait" ? " portrait" : ""}" data-work="${esc(d.key)}">
        <img alt="${esc(d.title)}" referrerpolicy="no-referrer" src="${esc(d.thumb_url)}">
        <div><small>${esc(t.daily)}</small><b>${esc(d.title)}</b><span>${esc(by(d))}</span></div></button>` : "";
    const all = [...m.items, ...(d ? [d] : [])];
    const o = m.open ? all.find((x) => x.key === m.open) : null;
    const sheet = o ? `<div class="sheet work">
        <img class="wk" alt="" referrerpolicy="no-referrer" src="${esc(o.thumb_url)}">
        <div class="what"><b>${esc(o.title)}</b><small>${esc([by(o), `${o.width} × ${o.height}`].filter(Boolean).join(" · "))}</small></div>
        <button class="btn main" data-do="send_work">${esc(t.send_it)}</button>
        <button class="btn" data-do="close_work">${esc(t.close)}</button>
        ${o.description ? `<p>${esc(o.description)}</p>` : ""}</div>` : "";
    panel.innerHTML = `
      ${m.count ? `<div class="note" style="padding-top:0">${esc(t.count.replace("{n}", m.count.toLocaleString(lang)))}</div>` : ""}
      <div class="searchrow">
        <input type="search" data-field="query" placeholder="${esc(t.search)}" value="${esc(m.query)}">
        <button class="btn main" data-do="search">${esc(t.go)}</button>
      </div>
      <div class="chips cols">${chips}</div>
      ${day}${sheet}
      ${tiles ? `<div class="grid">${tiles}</div>` : (m.searched && !m.busy && !m.error ? `<div class="note">${esc(t.nothing)}</div>` : "")}
      ${m.error ? `<div class="note">${esc(m.error)}</div>` : ""}
      ${m.more ? `<div class="searchrow" style="margin:10px 0 0"><button class="btn" data-do="more">${esc(t.more)}</button></div>` : ""}`;
    this._fade(panel.querySelector(".grid"));
  }

  _paintSend() {
    const t = this._t;
    const panel = this.$("[data-panel=send]");
    if (!panel) return;
    const opts = (o) => Object.entries(o).map(([k, v]) => `<option value="${esc(k)}">${esc(v)}</option>`).join("");
    panel.innerHTML = `<div class="form">
      <label class="wide">${esc(t.source)}<input type="text" data-field="source" placeholder="${esc(t.source_hint)}" autocomplete="off" spellcheck="false"></label>
      <label>${esc(t.fit)}<select data-field="fit">${opts(t.fits)}</select></label>
      <label>${esc(t.effect)}<select data-field="effect">${opts(t.effects)}</select></label>
      <label>${esc(t.matte)}<select data-field="matte"><option value="">${esc(t.none)}</option></select></label>
      <label>${esc(t.frame)}<select data-field="frame"><option value="">${esc(t.none)}</option></select></label>
      <label class="wide">${esc(t.title)}<input type="text" data-field="title" autocomplete="off"></label>
      <label class="check wide"><input type="checkbox" data-field="caption"> ${esc(t.caption)}</label>
      <div class="report" hidden></div>
      <div class="actions"><button class="btn" data-do="check">${esc(t.check)}</button><button class="btn main" data-do="send">${esc(t.send_now)}</button></div>
    </div>`;
    this._fillSendChoices();
  }

  _fillSendChoices() {
    const g = this._gallery;
    const matte = this.$("[data-field=matte]");
    if (!g || !matte || matte.dataset.filled === "1") return;
    const fr = (this._hass.language || "").startsWith("fr");
    const types = (g.matte_types || []).filter((x) => x !== "none");
    const combos = types.flatMap((ty) => (g.matte_colors || []).map((co) => `${ty}_${co}`));
    matte.innerHTML = `<option value="">${esc(this._t.none)}</option>`
      + combos.map((m) => `<option value="${esc(m)}">${esc(m.replace("_", " · "))}</option>`).join("");
    matte.dataset.filled = "1";
    this.$("[data-field=frame]").innerHTML = `<option value="">${esc(this._t.none)}</option>`
      + (g.frames || []).map((f) => `<option value="${esc(f.id)}">${esc(fr ? f.fr : f.en)}</option>`).join("");
  }

  // ------------------------------------------------------------------ events
  _onClick(e) {
    const path = e.composedPath();
    const hit = (attr) => path.find((n) => n.dataset && n.dataset[attr] !== undefined);
    let el;
    if ((el = hit("tab"))) return this._showTab(el.dataset.tab);
    if ((el = hit("select"))) {
      e.stopPropagation();
      this._selected = this._selected === el.dataset.select ? null : el.dataset.select;
      this._confirm = false;
      return this._paintGallery();
    }
    if ((el = hit("show"))) return this._run(() => this._action("show_artwork", { content_id: el.dataset.show }, false));
    if ((el = hit("work"))) { this._keepQuery(); this._museum.open = el.dataset.work; return this._paintMuseums(); }
    if ((el = hit("col"))) { this._keepQuery(); this._museum.collection = el.dataset.col || null; this._museum.open = null; return this._search(0); }
    if ((el = hit("do")) && el.tagName !== "INPUT" && el.tagName !== "SELECT") return this._do(el.dataset.do);
    return undefined;
  }

  _keepQuery() {
    const q = this.$("[data-field=query]");
    if (q) this._museum.query = q.value;
  }

  _onChange(e) {
    const el = e.target;
    const name = el.dataset?.do;
    const id = (n) => this._gallery?.entities?.[n];
    if (name === "art_mode") {
      return this._run(() => this._call("switch", el.checked ? "turn_on" : "turn_off", { entity_id: id("art_mode") }));
    }
    if (name === "brightness") {
      return this._run(() => this._call("number", "set_value", { entity_id: id("brightness"), value: Number(el.value) }));
    }
    if (name === "tone") {
      return this._run(() => this._call("number", "set_value", { entity_id: id("tone"), value: -Number(el.value) }));
    }
    if (name === "rotation") {
      return this._run(async () => { await this._action("set_rotation", { minutes: Number(el.value) }, false); await this._load(); });
    }
    if (name === "shuffle") {
      return this._run(() => this._call("switch", el.checked ? "turn_on" : "turn_off", { entity_id: id("shuffle") }));
    }
    return undefined;
  }

  _do(what) {
    const t = this._t;
    const player = this._config.entity;
    switch (what) {
      case "wake": return this._run(() => this._call("media_player", "turn_on", { entity_id: player }));
      case "previous": return this._run(() => this._call("media_player", "media_previous_track", { entity_id: player }));
      case "next": return this._run(() => this._call("media_player", "media_next_track", { entity_id: player }));
      case "random": return this._run(() => this._action("show_random", {}, false));
      case "refresh": return this._run(async () => {
        const button = this._gallery?.entities?.refresh;
        if (button) await this._call("button", "press", { entity_id: button });
        else await this._call("homeassistant", "update_entity", { entity_id: player });
        await this._load();
      });
      case "favorite": return this._run(() => this._action("set_favorite", { favorite: !this._player.attributes.favorite }, false));
      case "fav_selected": {
        const x = this._gallery.artworks.find((y) => y.content_id === this._selected);
        return this._run(async () => {
          await this._action("set_favorite", { content_id: x.content_id, favorite: !x.favorite }, false);
          await this._load();
        });
      }
      case "delete": this._confirm = true; return this._paintGallery();
      case "delete_no": this._confirm = false; return this._paintGallery();
      case "delete_yes": return this._run(async () => {
        const res = await this._action("delete_artworks", { content_ids: [this._selected], keep_favorites: false });
        const r = res?.results?.[0] || {};
        this._confirm = false;
        if (r.deleted?.length) { this._selected = null; this._toast(t.deleted); } else this._toast(t.refused, true);
        await this._load();
      });
      case "search": return this._search(0);
      case "more": return this._search(this._museum.page + 1);
      case "send_work": return this._sendMuseum({ artwork: this._museum.open });
      case "close_work": this._museum.open = null; return this._paintMuseums();
      case "check": return this._check();
      case "send": return this._send();
      default: return undefined;
    }
  }

  // ------------------------------------------------------------------ the FrameDeck gallery
  _search(page) {
    const m = this._museum;
    this._keepQuery();
    m.busy = true;
    return this._run(async () => {
      try {
        const msg = { type: "framedeck/artgallery/browse", query: m.query.trim(), page, lang: this._t === TEXT.fr ? "fr" : "en",
          portrait: this._gallery?.orientation === "portrait" };
        if (m.collection) msg.collection = m.collection;
        const res = await this._hass.callWS(msg);
        m.items = page ? m.items.concat(res.items) : res.items;
        m.page = page; m.more = res.more; m.count = res.count; m.collections = res.collections || m.collections;
        if (!page) m.day = res.day;
        m.error = "";
      } catch (err) {
        m.error = err?.message || String(err);
      } finally {
        m.busy = false; m.searched = true;
        this._paintMuseums();
      }
    });
  }

  _sendMuseum(data) {
    const t = this._t;
    this._toast(t.sending);
    return this._run(async () => {
      const res = await this._action("send_gallery_artwork", data);
      const r = res?.results?.[0];
      this._museum.open = null;
      this._paintMuseums();
      if (r) this._toast(`${r.reused ? t.reused : t.sent}${r.artwork?.title ? ` · ${r.artwork.title}` : ""}`);
      await this._load();
    });
  }

  // ------------------------------------------------------------------ sending a picture
  _form() {
    const v = (f) => this.$(`[data-field=${f}]`).value.trim();
    const data = { source: v("source") };
    for (const f of ["fit", "effect", "matte", "frame", "title"]) {
      const value = v(f);
      if (value && !(f === "fit" && value === "auto") && !(f === "effect" && value === "original")) data[f] = value;
    }
    if (this.$("[data-field=caption]").checked) data.caption = true;
    return data;
  }

  _check() {
    const t = this._t;
    const { source, matte } = this._form();
    if (!source) return this.$("[data-field=source]").focus();
    return this._run(async () => {
      const res = await this._action("check_picture", { source, ...(matte ? { matte } : {}) });
      const r = res?.results?.[0];
      const box = this.$(".report");
      if (!r) { box.hidden = true; return; }
      const cell = (label, value) => `<div><small>${esc(label)}</small>${esc(value)}</div>`;
      box.innerHTML = cell(t.quality, t.q[r.quality] || r.quality || "–")
        + cell("Pixels", r.width && r.height ? `${r.width} × ${r.height}` : "–")
        + cell(t.sharpness, t.sharp[r.sharp_fill] || r.sharp_fill || "–")
        + cell(t.cropped, r.crop_loss != null ? `${Math.round(r.crop_loss * 100)} %` : "–")
        + cell(t.suggested, t.fits[r.recommended_fit] || r.recommended_fit || "–");
      box.hidden = false;
    });
  }

  _send() {
    const t = this._t;
    const data = this._form();
    if (!data.source) return this.$("[data-field=source]").focus();
    this._toast(t.sending);
    return this._run(async () => {
      const res = await this._action("send_picture", data);
      const r = res?.results?.[0];
      if (r) this._toast(`${r.reused ? t.reused : t.sent} · ${t.quality.toLowerCase()} ${(t.q[r.quality] || r.quality || "").toLowerCase()}`);
      await this._load();
    });
  }
}

if (!customElements.get("framedeck-card")) {
  customElements.define("framedeck-card", FrameDeckCard);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: "framedeck-card",
    name: "FrameDeck",
    description: "A Samsung The Frame TV: what is on screen, its pictures, the FrameDeck gallery, and sending pictures.",
    preview: true,
    documentationURL: "https://github.com/deedeetype/ha-framedeck#dashboard-card",
  });
  console.info(`%c FRAMEDECK-CARD %c ${VERSION} `, "background:#17171a;color:#fff", "background:#d9b45a;color:#17171a");
}
