(() => {
  const DEFAULT_ACCENT_COLOR = '#2f80ed';
  const LEGACY_DEFAULT_ACCENT_COLOR = '#217346';
  const ACCENT_DEFAULT_VERSION = 'office-blue-v1';

  function initialAccentColor() {
    const stored = localStorage.getItem('myoffice.accentColor');
    const migrationPending = localStorage.getItem('myoffice.accentDefaultVersion') !== ACCENT_DEFAULT_VERSION;
    if (migrationPending) {
      localStorage.setItem('myoffice.accentDefaultVersion', ACCENT_DEFAULT_VERSION);
      if (!stored || stored.trim().toLowerCase() === LEGACY_DEFAULT_ACCENT_COLOR) {
        localStorage.setItem('myoffice.accentColor', DEFAULT_ACCENT_COLOR);
        return DEFAULT_ACCENT_COLOR;
      }
    }
    return stored || DEFAULT_ACCENT_COLOR;
  }

  const state = {
    token: localStorage.getItem('myoffice.token') || '',
    database: JSON.parse(localStorage.getItem('myoffice.database') || 'null'),
    user: JSON.parse(localStorage.getItem('myoffice.user') || 'null'),
    permissions: JSON.parse(localStorage.getItem('myoffice.permissions') || '[]'),
    sessionExpiresAt: localStorage.getItem('myoffice.sessionExpiresAt') || '',
    activeTab: localStorage.getItem('myoffice.activeTab') || 'dashboard',
    settingsSection: normalizeSettingsSection(localStorage.getItem('myoffice.settingsSection')),
    accentColor: initialAccentColor(),
    theme: localStorage.getItem('myoffice.theme') || 'system',
    documentSplitViewEnabled: true,
    browserPreference: 'auto',
    cache: {},
    selected: {},
    selectedMany: {},
    selectedAnchor: {},
    sort: {},
    products: [],
    productHierarchyEnabled: localStorage.getItem('myoffice.productHierarchyEnabled') === '1',
    productTreeCollapsed: new Set(),
    // Zuordnungsansicht bei jedem neuen Seitenaufruf standardmaessig anzeigen.
    contractHierarchyEnabled: true,
    contractTreeCollapsed: new Set(),
    selectedContractDocument: null,
    companies: [],
    units: [],
    documentNextNumber:'',
    importApp: {batch:null, headers:[], rawRows:[], candidates:[], mapping:{}, schemas:{}, preview:null, history:[], targetType:'generic', duplicateMode:'skip', headerMode:'auto', sheet:'', sheets:[], format:''},
  };

  const COMMON_UNITS = [
    {code:'', symbol:'', name:'Keine Einheit', category:'Allgemein'},
    {code:'pcs', symbol:'Stk.', name:'Stück', category:'Allgemein'},
    {code:'pair', symbol:'Paar', name:'Paar', category:'Allgemein'},
    {code:'set', symbol:'Satz', name:'Satz', category:'Allgemein'},
    {code:'unit', symbol:'Einheit', name:'Einheit', category:'Allgemein'},
    {code:'service', symbol:'Leistung', name:'Leistung', category:'Allgemein'},
    {code:'hour_service', symbol:'Std.', name:'Arbeitsstunde', category:'Zeit'},
    {code:'pack', symbol:'Pack', name:'Packung', category:'Verpackung'},
    {code:'box', symbol:'Karton', name:'Karton', category:'Verpackung'},
    {code:'crate', symbol:'Kiste', name:'Kiste', category:'Verpackung'},
    {code:'pallet', symbol:'Palette', name:'Palette', category:'Verpackung'},
    {code:'roll', symbol:'Rolle', name:'Rolle', category:'Verpackung'},
    {code:'bag', symbol:'Beutel', name:'Beutel', category:'Verpackung'},
    {code:'bundle', symbol:'Bund', name:'Bund', category:'Verpackung'},
    {code:'bottle', symbol:'Fl.', name:'Flasche', category:'Verpackung'},
    {code:'can', symbol:'Dose', name:'Dose', category:'Verpackung'},
    {code:'tube', symbol:'Tube', name:'Tube', category:'Verpackung'},
    {code:'kg', symbol:'kg', name:'Kilogramm', category:'Masse'},
    {code:'g', symbol:'g', name:'Gramm', category:'Masse'},
    {code:'mg', symbol:'mg', name:'Milligramm', category:'Masse'},
    {code:'t', symbol:'t', name:'Tonne', category:'Masse'},
    {code:'l', symbol:'l', name:'Liter', category:'Volumen'},
    {code:'ml', symbol:'ml', name:'Milliliter', category:'Volumen'},
    {code:'m3', symbol:'m³', name:'Kubikmeter', category:'Volumen'},
    {code:'m', symbol:'m', name:'Meter', category:'Länge'},
    {code:'cm', symbol:'cm', name:'Zentimeter', category:'Länge'},
    {code:'mm', symbol:'mm', name:'Millimeter', category:'Länge'},
    {code:'km', symbol:'km', name:'Kilometer', category:'Länge'},
    {code:'m2', symbol:'m²', name:'Quadratmeter', category:'Fläche'},
    {code:'cm2', symbol:'cm²', name:'Quadratzentimeter', category:'Fläche'},
    {code:'ha', symbol:'ha', name:'Hektar', category:'Fläche'},
    {code:'h', symbol:'h', name:'Stunde', category:'Zeit'},
    {code:'min', symbol:'min', name:'Minute', category:'Zeit'},
    {code:'day', symbol:'Tag', name:'Tag', category:'Zeit'},
    {code:'month', symbol:'Monat', name:'Monat', category:'Zeit'}
  ];

  function mergeUnits(units, useFallback = true) {
    const result = [];
    const seen = new Set();
    const source = (Array.isArray(units) ? units : []).filter(u => u && u.active !== false && u.active !== 0);
    const unitKey = (u) => {
      const code = String(u?.code ?? u?.symbol ?? '').trim().toLowerCase();
      const symbol = String(u?.symbol ?? code).trim().toLowerCase();
      const name = String(u?.name ?? '').trim().toLowerCase();
      const normalizedParts = [code, symbol, name].map(part => String(part || '')
        .normalize('NFD')
        .replace(/[\u0300-\u036f]/g, '')
        .replace(/[^a-z0-9]+/g, '')
      );
      if (!code && !symbol && !name) return 'blank';
      const pieceAliases = new Set(['pcs', 'pc', 'piece', 'pieces', 'st', 'stk', 'stuck', 'stueck']);
      if (normalizedParts.some(part => pieceAliases.has(part))) return 'stueck';
      return (symbol || code || name)
        .normalize('NFD')
        .replace(/[\u0300-\u036f]/g, '')
        .replace(/[^a-z0-9]+/gi, '')
        .toLowerCase();
    };
    const add = (u) => {
      const code = String(u?.code ?? u?.symbol ?? '').trim();
      const key = unitKey(u);
      if (seen.has(key)) return;
      seen.add(key);
      result.push({
        code,
        symbol: String(u?.symbol ?? code).trim(),
        name: String(u?.name ?? '').trim(),
        category: String(u?.category ?? 'Sonstige').trim(),
        active: u?.active ?? 1
      });
    };
    add(COMMON_UNITS[0]);
    if (source.length) source.forEach(add);
    else if (useFallback) COMMON_UNITS.slice(1).forEach(add);
    return result;
  }


  function normalizeSettingsSection(value) {
    const allowed = new Set(['appearance','databases','system','users','roles','general','units','taxes','presets','payment','numbers','reminders','audit','recycleBin']);
    return allowed.has(value) ? value : 'appearance';
  }

  const $ = (id) => document.getElementById(id);
  const content = $('content');
  const modal = $('modal');
  const modalTitle = $('modalTitle');
  const modalBody = $('modalBody');
  const pageTitle = $('pageTitle');
  const pageSubtitle = $('pageSubtitle');
  const globalSearch = $('globalSearch');
  let searchResultCounter = $('searchResultCounter');
  let searchPrevious = $('searchPrevious');
  let searchNext = $('searchNext');
  const ribbonCommands = $('ribbonCommands');
  const ribbonActionsTitle = $('ribbonActionsTitle');
  let modalGeneratedFormId = 0;
  let searchNavigationIndex = -1;

  function ensureSearchNavigationControls(){
    if(searchResultCounter&&searchPrevious&&searchNext)return;
    const navigator=document.createElement('div');
    navigator.id='searchNavigator';
    navigator.className='search-navigator';
    navigator.setAttribute('aria-label','Suchtreffer durchlaufen');
    navigator.innerHTML='<span id="searchResultCounter" class="search-result-counter" aria-live="polite">0 / 0</span><button id="searchPrevious" class="search-navigation-button" type="button" title="Vorheriger Treffer" aria-label="Vorheriger Treffer" disabled>↑</button><button id="searchNext" class="search-navigation-button" type="button" title="Nächster Treffer" aria-label="Nächster Treffer" disabled>↓</button>';
    globalSearch?.insertAdjacentElement('afterend',navigator);
    searchResultCounter=$('searchResultCounter');
    searchPrevious=$('searchPrevious');
    searchNext=$('searchNext');
  }

  function modalActionIconFor(label = '') {
    const text = String(label || '').replace(/\s+/g, ' ').trim().toLowerCase();
    if (!text) return 'bi-dash';
    if (text.includes('speichern') || text.includes('abschließen') || text === 'ok' || text.includes('buchen') || text.includes('prüfen')) return 'bi-check-lg';
    if (text.includes('abbrechen') || text.includes('schließen') || text.includes('löschen') || text.includes('verwerfen') || text.includes('entfernen')) return 'bi-x-lg';
    if (text.includes('zurück')) return 'bi-arrow-return-left';
    if (text.includes('öffnen') || text.includes('ansehen')) return 'bi-arrow-up-right';
    if (text.includes('drucken')) return 'bi-printer';
    if (text.includes('pdf')) return 'bi-eye';
    if (text.includes('bearbeiten')) return 'bi-pencil';
    if (text.includes('erstellen') || text.includes('hinzufügen') || text.includes('neu')) return 'bi-plus';
    if (text.includes('import') || text.includes('hochladen')) return 'bi-upload';
    return 'bi-dash';
  }

  function setModalActionButtonLabel(button, label) {
    if (!button) return;
    const icon = modalActionIconFor(label);
    button.innerHTML = `<span class="button-inline-icon" aria-hidden="true">${ribbonIconHtml(icon)}</span><span class="button-text">${escapeHtml(label)}</span>`;
    button.dataset.modalActionDecorated = '1';
  }

  function decorateModalActionButton(button) {
    if (!button || button.classList.contains('icon-button')) return;
    const label = String(button.textContent || '').replace(/^[•✓×↩↗⎙▣✎＋⇪⇧]\s*/, '').trim();
    if (!label) return;
    if (button.dataset.modalActionDecorated === '1' && button.querySelector('.button-inline-icon')) return;
    setModalActionButtonLabel(button, label);
  }

  function ensureModalActionHost() {
    const header = modal?.querySelector('.modal-header');
    if (!header) return null;
    let host = header.querySelector('.modal-header-actions');
    if (!host) {
      host = document.createElement('div');
      host.className = 'modal-header-actions';
      host.setAttribute('aria-label', 'Fensteraktionen');
      header.insertBefore(host, $('modalClose'));
    }
    return host;
  }

  function clearModalHeaderActions() {
    const host = modal?.querySelector('.modal-header-actions');
    if (host) host.innerHTML = '';
  }

  function moveModalActionsToHeader() {
    if (!modal || modal.classList.contains('hidden')) return;
    const host = ensureModalActionHost();
    if (!host) return;
    const groups = Array.from(modalBody.querySelectorAll('.modal-actions'));
    if (!groups.length) return;
    for (const group of groups) {
      const form = group.closest('form');
      if (form && !form.id) form.id = `modalGeneratedForm${++modalGeneratedFormId}`;
      const buttons = Array.from(group.querySelectorAll('button'));
      for (const button of buttons) {
        if (form && !button.hasAttribute('form')) button.setAttribute('form', form.id);
        if (!button.hasAttribute('type')) button.setAttribute('type', form ? 'submit' : 'button');
        decorateModalActionButton(button);
        button.classList.add('modal-header-action-button');
        host.appendChild(button);
      }
      group.remove();
    }
  }

  const modalActionObserver = new MutationObserver(() => window.requestAnimationFrame(moveModalActionsToHeader));
  modalActionObserver.observe(modalBody, {childList:true, subtree:true});

  const has = (...perms) => perms.some(p => state.permissions.includes(p));
  const canViewFinance = () => has('finance.view','invoices.view');
  const TAB_PERMISSIONS = {printing:'print.center',dashboard:'dashboard.view',companies:'companies.view',products:'products.view',stock:'stock.view',orders:'orders.view',purchases:'purchasing.view',deliveries:'deliveries.view',invoices:'invoices.view',credits:'credits.view',reminders:'reminders.view',archive:'archive.view'};
  const tabAllowed = tab => tab === 'printing' ? has('purchasing.view','orders.view','deliveries.view','invoices.view','credits.view','reminders.view') : tab !== 'finance' && (tab === 'settings' || tab === 'importApp' || !TAB_PERMISSIONS[tab] || has(TAB_PERMISSIONS[tab]));
  const SETTINGS_PERMISSIONS = {databases:'users.manage',system:'users.manage',users:'users.manage',roles:'users.manage',units:'settings.manage',taxes:'settings.manage',presets:'settings.manage',payment:'settings.manage',numbers:'settings.manage',reminders:'settings.manage',audit:'audit.view',recycleBin:'settings.manage'};
  const settingsSectionAllowed = section => {
    if (section === 'appearance') return true;
    if (section === 'general') return has('settings.manage','sender.manage','archive.manage');
    return !SETTINGS_PERMISSIONS[section] || has(SETTINGS_PERMISSIONS[section]);
  };
  const DOCUMENT_MANAGE_PERMISSIONS = {'Rechnung':'invoices.manage','Lieferschein':'deliveries.manage','Auftragsbestätigung':'orders.manage','Gutschrift':'credits.manage','Mahnung':'reminders.manage'};
  const canManageDocument = type => has(DOCUMENT_MANAGE_PERMISSIONS[String(type||'')] || 'invoices.manage');
  const fmtMoney = v => `${Number(v || 0).toLocaleString('de-DE', {minimumFractionDigits: 2, maximumFractionDigits: 2})} €`;
  const fmtMoneyInput = v => Number(toNum(v, 0)).toLocaleString('de-DE', {minimumFractionDigits: 2, maximumFractionDigits: 2, useGrouping: false});
  const today = () => { const d=new Date(); return `${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`; };
  // --- Deutsche Datumseingabe (TT.MM.JJJJ) fuer alle input[type=date] ---
  const pad2 = n => String(n).padStart(2, '0');
  const isoToGermanDate = iso => { const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(iso || '').trim()); return m ? `${m[3]}.${m[2]}.${m[1]}` : ''; };
  const parseGermanDateToIso = text => {
    const s = String(text || '').trim();
    if (!s) return '';
    if (/^\d{4}-\d{2}-\d{2}/.test(s)) return s.slice(0, 10);
    const m = /^(\d{1,2})\.(\d{1,2})\.(\d{2}|\d{4})$/.exec(s);
    if (!m) return null;
    const day = Number(m[1]), month = Number(m[2]);
    let year = Number(m[3]);
    if (m[3].length === 2) year = 2000 + year;
    if (month < 1 || month > 12 || day < 1 || day > 31) return null;
    const probe = new Date(Date.UTC(year, month - 1, day));
    if (probe.getUTCFullYear() !== year || probe.getUTCMonth() !== month - 1 || probe.getUTCDate() !== day) return null;
    return `${year}-${pad2(month)}-${pad2(day)}`;
  };
  const syncDateOverlay = el => {
    const text = el?.parentElement?.querySelector('.de-date-text');
    if (text && !text.matches(':focus')) text.value = isoToGermanDate(el.value);
  };
  const dispatchDateChange = el => { el.dispatchEvent(new Event('input', { bubbles: true })); el.dispatchEvent(new Event('change', { bubbles: true })); };
  function buildGermanDateField(dateInput) {
    const wrap = document.createElement('span');
    wrap.className = 'de-date-wrap';
    const text = document.createElement('input');
    text.type = 'text';
    text.className = 'de-date-text';
    text.inputMode = 'numeric';
    text.placeholder = 'TT.MM.JJJJ';
    text.maxLength = 10;
    text.autocomplete = 'off';
    text.value = isoToGermanDate(dateInput.value);
    text.required = dateInput.required;
    text.disabled = dateInput.disabled;
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'de-date-picker';
    btn.title = 'Kalender öffnen';
    btn.setAttribute('aria-label', 'Kalender öffnen');
    btn.textContent = '🗓';
    btn.tabIndex = -1;
    btn.disabled = dateInput.disabled;
    dateInput.tabIndex = -1;
    dateInput.removeAttribute('required');
    dateInput.addEventListener('focus', () => { text.focus(); });
    dateInput.addEventListener('change', () => { if (!text.matches(':focus')) text.value = isoToGermanDate(dateInput.value); });
    const apply = () => {
      const iso = parseGermanDateToIso(text.value);
      text.classList.toggle('invalid', iso === null);
      const next = iso ?? '';
      if (dateInput.value !== next) { dateInput.value = next; dispatchDateChange(dateInput); }
    };
    text.addEventListener('input', apply);
    btn.addEventListener('click', () => {
      if (dateInput.disabled) return;
      try { dateInput.showPicker ? dateInput.showPicker() : dateInput.click(); } catch (e) { dateInput.focus(); }
    });
    dateInput.after(wrap);
    wrap.append(text, btn);
    dateInput.classList.add('de-date-hidden');
  }
  function upgradeDateInputs(root) {
    (root || document).querySelectorAll('input[type="date"]').forEach(el => {
      if (el.dataset.deDate === '1') { syncDateOverlay(el); return; }
      el.dataset.deDate = '1';
      buildGermanDateField(el);
    });
  }
  const TABLE_DATE_FIELDS = new Set(['created_at','updated_at','archived_at','order_date','valid_from','valid_until','due_date','issue_date','paid_at','last_seen_at','expires_at']);
  const isDateLikeField = field => TABLE_DATE_FIELDS.has(field) || /(^|_)(date|datum|time|zeit|at)$/.test(String(field || ''));
  function fmtDateCell(value){
    if(value === null || value === undefined || value === '') return '';
    const raw = String(value).trim();
    const m = raw.match(/^(\d{4})-(\d{2})-(\d{2})(?:[T\s](\d{2}):(\d{2})(?::\d{2})?)?/);
    if(!m) return raw;
    const date = `${m[3]}.${m[2]}.${m[1]}`;
    return m[4] ? `${date} ${m[4]}:${m[5]}` : date;
  }
  const escapeHtml = (value) => String(value ?? '').replace(/[&<>'"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;',"'":'&#39;','"':'&quot;'}[c]));
  const toNum = (value, fallback = 0) => {
    if (value === null || value === undefined || String(value).trim() === '') return fallback;
    const parsed = Number(String(value).replace(',', '.'));
    return Number.isFinite(parsed) ? parsed : fallback;
  };

  const normalizeTheme = value => ['light','dark','system'].includes(value) ? value : 'system';
  // MyOffice has one fixed UI scale; stored legacy font-size choices are ignored.
  function restoreInterfaceScale(){document.documentElement.removeAttribute('data-ui-scale');}
  async function loadInterfaceScale(){restoreInterfaceScale();}
  function browserPreferenceKey(){
    const identity=state.user?.central_user_id||state.user?.username||state.user?.id;
    return identity ? 'myoffice.browserPreference.'+String(identity) : null;
  }
  function normalizeBrowserPreference(value){return ['auto','edge','firefox','chrome','other'].includes(value)?value:'auto';}
  function applyBrowserPreference(value,persist=false){
    state.browserPreference=normalizeBrowserPreference(value);
    if(persist&&browserPreferenceKey()){
      localStorage.setItem(browserPreferenceKey(),state.browserPreference);
      api('/api/v1/account/browser',{method:'PUT',body:JSON.stringify({browser:state.browserPreference})})
        .catch(error=>toast('Browserauswahl konnte nicht gespeichert werden: '+error.message,true));
    }
    const input=$('browserPreference');if(input)input.value=state.browserPreference;
  }
  function restoreBrowserPreference(){applyBrowserPreference(localStorage.getItem(browserPreferenceKey()||'')||'auto');}
  async function loadBrowserPreference(){
    try{const result=await api('/api/v1/account/browser');applyBrowserPreference(result.browser);if(browserPreferenceKey())localStorage.setItem(browserPreferenceKey(),state.browserPreference);}
    catch(error){console.warn('Browserauswahl konnte nicht geladen werden:',error);}
  }
  const effectiveTheme = mode => mode === 'dark' ? 'dark' : mode === 'light' ? 'light' : (window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light');
  function applyTheme(value, persist=false){
    const mode=normalizeTheme(value); state.theme=mode;
    document.documentElement.dataset.theme=effectiveTheme(mode);
    if(window.myofficeDesktop)applyAccentColor(DEFAULT_ACCENT_COLOR,false);
    if(persist)localStorage.setItem('myoffice.theme',mode);
    document.querySelectorAll('[data-theme-choice]').forEach(btn=>btn.classList.toggle('active',btn.dataset.themeChoice===mode));
  }

  const normalizeHex = (value) => {
    const raw = String(value || '').trim();
    const match = raw.match(/^#?([0-9a-f]{6})$/i);
    return match ? `#${match[1].toLowerCase()}` : DEFAULT_ACCENT_COLOR;
  };
  const hexToRgb = (hex) => {
    const safe = normalizeHex(hex).slice(1);
    return [0, 2, 4].map(i => parseInt(safe.slice(i, i + 2), 16));
  };
  const shadeHex = (hex, amount) => {
    const [r, g, b] = hexToRgb(hex);
    const adjust = v => Math.max(0, Math.min(255, Math.round(v + amount)));
    return `#${[adjust(r), adjust(g), adjust(b)].map(v => v.toString(16).padStart(2, '0')).join('')}`;
  };
  function applyAccentColor(value, persist = false) {
    const root = document.documentElement;
    const color = window.myofficeDesktop ? (root.dataset.theme==='dark'?'#7295ff':'#0e4ce8') : normalizeHex(value);
    const [r, g, b] = hexToRgb(color);
    state.accentColor = color;
    root.style.setProperty('--accent', color);
    root.style.setProperty('--accent-hover', shadeHex(color, 22));
    root.style.setProperty('--accent-pressed', shadeHex(color, -28));
    root.style.setProperty('--accent-rgb', `${r},${g},${b}`);
    if (persist) localStorage.setItem('myoffice.accentColor', color);
    const titlebarInput = $('accentColor');
    if (titlebarInput) titlebarInput.value = color;
    const settingsInput = $('settingsAccentColor');
    if (settingsInput) settingsInput.value = color;
    document.querySelectorAll('[data-accent], [data-settings-accent]').forEach(btn => {
      const rawColor = btn.dataset.accent ?? btn.dataset.settingsAccent ?? '';
      const btnColor = /^#?[0-9a-f]{6}$/i.test(rawColor.trim()) ? normalizeHex(rawColor) : null;
      btn.classList.toggle('active', Boolean(btnColor && btnColor === color));
    });
  }

  let sessionExpiryTimer = null;
  let sessionResetInProgress = false;

  function clearSessionState() {
    if (sessionExpiryTimer) { clearTimeout(sessionExpiryTimer); sessionExpiryTimer = null; }
    state.token = '';
    state.database = null;
    state.user = null;
    restoreInterfaceScale();
    applyBrowserPreference('auto');
    state.permissions = [];
    state.sessionExpiresAt = '';
    state.cache = {};
    state.selected = {};
    state.selectedMany = {};
    state.selectedAnchor = {};
    persistSession();
  }

  function scheduleSessionExpiry(expiresAt = state.sessionExpiresAt) {
    if (sessionExpiryTimer) { clearTimeout(sessionExpiryTimer); sessionExpiryTimer = null; }
    state.sessionExpiresAt = String(expiresAt || '');
    if (!state.token || !state.sessionExpiresAt) return;
    const expiresMs = Date.parse(state.sessionExpiresAt);
    if (!Number.isFinite(expiresMs)) return;
    const remaining = expiresMs - Date.now();
    if (remaining <= 0) {
      void invalidateClientSession('Die Sitzung ist abgelaufen. Bitte erneut anmelden.');
      return;
    }
    sessionExpiryTimer = setTimeout(() => {
      void invalidateClientSession('Die Sitzung ist abgelaufen. Bitte erneut anmelden.');
    }, Math.min(remaining + 250, 2147483000));
  }

  async function invalidateClientSession(message = 'Die Sitzung ist nicht mehr gültig. Bitte erneut anmelden.') {
    if (sessionResetInProgress) return;
    sessionResetInProgress = true;
    try {
      clearSessionState();
      closeModal();
      setSessionUI();
      content.classList.remove('loading');
      content.innerHTML = '';
      const loginMessage = $('loginMessage');
      if (loginMessage) loginMessage.textContent = message;
      await loadDatabases();
    } finally {
      sessionResetInProgress = false;
    }
  }

  function apiHtmlError(path, response) {
    if (response.status === 404) return `API-Endpunkt nicht gefunden (404): ${path}. Bitte prüfen, ob Oberfläche und Server auf demselben Stand sind.`;
    return `Serverantwort konnte nicht verarbeitet werden (HTTP ${response.status}).`;
  }

  async function api(path, options = {}) {
    const {skipAuthHandling = false, ...fetchOptions} = options;
    const bodyIsFormData = typeof FormData !== 'undefined' && fetchOptions.body instanceof FormData;
    const headers = Object.assign(bodyIsFormData ? {} : {'Content-Type': 'application/json'}, fetchOptions.headers || {});
    if (state.token) headers.Authorization = `Bearer ${state.token}`;
    let response;
    try {
      response = await fetch(path, Object.assign({}, fetchOptions, {headers}));
    } catch (networkError) {
      const err = new Error('Der Server ist nicht erreichbar. Bitte Verbindung und Serverstatus prüfen.');
      err.cause = networkError;
      throw err;
    }
    const text = await response.text();
    const contentType = String(response.headers.get('content-type') || '').toLowerCase();
    let data = {};
    if (text) {
      try {
        data = JSON.parse(text);
      } catch {
        data = {ok:false, error:contentType.includes('text/html') ? apiHtmlError(path, response) : (text || response.statusText)};
      }
    }
    const redirectedToLogin = response.redirected && /\/login(?:[/?#]|$)/i.test(response.url || '');
    const authFailed = response.status === 401 || redirectedToLogin;
    if (authFailed && state.token && path !== '/api/v1/login' && !skipAuthHandling) {
      const message = data.error || 'Die Sitzung ist abgelaufen. Bitte erneut anmelden.';
      await invalidateClientSession(message);
      const err = new Error(message);
      err.status = response.status || 401;
      err.data = data;
      err.sessionHandled = true;
      throw err;
    }
    if (!response.ok || data.ok === false || redirectedToLogin) {
      const err = new Error(data.error || `HTTP ${response.status}`);
      err.status = response.status;
      err.data = data;
      throw err;
    }
    return data;
  }

  const sizeLabel = value => {
    let size=Math.max(0,Number(value||0));
    for(const unit of ['B','KB','MB','GB']){
      if(size<1024||unit==='GB') return unit==='B'?`${Math.round(size)} ${unit}`:`${size.toLocaleString('de-DE',{maximumFractionDigits:1})} ${unit}`;
      size/=1024;
    }
    return `${size.toLocaleString('de-DE',{maximumFractionDigits:1})} GB`;
  };
  function fileToBase64(file){
    return new Promise((resolve,reject)=>{
      const reader=new FileReader();
      reader.onload=()=>resolve(String(reader.result||'').split(',',2)[1]||'');
      reader.onerror=()=>reject(new Error('Datei konnte nicht gelesen werden.'));
      reader.readAsDataURL(file);
    });
  }
  function blobUrlFromBase64(mimeType, contentBase64){
    const raw=atob(String(contentBase64||'')); const bytes=new Uint8Array(raw.length);
    for(let i=0;i<raw.length;i++)bytes[i]=raw.charCodeAt(i);
    return URL.createObjectURL(new Blob([bytes],{type:mimeType||'application/octet-stream'}));
  }
  function downloadBase64(filename,mimeType,contentBase64){
    const url=blobUrlFromBase64(mimeType,contentBase64);
    const a=document.createElement('a'); a.href=url; a.download=filename||'download'; document.body.appendChild(a); a.click(); a.remove();
    setTimeout(()=>URL.revokeObjectURL(url),1000);
  }
  function safePdfTitle(value, fallback='Beleg'){
    return String(value||fallback||'Beleg').trim().replace(/[\\/:*?"<>|]+/g,'-').replace(/\s+/g,' ') || fallback;
  }
  function openBase64Viewer(title, filename, mimeType, contentBase64){
    if(!String(mimeType||'').toLowerCase().includes('pdf')) return downloadBase64(filename,mimeType,contentBase64);
    const url=blobUrlFromBase64(mimeType,contentBase64);
    openModal(title||filename||'PDF ansehen', `<div class="pdf-inline-viewer"><iframe title="${escapeHtml(filename||'PDF')}" src="${url}"></iframe></div><div class="modal-actions"><button type="button" class="button" id="closePdfViewer">Schließen</button></div>`, {maximized:true});
    $('closePdfViewer')?.addEventListener('click',closeModal);
    setTimeout(()=>URL.revokeObjectURL(url),120000);
  }
  async function openDocumentOutputInline(documentId, outputType='PDF'){
    const data=await api(`/api/v1/documents/${documentId}/outputs/${encodeURIComponent(outputType)}`);
    const o=data.output||{};
    openBase64Viewer(o.filename||'Beleg.pdf',o.filename,o.mime_type,o.content_base64);
  }
  async function getAttachments(entityType,entityId){
    if(!entityId)return [];
    const data=await api(`/api/v1/attachments?entity_type=${encodeURIComponent(entityType)}&entity_id=${encodeURIComponent(entityId)}`);
    return data.attachments||[];
  }
  function attachmentPanelHtml(entityType,entityId,attachments=[],canManage=false,prefix='entity'){
    if(!entityId) return `<section class="editor-section attachment-section"><h3>Anhänge</h3><p class="muted">Anhänge können nach dem ersten Speichern hinzugefügt werden.</p></section>`;
    return `<section class="editor-section attachment-section" data-attachment-panel="${escapeHtml(prefix)}"><div class="section-title-row"><div><h3>Anhänge</h3><p class="muted">Dateien bis 20 MB werden direkt am Datensatz gespeichert.</p></div>${canManage?`<button type="button" class="button" data-attachment-upload="${escapeHtml(prefix)}">Anhang hinzufügen</button><input class="hidden" type="file" data-attachment-file="${escapeHtml(prefix)}">`:''}</div><div class="attachment-list">${attachments.length?attachments.map(a=>`<div class="attachment-row"><div><b>${escapeHtml(a.filename)}</b><span>${escapeHtml(sizeLabel(a.size))}${a.username?` · ${escapeHtml(a.username)}`:''}</span></div><div class="attachment-actions"><button type="button" class="button subtle" data-attachment-download="${a.id}">Öffnen</button>${canManage?`<button type="button" class="button danger" data-attachment-delete="${a.id}">Löschen</button>`:''}</div></div>`).join(''):'<div class="empty small-empty">Keine Anhänge vorhanden.</div>'}</div></section>`;
  }
  function wireAttachmentPanel(entityType,entityId,canManage=false,prefix='entity',refresh=null){
    if(!entityId)return;
    const rerender=typeof refresh==='function'?refresh:()=>{};
    document.querySelector(`[data-attachment-upload="${prefix}"]`)?.addEventListener('click',()=>document.querySelector(`[data-attachment-file="${prefix}"]`)?.click());
    document.querySelector(`[data-attachment-file="${prefix}"]`)?.addEventListener('change',async ev=>{
      const file=ev.target.files?.[0]; if(!file)return;
      if(file.size>20_000_000){ev.target.value='';return toast('Anhänge dürfen höchstens 20 MB groß sein.',true);}
      try{
        await api('/api/v1/attachments',{method:'POST',body:JSON.stringify({entity_type:entityType,entity_id:entityId,filename:file.name,mime_type:file.type||'application/octet-stream',content_base64:await fileToBase64(file)})});
        toast('Anhang hinzugefügt.'); await rerender();
      }catch(err){toast(err.message,true);} finally{ev.target.value='';}
    });
    document.querySelectorAll(`[data-attachment-panel="${prefix}"] [data-attachment-download]`).forEach(btn=>btn.addEventListener('click',async()=>{
      try{const data=await api(`/api/v1/attachments/${btn.dataset.attachmentDownload}`);const a=data.attachment||{};downloadBase64(a.filename,a.mime_type,a.content_base64);}catch(err){toast(err.message,true);}
    }));
    if(canManage)document.querySelectorAll(`[data-attachment-panel="${prefix}"] [data-attachment-delete]`).forEach(btn=>btn.addEventListener('click',async()=>{
      if(!confirm('Diesen Anhang wirklich löschen?'))return;
      try{await api(`/api/v1/attachments/${btn.dataset.attachmentDelete}`,{method:'DELETE'});toast('Anhang gelöscht.');await rerender();}catch(err){toast(err.message,true);}
    }));
  }
  function documentOutputsHtml(doc,canManage){
    if(!doc?.id||doc.status!=='Abgeschlossen')return '';
    const outputs=doc.outputs||[];
    return `<section class="editor-section document-output-section no-print"><div class="section-title-row"><div><h3>Originalausgaben</h3><p class="muted">Gespeicherte PDF-/XRechnung-Dateien sind unveränderlich.</p></div>${canManage&&!doc.archived?`<button type="button" class="button" id="addDocumentOutput">Originalausgabe hinzufügen</button><input type="file" class="hidden" id="documentOutputFile" accept="application/pdf,.pdf,application/xml,text/xml,.xml">`:''}</div><div class="attachment-list">${outputs.length?outputs.map(o=>`<div class="attachment-row"><div><b>${escapeHtml(o.output_type)}</b><span>${escapeHtml(o.filename)} · ${escapeHtml(sizeLabel(o.size))}</span></div><button type="button" class="button subtle" data-output-download="${escapeHtml(o.output_type)}">Öffnen</button></div>`).join(''):'<div class="empty small-empty">Keine Originalausgabe gespeichert.</div>'}</div></section>`;
  }
  function wireDocumentOutputs(doc,canManage){
    if(!doc?.id||doc.status!=='Abgeschlossen')return;
    document.querySelectorAll('[data-output-download]').forEach(btn=>btn.addEventListener('click',async()=>{
      try{const data=await api(`/api/v1/documents/${doc.id}/outputs/${encodeURIComponent(btn.dataset.outputDownload)}`);const o=data.output||{};openBase64Viewer(o.filename||'Originalausgabe',o.filename,o.mime_type,o.content_base64);}catch(err){toast(err.message,true);}
    }));
    if(!canManage||doc.archived)return;
    $('addDocumentOutput')?.addEventListener('click',()=>$('documentOutputFile')?.click());
    $('documentOutputFile')?.addEventListener('change',async ev=>{
      const file=ev.target.files?.[0]; if(!file)return;
      const lower=file.name.toLowerCase(); const outputType=lower.endsWith('.pdf')?'PDF':lower.endsWith('.xml')?'XRechnung':'';
      if(!outputType){ev.target.value='';return toast('Als Originalausgabe sind PDF oder XRechnung-XML zulässig.',true);}
      const mime=outputType==='PDF'?'application/pdf':'application/xml';
      try{await api(`/api/v1/documents/${doc.id}/outputs`,{method:'POST',body:JSON.stringify({output_type:outputType,filename:file.name,mime_type:mime,content_base64:await fileToBase64(file)})});toast('Originalausgabe gespeichert.');closeModal();await openDocumentEditor(doc.doc_type||doc.type,doc.id);}catch(err){toast(err.message,true);} finally{ev.target.value='';}
    });
  }

  function toast(message, error = false) {
    const box = $('toast');
    box.textContent = message;
    box.style.color = error ? 'var(--danger)' : 'var(--text)';
    box.classList.remove('hidden');
    clearTimeout(box._timer);
    box._timer = setTimeout(() => box.classList.add('hidden'), 4200);
  }

  function setRibbonButtonLoading(btn, loading) {
    if (!btn) return;
    const icon = btn.querySelector('.ribbon-command-icon');
    if (!icon) return;
    if (loading) {
      if (btn.dataset.loading === '1') return;
      btn.dataset.loading = '1';
      icon.dataset.originalHtml = icon.innerHTML;
      icon.classList.add('is-loading');
      icon.innerHTML = '<span class="ribbon-icon-spinner" aria-hidden="true"></span>';
      btn.classList.add('is-loading');
      btn.setAttribute('aria-busy', 'true');
      btn.setAttribute('aria-disabled', 'true');
    } else {
      btn.dataset.loading = '0';
      icon.classList.remove('is-loading');
      if (Object.prototype.hasOwnProperty.call(icon.dataset, 'originalHtml')) {
        icon.innerHTML = icon.dataset.originalHtml;
        delete icon.dataset.originalHtml;
      }
      btn.classList.remove('is-loading');
      btn.removeAttribute('aria-busy');
      btn.removeAttribute('aria-disabled');
    }
  }

  function buttonLoadingPromise(btn, result) {
    if (!result || typeof result.then !== 'function') return result;
    setRibbonButtonLoading(btn, true);
    return result.finally(() => setRibbonButtonLoading(btn, false));
  }

  function getOpenRibbonButtonIdForTable(key) {
    const map = {
      companies: 'openCompany',
      products: 'openProduct',
      orders: 'openOrder',
      deliveries: 'openDeliveryNote',
      invoices: 'openInvoice',
      invoiceDeliveryCandidates: 'invoiceFromDelivery',
      contractsCockpit: 'openOrder',
      creditInvoiceCandidates: 'creditFromInvoicePicker',
      credits: 'openCredit',
      reminders: 'openReminderInvoice',
      archive: 'openArchived',
      users: 'openUser',
      roles: 'openRole',
      units: 'openUnit',
      taxes: 'openTax',
      presets: 'openPreset',
      paymentTerms: 'openPaymentTerm',
      numberSequences: 'openNumberSequence',
      reminderPresets: 'openReminderPreset'
    };
    return map[key] || '';
  }

  function runWithRibbonButtonLoading(buttonId, fn) {
    const btn = buttonId ? $(buttonId) : null;
    try {
      const result = fn?.();
      return buttonLoadingPromise(btn, result);
    } catch (err) {
      setRibbonButtonLoading(btn, false);
      throw err;
    }
  }

  function ribbonIconHtml(icon) {
    const value = String(icon || 'bi-dash');
    const svgAttrs = 'viewBox="0 0 16 16" width="1em" height="1em" fill="currentColor" aria-hidden="true" focusable="false"';
    const icons = {
      'file-earmark-pdf': `<svg viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M6 2h8l5 5v15H5V2zm8 1v5h5M5 13h14" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"/><text x="12" y="19" text-anchor="middle" font-family="Segoe UI,sans-serif" font-weight="700" font-size="6" fill="currentColor">PDF</text></svg>`,
      'plus': `<svg viewBox="0 0 16 16" width="1em" height="1em" fill="currentColor" aria-hidden="true" focusable="false"><path d="M8 4a.5.5 0 0 1 .5.5v3h3a.5.5 0 0 1 0 1h-3v3a.5.5 0 0 1-1 0v-3h-3a.5.5 0 0 1 0-1h3v-3A.5.5 0 0 1 8 4"/></svg>`,
      'dash': `<svg viewBox="0 0 16 16" width="1em" height="1em" fill="currentColor" aria-hidden="true" focusable="false"><path d="M4 8a.5.5 0 0 1 .5-.5h7a.5.5 0 0 1 0 1h-7A.5.5 0 0 1 4 8"/></svg>`,
      'arrow-up-right': `<svg viewBox="0 0 16 16" width="1em" height="1em" fill="currentColor" aria-hidden="true" focusable="false"><path fill-rule="evenodd" d="M14 2.5a.5.5 0 0 0-.5-.5h-6a.5.5 0 0 0 0 1h4.793L2.146 13.146a.5.5 0 0 0 .708.708L13 3.707V8.5a.5.5 0 0 0 1 0z"/></svg>`,
      'arrow-down-right': `<svg viewBox="0 0 16 16" width="1em" height="1em" fill="currentColor" aria-hidden="true" focusable="false"><path fill-rule="evenodd" d="M14 13.5a.5.5 0 0 1-.5.5h-6a.5.5 0 0 1 0-1h4.793L2.146 2.854a.5.5 0 1 1 .708-.708L13 12.293V7.5a.5.5 0 0 1 1 0z"/></svg>`,
      'x-lg': `<svg viewBox="0 0 16 16" width="1em" height="1em" fill="currentColor" aria-hidden="true" focusable="false"><path d="M2.146 2.854a.5.5 0 1 1 .708-.708L8 7.293l5.146-5.147a.5.5 0 0 1 .708.708L8.707 8l5.147 5.146a.5.5 0 0 1-.708.708L8 8.707l-5.146 5.147a.5.5 0 0 1-.708-.708L7.293 8z"/></svg>`,
      'list-ul': `<svg viewBox="0 0 16 16" width="1em" height="1em" fill="currentColor" aria-hidden="true" focusable="false"><path fill-rule="evenodd" d="M5 11.5a.5.5 0 0 1 .5-.5h9a.5.5 0 0 1 0 1h-9a.5.5 0 0 1-.5-.5m0-4a.5.5 0 0 1 .5-.5h9a.5.5 0 0 1 0 1h-9a.5.5 0 0 1-.5-.5m0-4a.5.5 0 0 1 .5-.5h9a.5.5 0 0 1 0 1h-9a.5.5 0 0 1-.5-.5m-3 1a1 1 0 1 0 0-2 1 1 0 0 0 0 2m0 4a1 1 0 1 0 0-2 1 1 0 0 0 0 2m0 4a1 1 0 1 0 0-2 1 1 0 0 0 0 2"/></svg>`,
      'diagram-3': `<svg viewBox="0 0 16 16" width="1em" height="1em" fill="none" stroke="currentColor" stroke-width="1.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><rect x="6.25" y="1" width="3.5" height="3.5" rx=".5"/><path d="M8 4.5V8M2.75 8h10.5M2.75 8v2M8 8v2M13.25 8v2"/><rect x=".5" y="10" width="4.5" height="4.5" rx=".5"/><rect x="5.75" y="10" width="4.5" height="4.5" rx=".5"/><rect x="11" y="10" width="4.5" height="4.5" rx=".5"/></svg>`,
      'arrow-left-right': `<svg viewBox="0 0 16 16" width="1em" height="1em" fill="currentColor" aria-hidden="true" focusable="false"><path fill-rule="evenodd" d="M1 11.5a.5.5 0 0 0 .5.5h11.793l-3.147 3.146a.5.5 0 0 0 .708.708l4-4a.5.5 0 0 0 0-.708l-4-4a.5.5 0 0 0-.708.708L13.293 11H1.5a.5.5 0 0 0-.5.5m14-7a.5.5 0 0 1-.5.5H2.707l3.147 3.146a.5.5 0 1 1-.708.708l-4-4a.5.5 0 0 1 0-.708l4-4a.5.5 0 1 1 .708.708L2.707 4H14.5a.5.5 0 0 1 .5.5"/></svg>`,
      'archive': `<svg viewBox="0 0 16 16" width="1em" height="1em" fill="currentColor" aria-hidden="true" focusable="false"><path d="M0 2a1 1 0 0 1 1-1h14a1 1 0 0 1 1 1v2a1 1 0 0 1-1 1v7.5a2.5 2.5 0 0 1-2.5 2.5h-9A2.5 2.5 0 0 1 1 12.5V5a1 1 0 0 1-1-1zm2 3v7.5A1.5 1.5 0 0 0 3.5 14h9a1.5 1.5 0 0 0 1.5-1.5V5zm13-3H1v2h14zM5 7.5a.5.5 0 0 1 .5-.5h5a.5.5 0 0 1 0 1h-5a.5.5 0 0 1-.5-.5"/></svg>`,
      'truck': `<svg viewBox="0 0 16 16" width="1em" height="1em" fill="currentColor" aria-hidden="true" focusable="false"><path d="M0 3.5A1.5 1.5 0 0 1 1.5 2h9A1.5 1.5 0 0 1 12 3.5V5h1.02a1.5 1.5 0 0 1 1.17.563l1.481 1.85a1.5 1.5 0 0 1 .329.938V10.5a1.5 1.5 0 0 1-1.5 1.5H14a2 2 0 1 1-4 0H5a2 2 0 1 1-3.998-.085A1.5 1.5 0 0 1 0 10.5zm1.294 7.456A2 2 0 0 1 4.732 11h5.536a2 2 0 0 1 .732-.732V3.5a.5.5 0 0 0-.5-.5h-9a.5.5 0 0 0-.5.5v7a.5.5 0 0 0 .294.456M12 10a2 2 0 0 1 1.732 1h.768a.5.5 0 0 0 .5-.5V8.35a.5.5 0 0 0-.11-.312l-1.48-1.85A.5.5 0 0 0 13.02 6H12zm-9 1a1 1 0 1 0 0 2 1 1 0 0 0 0-2m9 0a1 1 0 1 0 0 2 1 1 0 0 0 0-2"/></svg>`,
      'lightning-charge': `<svg viewBox="0 0 16 16" width="1em" height="1em" fill="currentColor" aria-hidden="true" focusable="false"><path d="M11.251.068a.5.5 0 0 1 .227.58L9.677 6.5H13a.5.5 0 0 1 .364.843l-8 8.5a.5.5 0 0 1-.842-.49L6.323 9.5H3a.5.5 0 0 1-.364-.843l8-8.5a.5.5 0 0 1 .615-.09zM4.157 8.5H7a.5.5 0 0 1 .478.647L6.11 13.59l5.732-6.09H9a.5.5 0 0 1-.478-.647L9.89 2.41z"/></svg>`,
      'file-earmark-text': `<svg viewBox="0 0 16 16" width="1em" height="1em" fill="currentColor" aria-hidden="true" focusable="false"><path d="M5.5 7a.5.5 0 0 0 0 1h5a.5.5 0 0 0 0-1zM5 9.5a.5.5 0 0 1 .5-.5h5a.5.5 0 0 1 0 1h-5a.5.5 0 0 1-.5-.5m0 2a.5.5 0 0 1 .5-.5h2a.5.5 0 0 1 0 1h-2a.5.5 0 0 1-.5-.5"/>
  <path d="M9.5 0H4a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h8a2 2 0 0 0 2-2V4.5zm0 1v2A1.5 1.5 0 0 0 11 4.5h2V14a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V2a1 1 0 0 1 1-1z"/></svg>`,
      'filetype-xml': `<svg viewBox="0 0 16 16" width="1em" height="1em" fill="currentColor" aria-hidden="true" focusable="false"><path d="M9.5 0H4a2 2 0 0 0-2 2v5.5h1V2a1 1 0 0 1 1-1h5.5v2A1.5 1.5 0 0 0 11 4.5h2V7h1V4.5zM10.5 1.207 12.793 3.5H11a.5.5 0 0 1-.5-.5zM3 13.5V15h1v-1.5l1.25-2H4.1l-.6 1.06-.6-1.06H1.75zm3-2V15h1v-2.08l.72 1.42h.56L9 12.92V15h1v-3.5H8.9L8 13.23l-.9-1.73zm5 0V15h3v-.9h-2v-2.6z"/></svg>`,
      'files': `<svg viewBox="0 0 16 16" width="1em" height="1em" fill="currentColor" aria-hidden="true" focusable="false"><path d="M13 0H6a2 2 0 0 0-2 2 2 2 0 0 0-2 2v10a2 2 0 0 0 2 2h7a2 2 0 0 0 2-2 2 2 0 0 0 2-2V2a2 2 0 0 0-2-2m0 13V4a2 2 0 0 0-2-2H5a1 1 0 0 1 1-1h7a1 1 0 0 1 1 1v10a1 1 0 0 1-1 1M3 4a1 1 0 0 1 1-1h7a1 1 0 0 1 1 1v10a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1z"/></svg>`,
      'pencil': `<svg viewBox="0 0 16 16" width="1em" height="1em" fill="currentColor" aria-hidden="true" focusable="false"><path d="M12.146.146a.5.5 0 0 1 .708 0l3 3a.5.5 0 0 1 0 .708l-10 10a.5.5 0 0 1-.168.11l-5 2a.5.5 0 0 1-.65-.65l2-5a.5.5 0 0 1 .11-.168zM11.207 2.5 13.5 4.793 14.793 3.5 12.5 1.207zm1.586 3L10.5 3.207 4 9.707V10h.5a.5.5 0 0 1 .5.5v.5h.5a.5.5 0 0 1 .5.5v.5h.293zm-9.761 5.175-.106.106-1.528 3.821 3.821-1.528.106-.106A.5.5 0 0 1 5 12.5V12h-.5a.5.5 0 0 1-.5-.5V11h-.5a.5.5 0 0 1-.468-.325"/></svg>`,
      'currency-euro': `<svg viewBox="0 0 16 16" width="1em" height="1em" fill="currentColor" aria-hidden="true" focusable="false"><path d="M4 9.42h1.063C5.4 12.323 7.317 14 10.34 14c.622 0 1.167-.068 1.659-.185v-1.3c-.484.119-1.045.17-1.659.17-2.1 0-3.455-1.198-3.775-3.264h4.017v-.928H6.497v-.936q-.002-.165.008-.329h4.078v-.927H6.618c.388-1.898 1.719-2.985 3.723-2.985.614 0 1.175.05 1.659.177V2.194A6.6 6.6 0 0 0 10.341 2c-2.928 0-4.82 1.569-5.244 4.3H4v.928h1.01v1.265H4v.928z"/></svg>`,
      'cash-coin': `<svg viewBox="0 0 16 16" width="1em" height="1em" fill="currentColor" aria-hidden="true" focusable="false"><path fill-rule="evenodd" d="M11 15a4 4 0 1 0 0-8 4 4 0 0 0 0 8m5-4a5 5 0 1 1-10 0 5 5 0 0 1 10 0"/>
  <path d="M9.438 11.944c.047.596.518 1.06 1.363 1.116v.44h.375v-.443c.875-.061 1.386-.529 1.386-1.207 0-.618-.39-.936-1.09-1.1l-.296-.07v-1.2c.376.043.614.248.671.532h.658c-.047-.575-.54-1.024-1.329-1.073V8.5h-.375v.45c-.747.073-1.255.522-1.255 1.158 0 .562.378.92 1.007 1.066l.248.061v1.272c-.384-.058-.639-.27-.696-.563h-.668zm1.36-1.354c-.369-.085-.569-.26-.569-.522 0-.294.216-.514.572-.578v1.1zm.432.746c.449.104.655.272.655.569 0 .339-.257.571-.709.614v-1.195z"/>
  <path d="M1 0a1 1 0 0 0-1 1v8a1 1 0 0 0 1 1h4.083q.088-.517.258-1H3a2 2 0 0 0-2-2V3a2 2 0 0 0 2-2h10a2 2 0 0 0 2 2v3.528c.38.34.717.728 1 1.154V1a1 1 0 0 0-1-1z"/>
  <path d="M9.998 5.083 10 5a2 2 0 1 0-3.132 1.65 6 6 0 0 1 3.13-1.567"/></svg>`,
      'arrow-return-left': `<svg viewBox="0 0 16 16" width="1em" height="1em" fill="currentColor" aria-hidden="true" focusable="false"><path fill-rule="evenodd" d="M14.5 1.5a.5.5 0 0 1 .5.5v4.8a2.5 2.5 0 0 1-2.5 2.5H2.707l3.347 3.346a.5.5 0 0 1-.708.708l-4.2-4.2a.5.5 0 0 1 0-.708l4-4a.5.5 0 1 1 .708.708L2.707 8.3H12.5A1.5 1.5 0 0 0 14 6.8V2a.5.5 0 0 1 .5-.5"/></svg>`,
      'arrow-counterclockwise': `<svg viewBox="0 0 16 16" width="1em" height="1em" fill="currentColor" aria-hidden="true" focusable="false"><path fill-rule="evenodd" d="M8 3a5 5 0 1 1-4.546 2.914.5.5 0 0 0-.908-.417A6 6 0 1 0 8 2z"/>
  <path d="M8 4.466V.534a.25.25 0 0 0-.41-.192L5.23 2.308a.25.25 0 0 0 0 .384l2.36 1.966A.25.25 0 0 0 8 4.466"/></svg>`,
      'arrow-left': `<svg viewBox="0 0 16 16" width="1em" height="1em" fill="currentColor" aria-hidden="true" focusable="false"><path fill-rule="evenodd" d="M15 8a.5.5 0 0 0-.5-.5H2.707l3.147-3.146a.5.5 0 1 0-.708-.708l-4 4a.5.5 0 0 0 0 .708l4 4a.5.5 0 0 0 .708-.708L2.707 8.5H14.5A.5.5 0 0 0 15 8"/></svg>`,
      'file-earmark-minus': `<svg viewBox="0 0 16 16" width="1em" height="1em" fill="currentColor" aria-hidden="true" focusable="false"><path d="M5.5 9a.5.5 0 0 1 .5-.5h4a.5.5 0 0 1 0 1H6a.5.5 0 0 1-.5-.5"/>
  <path d="M14 4.5V14a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V2a2 2 0 0 1 2-2h5.5zm-3 0A1.5 1.5 0 0 1 9.5 3V1H4a1 1 0 0 0-1 1v12a1 1 0 0 0 1 1h8a1 1 0 0 0 1-1V4.5z"/></svg>`,
      'exclamation-circle': `<svg viewBox="0 0 16 16" width="1em" height="1em" fill="currentColor" aria-hidden="true" focusable="false"><path d="M8 15A7 7 0 1 1 8 1a7 7 0 0 1 0 14m0 1A8 8 0 1 0 8 0a8 8 0 0 0 0 16"/>
  <path d="M7.002 11a1 1 0 1 1 2 0 1 1 0 0 1-2 0M7.1 4.995a.905.905 0 1 1 1.8 0l-.35 3.507a.552.552 0 0 1-1.1 0z"/></svg>`,
      'download': `<svg viewBox="0 0 16 16" width="1em" height="1em" fill="currentColor" aria-hidden="true" focusable="false"><path d="M.5 9.9a.5.5 0 0 1 .5.5v2.5a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1v-2.5a.5.5 0 0 1 1 0v2.5a2 2 0 0 1-2 2H2a2 2 0 0 1-2-2v-2.5a.5.5 0 0 1 .5-.5"/>
  <path d="M7.646 11.854a.5.5 0 0 0 .708 0l3-3a.5.5 0 0 0-.708-.708L8.5 10.293V1.5a.5.5 0 0 0-1 0v8.793L5.354 8.146a.5.5 0 1 0-.708.708z"/></svg>`,
      'check-lg': `<svg viewBox="0 0 16 16" width="1em" height="1em" fill="currentColor" aria-hidden="true" focusable="false"><path d="M12.736 3.97a.733.733 0 0 1 1.047 0c.286.289.29.756.01 1.05L7.88 12.01a.733.733 0 0 1-1.065.02L3.217 8.384a.757.757 0 0 1 0-1.06.733.733 0 0 1 1.047 0l3.052 3.093 5.4-6.425z"/></svg>`,
      'palette': `<svg viewBox="0 0 16 16" width="1em" height="1em" fill="currentColor" aria-hidden="true" focusable="false"><path d="M8 5a1.5 1.5 0 1 0 0-3 1.5 1.5 0 0 0 0 3m4 3a1.5 1.5 0 1 0 0-3 1.5 1.5 0 0 0 0 3M5.5 7a1.5 1.5 0 1 1-3 0 1.5 1.5 0 0 1 3 0m.5 6a1.5 1.5 0 1 0 0-3 1.5 1.5 0 0 0 0 3"/>
  <path d="M16 8c0 3.15-1.866 2.585-3.567 2.07C11.42 9.763 10.465 9.473 10 10c-.603.683-.475 1.819-.351 2.92C9.826 14.495 9.996 16 8 16a8 8 0 1 1 8-8m-8 7c.611 0 .654-.171.655-.176.078-.146.124-.464.07-1.119-.014-.168-.037-.37-.061-.591-.052-.464-.112-1.005-.118-1.462-.01-.707.083-1.61.704-2.314.369-.417.845-.578 1.272-.618.404-.038.812.026 1.16.104.343.077.702.186 1.025.284l.028.008c.346.105.658.199.953.266.653.148.904.083.991.024C14.717 9.38 15 9.161 15 8a7 7 0 1 0-7 7"/></svg>`,
      'database': `<svg viewBox="0 0 16 16" width="1em" height="1em" fill="currentColor" aria-hidden="true" focusable="false"><path d="M4.318 2.687C5.234 2.271 6.536 2 8 2s2.766.27 3.682.687C12.644 3.125 13 3.627 13 4c0 .374-.356.875-1.318 1.313C10.766 5.729 9.464 6 8 6s-2.766-.27-3.682-.687C3.356 4.875 3 4.373 3 4c0-.374.356-.875 1.318-1.313M13 5.698V7c0 .374-.356.875-1.318 1.313C10.766 8.729 9.464 9 8 9s-2.766-.27-3.682-.687C3.356 7.875 3 7.373 3 7V5.698c.271.202.58.378.904.525C4.978 6.711 6.427 7 8 7s3.022-.289 4.096-.777A5 5 0 0 0 13 5.698M14 4c0-1.007-.875-1.755-1.904-2.223C11.022 1.289 9.573 1 8 1s-3.022.289-4.096.777C2.875 2.245 2 2.993 2 4v9c0 1.007.875 1.755 1.904 2.223C4.978 15.71 6.427 16 8 16s3.022-.289 4.096-.777C13.125 14.755 14 14.007 14 13zm-1 4.698V10c0 .374-.356.875-1.318 1.313C10.766 11.729 9.464 12 8 12s-2.766-.27-3.682-.687C3.356 10.875 3 10.373 3 10V8.698c.271.202.58.378.904.525C4.978 9.71 6.427 10 8 10s3.022-.289 4.096-.777A5 5 0 0 0 13 8.698m0 3V13c0 .374-.356.875-1.318 1.313C10.766 14.729 9.464 15 8 15s-2.766-.27-3.682-.687C3.356 13.875 3 13.373 3 13v-1.302c.271.202.58.378.904.525C4.978 12.71 6.427 13 8 13s3.022-.289 4.096-.777c.324-.147.633-.323.904-.525"/></svg>`,
      'calendar-range': `<svg viewBox="0 0 16 16" width="1em" height="1em" fill="currentColor" aria-hidden="true" focusable="false"><path d="M9 7a1 1 0 0 1 1-1h5v2h-5a1 1 0 0 1-1-1M1 9h4a1 1 0 0 1 0 2H1z"/>
  <path d="M3.5 0a.5.5 0 0 1 .5.5V1h8V.5a.5.5 0 0 1 1 0V1h1a2 2 0 0 1 2 2v11a2 2 0 0 1-2 2H2a2 2 0 0 1-2-2V3a2 2 0 0 1 2-2h1V.5a.5.5 0 0 1 .5-.5M1 4v10a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1V4z"/></svg>`,
      'printer': `<svg viewBox="0 0 16 16" width="1em" height="1em" fill="currentColor" aria-hidden="true" focusable="false"><path d="M2.5 8a.5.5 0 1 0 0-1 .5.5 0 0 0 0 1"/>
  <path d="M5 1a2 2 0 0 0-2 2v2H2a2 2 0 0 0-2 2v3a2 2 0 0 0 2 2h1v1a2 2 0 0 0 2 2h6a2 2 0 0 0 2-2v-1h1a2 2 0 0 0 2-2V7a2 2 0 0 0-2-2h-1V3a2 2 0 0 0-2-2zM4 3a1 1 0 0 1 1-1h6a1 1 0 0 1 1 1v2H4zm1 5a2 2 0 0 0-2 2v1H2a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h12a1 1 0 0 1 1 1v3a1 1 0 0 1-1 1h-1v-1a2 2 0 0 0-2-2zm7 2v3a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1v-3a1 1 0 0 1 1-1h6a1 1 0 0 1 1 1"/></svg>`,
      'eye': `<svg viewBox="0 0 16 16" width="1em" height="1em" fill="currentColor" aria-hidden="true" focusable="false"><path d="M16 8s-3-5.5-8-5.5S0 8 0 8s3 5.5 8 5.5S16 8 16 8M1.173 8a13 13 0 0 1 1.66-2.043C4.12 4.668 5.88 3.5 8 3.5s3.879 1.168 5.168 2.457A13 13 0 0 1 14.828 8q-.086.13-.195.288c-.335.48-.83 1.12-1.465 1.755C11.879 11.332 10.119 12.5 8 12.5s-3.879-1.168-5.168-2.457A13 13 0 0 1 1.172 8z"/>
  <path d="M8 5.5a2.5 2.5 0 1 0 0 5 2.5 2.5 0 0 0 0-5M4.5 8a3.5 3.5 0 1 1 7 0 3.5 3.5 0 0 1-7 0"/></svg>`,
      'upload': `<svg viewBox="0 0 16 16" width="1em" height="1em" fill="currentColor" aria-hidden="true" focusable="false"><path d="M.5 9.9a.5.5 0 0 1 .5.5v2.5a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1v-2.5a.5.5 0 0 1 1 0v2.5a2 2 0 0 1-2 2H2a2 2 0 0 1-2-2v-2.5a.5.5 0 0 1 .5-.5"/>
  <path d="M7.646 1.146a.5.5 0 0 1 .708 0l3 3a.5.5 0 0 1-.708.708L8.5 2.707V11.5a.5.5 0 0 1-1 0V2.707L5.354 4.854a.5.5 0 1 1-.708-.708z"/></svg>`,
      'clipboard2-check': `<svg viewBox="0 0 16 16" width="1em" height="1em" fill="currentColor" aria-hidden="true" focusable="false"><path d="M9.5 0a.5.5 0 0 1 .5.5.5.5 0 0 0 .5.5.5.5 0 0 1 .5.5V2a.5.5 0 0 1-.5.5h-5A.5.5 0 0 1 5 2v-.5a.5.5 0 0 1 .5-.5.5.5 0 0 0 .5-.5.5.5 0 0 1 .5-.5z"/>
  <path d="M3 2.5a.5.5 0 0 1 .5-.5H4a.5.5 0 0 0 0-1h-.5A1.5 1.5 0 0 0 2 2.5v12A1.5 1.5 0 0 0 3.5 16h9a1.5 1.5 0 0 0 1.5-1.5v-12A1.5 1.5 0 0 0 12.5 1H12a.5.5 0 0 0 0 1h.5a.5.5 0 0 1 .5.5v12a.5.5 0 0 1-.5.5h-9a.5.5 0 0 1-.5-.5z"/>
  <path d="M10.854 7.854a.5.5 0 0 0-.708-.708L7.5 9.793 6.354 8.646a.5.5 0 1 0-.708.708l1.5 1.5a.5.5 0 0 0 .708 0z"/></svg>`
    };
    if (value.startsWith('bi-')) return icons[value.slice(3)] || escapeHtml(value);
    if (value.startsWith('svg:')) return icons[value.slice(4)] || escapeHtml(value);
    return escapeHtml(value);
  }

  function setRibbonActions(actions = [], title = 'Aktionen') {
    if (!ribbonCommands) return;
    const visibleActions = actions.filter(Boolean);
    const group = ribbonCommands.closest('.ribbon-group');
    if (group) group.classList.toggle('hidden', visibleActions.length === 0);
    if (ribbonActionsTitle) ribbonActionsTitle.textContent = title;
    ribbonCommands.innerHTML = visibleActions.map(action => `
        <button id="${escapeHtml(action.id)}" class="button ribbon-command universal-ribbon-command ribbon-action-button ${action.primary ? 'primary' : ''} ${action.wide ? 'wide' : ''} ${action.active ? 'active' : ''}" type="button" ${action.disabled ? 'disabled' : ''}>
          <span class="ribbon-command-icon">${ribbonIconHtml(action.icon || 'bi-dash')}</span>
          <span>${escapeHtml(action.label || '')}</span>
        </button>`).join('');
    window.UniversalRibbon?.groupCommands(ribbonCommands,[...ribbonCommands.children],button=>{
      const action=visibleActions.find(item=>item.id===button.id);
      if(action.group)return action.group;
      const label=action.label||'';
      if(/PDF|Export|Druck|Ausgabe/i.test(label))return 'Ausgabe';
      if(/Zahlung|Rückzahlung/i.test(label))return 'Zahlungen';
      if(/Löschen|Entfernen|Archivieren|Stornieren/i.test(label))return 'Verwalten';
      if(/Öffnen|Ansicht|Vorschau/i.test(label))return 'Ansicht';
      if(/Erstellen|Neu|Hinzufügen|Anlegen/i.test(label))return 'Erstellen';
      return 'Bearbeiten';
    });
    visibleActions.forEach(action => {
      const btn = $(action.id);
      if (btn && !action.disabled && typeof action.onClick === 'function') {
        btn.addEventListener('click', () => {
          if (btn.dataset.loading === '1') return;
          try {
            const result = action.onClick();
            if (result && typeof result.then === 'function') {
              buttonLoadingPromise(btn, result).catch(err => toast(err.message || String(err), true));
            }
          } catch (err) {
            toast(err.message || String(err), true);
          }
        });
      }
    });
  }

  const rowIdentity = row => row?.entry_id ?? row?.id ?? row?.level ?? row?.number ?? row?.name ?? row?.code ?? row?.doc_type;
  const tableClickTimers = new Map();

  function selectedRow(key, rows) {
    const id = state.selected[key];
    return rows.find(r => String(rowIdentity(r)) === String(id));
  }

  function selectedRows(key, rows) {
    const ids = multiSelectionIds(key);
    if (!ids.length) return [];
    return (rows || []).filter(r => ids.includes(String(rowIdentity(r))));
  }

  function multiSelectionIds(key) {
    const ids = state.selectedMany?.[key];
    return Array.isArray(ids) ? ids.map(String) : [];
  }

  function applyMultiSelection(key, table, id, event) {
    const many = new Set(multiSelectionIds(key));
    if (event.shiftKey && state.selectedAnchor?.[key] != null) {
      const ids = [...table.querySelectorAll('tbody tr[data-id]')].map(r => r.dataset.id);
      const from = ids.indexOf(String(state.selectedAnchor[key]));
      const to = ids.indexOf(String(id));
      if (from >= 0 && to >= 0) {
        const [start, end] = from <= to ? [from, to] : [to, from];
        for (let i = start; i <= end; i += 1) many.add(String(ids[i]));
      } else {
        many.add(String(id));
      }
    } else if (event.ctrlKey || event.metaKey) {
      if (many.has(String(id))) many.delete(String(id));
      else many.add(String(id));
    } else {
      many.clear();
      many.add(String(id));
    }
    const ids = [...many];
    state.selectedMany[key] = ids;
    state.selectedAnchor[key] = String(id);
    state.selected[key] = ids.length ? (many.has(String(id)) ? String(id) : ids[ids.length - 1]) : null;
  }

  function setSessionUI() {
    const loggedIn = Boolean(state.token && state.user);
    document.body.classList.toggle('is-signin', !loggedIn);
    $('loginView').classList.toggle('hidden', loggedIn);
    $('workspace').classList.toggle('hidden', !loggedIn);
    $('nav').classList.toggle('hidden', !loggedIn);
    $('logoutBtn').classList.toggle('hidden', !loggedIn);
    $('sessionInfo').innerHTML = loggedIn
      ? `<b>${escapeHtml(state.user.display_name || state.user.username)}</b><span>${escapeHtml(state.database?.name || '')}${state.user.role ? ` · ${escapeHtml(state.user.role)}` : ''}</span>`
      : 'Nicht angemeldet';
    if (loggedIn) {
      const buttons=[...document.querySelectorAll('#nav button')];
      buttons.forEach(btn=>btn.classList.toggle('hidden',!tabAllowed(btn.dataset.tab)));
      if(!tabAllowed(state.activeTab)){
        state.activeTab=(buttons.find(btn=>tabAllowed(btn.dataset.tab))?.dataset.tab)||'settings';
        persistSession();
      }
      buttons.forEach(btn => btn.classList.toggle('active', btn.dataset.tab === state.activeTab));
    }
  }

  async function loadDatabases() {
    const select = $('loginDatabase');
    const hasServerOptions = () => Boolean(select && select.options.length);
    try {
      const data = await api('/api/v1/databases', {headers: {}});
      const rows = data.databases || [];
      // Nie leeren: serverseitig gerenderte Optionen bleiben erhalten, wenn die API nichts liefert.
      if (!rows.length) {
        if (!hasServerOptions()) $('loginMessage').textContent = 'Keine Datenbanken gefunden. Bitte Serverstatus prüfen.';
        return;
      }
      select.innerHTML = rows.map(db => `<option value="${escapeHtml(db.id)}">${escapeHtml(db.name)}${db.is_main ? ' · Hauptdatenbank' : ''}</option>`).join('');
      if (!select.value) select.selectedIndex = 0;
    } catch (err) {
      if (!hasServerOptions()) $('loginMessage').textContent = `Datenbanken konnten nicht geladen werden: ${err.message}`;
      else console.warn('Datenbank-Liste konnte nicht aktualisiert werden, verwende serverseitige Auswahl:', err);
    }
  }

  function persistSession() {
    localStorage.setItem('myoffice.token', state.token || '');
    localStorage.setItem('myoffice.database', JSON.stringify(state.database || null));
    localStorage.setItem('myoffice.user', JSON.stringify(state.user || null));
    localStorage.setItem('myoffice.permissions', JSON.stringify(state.permissions || []));
    localStorage.setItem('myoffice.sessionExpiresAt', state.sessionExpiresAt || '');
    localStorage.setItem('myoffice.activeTab', state.activeTab || 'dashboard');
    localStorage.setItem('myoffice.settingsSection', normalizeSettingsSection(state.settingsSection));
    localStorage.setItem('myoffice.accentColor', state.accentColor || DEFAULT_ACCENT_COLOR);
    localStorage.setItem('myoffice.theme', normalizeTheme(state.theme));
    localStorage.setItem('myoffice.documentSplitViewEnabled', state.documentSplitViewEnabled ? '1' : '0');
  }

  $('loginForm').addEventListener('submit', async (ev) => {
    ev.preventDefault(); $('loginMessage').textContent = '';
    try {
      const data = await api('/api/v1/login', {method:'POST', body:JSON.stringify({database_id:$('loginDatabase').value, username:$('loginUser').value, password:$('loginPassword').value})});
      state.token = data.token; state.database = data.database; state.user = data.user; state.permissions = data.permissions || data.user?.permissions || [];
      state.sessionExpiresAt = data.expires_at || '';
      persistSession(); restoreInterfaceScale(); restoreBrowserPreference(); await Promise.all([loadInterfaceScale(),loadBrowserPreference()]); scheduleSessionExpiry(); setSessionUI(); await bootstrapAfterLogin();
    } catch (err) { $('loginMessage').textContent = err.message; }
  });

  $('logoutBtn').addEventListener('click', async () => {
    try { if (state.token) await api('/api/v1/logout', {method:'POST', body:'{}', skipAuthHandling:true}); } catch {}
    clearSessionState();
    closeModal();
    setSessionUI();
    $('loginMessage').textContent = '';
    await loadDatabases();
  });

  let recordWindow=null,recordMenu=null;
  function refreshRecordSelect(select,kind,selected=select.value){
    const fixed=[...select.options].filter(o=>!o.value||o.value===DISCOUNT_OPTION).map(o=>o.cloneNode(true));
    const records=kind==='company'?state.companies:state.products;
    select.replaceChildren(...fixed,...records.filter(r=>r.status!=='inactive'||String(r.id)===String(selected)).map(r=>new Option(kind==='company'?r.name:[r.sku||r.article_number,r.name].filter(Boolean).join(' · '),String(r.id))));
    select.value=String(selected||'');
    select.__smartControl?.setOptions([...select.options].map(o=>({id:o.value,label:o.textContent})),select.value);
  }
  async function openRecordWindow(kind,id,form,select){
    if(recordWindow)return null;
    try{await (form.__previewReady||Promise.resolve());}catch(error){toast(error.message,true);return null;}
    const card=modal.querySelector('.modal-card'),host=ensureModalActionHost(),oldScroll=modalBody.scrollTop;
    const backdrop=document.createElement('div');backdrop.className='record-editor-underlay';backdrop.inert=true;backdrop.setAttribute('aria-hidden','true');
    const visual=card.cloneNode(true);visual.querySelectorAll('[id]').forEach(e=>e.removeAttribute('id'));backdrop.append(visual);document.body.append(backdrop);
    const body=document.createDocumentFragment(),actions=document.createDocumentFragment();
    while(modalBody.firstChild)body.append(modalBody.firstChild);
    while(host.firstChild)actions.append(host.firstChild);
    const result=new Promise(resolve=>{recordWindow={kind,body,actions,title:modalTitle.textContent,classes:card.className,lock:modal.dataset.lockBackdrop,scroll:oldScroll,focus:select?.__smartControl?.input||select,backdrop,form,select,resolve,saved:null,creating:!id};});
    modal.classList.add('record-editor-layer');
    try{await (kind==='company'?openCompanyEditor(id?{id}:null):openProductEditor(id?{id}:null));
      if(!modalBody.querySelector(kind==='company'?'#companyForm':'#productForm'))restoreRecordWindow();
    }catch(error){toast(error.message,true);restoreRecordWindow();}
    return result;
  }
  function restoreRecordWindow(){
    const saved=recordWindow;if(!saved)return;recordWindow=null;
    clearEscCloseConfirm();modalBody.replaceChildren(saved.body);ensureModalActionHost().replaceChildren(saved.actions);
    modalTitle.textContent=saved.title;modal.querySelector('.modal-card').className=saved.classes;modal.dataset.lockBackdrop=saved.lock;
    modal.classList.remove('record-editor-layer');modalBody.scrollTop=saved.scroll;saved.backdrop.remove();saved.focus?.focus?.({preventScroll:true});
    saved.form.inert=true;
    void(async()=>{try{
      await Promise.all([loadCompanies(),loadProducts()]);
      if(!saved.form.isConnected)return;
      const record=saved.saved;
      if(record?.kind==='company'&&saved.form.__refreshCompanyRecord){await saved.form.__refreshCompanyRecord(record.id,saved.creating);}
      else if(record?.kind==='company'&&saved.select){refreshRecordSelect(saved.select,'company',saved.creating?record.id:saved.select.value);saved.select.dispatchEvent(new Event('change',{bubbles:true}));}
      for(const field of saved.form.querySelectorAll('select[name=product_id]'))refreshRecordSelect(field,'product');
      if(record?.kind==='product'&&saved.creating&&saved.select?.isConnected){saved.select.value=String(record.id);saved.select.dispatchEvent(new Event('input',{bubbles:true}));saved.select.dispatchEvent(new Event('change',{bubbles:true}));}
      if(record)saved.form.dispatchEvent(new Event('input',{bubbles:true}));
    }catch(error){toast('Stammdaten konnten nicht aktualisiert werden: '+error.message,true);}finally{saved.form.inert=false;saved.resolve(saved.saved);}})();
  }
  document.addEventListener('contextmenu',event=>{
    const form=event.target.closest('#documentForm,#purchaseForm,#orderForm');if(!form||recordWindow)return;
    const holder=event.target.closest('.smart-select-holder'),row=event.target.closest('.item-row,.purchase-item-row,.order-item-row');
    let field=holder?.querySelector('select')||(event.target.matches('select')?event.target:null);
    let kind=field?.name==='product_id'?'product':['company_id','supplier_id'].includes(field?.name)?'company':null;
    if(!kind&&row){field=row.querySelector('select[name=product_id]');kind=field?'product':null;}
    if(!kind&&event.target.closest('.document-header-recipient-panel,.purchase-recipient-panel,.document-address-row')){field=form.querySelector('select[name=company_id],select[name=supplier_id]');kind=field?'company':null;}
    if(!kind||!field)return;
    const permission=kind==='company'?'companies':'products';if(!has(permission+'.view',permission+'.manage'))return;
    event.preventDefault();recordMenu?.remove();
    const menu=document.createElement('div');menu.className='record-context-menu dui-menu-surface';menu.setAttribute('role','menu');recordMenu=menu;
    const entries=[[kind==='company'?'Unternehmen bearbeiten':'Produkt bearbeiten',field.value,false],[kind==='company'?'Neues Unternehmen anlegen':'Neues Produkt anlegen',null,true]];
    for(const [label,id,creating]of entries){const button=document.createElement('button');button.className='dui-button';button.type='button';button.textContent=label;button.setAttribute('role','menuitem');button.disabled=creating?!has(permission+'.manage'):(!id||id===DISCOUNT_OPTION);button.onclick=()=>{menu.remove();recordMenu=null;void openRecordWindow(kind,id,form,field);};menu.append(button);}
    document.body.append(menu);const scale=Number.parseFloat(getComputedStyle(document.body).zoom)||1,rect=field.closest('.smart-select-holder')?.getBoundingClientRect()||field.getBoundingClientRect();
    const x=event.clientX||rect.left,y=event.clientY||rect.bottom,bounds=menu.getBoundingClientRect();menu.style.left=Math.max(8,Math.min(x,innerWidth-bounds.width-8))/scale+'px';menu.style.top=Math.max(8,Math.min(y,innerHeight-bounds.height-8))/scale+'px';menu.querySelector('button:not(:disabled)')?.focus();
  });
  document.addEventListener('pointerdown',event=>{if(recordMenu&&!recordMenu.contains(event.target)){recordMenu.remove();recordMenu=null;}},true);
  document.addEventListener('keydown',event=>{if(recordMenu&&event.key==='Escape'){event.preventDefault();event.stopImmediatePropagation();recordMenu.remove();recordMenu=null;}},true);

  let editorOpening = false;
  async function openSingleEditor(open, bypass = false) {
    if (bypass || recordWindow) return open();
    if (editorOpening || (!modal.classList.contains('hidden') &&
      modalBody.querySelector('#documentForm,#purchaseForm,#orderForm,#companyForm,#productForm'))) return;
    editorOpening = true;
    try {
      return await open();
    } finally {
      editorOpening = false;
    }
  }

  function openModal(title, bodyHtml, options = false) {
    const opts = typeof options === 'object' && options !== null ? options : {wide: Boolean(options)};
    const card = modal.querySelector('.modal-card');
    modalTitle.textContent = title;
    clearModalHeaderActions();
    modalTitle.textContent = title;
    modalBody.innerHTML = bodyHtml;
    modal.dataset.lockBackdrop = opts.lockBackdrop ? '1' : '0';
    card?.classList.toggle('wide-modal', Boolean(opts.wide || opts.maximized));
    const editorPage=Boolean(modalBody.querySelector('form,.document-shell'));
    card?.classList.toggle('maximized-modal', Boolean(opts.maximized||editorPage));
    card?.classList.toggle('in-app-page',editorPage);
    card?.classList.toggle('document-modal', Boolean(opts.document));
    modal.classList.remove('hidden');
    moveModalActionsToHeader();
    upgradeDateInputs(modalBody);
    enhanceSearchableSelects(modalBody);
    fitBadges(modalBody);
  }
  function clearEscCloseConfirm() {
    modal.dataset.escPending = '0';
    modal.querySelector('.esc-close-confirm')?.remove();
  }
  function closeModal() {
    if(recordWindow){restoreRecordWindow();return;}
    if(window.MyOfficeTabChild?.closeEditor())return;
    const card = modal.querySelector('.modal-card');
    clearEscCloseConfirm();
    modal.classList.add('hidden');
    modal.dataset.lockBackdrop = '0';
    modalBody.innerHTML='';
    clearModalHeaderActions();
    card?.classList.remove('wide-modal', 'maximized-modal', 'document-modal');
  }
  function requestEscClose() {
    if (modal.classList.contains('hidden')) return;
    if (modal.dataset.escPending === '1') {
      closeModal();
      return;
    }
    modal.dataset.escPending = '1';
    const card = modal.querySelector('.modal-card');
    if (!card) return;
    const panel = document.createElement('div');
    panel.className = 'esc-close-confirm';
    panel.innerHTML = `<div><b>Fenster schließen?</b><span>Noch einmal Esc schließt das Fenster.</span></div><div class="esc-close-actions"><button type="button" class="button" data-esc-stay>Hier bleiben</button><button type="button" class="button danger" data-esc-close>Schließen</button></div>`;
    card.appendChild(panel);
    panel.querySelector('[data-esc-stay]')?.addEventListener('click', clearEscCloseConfirm);
    panel.querySelector('[data-esc-close]')?.addEventListener('click', closeModal);
  }
  $('modalClose').addEventListener('click', closeModal);
  modal.addEventListener('click', ev => {
    if (ev.target === modal && modal.dataset.lockBackdrop !== '1') closeModal();
  });
  document.addEventListener('keydown', ev => {
    if (ev.key !== 'Escape' || modal.classList.contains('hidden')) return;
    ev.preventDefault();
    requestEscClose();
  });

  const columns = {
    companies: [['number','Nummer'],['name','Name'],['role','Rolle'],['vat_id','USt-ID'],['city','Ort'],['status','Status']],
    products: [['sku','Artikelnummer'],['name','Name'],['component_of','Bestandteil von'],['unit_code','Einheit'],['stock','Bestand'],['reserved','Reserviert'],['theoretical_stock','Theoretisch'],['sales_price','Verkaufspreis'],['tax_rate','Steuersatz'],['status','Status'],['is_service','Dienstleistung']],
    stock: [['article_number','Artikel'],['name','Produkt'],['physical_stock','Physisch'],['reserved_stock','Reserviert'],['available_stock','Verfügbar'],['theoretical_stock','Theoretisch'],['minimum_stock','Mindestbestand'],['status','Status']],
    movements: [['created_at','Zeit'],['article_number','Artikel'],['product_name','Produkt'],['movement_type','Typ'],['quantity','Menge'],['balance_after','Bestand'],['purchase_number','Bestellung'],['reference','Referenz'],['note','Notiz']],
    orders: [['number','Auftrag'],['order_type','Typ'],['company','Kunde'],['order_date','Datum'],['status','Status'],['quantity_delivered','Geliefert'],['quantity_total','Gesamt'],['fulfillment_percent','Erfüllung %'],['valid_until','Gültig bis']],
    purchases: [['number','Bestellung'],['supplier','Lieferant'],['order_date','Datum'],['expected_date','Erwartet'],['status','Status'],['total_amount','Wert'],['fulfillment_percent','Geliefert %'],['order_number','Auftrag']],
    orderConfirmations: [['kind','Art'],['number','Nummer'],['status','Status'],['created_at','Datum'],['source_number','Korrektur zu'],['pdf_status','PDF']],
    deliveries: [['number','Lieferschein'],['company','Empfänger'],['created_at','Datum'],['status','Status'],['invoice_number','Rechnung'],['recipient_address','Lieferadresse']],
    invoices: [['number','Nummer'],['company','Empfänger'],['created_at','Datum'],['display_status','Status / Steuer'],['amount','Betrag'],['open_amount','Offen'],['customer_credit_amount','Guthaben']],
    invoiceDeliveryCandidates: [['number','Lieferschein'],['company','Empfänger'],['created_at','Datum'],['status','Status'],['delivery_reference','Vorgang']],
    credits: [['number','Nummer'],['company','Empfänger'],['created_at','Datum'],['status','Status / Steuer'],['amount','Betrag'],['source_number','Quelle']],
    creditInvoiceCandidates: [['number','Nummer'],['company','Unternehmen'],['created_at','Datum'],['amount','Betrag'],['credit_amount','Gutgeschrieben'],['creditable_amount','Noch gutschriftfähig'],['display_status','Status']],
    reminders: [['number','Mahnung'],['source_number','Rechnung'],['company','Empfänger'],['created_at','Datum'],['reminder_level','Stufe'],['display_status','Status'],['amount','Betrag']],
    reminderCandidates: [['number','Rechnung'],['company','Empfänger'],['created_at','Rechnungsdatum'],['due_date','Fällig'],['overdue_days','Tage überfällig'],['open_amount','Offen'],['reminder_level','Stufe'],['latest_reminder_number','Letzte Mahnung']],
    financeOpen: [['number','Rechnung'],['company','Kunde'],['created_at','Datum'],['due_date','Fällig'],['display_status','Status'],['invoice_amount','Rechnungsbetrag'],['open_amount','Rechnung offen'],['latest_reminder_number','Letzte Mahnung'],['reminder_fee','Mahngebühr'],['total_open','Gesamt offen']],
    financePurchases: [['created_at','Datum'],['article_number','Artikel'],['product_name','Material / Produkt'],['quantity','Menge'],['unit','Einheit'],['unit_cost','Einkaufspreis'],['total_cost','Einkaufswert'],['cost_source','Preisquelle'],['reference','Referenz']],
    financeCredits: [['number','Gutschrift'],['company','Kunde'],['created_at','Datum'],['status','Status'],['amount','Betrag'],['source_number','Ursprungsrechnung']],
    archive: [['number','Auftrag'],['company','Kunde'],['order_type','Typ'],['order_date','Datum'],['status','Status'],['quantity_delivered','Gebucht'],['quantity_total','Gesamt'],['fulfillment_percent','Erfüllung %'],['document_count','Belege'],['order_value','Auftragswert']],
    archiveDocuments: [['doc_type','Beleg'],['number','Nummer'],['status','Status'],['created_at','Datum'],['amount','Betrag'],['pdf_status','PDF']],
    archiveItems: [['article_number','Artikel'],['description','Position'],['quantity','Menge'],['delivered_quantity','Geliefert'],['booked_quantity','Gebucht'],['open_quantity','Offen'],['unit','Einheit'],['unit_price','Einzelpreis'],['tax_rate','Steuersatz']],
    orderOverviewItems: [['article_number','Artikel'],['description','Position'],['quantity','Menge'],['delivered_quantity','Geliefert'],['open_quantity','Offen'],['unit','Einheit'],['unit_price','Einzelpreis'],['tax_rate','Steuersatz']],
    stockArchive: [['created_at','Datum'],['article_number','Artikel'],['product_name','Produkt'],['movement_type','Buchungstyp'],['quantity','Menge'],['unit','Einheit'],['balance_after','Bestand danach'],['reference','Referenz'],['actor','Benutzer']],
    eternalArchive: [['kind','Typ'],['number','Nummer'],['company','Kunde'],['order_date','Datum'],['archived_at','Archiviert'],['status','Status'],['documents','Belege']],
    users: [['username','Benutzer'],['display_name','Name'],['role','Rolle'],['active','Aktiv'],['document_contact_name','Belegname'],['document_contact_email','E-Mail']],
    roles: [['name','Rolle'],['description','Beschreibung'],['active','Aktiv'],['protected','System']],
    units: [['code','Code'],['symbol','Kurzname'],['name','Name'],['category','Kategorie'],['active','Aktiv']],
    taxes: [['name','Name'],['rate','Satz'],['is_default','Standard'],['active','Aktiv']],
    presets: [['name','Name'],['applies_to','Gilt für'],['is_default','Standard'],['active','Aktiv']],
    paymentTerms: [['name','Name'],['payment_days','Tage'],['cash_discount_percent','Skonto %'],['cash_discount_days','Skontofrist'],['is_default','Standard'],['active','Aktiv']],
    numberSequences: [['doc_type','Bereich'],['pattern','Muster'],['start_number','Startnummer'],['next_preview','Nächste freie Nummer'],['reset_mode','Zurücksetzung']],
    articleSeries: [['name','Name'],['pattern','Muster'],['start_number','Startnummer'],['next_preview','Nächste Nummer'],['product_count','Artikel'],['reset_mode','Zurücksetzung']],
    reminderPresets: [['level','Stufe'],['name','Name'],['fee','Gebühr'],['active','Aktiv']],
    databases: [['name','Datenbank'],['id','ID'],['is_main','Main'],['companies','Unternehmen'],['products','Produkte'],['documents','Belege'],['size','Größe']],
    systemItems: [['status','Status'],['category','Bereich'],['label','Prüfung'],['details','Meldung']],
    audit: [['created_at','Zeit'],['username','Benutzer'],['area','Bereich'],['action','Aktion'],['object_ref','Objekt'],['details','Details']],
    recycleBin: [['kind','Typ'],['name','Name'],['customer_number','Kundennummer'],['supplier_number','Lieferantennummer'],['article_number','Artikelnummer'],['deleted_at','Gelöscht am'],['deleted_by','Gelöscht von'],['active_blockers','Hinweis']],
    contractItems: [['article_number','Artikel'],['description','Position'],['quantity','Vereinbart'],['ordered','In Einzelaufträgen'],['consumed','Verbraucht'],['contract_available','Verfügbar'],['min_order_quantity','Mindestabnahme'],['over_delivery_tolerance','Toleranz'],['unit','Einheit']],
    contractCallOffs: [['kind','Art'],['number','Nummer'],['status','Status'],['created_at','Datum'],['call_off_quantity','Abrufmenge']],
    contractsCockpit: [['number','Nummer'],['company','Kunde'],['status','Status'],['valid_until','Vertragsende'],['lifetime_state','Restlaufzeit'],['contract_consumed','Verbraucht'],['contract_available','Verfügbar'],['fulfillment_percent','Verbrauch %'],['call_off_count','Belege']],
  };

  // Die aktuell sichtbaren Spalten bleiben der unveränderbare Standard.
  // Zusätzliche Spalten können pro Benutzer, Datenbank und Tabelle zugeschaltet werden.
  const optionalColumns = {
    companies: [['customer_number','Kundennummer'],['supplier_number','Lieferantennummer'],['legal_form','Rechtsform'],['contact_name','Ansprechpartner'],['contact_function','Funktion'],['contact_email','Ansprechpartner E-Mail'],['contact_phone','Ansprechpartner Telefon'],['contact_count','Anzahl Ansprechpartner'],['payment_days','Zahlungsziel Tage'],['discount_percent','Rabatt %'],['updated_at','Geändert']],
    products: [['ean_gtin','EAN / GTIN'],['purchase_price','Einkaufspreis'],['minimum_stock','Mindestbestand'],['available_stock','Verfügbar'],['notes','Notizen']],
    stock: [['unit','Einheit']],
    movements: [['unit','Einheit'],['unit_cost','Einkaufspreis'],['total_cost','Einkaufswert'],['actor','Benutzer']],
    orders: [['customer_reference','Kundenreferenz'],['valid_from','Gültig ab'],['contact_name','Ansprechpartner'],['contact_function','Funktion'],['contact_email','Ansprechpartner E-Mail'],['contact_phone','Ansprechpartner Telefon'],['notes','Notizen']],
    deliveries: [['delivery_reference','Vorgang'],['customer_reference','Kundenreferenz'],['contact_name','Ansprechpartner'],['contact_function','Funktion'],['contact_email','Ansprechpartner E-Mail'],['contact_phone','Ansprechpartner Telefon']],
    invoices: [['due_date','Fällig'],['paid_amount','Bezahlt'],['delivery_reference','Vorgang'],['contact_name','Ansprechpartner'],['contact_function','Funktion'],['contact_email','Ansprechpartner E-Mail'],['contact_phone','Ansprechpartner Telefon']],
    invoiceDeliveryCandidates: [['customer_reference','Kundenreferenz'],['contact_name','Ansprechpartner'],['contact_function','Funktion'],['contact_email','Ansprechpartner E-Mail'],['contact_phone','Ansprechpartner Telefon']],
    credits: [['delivery_reference','Vorgang'],['contact_name','Ansprechpartner'],['contact_function','Funktion'],['contact_email','Ansprechpartner E-Mail'],['contact_phone','Ansprechpartner Telefon']],
    creditInvoiceSources: [['due_date','Fällig'],['paid_amount','Bezahlt'],['open_amount','Offen'],['delivery_reference','Vorgang'],['contact_name','Ansprechpartner'],['contact_function','Funktion'],['contact_email','Ansprechpartner E-Mail'],['contact_phone','Ansprechpartner Telefon']],
    creditInvoiceCandidates: [['due_date','Fällig'],['paid_amount','Bezahlt'],['open_amount','Offen'],['contact_name','Ansprechpartner'],['contact_email','Ansprechpartner E-Mail']],
    reminders: [['due_date','Fällig'],['reminder_fee','Mahngebühr'],['net_amount','Netto'],['has_pdf','PDF vorhanden'],['is_draft','Entwurf'],['contact_name','Ansprechpartner'],['contact_email','Ansprechpartner E-Mail']],
    reminderCandidates: [['latest_reminder_date','Letzte Mahnung am'],['last_payment_date','Letzte Zahlung'],['next_level','Nächste Stufe'],['display_status','Status'],['contact_name','Ansprechpartner'],['contact_function','Funktion'],['contact_email','Ansprechpartner E-Mail'],['contact_phone','Ansprechpartner Telefon']],
    archive: [['invoice_total','Rechnungsumsatz'],['credit_total','Gutschriften'],['open_total','Offen'],['booked_quantity','Gebucht'],['contact_name','Ansprechpartner'],['contact_email','Ansprechpartner E-Mail']],
    archiveDocuments: [['has_pdf','PDF vorhanden'],['archived_at','Im Ewigkeitsarchiv seit']],
    archiveItems: [['product_name','Produktname']],
    eternalArchive: [['order_type','Auftragstyp']],
    stockArchive: [['article_number','Artikel']],
    users: [['document_contact_phone','Telefon']],
    presets: [['payment_days','Zahlungsziel Tage'],['cash_discount_percent','Skonto %'],['cash_discount_days','Skontofrist Tage']],
    numberSequences: [['active','Aktiv'],['computed_next_number','Interne laufende Nummer'],['period_reset_pending','Reset offen'],['last_year','Letztes Jahr'],['last_month','Letzter Monat']],
    articleSeries: [['is_default','Standardkreis'],['active','Aktiv'],['next_number','Interne laufende Nummer'],['last_year','Letztes Jahr'],['last_month','Letzter Monat'],['created_at','Angelegt']],
    reminderPresets: [['text','Standardtext']],
  };

  const tableDefinitions = new Map();
  const tableRenderContexts = new Map();
  const tableWireContexts = new Map();

  function tablePreferenceKey(key) {
    const db = String(state.database?.id || state.database?.name || 'default').replace(/\s+/g,'_');
    const user = String(state.user?.username || 'anonymous').replace(/\s+/g,'_');
    return `myoffice.tableColumns.${db}.${user}.${key}`;
  }

  function loadOptionalColumnSelection(key) {
    try {
      const value = JSON.parse(localStorage.getItem(tablePreferenceKey(key)) || '[]');
      return Array.isArray(value) ? value.map(String) : [];
    } catch {
      return [];
    }
  }

  function saveOptionalColumnSelection(key, fields) {
    const clean = [...new Set((fields || []).map(String))];
    if (clean.length) localStorage.setItem(tablePreferenceKey(key), JSON.stringify(clean));
    else localStorage.removeItem(tablePreferenceKey(key));
  }

  function resolveTableColumns(key, baseColumns, options = {}) {
    const base = (baseColumns || []).map(col => [String(col[0]), String(col[1])]);
    const baseFields = new Set(base.map(([field]) => field));
    const extras = (options.optionalColumns || optionalColumns[key] || [])
      .map(col => [String(col[0]), String(col[1])])
      .filter(([field], index, arr) => !baseFields.has(field) && arr.findIndex(([candidate]) => candidate === field) === index);
    const selected = new Set(loadOptionalColumnSelection(key));
    const visible = base.concat(extras.filter(([field]) => selected.has(field)));
    const definition = {base, extras, selected};
    tableDefinitions.set(key, definition);
    return {visible, definition};
  }

  function tableColumnMenuHtml(key, definition) {
    const locked = definition.base.map(([field,label]) => `<label class="table-column-choice locked"><input type="checkbox" checked disabled><span>${escapeHtml(label)}</span><small>Standard · gesperrt</small></label>`).join('');
    const extras = definition.extras.map(([field,label]) => `<label class="table-column-choice"><input type="checkbox" data-table-column-toggle="${escapeHtml(field)}" ${definition.selected.has(field)?'checked':''}><span>${escapeHtml(label)}</span><small>Optional</small></label>`).join('');
    const optionalBlock = extras || '<div class="table-column-empty">Für diese Tabelle stehen derzeit keine zusätzlichen Spalten zur Verfügung.</div>';
    return `<div class="table-column-toolbar no-print"><details class="table-column-menu"><summary class="button" title="Angezeigte Spalten anpassen">Spalten</summary><div class="table-column-popover"><div class="table-column-popover-head"><b>Spalten anpassen</b><span>Standardspalten können nicht ausgeblendet werden.</span></div><div class="table-column-list">${locked}${optionalBlock}</div><div class="table-column-actions"><button type="button" class="button" data-table-columns-reset="${escapeHtml(key)}">Standard wiederherstellen</button><button type="button" class="button primary" data-table-columns-apply="${escapeHtml(key)}">Übernehmen</button></div></div></details></div>`;
  }

  const editingTime = row => row.updated_at || row.modified_at || row.changed_at || row.created_at || '';
  const tableValue = (row,field) => field==='editing_time' ? editingTime(row) : row[field];
  function compareEditingTime(a,b,direction){
    const timestamp = value => {
      const raw = editingTime(value);
      const parsed = raw ? Date.parse(String(raw).replace(' ','T')) : NaN;
      return Number.isFinite(parsed) ? parsed : null;
    };
    const first=timestamp(a),second=timestamp(b);
    if(first===null)return second===null?0:1;
    if(second===null)return -1;
    return (direction==='desc'?-1:1)*(first-second);
  }

  function renderTable(key, rows, options = {}) {
    const baseCols = [...(options.columns || columns[key] || []),['editing_time','Bearbeitungszeit']];
    const resolved = resolveTableColumns(key, baseCols, options);
    const cols = resolved.visible;
    tableRenderContexts.set(key, {rows: rows || [], options});
    const search = String(globalSearch.value || '').toLowerCase().trim();
    let filtered = rows || [];
    if (search) filtered = filtered.filter(row => cols.some(([field]) => String(tableValue(row,field) ?? '').toLowerCase().includes(search)));
    const sort = state.sort[key];
    if (sort || (search && typeof options.searchComparator==='function')) {
      filtered = filtered.slice().sort((a,b) => {
        const searchResult=search&&typeof options.searchComparator==='function'?options.searchComparator(a,b,search):0;
        if(searchResult)return searchResult;
        if(!sort)return 0;
        if(sort.field==='editing_time')return compareEditingTime(a,b,sort.dir);
        const av = a[sort.field] ?? ''; const bv = b[sort.field] ?? '';
        const na = Number(av); const nb = Number(bv);
        const result = Number.isFinite(na) && Number.isFinite(nb) ? na - nb : String(av).localeCompare(String(bv), 'de', {numeric:true});
        return sort.dir === 'desc' ? -result : result;
      });
    }
    const header = cols.map(([field,label]) => `<th data-field="${field}">${escapeHtml(label)}${sort?.field===field ? (sort.dir==='desc'?' ↓':' ↑') : ''}</th>`).join('');
    const multiIds = options.multiSelect ? multiSelectionIds(key) : [];
    const body = filtered.map(row => {
      const id = rowIdentity(row);
      const cells = cols.map(([field]) => formatCell(field, tableValue(row,field), row)).join('');
      const isSelected = String(state.selected[key] || '') === String(id) || multiIds.includes(String(id));
      return `<tr data-id="${escapeHtml(id)}"${search?' data-search-match="1"':''} class="${isSelected ? 'selected' : ''}">${cells}</tr>`;
    }).join('');
    const columnMenu = options.noColumnMenu ? '' : tableColumnMenuHtml(key,resolved.definition);
    return `<div class="table-column-shell" data-table-shell="${escapeHtml(key)}">${columnMenu}<div class="table-wrap"><table data-table="${key}"><thead><tr>${header}</tr></thead><tbody>${body || `<tr><td colspan="${Math.max(cols.length,1)}" class="empty">Keine Daten</td></tr>`}</tbody></table></div></div>`;
  }

  function displayStatusLabel(value) {
    const raw = String(value ?? '').trim();
    if (!raw) return '';
    const labels = {
      active: 'Aktiv',
      inactive: 'Inaktiv',
      blocked: 'Gesperrt',
      discontinued: 'Auslaufartikel',
      enabled: 'Aktiv',
      disabled: 'Inaktiv',
      true: 'Aktiv',
      false: 'Inaktiv'
    };
    return labels[raw.toLowerCase()] || raw;
  }

  function formatCell(field, value, row) {
    if (field === 'doc_type' && value === 'Artikel') return '<td>Artikel Allgemein</td>';
    if (field === 'component_of') return productComponentCell(row);
    if (field === 'amount' && row && ['Lieferschein','Auftragsbestätigung'].includes(row.doc_type || row.type || '')) return '<td>–</td>';
    if (isDateLikeField(field)) return `<td>${escapeHtml(fmtDateCell(value))}</td>`;
    if (['amount','gross_total','open_amount','credit_amount','creditable_amount','sales_price','purchase_price','unit_price','unit_cost','total_cost','total_amount','invoice_amount','reminder_fee','total_open','fee','paid_amount','customer_credit_amount','order_value','invoice_total','credit_total','open_total','net_total','invoice_net_total','paid_total'].includes(field)) return `<td>${fmtMoney(value)}</td>`;
    if (['tax_rate','rate','cash_discount_percent','discount_percent','fulfillment_percent'].includes(field)) return `<td>${Number(value || 0).toLocaleString('de-DE')} %</td>`;
    if (field === 'lifetime_state') return `<td><span class="lifetime-badge ${escapeHtml(value || 'none')}" title="${escapeHtml(row.lifetime_text || '')}">${escapeHtml(row.lifetime_text || '–')}</span></td>`;
    if (field === 'consumed') return `<td>${Number(value || 0).toLocaleString('de-DE')} ${escapeHtml(unitLabel(row.unit))}</td>`;
    if (field === 'contract_available') { const n=Number(value||0); const cls=n<=0?'zero':''; return `<td><span class="contract-available ${cls}">${n.toLocaleString('de-DE')} ${escapeHtml(unitLabel(row.unit))}</span></td>`; }
    if (['delivered','ordered','consumed','call_off','quantity_total','quantity_delivered','call_off_quantity','min_order_quantity','over_delivery_tolerance'].includes(field)) return `<td>${value===null||value===undefined||value===''?'–':Number(value || 0).toLocaleString('de-DE') + (row.unit ? ' ' + escapeHtml(unitLabel(row.unit)) : '')}</td>`;
    if (field === 'expected_date' && row && row.expected_date === undefined) return '<td>–</td>';
    if (field === 'size') return `<td>${Number(value || 0).toLocaleString('de-DE')} B</td>`;
    if (field === 'contact_count') return `<td>${Number(value || 0).toLocaleString('de-DE')}</td>`;
    if (field === 'active') return `<td>${value ? 'Aktiv' : 'Inaktiv'}</td>`;
    if (['protected','is_default','is_main','has_pdf'].includes(field)) return `<td>${value ? 'Ja' : 'Nein'}</td>`;
    if (field === 'is_service') return `<td>${value ? '<span class="service-badge" data-fit title="Dienstleistung – kein Bestand, keine Lagerbuchung">Dienstleistung</span>' : '–'}</td>`;
    if (field === 'status' || field === 'display_status') {
      const rawText = value || row.status || '';
      const text = displayStatusLabel(rawText);
      const cls = /fehler|error/i.test(rawText) ? 'error' : (/offen|überfällig|warn/i.test(rawText) ? 'warn' : '');
      const taxBadge = row && Number(row.tax_exempt) ? ' <span class="status tax-exempt-badge" data-fit title="Keine Mehrwertsteuer berechnet – steuerbefreiter Beleg">o. MwSt.</span>' : '';
      const executedBadge = row && Number(row.already_executed) ? ' <span class="status executed-badge" data-fit title="Auftrag war schon ausgeführt – Liefermengen und Belegnummern wurden erfasst">bereits ausgeführt</span>' : '';
      return `<td><span class="status ${cls}" data-fit>${escapeHtml(text)}</span>${taxBadge}${executedBadge}</td>`;
    }
    return `<td>${escapeHtml(value ?? '')}</td>`;
  }

  // Ovale (Statuskapseln) behalten ihre Hoehe. Passt der Text nicht in die
  // Spalte, wird die Schrift schrittweise kleiner gestellt, bis er passt - das
  // Oval waechst dabei nicht, und der Text bleibt mittig. Wird gar nichts
  // kleiner, greift die Ellipse im Stylesheet.
  function fitBadges(root) {
    const scope = root || document;
    // Measure all badges first, then write styles. Mixing both per badge
    // forced a full table layout repeatedly on large lists.
    const measured=[...scope.querySelectorAll('[data-fit]')].map(badge=>{
      const start=Number(badge.dataset.fitBase||0) || (parseFloat(getComputedStyle(badge).fontSize)||13);
      const width=badge.clientWidth, needed=badge.scrollWidth;
      return {badge,start,width,needed};
    });
    measured.forEach(({badge,start,width,needed})=>{
      badge.dataset.fitBase=String(start);
      const size=needed>width+1 && width>0 ? Math.max(9,Math.floor(start*width/needed)) : start;
      if(size<start){badge.style.fontSize=size+'px';badge.dataset.fitSmall='1';}
      else {badge.style.fontSize='';delete badge.dataset.fitSmall;}
    });
  }
  function rerenderTableInPlace(key) {
    const shell = document.querySelector(`[data-table-shell="${key}"]`);
    const renderContext = tableRenderContexts.get(key);
    if (!shell || !renderContext) return;
    const wrapper = document.createElement('div');
    const html = key === 'products' && state.productHierarchyEnabled
      ? renderProductTable(renderContext.rows)
      : key === 'orders' && state.contractHierarchyEnabled
        ? renderContractOrderTable(renderContext.rows, state.cache.contracts || [])
        : renderTable(key, renderContext.rows, renderContext.options);
    wrapper.innerHTML = html.trim();
    const replacement = wrapper.firstElementChild;
    if (!replacement) return;
    shell.replaceWith(replacement);
    fitBadges(replacement);
    const wireContext = tableWireContexts.get(key);
    if (key === 'products' && state.productHierarchyEnabled) wireProductTable(renderContext.rows);
    else if (key === 'orders' && state.contractHierarchyEnabled) wireContractHierarchy(renderContext.rows);
    else if (wireContext) wireTable(key, wireContext.rows, wireContext.onOpen, wireContext.options);
  }

  function wireTableColumnMenu(key) {
    const shell = document.querySelector(`[data-table-shell="${key}"]`);
    if (!shell) return;
    shell.querySelector(`[data-table-columns-apply="${key}"]`)?.addEventListener('click', () => {
      const chosen = [...shell.querySelectorAll('[data-table-column-toggle]:checked')].map(input => input.dataset.tableColumnToggle);
      saveOptionalColumnSelection(key, chosen);
      const baseFields = new Set((tableDefinitions.get(key)?.base || []).map(([field]) => field));
      const visible = new Set([...baseFields, ...chosen]);
      if (state.sort[key] && !visible.has(state.sort[key].field)) delete state.sort[key];
      rerenderTableInPlace(key);
    });
    shell.querySelector(`[data-table-columns-reset="${key}"]`)?.addEventListener('click', () => {
      localStorage.removeItem(tablePreferenceKey(key));
      const baseFields = new Set((tableDefinitions.get(key)?.base || []).map(([field]) => field));
      if (state.sort[key] && !baseFields.has(state.sort[key].field)) delete state.sort[key];
      rerenderTableInPlace(key);
    });
  }

  // A tab owns one ordinary selection, regardless of how many tables it contains.
  // Dedicated multi-selection views (e.g. stock archive / print center) opt out.
  const tabSelectionGroups = {
    invoices:['invoices','invoiceDeliveryCandidates'],
    credits:['credits','creditInvoiceCandidates'],
    reminders:['reminders','reminderCandidates'],
    stock:['stock','movements'],
    finance:['financeOpen','financePurchases','financeCredits'],
    archive:['archive','stockArchive','eternalArchive','archiveDocuments','archiveItems'],
    settings:['articleSeries','numberSequences']
  };
  function clearOtherSelectionsInTab(key, options={}) {
    if(options.multiSelect) return;
    const group=tabSelectionGroups[state.activeTab] || [];
    if(!group.includes(key)) return;
    group.forEach(other=>{
      if(other===key) return;
      delete state.selected[other];
      delete state.selectedMany[other];
      delete state.selectedAnchor[other];
    });
  }

  function wireTable(key, rows, onOpen, options = {}) {
    tableWireContexts.set(key, {rows, onOpen, options});
    wireTableColumnMenu(key);
    const table = document.querySelector(`table[data-table="${key}"]`);
    if (!table) return;
    table.querySelectorAll('th').forEach(th => th.addEventListener('click', () => {
      const field = th.dataset.field; const current = state.sort[key];
      const dir=current?.field===field?(current.dir==='asc'?'desc':'asc'):(field==='editing_time'?'desc':'asc');
      state.sort[key]={field,dir};
      if (options.localTable) rerenderTableInPlace(key);
      else renderActiveTab();
    }));
    table.querySelectorAll('tbody tr[data-id]').forEach(tr => {
      tr.addEventListener('click', (event) => {
        const timerKey=`${key}:${tr.dataset.id}`;
        if(tableClickTimers.has(timerKey)){ clearTimeout(tableClickTimers.get(timerKey)); tableClickTimers.delete(timerKey); }
        clearOtherSelectionsInTab(key, options);
        (options.clearSelectionKeys || []).forEach(otherKey => { delete state.selected[otherKey]; delete state.selectedMany[otherKey]; delete state.selectedAnchor[otherKey]; });
        if (options.multiSelect) {
          applyMultiSelection(key, table, tr.dataset.id, event);
        } else {
          state.selected[key] = tr.dataset.id;
        }
        // Paint the selection now. Loading and rebuilding a large table must
        // not delay its visible highlight.
        const selectedIds = options.multiSelect ? new Set(multiSelectionIds(key)) : null;
        table.querySelectorAll('tbody tr.selected').forEach(row => {
          if (!selectedIds?.has(row.dataset.id) && row !== tr) {
            row.classList.remove('selected'); row.setAttribute('aria-selected','false');
          }
        });
        if (selectedIds) {
          table.querySelectorAll('tbody tr[data-id]').forEach(row => {
            const selected=selectedIds.has(row.dataset.id);
            row.classList.toggle('selected',selected);
            row.setAttribute('aria-selected',String(selected));
          });
        } else {
          tr.classList.add('selected'); tr.setAttribute('aria-selected','true');
        }
        if (options.localTable) {
          options.onSelectionChange?.();
        } else {
          tableClickTimers.set(timerKey,setTimeout(()=>{ tableClickTimers.delete(timerKey); renderActiveTab(); },220));
        }
      });
      tr.addEventListener('dblclick', () => {
        const timerKey=`${key}:${tr.dataset.id}`;
        if(tableClickTimers.has(timerKey)){ clearTimeout(tableClickTimers.get(timerKey)); tableClickTimers.delete(timerKey); }
        const row = rows.find(r => String(rowIdentity(r)) === String(tr.dataset.id));
        if (!row || typeof onOpen !== 'function') return;
        const buttonId = getOpenRibbonButtonIdForTable(key);
        const result = runWithRibbonButtonLoading(buttonId, () => onOpen(row));
        if (result && typeof result.catch === 'function') result.catch(err => toast(err.message || String(err), true));
      });
    });
  }

  ensureSearchNavigationControls();

  function searchNavigationRows(){
    if(!String(globalSearch?.value||'').trim())return [];
    return [...content.querySelectorAll('tbody tr[data-search-match="1"]')]
      .filter(row=>!row.closest('[hidden]'));
  }

  function updateSearchNavigator({scroll=false}={}){
    const query=String(globalSearch?.value||'').trim();
    const rows=searchNavigationRows();
    content.querySelectorAll('tr.search-navigation-active').forEach(row=>row.classList.remove('search-navigation-active'));
    if(!query||!rows.length)searchNavigationIndex=-1;
    else if(searchNavigationIndex<0||searchNavigationIndex>=rows.length)searchNavigationIndex=0;
    const active=searchNavigationIndex>=0?rows[searchNavigationIndex]:null;
    active?.classList.add('search-navigation-active');
    if(searchResultCounter)searchResultCounter.textContent=active?`${searchNavigationIndex+1} / ${rows.length}`:`0 / ${rows.length}`;
    [searchPrevious,searchNext].forEach(button=>{if(button)button.disabled=rows.length<2;});
    if(scroll&&active)active.scrollIntoView({behavior:'smooth',block:'center',inline:'nearest'});
  }

  function moveSearchResult(step){
    const rows=searchNavigationRows();
    if(!rows.length)return updateSearchNavigator();
    searchNavigationIndex=(searchNavigationIndex+step+rows.length)%rows.length;
    updateSearchNavigator({scroll:true});
  }

  globalSearch.addEventListener('input', () => {searchNavigationIndex=-1;renderActiveTab();});
  globalSearch.addEventListener('keydown',event=>{
    if(event.key==='Enter'){
      event.preventDefault();
      moveSearchResult(event.shiftKey?-1:1);
    }
  });
  searchPrevious?.addEventListener('click',()=>moveSearchResult(-1));
  searchNext?.addEventListener('click',()=>moveSearchResult(1));
  document.querySelectorAll('[data-accent]').forEach(btn => btn.addEventListener('click', () => applyAccentColor(btn.dataset.accent, true)));
  $('accentColor')?.addEventListener('input', ev => applyAccentColor(ev.target.value, true));
  $('refreshBtn').addEventListener('click', () => { void refreshActiveTab(true); });
  document.querySelectorAll('#nav button').forEach(btn => btn.addEventListener('click', async () => {
    if(!tabAllowed(btn.dataset.tab))return;
    document.querySelectorAll('#nav button').forEach(b => b.classList.remove('active'));
    btn.classList.add('active');
    state.activeTab = btn.dataset.tab;
    globalSearch.value = '';
    searchNavigationIndex = -1;
    persistSession();
    renderActiveTab();
    await refreshActiveTab(false);
  }));

  async function prefetchCore() {
    const jobs = [];
    if (has('dashboard.view')) jobs.push(loadDashboard());
    if (has('companies.view')) jobs.push(loadCompanies());
    if (has('products.view')) jobs.push(loadProducts());
    jobs.push(loadUnits());
    if (has('stock.view')) jobs.push(loadStock());
    if (has('orders.view')) jobs.push(Promise.allSettled([loadOrders(), loadContracts()]));
    if (has('purchasing.view')) jobs.push(loadPurchases());
    if (has('deliveries.view')) jobs.push(loadDeliveryNotes());
    if (has('invoices.view')) jobs.push(loadInvoices());
    if (has('credits.view')) jobs.push(Promise.allSettled([loadCredits(), loadCreditInvoiceSources()]));
    if (has('reminders.view')) jobs.push(loadReminders());
    if (canViewFinance()) jobs.push(loadFinance());
    if (has('archive.view')) jobs.push(loadArchive());
    if (tabAllowed('printing')) jobs.push(loadPrintCenter());
    await Promise.allSettled(jobs);
  }

  async function bootstrapAfterLogin() {
    if (!state.token || !state.user) return;
    setSessionUI();
    scheduleSessionExpiry();
    if(window.MyOfficeTabs){if(has('dashboard.view'))await loadDashboard().catch(()=>{});window.MyOfficeTabs.start({dashboard:state.cache.dashboard,refreshDashboard:loadDashboard,permissions:state.permissions,database:state.database,activeArea:state.activeTab,areas:[...[...document.querySelectorAll('#nav [data-tab]')].map(b=>b.dataset.tab),'importApp'].filter(tabAllowed),activateArea(area,{search='',section,refresh=false}={}){state.activeTab=tabAllowed(area)?area:'dashboard';globalSearch.value=search;if(section)state.settingsSection=section;persistSession();renderActiveTab(true);if(refresh)void refreshActiveTab(false);},refreshArea:()=>refreshActiveTab(false)});return;}
    if(window.MyOfficeTabChild){
      await prefetchCore();
      window.MyOfficeTabChild.connect({
        async openArea(area){state.activeTab=area==='overview'?'dashboard':tabAllowed(area)?area:'dashboard';renderActiveTab();await refreshActiveTab();},
        async openEditor(tab){
          if(tab.entity==='document')await openDocumentEditor(tab.docType||'Rechnung',tab.id,tab.payload);
          else if(tab.entity==='company')await openCompanyEditor(tab.id?{id:tab.id}:null);
          else if(tab.entity==='product')await openProductEditor(tab.id?{id:tab.id}:null,tab.payload);
          else if(tab.entity==='purchase')await openPurchaseEditor(tab.id?{id:tab.id}:null);
          else if(tab.entity==='order')await openOrderEditor(tab.id?{id:tab.id}:null);
          await(modalBody.querySelector('form')?.__previewReady||Promise.resolve());
          moveModalActionsToHeader();
        },
        refresh:refreshActiveTab,
        async masterChanged(change){const form=modalBody.querySelector('#documentForm');if(!form||form.__documentData?.archived||form.__documentData?.status==='Abgeschlossen')return;if(change.entity==='company'){await loadCompanies();if(String(form.company_id.value)===String(change.id))await form.__refreshCompanyRecord?.(change.id,false);else refreshRecordSelect(form.company_id,'company',form.company_id.value);}if(change.entity==='product'){await loadProducts();for(const select of form.querySelectorAll('select[name=product_id]'))refreshRecordSelect(select,'product',select.value);}},
        tools:()=>{const form=modalBody.querySelector('form');return form?.__workspaceTools||null;},
        async tool(action,index){const tools=modalBody.querySelector('form')?.__workspaceTools;if(tools)await tools.run(action,index);}
      });return;
    }
    renderActiveTab();
    await prefetchCore();
    if (!state.token || !state.user) return;
    if (state.activeTab === 'purchases') await loadPurchases();
    if (state.activeTab === 'settings') await loadSettingsData();
    if (state.activeTab === 'importApp') await loadImportHistory();
    if (!state.token || !state.user) return;
    renderActiveTab();
  }

  async function refreshActiveTab() {
    try {
      content.classList.add('loading');
      if (state.activeTab === 'dashboard') await Promise.allSettled([loadDashboard(), canViewFinance() ? loadFinance() : Promise.resolve()]);
      if (state.activeTab === 'companies') await loadCompanies();
      if (state.activeTab === 'products') await loadProducts();
      if (state.activeTab === 'stock') await Promise.allSettled([loadStock(), loadStockMovements()]);
      if (state.activeTab === 'orders') await Promise.allSettled([loadOrders(), loadContracts()]);
      if (state.activeTab === 'purchases') await loadPurchases();
      if (state.activeTab === 'deliveries') await loadDeliveryNotes();
      if (state.activeTab === 'invoices') await loadInvoices();
      if (state.activeTab === 'credits') await Promise.allSettled([loadCredits(), loadCreditInvoiceSources()]);
      if (state.activeTab === 'reminders') await loadReminders();
      if (state.activeTab === 'printing') await loadPrintCenter();
      if (state.activeTab === 'archive') await Promise.all([loadArchive(), loadStockArchiveQuiet(), eternalArchiveVisible() ? loadEternalArchive() : Promise.resolve()]);
      if (state.activeTab === 'settings') await loadSettingsData();
      if (state.activeTab === 'importApp') await loadImportHistory();
      renderActiveTab();
    } catch (err) { if (!err.sessionHandled) toast(err.message, true); }
    finally { content.classList.remove('loading'); }
  }

  // Nach dem Speichern eines Belegs werden alle betroffenen Tabellen genau
  // einmal neu geladen und der aktive Tab sofort neu gezeichnet - die Listen
  // zeigen den neuen Stand also direkt, ohne erst beim Tabwechsel. Ein noch
  // laufender Reload wird wiederverwendet, damit zwei schnelle Klicks keine
  // zweite Abfragereihe ausloesen.
  let documentTablesRefresh=null;
  function refreshAllDocumentTables(){
    if(documentTablesRefresh) return documentTablesRefresh;
    const jobs=[
      loadOrders(),loadDeliveryNotes(),loadInvoices(),loadCredits(),
      loadCreditInvoiceSources(),loadReminders(),loadArchive(),
      loadDashboard(),loadStock(),loadStockMovements(),loadContracts(),
    ];
    if(eternalArchiveVisible()) jobs.push(loadEternalArchive());
    documentTablesRefresh=Promise.allSettled(jobs).then(results=>{
      documentTablesRefresh=null;
      renderActiveTab();
      return results;
    });
    return documentTablesRefresh;
  }

  async function loadDashboard(){ const d = await api('/api/v1/dashboard'); state.cache.dashboard = d.dashboard || d; return state.cache.dashboard; }
  async function loadCompanies(){ const d=await api('/api/v1/companies'); state.companies=d.companies || []; state.cache.companies=state.companies; return d; }
  async function loadProducts(){
    const d=await api('/api/v1/products');
    state.products=(d.products || []).map(p=>Object.assign({},p,{
      sku:p.sku||p.article_number||'',
      unit_code:p.unit_code||p.unit||'',
      sales_price:p.sales_price??p.sale_price??0,
      stock:p.stock??p.physical_stock??0,
      reserved:p.reserved??p.reserved_stock??0,
      theoretical_stock:p.theoretical_stock??0,
      parent_products:Array.isArray(p.parent_products)?p.parent_products:[],
      bom_components:Array.isArray(p.bom_components)?p.bom_components:[],
      component_of:p.component_of||''
    }));
    state.cache.products=state.products;
    return d;
  }
  async function loadUnits(){
    try{
      const d=await api('/api/v1/settings/units');
      const rows=Array.isArray(d.units) ? d.units : [];
      state.units=mergeUnits(rows, false);
      state.cache.units=rows;
      return {...d, units: rows, unit_choices: state.units};
    } catch {
      state.units=mergeUnits([]);
      state.cache.units=[];
      return {ok:false, units: [], unit_choices: state.units};
    }
  }
  async function loadStock(){ const d=await api('/api/v1/stock'); state.cache.stock=d.stock || []; return d; }
  async function loadStockMovements(){ const d=await api('/api/v1/stock/movements'); state.cache.movements=d.movements || []; return d; }
  async function loadOrders(){ const d=await api('/api/v1/orders'); state.cache.orders=d.orders || []; return d; }
  async function loadContracts(){ if(!has('orders.view')){ state.cache.contracts=[]; return state.cache.contracts; } try{ const d=await api('/api/v1/contracts'); state.cache.contracts=d.contracts || []; }catch(err){ state.cache.contracts=state.cache.contracts||[]; } return state.cache.contracts; }
  async function loadPurchases(){ const d=await api('/api/v1/purchases'); state.cache.purchases=d.purchases || []; return d; }
  async function loadPrintCenter(){
    const d=await api('/api/v1/print-center');
    // Kompatibel mit einem noch nicht neu gestarteten Serverprozess: Die kurzzeitig
    // verwendete interne Bezeichnung darf in der Lieferantenansicht nie erscheinen.
    state.cache.printCenter=(d.documents||[]).map(row=>row?.kind==='purchase'&&row.doc_type==='Bestellbeleg'?Object.assign({},row,{doc_type:'Bestellung'}):row);
    return d;
  }
  async function loadDeliveryNotes(){ const d=await api('/api/v1/documents/delivery-notes'); state.cache.deliveries=d.delivery_notes || []; return d; }
  async function loadInvoices(){ const d=await api('/api/v1/documents/worklist'); state.cache.invoices=d.documents || []; return d; }
  async function loadCredits(){ const d=await api('/api/v1/credits'); state.cache.credits=d.credits || []; return d; }
  async function loadCreditInvoiceSources(){ const d=await api('/api/v1/credits/invoice-sources'); state.cache.creditInvoiceSources=d.invoices || []; return d; }
  async function loadReminders(){ const d=await api('/api/v1/reminders'); state.cache.reminders=d.reminders || []; state.cache.reminderDocuments=d.documents || []; return d; }
  async function loadFinance(){ const d=await api('/api/v1/finance'); state.cache.finance=d.finance || {}; return d; }
  async function loadArchive(){ const d=await api('/api/v1/archive'); state.cache.archive=d.orders || d.documents || []; return d; }
  async function loadEternalArchive(){ try{ const d=await api('/api/v1/eternal-archive'); state.cache.eternalArchive=d.entries || []; }catch(err){ state.cache.eternalArchive=state.cache.eternalArchive||[]; } return state.cache.eternalArchive; }
  function eternalArchiveVisible(){ return localStorage.getItem('myoffice.eternalArchiveVisible')==='1'; }
  function toggleEternalArchive(){ const next=!eternalArchiveVisible(); localStorage.setItem('myoffice.eternalArchiveVisible',next?'1':'0'); delete state.selected.eternalArchive; if(next)loadEternalArchive().then(()=>renderActiveTab()); else renderActiveTab(); }
  async function loadStockArchiveQuiet(){ try{ await loadStockArchive(); }catch(err){ state.cache.stockArchive=state.cache.stockArchive||[]; } }
  async function loadSystem(){ const d=await api('/api/v1/system-check'); state.cache.system=d; return d; }
  async function loadRoles(){ const d=await api('/api/v1/roles'); state.cache.roles=d.roles || []; return d; }
  async function loadUsers(){ const d=await api('/api/v1/users'); state.cache.users=d.users || []; return d; }
  async function loadGeneralSettings(){ const d=await api('/api/v1/settings/general'); state.cache.generalSettings=d.settings || {}; state.cache.companyLogo=d.logo || null; return d; }
  async function loadDocumentSender(){
    try{
      const d=await api('/api/v1/document-sender');
      state.cache.documentSenderSettings=d.settings || {};
      state.cache.generalSettings=Object.assign({}, state.cache.generalSettings || {}, d.settings || {});
      state.cache.companyLogo=d.logo || null;
      return d;
    }catch(err){
      if(has('settings.manage','sender.manage','archive.manage')) return loadGeneralSettings();
      state.cache.documentSenderSettings=state.cache.documentSenderSettings || {};
      return {ok:false, settings: state.cache.documentSenderSettings, logo: state.cache.companyLogo || null};
    }
  }
  async function loadTaxes(){ const d=await api('/api/v1/settings/taxes'); state.cache.taxes=d.tax_rates || d.taxes || []; return d; }
  async function loadPresets(){ const d=await api('/api/v1/settings/presets'); state.cache.presets=d.presets || []; return d; }
  async function loadPaymentTerms(){ const d=await api('/api/v1/settings/payment-terms'); state.cache.paymentTerms=d.payment_terms || d.terms || []; return d; }
  async function loadNumberSequences(){ const d=await api('/api/v1/settings/number-sequences'); state.cache.numberSequences=d.sequences || d.number_sequences || []; return d; }
  async function loadArticleSeries(){ const d=await api('/api/v1/settings/article-number-series'); state.cache.articleSeries=d.series || d.article_number_series || []; return d; }
  function activeArticleSeries(){ return (state.cache.articleSeries||[]).filter(s=>s.active!==false&&s.active!==0); }
  async function loadReminderPresets(){ const d=await api('/api/v1/settings/reminders'); state.cache.reminderPresets=d.reminders || d.presets || d.reminder_presets || []; return d; }
  async function loadAudit(){ const d=await api('/api/v1/audit'); state.cache.audit=d.audit || []; return d; }
  async function loadImportHistory(){ const d=await api('/api/v1/import/history'); state.importApp.history=d.batches || []; state.importApp.schemas=d.schemas || state.importApp.schemas || {}; return d; }
  async function loadSettingsData() {
    const section = state.settingsSection;
    const jobs = [];

    if (section === 'system') jobs.push(loadSystem());
    if (section === 'users') jobs.push(loadUsers(), loadRoles());
    if (section === 'roles') jobs.push(loadRoles());
    if (section === 'general') jobs.push(loadGeneralSettings());
    if (section === 'units') jobs.push(loadUnits());
    if (section === 'taxes') jobs.push(loadTaxes());
    if (section === 'presets') jobs.push(loadPresets());
    if (section === 'payment') jobs.push(loadPaymentTerms());
    if (section === 'numbers') jobs.push(loadNumberSequences(), loadArticleSeries());
    if (section === 'reminders') jobs.push(loadReminderPresets());
    if (section === 'recycleBin') jobs.push(loadRecycleBin());
    if (section === 'audit') jobs.push(loadAudit());
    await Promise.all(jobs);
  }

  function renderActiveTab(force=false) {
    if(!force&&window.MyOfficeTabs?.isStarted?.()&&!window.MyOfficeTabs.isAreaActive())return;
    if (!tabAllowed(state.activeTab)) state.activeTab = 'dashboard';
    const names = {dashboard:'Dashboard', companies:'Unternehmen', products:'Produkte', stock:'Lager', purchases:'Bestellungen', orders:'Aufträge', deliveries:'Lieferungen', invoices:'Rechnungen', credits:'Gutschriften', reminders:'Mahnungen', archive:'Archiv', printing:'Export', settings:'Einstellungen', importApp:'Import (CSV/Excel)'};
    if (pageTitle) pageTitle.textContent = names[state.activeTab] || state.activeTab;
    if (pageSubtitle) pageSubtitle.textContent = '';
    const result = renderTabByName(state.activeTab);
    wireCollapsibleSections();
    refreshGermanDateInputs();
    fitBadges(content);
    updateSearchNavigator();
    return result;
  }

  function renderTabByName(name) {
    if (name === 'dashboard') return renderDashboard();
    if (name === 'companies') return renderCompanies();
    if (name === 'products') return renderProducts();
    if (name === 'stock') return renderStock();
    if (name === 'orders') return renderOrders();
    if (name === 'purchases') return renderPurchases();
    if (name === 'deliveries') return renderDeliveries();
    if (name === 'invoices') return renderInvoices();
    if (name === 'printing') return renderPrinting();
    if (name === 'credits') return renderCredits();
    if (name === 'reminders') return renderReminders();
    if (name === 'archive') return renderArchive();
    if (name === 'settings') return renderSettings();
    if (name === 'importApp') return renderImportApp();
  }

  function refreshGermanDateInputs() {
    if (typeof upgradeDateInputs === 'function') upgradeDateInputs(content);
  }

  // Zustand der einklappbaren Tabellenabschnitte pro Sektion und Datenbank merken.
  const sectionCollapse = {
    storageKey(key){
      let scope = 'default';
      try{
        const raw = localStorage.getItem('myoffice.database');
        const db = raw ? JSON.parse(raw) : null;
        if (db?.id) scope = db.id;
      }catch(err){}
      return `myoffice.section.collapsed.${scope}.${key}`;
    },
    read(key){ try{ return localStorage.getItem(this.storageKey(key))==='1'; }catch(err){ return false; } },
    write(key, collapsed){ try{ localStorage.setItem(this.storageKey(key), collapsed?'1':'0'); }catch(err){} }
  };

  function tableSectionToggleHtml(key, rowCount, collapsed){
    const label = rowCount===1 ? 'Eintrag' : 'Einträge';
    return `<div class="table-section-actions"><span class="table-section-count">${rowCount} ${label}</span>`
      + `<button type="button" class="button table-section-toggle" data-section-toggle="${escapeHtml(key)}" aria-expanded="${collapsed?'false':'true'}" title="${collapsed?'Tabelle ausklappen':'Tabelle einklappen'}">`
      + `<span class="table-section-toggle-icon" aria-hidden="true">${collapsed?'\u25B8':'\u25BE'}</span>`
      + `<span class="table-section-toggle-text">${collapsed?'Ausklappen':'Einklappen'}</span></button></div>`;
  }

  function tableSectionHtml(key, rows, title, subtitle, options = {}) {
    const {collapsible, ...tableOptions} = options;
    const table = renderTable(key, rows, tableOptions);
    const heading = `<div class="table-section-heading"><div><h3>${escapeHtml(title)}</h3><p class="muted">${escapeHtml(subtitle)}</p></div>`;
    if (!collapsible) return `<section class="card table-section-card">${heading}</div>${table}</section>`;
    const collapsed = sectionCollapse.read(key);
    const rowCount = Array.isArray(rows) ? rows.length : 0;
    return `<section class="card table-section-card collapsible-section${collapsed?' collapsed':''}" data-section="${escapeHtml(key)}">`
      + `${heading}${tableSectionToggleHtml(key, rowCount, collapsed)}</div>`
      + `<div class="table-section-body" data-section-body="${escapeHtml(key)}"${collapsed?' hidden':''}>${table}</div></section>`;
  }

  function wireCollapsibleSections(root=document){
    root.querySelectorAll('[data-section-toggle]').forEach(button=>{
      if (button.dataset.sectionWired==='1') return;
      button.dataset.sectionWired='1';
      button.addEventListener('click',()=>{
        const key = button.dataset.sectionToggle||'';
        const card = button.closest('[data-section]');
        const body = card?.querySelector('[data-section-body]');
        if (!body) return;
        const collapsed = !body.hidden;
        body.hidden = collapsed;
        card.classList.toggle('collapsed', collapsed);
        button.setAttribute('aria-expanded', collapsed?'false':'true');
        button.title = collapsed?'Tabelle ausklappen':'Tabelle einklappen';
        const icon = button.querySelector('.table-section-toggle-icon');
        if (icon) icon.textContent = collapsed?'\u25B8':'\u25BE';
        const text = button.querySelector('.table-section-toggle-text');
        if (text) text.textContent = collapsed?'Ausklappen':'Einklappen';
        sectionCollapse.write(key, collapsed);
      });
    });
  }

  function tabHeadingHtml(title, subtitle) {
    return `<section class="card table-section-card tab-heading-card"><div class="table-section-heading"><div><h3>${escapeHtml(title)}</h3><p class="muted">${escapeHtml(subtitle)}</p></div></div></section>`;
  }

  function renderDashboard() {
    setRibbonActions([]);
    const d=state.cache.dashboard || {}; const stats=d.stats || d; const recent=d.recent || [];
    const financeHtml=canViewFinance() ? financeOverviewHtml({headingTitle:'Finanzen',headingSubtitle:'Kaufmännische Übersicht aus Rechnungen, Zahlungen, Gutschriften und Wareneingängen.'}) : '';
    content.innerHTML = `${tabHeadingHtml('Dashboard','Übersicht über offene Vorgänge, Finanzen und letzte Aktivitäten.')}<div class="cards"><div class="card"><h3>Offene Lieferungen</h3><div class="metric">${escapeHtml(stats.open_deliveries ?? 0)}</div></div><div class="card"><h3>Offene Rechnungen</h3><div class="metric">${escapeHtml(stats.open_invoices ?? 0)}</div></div><div class="card"><h3>Überfällig</h3><div class="metric">${escapeHtml(stats.overdue_invoices ?? 0)}</div></div><div class="card"><h3>Archiv</h3><div class="metric">${escapeHtml(stats.archived_documents ?? 0)}</div></div></div>${financeHtml}${tableSectionHtml('dashboardRecent', recent, 'Letzte Aktivitäten', 'Zuletzt geänderte Vorgänge und Stammdaten.', {columns:[['changed_at','Zeit'],['kind','Typ'],['reference','Bezeichnung'],['company','Unternehmen'],['status','Status']]})}`;
    if (financeHtml) wireFinanceTables();
  }
  function renderCompanies(){ const rows=state.cache.companies||[]; const picked=selectedRow('companies',rows); setRibbonActions([has('companies.manage')?{id:'newCompany',label:'Neu',icon:'bi-plus',primary:true,onClick:()=>openCompanyEditor()}:null,{id:'openCompany',label:'Öffnen',icon:'bi-arrow-up-right',disabled:!picked,onClick:()=>openSelected('companies', rows, openCompanyEditor)},has('companies.manage')?{id:'deleteCompany',label:'Löschen',icon:'bi-x-lg',danger:true,disabled:!picked,onClick:()=>deleteSelectedCompany(picked)}:null]); content.innerHTML=tableSectionHtml('companies', rows, 'Unternehmen', 'Kunden, Lieferanten und deren Ansprechpartner verwalten.'); wireTable('companies', rows, openCompanyEditor); }
  function compareProductRows(a,b,sort){
    if(!sort) return String(a.sku||a.article_number||'').localeCompare(String(b.sku||b.article_number||''),'de',{numeric:true});
    const av=a[sort.field]??''; const bv=b[sort.field]??'';
    const na=Number(av); const nb=Number(bv);
    const result=Number.isFinite(na)&&Number.isFinite(nb) ? na-nb : String(av).localeCompare(String(bv),'de',{numeric:true});
    return sort.dir==='desc' ? -result : result;
  }

  function productMatchesSearch(row,search){
    if(!search)return true;
    return (columns.products||[]).some(([field])=>String(row[field]??'').toLowerCase().includes(search));
  }

  function productSearchRelevance(row,search){
    if(!search)return 0;
    const value=part=>String(part??'').toLowerCase().trim();
    const sku=value(row.sku||row.article_number);
    const name=value(row.name);
    if(sku===search)return 0;
    if(sku.startsWith(search))return 1;
    if(sku.includes(search))return 2;
    if(name===search)return 3;
    if(name.startsWith(search))return 4;
    if(name.includes(search))return 5;
    const ownFields=(columns.products||[]).map(([field])=>field).filter(field=>!['sku','name','component_of'].includes(field));
    if(ownFields.some(field=>value(row[field]).includes(search)))return 10;
    // Beziehungen dienen nur als Kontext. Ein Produkt, dessen eigene Nummer
    // passt, muss immer vor einem Produkt stehen, das die Nummer lediglich in
    // "Bestandteil von" trägt.
    if(value(row.component_of).includes(search))return 50;
    return 100;
  }

  function compareProductSearchRows(a,b,search){
    const relevance=productSearchRelevance(a,search)-productSearchRelevance(b,search);
    if(relevance)return relevance;
    const mainRank=row=>Number(row.has_bom||0)?0:((Array.isArray(row.parent_products)&&row.parent_products.length)?2:1);
    return mainRank(a)-mainRank(b)||compareProductRows(a,b,state.sort.products);
  }

  function productHierarchyRows(rows){
    const all=Array.isArray(rows)?rows:[];
    const byId=new Map(all.map(row=>[String(row.id),row]));
    const childIds=new Map();
    all.forEach(row=>{
      childIds.set(String(row.id),(Array.isArray(row.bom_components)?row.bom_components:[])
        .map(item=>String(item.product_id))
        .filter(id=>byId.has(id)));
    });
    const search=String(globalSearch.value||'').toLowerCase().trim();
    const branchMemo=new Map();
    const branchHasMatch=(id,path=new Set())=>{
      const key=String(id);
      if(!search)return true;
      if(branchMemo.has(key))return branchMemo.get(key);
      if(path.has(key))return false;
      const row=byId.get(key);
      if(!row)return false;
      if(productMatchesSearch(row,search)){branchMemo.set(key,true);return true;}
      const next=new Set(path); next.add(key);
      const found=(childIds.get(key)||[]).some(childId=>branchHasMatch(childId,next));
      branchMemo.set(key,found); return found;
    };
    const rootRows=all.filter(row=>!(Array.isArray(row.parent_products)&&row.parent_products.length));
    const roots=(rootRows.length?rootRows:all).filter(row=>branchHasMatch(row.id)).slice().sort((a,b)=>compareProductRows(a,b,state.sort.products));
    const flat=[]; const renderedAtLeastOnce=new Set();
    const childSort=(a,b)=>String(a.sku||a.article_number||'').localeCompare(String(b.sku||b.article_number||''),'de',{numeric:true}) || String(a.name||'').localeCompare(String(b.name||''),'de');
    const visit=(row,depth,path=new Set(),ancestorMatched=false)=>{
      const id=String(row.id); if(path.has(id))return;
      const selfMatches=productMatchesSearch(row,search);
      if(search&&!ancestorMatched&&!selfMatches&&!branchHasMatch(id))return;
      const children=(childIds.get(id)||[]).map(childId=>byId.get(childId)).filter(Boolean).sort(childSort);
      flat.push({row,depth,hasChildren:children.length>0}); renderedAtLeastOnce.add(id);
      const collapsed=!search&&state.productTreeCollapsed.has(id);
      if(collapsed)return;
      const next=new Set(path); next.add(id);
      for(const child of children){
        const childId=String(child.id);
        if(search&&!selfMatches&&!ancestorMatched&&!branchHasMatch(childId))continue;
        visit(child,depth+1,next,ancestorMatched||selfMatches);
      }
    };
    roots.forEach(row=>visit(row,0));
    // Sicherheitsnetz für alte/inkonsistente Daten: Kein Produkt darf in der
    // Hierarchieansicht vollständig verschwinden, auch wenn eine fehlerhafte
    // Beziehung keinen eindeutigen Wurzelknoten mehr zulässt.
    all.filter(row=>!renderedAtLeastOnce.has(String(row.id))&&productMatchesSearch(row,search))
      .sort((a,b)=>compareProductRows(a,b,state.sort.products))
      .forEach(row=>visit(row,0));
    if(search)flat.sort((a,b)=>compareProductSearchRows(a.row,b.row,search));
    return flat;
  }

  function productComponentCell(row){
    const parents=Array.isArray(row.parent_products)?row.parent_products:[];
    if(!parents.length)return '<td class="product-parent-cell"><span class="muted">—</span></td>';
    const names=parents.map(parent=>parent.article_number||parent.sku||parent.number||'').filter(Boolean).join('; ');
    return `<td class="product-parent-cell"><span class="status product-component-badge">Unterprodukt</span><span class="product-parent-list">${escapeHtml(names)}</span></td>`;
  }

  function renderProductTable(rows){
    const search=String(globalSearch.value||'').toLowerCase().trim();
    if(!state.productHierarchyEnabled){
      return renderTable('products',rows,{searchComparator:compareProductSearchRows});
    }
    const resolved=resolveTableColumns('products',columns.products||[]);
    const cols=resolved.visible; const sort=state.sort.products;
    tableRenderContexts.set('products',{rows:rows||[],options:{}});
    const header=cols.map(([field,label])=>`<th data-field="${field}">${escapeHtml(label)}${sort?.field===field?(sort.dir==='desc'?' ↓':' ↑'):''}</th>`).join('');
    const flat=productHierarchyRows(rows);
    const body=flat.map(({row,depth,hasChildren})=>{
      const id=row.id; const cells=cols.map(([field])=>{
        if(field==='name'){
          const collapsed=state.productTreeCollapsed.has(String(id));
          return `<td class="product-name-cell"><div class="product-tree-name" style="--product-tree-depth:${Math.max(0,depth)}"><span class="product-tree-indent"></span>${depth>0?'<span class="product-tree-branch" aria-hidden="true">↳</span>':''}${hasChildren?`<button type="button" class="product-tree-toggle" data-product-tree-toggle="${escapeHtml(id)}" aria-label="${collapsed?'Unterprodukte ausklappen':'Unterprodukte einklappen'}" title="${collapsed?'Unterprodukte ausklappen':'Unterprodukte einklappen'}">${collapsed?'▸':'▾'}</button>`:'<span class="product-tree-toggle-spacer"></span>'}<span>${escapeHtml(row.name||'')}</span></div></td>`;
        }
        if(field==='component_of')return productComponentCell(row);
        return formatCell(field,row[field],row);
      }).join('');
      const directMatch=search&&productMatchesSearch(row,search);
      return `<tr data-id="${escapeHtml(id)}"${directMatch?' data-search-match="1"':''} class="${String(state.selected.products||'')===String(id)?'selected ':''}${depth>0?'product-tree-child':''}" data-tree-depth="${depth}">${cells}</tr>`;
    }).join('');
    return `<div class="table-column-shell product-table-column-shell" data-table-shell="products">${tableColumnMenuHtml('products',resolved.definition)}<div class="table-wrap product-table-wrap hierarchy-enabled"><table data-table="products"><thead><tr>${header}</tr></thead><tbody>${body||`<tr><td colspan="${Math.max(cols.length,1)}" class="empty">Keine Daten</td></tr>`}</tbody></table></div></div>`;
  }

  function toggleProductHierarchy(){
    state.productHierarchyEnabled=!state.productHierarchyEnabled;
    localStorage.setItem('myoffice.productHierarchyEnabled',state.productHierarchyEnabled?'1':'0');
    renderProducts();
  }

  async function deleteSelectedProduct(product){
    if(!product?.id)return toast('Bitte zuerst einen Artikel auswählen.',true);
    const label=[product.sku||product.article_number, product.name].filter(Boolean).join(' · ');
    if(!confirm(`Artikel wirklich löschen?\n\n${label}\n\nDer Artikel wird in den Papierkorb verschoben (Einstellungen → Papierkorb) und ist dort wiederherstellbar oder endgültig löschbar. Solange aktive Belege gebucht sind, ist das Löschen gesperrt.`))return;
    try{
      await api(`/api/v1/products/${product.id}`,{method:'DELETE'});
      state.selected.products=null;
      await Promise.allSettled([loadProducts(),loadStock()]);
      renderActiveTab();
      toast('Artikel gelöscht.');
    }catch(err){toast(err.message,true);}
  }

  async function deleteSelectedCompany(company){
    if(!company?.id)return toast('Bitte zuerst ein Unternehmen auswählen.',true);
    const label=[company.customer_number||company.supplier_number||company.number, company.name].filter(Boolean).join(' · ');
    if(!confirm(`Unternehmen wirklich löschen?\n\n${label}\n\nDas Unternehmen wird in den Papierkorb verschoben (Einstellungen → Papierkorb) und ist dort wiederherstellbar oder endgültig löschbar. Solange aktive Belege gebucht sind, ist das Löschen gesperrt – Aufträge im normalen Archiv hindern das Löschen nicht.`))return;
    try{
      await api(`/api/v1/companies/${company.id}`,{method:'DELETE'});
      state.selected.companies=null;
      await loadCompanies();
      renderActiveTab();
      toast('Unternehmen gelöscht.');
    }catch(err){toast(err.message,true);}
  }

  function wireProductTable(rows){
    wireTable('products',rows,openProductEditor);
    document.querySelectorAll('[data-product-tree-toggle]').forEach(button=>button.addEventListener('click',ev=>{
      ev.preventDefault(); ev.stopPropagation();
      const id=String(button.dataset.productTreeToggle||'');
      if(!id)return;
      if(state.productTreeCollapsed.has(id))state.productTreeCollapsed.delete(id); else state.productTreeCollapsed.add(id);
      renderProducts();
    }));
  }

  function renderProducts(){
    const rows=state.cache.products||[]; const picked=selectedRow('products',rows);
    setRibbonActions([
      has('products.manage')?{id:'newProduct',label:'Neu',icon:'bi-plus',primary:true,onClick:()=>openProductEditor()}:null,
      {id:'openProduct',label:'Öffnen',icon:'bi-arrow-up-right',disabled:!picked,onClick:()=>openSelected('products',rows,openProductEditor)},
      has('products.manage')?{id:'deleteProduct',label:'Löschen',icon:'bi-x-lg',danger:true,disabled:!picked,onClick:()=>deleteSelectedProduct(picked)}:null,
      {id:'toggleProductHierarchy',label:state.productHierarchyEnabled?'Stücklistenansicht aus':'Stücklistenansicht an',icon:'bi-list-ul',active:state.productHierarchyEnabled,onClick:toggleProductHierarchy}
    ]);
    content.innerHTML=`<section class="card table-section-card"><div class="table-section-heading"><div><h3>Produkte</h3><p class="muted">Artikel, Preise, Bestände und Stücklisten verwalten.</p></div></div>${renderProductTable(rows)}</section>`; wireProductTable(rows);
  }
  function renderStock(){ const rows=state.cache.stock||[]; const movements=state.cache.movements||[]; setRibbonActions([
    has('stock.receive','stock.adjust')?{id:'bookStock',label:'Lagerbuchung',icon:'bi-arrow-left-right',primary:true,onClick:openStockBooking}:null,
    has('stock.adjust')?{id:'archiveStockPeriod',label:'Buchungen archivieren',icon:'bi-archive',onClick:openStockPeriodArchive}:null,
    has('stock.view')?{id:'openStockArchive',label:'Lagerarchiv',icon:'bi-archive',onClick:openStockArchiveModal}:null
  ]); content.innerHTML=`${tableSectionHtml('stock', rows, 'Lager', 'Aktuelle Bestände, Reservierungen und Verfügbarkeit.', {collapsible:true})}${tableSectionHtml('movements', movements, 'Bewegungsverlauf', 'Gebuchte Zu- und Abgänge des Lagerbestands.')}`; wireTable('stock', rows); wireTable('movements', movements); }

  async function openStockPeriodArchive(){
    const todayIso=today();
    openModal('Lagerbuchungen archivieren', `<form id="stockArchiveForm" class="form-grid"><p class="muted">Alle Lagerbuchungen des gewählten Zeitraums werden aus dem Bewegungsverlauf auf der Lagerseite ausgeblendet und ins Lagerarchiv auf der Archiv-Seite verschoben. Bestände und Buchungswerte bleiben unverändert.</p><div class="grid-2"><label>Von<input type="date" name="period_from" value="${escapeHtml(todayIso.slice(0,8)+'01')}" required></label><label>Bis<input type="date" name="period_to" value="${escapeHtml(todayIso)}" required></label></div><div class="modal-actions"><button type="button" class="button" id="cancelModal">Abbrechen</button><button class="button primary" type="submit">Archivieren</button></div></form>`);
    $('cancelModal').onclick=closeModal;
    const form=$('stockArchiveForm');
    form.onsubmit=async ev=>{
      ev.preventDefault();
      const fd=new FormData(form);
      const periodFrom=String(fd.get('period_from')||''); const periodTo=String(fd.get('period_to')||'');
      if(!periodFrom||!periodTo)return toast('Bitte Von- und Bis-Datum angeben.',true);
      if(periodTo<periodFrom)return toast('Das Bis-Datum darf nicht vor dem Von-Datum liegen.',true);
      if(!confirm(`Alle Lagerbuchungen von ${periodFrom} bis ${periodTo} wirklich ins Lagerarchiv verschieben?`))return;
      try{
        const d=await api('/api/v1/stock/movements/archive',{method:'POST',body:JSON.stringify({period_from:periodFrom,period_to:periodTo})});
        closeModal();
        state.cache.stockArchive=null;
        await loadStockMovements();
        renderActiveTab();
        toast(`${d.archived||0} Lagerbuchung(en) ins Lagerarchiv verschoben.`);
      }catch(err){toast(err.message,true);}
    };
  }

  async function loadStockArchive(){ const d=await api('/api/v1/stock/archive'); state.cache.stockArchive=d.movements||[]; return d; }

  function stockArchiveActionsHtml(){
    return `<div class="modal-actions"><button type="button" class="button" id="closeStockArchive">Abbrechen</button>${has('stock.adjust')?'<button type="button" class="button" id="stockArchiveEternal" disabled>Ins Ewigkeitsarchiv</button>':''}</div>`;
  }

  function stockArchiveMonthLabel(key){
    const m=/^(\d{4})-(\d{2})$/.exec(String(key||''));
    if(!m) return String(key||'');
    const names=['Januar','Februar','März','April','Mai','Juni','Juli','August','September','Oktober','November','Dezember'];
    return `${names[Number(m[2])-1]||m[2]} ${m[1]}`;
  }

  function stockArchiveMonthlySummaryHtml(rows){
    const buckets=new Map();
    (rows||[]).forEach(row=>{
      const raw=String(row.created_at||'').trim();
      const month=/^(\d{4})-(\d{2})/.exec(raw);
      if(!month) return;
      const key=`${month[1]}-${month[2]}`;
      const value=Number(row.movement_value)||0;
      const bucket=buckets.get(key)||{key,count:0,incoming:0,outgoing:0,value:0};
      bucket.count+=1;
      const qty=Number(row.quantity)||0;
      if(qty>0) bucket.incoming+=1; else if(qty<0) bucket.outgoing+=1;
      bucket.value+=value;
      buckets.set(key,bucket);
    });
    if(!buckets.size) return `<div class="archive-month-summary small-empty muted">Noch keine archivierten Buchungen für eine Monatsauswertung.</div>`;
    const list=[...buckets.values()].sort((a,b)=>a.key.localeCompare(b.key));
    const maxValue=Math.max(...list.map(b=>Math.abs(b.value)),0);
    const totalValue=list.reduce((sum,b)=>sum+b.value,0);
    const bars=list.map(b=>{
      const ratio=maxValue?Math.abs(b.value)/maxValue:0;
      const height=Math.max(4,Math.round(ratio*100));
      return `<div class="archive-month-col" title="${escapeHtml(stockArchiveMonthLabel(b.key))}: ${escapeHtml(fmtMoney(b.value))}"><div class="archive-month-bar" style="height:${height}%"></div><span class="archive-month-tick">${escapeHtml(String(b.key).slice(5))}</span></div>`;
    });
    const perRow=12;
    const chart=[...Array(Math.ceil(bars.length/perRow))].map((_,i)=>`<div class="archive-month-chart-row">${bars.slice(i*perRow,(i+1)*perRow).join('')}</div>`).join('');
    const tableRows=list.map(b=>`<tr><td>${escapeHtml(stockArchiveMonthLabel(b.key))}</td><td class="num">${b.count}</td><td class="num">${b.incoming}</td><td class="num">${b.outgoing}</td><td class="num ${b.value<0?'negative':''}">${escapeHtml(fmtMoney(b.value))}</td></tr>`).join('');
    return `<div class="archive-month-summary"><div class="archive-month-head"><h4>Monatssummen der Buchungswerte</h4><span class="muted">Summe ${escapeHtml(fmtMoney(totalValue))} über ${list.length} Monat${list.length>1?'e':''}</span></div><div class="archive-month-chart">${chart}</div><div class="archive-month-table-wrap"><table class="archive-month-table"><thead><tr><th>Monat</th><th class="num">Buchungen</th><th class="num">Zugänge</th><th class="num">Abgänge</th><th class="num">Buchungswert</th></tr></thead><tbody>${tableRows}</tbody></table></div></div>`;
  }

  function stockArchiveSelectionHint(){
    return `<div class="table-selection-hint" id="stockArchiveSelectionHint"><span class="muted">Klick wählt eine Buchung · Strg/Cmd-Klick nimmt einzelne hinzu oder entfernt sie · Shift-Klick markiert einen Bereich.</span><span class="table-selection-count" id="stockArchiveSelectionCount"></span></div>`;
  }

  async function openStockArchiveModal(){
    try{
      if(!state.cache.stockArchive) await loadStockArchive();
      const rows=state.cache.stockArchive||[];
      state.selected.stockArchive=null; delete state.selectedMany.stockArchive; delete state.selectedAnchor.stockArchive;
      openModal('Lagerarchiv', `<section class="card table-section-card"><div class="table-section-heading"><div><h3>Lagerarchiv</h3><p class="muted">Archivierte Lagerbuchungen. Du kannst sie ins Ewigkeitsarchiv verschieben oder auf der Archiv-Seite zurück zur Lagerseite holen.</p></div></div>${stockArchiveMonthlySummaryHtml(rows)}${stockArchiveSelectionHint()}${renderTable('stockArchive',rows,{localTable:true,multiSelect:true})}</section>${stockArchiveActionsHtml()}`, {maximized:true});
      const updateButtons=()=>{
        const picked=selectedRows('stockArchive',rows);
        const canManage=has('stock.adjust');
        const eternalBtn=$('stockArchiveEternal');
        if(eternalBtn){
          eternalBtn.disabled=!picked.length||!canManage;
          const labelHost=eternalBtn.querySelector('.button-text')||eternalBtn;
          const baseLabel=eternalBtn.dataset.baseLabel||(eternalBtn.dataset.baseLabel=labelHost.textContent.trim());
          setModalActionButtonLabel(eternalBtn, picked.length>1 ? `${picked.length} Buchungen ins Ewigkeitsarchiv` : baseLabel);
        }
        const count=$('stockArchiveSelectionCount');
        if(count) count.textContent=picked.length?`${picked.length} Buchung${picked.length>1?'en':''} ausgewählt`:'';
      };
      wireTable('stockArchive',rows,null,{localTable:true,multiSelect:true,onSelectionChange:updateButtons});
      updateButtons();
      $('stockArchiveEternal')?.addEventListener('click',()=>stockArchiveEternalSelected(rows));
      $('closeStockArchive')?.addEventListener('click',closeModal);
    }catch(err){toast(err.message,true);}
  }

  async function stockArchiveReturnSelected(rows){
    const row=selectedRow('stockArchive',rows);
    if(!row)return toast('Bitte zuerst eine Lagerbuchung auswählen.',true);
    if(!has('stock.adjust'))return toast('Du hast keine Berechtigung zur Lagerverwaltung.',true);
    if(!confirm(`Lagerbuchung ${row.article_number||''} (${row.movement_type||''}, ${row.created_at||''}) zurück zur Lagerseite verschieben?`))return;
    try{
      await api('/api/v1/stock/archive/return',{method:'POST',body:JSON.stringify({entry_id:row.entry_id})});
      delete state.selected.stockArchive;
      state.cache.stockArchive=null;
      await loadStockArchive();
      await loadStockMovements();
      toast('Lagerbuchung wurde zurück zur Lagerseite verschoben.');
      await openStockArchiveModal();
      if(state.activeTab==='stock')renderActiveTab();
    }catch(err){toast(err.message,true);}
  }

  async function stockArchiveEternalSelected(rows){
    const picked=selectedRows('stockArchive',rows);
    if(!picked.length)return toast('Bitte zuerst eine Lagerbuchung auswählen.',true);
    if(!has('stock.adjust'))return toast('Du hast keine Berechtigung zur Lagerverwaltung.',true);
    const question=picked.length===1
      ? `Lagerbuchung ${picked[0].article_number||''} wirklich ins Ewigkeitsarchiv verschieben? Der Eintrag bleibt geschützt und kann bei Bedarf zurückgeholt werden.`
      : `${picked.length} Lagerbuchungen wirklich ins Ewigkeitsarchiv verschieben? Die Einträge bleiben geschützt und können bei Bedarf zurückgeholt werden.`;
    if(!confirm(question))return;
    const btn=$('stockArchiveEternal');
    if(btn) btn.disabled=true;
    try{
      const result=await api('/api/v1/stock/archive/eternal',{method:'POST',body:JSON.stringify({entry_ids:picked.map(r=>r.entry_id)})});
      const moved=(result.moved||[]).length;
      const failed=result.failed||[];
      delete state.selected.stockArchive; delete state.selectedMany.stockArchive; delete state.selectedAnchor.stockArchive;
      state.cache.stockArchive=null;
      await loadStockArchive();
      if(failed.length) toast(`${moved} verschoben, ${failed.length} fehlgeschlagen: ${failed[0].error}`,true);
      else toast(moved===1?'Lagerbuchung wurde ins Ewigkeitsarchiv verschoben.':`${moved} Lagerbuchungen wurden ins Ewigkeitsarchiv verschoben.`);
      await openStockArchiveModal();
    }catch(err){toast(err.message,true);}
  }

  async function stockArchiveReturnFromEternalSelected(rows){
    const row=selectedRow('eternalArchive',rows);
    if(!row)return toast('Bitte zuerst eine Lagerbuchung auswählen.',true);
    if(!has('stock.adjust'))return toast('Du hast keine Berechtigung zur Lagerverwaltung.',true);
    if(!confirm(`Lagerbuchung ${row.number||''} aus dem Ewigkeitsarchiv zurück ins Lagerarchiv holen?`))return;
    try{
      await api('/api/v1/eternal-archive/restore',{method:'POST',body:JSON.stringify({entry_id:row.entry_id})});
      delete state.selected.eternalArchive;
      delete state.selected.stockArchive;
      await Promise.allSettled([loadStockArchive(),loadEternalArchive()]);
      toast('Lagerbuchung wurde aus dem Ewigkeitsarchiv ins Lagerarchiv zurückgeholt.');
      if(state.activeTab==='archive'||state.activeTab==='settings')renderActiveTab();
    }catch(err){toast(err.message,true);}
  }
  function contractLinkValue(value){
    if(value===null||value===undefined||value==='')return '–';
    if(Array.isArray(value))return value.map(contractLinkValue).join(' · ');
    if(/^\d{4}-\d{2}-\d{2}/.test(String(value)))return fmtDateCell(value);
    return String(value);
  }
  async function openContractLinkEditor(order){
    if(!order?.id)return toast('Bitte zuerst einen Auftrag auswählen.',true);
    try{
      await loadContracts();
      const contracts=(state.cache.contracts||[]).filter(contract=>
        String(contract.company_id)===String(order.company_id)&&
        String(contract.status||'')!=='Storniert'&&
        (!contract.valid_from||String(order.order_date||'').slice(0,10)>=String(contract.valid_from).slice(0,10))&&
        (!contract.valid_until||String(order.order_date||'').slice(0,10)<=String(contract.valid_until).slice(0,10))
      );
      if(!contracts.length)return toast('Für diesen Kunden und das Auftragsdatum ist kein passender Rahmenvertrag vorhanden.',true);
      openModal(`Auftrag ${escapeHtml(order.number||'')} zuordnen`,`<form id="contractLinkForm" class="form-grid"><p class="muted">Der Auftrag wird als Einzelabruf mit einer Auftragsbestätigung im Rahmenvertrag angezeigt. Vorhandene Anhänge erscheinen dort als zugeordnete Zusatzinformationen und können beim Lösen der Zuordnung zurückkehren.</p><label>Rahmenvertrag<select name="contract_id" required><option value="">Bitte auswählen</option>${contracts.map(contract=>`<option value="${escapeHtml(contract.id)}">${escapeHtml(contract.number||'Rahmenvertrag')} · ${escapeHtml(contract.company||'')}</option>`).join('')}</select></label><div id="contractLinkPreview"></div><p class="user-form-error hidden" role="alert"></p><div class="modal-actions"><button type="button" class="button" id="cancelContractLink">Abbrechen</button><button type="submit" class="button primary" id="confirmContractLink" disabled>Zuordnen</button></div></form>`,{wide:true});
      const form=$('contractLinkForm'), preview=$('contractLinkPreview'), submit=$('confirmContractLink');
      $('cancelContractLink').onclick=closeModal;
      let currentPreview=null;
      form.contract_id.addEventListener('change',async()=>{
        currentPreview=null;submit.disabled=true;preview.innerHTML='';
        if(!form.contract_id.value)return;
        const selectedId=form.contract_id.value;
        preview.innerHTML='<p class="muted">Positionen und Vorlagen werden geprüft …</p>';
        try{
          const data=await api(`/api/v1/orders/${order.id}/contract-link-preview?contract_id=${encodeURIComponent(selectedId)}`);
          if(form.contract_id.value!==selectedId)return;
          currentPreview=data;
          const options=(data.contract_items||[]).map(item=>
            `<option value="${escapeHtml(item.id)}">${escapeHtml(item.article_number||item.description||'Position')} · verfügbar ${escapeHtml(toNum(item.available,0).toLocaleString('de-DE'))}</option>`
          ).join('');
          const itemFields=(data.items||[]).map(item=>
            `<label>${escapeHtml(item.article_number||item.description||'Auftragsposition')} · ${escapeHtml(toNum(item.quantity,0).toLocaleString('de-DE'))} ${escapeHtml(unitLabel(item.unit))}<select data-contract-item="${escapeHtml(item.id)}" required><option value="">Vertragsposition wählen</option>${options}</select></label>`
          ).join('');
          const conflictFields=(data.conflicts||[]).map(conflict=>{
            const key=`${conflict.document_id}:${conflict.group}`;
            return `<div class="contract-template-conflict"><b>${escapeHtml(conflict.document_number)} · ${escapeHtml(conflict.label)}</b><div class="grid-2"><div><small>Bisherige AB</small><p>${escapeHtml(contractLinkValue(conflict.existing))}</p></div><div><small>Rahmenvertrag</small><p>${escapeHtml(contractLinkValue(conflict.contract))}</p></div></div><label>Übernahme<select data-template-choice="${escapeHtml(key)}" required><option value="">Bitte entscheiden</option><option value="keep">Bisherige AB beibehalten</option><option value="contract">Vorgaben des Rahmenvertrags übernehmen</option></select></label></div>`;
          }).join('');
          preview.innerHTML=`<section class="editor-section"><h3>Positionen zuordnen</h3><p class="muted">Jede Auftragsposition muss einer Position des Rahmenvertrags entsprechen.</p><div class="form-grid">${itemFields}</div></section>${conflictFields?`<section class="editor-section"><h3>Vorlagenkonflikte</h3><p class="muted">Entscheide für jede Abweichung, welche Texte oder Bedingungen gelten sollen. Abbrechen übernimmt nichts.</p><div class="form-grid">${conflictFields}</div></section>`:''}`;
          preview.querySelectorAll('[data-contract-item]').forEach(select=>{
            const item=data.items.find(item=>String(item.id)===select.dataset.contractItem);
            select.value=item?.suggested_contract_item_id?String(item.suggested_contract_item_id):'';
          });
          submit.disabled=false;
        }catch(err){preview.innerHTML=`<p class="user-form-error">${escapeHtml(err.message||String(err))}</p>`;}
      });
      form.onsubmit=async event=>{
        event.preventDefault();
        if(!currentPreview)return;
        const item_links=Object.fromEntries([...preview.querySelectorAll('[data-contract-item]')].map(select=>[select.dataset.contractItem,select.value]));
        const template_choices=Object.fromEntries([...preview.querySelectorAll('[data-template-choice]')].map(select=>[select.dataset.templateChoice,select.value]));
        submit.disabled=true;
        try{
          const result=await api(`/api/v1/orders/${order.id}/contract-link`,{method:'POST',body:JSON.stringify({contract_id:Number(form.contract_id.value),item_links,template_choices})});
          closeModal();
          await Promise.allSettled([loadOrders(),loadContracts(),loadArchive()]);
          renderActiveTab();
          toast('Auftrag und Auftragsbestätigung sind dem Rahmenvertrag zugeordnet.');
          if(!currentPreview.confirmations?.length&&result.confirmation_id)await openDocumentEditor('Auftragsbestätigung',result.confirmation_id);
        }catch(err){
          const feedback=form.querySelector('.user-form-error');
          if(feedback){feedback.textContent=err.message||String(err);feedback.classList.remove('hidden');}
          else toast(err.message||String(err),true);
          submit.disabled=false;
        }
      };
    }catch(err){toast(err.message||String(err),true);}
  }
  async function unlinkContractOrder(order){
    if(!order?.id||!order.contract_id)return;
    if(!confirm(`Zuordnung von ${order.number||'diesem Auftrag'} zum Rahmenvertrag lösen? Die zugeordneten Anhänge kehren zum Auftrag beziehungsweise zu dessen Auftragsbestätigung zurück.`))return;
    try{
      await api(`/api/v1/orders/${order.id}/contract-unlink`,{method:'POST',body:'{}'});
      await Promise.allSettled([loadOrders(),loadContracts(),loadArchive()]);
      state.selectedContractDocument=null;
      renderActiveTab();
      toast('Zuordnung gelöst. Anhänge wurden zurückgegeben.');
    }catch(err){toast(err.message||String(err),true);}
  }
  function renderOrders(){
    const rows=state.cache.orders||[];
    const picked=selectedRow('orders',rows);
    const selectedDocument=state.contractHierarchyEnabled ? contractSelectedDocument() : null;
    setRibbonActions([
      has('orders.manage') ? {id:'newOrder',label:'Neuer Auftrag',icon:'bi-plus',primary:true,onClick:()=>openOrderEditor()} : null,
      {id:'openOrder',label:'Öffnen',icon:'bi-arrow-up-right',disabled:!picked&&!selectedDocument,onClick:()=>selectedDocument?openDocumentEditor(selectedDocument.doc_type,selectedDocument.id):openSelected('orders',rows,openOrder)},
      has('orders.manage') ? {id:'orderConfirmation',label:'Auftragsbestätigung',icon:'bi-file-earmark-text',disabled:!picked,onClick:()=>createOrderConfirmation(picked)} : null,
      has('orders.manage') && picked && picked.order_type!=='Rahmenvertrag'
        ? {id:'assignOrderContract',label:picked.contract_id?'Zuordnung lösen':'Rahmenvertrag zuordnen',icon:'bi-diagram-3',onClick:()=>picked.contract_id?unlinkContractOrder(picked):openContractLinkEditor(picked)}
        : null,
      has('orders.manage') ? {id:'orderDelivery',label:'Lieferschein',icon:'bi-truck',disabled:!picked||picked.order_type==='Rahmenvertrag'||String(picked.status||'').startsWith('Erfüllt')||String(picked.status||'').startsWith('Storniert'),onClick:()=>openOrderDeliveryPicker(picked)} : null,
      has('orders.manage') ? {id:'cancelOrderRibbon',label:'Stornieren',icon:'bi-x-lg',disabled:!picked||picked.status==='Erfüllt'||picked.status==='Storniert'||toNum(picked.quantity_delivered,0)>0,onClick:()=>cancelSelectedOrder(picked)} : null,
      {id:'toggleContractHierarchy',label:state.contractHierarchyEnabled?'Zuordnungsansicht aus':'Zuordnungsansicht an',icon:'bi-list-ul',active:state.contractHierarchyEnabled,onClick:toggleContractHierarchy}
    ]);
    if(state.contractHierarchyEnabled){
      content.innerHTML=contractHierarchySectionHtml(rows,state.cache.contracts||[]);
      wireContractHierarchy(rows);
    }else{
      content.innerHTML=tableSectionHtml('orders',rows,'Aufträge','Kundenaufträge, Rahmenaufträge und den aktuellen Erfüllungsstand verwalten.',{collapsible:true});
      wireTable('orders',rows,openOrder);
    }
  }
  function renderPurchases(){
    const rows=state.cache.purchases||[]; const picked=selectedRow('purchases',rows);
    const canReceive=has('purchasing.receive');
    setRibbonActions([
      has('purchasing.manage') ? {id:'newPurchase',label:'Neue Bestellung',icon:'bi-plus',primary:true,onClick:()=>openPurchaseEditor()} : null,
      {id:'openPurchase',label:'Öffnen',icon:'bi-arrow-up-right',disabled:!picked,onClick:()=>openPurchaseEditor(picked)},
      has('purchasing.manage') ? {id:'purchaseProposal',label:'Bestellvorschlag',icon:'bi-lightning-charge',onClick:openPurchaseProposal} : null,
      canReceive ? {id:'receivePurchase',label:'Wareneingang',icon:'bi-arrow-down-right',disabled:!picked||picked.status==='Vollständig geliefert'||picked.status==='Storniert',onClick:()=>openPurchaseReceive(picked)} : null,
      has('purchasing.manage') ? {id:'purchaseDeliveryNote',label:'Lieferschein',icon:'bi-truck',disabled:!picked||!picked.order_id||picked.status!=='Vollständig geliefert',onClick:()=>createPurchaseDeliveryNote(picked)} : null,
      has('purchasing.manage') ? {id:'cancelPurchase',label:'Stornieren',icon:'bi-x-lg',disabled:!picked||toNum(picked.quantity_received,0)>0||picked.status==='Storniert',onClick:()=>cancelSelectedPurchase(picked)} : null
    ], 'Bestellungen');
    content.innerHTML=tableSectionHtml('purchases', rows, 'Bestellungen', 'Bestellungen bei Lieferanten verwalten, Wareneingänge buchen und verknüpfte Aufträge beliefern.'); wireTable('purchases',rows,openPurchaseEditor);
  }
  // Einkaufspreis-Bündelung: in Eingabe und Anzeige darf der Preis für mehrere
  // Einheiten stehen (520 für "520 je1000 kg"). Gespeichert und weitergereicht
  // wird immer der Preis je Einheit - alle Verbraucher rechnen damit.
  const PRICE_BASIS_STEPS=[1,10,100,1000];
  const MASS_UNIT_TO_KG={kg:1,kilogram:1,kilogramm:1,kilograms:1,t:1000,tonne:1000,ton:1000,g:0.001,gram:0.001,gramm:0.001,mg:0.000001,milligram:0.000001,milligramm:0.000001};
  const priceBasisOf=item=>Math.max(1e-9,toNum(item?.price_basis ?? item?.purchase_price_qty,1)||1);
  const massUnitScale=unit=>MASS_UNIT_TO_KG[String(unit||'').trim().toLowerCase()]||0;
  const priceBasisLabel=(basis,unit='')=>{
    const unitText=String(unit||'').trim(); const scale=massUnitScale(unitText);
    if(scale){
      const kg=basis*scale;
      if(kg<1)return `pro ${(kg*1000).toLocaleString('de-DE',{maximumFractionDigits:3})} g`;
      if(kg>=1000)return `pro ${(kg/1000).toLocaleString('de-DE',{maximumFractionDigits:3})} t`;
      return `pro ${kg.toLocaleString('de-DE',{maximumFractionDigits:3})} kg`;
    }
    return `pro ${basis.toLocaleString('de-DE')}${unitText?` ${unitText}`:''}`;
  };
  const priceBasisChoices=unit=>{
    const scale=massUnitScale(unit);
    if(!scale)return [...PRICE_BASIS_STEPS];
    // For a tonne product, show price per tonne, 100 kg and 10 kg etc.
    // The selected bundle is stored as a fraction/multiple of the product unit.
    return [0.001,0.01,0.1,1,10,100,1000].map(kg=>kg/scale).reverse();
  };
  const priceBasisOptionsHtml=(basis,unit='')=>{
    const steps=priceBasisChoices(unit);
    if(!steps.some(b=>Math.abs(b-basis)<1e-9)) steps.push(basis);
    return steps.map(b=>`<option value="${b}"${Math.abs(b-basis)<1e-9?' selected':''}>${escapeHtml(priceBasisLabel(b,unit))}</option>`).join('');
  };
  const purchaseItemTaxRate=item=>{
    if(item?.tax_rate!==undefined&&item?.tax_rate!==null&&item?.tax_rate!=='')return toNum(item.tax_rate,0);
    const product=(state.products||[]).find(p=>String(p.id)===String(item?.product_id||''));
    return product&&product.tax_rate!==undefined&&product.tax_rate!==null&&product.tax_rate!==''?toNum(product.tax_rate,0):null;
  };
  function purchaseItemRowHtml(item,idx,readonly=false){
    const basis=priceBasisOf(item);
    const candidates=(state.products||[]).filter(p=>p.status==='active'||String(item.product_id||'')===String(p.id));
    let productOptions=`<option value="">Freie Position</option>`+candidates.map(p=>`<option value="${p.id}" ${String(item.product_id||'')===String(p.id)?'selected':''}>${escapeHtml(p.sku)} · ${escapeHtml(p.name)}</option>`).join('');
    if(item.product_id&&!candidates.some(p=>String(p.id)===String(item.product_id))) productOptions+=`<option value="${escapeHtml(item.product_id)}" selected>${escapeHtml(item.article_number||'Produkt')} · ${escapeHtml(item.product_name||'')}</option>`;
    const taxSelectHtml=item.__taxExempt?'':`<select name="tax_rate" class="item-tax" ${readonly?'disabled':''} aria-label="Steuersatz">${documentTaxOptionsHtml(purchaseItemTaxRate(item)??19)}</select>`;
    return `<div class="purchase-item-row" data-idx="${idx}"><select name="product_id" ${readonly?'disabled':''}>${productOptions}</select><input name="description" value="${escapeHtml(item.description||'')}" placeholder="Beschreibung" ${readonly?'disabled':''}><input name="quantity" type="number" min="0" step="any" value="${escapeHtml(item.quantity??1)}" ${readonly?'disabled':''}><select name="unit" ${readonly?'disabled':''}>${documentUnitOptionsHtml(item.unit||'')}</select><div class="item-price-field purchase-price-field"><input name="unit_price" class="item-price" inputmode="decimal" title="Einkaufspreis" value="${escapeHtml(fmtMoneyInput(toNum(item.unit_price,0)*basis))}" ${readonly?'disabled':''} aria-label="Einkaufspreis"><span class="item-price-currency" 
           aria-hidden="true">&euro;</span><select name="price_basis" class="price-basis-select" ${readonly?'disabled':''} aria-label="Einkaufspreis gilt für Menge">${priceBasisOptionsHtml(basis,item.unit)}</select></div>${taxSelectHtml}<button type="button" class="button danger 
           removePurchaseItem" ${readonly?'disabled':''}>×</button></div>`;
  }
  function purchaseReceiptPreviewHtml(po,receipt){
    const logoHtml=documentLogoHtml();
    const rows=(receipt.items||[]).map((item,idx)=>{
      const original=toNum(item.original_quantity,0); const effective=toNum(item.quantity,0); const delta=effective-original;
      return `<tr><td>${idx+1}</td><td>${escapeHtml(item.article_number||'')}</td><td>${escapeHtml(item.description||'Position')}</td><td class="right">${escapeHtml(original.toLocaleString('de-DE'))}</td><td class="right">${delta?`${delta>0?'+':''}${escapeHtml(delta.toLocaleString('de-DE'))}`:'–'}</td><td class="right"><b>${escapeHtml(effective.toLocaleString('de-DE'))}</b></td><td>${escapeHtml(unitLabel(item.unit))}</td></tr>`;
    }).join('');
    const corrections=(receipt.corrections||[]);
    return `<div class="document-pdf-preview-paper internal-document-paper receipt-document-paper">
      <div class="internal-document-head"><div><span class="internal-document-kicker">Interner Lagerbeleg</span><h2 class="preview-doc-title">Wareneingangsbeleg ${escapeHtml(receipt.document_number||'')}</h2><span class="internal-document-status">${receipt.corrected?'Korrigierter Stand':'Gebucht'}</span></div>${logoHtml}</div>
      <div class="internal-document-summary"><section><h3>Bestellung</h3><b>${escapeHtml(po.number||'')}</b><span>${escapeHtml(po.supplier_name||'Lieferant')}</span>${po.order_number?`<span>Auftrag ${escapeHtml(po.order_number)}</span>`:''}</section><section><h3>Wareneingang</h3><dl class="internal-document-facts"><div><dt>Datum</dt><dd>${escapeHtml(fmtDateCell(receipt.received_at)||receipt.received_at||'')}</dd></div><div><dt>Lieferanten-LS</dt><dd>${escapeHtml(receipt.supplier_delivery_note_number||'–')}</dd></div><div><dt>Gebucht von</dt><dd>${escapeHtml(receipt.actor||'–')}</dd></div></dl></section></div>
      <table class="preview-items"><thead><tr><th>Pos.</th><th>Art.</th><th>Beschreibung</th><th class="right">Ursprünglich</th><th class="right">Korrektur</th><th class="right">Aktuell</th><th>Einheit</th></tr></thead><tbody>${rows||'<tr><td colspan="7" class="empty">Keine Positionen</td></tr>'}</tbody></table>
      ${corrections.length?`<section class="internal-correction-history"><h3>Korrekturhistorie</h3>${corrections.map(c=>`<div><b>${escapeHtml(fmtDateCell(c.received_at)||c.received_at||'')}</b><span>${escapeHtml(c.correction_reason||'Korrektur')}</span><small>${(c.items||[]).map(i=>`${toNum(i.quantity,0)>0?'+':''}${escapeHtml(toNum(i.quantity,0).toLocaleString('de-DE'))} ${escapeHtml(unitLabel(i.unit))} ${escapeHtml(i.description||i.article_number||'')}`).join(' · ')}</small></div>`).join('')}</section>`:''}
    </div>`;
  }
  function openPurchaseReceiptDocument(po,receipt){
    openModal(`Wareneingangsbeleg · ${receipt.document_number||po.number}`,`<div class="document-shell receipt-document-view"><div class="document-live-preview">${purchaseReceiptPreviewHtml(po,receipt)}</div><div class="modal-actions no-print"><button type="button" class="button primary" id="closeReceiptDocument">Schließen</button></div></div>`,{wide:true,maximized:true,document:true});
    const view=modalBody.querySelector('.receipt-document-view');
    window.MyOfficePages?.layout(view?.querySelector('.document-pdf-preview-paper'));
    wireLinkedDocumentExport(receipt, 'purchase_receipt', view);
    $('closeReceiptDocument').onclick=()=>openPurchaseEditor({id:po.id});
  }
  function openPurchaseReceiptCorrection(po,receipt){
    const rows=(receipt.items||[]).map(item=>`<div class="purchase-correction-row" data-id="${item.purchase_order_item_id}"><div><b>${escapeHtml(item.article_number||'Freie Position')}</b><span>${escapeHtml(item.description||'')}</span></div><span>${escapeHtml(toNum(item.original_quantity,0).toLocaleString('de-DE'))} ${escapeHtml(unitLabel(item.unit))}</span><span>${escapeHtml(toNum(item.quantity,0).toLocaleString('de-DE'))} ${escapeHtml(unitLabel(item.unit))}</span><input type="number" min="0" step="any" value="${escapeHtml(toNum(item.quantity,0))}" aria-label="Korrigierte Menge"></div>`).join('');
    openModal(`Wareneingang korrigieren · ${receipt.document_number||po.number}`,`<form id="purchaseCorrectionForm" class="form-grid purchase-editor document-shell"><div class="paper document-form-surface compact-paper"><div class="document-editor-headline"><div><span class="document-editor-kicker">Bestellung ${escapeHtml(po.number||'')}</span><h2 class="document-editor-title">Wareneingang korrigieren</h2><p class="muted">Die Differenz wird automatisch als Lagerkorrektur mit Bezug zu Bestellung und Wareneingang gebucht.</p></div></div><section class="editor-section"><div class="purchase-correction-head"><span>Position</span><span>Ursprünglich gebucht</span><span>Aktueller Stand</span><span>Korrigierter Stand</span></div><div id="purchaseCorrectionRows">${rows}</div></section><section class="editor-section correction-reason-section"><label>Korrekturgrund<textarea name="reason" required placeholder="Warum muss der Wareneingang angepasst werden?"></textarea></label><div class="grid-2"><label class="check"><input type="checkbox" name="allow_overdelivery"> Korrigierte Überlieferung bewusst zulassen</label><label class="check"><input type="checkbox" name="keep_final_delivery"> Bestellung trotz offener Restmenge als endgeliefert behandeln</label></div></section></div><div class="modal-actions document-editor-actions no-print"><div class="document-action-group document-action-right"><button type="button" class="button" id="cancelPurchaseCorrection">Abbrechen</button><button type="submit" class="button primary">Korrektur buchen</button></div></div></form>`,{wide:true,maximized:true,document:true});
    const form=$('purchaseCorrectionForm');
    $('cancelPurchaseCorrection').onclick=()=>openPurchaseEditor({id:po.id});
    form.onsubmit=async ev=>{ev.preventDefault();const items=[...form.querySelectorAll('.purchase-correction-row')].map(row=>({purchase_item_id:Number(row.dataset.id),quantity:toNum(row.querySelector('input[type="number"]').value,0)}));const payload={items,reason:form.reason.value||'',allow_overdelivery:Boolean(form.allow_overdelivery.checked),keep_final_delivery:Boolean(form.keep_final_delivery.checked)};try{await api(`/api/v1/purchases/${po.id}/receipts/${receipt.id}/correct`,{method:'POST',body:JSON.stringify(payload)});await Promise.allSettled([loadPurchases(),loadStock(),loadStockMovements(),loadProducts(),loadPrintCenter()]);toast('Wareneingang korrigiert. Bestand und interner Wareneingangsbeleg wurden aktualisiert.');await openPurchaseEditor({id:po.id});}catch(err){toast(err.message||String(err),true);}};
  }
  async function openPurchaseEditor(row=null){
    try{
      const canManage=has('purchasing.manage');
      if(!row?.id&&!canManage)return toast('Für das Anlegen von Bestellungen fehlt die Berechtigung.',true);
      const jobs=[]; if(!state.companies.length&&has('companies.view'))jobs.push(loadCompanies()); if(!state.products.length&&has('products.view'))jobs.push(loadProducts()); if(!state.units.length)jobs.push(loadUnits()); if(!(state.cache.taxes||[]).length)jobs.push(loadTaxes()); jobs.push(loadPresets()); jobs.push(loadPaymentTerms()); if(!state.cache.orders?.length&&has('orders.view'))jobs.push(loadOrders()); jobs.push(loadDocumentSender()); await Promise.allSettled(jobs);
      const po=row?.id?await (async()=>{ const d=await api(`/api/v1/purchases/${row.id}`); return d.purchase; })():null;
      const readonly=!canManage||po?.status==='Storniert';
      const supplierRows=state.companies.filter(c=>c.is_supplier===true&&(c.status==='active'||String(po?.supplier_id||'')===String(c.id)));
      let supplierOptions=`<option value="">Bitte wählen</option>`+supplierRows.map(c=>`<option value="${c.id}" ${String(po?.supplier_id||'')===String(c.id)?'selected':''}>${escapeHtml(c.name)}</option>`).join('');
      if(po?.supplier_id&&!supplierRows.some(c=>String(c.id)===String(po.supplier_id))) supplierOptions+=`<option value="${escapeHtml(po.supplier_id)}" selected>${escapeHtml(po.supplier_name||'Lieferant')}</option>`;
      const orderRows=(state.cache.orders||[]).filter(o=>o.status!=='Storniert');
      let orderOptions=`<option value="">Keine Verknüpfung</option>`+orderRows.map(o=>`<option value="${o.id}" data-reference="${escapeHtml(o.customer_reference||'')}" ${String(po?.order_id||'')===String(o.id)?'selected':''}>${escapeHtml(o.number)} · ${escapeHtml((o.company||'').slice(0,28))}</option>`).join('');
      if(po?.order_id&&!orderRows.some(o=>String(o.id)===String(po.order_id))) orderOptions+=`<option value="${escapeHtml(po.order_id)}" selected>${escapeHtml(po.order_number||'Auftrag')}</option>`;
      const items=(po?.items||[]).map(i=>Object.assign({},i)); if(!items.length)items.push({id:null,product_id:'',article_number:'',description:'',quantity:1,received_quantity:0,open_quantity:1,unit:'',unit_price:0,tax_rate:19});
      const receiptHistoryHtml=po?.receipts?.length?`<section class="editor-section purchase-receipt-history"><div class="section-title-row"><div><h3>Gebuchte Wareneingänge</h3><p class="muted">Jeder Wareneingang besitzt genau einen internen Beleg. Korrekturen aktualisieren diesen Beleg und bleiben hier protokolliert.</p></div></div>${po.receipts.map(receipt=>`<div class="purchase-receipt-entry${receipt.corrected?' corrected':''}" data-receipt-id="${receipt.id}"><div class="purchase-receipt-main"><div><b>${escapeHtml(receipt.document_number||'Wareneingang')}</b><span>${escapeHtml(receipt.supplier_delivery_note_number||'Ohne Lieferanten-Lieferscheinnummer')}</span></div><span>${escapeHtml(fmtDateCell(receipt.received_at)||receipt.received_at||'')}</span><div class="purchase-receipt-badges">${receipt.final_delivery?'<span class="status">Endlieferung</span>':''}${receipt.corrected?'<span class="status warning">Korrigiert</span>':''}</div></div><small>${(receipt.items||[]).map(item=>`${escapeHtml(toNum(item.quantity,0).toLocaleString('de-DE'))} ${escapeHtml(unitLabel(item.unit))} ${escapeHtml(item.description||item.article_number||'')}`).join(' · ')}</small>${(receipt.corrections||[]).length?`<div class="purchase-correction-log">${receipt.corrections.map(c=>`<span>${escapeHtml(fmtDateCell(c.received_at))}: ${escapeHtml(c.correction_reason||'Korrektur')} (${(c.items||[]).map(i=>`${toNum(i.quantity,0)>0?'+':''}${escapeHtml(toNum(i.quantity,0).toLocaleString('de-DE'))} ${escapeHtml(unitLabel(i.unit))}`).join(', ')})</span>`).join('')}</div>`:''}<div class="purchase-receipt-actions"><button type="button" class="button" data-view-receipt="${receipt.id}">Wareneingangsbeleg</button>${has('purchasing.receive')&&po.status!=='Storniert'?`<button type="button" class="button" data-correct-receipt="${receipt.id}">Wareneingang korrigieren</button>`:''}</div></div>`).join('')}</section>`:'';
      state.purchaseEditorItems=items;
      state.orderEditorType='Auftrag';
      openModal(po?.id?`Bestellung · ${po.number}`:'Neue Bestellung', `<form id="purchaseForm" class="form-grid purchase-editor document-shell"><div class="document-editor-view"><div class="paper document-form-surface"><div class="document-header-shell purchase-header-shell"><div class="document-editor-headline"><div><span class="document-editor-kicker">Belegeditor</span><h2 class="document-editor-title">Bestellung</h2></div></div><div class="document-editor-header-grid"><section class="document-header-panel purchase-recipient-panel"><div class="document-header-section-title">Lieferant</div><label class="document-header-company-field">Unternehmen<select name="supplier_id" ${readonly?'disabled':''}>${supplierOptions}</select></label><div class="purchase-address-fields"><label>Lieferantenadresse<select name="supplier_address_id" ${readonly?'disabled':''}><option value="">Standardadresse</option></select></label><label>Adresszusatz<input type="text" name="address_extra" maxlength="160" placeholder="z. B. Halle 2" value="${escapeHtml(po?.address_extra||'')}" ${readonly?'disabled':''}></label></div></section><section class="document-header-panel purchase-meta-panel"><div class="document-header-section-title">Belegdaten</div><div class="document-header-meta-grid"><label class="document-number-field">Bestellnummer<input name="number" data-auto-number-input value="${escapeHtml(po?.number||'')}" placeholder="Automatisch nach Nummernkreis" ${readonly?'disabled':''}></label><label>Status<input value="${escapeHtml(po?.status||'Offen')}" disabled></label><label>Bestelldatum<input type="date" name="order_date" value="${escapeHtml((po?.order_date||today()).slice(0,10))}" ${readonly?'disabled':''}></label><label>Liefertermin (optional)<input type="date" name="expected_date" value="${escapeHtml((po?.expected_date||'').slice(0,10))}" ${readonly?'disabled':''}></label><label class="purchase-contact-field">Ihr Ansprechpartner<select name="supplier_contact_id" ${readonly?'disabled':''}><option value="">Standardansprechpartner</option></select></label><label class="purchase-order-field">Verknüpfter Auftrag<select name="order_id" ${readonly?'disabled':''}>${orderOptions}</select></label></div></section></div></div><label class="check tax-exempt-check"><input type="checkbox" name="tax_exempt" ${po?.tax_exempt?'checked':''} ${readonly?'disabled':''}> Keine Mehrwertsteuer auf diesem Beleg berechnen (keine Steuer auf dem Beleg anzeigen)</label><section class="editor-section"><h3>Positionen</h3><div class="purchase-item-head"><span>Produkt</span><span>Beschreibung</span><span>Menge</span><span>Einheit</span><span class="purchase-price-head">Einkaufspreis</span><span>Steuer</span><span></span></div><div id="purchaseItems"></div><button type="button" class="button" id="addPurchaseItem" ${readonly?'disabled':''}>Position hinzufügen</button></section><section class="document-conditions-shell purchase-condition-shell"><div class="purchase-conditions-head"><h3>Zahlung und Lieferung</h3><button type="button" class="button" id="applyPurchaseSupplierTerms" ${readonly?'disabled':''}>Lieferantenbedingungen übernehmen</button></div><label class="check no-print document-condition-override"><input type="checkbox" name="override_conditions"> Eigene Bedingungen und Fristen für diese Bestellung</label><div class="purchase-financial-values"><label>Zahlungsziel · Tage<input name="payment_days" type="number" min="0" step="1" value="${escapeHtml(po?.payment_days??'')}" ${readonly?'disabled':''}></label><label>Skonto · %<input name="cash_discount_percent" type="number" min="0" max="100" step="0.001" value="${escapeHtml(po?.cash_discount_percent??'')}" ${readonly?'disabled':''}></label><label>Skontofrist · Tage<input name="cash_discount_days" type="number" min="0" step="1" value="${escapeHtml(po?.cash_discount_days??'')}" ${readonly?'disabled':''}></label></div><div class="document-conditions-editor condition-three-columns"><label class="condition-payment">Zahlungsbedingungen<textarea name="payment_text" ${readonly?'disabled':''}>${escapeHtml(po?.payment_text||'')}</textarea></label><label class="condition-skonto">Skontobedingungen<textarea name="skonto_text" ${readonly?'disabled':''}>${escapeHtml(po?.skonto_text||'')}</textarea></label><label class="condition-delivery">Lieferbedingungen<textarea name="delivery_terms" placeholder="z. B. frei Haus, EXW, Versandart …" ${readonly?'disabled':''}>${escapeHtml(po?.delivery_terms||'')}</textarea></label></div><div class="purchase-template-row"><label class="document-financial-template-label" for="purchasePaymentPreset">Zahlungsvorlage</label>${documentTemplatePickerHtml('payment_text','Bestellung',readonly)}</div></section>${receiptHistoryHtml}<label>Interne Notiz<textarea name="notes" ${readonly?'disabled':''}>${escapeHtml(po?.notes||'')}</textarea></label></div><aside class="document-preview-pane no-print"><div class="section-title-row"><div><h3>PDF-Vorschau</h3><p class="muted">Live-Vorschau im aktuellen Stand.</p></div></div><div id="purchaseLivePreview" class="document-live-preview"></div></aside></div><div class="modal-actions document-editor-actions no-print"><div class="document-action-group document-action-left"><button type="button" class="button" id="togglePurchasePreview">PDF-Vorschau</button></div><div class="document-action-group document-action-right"><button type="button" class="button" id="cancelPurchaseEditor">${readonly?'Schließen':'Abbrechen'}</button>${canManage?`<button type="submit" class="button primary" ${readonly?'disabled':''}>Speichern</button>`:''}</div></div></form>`, {wide:true,maximized:true,document:true});
      const form=$('purchaseForm'); $('cancelPurchaseEditor').onclick=closeModal; enhanceSearchableSelects(form);
      form.dataset.purchaseId=po?.id || '';
      wireLinkedDocumentExport(po, 'purchase', form);
      form.classList.toggle('split-view',state.documentSplitViewEnabled);
      if(state.documentSplitViewEnabled)setModalActionButtonLabel($('togglePurchasePreview'),'PDF groß');
      const purchaseMeta=form.querySelector('.document-header-meta-grid');
      if(purchaseMeta){const label=document.createElement('label');label.className='document-language-field no-print';label.innerHTML=`Belegsprache<select name="language" ${readonly?'disabled':''}><option value="de">Deutsch</option><option value="en">English</option></select>`;purchaseMeta.insertBefore(label,purchaseMeta.children[1]||null);label.querySelector('select').value=String(po?.language||'de')==='en'?'en':'de';}
      wireNumberHintFields(form);
      // Beleg-Vorschau (wie Rechnung/Lieferschein): die Bestellung wird aus den
      // aktuellen Editor-Daten als Druckansicht erzeugt. previewFormCompat
      // stellt die von den gemeinsamen Beleg-Helfern erwartete Struktur bereit.
      let purchaseDesign=po?.document_design||null;
      const previewFormCompat={__documentData:{}, show_user_contact:{checked:true}, footer_text:{value:''}, language:form.language,tax_exempt:form.tax_exempt};
      // Fußzeile wie bei Rechnungen: Standard-Fußtext aus dem Beleg-Preset laden;
      // Platzhalter ({KONTAKTANGABEN}/{BANKDATEN}/{FIRMENANGABEN}) löst documentFooterPreviewHtml
      // über die Absenderdaten aus den Einstellungen auf.
      const syncPurchaseConditionLock=()=>{
        const locked=readonly||!form.__purchaseConditionsReady;
        for(const name of ['payment_text','delivery_terms','skonto_text','payment_days','cash_discount_percent','cash_discount_days']){
          if(form[name])form[name].disabled=locked;
        }
        if(form.override_conditions)form.override_conditions.disabled=locked;
        syncPaymentTemplatePicker(form);
      };
      const customPurchaseTexts=new Set();
      const standardPurchaseText=(name,value)=>{
        const text=String(value||'').trim();
        if(!text)return true;
        return name==='payment_text'
          ? /^(?:Zahlbar innerhalb von \d+ Tagen netto\.?|\d+ Tage netto\.?|Payment within \d+ days net\.?|\d+ days net\.?|Sofort fällig\.?|Sofort zahlbar\.?|Payable immediately\.?)$/i.test(text)
          : /^\d+ (?:Tage|days) [\d.,]+ % (?:Skonto|cash discount)\.?$/i.test(text);
      };
      if(po?.conditions_override){
        for(const name of ['payment_text','skonto_text']){
          if(!standardPurchaseText(name,po[name]))customPurchaseTexts.add(name);
        }
      }
      const updatePurchaseRelativeTexts=()=>{
        const values=form.__selectedPaymentDays||form.__paymentDefaultDays;
        if(!values)return;
        const english=documentLanguage(form)==='en';
        const percent=String(values.discountPercent).replace('.',english?'.':',');
        const generated={
          payment_text:values.paymentDays
            ? (english?`Payment within ${values.paymentDays} days net.`:`Zahlbar innerhalb von ${values.paymentDays} Tagen netto.`)
            : (english?'Payable immediately.':'Sofort fällig.'),
          skonto_text:values.discountPercent>0
            ? (english?`${values.discountDays} days ${percent} % cash discount.`:`${values.discountDays} Tage ${percent} % Skonto.`)
            : ''
        };
        for(const name of ['payment_text','skonto_text']){
          const input=form[name];
          if(!customPurchaseTexts.has(name)&&!/{[A-Z_]+}/i.test(input.value))input.value=generated[name];
        }
      };
      const markPurchaseManual=()=>{if(form.override_conditions)form.override_conditions.checked=true;};
      const syncPurchaseFinancialInputs=values=>{if(!values)return;for(const [field,key] of [['payment_days','paymentDays'],['cash_discount_percent','discountPercent'],['cash_discount_days','discountDays']])if(form[field])form[field].value=String(values[key]??0);};
      let purchaseDefaultsGeneration=0,purchaseTaxTouched=false;form.tax_exempt?.addEventListener('change',()=>{purchaseTaxTouched=true;});
      let purchaseConditionDefaults={payment_text:'',delivery_terms:''}; let purchaseSkontoTextDefault='';
      const applyPurchaseDefaults=async(companyId='',companyChanged=false,options={})=>{
        const liveManual=Boolean(!companyChanged&&form.override_conditions?.checked);const liveTexts=Object.fromEntries(['payment_text','skonto_text','delivery_terms'].map(key=>[key,String(form[key]?.value||'')]));
        const generation=++purchaseDefaultsGeneration;if(companyChanged){form.__selectedPaymentDays=null;customPurchaseTexts.clear();if(!options.preserveTax)purchaseTaxTouched=false;}
        form.__purchaseConditionsReady=false;
        syncPurchaseConditionLock();
        try{
          const query=`/api/v1/document-defaults?doc_type=Bestellung${companyId?`&company_id=${encodeURIComponent(companyId)}`:''}${companyChanged&&!options.keepLanguage?'':`&language=${encodeURIComponent(documentLanguage(form))}`}`;
          const response=await api(query);
          if(!form.isConnected||generation!==purchaseDefaultsGeneration||String(form.supplier_id?.value||'')!==String(companyId))return false;
          const defs=response.defaults||{};
          previewFormCompat.__defaults=defs;
          if(companyChanged&&!options.keepLanguage&&form.language)form.language.value=defs.language==='en'?'en':'de';
          form.__paymentDefaultDays={paymentDays:Math.max(0,Math.trunc(toNum(defs.payment_days,0))),discountDays:Math.max(0,Math.trunc(toNum(defs.cash_discount_days,0))),discountPercent:Math.max(0,toNum(defs.cash_discount_percent,0))};
          if(po?.id&&!companyChanged&&po.payment_days!==null&&po.payment_days!==undefined)form.__paymentDefaultDays={paymentDays:toNum(po.payment_days,0),discountDays:toNum(po.cash_discount_days,0),discountPercent:toNum(po.cash_discount_percent,0)};
          purchaseSkontoTextDefault=String(defs.skonto_text||'');
          purchaseConditionDefaults={payment_text:String(defs.payment_text||''),delivery_terms:String(defs.delivery_terms||'')};
          const keepSnapshot=Boolean(po?.id&&!companyChanged&&po.payment_days!==null&&po.payment_days!==undefined);
          if(keepSnapshot){purchaseConditionDefaults={payment_text:String(po.payment_text||''),delivery_terms:String(po.delivery_terms||'')};purchaseSkontoTextDefault=String(po.skonto_text||'');}
          const explicitOverride=Boolean(liveManual||(!companyChanged&&po?.conditions_override));
          const savedSkontoOverride=Boolean(explicitOverride||(po?.id&&!companyChanged&&String(po.skonto_text||'').trim()&&String(po.skonto_text||'')!==purchaseSkontoTextDefault));
          const savedOverride=Boolean(explicitOverride||(po?.id&&!companyChanged&&['payment_text','delivery_terms'].some(name=>form[name]&&String(po[name]||'').trim()&&String(po[name]||'')!==purchaseConditionDefaults[name])));
          if(form.skonto_text&&!readonly)form.skonto_text.value=liveManual?liveTexts.skonto_text:savedSkontoOverride?String(po?.skonto_text||''):purchaseSkontoTextDefault;
          if(form.override_conditions)form.override_conditions.checked=savedOverride||savedSkontoOverride;
          ['payment_text','delivery_terms'].forEach(name=>{if(form[name]&&!readonly){if(liveManual)form[name].value=liveTexts[name];else if(!savedOverride)form[name].value=purchaseConditionDefaults[name];}});
          previewFormCompat.footer_text={value:String(defs.footer_text||'').trim()};
          if((!po?.id||companyChanged)&&form.tax_exempt&&!purchaseTaxTouched&&!options.preserveTax)form.tax_exempt.checked=Boolean(defs.tax_exempt);
          syncPurchaseFinancialInputs(form.__selectedPaymentDays||form.__paymentDefaultDays);
          $('applyPurchaseSupplierTerms').disabled=readonly||!form.supplier_id?.value;
          form.__purchaseConditionsReady=true;
          syncPurchaseConditionLock();
          renderPurchaseItems();
          updatePurchasePreview();
          return true;
        }catch(error){
          toast(error?.message||'Bestellvorlagen konnten nicht geladen werden.',true);
          return false;
        }
      };
      syncPurchaseConditionLock();
      form.__purchaseDefaultsReady=applyPurchaseDefaults(form.supplier_id?.value||'');
      form.language?.addEventListener('change',()=>{
        form.__purchaseDefaultsReady=applyPurchaseDefaults(form.supplier_id?.value||'',false,{keepLanguage:true,preserveTax:true}).then(ok=>{
          if(ok){
            const defs=previewFormCompat.__defaults||{};
            if(form.intro_text)form.intro_text.value=defs.intro_text||'';
            previewFormCompat.footer_text.value=defs.footer_text||'';
            updatePurchasePreview();
          }
          return ok;
        });
      });
      let supplierAddress=null; let supplierAddresses=[]; let supplierContacts=[]; let supplierAddressId=''; let selectedSupplierContactId=String(po?.supplier_contact_id||'');
      const syncSupplierContactOptions=()=>{
        const select=form.supplier_contact_id; if(!select)return;
        const current=String(select.value||selectedSupplierContactId||'');
        select.innerHTML='<option value="">Standardansprechpartner</option>'+supplierContacts.map(c=>`<option value="${escapeHtml(c.id||'')}" ${String(c.id||'')===current?'selected':''}>${escapeHtml([c.name,c.function].filter(Boolean).join(' · ')||'Ansprechpartner')}</option>`).join('');
      };
      const syncSupplierAddressOptions=()=>{
        const select=form.supplier_address_id;if(!select)return;
        const old=String(select.value||po?.supplier_address_id||'');
        select.innerHTML='<option value="">Standardadresse</option>'+supplierAddresses.map(a=>{
          const desc=[a.company_name||'',a.street||'',cityLine(a.postal_code,a.city)].filter(Boolean).join(' · ');
          return `<option value="${escapeHtml(a.id)}">${escapeHtml(desc)}</option>`;
        }).join('');
        if(supplierAddresses.some(a=>String(a.id)===old))select.value=old;
      };
      const updatePurchasePreview=()=>{
        const box=$('purchaseLivePreview'); if(!box)return;
        const number=String(form.number?.value||'').trim();
        const orderDate=String(form.order_date?.value||today()).slice(0,10);
        const expectedDate=String(form.expected_date?.value||'').slice(0,10);
        const paymentDays=(form.__selectedPaymentDays||form.__paymentDefaultDays)?.paymentDays||0;
        previewFormCompat.created_at={value:orderDate};
        previewFormCompat.due_date={value:addDaysIso(orderDate,paymentDays)};
        previewFormCompat.cash_discount_percent={value:(form.__selectedPaymentDays||form.__paymentDefaultDays)?.discountPercent||0};
        const purchaseSkontoDays=(form.__selectedPaymentDays||form.__paymentDefaultDays)?.discountDays||0;
        previewFormCompat.cash_discount_date={value:purchaseSkontoDays?addDaysIso(orderDate,purchaseSkontoDays):''};
        const supplierName=selectedOptionText(form.supplier_id,'Lieferant noch nicht ausgewählt');
        const sid=form.supplier_id?.value||'';
        if(!sid){ supplierAddress=null; supplierAddresses=[]; supplierContacts=[]; supplierAddressId=''; syncSupplierAddressOptions(); syncSupplierContactOptions(); }
        else if(supplierAddressId!==sid){ supplierAddressId=sid; form.__supplierPreviewReady=companyDetails(sid).then(c=>{ if(!form.isConnected||String(form.supplier_id?.value||'')!==String(sid)||supplierAddressId!==sid)return; supplierAddresses=Array.isArray(c?.addresses)?c.addresses:[]; supplierAddress=c?.billing_address||supplierAddresses[0]||null; supplierContacts=Array.isArray(c?.contacts)?c.contacts:[]; syncSupplierAddressOptions(); syncSupplierContactOptions(); updatePurchasePreview(); }).catch(()=>{ supplierAddress=null; supplierAddresses=[]; supplierContacts=[]; syncSupplierAddressOptions(); syncSupplierContactOptions(); }); }
        const supplierAddr=supplierAddressId===sid?(supplierAddresses.find(a=>String(a.id)===String(form.supplier_address_id?.value||''))||supplierAddress||{}):{};
        const addressLines=[String(supplierAddr.street||'').trim(), String(form.address_extra?.value||'').trim(), cityLine(supplierAddr.postal_code,supplierAddr.city)].filter(Boolean);
        const supplierCountry=String(supplierAddr.country||'').trim();
        if(supplierCountry&&!isDomesticGermanCountry(supplierCountry)) addressLines.push(supplierCountry);
        previewFormCompat.__purchaseGross=items.reduce((n,item)=>n+toNum(item.quantity,0)*toNum(item.unit_price,0)*(1+toNum(item.tax_rate,0)/100),0);
        const note=String(form.notes?.value||'').trim();
        const paymentText=String(form.payment_text?.value||'').trim();
        const deliveryTerms=String(form.delivery_terms?.value||'').trim();
        const purchaseTaxExempt=Boolean(form.tax_exempt?.checked);
        const taxGrouping=previewTaxGrouping(items,purchaseTaxExempt);
        const rows=(items||[]).filter(i=>i.description||i.product_id||toNum(i.quantity,0)).map((item,idx)=>{
          const qty=toNum(item.quantity,0); const price=toNum(item.unit_price,0); const basis=priceBasisOf(item);
          const priceLabel=Math.abs(basis-1)>1e-9?`${fmtMoney(price*basis)} / ${priceBasisLabel(basis,item.unit)}`:fmtMoney(price);
          return `<tr><td>${idx+1}</td><td>${escapeHtml(item.article_number||'')}</td><td>${escapeHtml(item.description||'Position')}</td><td class="right preview-quantity">${escapeHtml(qty.toLocaleString('de-DE'))}</td><td>${escapeHtml(unitLabel(item.unit))}</td><td class="right preview-unit-price">${escapeHtml(priceLabel)}</td>${taxGrouping.mixed?`<td class="right preview-tax">${escapeHtml(previewItemTaxPercent(item,purchaseTaxExempt))}</td>`:''}<td class="right preview-line-total">${fmtMoney(Number(decimalProductCents(qty,price))/100)}</td></tr>`;
        }).join('') || `<tr><td colspan="${taxGrouping.mixed?8:7}" class="empty">Noch keine Positionen</td></tr>`;
        const previewItems=purchaseTaxExempt?items.map(item=>Object.assign({},item,{tax_rate:0})):items;
        const totals=previewTotals(previewItems,previewFormCompat);
        const taxExemptNote=purchaseTaxExempt?senderValue(documentSenderSource(previewFormCompat),'sender/tax_exempt_note'):'';
        const logoHtml=documentLogoHtml();
        const supplierRow=(state.companies||[]).find(c=>String(c.id)===String(sid));
        const factRows=[
          supplierRow?.supplier_number?['Lieferantennr.',supplierRow.supplier_number]:null,
          ['Bestelldatum',fmtDateCell(orderDate)],
          expectedDate?['Liefertermin',fmtDateCell(expectedDate)]:null,
        ].filter(Boolean);
        const supplierContactId=String(form.supplier_contact_id?.value||'');
        const supplierContact=(supplierContactId?supplierContacts.find(c=>String(c.id)===supplierContactId):null)||supplierContacts.find(c=>c.is_default===true||c.is_default===1)||supplierContacts[0]||null;
        const contactDetails=supplierContact?previewContactDetailsHtml([supplierContact.email,String(supplierContact.phone||'').trim()?`Tel. ${supplierContact.phone}`:'']):'';
        const supplierContactHtml=supplierContact?`<div class="preview-customer-contact"><b>${escapeHtml(supplierContact.name||'')}</b>${supplierContact.function?`<span>${escapeHtml(supplierContact.function)}</span>`:''}${contactDetails}</div>`:'';
        const ownContactHtml=documentContactHtml(previewFormCompat);
        const factInfo=`<div class="preview-info-block purchase-preview-info"><dl class="preview-info-facts">${factRows.map(([label,value])=>`<div><dt>${escapeHtml(label)}</dt><dd>${escapeHtml(value)}</dd></div>`).join('')}</dl>${supplierContactHtml?`<section class="preview-info-contacts"><h4>Ihr Ansprechpartner</h4>${supplierContactHtml}</section>`:''}${ownContactHtml?`<section class="preview-info-contacts"><h4>Unser Ansprechpartner</h4>${ownContactHtml}</section>`:''}</div>`;
        box.innerHTML=`<div class="document-pdf-preview-paper purchase-pdf-preview-paper">
          <div class="preview-page-head"><h2 class="preview-doc-title">Bestellung${number?` ${escapeHtml(number)}`:''}</h2>${logoHtml}</div>
          <div class="preview-window-zone purchase-preview-window-zone">
            <div class="preview-window-left">
              ${documentSenderLine(previewFormCompat)}
              <div class="preview-address"><b>${escapeHtml(supplierAddr.company_name||supplierName)}</b>${addressLines.map(line=>`<span>${escapeHtml(line)}</span>`).join('')}</div>
            </div>
            ${factInfo}
          </div>
          <table class="preview-items"><thead><tr><th>Pos.</th><th>Art.</th><th>Beschreibung</th><th class="right preview-quantity">Menge</th><th>Einheit</th><th class="right preview-unit-price">Einzelpreis</th>${taxGrouping.mixed?'<th class="right preview-tax">Steuer %</th>':''}<th class="right preview-line-total">Gesamt</th></tr></thead><tbody>${rows}</tbody></table>
          ${purchaseTaxExempt?`<div class="preview-totals purchase-preview-totals"><div><span>Netto</span><b>${fmtMoney(totals.net)}</b></div><div><span>Gesamt</span><b>${fmtMoney(totals.gross)}</b></div></div>${taxExemptNote?`<div class="preview-tax-exempt-note">${escapeHtml(taxExemptNote)}</div>`:''}`:`<div class="preview-totals purchase-preview-totals"><div><span>Netto</span><b>${fmtMoney(totals.net)}</b></div><div><span>${escapeHtml(taxGrouping.label)}</span><b>${fmtMoney(totals.tax)}</b></div><div><span>Gesamt</span><b>${fmtMoney(totals.gross)}</b></div></div>`}
          ${paymentConditionsForPreview('Bestellung',previewFormCompat,previewItems,form)?`<p class="preview-text preview-condition"><b>Zahlungsbedingungen:</b> ${escapeHtml(paymentConditionsForPreview('Bestellung',previewFormCompat,previewItems,form))}</p>`:''}
          ${deliveryTerms?`<p class="preview-text preview-condition"><b>Lieferbedingungen:</b> ${escapeHtml(deliveryTerms)}</p>`:''}
          ${note?`<p class="preview-text preview-payment no-print"><b>Interne Notiz:</b> ${escapeHtml(note)}</p>`:''}
          ${documentFooterPreviewHtml('Bestellung',previewFormCompat,items)}
        </div>`;
        if(purchaseDesign)box.innerHTML=window.MyOfficeBelegDesign?.apply(box.innerHTML,purchaseDesign)||box.innerHTML;
        window.MyOfficePages?.layout($('purchaseLivePreview')?.firstElementChild);
      };
      ['number','order_date','expected_date','order_id','payment_text','delivery_terms','skonto_text','notes','tax_exempt','address_extra'].forEach(name=>{
        form[name]?.addEventListener('input',updatePurchasePreview);
        form[name]?.addEventListener('change',()=>{ if(name==='tax_exempt') renderPurchaseItems(); else updatePurchasePreview(); });
      });
      form.supplier_id?.addEventListener('input',updatePurchasePreview);
      form.supplier_id?.addEventListener('change',()=>{ selectedSupplierContactId=''; if(form.supplier_contact_id)form.supplier_contact_id.value=''; form.__purchaseDefaultsReady=applyPurchaseDefaults(form.supplier_id?.value||'',true); updatePurchasePreview(); });
      form.supplier_address_id?.addEventListener('change',updatePurchasePreview);
      form.supplier_contact_id?.addEventListener('change',()=>{ selectedSupplierContactId=form.supplier_contact_id.value||''; updatePurchasePreview(); });
      form.override_conditions?.addEventListener('change',()=>{ if(!form.override_conditions.checked){ form.__selectedPaymentDays=null;syncPurchaseFinancialInputs(form.__paymentDefaultDays);['payment_text','delivery_terms'].forEach(name=>{if(form[name])form[name].value=purchaseConditionDefaults[name]||'';}); if(form.skonto_text)form.skonto_text.value=purchaseSkontoTextDefault; } syncPurchaseConditionLock(); updatePurchasePreview(); });
      $('applyPurchaseSupplierTerms').onclick=()=>{form.__purchaseDefaultsReady=applyPurchaseDefaults(form.supplier_id?.value||'',true,{keepLanguage:true,preserveTax:true});};
      for(const name of ['payment_text','skonto_text','delivery_terms']){
        form[name]?.addEventListener('input',()=>{customPurchaseTexts.add(name);markPurchaseManual();});
      }
      for(const name of ['payment_days','cash_discount_percent','cash_discount_days']){
        form[name]?.addEventListener('input',()=>{
          form.__selectedPaymentDays={
            paymentDays:Math.max(0,Math.trunc(toNum(form.payment_days.value,0))),
            discountPercent:Math.max(0,toNum(form.cash_discount_percent.value,0)),
            discountDays:Math.max(0,Math.trunc(toNum(form.cash_discount_days.value,0)))
          };
          markPurchaseManual();
          updatePurchaseRelativeTexts();
          updatePurchasePreview();
        });
      }
      wireDocumentTemplatePickers(form,'Bestellung',readonly,()=>{
        syncPurchaseFinancialInputs(form.__selectedPaymentDays||form.__paymentDefaultDays);
        markPurchaseManual();
        updatePurchaseRelativeTexts();
        updatePurchasePreview();
      });
      $('togglePurchasePreview')?.addEventListener('click',()=>{
        const showing=form.classList.toggle('preview-mode');
        updatePurchasePreview();
        const btn=$('togglePurchasePreview');
        if(btn) setModalActionButtonLabel(btn, showing?(state.documentSplitViewEnabled?'Splitansicht':'Bearbeiten'):(state.documentSplitViewEnabled?'PDF groß':'PDF-Vorschau'));
      });
      const renderPurchaseItems=()=>{
        $('purchaseItems').innerHTML=items.map((it,idx)=>{ it.__taxExempt=Boolean(form.tax_exempt?.checked); return purchaseItemRowHtml(it,idx,readonly); }).join('');
        document.querySelectorAll('.purchase-item-row').forEach(el=>{
          const idx=Number(el.dataset.idx); const item=items[idx];
          el.querySelectorAll('input,select').forEach(input=>{
            const changePriceBasis=()=>{
              const priceInput=el.querySelector('input[name="unit_price"]');
              const enteredPrice=priceInput?toNum(priceInput.value,0):toNum(item.unit_price,0)*priceBasisOf(item);
              item.price_basis=toNum(input.value,1)||1;
              input.dataset.previousBasis=String(item.price_basis);
              item.unit_price=enteredPrice/priceBasisOf(item);
              if(priceInput) priceInput.value=fmtMoneyInput(enteredPrice);
              updatePurchasePreview();
            };
            input.addEventListener('input',()=>{
              if(input.name==='price_basis'){ changePriceBasis(); return; }
              if(input.name==='quantity') item.quantity=toNum(input.value,0);
              else if(input.name==='unit_price'){ item.unit_price=toNum(input.value,0)/priceBasisOf(item); }
              else item[input.name]=input.value;
              if(input.name==='unit'){
                const basisSelect=el.querySelector('select[name="price_basis"]');
                if(basisSelect) basisSelect.innerHTML=priceBasisOptionsHtml(priceBasisOf(item),item.unit);
              }
              if(input.name==='quantity'||input.name==='unit'||input.name==='unit_price'||input.name==='tax_rate') updatePurchasePreview();
              if(input.name==='product_id'){
                const prod=state.products.find(p=>String(p.id)===String(input.value));
                if(prod){ item.product_id=prod.id; item.article_number=prod.sku||''; item.description=prod.description||prod.name||''; item.unit=prod.unit_code||''; item.unit_price=toNum(prod.purchase_price,0); item.price_basis=Math.max(1e-9,toNum(prod.purchase_price_qty,1)||1); item.tax_rate=toNum(prod.tax_rate,0); const basisSelect=el.querySelector('select[name="price_basis"]'); if(basisSelect){ basisSelect.dataset.previousBasis=String(item.price_basis); basisSelect.innerHTML=priceBasisOptionsHtml(item.price_basis,item.unit); } }
                else{ item.product_id=''; item.article_number=''; item.unit_price=0; item.tax_rate=toNum(item.tax_rate,19)||19; }
                renderPurchaseItems();
              }
            });
            input.addEventListener('change',()=>{ if(input.name==='price_basis')changePriceBasis(); });
            input.addEventListener('blur',()=>{ if(input.name==='unit_price'){ input.value=fmtMoneyInput(toNum(item.unit_price,0)*priceBasisOf(item)); } });
          });
          el.querySelector('.removePurchaseItem')?.addEventListener('click',()=>{items.splice(idx,1); if(!items.length)items.push({id:null,quantity:1,received_quantity:0,open_quantity:1,unit:'',unit_price:0,tax_rate:19}); renderPurchaseItems();});
        });
        enhanceSearchableSelects($('purchaseItems'));
        updatePurchasePreview();
      };
      renderPurchaseItems();
      form.querySelectorAll('[data-correct-receipt]').forEach(button=>button.addEventListener('click',()=>{
        const receipt=(po.receipts||[]).find(entry=>String(entry.id)===String(button.dataset.correctReceipt));
        if(receipt)openPurchaseReceiptCorrection(po,receipt);
      }));
      form.querySelectorAll('[data-view-receipt]').forEach(button=>button.addEventListener('click',()=>{
        const receipt=(po.receipts||[]).find(entry=>String(entry.id)===String(button.dataset.viewReceipt));
        if(receipt)openPurchaseReceiptDocument(po,receipt);
      }));
      form.__refreshPurchaseDesign=async()=>{
        const query=new URLSearchParams({doc_type:'Bestellung',...(po?.id?{purchase_id:po.id}:{})});
        const updated=await api('/api/v1/document-design?'+query);
        if(form.isConnected){purchaseDesign=updated.profile;updatePurchasePreview();}
      };
      const designReady=purchaseDesign?Promise.resolve():form.__refreshPurchaseDesign().catch(error=>toast(error.message,true));
      form.__previewReady=Promise.all([form.__purchaseDefaultsReady,form.__supplierPreviewReady,designReady])
        .then(()=>{if(form.isConnected)updatePurchasePreview();});
      $('addPurchaseItem').onclick=()=>{items.push({id:null,product_id:'',article_number:'',description:'',quantity:1,received_quantity:0,open_quantity:1,unit:'',unit_price:0,tax_rate:19});renderPurchaseItems();};
      form.onsubmit=async ev=>{ ev.preventDefault(); if(!canManage)return;
        await form.__purchaseDefaultsReady;
        if(form.supplier_id?.value&&!form.__purchaseConditionsReady)return toast('Die Lieferantenvorgaben konnten nicht geladen werden. Bitte die Bestellung erneut öffnen.',true);
        const numberValue=String(form.number?.value||'').trim(); const manualNumber=Boolean(numberValue);
        const payload={language:documentLanguage(form),number:(manualNumber||po?.id)?numberValue:'',auto_number:!manualNumber&&!po?.id,supplier_id:form.supplier_id.value||null,supplier_address_id:form.supplier_address_id?.value||null,supplier_contact_id:form.supplier_contact_id?.value||null,address_extra:form.address_extra?.value||'',payment_days:(form.__selectedPaymentDays||form.__paymentDefaultDays)?.paymentDays??0,cash_discount_days:(form.__selectedPaymentDays||form.__paymentDefaultDays)?.discountDays??0,cash_discount_percent:(form.__selectedPaymentDays||form.__paymentDefaultDays)?.discountPercent??0,tax_exempt:Boolean(form.tax_exempt?.checked),order_id:form.order_id.value||null,order_date:form.order_date.value||today(),expected_date:form.expected_date.value||null,payment_text:form.payment_text?.value||'',skonto_text:form.skonto_text?.value||'',delivery_terms:form.delivery_terms?.value||'',conditions_override:Boolean(form.override_conditions?.checked),notes:form.notes.value||'',items:items.map(i=>({id:i.id||null,product_id:i.product_id||null,article_number:i.article_number||'',description:i.description||'',quantity:toNum(i.quantity,0),unit:i.unit||'',unit_price:toNum(i.unit_price,0),tax_rate:toNum(i.tax_rate,19),price_basis:priceBasisOf(i)})).filter(i=>i.product_id||i.description)};
        try{ const data=po?.id?await api(`/api/v1/purchases/${po.id}`,{method:'PUT',body:JSON.stringify(payload)}):await api('/api/v1/purchases',{method:'POST',body:JSON.stringify(payload)}); closeModal(); await Promise.allSettled([loadPurchases(),loadStock(),loadStockMovements()]); renderActiveTab(); toast('Bestellung gespeichert.'); if(data.purchase?.id)openPurchaseEditor({id:data.purchase.id}); }catch(err){toast(err.message,true);} };
    }catch(err){toast(err.message||String(err),true);}
  }
  async function openPurchaseReceive(row){
    if(!row?.id)return toast('Bitte zuerst eine Bestellung auswählen.',true);
    try{
      const d=await api(`/api/v1/purchases/${row.id}`); const po=d.purchase;
      if(po.status==='Vollständig geliefert'||po.status==='Storniert')return toast('Für diese Bestellung kann kein Wareneingang mehr gebucht werden.',true);
      const open=(po.items||[]).filter(i=>toNum(i.open_quantity,0)>1e-9);
      if(!open.length)return toast('Für diese Bestellung ist keine Menge mehr offen.',true);
      openModal(`Wareneingang · ${po.number}`, `<div class="form-grid purchase-editor document-shell"><div class="paper document-form-surface"><p class="muted">Trage die tatsächlich angelieferten Mengen ein. Restmengen bleiben offen, außer du kennzeichnest diese Buchung als Endlieferung.</p><div class="purchase-receive-meta"><label>Lieferanten-Lieferscheinnummer<input id="purchaseSupplierDeliveryNote" maxlength="120" placeholder="z. B. LS-4711"></label><label class="check"><input type="checkbox" id="purchaseFinalDelivery"> Bestellung ist mit dieser Buchung endgeliefert</label><label class="check"><input type="checkbox" id="purchaseAllowOverdelivery"> Überlieferung bewusst zulassen</label></div><div class="order-delivery-head"><span>Position</span><span>Beschreibung</span><span>Bestellt</span><span>Erhalten</span><span>Offen</span><span>Jetzt erhalten</span></div><div id="purchaseReceiveRows">${open.map(i=>`<div class="order-delivery-row" data-id="${i.id}" data-open="${escapeHtml(i.open_quantity)}"><b>${escapeHtml(i.article_number||'Freie Position')}</b><span>${escapeHtml(i.description||'')}</span><span>${escapeHtml(toNum(i.quantity,0).toLocaleString('de-DE'))}</span><span>${escapeHtml(toNum(i.received_quantity,0).toLocaleString('de-DE'))}</span><span>${escapeHtml(toNum(i.open_quantity,0).toLocaleString('de-DE'))}</span><input type="number" min="0" max="${escapeHtml(i.open_quantity)}" step="any" value="${escapeHtml(i.open_quantity)}"></div>`).join('')}</div><div class="modal-actions document-editor-actions no-print"><div class="document-action-group document-action-right"><button type="button" class="button" id="cancelPurchaseReceive">Abbrechen</button><button type="button" class="button primary" id="createPurchaseReceive">Wareneingang buchen</button></div></div></div></div>`, {wide:true,maximized:true,document:true});
      $('cancelPurchaseReceive').onclick=closeModal;
      $('purchaseAllowOverdelivery').addEventListener('change',ev=>{ document.querySelectorAll('#purchaseReceiveRows input[type="number"]').forEach(input=>{ if(ev.target.checked)input.removeAttribute('max'); else input.max=input.closest('.order-delivery-row')?.dataset.open||''; }); });
      $('createPurchaseReceive').onclick=async()=>{ const items=[...document.querySelectorAll('#purchaseReceiveRows .order-delivery-row')].map(el=>({purchase_item_id:Number(el.dataset.id),quantity:toNum(el.querySelector('input').value,0)})).filter(i=>i.quantity>0); const finalDelivery=Boolean($('purchaseFinalDelivery')?.checked); if(!items.length&&!finalDelivery)return toast('Bitte mindestens eine Menge eintragen oder die Bestellung als endgeliefert markieren.',true); const payload={items,supplier_delivery_note_number:$('purchaseSupplierDeliveryNote')?.value||'',final_delivery:finalDelivery,allow_overdelivery:Boolean($('purchaseAllowOverdelivery')?.checked)}; try{ const result=await api(`/api/v1/purchases/${po.id}/receive`,{method:'POST',body:JSON.stringify(payload)}); closeModal(); await Promise.allSettled([loadPurchases(),loadStock(),loadStockMovements(),loadProducts()]); renderActiveTab(); if(result.warnings?.length){toast('Wareneingang gebucht. Hinweis: '+result.warnings.join(' | '),true);}else toast('Wareneingang gebucht.'); }catch(err){toast(err.message,true);} };
    }catch(err){toast(err.message||String(err),true);}
  }
  async function cancelSelectedPurchase(row){
    if(!row?.id)return;
    if(!confirm(`Bestellung ${row.number||''} wirklich stornieren?`))return;
    try{ await api(`/api/v1/purchases/${row.id}/cancel`,{method:'POST',body:'{}'}); await loadPurchases(); renderActiveTab(); toast('Bestellung storniert.'); }catch(err){toast(err.message,true);}
  }
  async function createPurchaseDeliveryNote(row){
    if(!row?.id)return;
    try{
      const data=await api(`/api/v1/purchases/${row.id}/delivery-note`,{method:'POST',body:'{}'});
      await Promise.allSettled([loadOrders(),loadDeliveryNotes(),loadStock(),loadStockMovements()]);
      renderActiveTab();
      await openDocumentEditor('Lieferschein',data.document.id);
    }catch(err){toast(err.message,true);}
  }
  async function openPurchaseProposal(){
    try{
      const jobs=[]; if(!state.products.length&&has('products.view'))jobs.push(loadProducts()); if(!state.units.length)jobs.push(loadUnits()); await Promise.allSettled(jobs);
      const data=await api('/api/v1/purchases/proposal');
      const groups=(data.proposal?.groups)||[];
      if(!groups.length){ openModal('Bestellvorschlag', '<div class="form-grid"><p class="muted">Alle aktiven Artikel sind mindestens auf Mindestbestand – es besteht kein Nachschubbedarf.</p><div class="modal-actions"><button type="button" class="button" id="closeProposal">Schließen</button></div></div>'); $('closeProposal').onclick=closeModal; return; }
      const stats=data.proposal;
      const groupHtml=groups.map((g,gi)=>{
        const badge=g.supplier_id===null?'<span class="proposal-supplier-badge warn">Kein Lieferant hinterlegt</span>':(g.supplier_active?'':'<span class="proposal-supplier-badge warn">Lieferant inaktiv</span>');
        return `<section class="editor-section proposal-group" data-group="${gi}"><div class="proposal-group-head"><label class="check proposal-group-check"><input type="checkbox" class="proposal-group-toggle" ${g.supplier_id!==null&&g.supplier_active?'checked':''} ${g.supplier_id===null||!g.supplier_active?'disabled':''}> <b>${escapeHtml(g.supplier_id===null?'Ohne Lieferantenzuordnung':(g.supplier_name||'Lieferant'))}</b></label>${badge}<span class="proposal-group-total muted"></span></div><div class="purchase-item-head proposal-item-head"><span>Artikel</span><span>Bezeichnung</span><span>Verfügbar</span><span>Mindestbestand</span><span class="proposal-qty-head">Bestellmenge</span><span class="purchase-price-head">Einkaufspreis</span><span></span></div>${g.items.map((it,ii)=>`<div class="purchase-item-row proposal-item-row" data-group="${gi}" data-item="${ii}"><b>${escapeHtml(it.sku||'')}</b><span>${escapeHtml(it.name||'')}</span><span>${escapeHtml(toNum(it.available,0).toLocaleString('de-DE'))}</span><span>${escapeHtml(toNum(it.min_stock,0).toLocaleString('de-DE'))}</span><input name="quantity" type="number" min="0" step="any" value="${escapeHtml(it.suggested_quantity)}" data-suggested="${escapeHtml(it.suggested_quantity)}" ${g.supplier_id===null||!g.supplier_active?'disabled':''}><div class="item-price-field purchase-price-field"><input name="unit_price" class="item-price" inputmode="decimal" value="${escapeHtml(fmtMoneyInput(toNum(it.unit_price,0)*priceBasisOf(it)))}" ${g.supplier_id===null||!g.supplier_active?'disabled':''} aria-label="Einkaufspreis" title="Preisquelle: ${escapeHtml(it.price_source==='lieferant'?'Lieferanten-EK':'Produkt-EK')}"><span class="item-price-currency" aria-hidden="true">&euro;</span><select name="price_basis" class="price-basis-select" data-previous-basis="${priceBasisOf(it)}" ${g.supplier_id===null||!g.supplier_active?'disabled':''} aria-label="Einkaufspreis gilt für Menge">${priceBasisOptionsHtml(priceBasisOf(it),it.unit)}</select></div><label class="check proposal-include-check"><input type="checkbox" class="proposal-include" ${g.supplier_id!==null&&g.supplier_active?'checked':''} ${g.supplier_id===null||!g.supplier_active?'disabled':''}></label></div>`).join('')}</section>`;
      }).join('');
      openModal('Bestellvorschlag', `<div id="purchaseProposalForm" class="form-grid purchase-editor document-shell"><div class="paper document-form-surface"><p class="muted proposal-intro">Vorschlag aus aktiven Artikeln unter Mindestbestand (Verfügbar = physisch &minus; reserviert). Mengen und Preise sind anpassbar; deaktivierte Zeilen werden nicht bestellt.</p><div class="proposal-stats"><div class="card"><span>Artikel</span><b id="proposalArticleCount">${stats.article_count}</b></div><div class="card"><span>Bestellwert</span><b id="proposalTotal">${fmtMoney(stats.total_amount)}</b></div></div>${groupHtml}<div class="modal-actions document-editor-actions no-print"><div class="document-action-group document-action-right"><button type="button" class="button" id="cancelProposal">Abbrechen</button><button type="button" class="button primary" id="createProposalOrders">Bestellungen anlegen</button></div></div></div></div>`, {wide:true,maximized:true,document:true});
      $('cancelProposal').onclick=closeModal;
      // Der getippte Preis gilt für die gewählte Bündelung (pro100, pro1.000);
      // für Summen und Speichern wird der Preis je Einheit verwendet.
      const rowPrice=row=>{
        const basis=toNum(row.querySelector('select[name="price_basis"]')?.value,1)||1;
        return toNum(row.querySelector('input[name="unit_price"]')?.value,0)/(basis||1);
      };
      const recalcProposalPriceBasis=(select)=>{
        const row=select?.closest('.proposal-item-row');
        const priceInput=row?.querySelector('input[name="unit_price"]');
        if(!priceInput)return;
        const previousBasis=toNum(select.dataset.previousBasis,1)||1;
        const newBasis=toNum(select.value,1)||1;
        const displayedPrice=toNum(priceInput.value,0);
        const perUnit=displayedPrice/previousBasis;
        select.dataset.previousBasis=String(newBasis);
        priceInput.value=fmtMoneyInput(perUnit*newBasis);
      };
      const recalc=()=>{
        let total=0, count=0;
        document.querySelectorAll('.proposal-item-row').forEach(row=>{
          const qty=toNum(row.querySelector('input[name="quantity"]')?.value,0);
          const price=rowPrice(row);
          const active=row.querySelector('.proposal-include')?.checked;
          if(active&&qty>0){ total+=qty*price; count+=1; }
        });
        const totalEl=$('proposalTotal'); const countEl=$('proposalArticleCount');
        if(totalEl)totalEl.textContent=fmtMoney(total);
        if(countEl)countEl.textContent=String(count);
        document.querySelectorAll('.proposal-group').forEach(sec=>{
          let gtotal=0;
          sec.querySelectorAll('.proposal-item-row').forEach(row=>{
            const qty=toNum(row.querySelector('input[name="quantity"]')?.value,0);
            const price=rowPrice(row);
            if(row.querySelector('.proposal-include')?.checked&&qty>0)gtotal+=qty*price;
          });
          const t=sec.querySelector('.proposal-group-total'); if(t)t.textContent=fmtMoney(gtotal);
        });
      };
      document.querySelectorAll('.proposal-item-row input,.proposal-item-row select').forEach(inp=>{
        inp.addEventListener('input',()=>{
          if(inp.name==='price_basis')recalcProposalPriceBasis(inp);
          recalc();
        });
        if(inp.name==='price_basis')inp.addEventListener('change',()=>{recalcProposalPriceBasis(inp);recalc();});
      });
      document.querySelectorAll('.proposal-include').forEach(cb=>cb.addEventListener('change',recalc));
      document.querySelectorAll('.proposal-group-toggle').forEach(cb=>cb.addEventListener('change',()=>{
        const sec=cb.closest('.proposal-group');
        sec.querySelectorAll('.proposal-item-row').forEach(row=>{
          const inc=row.querySelector('.proposal-include'); if(inc&&!inc.disabled)inc.checked=cb.checked;
          const qty=row.querySelector('input[name="quantity"]');
          if(qty&&!qty.disabled){ if(cb.checked&&qty.dataset.suggested)qty.value=qty.dataset.suggested; if(!cb.checked)qty.value='0'; }
        });
        recalc();
      }));
      recalc();
      $('createProposalOrders').onclick=async()=>{
        const payloadGroups=[];
        document.querySelectorAll('.proposal-group').forEach(sec=>{
          const gi=Number(sec.dataset.group); const g=groups[gi]; if(!g)return;
          const items=[];
          sec.querySelectorAll('.proposal-item-row').forEach(row=>{
            const inc=row.querySelector('.proposal-include');
            if(!inc||!inc.checked)return;
            const qty=toNum(row.querySelector('input[name="quantity"]')?.value,0);
            const price=rowPrice(row);
            if(qty<=0)return;
            const it=g.items[Number(row.dataset.item)]; if(!it)return;
            const basis=toNum(row.querySelector('select[name="price_basis"]')?.value,1)||1;
            items.push({product_id:it.product_id, article_number:it.external_article_number||it.sku||'', description:it.name||'', quantity:qty, unit:it.unit||'Stk.', unit_price:price, price_basis:basis});
          });
          if(items.length)payloadGroups.push({supplier_id:g.supplier_id, items});
        });
        if(!payloadGroups.length)return toast('Bitte mindestens einen Artikel mit Menge auswählen.',true);
        try{
          const created=[];
          for(const grp of payloadGroups){
            const res=await api('/api/v1/purchases',{method:'POST',body:JSON.stringify({supplier_id:grp.supplier_id, order_date:today(), items:grp.items})});
            if(res.purchase?.number)created.push(res.purchase.number);
          }
          closeModal();
          await Promise.allSettled([loadPurchases(),loadProducts(),loadStock(),loadStockMovements()]);
          renderActiveTab();
          toast(created.length===1?`Bestellung ${created[0]} angelegt.`:`${created.length} Bestellungen angelegt (${created.join(', ')}).`);
        }catch(err){toast(err.message,true);}
      };
    }catch(err){toast(err.message||String(err),true);}
  }
  async function deleteSelectedDeliveryNote(note){
    if(!note?.id || !['Entwurf','Abgeschlossen'].includes(note.status) || note.billed)return;
    if(!confirm(`Lieferschein ${note.number||note.reference||''} wirklich löschen? Die zugehörigen Lagerbuchungen werden zurückgenommen.`))return;
    try{
      await api(`/api/v1/documents/${note.id}/discard`,{method:'POST',body:'{}'});
      state.selected.deliveries=null;
      await Promise.allSettled([loadDeliveryNotes(),loadOrders(),loadDashboard()]);
      renderActiveTab();
      toast('Lieferschein gelöscht.');
    }catch(err){toast(err.message,true);}
  }
  function renderDeliveries(){
    const rows=state.cache.deliveries||[];
    const picked=selectedRow('deliveries',rows);
    setRibbonActions([
      has('invoices.manage')?{id:'billDeliveryNote',label:'Abrechnen',icon:'bi-file-earmark-text',disabled:!picked||picked.status!=='Abgeschlossen'||Boolean(picked.billed),onClick:()=>createInvoiceFromDelivery(picked)}:null,
      has('deliveries.manage')?{id:'newDeliveryNote',label:'Neuer Lieferschein',icon:'bi-plus',primary:true,onClick:()=>openDocumentEditor('Lieferschein')}:null,
      {id:'openDeliveryNote',label:'Öffnen',icon:'bi-arrow-up-right',disabled:!picked,onClick:()=>openSelected('deliveries',rows,row=>openDocumentEditor('Lieferschein',row?.id))},
      has('deliveries.manage')?{id:'deleteDeliveryNote',label:'Löschen',icon:'bi-x-lg',danger:true,disabled:!picked||!['Entwurf','Abgeschlossen'].includes(picked.status)||Boolean(picked.billed),onClick:()=>deleteSelectedDeliveryNote(picked)}:null
    ]);
    content.innerHTML=tableSectionHtml('deliveries',rows,'Lieferungen','Vorhandene Lieferscheine und deren aktuellen Status verwalten.');
    wireTable('deliveries',rows,row=>openDocumentEditor('Lieferschein',row?.id));
  }

  // Print center: exported bundles are ordered by the visible group and row order.
  // ZIP contains one PDF per selected document; the copies setting only affects the combined PDF.
  const printCenterGroups = ['Angebot','Auftragsbestätigung','Rahmenauftragsbestätigung','Lieferschein','Rechnung','Gutschrift','Mahnung','Bestellung','Wareneingangsbeleg'];
  const printCenterSelected = new Map();
  const printCenterCopies = new Map();
  const hiddenPrintTypes = new Set();
  let printCenterDefaultCopies = 3;
  let printCenterSort = {column:'editing_time', direction:'desc'};
  let printCenterFileNameMode = 'number';
  let printCenterExportDate = '';
  let printCenterNameTemplate=window.myofficeDesktop?.pdfNameTemplate||'{Belegtyp}_{Nummer}_{Datum}';
  const printKey = doc => `${doc.kind}:${doc.id}`;
  function renderPrinting(){
    const documents = state.cache.printCenter || [];
    // Never keep selections for documents that have been removed or are no longer visible.
    const validKeys = new Set(documents.map(printKey));
    for(const key of printCenterSelected.keys())if(!validKeys.has(key))printCenterSelected.delete(key);
    const types = [...new Set([...printCenterGroups,...documents.map(d=>d.doc_type).filter(Boolean)])];
    const search=String(globalSearch?.value||'').toLocaleLowerCase('de').trim();
    const matchesPrintSearch=row=>[
      Number(row.is_proforma||0)?'Proforma Rechnung':row.doc_type,
      row.number,row.company,row.order_number,row.issue_date,row.status,
      row.printed_at?'Gedruckt':'Noch nicht gedruckt',row.supplier_delivery_note_number
    ].some(value=>String(value??'').toLocaleLowerCase('de').includes(search));
    const visible = documents.filter(d=>!hiddenPrintTypes.has(d.doc_type)&&(!search||matchesPrintSearch(d)));
    const sortText = value => String(value ?? '').trim();
    const compareText = (a,b) => sortText(a).localeCompare(sortText(b),'de',{numeric:true,sensitivity:'base'});
    const printSortValue = (row,column) => ({
      type:row.doc_type, number:row.number, company:row.company, order:row.order_number,
      date:row.issue_date, created:row.created_at||row.issue_date, printed:row.printed_at?0:1
    })[column];
    visible.sort((a,b)=>{
      if(printCenterSort.column==='editing_time'){
        return compareEditingTime(a,b,printCenterSort.direction) || Number(b.id)-Number(a.id);
      }
      const av=printSortValue(a,printCenterSort.column),bv=printSortValue(b,printCenterSort.column);
      const result=printCenterSort.column==='printed' ? av-bv : compareText(av,bv);
      return (printCenterSort.direction==='desc'?-1:1)*result || (Number(b.id)-Number(a.id)) || compareText(a.number,b.number);
    });
    const selectedVisible = [...printCenterSelected.keys()].map(key=>visible.find(d=>printKey(d)===key)).filter(Boolean);
    const visibleKeys=new Set(visible.map(printKey));
    const hiddenSelected=[...printCenterSelected.keys()].filter(key=>!visibleKeys.has(key));
    const eInvoiceSelection=[...printCenterSelected.keys()].map(key=>documents.find(d=>printKey(d)===key)).filter(Boolean);
    const canExportEInvoice=eInvoiceSelection.length>0&&eInvoiceSelection.every(row=>row.kind==='document'&&row.doc_type==='Rechnung'&&!Number(row.is_proforma||0)&&row.status==='Abgeschlossen');
    setRibbonActions([
      {id:'printSingle',label:'PDF Export',icon:'bi-download',disabled:!printCenterSelected.size,onClick:()=>runPrintCenter('single')},
      (window.myofficeDesktop||printCenterBrowserDownloadMode()==='edge') ? {id:'printBundleDownload',label:'Sammel-PDF',icon:'bi-file-earmark-pdf',disabled:!printCenterSelected.size,onClick:()=>runPrintCenter('bundle')} : null,
      {id:'exportXRechnung',label:'E-Rechnung XML',icon:'bi-filetype-xml',disabled:!canExportEInvoice,onClick:()=>runXRechnungExports(eInvoiceSelection)},
      {id:'printCombined',label:'Belege Ausdrucken',icon:'bi-printer',primary:true,disabled:!printCenterSelected.size,onClick:()=>runPrintCenter('combined')},
    ]);
    const typeOptions = types.map(type=>`<label class="print-type-choice"><input type="checkbox" data-print-type="${escapeHtml(type)}" ${!hiddenPrintTypes.has(type)?'checked':''}><span>${escapeHtml(type)}</span></label>`).join('');
    const allSelected = visible.length>0 && visible.every(d=>printCenterSelected.has(printKey(d)));
    const sortHeading=(column,label)=>`<th><button type="button" class="print-sort-heading" style="background:none;border:0;padding:0;color:inherit;font:inherit;font-weight:inherit;cursor:pointer;white-space:nowrap" data-print-sort="${column}" aria-label="Nach ${label} sortieren" aria-sort="${printCenterSort.column===column?(printCenterSort.direction==='asc'?'ascending':'descending'):'none'}">${label} ${printCenterSort.column===column?(printCenterSort.direction==='asc'?'▲':'▼'):'↕'}</button></th>`;
    const table = `<div class="table-wrap"><table class="print-center-table"><thead><tr><th><input type="checkbox" id="printSelectAllVisible" aria-label="Alle angezeigten Belege auswählen" ${allSelected?'checked':''}></th>${sortHeading('type','Belegtyp')}${sortHeading('number','Belegnummer')}${sortHeading('company','Empfänger')}${sortHeading('order','Auftragsnummer')}${sortHeading('date','Belegdatum')}${sortHeading('editing_time','Bearbeitungszeit')}${sortHeading('printed','Druckstatus')}<th>Kopien</th><th>Druckstatus ändern</th></tr></thead><tbody>${visible.length?visible.map(row=>{
      const key=printKey(row);
      const count=printCenterCopies.get(key)||printCenterDefaultCopies;
      return `<tr class="${printCenterSelected.has(key)?'selected':''}" data-print-row="${escapeHtml(key)}"${search?' data-search-match="1"':''} tabindex="0" role="row" aria-selected="${printCenterSelected.has(key)?'true':'false'}"><td><input type="checkbox" data-print-select="${escapeHtml(key)}" ${printCenterSelected.has(key)?'checked':''} aria-label="${escapeHtml(row.number||'Beleg')} auswählen"></td><td>${escapeHtml(Number(row.is_proforma||0)?'Proforma Rechnung':(row.doc_type||''))}</td><td><strong>${escapeHtml(row.number||'')}</strong></td><td>${escapeHtml(row.company||'')}</td><td>${escapeHtml(row.order_number||'')}</td><td>${escapeHtml(fmtDateCell(row.issue_date))}</td><td>${escapeHtml(fmtDateCell(editingTime(row)))||'–'}</td><td>${row.printed_at?`Gedruckt · ${escapeHtml(row.printed_at)}`:'Noch nicht gedruckt'}</td><td><input class="print-center-copies" aria-label="Kopien für ${escapeHtml(row.number||'')}" type="number" min="1" max="30" value="${count}" data-print-copies="${escapeHtml(key)}"></td><td><button type="button" data-print-toggle="${escapeHtml(key)}" class="btn print-status-icon-button" title="${row.printed_at?'Als ungedruckt markieren':'Als gedruckt markieren'}" aria-label="${row.printed_at?'Als ungedruckt markieren':'Als gedruckt markieren'}: ${escapeHtml(row.number||'Beleg')}">${ribbonIconHtml(row.printed_at?'bi-arrow-counterclockwise':'bi-printer')}<span class="print-status-action-label">${row.printed_at?'Offen':'Gedruckt'}</span></button></td></tr>`;
    }).join(''):`<tr><td colspan="10" class="empty">${search?'Keine Belege für diese Suche gefunden.':'Keine Belege für die gewählten Belegtypen.'}</td></tr>`}</tbody></table></div>`;
    content.innerHTML = `<section class="card table-section-card print-center-card">
      <div class="table-section-heading"><div><h3>Export</h3><p class="muted">Belege als PDF ausgeben oder abgeschlossene Rechnungen zusätzlich als XRechnung-XML nach EN 16931 exportieren.</p></div></div>
      <div class="print-center-controls"><div class="print-types-label">Belegtypen</div><div class="print-type-choices">${typeOptions}</div>
      <div class="print-center-intro"><label>Standardkopien pro Beleg: <input id="printDefaultCopies" type="number" min="1" max="30" value="${printCenterDefaultCopies}"></label><span class="muted">Kopien gelten nur beim Sammeldruck.</span><span class="muted">${selectedVisible.length} von ${visible.length} angezeigten Belegen ausgewählt</span>
      ${hiddenSelected.length?`<span role="status">${hiddenSelected.length} weitere ausgewählte Belege sind ausgeblendet und bleiben im Export enthalten.</span><button type="button" class="button" id="clearHiddenPrintSelection">Ausgeblendete abwählen</button>`:''}</div></div>
      <div class="print-center-export-options" style="display:flex;flex-wrap:wrap;align-items:end;gap:12px;margin:12px 0">
        <label>Dateiname <select id="printFileNameMode"><option value="number" ${printCenterFileNameMode==='number'?'selected':''}>Nur Belegnummer</option><option value="custom" ${printCenterFileNameMode==='custom'?'selected':''}>Eigener Aufbau</option></select></label>
        <label ${printCenterFileNameMode==='custom'?'':'hidden'}>Dateinamen-Vorlage<input id="printNameTemplate" value="${escapeHtml(printCenterNameTemplate)}" placeholder="{Belegtyp}_{Nummer}_{Datum}" maxlength="160"></label>
        <span class="muted" id="printNameExample">${escapeHtml(printCenterFilename(selectedVisible[0]||visible[0]||{number:'RE-2026-00001',doc_type:'Rechnung',issue_date:today(),company:'Musterfirma'}))}</span>
      </div>
      <p class="muted">Platzhalter: {Nummer}, {Belegtyp}, {Datum}, {Jahr}, {Monat}, {Tag}, {Firma}, {Auftrag}. PDF Export speichert jeden Beleg einmal im gewählten Ordner. Sammel-PDF und Belege Ausdrucken öffnen eine gemeinsame PDF mit den eingestellten Kopien; im Druckdialog genügt ein Exemplar.</p>
      ${table}
    </section>`;
    $('clearHiddenPrintSelection')?.addEventListener('click',()=>{
      hiddenSelected.forEach(key=>printCenterSelected.delete(key));
      renderPrinting();
    });
    $('printFileNameMode')?.addEventListener('change',event=>{printCenterFileNameMode=event.target.value;renderPrinting();});
    $('printNameTemplate')?.addEventListener('input',event=>{printCenterNameTemplate=event.target.value;$('printNameExample').textContent=printCenterFilename(selectedVisible[0]||visible[0]||{number:'RE-2026-00001',doc_type:'Rechnung',issue_date:today()});if(window.myofficeDesktop)void fetch('/desktop/settings',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({pdf_name_template:printCenterNameTemplate})});});
    content.querySelectorAll('[data-print-sort]').forEach(button=>button.addEventListener('click',()=>{
      const column=button.dataset.printSort;
      if(printCenterSort.column===column)printCenterSort.direction=printCenterSort.direction==='asc'?'desc':'asc';
      else printCenterSort={column,direction:column==='editing_time'?'desc':'asc'};
      renderPrinting();
    }));
    content.querySelectorAll('[data-print-type]').forEach(box=>box.addEventListener('change',()=>{
      if(box.checked)hiddenPrintTypes.delete(box.dataset.printType);else hiddenPrintTypes.add(box.dataset.printType);
      renderPrinting();
    }));
    content.querySelectorAll('[data-print-select]').forEach(box=>box.addEventListener('change',()=>{
      if(box.checked)printCenterSelected.set(box.dataset.printSelect,true);
      else printCenterSelected.delete(box.dataset.printSelect);
      renderPrinting();
    }));
    content.querySelectorAll('[data-print-row]').forEach(row=>{
      const toggle=()=>{
        const key=row.dataset.printRow;
        if(printCenterSelected.has(key))printCenterSelected.delete(key);
        else printCenterSelected.set(key,true);
        renderPrinting();
      };
      row.addEventListener('click',event=>{
        if(event.target.closest('input,button,a,select,textarea,label'))return;
        toggle();
      });
      row.addEventListener('keydown',event=>{
        if(event.target!==row || !['Enter',' '].includes(event.key))return;
        event.preventDefault();toggle();
      });
    });
    $('printSelectAllVisible')?.addEventListener('change',event=>{
      for(const row of visible){
        if(event.target.checked)printCenterSelected.set(printKey(row),true);
        else printCenterSelected.delete(printKey(row));
      }
      renderPrinting();
    });
    content.querySelectorAll('[data-print-toggle]').forEach(button=>button.addEventListener('click',async event=>{
      event.preventDefault();event.stopPropagation();
      const row=documents.find(item=>printKey(item)===button.dataset.printToggle);
      if(!row)return;
      button.disabled=true;
      try{
        const markPrinted=!Boolean(row.printed_at);
        await api('/api/v1/print-center/status',{method:'POST',body:JSON.stringify({kind:row.kind,id:row.id,printed:markPrinted})});
        // Avoid reloading the entire print center for a single status change.
        // Update the cached row and re-sort locally without another API request.
        row.printed_at=markPrinted ? new Date().toISOString() : null;
        const scrollParent=content.closest('.content-scroll') || content;
        const previousScroll=scrollParent.scrollTop;
        renderPrinting();
        scrollParent.scrollTop=previousScroll;
        toast(markPrinted?'Als gedruckt markiert.':'Als ungedruckt markiert.');
      }catch(error){button.disabled=false;toast(error.message||String(error),true);}
    }));
    content.querySelectorAll('[data-print-copies]').forEach(field=>field.addEventListener('change',()=>{
      const value=Math.max(1,Math.min(30,Math.trunc(Number(field.value)||printCenterDefaultCopies)));
      printCenterCopies.set(field.dataset.printCopies,value);field.value=String(value);
    }));
    $('printDefaultCopies')?.addEventListener('change',event=>{
      printCenterDefaultCopies=Math.max(1,Math.min(30,Math.trunc(Number(event.target.value)||3)));
      for(const row of documents)printCenterCopies.set(printKey(row),printCenterDefaultCopies);
      renderPrinting();
    });
  }
  async function contractPrintPreview(row){
    const response=await api(`/api/v1/orders/${row.id}/print-data`);
    const order=response.order,values=response.print_data;
    if (String(order.id)!==String(row.id) || String(values.number)!==String(row.number)) {
      throw new Error(`Export gestoppt: Der Rahmenvertrag ${row.number} wurde inzwischen geändert.`);
    }
    const [company]=await Promise.all([
      companyDetails(order.company_id),
      loadDocumentSender(),
      !state.units.length?loadUnits():Promise.resolve(),
      api('/api/v1/documents/contact-users').then(data=>{state.documentContactUsers=data.users||[];})
    ]);
    const form=document.createElement('form');
    const multilineFields = new Set(['intro_text','footer_text','payment_text','skonto_text','delivery_terms',
      'billing_address_text','delivery_address_text','buyer_address_text']);
    const addInput=(name,value)=>{
      const input=document.createElement(multilineFields.has(name)?'textarea':'input');
      input.name=name;
      input.value=value??'';
      form.appendChild(input);
    };
    for(const name of ['number','created_at','intro_text','footer_text','payment_text','skonto_text','delivery_terms','payment_days','cash_discount_percent','cash_discount_days','rv_delivery_date','language'])addInput(name,values[name]);
    addInput('customer_reference',order.customer_reference);
    addInput('document_contact_user_id',order.document_contact_user_id);

    const select=(name,value,options)=>{const element=document.createElement('select');element.name=name;for(const row of options){const option=document.createElement('option');option.value=row.id;option.textContent=row.label;option.dataset.companyName=row.company_name||'';element.appendChild(option);}element.value=value??'';form.appendChild(element);};
    select('company_id',order.company_id,[{id:order.company_id,label:company.name}]);
    const addresses=(company.addresses||[]).map(address=>({...address,label:address.label||'Adresse'}));
    select('recipient_address_id',order.delivery_address_id||order.billing_address_id,addresses);
    select('billing_address_id',order.billing_address_id,addresses);
    select('company_contact_id',order.company_contact_id,(company.contacts||[]).map(contact=>({...contact,label:contact.name||contact.display_name||''})));
    const checkbox=(name,checked)=>{const input=document.createElement('input');input.type='checkbox';input.name=name;input.checked=checked;form.appendChild(input);};
    checkbox('show_user_contact',Boolean(order.document_contact_user_id));
    checkbox('show_billing_address',Boolean(order.show_billing_address));
    checkbox('show_delivery_address',order.show_delivery_address!==false&&order.show_delivery_address!==0);
    checkbox('show_buyer_address',Boolean(order.show_buyer_address));
    select('buyer_address_id',order.buyer_address_id,addresses);
    for(const kind of ['billing','delivery','buyer']){addInput(`${kind}_address_extra`,order[`${kind}_address_extra`]);addInput(`${kind}_address_text`,order[`${kind}_address_text`]);}
    form.__documentData={...order,language:values.language};form.__defaults=values;form.__frameworkContract=true;
    const english=documentLanguage(form)==='en';
    addInput('additional_info',[
      order.valid_from?`${english?'Valid from':'Gültig ab'} ${fmtDateCell(order.valid_from)}`:'',
      order.valid_until?`${english?'Valid until':'Gültig bis'} ${fmtDateCell(order.valid_until)}`:''
    ].filter(Boolean).join(' · '));
    const previousCompany=state.documentCompany,previousTax=state.documentTaxExempt;
    try{
      state.documentCompany=company;state.documentTaxExempt=false;
      return documentPreviewHtml('Auftragsbestätigung',form,(order.items||[]).map(normalizeItem));
    }finally{state.documentCompany=previousCompany;state.documentTaxExempt=previousTax;}
  }
  function wireLinkedDocumentExport(record, kind, form) {
    if (!record?.id || record.archived) return;
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'button modal-header-action-button';
    button.textContent = 'Belege exportieren';
    decorateModalActionButton(button);
    ensureModalActionHost()?.appendChild(button);
    button.addEventListener('click', async () => {
      button.disabled = true;
      try {
        const query = new URLSearchParams({context_kind:kind, context_id:record.id});
        const {documents, context} = await api('/api/v1/print-center?' + query);
        if (!form.isConnected) return;
        if (context?.kind !== kind || Number(context.id) !== Number(record.id)) {
          throw new Error('Die Exportauswahl gehört zu einem anderen Beleg.');
        }
        const currentKey = printKey({kind, id:record.id});
        if (!documents.some(row => printKey(row) === currentKey)) {
          throw new Error('Der geöffnete Beleg ist für den Export nicht verfügbar.');
        }
        documents.sort((a,b) => {
          const currentFirst = Number(printKey(b) === currentKey) - Number(printKey(a) === currentKey);
          return currentFirst || String(b.updated_at || b.created_at || '').localeCompare(String(a.updated_at || a.created_at || ''));
        });
        showLinkedDocumentExport(documents, currentKey);
      } catch (error) {
        toast(error.message || String(error), true);
      } finally {
        button.disabled = false;
      }
    });
  }

  function showLinkedDocumentExport(rows, currentKey) {
    const dialog = document.createElement('dialog');
    dialog.className = 'linked-document-export';
    dialog.setAttribute('aria-labelledby', 'linkedExportHeading');
    dialog.innerHTML = `
      <header><h2 id="linkedExportHeading">Belege exportieren</h2>
        <button type="button" class="button" data-close>Schließen</button></header>
      <p>Exportiert den zuletzt gespeicherten Stand. Vorhandene PDF-Originale werden verwendet.</p>
      <label>Belegtyp <select data-filter><option value="">Alle Belegtypen</option></select></label>
      <div class="table-wrap"><table>
        <thead><tr><th><input type="checkbox" data-all aria-label="Alle sichtbaren Belege auswählen"></th>
          <th>Belegnummer</th><th>Belegtyp</th><th>Unternehmen</th><th>Status</th></tr></thead>
        <tbody>${rows.map(row => `<tr><td><input type="checkbox" data-select
          aria-label="${escapeHtml(row.doc_type + ' ' + row.number)}" ${printKey(row) === currentKey ? 'checked' : ''}></td>
          <td>${escapeHtml(row.number)}</td><td>${escapeHtml(row.doc_type)}</td>
          <td>${escapeHtml(row.company || '')}</td><td>${escapeHtml(row.status || '')}</td></tr>`).join('')}</tbody>
      </table></div>
      <p role="status" data-status></p>
      <footer><button type="button" class="button" data-export="zip">Einzel-PDFs als ZIP</button>
        <button type="button" class="button primary" data-export="combined">PDF speichern</button></footer>`;
    const filter = dialog.querySelector('[data-filter]');
    for (const type of new Set(rows.map(row => row.doc_type))) filter.add(new Option(type, type));
    const checks = [...dialog.querySelectorAll('[data-select]')];
    const all = dialog.querySelector('[data-all]');
    const close = dialog.querySelector('[data-close]');
    const status = dialog.querySelector('[data-status]');
    const actions = [...dialog.querySelectorAll('[data-export]')];
    const visible = () => checks.filter((_, index) => !filter.value || rows[index].doc_type === filter.value);
    const selected = () => rows.filter((_, index) => checks[index].checked);
    let busy = false;
    const update = (updateStatus = true) => {
      const shown = visible();
      const count = shown.filter(input => input.checked).length;
      all.checked = count === shown.length && count > 0;
      all.indeterminate = count > 0 && count < shown.length;
      all.disabled = busy || !shown.length;
      const total = selected().length;
      for (const action of actions) action.disabled = busy || !total || total > 150;
      if (updateStatus) status.textContent = total > 150 ? 'Bitte höchstens 150 Belege auswählen.' : total + ' ausgewählt';
    };
    filter.addEventListener('change', () => {
      checks.forEach((input,index) => input.closest('tr').hidden = Boolean(filter.value && rows[index].doc_type !== filter.value));
      update();
    });
    all.addEventListener('change', () => { for (const input of visible()) input.checked = all.checked; update(); });
    for (const input of checks) input.addEventListener('change', () => update());
    close.onclick = () => dialog.close();
    dialog.addEventListener('cancel', event => { if (busy) event.preventDefault(); });
    dialog.addEventListener('close', () => dialog.remove(), {once:true});
    for (const action of actions) action.onclick = async () => {
      const selection = selected();
      busy = true;
      for (const control of [close, filter, ...checks]) control.disabled = true;
      update();
      status.textContent = 'PDF-Ausgabe wird vorbereitet …';
      try {
        await downloadLinkedDocuments(selection, action.dataset.export);
        status.textContent = 'Datei wurde zum Speichern bereitgestellt.';
      } catch (error) {
        status.textContent = error.message || String(error);
      } finally {
        busy = false;
        for (const control of [close, filter, ...checks]) control.disabled = false;
        update(false);
      }
    };
    document.body.appendChild(dialog);
    update();
    dialog.showModal();
  }

  async function downloadLinkedDocuments(rows, format) {
    const frame = document.createElement('iframe');
    frame.className = 'document-export-capture-frame';
    frame.tabIndex = -1;
    frame.setAttribute('aria-hidden', 'true');
    const previews = [];
    try {
      let capture;
      if (rows.some(row => !row.has_pdf)) {
        const loaded = new Promise((resolve,reject) => {
          const timer = setTimeout(() => reject(new Error('Die Belegvorschau konnte nicht geladen werden.')), 15000);
          frame.onload = () => { clearTimeout(timer); resolve(); };
          frame.onerror = () => { clearTimeout(timer); reject(new Error('Die Belegvorschau konnte nicht geladen werden.')); };
        });
        frame.src = '/erp?printCapture=1';
        document.body.appendChild(frame);
        await loaded;
        capture = frame.contentWindow?.MyOfficePrintCapture;
        if (!capture) throw new Error('Die Belegvorschau ist in dieser Anwendung nicht verfügbar.');
      }
      const session = {token:state.token, user:state.user, database:state.database, permissions:state.permissions};
      for (const row of rows) {
        previews.push({kind:row.kind, id:row.id, html:row.has_pdf ? null : await capture(row, session)});
      }
    } finally {
      frame.remove();
    }
    const documents = rows.map(({kind,id}) => ({kind,id,copies:1}));
    const filenames = rows.map(row => (String(row.number || 'Beleg').replace(/[\\/:*?"<>|]/g, '_').slice(0,150) || 'Beleg') + '.pdf');
    const response = await fetch('/api/v1/print-center/export/' + format, {
      method:'POST', headers:{'Content-Type':'application/json', Authorization:`Bearer ${state.token}`},
      body:JSON.stringify({documents, previews, filenames}),
    });
    if (!response.ok) {
      const error = await response.json().catch(() => ({}));
      throw new Error(error.error || `Export fehlgeschlagen (HTTP ${response.status}).`);
    }
    const blob = await response.blob();
    const filename = format === 'zip' ? 'Belege.zip' : rows.length === 1 ? filenames[0] : 'Sammeldruck.pdf';
    const url = URL.createObjectURL(blob);
    const link = printCenterDownloadLink({url, filename});
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 120000);
  }

  // Exactly the same already-rendered preview as in the document editor.
  // The temporary editor is hidden while the preview HTML is captured.
  async function printCenterPreviewFor(row){
    if(row.kind==='order')return contractPrintPreview(row);
    if(row.kind==='purchase_receipt'){
      if(!state.documentSender)await loadDocumentSender();
      const data=await api(`/api/v1/purchases/${row.purchase_order_id}/receipts/${row.id}`);
      const html=purchaseReceiptPreviewHtml(data.purchase,data.receipt);
      const holder=document.createElement('div');holder.innerHTML=html;
      const node=holder.firstElementChild;
      if(!node||!String(node.querySelector('.preview-doc-title')?.textContent||'').includes(String(row.number||'')))throw new Error(`PDF-Vorschau für ${row.number} konnte nicht erzeugt werden.`);
      return node.outerHTML;
    }
    const wasHidden=modal.classList.contains('hidden');
    if(!wasHidden)throw new Error('Bitte zuerst den geöffneten Belegeditor schließen.');
    modal.classList.add('print-export-capture');
    try{
      if(row.kind==='purchase') await openPurchaseEditor({id:row.id},true);
      else await openDocumentEditor(row.doc_type,row.id,null,true);
      const form=modalBody.querySelector(row.kind==='purchase'?'#purchaseForm':'#documentForm');
      if(!form)throw new Error(`Der Belegeditor für ${row.number} konnte nicht geladen werden.`);
      const capturedId = row.kind==='purchase' ? form.dataset.purchaseId : form.dataset.documentId;
      if(String(capturedId)!==String(row.id)){
        throw new Error(`Export gestoppt: Datensatz-ID stimmt nicht mit dem ausgewählten Beleg ${row.number} überein.`);
      }
      if (!form.__previewReady) throw new Error(`Die Vorschau für ${row.number} konnte nicht vollständig geladen werden.`);
      await form.__previewReady;
      if(!form.isConnected)throw new Error('Der Belegeditor wurde während des Exports geschlossen.');
      if(String(form.elements.namedItem('number')?.value||'').trim()!==String(row.number||'').trim()){
        throw new Error(`Export gestoppt: Statt ${row.number} wurde eine andere Belegnummer geladen.`);
      }
      if(row.kind==='document' && form.dataset.docType!==row.doc_type){
        throw new Error(`Export gestoppt: Der Belegtyp von ${row.number} stimmt nicht überein.`);
      }
      const selector=row.kind==='purchase'?'#purchaseLivePreview .document-pdf-preview-paper':'#documentLivePreview .document-pdf-preview-paper';
      const node=form.querySelector(selector);
      if(!node)throw new Error(`PDF-Vorschau für ${row.number} konnte nicht geladen werden.`);
      const exportNode=node.cloneNode(true);
      exportNode.style.removeProperty('zoom');
      const html=exportNode.outerHTML;
      const displayed=String(node.querySelector('.preview-doc-title')?.textContent||'').trim();
      if(!displayed.includes(String(row.number||'').trim())){
        throw new Error(`Export gestoppt: Die Vorschau gehört nicht zu ${row.number}.`);
      }
      return html;
    }finally{
      closeModal();modal.classList.remove('print-export-capture');
    }
  }

  function openCombinedBrowserPrint(popup, chosen, previews, {singleCopy=false}={}){
    if(!popup || popup.closed)throw new Error('Das Druckfenster wurde geschlossen.');
    const cssUrl=new URL('/static/web_app.css',window.location.origin).href;
    // Use exactly the document previews captured from the existing editors.
    const pages=[];
    chosen.forEach((row,index)=>{
      const html=previews[index].html;
      const copies=singleCopy?1:(printCenterCopies.get(printKey(row))||printCenterDefaultCopies);
      for(let n=0;n<copies;n++)pages.push(`<section class="print-center-sheet">${html}</section>`);
    });
    popup.document.open();
    popup.document.write(`<!doctype html><html lang="de"><head><meta charset="utf-8"><title>Sammeldruck</title><link rel="stylesheet" href="${cssUrl}"><style>
      @page{size:A4;margin:0}
      html,body{margin:0!important;padding:0!important;background:white!important;color:#111827!important}
      .print-center-sheet{display:block;width:210mm;min-height:296mm;box-sizing:border-box;margin:0 auto;break-after:page;page-break-after:always}
      .print-center-sheet:last-child{break-after:auto;page-break-after:auto}
      .print-center-sheet .document-pdf-preview-paper{display:flex!important;flex-direction:column!important;width:210mm!important;max-width:210mm!important;min-height:296mm!important;margin:0!important;padding:14mm 16mm 16mm!important;box-sizing:border-box!important;border:0!important;border-radius:0!important;box-shadow:none!important;background:white!important;color:#111827!important}
      .print-center-sheet .preview-footer,.print-center-sheet .preview-footer-columns{margin-top:auto!important}
      .print-center-sheet .document-pdf-preview-paper.document-paged-preview{display:block!important;min-height:0!important;padding:0!important;background:transparent!important}
      .print-center-sheet .document-a4-footer{margin:0!important}
      @media screen{body{background:#e9edf3!important}.print-center-sheet{margin:12px auto;box-shadow:0 4px 15px #0002}}
      @media print{html,body{background:#fff!important}.print-center-sheet{margin:0!important;box-shadow:none!important;break-inside:auto;page-break-inside:auto}*{-webkit-print-color-adjust:exact!important;print-color-adjust:exact!important}}
    </style></head><body class="print-document-preview">${pages.join('')}<script>
      window.addEventListener('load',async()=>{try{await document.fonts.ready;await Promise.all([...document.images].map(img=>img.complete?Promise.resolve():new Promise(r=>{img.onload=r;img.onerror=r})));}catch(e){}window.focus();setTimeout(()=>window.print(),200);});
    <\/script></body></html>`);
    popup.document.close();
  }

  // Convert a snapshot of the actual preview to PDF in the browser. This PDF
  // is rasterized to avoid bringing a second independent invoice renderer back.
  // The result is visually faithful, though unlike browser-print PDFs its text
  // is not selectable. Some browsers block SVG foreignObject rendering.
  async function printCenterPdfFromHtml(previewHtml){
    const styleResponse=await fetch('/static/web_app.css',{credentials:'same-origin'});
    if(!styleResponse.ok)throw new Error('MyOffice-CSS konnte nicht geladen werden.');
    const css=(await styleResponse.text()).replace(/<\/style/gi,'<\\/style');
    const width=794; // A4 at 96 CSS DPI
    const height=1123;
    const style=`${css}\n*{box-sizing:border-box!important}html,body{margin:0!important;padding:0!important;background:white!important;color:#111827!important;color-scheme:light!important}.document-pdf-preview-paper{display:flex!important;flex-direction:column!important;width:${width}px!important;max-width:none!important;min-height:${height}px!important;margin:0!important;padding:53px 60px 60px!important;border:0!important;border-radius:0!important;box-shadow:none!important;background:white!important;color:#111827!important}.document-pdf-preview-paper .preview-footer,.document-pdf-preview-paper .preview-footer-columns{margin-top:auto!important}.document-pdf-preview-paper.document-paged-preview{display:block!important;min-height:0!important;padding:0!important}.document-a4-page>.document-a4-footer{margin:0!important}.document-a4-page{margin:0!important;box-shadow:none!important}`;
    const xhtml=document.implementation.createDocument('http://www.w3.org/1999/xhtml','html',null);
    const htmlRoot=xhtml.documentElement;
    const head=xhtml.createElementNS('http://www.w3.org/1999/xhtml','head');
    const styleNode=xhtml.createElementNS('http://www.w3.org/1999/xhtml','style');
    styleNode.textContent=style;head.appendChild(styleNode);htmlRoot.appendChild(head);
    const body=xhtml.createElementNS('http://www.w3.org/1999/xhtml','body');
    body.setAttribute('class','print-document-preview');
    const parsed=new DOMParser().parseFromString(previewHtml,'text/html').body.firstElementChild;
    if(!parsed)throw new Error('Ungültige PDF-Vorschau.');
    body.appendChild(xhtml.importNode(parsed,true));htmlRoot.appendChild(body);
    const documentMarkup=new XMLSerializer().serializeToString(htmlRoot);
    // First measure the fully styled document with a detached element in-page.
    const host=document.createElement('div');
    host.style.cssText=`position:fixed;left:-20000px;top:0;width:${width}px;visibility:hidden;pointer-events:none;z-index:-9999`;
    const clone=document.createElement('div');clone.className=parsed?.className||'document-pdf-preview-paper';
    // Die Bildschirmvorschau ist absichtlich höher als A4. Für die Messung
    // muss sie deshalb dieselben A4-Werte wie der Export bekommen; andernfalls
    // wird die reine Vorschau-Mindesthöhe als scheinbarer Seitenüberlauf gelesen.
    clone.style.cssText=`display:flex;flex-direction:column;width:${width}px;max-width:none;min-height:${height}px;margin:0;padding:53px 60px 60px;border:0;border-radius:0;box-shadow:none;box-sizing:border-box`;
    clone.innerHTML=(new DOMParser().parseFromString(previewHtml,'text/html').body.firstElementChild?.innerHTML)||'';
    if(clone.classList.contains('document-paged-preview')){clone.style.cssText+=';display:block;min-height:0;padding:0';clone.querySelectorAll('.document-a4-page').forEach(page=>page.style.margin='0');}
    host.appendChild(clone);document.body.appendChild(host);
    const rawMeasured=Math.ceil(clone.scrollHeight);
    // Browser subpixel rounding, borders and line-height can add a few pixels
    // to an otherwise exact A4 page. Do not create a blank trailing PDF page.
    // Genuine overflow still produces additional pages.
    const measured=rawMeasured<=height+12?height:rawMeasured;
    host.remove();
    const scale=3; // 288 DPI for PDFs downloaded from the browser (previously 192 DPI).
    const svg=`<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${measured}"><foreignObject width="100%" height="100%">${documentMarkup}</foreignObject></svg>`;
    const url=URL.createObjectURL(new Blob([svg],{type:'image/svg+xml;charset=utf-8'}));
    try{
      const img=new Image();
      await new Promise((resolve,reject)=>{img.onload=resolve;img.onerror=()=>reject(new Error('Browser kann die Belegvorschau nicht in ein PDF umwandeln.'));img.src=url;});
      const canvas=document.createElement('canvas');canvas.width=width*scale;canvas.height=measured*scale;
      const ctx=canvas.getContext('2d');
      if(!ctx)throw new Error('Canvas wird vom Browser nicht unterstützt.');
      ctx.scale(scale,scale);ctx.fillStyle='white';ctx.fillRect(0,0,width,measured);ctx.drawImage(img,0,0);
      // Edge can accept an SVG foreignObject but silently draw a white page.
      // Fail clearly rather than offering an empty PDF for a selected invoice.
      const pixels=ctx.getImageData(0,0,canvas.width,canvas.height).data;
      let ink=0;
      for(let y=0;y<canvas.height;y+=Math.max(1,Math.floor(canvas.height/75))){
        for(let x=0;x<canvas.width;x+=Math.max(1,Math.floor(canvas.width/75))){
          const k=(y*canvas.width+x)*4;
          if(pixels[k]<215 || pixels[k+1]<215 || pixels[k+2]<215)ink++;
        }
      }
      if(ink<8)throw new Error('Edge hat die PDF-Seite nicht vollständig gerendert. Bitte die Browser-Druckfunktion (PDF speichern) verwenden.');
      const pagePixels=height*scale;
      // Manche Browser hängen trotz exakter A4-Höhe einen vollständig weißen
      // Rundungsrest an. Nur tatsächlich bedruckte Restseiten werden exportiert.
      let effectiveCanvasHeight=canvas.height;
      while(effectiveCanvasHeight>pagePixels){
        const start=Math.floor((effectiveCanvasHeight-1)/pagePixels)*pagePixels;
        let tailInk=0;
        for(let y=start;y<effectiveCanvasHeight;y+=12){
          for(let x=0;x<canvas.width;x+=12){
            const k=(y*canvas.width+x)*4;
            if(pixels[k]<248||pixels[k+1]<248||pixels[k+2]<248){tailInk++;if(tailInk>8)break;}
          }
          if(tailInk>8)break;
        }
        if(tailInk>8)break;
        effectiveCanvasHeight=start;
      }
      const pages=[];
      for(let y=0;y<effectiveCanvasHeight;y+=pagePixels){
        const page=document.createElement('canvas');page.width=canvas.width;page.height=pagePixels;
        const pc=page.getContext('2d');pc.fillStyle='white';pc.fillRect(0,0,page.width,page.height);
        pc.drawImage(canvas,0,y,canvas.width,Math.min(pagePixels,effectiveCanvasHeight-y),0,0,canvas.width,Math.min(pagePixels,effectiveCanvasHeight-y));
        const jpeg=page.toDataURL('image/jpeg',0.94);
        pages.push(Uint8Array.from(atob(jpeg.split(',')[1]),ch=>ch.charCodeAt(0)));
      }
      return printCenterJpegPdf(pages,canvas.width,pagePixels);
    }catch(error){
      if(error?.name==='SecurityError')throw new Error('Der Browser blockiert die PDF-Erzeugung aus der Vorschau (Sicherheitsbeschränkung).');
      throw error;
    }finally{URL.revokeObjectURL(url);}
  }

  // Small standards-compliant PDF writer for JPEG pages (no server dependencies).
  function printCenterJpegPdf(images,width,height){
    const encoder=new TextEncoder();const chunks=[];const offsets=[0];let length=0;
    const add=bytes=>{chunks.push(bytes);length+=bytes.length};
    const txt=s=>add(encoder.encode(s));
    const object=(id,body)=>{offsets[id]=length;txt(`${id} 0 obj\n${body}\nendobj\n`);};
    txt('%PDF-1.4\n');
    object(1,'<< /Type /Catalog /Pages 2 0 R >>');
    object(2,`<< /Type /Pages /Kids [${images.map((_,i)=>`${3+3*i} 0 R`).join(' ')}] /Count ${images.length} >>`);
    images.forEach((jpeg,i)=>{
      const p=3+i*3,img=p+1,content=p+2;
      object(p,`<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595.28 841.89] /Resources << /XObject << /Im0 ${img} 0 R >> >> /Contents ${content} 0 R >>`);
      offsets[img]=length;txt(`${img} 0 obj\n<< /Type /XObject /Subtype /Image /Width ${width} /Height ${height} /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode /Length ${jpeg.length} >>\nstream\n`);add(jpeg);txt('\nendstream\nendobj\n');
      const draw='q 595.28 0 0 841.89 0 0 cm /Im0 Do Q';
      object(content,`<< /Length ${draw.length} >>\nstream\n${draw}\nendstream`);
    });
    const start=length;txt(`xref\n0 ${offsets.length}\n0000000000 65535 f \n`);
    for(let i=1;i<offsets.length;i++)txt(`${String(offsets[i]).padStart(10,'0')} 00000 n \n`);
    txt(`trailer\n<< /Size ${offsets.length} /Root 1 0 R >>\nstartxref\n${start}\n%%EOF`);
    const result=new Uint8Array(length);let pos=0;
    for(const chunk of chunks){result.set(chunk,pos);pos+=chunk.length;}
    return result;
  }

  // Wait for the browser print preview to finish, rather than immediately
  // asking while its (modal) print dialog is still open. Closing the separate
  // print window is also treated as the end of the print attempt.
  function awaitPrintPreviewExit(popup){
    return new Promise(resolve=>{
      let finished=false;
      let timer;
      const cleanup=()=>{
        if(timer)clearInterval(timer);
        try{popup.removeEventListener('afterprint',onAfterPrint);}catch(_error){}
      };
      const finish=()=>{
        if(finished)return;
        finished=true;cleanup();resolve();
      };
      const onAfterPrint=()=>setTimeout(finish,100);
      try{popup.addEventListener('afterprint',onAfterPrint);}catch(_error){}
      timer=setInterval(()=>{
        try{if(popup.closed)finish();}catch(_error){finish();}
      },250);
    });
  }

  function printCenterBrowserDownloadMode(){
    if(state.browserPreference!=='auto')return state.browserPreference;
    const ua=navigator.userAgent||'';
    // Zen is Firefox-based and commonly identifies itself as Firefox.
    if(/Edg\/|EdgiOS\/|EdgA\//i.test(ua))return 'edge';
    if(/Firefox\/|FxiOS\/|Zen\//i.test(ua))return 'firefox';
    return 'other';
  }
  function printCenterStartInstantDownloads(downloads){
    // Browsers may still ask for permission for multiple automatic downloads.
    downloads.forEach((entry,index)=>{
      setTimeout(()=>{
        const link=printCenterDownloadLink(entry);
        document.body.appendChild(link);
        link.click();
        link.remove();
      },index*180);
    });
    setTimeout(()=>downloads.forEach(entry=>URL.revokeObjectURL(entry.url)),120000+downloads.length*180);
  }
  function printCenterDownloadLink(entry){
    const link=document.createElement('a');
    link.href=entry.url;link.download=entry.filename;
    link.textContent=entry.filename;
    return link;
  }
  async function runXRechnungExports(rows){
    if(!rows?.length)return toast('Bitte mindestens eine abgeschlossene Rechnung auswählen.',true);
    const downloads=[];
    try{
      toast('XRechnung-XML wird geprüft und vorbereitet …');
      for(const row of rows){
        const response=await fetch(`/api/v1/documents/${row.id}/xrechnung.xml`,{credentials:'same-origin'});
        if(!response.ok){
          let message=`XRechnung ${row.number||''} konnte nicht erstellt werden.`;
          try{const body=await response.json();message=body.error||message;}catch{}
          throw new Error(message);
        }
        const blob=await response.blob();
        const disposition=response.headers.get('content-disposition')||'';
        const encoded=/filename\*=UTF-8''([^;]+)/i.exec(disposition)?.[1];
        const plain=/filename="?([^";]+)"?/i.exec(disposition)?.[1];
        const filename=encoded?decodeURIComponent(encoded):(plain||`${String(row.number||'Rechnung').replace(/[\\/:*?"<>|]/g,'_')}_XRechnung.xml`);
        downloads.push({filename,blob,url:URL.createObjectURL(blob)});
      }
      if(downloads.length===1){
        const link=printCenterDownloadLink(downloads[0]);document.body.appendChild(link);link.click();link.remove();
        setTimeout(()=>URL.revokeObjectURL(downloads[0].url),120000);
      }else if(printCenterBrowserDownloadMode()==='edge'){
        if(typeof JSZip==='undefined')throw new Error('ZIP-Funktion ist nicht verfügbar. Bitte die Seite neu laden.');
        const archive=new JSZip(),used=new Set();
        downloads.forEach(entry=>{
          let name=entry.filename,n=2;
          while(used.has(name.toLowerCase()))name=entry.filename.replace(/\.xml$/i,` (${n++}).xml`);
          used.add(name.toLowerCase());archive.file(name,entry.blob);
        });
        const zipBlob=await archive.generateAsync({type:'blob',compression:'DEFLATE'});
        const zipUrl=URL.createObjectURL(zipBlob);
        const link=printCenterDownloadLink({filename:'XRechnungen.zip',url:zipUrl});
        document.body.appendChild(link);link.click();link.remove();
        downloads.forEach(entry=>URL.revokeObjectURL(entry.url));
        setTimeout(()=>URL.revokeObjectURL(zipUrl),120000);
      }else printCenterStartInstantDownloads(downloads);
      toast(`${downloads.length} XRechnung-XML${downloads.length===1?'':'-Dateien'} ${downloads.length>1&&printCenterBrowserDownloadMode()==='edge'?'als ZIP':'zum Download'} bereitgestellt. Das PDF kann daneben über „PDF Export“ exportiert werden.`);
    }catch(error){downloads.forEach(entry=>URL.revokeObjectURL(entry.url));toast(error.message||String(error),true);}
  }
  async function downloadPrintCenterFromServer(chosen,documents,format){
    if(printCenterFileNameMode==='extended'){
      const match=/^(\d{2})_(\d{2})_(\d{4})$/.exec(printCenterExportDate.trim());
      if(!match)throw new Error('Bitte das Datum im Format TT_MM_YYYY eingeben (z. B. 24_09_2026).');
      const day=Number(match[1]),month=Number(match[2]),year=Number(match[3]);
      const date=new Date(Date.UTC(year,month-1,day));
      if(year<1||date.getUTCFullYear()!==year||date.getUTCMonth()!==month-1||date.getUTCDate()!==day)
        throw new Error('Bitte ein gültiges Datum im Format TT_MM_YYYY eingeben.');
    }
    toast('PDF-Belege werden auf dem Server vorbereitet …');
    const previews=[];
    for(const row of chosen)previews.push({kind:row.kind,id:row.id,html:await printCenterPreviewFor(row)});
    const filenames=chosen.map(row=>{
      const parts=printCenterFileNameMode==='extended'
        ? [String(row.doc_type||'Beleg'),String(row.number||'Beleg'),printCenterExportDate.trim()]
        : [String(row.number||'Beleg')];
      return parts.join('_').replace(/[\\/:*?"<>|]/g,'_')+'.pdf';
    });
    const archiveFormat=format==='bundle'||chosen.length===1?'combined':'zip';
    const path='/api/v1/print-center/export/'+archiveFormat;
    const exportDocuments=documents.map(entry=>({...entry,copies:1}));
    const response=await fetch(path,{method:'POST',headers:{'Content-Type':'application/json',Authorization:`Bearer ${state.token}`},body:JSON.stringify({documents:exportDocuments,previews,filenames})});
    if(!response.ok){
      let message=`Export fehlgeschlagen (HTTP ${response.status}).`;
      try{const data=await response.json();message=data.error||message;}catch(_ignored){}
      if(response.status===401)await invalidateClientSession(message);
      throw new Error(message);
    }
    const blob=await response.blob();
    const filename=archiveFormat==='zip'?'Belege.zip':chosen.length===1?filenames[0]:'Sammeldruck.pdf';
    const url=URL.createObjectURL(blob);
    const link=printCenterDownloadLink({url,filename});
    document.body.appendChild(link);link.click();link.remove();
    setTimeout(()=>URL.revokeObjectURL(url),120000);
    toast(archiveFormat==='zip'?`${chosen.length} PDF-Dateien als ZIP zum Download bereitgestellt.`:'PDF zum Download bereitgestellt.');
  }
  async function downloadPrintCenterEdgeFallback(chosen){
    if(typeof JSZip==='undefined')throw new Error('ZIP-Funktion ist nicht verfügbar. Bitte die Seite neu laden.');
    const downloads=[];
    for(const row of chosen){
      const html=await printCenterPreviewFor(row);
      const bytes=await printCenterPdfFromHtml(html);
      const parts=printCenterFileNameMode==='extended'
        ? [String(row.doc_type||'Beleg'),String(row.number||'Beleg'),printCenterExportDate.trim()]
        : [String(row.number||'Beleg')];
      downloads.push({filename:parts.join('_').replace(/[\\/:*?"<>|]/g,'_')+'.pdf',bytes});
    }
    if(downloads.length===1){
      const url=URL.createObjectURL(new Blob([downloads[0].bytes],{type:'application/pdf'}));
      const link=printCenterDownloadLink({url,filename:downloads[0].filename});
      document.body.appendChild(link);link.click();link.remove();
      setTimeout(()=>URL.revokeObjectURL(url),120000);
      toast('PDF zum Download bereitgestellt.');
      return;
    }
    const archive=new JSZip(),used=new Set();
    downloads.forEach(entry=>{
      let name=entry.filename,n=2;
      while(used.has(name.toLowerCase()))name=entry.filename.replace(/\.pdf$/i,` (${n++}).pdf`);
      used.add(name.toLowerCase());archive.file(name,entry.bytes);
    });
    const zipBlob=await archive.generateAsync({type:'blob',compression:'DEFLATE'});
    const url=URL.createObjectURL(zipBlob);
    const link=printCenterDownloadLink({url,filename:'Belege.zip'});
    document.body.appendChild(link);link.click();link.remove();
    setTimeout(()=>URL.revokeObjectURL(url),120000);
    toast(`${downloads.length} PDF-Dateien als ZIP zum Download bereitgestellt.`);
  }
  function printCenterFilename(row){
    const date=String(row.issue_date||today()).slice(0,10),[year,month,day]=date.split('-');
    const values={Nummer:row.number||'Beleg',Belegtyp:row.doc_type||'Beleg',Datum:`${year}-${month}-${day}`,Jahr:year,Monat:month,Tag:day,Firma:row.company||'',Auftrag:row.order_number||''};
    const pattern=printCenterFileNameMode==='custom'?printCenterNameTemplate:'{Nummer}';
    return (pattern.replace(/\{([^{}]+)\}/g,(_,key)=>values[key]??`{${key}}`).replace(/[\\/:*?"<>|\x00-\x1f]/g,'_').replace(/\.pdf$/i,'').trim().replace(/[. ]+$/,'').slice(0,150)||'Beleg')+'.pdf';
  }
  async function desktopPdfBytes(chosen,documents,format){
    const previews=[];
    for(const row of chosen)previews.push({kind:row.kind,id:row.id,html:await printCenterPreviewFor(row)});
    const response=await fetch('/api/v1/print-center/export/'+format,{method:'POST',headers:{'Content-Type':'application/json',Authorization:`Bearer ${state.token}`},body:JSON.stringify({documents,previews,filenames:chosen.map(printCenterFilename)})});
    if(!response.ok){let message='PDF konnte nicht erstellt werden.';try{message=(await response.json()).error||message;}catch{}throw Error(message);}
    const blob=await response.blob();
    return new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(String(reader.result).split(',')[1]);reader.onerror=()=>reject(Error('PDF konnte nicht gelesen werden.'));reader.readAsDataURL(blob);});
  }
  let desktopPdfBusy=false;
  async function runDesktopPrintCenter(chosen,documents,format){
    if(desktopPdfBusy)return;
    if(!window.pywebview?.api){toast('Die Desktop-Verbindung ist noch nicht bereit. Bitte kurz warten.',true);return;}
    if(printCenterFileNameMode==='custom'&&(!printCenterNameTemplate.trim()||/\{(?!(?:Nummer|Belegtyp|Datum|Jahr|Monat|Tag|Firma|Auftrag)\})[^}]*\}/.test(printCenterNameTemplate))){toast('Bitte eine Dateinamen-Vorlage mit den angegebenen Platzhaltern eingeben.',true);return;}
    desktopPdfBusy=true;
    try{
      toast('PDF-Ausgabe wird vorbereitet …');
      let result;
      if(format==='single'){
        const files=[];
        for(let i=0;i<chosen.length;i++)files.push({name:printCenterFilename(chosen[i]),data:await desktopPdfBytes([chosen[i]],[{...documents[i],copies:1}],'combined')});
        result=await window.pywebview.api.save_pdf_files(files);
      }else result=await window.pywebview.api.print_pdf(await desktopPdfBytes(chosen,documents,'combined'));
      if(result.error)throw Error(result.error);
      if(result.cancelled){toast('Export abgebrochen.');return;}
      toast(format==='single'?`${result.saved} PDF-Dateien gespeichert.`:'Sammel-PDF mit allen Kopien im MyOffice-Druckfenster geöffnet. Im Druckdialog nur ein Exemplar drucken.');
    }catch(error){toast(error.message||String(error),true);}finally{desktopPdfBusy=false;}
  }
  async function runPrintCenter(format){
    const all=state.cache.printCenter||[];
    const chosen=[...printCenterSelected.keys()].map(key=>all.find(row=>printKey(row)===key)).filter(Boolean);
    if(!chosen.length){toast('Bitte zuerst Belege auswählen.',true);return;}
    const documents=chosen.map(row=>({kind:row.kind,id:row.id,copies:printCenterCopies.get(printKey(row))||printCenterDefaultCopies}));
    if(window.myofficeDesktop){await runDesktopPrintCenter(chosen,documents,format);return;}
    if(format==='bundle'||(format==='single'&&printCenterBrowserDownloadMode()==='edge')){
      try{await downloadPrintCenterFromServer(chosen,documents,format);}
      catch(error){
        if(!state.token)return;
        if(format==='single'){
          try{await downloadPrintCenterEdgeFallback(chosen);return;}
          catch(fallbackError){toast(`PDF-Export fehlgeschlagen: ${fallbackError.message||fallbackError}. Über „Belege Ausdrucken“ kann die Sammel-PDF im Druckdialog gespeichert werden.`,true);return;}
        }
        toast(`Sammel-PDF konnte nicht geladen werden: ${error.message||error}. Über „Belege Ausdrucken“ kann die PDF im Druckdialog gespeichert werden.`,true);
      }
      return;
    }
    const printWindow=format==='combined'?window.open('', '_blank'):null;
    if(format==='combined' && !printWindow){toast('Bitte Pop-ups für das Druckzentrum erlauben.',true);return;}
    if(printWindow){printWindow.document.body.textContent='Belegvorschauen werden vorbereitet …';}
    toast('PDF-Belege werden im Hintergrund vorbereitet …');
    try{
      if(format==='combined'){
        const previews=[];
        for(const row of chosen)previews.push({kind:row.kind,id:row.id,html:await printCenterPreviewFor(row)});
        // Register listeners before triggering window.print() in the popup.
        const printFinished=awaitPrintPreviewExit(printWindow);
        openCombinedBrowserPrint(printWindow,chosen,previews);
        await printFinished;
        window.focus();
        if(confirm('Wurden die ausgewählten Belege tatsächlich gedruckt?')){
          await api('/api/v1/print-center/confirm',{method:'POST',body:JSON.stringify({documents})});
          await loadPrintCenter();renderPrinting();toast('Druckstatus gespeichert.');
        }
        return;
      }
      // Export each selected document once, in the order of selection.
      // Keep each file as a separate download; copy counts are only for combined printing.
      // Prepare every PDF before initiating downloads. Opening one PDF in the
      // browser must not block generating or requesting the remaining files.
      if(printCenterFileNameMode==='extended'){
        const match=/^(\d{2})_(\d{2})_(\d{4})$/.exec(printCenterExportDate.trim());
        if(!match)throw new Error('Bitte das Datum im Format TT_MM_YYYY eingeben (z. B. 24_09_2026).');
        const day=Number(match[1]),month=Number(match[2]),year=Number(match[3]);
        const date=new Date(Date.UTC(year,month-1,day));
        if(year<1 || date.getUTCFullYear()!==year || date.getUTCMonth()!==month-1 || date.getUTCDate()!==day){
          throw new Error('Bitte ein gültiges Datum im Format TT_MM_YYYY eingeben.');
        }
      }
      const downloads=[];
      for(const row of chosen){
        const html=await printCenterPreviewFor(row);
        const bytes=await printCenterPdfFromHtml(html);
        const parts=printCenterFileNameMode==='extended'
          ? [String(row.doc_type||'Beleg'),String(row.number||'Beleg'),printCenterExportDate.trim()]
          : [String(row.number||'Beleg')];
        const filename=parts.join('_').replace(/[\\/:*?"<>|]/g,'_')+'.pdf';
        downloads.push({filename,bytes,url:null});
      }
      if(printWindow&&!printWindow.closed)printWindow.close();
      downloads.forEach(entry=>{entry.url=URL.createObjectURL(new Blob([entry.bytes],{type:'application/pdf'}));});
      if(downloads.length===1){
        const link=printCenterDownloadLink(downloads[0]);document.body.appendChild(link);link.click();link.remove();
        setTimeout(()=>URL.revokeObjectURL(downloads[0].url),120000);
        toast('PDF zum Download bereitgestellt.');
      }else{
        printCenterStartInstantDownloads(downloads);
        toast(`${downloads.length} PDF-Downloads gestartet. Falls der Browser nach einer Freigabe fragt, bitte mehrere Downloads erlauben.`);
      }
    }catch(err){
      if(printWindow && !printWindow.closed)printWindow.close();
      toast(err.message||String(err),true);
    }
  }

  function renderInvoices(){
    const rows=state.cache.invoices||[];
    const invoiceRows=rows.filter(row=>row.doc_type==='Rechnung');
    const deliveryRows=rows.filter(row=>row.doc_type==='Lieferschein');
    const pickedInvoice=selectedRow('invoices',invoiceRows);
    const pickedDelivery=selectedRow('invoiceDeliveryCandidates',deliveryRows);
    setRibbonActions([
      has('invoices.manage') ? {id:'newInvoice',label:'Neue Rechnung',icon:'bi-plus',primary:true,onClick:()=>openDocumentEditor('Rechnung')} : null,
      {id:'openInvoice',label:'Öffnen',icon:'bi-arrow-up-right',disabled:!pickedInvoice,onClick:()=>openDocumentEditor('Rechnung',pickedInvoice?.id)},
      has('invoices.manage') ? {id:'invoiceFromDelivery',label:'Aus Lieferschein',icon:'bi-truck',disabled:!pickedDelivery,onClick:()=>createInvoiceFromDelivery(pickedDelivery)} : null,
      has('payments.manage') ? {id:'bookPayment',label:'Zahlung buchen',icon:'bi-currency-euro',disabled:!pickedInvoice||toNum(pickedInvoice?.open_amount,0)<=0.005,onClick:()=>openPaymentDialog(pickedInvoice,false)} : null,
      has('payments.manage') ? {id:'bookRefund',label:'Rückzahlung',icon:'bi-arrow-return-left',disabled:!pickedInvoice||toNum(pickedInvoice?.customer_credit_amount,0)<=0.005,onClick:()=>openPaymentDialog(pickedInvoice,true)} : null,
      has('credits.manage') ? {id:'creditFromInvoice',label:'Rechnungskorrektur',icon:'bi-file-earmark-minus',disabled:!pickedInvoice,onClick:()=>creditFromSelectedInvoice(invoiceRows)} : null,
      has('reminders.manage') ? {id:'reminderFromInvoice',label:'Mahnung',icon:'bi-exclamation-circle',disabled:!pickedInvoice||toNum(pickedInvoice?.open_amount,0)<=0.005,onClick:()=>reminderFromSelectedInvoice(invoiceRows)} : null
    ]);
    content.innerHTML = tableSectionHtml('invoices', invoiceRows, 'Rechnungen', 'Vorhandene Rechnungen und deren aktueller Zahlungsstatus.', {collapsible:true})
      + tableSectionHtml('invoiceDeliveryCandidates', deliveryRows, 'Abrechenbare Lieferscheine', 'Abgeschlossene Lieferscheine, für die noch keine Rechnung erstellt wurde. Lieferschein auswählen – der Ribbon aktiviert dann „Aus Lieferschein“.');
    wireTable('invoices', invoiceRows, row=>openDocumentEditor('Rechnung', row?.id));
    wireTable('invoiceDeliveryCandidates', deliveryRows, row=>createInvoiceFromDelivery(row));
  }
  function renderCredits(){
    const rows=state.cache.credits||[];
    const picked=selectedRow('credits',rows);
    const sources=state.cache.creditInvoiceSources||[];
    const pickedSource=selectedRow('creditInvoiceCandidates',sources);
    setRibbonActions([
      has('credits.manage') ? {id:'newCredit',label:'Neue Gutschrift',icon:'bi-plus',primary:true,onClick:()=>openDocumentEditor('Gutschrift')} : null,
      {id:'openCredit',label:'Öffnen',icon:'bi-arrow-up-right',disabled:!picked,onClick:()=>openSelected('credits', rows, row=>openDocumentEditor('Gutschrift', row?.id))},
      has('credits.manage') ? {id:'creditFromInvoicePicker',label:'Aus Rechnung',icon:'bi-arrow-left',onClick:()=>pickedSource&&toNum(pickedSource.creditable_amount,0)>.005?createCreditFromInvoice(pickedSource):chooseCreditInvoice()} : null
    ]);
    content.innerHTML = tableSectionHtml('credits', rows, 'Gutschriften', 'Bereits angelegte Rechnungskorrekturen.', {collapsible:true})
      + tableSectionHtml('creditInvoiceCandidates', sources, 'Aus Rechnung gutschreiben', 'Rechnungen aller Kunden, einschließlich bezahlter Rechnungen. Rechnung auswählen oder über „Aus Rechnung“ suchen. Vollständig gutgeschriebene Rechnungen können nicht erneut korrigiert werden.');
    wireTable('credits', rows, row=>openDocumentEditor('Gutschrift', row?.id));
    wireTable('creditInvoiceCandidates', sources, row=>createCreditFromInvoice(row));
  }
  function renderReminders(){
    const reminders=state.cache.reminderDocuments||[];
    const candidates=state.cache.reminders||[];
    const pickedReminder=selectedRow('reminders',reminders);
    const pickedInvoice=selectedRow('reminderCandidates',candidates);
    setRibbonActions([
      has('reminders.manage') ? {id:'reminderFromInvoice',label:'Aus Rechnung',icon:'bi-exclamation-circle',primary:true,disabled:!pickedInvoice||toNum(pickedInvoice?.open_amount,0)<=0.005,onClick:()=>reminderFromSelectedInvoice(candidates,'reminderCandidates')} : null,
      {id:'openReminder',label:'Mahnung öffnen',icon:'bi-arrow-up-right',disabled:!pickedReminder,onClick:()=>openDocumentEditor('Mahnung',pickedReminder?.id)},
      {id:'openReminderInvoice',label:'Rechnung öffnen',icon:'bi-file-earmark-text',disabled:!pickedInvoice,onClick:()=>openDocumentEditor('Rechnung',pickedInvoice?.id)}
    ], 'Mahnungen');
    content.innerHTML=tableSectionHtml('reminders',reminders,'Mahnungen','Erstellte Mahnungen mit Stufe, Status, Bezugsrechnung und Betrag.',{collapsible:true})
      + tableSectionHtml('reminderCandidates',candidates,'Mahnbare Rechnungen','Überfällige, noch offene Rechnungen. Rechnung auswählen – der Ribbon aktiviert dann „Aus Rechnung".');
    wireTable('reminders',reminders,row=>openDocumentEditor('Mahnung',row?.id));
    wireTable('reminderCandidates',candidates,row=>openDocumentEditor('Rechnung',row?.id));
  }
  function financeOverviewHtml(options={}){
    const finance=state.cache.finance||{}; const summary=finance.summary||{};
    const openRows=finance.open_receivables||[]; const purchaseRows=finance.purchases||[]; const creditRows=finance.credits||[];
    const headingTitle=options.headingTitle || '';
    const headingSubtitle=options.headingSubtitle || '';
    const heading=headingTitle ? tabHeadingHtml(headingTitle, headingSubtitle) : '';
    return `${heading}
      <div class="finance-overview" aria-label="Finanzübersicht">
        <section class="finance-primary card" aria-labelledby="finance-open-title">
          <div class="finance-kicker">Auf einen Blick</div>
          <h3 id="finance-open-title">Offene Forderungen</h3>
          <div class="finance-primary-value">${fmtMoney(summary.open_receivables_total)}</div>
          <p class="muted">Noch zu erhalten, einschließlich aktueller Mahngebühren</p>
          <div class="finance-primary-secondary"><span>Zahlungseingänge</span><strong>${fmtMoney(summary.net_payments)}</strong><small>Gebuchte Zahlungen abzüglich Rückzahlungen</small></div>
        </section>
        <section class="finance-breakdown card" aria-labelledby="finance-revenue-title">
          <div class="finance-kicker">So setzt sich der Umsatz zusammen</div>
          <h3 id="finance-revenue-title">Umsatz nach Gutschriften</h3>
          <div class="finance-equation">
            <div><span>Abgeschlossene Rechnungen</span><strong>${fmtMoney(summary.invoice_total)}</strong></div>
            <div><span>− Abgeschlossene Gutschriften</span><strong>${fmtMoney(summary.credit_total)}</strong></div>
            <div class="finance-equation-total"><span>= Umsatz nach Gutschriften</span><strong>${fmtMoney(summary.net_invoiced_revenue)}</strong></div>
          </div>
        </section>
      </div>
      <div class="finance-additional">
        <div><span>Gutschriften in Vorbereitung</span><strong>${fmtMoney(summary.planned_credit_total)}</strong><small>Noch nicht im Umsatz berücksichtigt</small></div>
        <div><span>Materialeinkauf</span><strong>${fmtMoney(summary.material_purchase_total)}</strong><small>Gebuchte Wareneingänge</small></div>
      </div>
      <div class="info-box finance-note"><b>Hinweis:</b> Der ausgewiesene Umsatz ist kein betriebswirtschaftlicher Gewinn. Materialkosten stammen aus Wareneingängen; bei älteren Buchungen ohne gespeicherten Einkaufspreis wird der aktuell gepflegte Produkt-Einkaufspreis als Schätzung verwendet.</div>
      ${tableSectionHtml('financeOpen',openRows,'Offene Forderungen',`Davon ${fmtMoney(summary.open_invoice_total)} Rechnungsbetrag und ${fmtMoney(summary.open_reminder_fees)} aktuelle Mahngebühren.`)}
      ${tableSectionHtml('financePurchases',purchaseRows,'Materialeinkäufe','Wareneingänge mit dem beim Buchen gespeicherten Einkaufspreis. Alte Buchungen ohne Preis sind als Schätzung markiert.')}
      ${tableSectionHtml('financeCredits',creditRows,'Gutschriften','Abgeschlossene und noch in Vorbereitung befindliche Gutschriften.')}`;
  }
  function wireFinanceTables(){
    const finance=state.cache.finance||{};
    const openRows=finance.open_receivables||[]; const purchaseRows=finance.purchases||[]; const creditRows=finance.credits||[];
    wireTable('financeOpen',openRows,row=>openDocumentEditor('Rechnung',row?.id));
    wireTable('financePurchases',purchaseRows);
    wireTable('financeCredits',creditRows,row=>openDocumentEditor('Gutschrift',row?.id));
  }
  function renderFinance(){
    setRibbonActions([]);
    content.innerHTML=financeOverviewHtml({headingTitle:'Finanzen',headingSubtitle:'Kaufmännische Übersicht aus Rechnungen, Zahlungen, Gutschriften und Wareneingängen.'});
    wireFinanceTables();
  }
  function renderArchive(){
    const rows=state.cache.archive||[];
    const picked=selectedRow('archive',rows);
    const stockRows=state.cache.stockArchive||[];
    const stockPicked=selectedRow('stockArchive',stockRows);
    const stockFocus=Boolean(state.selected.stockArchive)&&!picked;
    const eternalRows=state.cache.eternalArchive||[];
    const eternalPicked=selectedRow('eternalArchive',eternalRows);
    const eternalVisible=eternalArchiveVisible();
    setRibbonActions([
      {id:'openArchived',label:'Öffnen',icon:'bi-arrow-up-right',disabled:stockFocus||eternalPicked||!picked,onClick:()=>openSelected('archive', rows, row=>openArchiveOrder(row.id))},
      has('archive.manage')&&!stockFocus&&!eternalPicked?{id:'moveArchiveForever',label:'Ins Ewigkeitsarchiv',icon:'bi-archive',disabled:!picked,onClick:()=>moveSelectedOrderToEternalArchive(rows)}:null,
      has('stock.adjust')&&stockFocus?{id:'moveStockForever',label:'Ins Ewigkeitsarchiv',icon:'bi-archive',disabled:!stockPicked,onClick:()=>stockArchiveEternalSelected(stockRows)}:null,
      has('stock.adjust')&&stockFocus?{id:'moveStockBack',label:'Zurück zur Lagerseite',icon:'bi-arrow-return-left',disabled:!stockPicked,onClick:()=>stockArchiveReturnSelected(stockRows)}:null,
      has('archive.manage')&&eternalVisible?{id:'restoreEternalArchive',label:'Zurückholen',icon:'bi-arrow-return-left',disabled:!eternalPicked,onClick:()=>restoreEternalArchiveEntry(eternalRows)}:null,
      {id:'openEternalArchive',label:'Ewigkeitsarchiv',icon:'bi-archive',active:eternalVisible,onClick:toggleEternalArchive}
    ]);
    const eternalSection=eternalVisible
      ? `<section class="card table-section-card"><div class="table-section-heading"><div><h3>Ewigkeitsarchiv</h3><p class="muted">Hierher verschobene Einträge sind geschützt. Die Belege eines Auftrags werden dabei ausgeblendet, nicht gelöscht – beim Zurückholen erscheinen sie wieder. Eintrag auswählen und über „Zurückholen" wieder in den normalen Bereich übernehmen.</p></div></div>${renderTable('eternalArchive',eternalRows)}</section>`
      : '';
    content.innerHTML=`${tableSectionHtml('archive', rows, 'Archiv', 'Alle Aufträge bleiben hier sichtbar. Beim Öffnen siehst du die zugehörigen Belege, gebuchte Mengen und Finanzübersicht.', {collapsible:true})}${tableSectionHtml('stockArchive', stockRows, 'Lagerarchiv', 'Archivierte Lagerbuchungen. Ins Ewigkeitsarchiv verschobene Einträge erscheinen im Ewigkeitsarchiv, alle anderen können zurück zur Lagerseite.')}${eternalSection}`;
    wireTable('archive', rows, row=>openArchiveOrder(row.id));
    wireTable('stockArchive', stockRows, null);
    if(eternalVisible) wireTable('eternalArchive', eternalRows, null);
  }

  function orderArchiveDashboardHtml(order){
    const cards=[
      ['Belege',order.document_count??0,'Erstellte Belege zum Auftrag'],
      ['Auftragswert',fmtMoney(order.order_value ?? order.net_total),'Summe der Auftragspositionen'],
      ['Fakturiert',fmtMoney(order.invoice_total),'Rechnungen zum Auftrag'],
      ['Offen',fmtMoney(order.open_total),'Noch nicht ausgeglichene Rechnungen'],
      ['Zahlungen',fmtMoney(order.paid_total),'Gebuchte Zahlungseingänge'],
      ['Gebucht',String(order.booked_quantity??0),'Menge aus gebuchten Lieferscheinen'],
      ['Erfüllung',`${Number(order.fulfillment_percent||0).toLocaleString('de-DE')} %`,'Gelieferte Menge im Verhältnis zum Auftrag']
    ];
    return `<div class="archive-detail-metrics">${cards.map(([title,value,hint])=>`<div class="card"><h3>${escapeHtml(title)}</h3><div class="metric">${escapeHtml(value)}</div><p class="muted finance-card-hint">${escapeHtml(hint)}</p></div>`).join('')}</div>`;
  }

  function orderItemsTableHtml(items,extraCols){
    const extras=Array.isArray(extraCols)?extraCols:[];
    const cols=[['article_number','Artikel'],['description','Position'],['quantity','Menge'],['unit','Einheit'],['unit_price','Einzelpreis'],...(extras.includes('tax_rate')?[['tax_rate','Steuersatz']]:[]),...(extras.includes('line_total')?[['line_total','Gesamt']]:[])];
    const body=(items||[]).map(item=>`<tr><td>${escapeHtml(item.article_number??'')}</td><td>${escapeHtml(item.description??item.product_name??'')}</td><td>${Number(item.quantity??0).toLocaleString('de-DE')}</td><td>${escapeHtml(unitLabel(item.unit))}</td><td>${fmtMoney(item.unit_price)}</td>${extras.includes('tax_rate')?`<td>${Number(item.tax_rate??0).toLocaleString('de-DE')} %</td>`:''}${extras.includes('line_total')?`<td>${fmtMoney((Number(item.quantity??0)||0)*(Number(item.unit_price??0)||0))}</td>`:''}</tr>`).join('');
    return `<div class="table-wrap"><table><thead><tr>${cols.map(([,l])=>`<th>${escapeHtml(l)}</th>`).join('')}</tr></thead><tbody>${body||`<tr><td colspan="${cols.length}" class="empty">Keine Positionen</td></tr>`}</tbody></table></div>`;
  }

  async function openArchiveOrder(orderId){
    try{
      const data=await api(`/api/v1/archive/orders/${orderId}`);
      const order=data.order||{};
      const docs=order.documents||[];
      const items=order.items||[];
      const docTable=renderTable('archiveDocuments',docs,{localTable:true,noColumnMenu:false});
      const itemTable=renderTable('archiveItems',items,{localTable:true,noColumnMenu:false});
      openModal(`Auftrag ${order.number||''}`, `
        <section class="archive-order-detail">
          <div class="archive-order-head">
            <div><h3>${escapeHtml(order.number||'Auftrag')}</h3><p class="muted">${escapeHtml(order.company||'')} · ${escapeHtml(order.status||'')}</p></div>
            <div class="status">${escapeHtml(order.order_type||'Auftrag')}</div>
          </div>
          ${orderArchiveDashboardHtml(order)}
          <section class="card table-section-card"><div class="table-section-heading"><div><h3>Belege zum Auftrag</h3><p class="muted">Alle bereits erzeugten Belege. Gespeicherte PDF-Dateien können direkt angesehen werden.</p></div></div>${docTable}<div class="modal-actions"><button type="button" class="button" id="openArchiveDocument" disabled>Beleg öffnen</button><button type="button" class="button primary" id="viewArchivePdf" disabled>PDF ansehen</button></div></section>
          <section class="card table-section-card"><div class="table-section-heading"><div><h3>Positionen und gebuchte Produkte</h3><p class="muted">Mengen, übernommene Einzelpreise und Steuersätze des Auftrags. Bei unverarbeiteten Aufträgen bleiben gebuchte Mengen und Finanzwerte entsprechend leer bzw. 0.</p></div></div>${itemTable}</section>
          <section class="card table-section-card"><div class="table-section-heading"><div><h3>Positionspreise der Belege</h3><p class="muted">Beleg auswählen, um die übernommenen Positionspreise im Detail zu sehen – so bleiben abweichende Auftragspreise auch nach dem Abschließen nachvollziehbar.</p></div></div><div id="archiveDocumentDetailPanel" class="order-detail-panel" hidden></div></section>
        </section><div class="modal-actions"><button type="button" class="button" id="closeArchiveOrder">Schließen</button></div>`, {maximized:true});
      wireTable('archiveDocuments',docs,row=>openDocumentEditor(row.doc_type,row.id),{localTable:true});
      wireTable('archiveItems',items,null,{localTable:true});
      const updateButtons=()=>{const row=selectedRow('archiveDocuments',docs); const openBtn=$('openArchiveDocument'); const pdfBtn=$('viewArchivePdf'); if(openBtn)openBtn.disabled=!row; if(pdfBtn)pdfBtn.disabled=!row||!row.has_pdf;};
      const docDetailPanel=$('archiveDocumentDetailPanel');
      const showArchiveDocumentDetail=async row=>{
        if(!docDetailPanel)return;
        if(!row){docDetailPanel.hidden=true;docDetailPanel.innerHTML='';return;}
        docDetailPanel.hidden=false;
        docDetailPanel.innerHTML='<p class="muted">Positionen werden geladen …</p>';
        try{
          const data=await api(`/api/v1/documents/${row.id}`);
          const doc=data.document||{};
          docDetailPanel.innerHTML=`<div class="order-detail-head"><strong>${escapeHtml(doc.number||row.number||'Beleg')}</strong><span class="muted">${escapeHtml(doc.doc_type||row.doc_type||'')} · ${escapeHtml(doc.status||row.status||'')}</span></div>${orderItemsTableHtml(doc.items||[],['tax_rate','line_total'])}`;
        }catch(err){docDetailPanel.innerHTML=`<p class="muted">Positionen konnten nicht geladen werden: ${escapeHtml(err.message||String(err))}</p>`;}
      };
      document.querySelector('table[data-table="archiveDocuments"]')?.addEventListener('click',()=>setTimeout(()=>{updateButtons();showArchiveDocumentDetail(selectedRow('archiveDocuments',docs));},0));
      updateButtons();
      showArchiveDocumentDetail(selectedRow('archiveDocuments',docs));
      $('openArchiveDocument')?.addEventListener('click',()=>{const row=selectedRow('archiveDocuments',docs); if(row)openDocumentEditor(row.doc_type,row.id);});
      $('viewArchivePdf')?.addEventListener('click',()=>{const row=selectedRow('archiveDocuments',docs); if(!row)return; if(!row.has_pdf)return toast('Für diesen Beleg ist keine PDF gespeichert.',true); openDocumentOutputInline(row.id,'PDF').catch(err=>toast(err.message,true));});
      $('closeArchiveOrder')?.addEventListener('click',closeModal);
    }catch(err){toast(err.message,true);}
  }

  async function restoreEternalArchiveEntry(rows){
    const row=selectedRow('eternalArchive',rows);
    if(!row)return toast('Bitte zuerst einen Eintrag auswählen.',true);
    if(!has('archive.manage')&&!String(row.entry_id||'').startsWith('movement-'))return toast('Du hast keine Berechtigung zum Verwalten des Archivs.',true);
    if(String(row.entry_id||'').startsWith('movement-'))return stockArchiveReturnFromEternalSelected(rows);
    if(!confirm(`${row.kind||'Eintrag'} ${row.number||''} aus dem Ewigkeitsarchiv zurückholen?`))return;
    try{
      await api('/api/v1/eternal-archive/restore',{method:'POST',body:JSON.stringify({entry_id:row.entry_id})});
      delete state.selected.eternalArchive;
      await Promise.allSettled([loadArchive(),loadOrders(),loadDeliveryNotes(),loadInvoices(),loadCredits(),loadReminders(),loadDashboard(),loadEternalArchive()]);
      toast('Eintrag wurde aus dem Ewigkeitsarchiv zurückgeholt.');
      if(state.activeTab==='archive')renderActiveTab();
    }catch(err){toast(err.message,true);}
  }

  async function moveSelectedOrderToEternalArchive(rows){
    const row=selectedRow('archive',rows);
    if(!row)return toast('Bitte zuerst einen Auftrag auswählen.',true);
    if(!confirm(`Auftrag ${row.number||''} wirklich ins Ewigkeitsarchiv verschieben? Der Auftrag bleibt geschützt und kann bei Bedarf zurückgeholt werden.`))return;
    try{
      await api(`/api/v1/archive/orders/${row.id}/forever`,{method:'POST',body:'{}'});
      delete state.selected.archive;
      await Promise.allSettled([loadArchive(),loadOrders(),loadInvoices(),loadCredits(),loadReminders(),loadDashboard()]);
      renderActiveTab();
      toast('Auftrag wurde ins Ewigkeitsarchiv verschoben.');
    }catch(err){toast(err.message,true);}
  }

  function openSelected(key, rows, handler){ const id=state.selected[key]; const row=rows.find(r=>String(rowIdentity(r))===String(id)); if(!row) return toast('Bitte zuerst einen Eintrag auswählen.', true); return handler(row); }

  async function companyDetails(companyId){ if(!companyId) return null; const d=await api(`/api/v1/companies/${companyId}`); const company=d.company;
    if(companyId&&(state.products||[]).length&&has('products.view')){ try{ const rel=await api(`/api/v1/companies/${companyId}/related`); company.customer_product_prices=(rel.products||[]).filter(p=>p.sale_price!==null&&p.sale_price!==undefined&&p.sale_price!=='').map(p=>({product_id:p.product_id, sale_price:p.sale_price})); }catch{} }
    return company; }

  function companyContactRowHtml(contact={}, canManage=true){
    const disabled=canManage?'':'disabled';
    return `<div class="company-contact-row" data-company-contact data-contact-id="${escapeHtml(contact.id||'')}"><label>Name<input data-contact-field="name" value="${escapeHtml(contact.name||'')}" placeholder="Vor- und Nachname" ${disabled}></label><label>Funktion<input data-contact-field="function" value="${escapeHtml(contact.function||'')}" placeholder="z. B. Einkauf" ${disabled}></label><label>E-Mail<input data-contact-field="email" type="email" value="${escapeHtml(contact.email||'')}" ${disabled}></label><label>Telefon<input data-contact-field="phone" value="${escapeHtml(contact.phone||'')}" ${disabled}></label><label class="check company-contact-default"><input type="radio" name="company_contact_default" data-contact-default ${contact.is_default?'checked':''} ${disabled}> Standard</label>${canManage?'<button type="button" class="button danger company-contact-remove" data-contact-remove>Löschen</button>':''}</div>`;
  }

  const ADDRESS_BREAK='↵';
  const printAddressText=value=>escapeHtml(String(value||'')).replaceAll(ADDRESS_BREAK,'<br>');
  const plainAddressText=value=>String(value||'').replaceAll(ADDRESS_BREAK,' ');
  function addressMiniPreview(row, form){
    const get=key=>row.querySelector(`[data-delivery-field="${key}"]`)?.value?.trim()||'';
    const name=get('company_name')||form.elements.name?.value||'';
    const city=[get('postal_code'),get('city')].filter(Boolean).join(' ');
    const lines=[name,get('street'),city,get('country')].filter(Boolean);
    const box=row.querySelector('[data-address-mini-preview]');
    if(box)box.innerHTML=lines.length?lines.map((line,index)=>`<div>${index===0?'<b>':''}${printAddressText(line)}${index===0?'</b>':''}</div>`).join(''):'<span class="muted">Adresse eingeben, um die Vorschau zu sehen.</span>';
  }
  function companyDeliveryAddressRowHtml(address={}, canManage=true){
    const disabled=canManage?'':'disabled';
    const field=(key,label,placeholder='')=>`<label>${escapeHtml(label)}<input data-delivery-field="${key}" value="${escapeHtml(address[key]||'')}" placeholder="${escapeHtml(placeholder)}" ${disabled}></label>`;
    const typeChecked=(key,legacy)=>address[key]!==undefined?Boolean(address[key]):String(address.address_type||'').toLowerCase().includes(legacy);
    return `<div class="company-address-row" data-company-delivery-address data-address-id="${escapeHtml(address.id||'')}">`
      +field('label','Bezeichnung', 'z. B. Niederlassung Nord')
      +`<label>Abweichender Firmenname<input data-delivery-field="company_name" value="${escapeHtml(address.company_name||'')}" placeholder="optional, z. B. Tochterfirma" ${disabled}></label>`
      +field('street','Straße / Hausnummer')
      +`<div class="company-address-city">${field('postal_code','PLZ')}${field('city','Ort')}</div>`
      +field('country','Land')
      +`<div class="company-address-types"><label class="check"><input type="checkbox" data-address-type="buyer" ${typeChecked('is_buyer','auftraggeber')?'checked':''} ${disabled}> Auftraggeber</label><label class="check"><input type="checkbox" data-address-type="billing" ${typeChecked('is_billing','rechnung')?'checked':''} ${disabled}> Rechnung</label><label class="check"><input type="checkbox" data-address-type="delivery" ${typeChecked('is_delivery','liefer')?'checked':''} ${disabled}> Lieferung</label></div>`
      +`<label class="check company-address-default"><input type="radio" name="company_address_default" data-address-default ${address.is_default?'checked':''} ${disabled}> Hauptadresse</label>`
      +(canManage?`<button type="button" class="button danger company-address-remove" data-address-remove title="Adresse entfernen" aria-label="Adresse entfernen">${ribbonIconHtml('bi-x-lg')}</button>`:'')
      +'</div>';
  }

  function collectCompanyDeliveryAddresses(form){
    const rows=[...form.querySelectorAll('[data-company-delivery-address]')];
    return rows.map((row,index)=>{
      const value=key=>row.querySelector(`[data-delivery-field="${key}"]`)?.value?.trim()||'';
      return {
        id: row.dataset.addressId ? Number(row.dataset.addressId) : null,
        label: value('label'),
        company_name: value('company_name'),
        street: value('street'),
        postal_code: value('postal_code'),
        city: value('city'),
        country: value('country'),
        is_buyer: Boolean(row.querySelector('[data-address-type="buyer"]')?.checked),
        is_billing: Boolean(row.querySelector('[data-address-type="billing"]')?.checked),
        is_delivery: Boolean(row.querySelector('[data-address-type="delivery"]')?.checked),
        is_default: Boolean(row.querySelector('[data-address-default]')?.checked) || (index===0 && !rows.some(r=>r.querySelector('[data-address-default]')?.checked)),
      };
    }).filter(entry=>entry.street||entry.postal_code||entry.city);
  }

  function collectCompanyContacts(form){    const rows=[...form.querySelectorAll('[data-company-contact]')];
    return rows.map((row,index)=>{
      const value=field=>row.querySelector(`[data-contact-field="${field}"]`)?.value?.trim()||'';
      return {
        id: row.dataset.contactId ? Number(row.dataset.contactId) : null,
        name: value('name'),
        function: value('function'),
        email: value('email'),
        phone: value('phone'),
        is_default: Boolean(row.querySelector('[data-contact-default]')?.checked) || (index===0 && !rows.some(r=>r.querySelector('[data-contact-default]')?.checked)),
      };
    });
  }

  function wireNumberHintFields(root=document){
    root.querySelectorAll('[data-auto-number-input],#companyForm input[name=customer_number],#companyForm input[name=supplier_number]').forEach(input=>{
      input.classList.add('auto-number-field');
      input.setAttribute('title','Leer lassen für automatische Vergabe nach Nummernkreis. Eigene Nummer eintragen für manuelle Vergabe.');
      if(input.dataset.numberResetWired)return;input.dataset.numberResetWired='1';
      const initial=input.value;
      input.addEventListener('contextmenu',event=>{
        if(input.disabled||input.readOnly||input.value===initial)return;
        event.preventDefault();event.stopPropagation();recordMenu?.remove();
        const menu=document.createElement('div');menu.className='record-context-menu dui-menu-surface';menu.setAttribute('role','menu');recordMenu=menu;
        const button=document.createElement('button');button.type='button';button.className='dui-button';button.setAttribute('role','menuitem');button.textContent='Nach Nummernkreis zurücksetzen';menu.append(button);
        button.onclick=async()=>{
          menu.remove();recordMenu=null;const form=input.form;if(!form)return;
          const kind=form.id==='productForm'?'product':form.id==='companyForm'?'company':form.id==='purchaseForm'?'purchase':form.id==='orderForm'?'order':'document';
          const query=new URLSearchParams({kind,field:input.name,doc_type:form.dataset.docType||form.order_type?.value||'Rechnung',series_id:form.article_series_id?.value||'',order_id:form.order_id?.value||''});
          try{const data=await api('/api/v1/numbers/reset-preview?'+query);if(!input.isConnected)return;input.value=data.number;input.dispatchEvent(new Event('input',{bubbles:true}));input.dispatchEvent(new Event('change',{bubbles:true}));input.focus();}catch(error){toast(error.message,true);}
        };
        document.body.append(menu);const scale=Number.parseFloat(getComputedStyle(document.body).zoom)||1,rect=menu.getBoundingClientRect();menu.style.left=Math.max(8,Math.min(event.clientX,innerWidth-rect.width-8))/scale+'px';menu.style.top=Math.max(8,Math.min(event.clientY,innerHeight-rect.height-8))/scale+'px';button.focus();
      });
    });
  }

  function customerPriceRowsHtml(products, prices, canManage){
    const rows=(Array.isArray(prices)?prices:[]).filter(p=>p&&p.product_id!==undefined&&p.product_id!==''&&p.sale_price!==null&&p.sale_price!==undefined&&p.sale_price!=='');
    const used=new Set(rows.map(r=>String(r.product_id)));
    const options=(selected)=>['<option value="">Produkt auswählen</option>']
      .concat(products.filter(p=>String(p.id)===String(selected)||!used.has(String(p.id)))
        .map(p=>'<option value="'+p.id+'" '+(String(p.id)===String(selected)?'selected':'')+'>'+escapeHtml(p.sku||'')+' – '+escapeHtml(p.name||'')+'</option>'))
      .join('');
    if(!rows.length) return '<div class="empty small-empty" id="customerPricesEmpty">Keine abweichenden Kundenpreise hinterlegt.</div>';
    return rows.map(r=>customerPriceRowHtml(r, options, canManage)).join('');
  }
  function customerPriceRowHtml(row, optionsFn, canManage){
    const sel=String(row.product_id??'');
    const price=row.sale_price??'';
    const disabled=canManage?'':'disabled';
    return '<div class="customer-price-row" data-customer-price>'
      +'<select name="cp_product_id" aria-label="Produkt" '+disabled+'>'+optionsFn(sel)+'</select>'
      +'<div class="item-price-field"><input name="cp_sale_price" class="item-price" inputmode="decimal" aria-label="Kundenpreis" placeholder="Listenpreis" value="'+escapeHtml(price===''?'':fmtMoneyInput(price))+'" '+disabled+'><span class="item-price-currency" aria-hidden="true">&euro;</span></div>'
      +(canManage?'<button type="button" class="button danger customer-price-remove" title="Zeile entfernen" aria-label="Zeile entfernen">'+ribbonIconHtml('bi-x-lg')+'</button>':'')
      +'</div>';
  }
  function collectCustomerPrices(form){
    return [...form.querySelectorAll('[data-customer-price]')].map(row=>{
      const pid=row.querySelector('select[name="cp_product_id"]').value;
      const raw=row.querySelector('input[name="cp_sale_price"]').value;
      return {product_id:pid?Number(pid):null, sale_price:raw.trim()===''?null:toNum(raw,0)};
    }).filter(e=>e.product_id);
  }
  function openCompanyEditor(row=null) {
    return openSingleEditor(() => showCompanyEditor(row), false);
  }

  async function showCompanyEditor(row=null){
    try{
      const canManage=has('companies.manage');
      if(!row?.id&&!canManage)return toast('Für das Anlegen von Unternehmen fehlt die Berechtigung.',true);
      if(canManage&&!(state.cache.presets||[]).length) await loadPresets();
      if(!(state.products||[]).length&&has('products.view')){ try{ await loadProducts(); }catch{} }
      const company=row?.id ? (await companyDetails(row.id)) : {};
      const attachments=company?.id ? await getAttachments('company',company.id) : [];
      const contacts=Array.isArray(company.contacts)?company.contacts:[];
      const companyAddresses=(company.addresses||[]).length?company.addresses:[{label:'Hauptadresse',country:'Deutschland',is_default:true,is_buyer:true,is_billing:true,is_delivery:true,city:company.city||''}];
      const presetOptions=(type,value)=>`<option value="">Standard für ${escapeHtml(type)}</option>`+(state.cache.presets||[]).filter(p=>p.active!==false&&p.active!==0&&(p.applies_to===type||p.applies_to==='Alle Belege')).map(p=>`<option value="${escapeHtml(p.name)}" ${String(value||'')===String(p.name)?'selected':''}>${escapeHtml(p.name)}</option>`).join('');
      openModal(company?.id?'Unternehmen bearbeiten':'Unternehmen neu', `<form id="companyForm" class="form-grid company-editor master-data-editor">
        <section class="editor-section"><h3>Stammdaten</h3><div class="grid-2"><label>Name<input name="name" value="${escapeHtml(company.name||'')}" required></label><label>Ort<input name="city" value="${escapeHtml(company.city||'')}"></label></div><div class="grid-3 company-number-grid"><label>Kundennummer<input name="customer_number" data-auto-number-input value="${escapeHtml(company.customer_number||'')}" placeholder="Automatisch nach Nummernkreis"></label><label>Lieferantennummer<input name="supplier_number" data-auto-number-input value="${escapeHtml(company.supplier_number||'')}" placeholder="Automatisch nach Nummernkreis"></label><label>USt-ID<input name="vat_id" value="${escapeHtml(company.vat_id||'')}"></label></div><div class="grid-3"><label class="check"><input type="checkbox" name="is_customer" ${company.is_customer!==false?'checked':''}> Kunde</label><label class="check"><input type="checkbox" name="is_supplier" ${company.is_supplier?'checked':''}> Lieferant</label><label>Status<select name="status"><option value="active">Aktiv</option><option value="inactive">Inaktiv</option></select></label></div><label class="check tax-exempt-check"><input type="checkbox" name="tax_exempt" ${company.tax_exempt?'checked':''}> Keine Mehrwertsteuer berechnen (steuerbefreit)</label></section>
        <section class="editor-section company-delivery-addresses-section"><div class="section-title-row"><div><h3>Adressen</h3><p class="muted">Eine Adresse kann Auftraggeber-, Rechnungs- und Lieferadresse gleichzeitig sein. Bei nur einer Adresse wird sie automatisch für alle Belegarten verwendet; bei mehreren Adressen wählt der jeweilige Beleg die passende Adresse vor.</p></div>${canManage?'<button type="button" class="button" id="addCompanyDeliveryAddress">Adresse hinzufügen</button>':''}</div><div id="companyDeliveryAddressRows" class="company-address-list">${companyAddresses.length?companyAddresses.map(address=>companyDeliveryAddressRowHtml(address,canManage)).join(''):'<div class="empty small-empty" id="companyDeliveryAddressesEmpty">Keine Adressen hinterlegt.</div>'}</div></section>
        <section class="editor-section company-contacts-section"><div class="section-title-row"><div><h3>Ansprechpartner</h3><p class="muted">Beliebig viele Ansprechpartner hinterlegen. Der Standardansprechpartner wird für die optionalen Ansprechpartner-Spalten in den Tabellen verwendet.</p></div>${canManage?'<button type="button" class="button" id="addCompanyContact">Ansprechpartner hinzufügen</button>':''}</div><div id="companyContactRows" class="company-contact-list">${contacts.length?contacts.map(contact=>companyContactRowHtml(contact,canManage)).join(''):'<div class="empty small-empty" id="companyContactsEmpty">Keine Ansprechpartner hinterlegt.</div>'}</div></section>
        <section class="editor-section"><h3>Belegvorgaben</h3><div class="grid-2"><label>Rechnungs-Preset<select name="invoice_preset_name">${presetOptions('Rechnung',company.invoice_preset_name)}</select></label><label>Lieferschein-Preset<select name="delivery_preset_name">${presetOptions('Lieferschein',company.delivery_preset_name)}</select></label><label>Gutschrift-Preset<select name="credit_preset_name">${presetOptions('Gutschrift',company.credit_preset_name)}</select></label><label>Auftragsbestätigungs-Preset<select name="order_confirmation_preset_name">${presetOptions('Auftragsbestätigung',company.order_confirmation_preset_name)}</select></label></div><div class="grid-4"><label>Rabatt %<input name="discount_percent" inputmode="decimal" value="${escapeHtml(company.discount_percent??0)}"></label><label>Zahlungsziel Tage<input name="payment_days" type="number" min="0" step="1" value="${escapeHtml(company.payment_days??14)}"></label><label>Skonto %<input name="cash_discount_percent" inputmode="decimal" value="${escapeHtml(company.cash_discount_percent??0)}"></label><label>Skontofrist Tage<input name="cash_discount_days" type="number" min="0" step="1" value="${escapeHtml(company.cash_discount_days??0)}"></label></div><div class="grid-2"><label>Zahlungsbedingungen Vorlage<textarea name="payment_text" placeholder="z. B. Zahlbar innerhalb von {ZAHLUNGSZIEL} Tagen.">${escapeHtml(company.payment_text||'')}</textarea></label><label>Lieferbedingungen Vorlage<textarea name="delivery_terms" placeholder="z. B. frei Haus, Lieferung ab Werk, Versand per Spedition">${escapeHtml(company.delivery_terms||'')}</textarea></label></div><label>Skontobedingungen Vorlage<textarea name="skonto_text" placeholder="Nur bei aktiviertem Skonto sichtbar">${escapeHtml(company.skonto_text||'')}</textarea></label></section>
        <section class="editor-section customer-prices-section"><div class="section-title-row"><div><h3>Kundenpreise</h3><p class="muted">Abweichende Verkaufspreise je Produkt. Aufträge und Belege füllen diesen Preis automatisch vor – leer bedeutet Listenpreis.</p></div></div><div id="customerPriceRows" class="customer-price-list">${customerPriceRowsHtml(state.products||[], company.customer_product_prices||[], canManage)}</div>${canManage?'<button type="button" class="button" id="addCustomerPrice">Produkt hinzufügen</button>':''}</section><section class="editor-section"><h3>Interne Angaben</h3><label>Notizen<textarea name="notes">${escapeHtml(company.notes||'')}</textarea></label></section>${attachmentPanelHtml('company',company?.id,attachments,canManage,'company')}<div class="modal-actions"><div class="document-action-group document-action-right"><button type="button" class="button" id="cancelModal">${canManage?'Abbrechen':'Schließen'}</button>${canManage?'<button class="button primary" type="submit">Speichern</button>':''}</div></div></form>`, {wide:true});
      const form=$('companyForm');
      form.__workspaceTools={customActions:[{id:'company-address',label:'Adresse hinzufügen',group:'Adressen',disabled:!canManage},{id:'company-contact',label:'Ansprechpartner hinzufügen',group:'Kontakte',disabled:!canManage},{id:'company-price',label:'Kundenpreis hinzufügen',group:'Preise',disabled:!canManage},{id:'attachments',label:'Anhänge',group:'Weitere Aktionen'}],run(action){const ids={'company-address':'addCompanyDeliveryAddress','company-contact':'addCompanyContact','company-price':'addCustomerPrice'};if(ids[action])form.querySelector('#'+ids[action])?.click();else if(action==='attachments')form.querySelector('[data-attachment-panel]')?.scrollIntoView({block:'center'});}};
      form.status.value=company.status||'active'; $('cancelModal').onclick=closeModal;
      const presetSection=[...form.querySelectorAll('.editor-section')].find(section=>section.querySelector('select[name="invoice_preset_name"]'));
      presetSection?.insertAdjacentHTML('beforeend',`<div class="grid-2"><label>Standardsprache für neue Belege<select name="document_language"><option value="de">Deutsch</option><option value="en">English</option></select></label><span class="field-hint">Kann in jedem einzelnen Beleg abweichend gewählt werden.</span></div><details class="language-variant-panel" ${['payment_text_en','skonto_text_en','delivery_terms_en'].some(key=>String(company[key]||'').trim())?'open':''}><summary>Englische Varianten für dieses Unternehmen</summary><div class="grid-2"><label>Payment terms<textarea name="payment_text_en">${escapeHtml(company.payment_text_en||'')}</textarea></label><label>Delivery terms<textarea name="delivery_terms_en">${escapeHtml(company.delivery_terms_en||'')}</textarea></label></div><label>Cash discount terms<textarea name="skonto_text_en">${escapeHtml(company.skonto_text_en||'')}</textarea></label></details>`);
      if(form.document_language)form.document_language.value=String(company.document_language||'de')==='en'?'en':'de';
      for(const field of ['payment_text','delivery_terms','skonto_text','payment_text_en','delivery_terms_en','skonto_text_en']){const control=form.elements[field];if(control)control.closest('label').hidden=true;}
      const oldLanguagePanel=presetSection?.querySelector('.language-variant-panel');if(oldLanguagePanel)oldLanguagePanel.hidden=true;
      presetSection?.insertAdjacentHTML('beforeend','<p class="muted">Belegtexte, Fußbereich und Gestaltung bearbeiten Sie über „Vorlage gestalten“ beim jeweiligen Belegtyp.</p>');
      if(canManage&&company.id)for(const [field,type]of Object.entries({invoice_preset_name:'Rechnung',delivery_preset_name:'Lieferschein',credit_preset_name:'Gutschrift',order_confirmation_preset_name:'Auftragsbestätigung'})){const select=form.elements[field];const button=document.createElement('button');button.type='button';button.className='button';button.textContent='Vorlage gestalten';button.onclick=()=>{const rows=state.cache.presets||[];const row=rows.find(p=>p.name===select.value)||rows.find(p=>p.is_default&&p.applies_to===type)||rows.find(p=>p.is_default&&p.applies_to==='Alle Belege')||{};void openBelegDesigner({row,companyId:company.id,type,company,saved(result){if(![...select.options].some(o=>o.value===result.name))select.add(new Option(result.name,result.name));select.value=result.name;}});};select?.parentElement.append(button);}

      wireNumberHintFields(form);
      if(!canManage) form.querySelectorAll('input,select,textarea').forEach(el=>el.disabled=true);
      if(company?.id) wireAttachmentPanel('company',company.id,canManage,'company',async()=>openCompanyEditor({id:company.id}));
      const contactRows=$('companyContactRows');
      const addressRows=$('companyDeliveryAddressRows');
      const updateAddressEmpty=()=>{
        const hasRows=Boolean(addressRows?.querySelector('[data-company-delivery-address]'));
        addressRows?.querySelector('#companyDeliveryAddressesEmpty')?.remove();
        if(addressRows&&!hasRows) addressRows.insertAdjacentHTML('beforeend','<div class="empty small-empty" id="companyDeliveryAddressesEmpty">Keine weiteren Lieferadressen hinterlegt.</div>');
      };
      if(canManage){
        $('addCompanyDeliveryAddress')?.addEventListener('click',()=>{
          addressRows?.querySelector('#companyDeliveryAddressesEmpty')?.remove();
          addressRows?.insertAdjacentHTML('beforeend',companyDeliveryAddressRowHtml({country:'Deutschland',is_buyer:true,is_billing:true,is_delivery:true},true));
          if(addressRows?.querySelectorAll('[data-company-delivery-address]').length===1) addressRows.querySelector('[data-address-default]').checked=true;
        });
        addressRows?.addEventListener('click',ev=>{
          const button=ev.target.closest('[data-address-remove]');
          if(!button)return;
          button.closest('[data-company-delivery-address]')?.remove();
          updateAddressEmpty();
        });
      }
      const updateContactEmpty=()=>{
        const hasRows=Boolean(contactRows?.querySelector('[data-company-contact]'));
        contactRows?.querySelector('#companyContactsEmpty')?.remove();
        if(contactRows&&!hasRows) contactRows.insertAdjacentHTML('beforeend','<div class="empty small-empty" id="companyContactsEmpty">Keine Ansprechpartner hinterlegt.</div>');
      };
      if(canManage){
        $('addCompanyContact')?.addEventListener('click',()=>{
          contactRows?.querySelector('#companyContactsEmpty')?.remove();
          contactRows?.insertAdjacentHTML('beforeend',companyContactRowHtml({},true));
          if(contactRows?.querySelectorAll('[data-company-contact]').length===1) contactRows.querySelector('[data-contact-default]').checked=true;
        });
        contactRows?.addEventListener('click',ev=>{
          const button=ev.target.closest('[data-contact-remove]');
          if(!button)return;
          const removed=button.closest('[data-company-contact]');
          const wasDefault=Boolean(removed?.querySelector('[data-contact-default]')?.checked);
          removed?.remove();
          if(wasDefault) contactRows.querySelector('[data-contact-default]')?.click();
          updateContactEmpty();
        });
      }
      const priceRows=$('customerPriceRows');
      const updatePriceEmpty=()=>{
        const hasRows=Boolean(priceRows?.querySelector('[data-customer-price]'));
        priceRows?.querySelector('#customerPricesEmpty')?.remove();
        if(priceRows&&!hasRows) priceRows.insertAdjacentHTML('beforeend','<div class="empty small-empty" id="customerPricesEmpty">Keine abweichenden Kundenpreise hinterlegt.</div>');
      };
      if(canManage){
        $('addCustomerPrice')?.addEventListener('click',()=>{
          priceRows?.querySelector('#customerPricesEmpty')?.remove();
          const existing=[...(priceRows?.querySelectorAll('select[name="cp_product_id"]')||[])].map(sel=>sel.value);
          const p=(state.products||[]).find(prod=>!existing.includes(String(prod.id)));
          if(!p) return toast('Alle Produkte sind bereits zugeordnet.',true);
          priceRows?.insertAdjacentHTML('beforeend',customerPriceRowHtml({product_id:p.id,sale_price:''}, (selected)=>'<option value="'+p.id+'" selected>'+escapeHtml(p.sku||'')+' – '+escapeHtml(p.name||'')+'</option>', true));
          enhanceSearchableSelects(priceRows);
        });
        priceRows?.addEventListener('click',ev=>{
          const button=ev.target.closest('.customer-price-remove');
          if(!button)return;
          button.closest('[data-customer-price]')?.remove();
          updatePriceEmpty();
        });
      }
      form.onsubmit=async ev=>{
        ev.preventDefault(); if(!canManage)return;
        const fd=new FormData(form); const payload=Object.fromEntries(fd.entries());
        payload.is_customer=form.is_customer.checked; payload.is_supplier=form.is_supplier.checked; payload.tax_exempt=form.tax_exempt.checked;
        payload.contacts=collectCompanyContacts(form); delete payload.company_contact_default;
        payload.addresses=collectCompanyDeliveryAddresses(form);
        if(company.id) payload.customer_product_prices=collectCustomerPrices(form);
        if(payload.contacts.some(contact=>!contact.name)) return toast('Bitte bei jedem Ansprechpartner einen Namen eintragen oder die leere Zeile löschen.',true);
        payload.discount_percent=toNum(payload.discount_percent,0); payload.payment_days=Math.max(0,Math.trunc(toNum(payload.payment_days,14))); payload.cash_discount_percent=toNum(payload.cash_discount_percent,0); payload.cash_discount_days=Math.max(0,Math.trunc(toNum(payload.cash_discount_days,0)));
        if(!payload.city) payload.city=payload.addresses.find(a=>a.city)?.city||'';
        try{ if(company.id) await api(`/api/v1/companies/${company.id}`,{method:'PUT',body:JSON.stringify(payload)}); else await api('/api/v1/companies',{method:'POST',body:JSON.stringify(payload)}); closeModal(); await loadCompanies(); renderActiveTab(); toast('Unternehmen gespeichert.'); }catch(err){toast(err.message,true);}
      };
    }catch(err){toast(err.message||String(err),true);}
  }
  async function openProductEditor(row=null){
    try{
      if(!state.products.length && has('products.view')) await loadProducts();
      if(!state.units.length) await loadUnits();
      if(!(state.cache.taxes||[]).length) { try{ await loadTaxes(); }catch{} }
      const product=row?.id ? (await api(`/api/v1/products/${row.id}`)).product : {};
      const canManage=has('products.manage');
      const sku=product.sku||product.article_number||'';
      const unit=product.unit_code||product.unit||'pcs';
      const ekQty=Math.max(1e-9,toNum(product.purchase_price_qty,1)||1);
      const salesPrice=product.sales_price??product.sale_price??0;
      const originalBom=new Map((product.bom||[]).map(x=>[String(x.product_id),toNum(x.quantity,0)]));
      const bomItems=(product.bom||[]).map(x=>({product_id:String(x.product_id),quantity:toNum(x.quantity,1)}));
      const usedIn=product.used_in||[];
      const attachments=product?.id ? await getAttachments('product',product.id) : [];
      const priceHistory=product?.purchase_price_history||[];
      const taxOptions=documentTaxOptionsHtml(product.tax_rate??0);
      const disabled=canManage?'':'disabled';
      openModal(product?.id?'Produkt bearbeiten':'Produkt neu', `<form id="productForm" class="form-grid product-editor document-shell"><div class="paper document-form-surface"><div class="document-editor-headline"><div><span class="document-editor-kicker">Produkteditor</span><h2 class="document-editor-title">${escapeHtml(product.name||'Neues Produkt')}</h2><p class="muted">Stammdaten, Preise, Bestand und Stückliste an einem Ort.</p></div></div>
        <section class="editor-section product-master-section">
          <div class="section-title-row"><div><h3>Stammdaten</h3><p class="muted">Eindeutige Identifikation und Beschreibung.</p></div></div>
          <div class="grid-3 product-master-grid">
            <label class="product-number-field">Artikelnummer<input name="sku" data-auto-number-input value="${escapeHtml(sku)}" placeholder="Automatisch nach Nummernkreis" ${product?.id?'required':''} ${disabled}></label>
            <label class="product-name-field">Name<input name="name" value="${escapeHtml(product.name||'')}" required ${disabled}></label>
            <label class="product-series-field">Nummernkreis<select name="article_series_id" data-article-series ${disabled}>${articleSeriesOptionsHtml(product.article_series_id||'')}</select><span class="field-hint" data-series-hint>${escNumHint((state.cache.articleSeries||[]).find(s=>String(s.id)===String(product.article_series_id||'')))}</span></label>
            <label>EAN / GTIN<input name="ean_gtin" value="${escapeHtml(product.ean_gtin||'')}" ${disabled}></label>
          </div>
          <label>Beschreibung<textarea name="description" ${disabled}>${escapeHtml(product.description||'')}</textarea></label>
        </section>
        <section class="editor-section product-commercial-section"><div class="section-title-row"><div><h3>Preise und Lagerführung</h3><p class="muted">Verkaufs- und Einkaufskonditionen sowie Bestandsparameter.</p></div></div><div class="product-values-grid">
            <label>Einheit<select name="unit_code" ${disabled}>${unitOptionsHtml(unit)}</select></label>
            <label>Verkaufspreis<div class="money-input"><input name="sales_price" inputmode="decimal" value="${escapeHtml(fmtMoneyInput(salesPrice))}" ${disabled}><span>€</span></div></label>
            <label class="product-purchase-price-field">Einkaufspreis<div class="price-bundle-field"><div class="money-input"><input name="purchase_price" inputmode="decimal" value="${escapeHtml(fmtMoneyInput(toNum(product.purchase_price,0)*ekQty))}" ${disabled}><span>€</span></div><div class="price-basis-control"><span>Preis gilt für</span><input name="purchase_price_qty" type="number" min="0.001" step="any" value="${escapeHtml(ekQty)}" ${disabled} aria-label="Einkaufspreis gilt für diese Menge"><b class="price-basis-unit">${escapeHtml(unitLabel(unit))}</b></div></div><span class="field-hint" data-ek-hint></span></label>
            <label>Steuersatz<select name="tax_rate" ${disabled}>${taxOptions}</select></label>
            <label>Mindestbestand<input name="min_stock" type="number" min="0" step="0.01" value="${escapeHtml(product.min_stock??product.minimum_stock??0)}" ${disabled}></label>
            <label>Status<select name="status" ${disabled}><option value="active">Aktiv</option><option value="inactive">Inaktiv</option><option value="blocked">Gesperrt</option><option value="discontinued">Auslaufartikel</option></select></label>
          </div>
          <label class="check product-service-check" data-service-toggle><input type="checkbox" name="is_service" value="1" ${Number(product.is_service||0)?'checked':''} ${disabled}> <b>Dienstleistung</b>
            <span class="field-hint">Dienstleistungen führen keinen Bestand: sie werden weder reserviert noch gebucht, erscheinen nicht im Lager und lassen sich nicht als Bestandteil in eine Stückliste aufnehmen.</span>
          </label>
          ${product?.id?`<div class="product-stock-summary"><div><span>Bestand</span><b>${escapeHtml(toNum(product.physical_stock??product.stock,0).toLocaleString('de-DE'))}</b></div><div><span>Reserviert</span><b>${escapeHtml(toNum(product.reserved_stock??product.reserved,0).toLocaleString('de-DE'))}</b></div><div><span>Verfügbar</span><b>${escapeHtml(toNum(product.available_stock,0).toLocaleString('de-DE'))}</b></div><div><span>Theoretisch</span><b>${escapeHtml(toNum(product.theoretical_stock,0).toLocaleString('de-DE',{maximumFractionDigits:3}))}</b></div></div>`:''}
          ${product?.id&&priceHistory.length?`<div class="purchase-history-hint muted">Letzter Wareneingangspreis: <b>${fmtMoney(priceHistory[0].unit_cost)}</b>${priceHistory[0].supplier_name?` · ${escapeHtml(priceHistory[0].supplier_name)}`:''} · ${escapeHtml(fmtDateCell(priceHistory[0].created_at))}</div>`:''}
        </section>
        <section class="editor-section bom-section">
          <div class="section-title-row"><div><h3>Stückliste / Bestandteile</h3><p class="muted">Die Stückliste bestimmt den theoretisch herstellbaren Bestand. Wird diese Option im Lieferschein gewählt, werden nur die benötigten Einzelteile ausgebucht; der Bestand des Hauptprodukts bleibt unverändert.</p></div>${canManage?'<button type="button" class="button" id="addBomItem">Bestandteil hinzufügen</button>':''}</div>
          <div class="bom-head"><span>Bestandteil</span><span>Menge je Hauptprodukt</span><span></span></div>
          <div id="bomRows"></div>
          <div id="bomEmpty" class="empty small-empty">Keine Bestandteile hinterlegt.</div>
        </section>
        ${usedIn.length?`<section class="editor-section"><h3>Dieses Produkt wird verwendet in</h3><div class="table-wrap"><table data-table-width-key="productUsage"><thead><tr><th>Artikelnummer</th><th>Produkt</th><th>Menge</th></tr></thead><tbody>${usedIn.map(x=>`<tr><td>${escapeHtml(x.article_number||'')}</td><td>${escapeHtml(x.name||'')}</td><td>${escapeHtml(toNum(x.quantity,0).toLocaleString('de-DE'))}</td></tr>`).join('')}</tbody></table></div></section>`:''}
        ${product?.id&&priceHistory.length?`<section class="editor-section"><h3>Einkaufspreis-Verlauf</h3><p class="muted">Die letzten Wareneingänge mit erfasstem Einkaufspreis, beginnend mit dem neuesten.</p><div class="table-wrap"><table data-table-width-key="purchasePriceHistory"><thead><tr><th>Datum</th><th>Lieferant</th><th>Menge</th><th>EK-Preis</th><th>Bestellung</th></tr></thead><tbody>${priceHistory.map(entry=>{const manual=!entry.po_number;return `<tr${manual?' class="muted-row"':''}><td>${escapeHtml(fmtDateCell(entry.created_at))}</td><td>${manual?'Manuelle Buchung':escapeHtml(entry.supplier_name||'—')}</td><td>${escapeHtml(toNum(entry.quantity,0).toLocaleString('de-DE'))}</td><td>${fmtMoney(entry.unit_cost)}</td><td>${manual?'—':escapeHtml(entry.po_number||'')}</td></tr>`;}).join('')}</tbody></table></div></section>`:''}
        <section class="editor-section"><h3>Interne Angaben</h3><label>Notizen<textarea name="notes" ${disabled}>${escapeHtml(product.notes||'')}</textarea></label><label>Notizen auf Englisch <span class="field-hint">Optional; Produktname und Stammbeschreibung werden ausdrücklich nicht übersetzt.</span><textarea name="notes_en" ${disabled}>${escapeHtml(product.notes_en||'')}</textarea></label>${attachmentPanelHtml('product',product?.id,attachments,canManage,'product')}</section></div>
        <div class="modal-actions document-editor-actions no-print"><div class="document-action-group document-action-right"><button type="button" class="button" id="cancelModal">${canManage?'Abbrechen':'Schließen'}</button>${canManage?'<button class="button primary">Speichern</button>':''}</div></div>
      </form>`, {wide:true,maximized:true});
      const form=$('productForm');
      // Nummernkreise und Standardkreis nachladen, damit das Dropdown die naechste
      // Nummer je Kreis anzeigen kann. Erst nach der Formular-Referenz, weil hier
      // auf das Select-Element zugegriffen wird.
      if(has('settings.manage')){
        if(!(state.cache.articleSeries||[]).length){ try{ await loadArticleSeries(); }catch{} }
        if(!(state.cache.numberSequences||[]).length){ try{ await loadNumberSequences(); }catch{} }
        const seriesSelect=form.querySelector('[data-article-series]');
        if(seriesSelect) seriesSelect.innerHTML=articleSeriesOptionsHtml(product.article_series_id||'');
      }
      form.status.value=product.status||'active';
      // Dienstleistung schaltet die beiden Felder ab, die nur fuer lagerfuehrende
      // Ware sinnvoll sind: Mindestbestand und Stueckliste.
      const serviceCheck=form.querySelector('[name="is_service"]');
      const applyServiceState=()=>{
        const on=!!serviceCheck?.checked;
        const minStock=form.querySelector('[name="min_stock"]');
        if(minStock){ minStock.disabled=on||!canManage; if(on) minStock.value='0'; }
        form.querySelector('.bom-section')?.classList.toggle('service-hidden',on);
        $('addBomItem')?.toggleAttribute('disabled',on);
      };
      serviceCheck?.addEventListener('change',applyServiceState);
      applyServiceState();
      $('cancelModal').onclick=closeModal;
      wireNumberHintFields(form);
      if(product?.id) wireAttachmentPanel('product',product.id,canManage,'product',async()=>openProductEditor({id:product.id}));
      const candidateProducts=()=> (state.products||[]).filter(p=>String(p.id)!==String(product.id||'') && !Number(p.is_service||0) && (p.status==='active'||bomItems.some(b=>String(b.product_id)===String(p.id))));
      const renderBom=()=>{
        const rows=$('bomRows'); const empty=$('bomEmpty');
        if(!rows)return;
        rows.innerHTML=bomItems.map((item,idx)=>{
          const options='<option value="">Bestandteil wählen</option>'+candidateProducts().map(p=>`<option value="${p.id}" ${String(item.product_id)===String(p.id)?'selected':''}>${escapeHtml(p.sku||p.article_number||'')} · ${escapeHtml(p.name||'')}</option>`).join('');
          return `<div class="bom-row" data-idx="${idx}"><select class="bom-product" ${disabled}>${options}</select><input class="bom-quantity" type="number" min="0" step="any" value="${escapeHtml(item.quantity||1)}" ${disabled}><button type="button" class="button danger bom-remove" ${disabled}>×</button></div>`;
        }).join('');
        empty?.classList.toggle('hidden',bomItems.length>0);
        rows.querySelectorAll('.bom-row').forEach(el=>{
          const idx=Number(el.dataset.idx);
          el.querySelector('.bom-product')?.addEventListener('change',ev=>{bomItems[idx].product_id=ev.target.value;});
          el.querySelector('.bom-quantity')?.addEventListener('input',ev=>{bomItems[idx].quantity=toNum(ev.target.value,0);});
          el.querySelector('.bom-remove')?.addEventListener('click',()=>{bomItems.splice(idx,1);renderBom();});
        });
      };
      $('addBomItem')?.addEventListener('click',()=>{bomItems.push({product_id:'',quantity:1});renderBom();});
      renderBom();
      for(const name of ['sales_price','purchase_price']){
        form[name]?.addEventListener('blur',ev=>{ev.target.value=fmtMoneyInput(ev.target.value);});
      }
      // Preisbündelung: "520 pro1000 kg" statt "0,52 pro kg". Speichern
      // rechnet auf den Preis je Einheit herunter, hier nur der Hinweis.
      const updateEkHint=()=>{
        const hint=form.querySelector('[data-ek-hint]'); if(!hint)return;
        const qty=Math.max(1e-9,toNum(form.purchase_price_qty?.value,1)||1);
        hint.textContent=qty>1?`entspricht ${fmtMoney(toNum(form.purchase_price?.value,0)/qty)} je ${unit}`:'';
      };
      form.purchase_price_qty?.addEventListener('input',updateEkHint);
      form.purchase_price?.addEventListener('input',updateEkHint);
      form.unit_code?.addEventListener('change',()=>{const label=form.querySelector('.price-basis-unit');if(label)label.textContent=unitLabel(form.unit_code.value);updateEkHint();});
      updateEkHint();
      if(!canManage)return;
      form.querySelector('[data-article-series]')?.addEventListener('change',ev=>{
        const pickedSeries=(state.cache.articleSeries||[]).find(s=>String(s.id)===String(ev.target.value||''));
        const hint=form.querySelector('[data-series-hint]');
        if(hint) hint.textContent=pickedSeries ? escNumHint(pickedSeries) : `Standard: ${articleSeriesNextNumber(null)||'Nummernkreis der Einstellungen'}`;
      });
      form.onsubmit=async ev=>{
        ev.preventDefault();
        const desired=new Map();
        for(const item of bomItems){
          const component=String(item.product_id||'').trim(); const quantity=toNum(item.quantity,0);
          if(!component) continue;
          if(quantity<=0)return toast('Die Menge eines Bestandteils muss größer als 0 sein.',true);
          if(desired.has(component))return toast('Jeder Bestandteil darf nur einmal in der Stückliste vorkommen.',true);
          desired.set(component,quantity);
        }
        const payload=Object.fromEntries(new FormData(form).entries());
        payload.sku=String(payload.sku||'').trim();
        payload.sales_price=toNum(payload.sales_price);
        payload.purchase_price=toNum(payload.purchase_price);
        const ekBasis=Math.max(1e-9,toNum(payload.purchase_price_qty,1)||1);
        payload.purchase_price_qty=ekBasis;
        payload.purchase_price=Math.round((payload.purchase_price/ekBasis)*1e6)/1e6;
        payload.min_stock=toNum(payload.min_stock);
        payload.is_service=form.querySelector('[name="is_service"]')?.checked?1:0;
        payload.tax_rate=toNum(payload.tax_rate,0);
        try{
          const data=product.id
            ? await api(`/api/v1/products/${product.id}`,{method:'PUT',body:JSON.stringify(payload)})
            : await api('/api/v1/products',{method:'POST',body:JSON.stringify(payload)});
          const productId=data.product.id;
          // Bei einem neu angelegten Produkt ist der Stammdatensatz bereits
          // gespeichert, bevor die einzelnen Stücklistenaufrufe folgen. Falls
          // dabei ein Netzwerk-/Validierungsfehler auftritt, muss ein erneuter
          // Klick denselben Artikel weiterbearbeiten statt einen Duplikatartikel
          // anzulegen. Den lokalen Zustand deshalb nach jedem erfolgreichen
          // Teilschritt fortschreiben.
          if(!product.id) product.id=productId;
          for(const [component] of [...originalBom]){
            if(!desired.has(component)){
              await api(`/api/v1/products/${productId}/bom/${component}`,{method:'DELETE'});
              originalBom.delete(component);
            }
          }
          for(const [component,quantity] of desired){
            if(!originalBom.has(component)){
              await api(`/api/v1/products/${productId}/bom`,{method:'POST',body:JSON.stringify({component_product_id:Number(component),quantity})});
              originalBom.set(component,quantity);
            }else if(Math.abs(toNum(originalBom.get(component),0)-quantity)>1e-9){
              await api(`/api/v1/products/${productId}/bom/${component}`,{method:'PUT',body:JSON.stringify({quantity})});
              originalBom.set(component,quantity);
            }
          }
          closeModal(); await Promise.allSettled([loadProducts(),loadStock()]); renderActiveTab();
          toast(`Produkt ${data.product?.sku||data.product?.article_number||''} gespeichert.`.trim());
        }catch(err){toast(err.message,true);}
      };
    }catch(err){toast(err.message||String(err),true);}
  }
  // Kurzname einer Einheit fuer die Ausgabe. Gespeichert wird der interne
  // Code ("pcs", "hour_service"); auf dem Beleg stehen muss aber der Kurzname
  // ("Stk.", "Std."). Ohne Einheit wird ein Gedankenstrich gedruckt.
  function unitLabel(value){
    const text=String(value??'').trim();
    if(!text) return '–';
    const units=mergeUnits((Array.isArray(state.units)&&state.units.length)?state.units:(state.cache.units||[]));
    const hit=units.find(u=>String(u.code||'').trim()===text)
            ||units.find(u=>String(u.symbol||'').trim()===text)
            ||units.find(u=>String(u.name||'').trim()===text);
    if(!hit) return text;
    return String(hit.symbol||'').trim()||String(hit.name||'').trim()||text;
  }
  function unitOptionsHtml(selected){
    const units=mergeUnits(state.units).filter(u => u.code);
    return units.map(u=>`<option value="${escapeHtml(u.code||u.symbol)}" ${String(selected)===String(u.code||u.symbol)?'selected':''}>${escapeHtml([u.symbol||u.code,u.name].filter(Boolean).join(' · '))}</option>`).join('');
  }

  async function orderDetails(orderId){ if(!orderId)return null; const d=await api(`/api/v1/orders/${orderId}`); return d.order; }
  function priceOriginBadgeHtml(item, origin){
    const map={
      customer:{icon:'K',label:'Kundenspezifischer Preis',tip:`Kundenspezifischer Preis: ${fmtMoneyInput(item.unit_price)} € (weicht vom Listenpreis ab)`},
      list:{icon:'L',label:'Listenpreis',tip:`Listenpreis: ${fmtMoneyInput(item.unit_price)} €`},
      manual:{icon:'M',label:'Manuell geändert',tip:'Preis wurde manuell geändert'}
    };
    const m=map[origin]; if(!m) return '';
    return `<span class="price-origin-badge price-origin-${origin}" title="${escapeHtml(m.tip)}" aria-label="Preis-Herkunft: ${m.label}">${m.icon}</span>`;
  }
  function orderItemRowHtml(item,idx,readonly=false){
    const locked=readonly||toNum(item.delivered_quantity,0)>0||toNum(item.pending_quantity,0)>0||Boolean(item.contract_item_id);
    const candidates=(state.products||[]).filter(p=>p.status==='active'||String(item.product_id||'')===String(p.id));
    let productOptions=`<option value="">Freie Position</option>`+candidates.map(p=>`<option value="${p.id}" ${String(item.product_id||'')===String(p.id)?'selected':''}>${escapeHtml(p.sku)} · ${escapeHtml(p.name)}</option>`).join('');
    if(item.product_id&&!candidates.some(p=>String(p.id)===String(item.product_id))) productOptions+=`<option value="${escapeHtml(item.product_id)}" selected>${escapeHtml(item.article_number||'Produkt')} · ${escapeHtml(item.product_name||'')}</option>`;
    const pendingQty=toNum(item.pending_quantity,0);
    const deliveredQty=toNum(item.delivered_quantity,0);
    // Bei "bereits ausgeführt" wird die Liefermenge direkt gepflegt.
    const executed=state.orderEditorExecuted===true;
    const minQty=Math.max(0,executed?pendingQty:deliveredQty+pendingQty);
    const originBadge=priceOriginBadgeHtml(item,item.price_origin);
    const contract=String(item.order_type||state.orderEditorType||'')==='Rahmenvertrag';
    const deliveredField=executed
      ? `<input name="delivered_quantity" type="number" min="${escapeHtml(pendingQty)}" step="any" value="${escapeHtml(deliveredQty)}" title="Bereits erbrachte Liefermenge (Auftrag war schon ausgeführt)" aria-label="Geliefert" ${readonly?'disabled':''}>`
      : `<span class="order-readonly-value">${escapeHtml(deliveredQty.toLocaleString('de-DE'))}</span>`;
    const openQty=executed?Math.max(0,toNum(item.quantity,0)-deliveredQty-pendingQty):toNum(item.open_quantity,item.quantity??1);
    const minOrderField=contract?`<input name="min_order_quantity" type="number" min="0" step="any" placeholder="–" title="Mindestabnahme: vereinbarte Mindestmenge, die der Kunde bis Vertragsende abnehmen soll" value="${item.min_order_quantity??''}" ${readonly?'disabled':''} aria-label="Mindestabnahme">`:'';
    const toleranceField=contract?`<input name="over_delivery_tolerance" type="number" min="0" step="any" placeholder="–" title="Toleranzband: um diese Menge darf insgesamt über die Vertragsteuermenge hinaus geliefert werden" value="${item.over_delivery_tolerance??''}" ${readonly?'disabled':''} aria-label="Liefer-Toleranz">`:'';
    return `<div class="order-item-row${contract?' contract-item-row':''}${item.contract_item_id?' linked-contract-item-row':''}" data-idx="${idx}" ${item.contract_item_id?`title="Kontraktposition: ${escapeHtml(item.contract_item_label||item.description||'')}"`:''}><select name="product_id" ${locked?'disabled':''}>${productOptions}</select><input name="description" value="${escapeHtml(item.description||'')}" placeholder="Beschreibung" ${readonly?'disabled':''}><input name="quantity" type="number" min="${escapeHtml(minQty)}" step="any" value="${escapeHtml(item.quantity??1)}" ${readonly?'disabled':''}>${deliveredField}<span class="order-readonly-value" data-open>${escapeHtml(openQty.toLocaleString('de-DE'))}</span>${minOrderField}${toleranceField}<select name="unit" ${readonly?'disabled':''}>${documentUnitOptionsHtml(item.unit||'')}</select><div class="item-price-field order-price-field${originBadge?' has-origin':''}">${originBadge}<input name="unit_price" class="item-price" inputmode="decimal" title="${item.price_origin==='customer'?`Kundenpreis: ${escapeHtml(fmtMoneyInput(item.unit_price))} &euro; (weicht vom Listenpreis ab) &ndash; hier abweichend anpassbar`:`Listenpreis: ${escapeHtml(fmtMoneyInput(item.unit_price))} &euro; &ndash; hier f&uuml;r diesen Auftrag abweichend anpassbar`}" value="${escapeHtml(fmtMoneyInput(item.unit_price))}" ${readonly?'disabled':''} aria-label="Preis"><span class="item-price-currency" aria-hidden="true">&euro;</span></div><select name="tax_rate" class="item-tax" aria-label="Mehrwertsteuer" ${readonly?'disabled':''}>${documentTaxOptionsHtml(item.tax_rate??0)}</select><button type="button" class="button danger removeOrderItem" ${(readonly||minQty>0)?'disabled':''}>×</button></div>`;
  }
  async function openOrderEditor(row=null){
    try{
      const canManage=has('orders.manage');
      if(!row?.id&&!canManage)return toast('Für das Anlegen von Aufträgen fehlt die Berechtigung.',true);
      const jobs=[api('/api/v1/documents/contact-users').then(data=>{state.documentContactUsers=data.users||[];})]; if(!state.companies.length&&has('companies.view'))jobs.push(loadCompanies()); if(!state.products.length&&has('products.view'))jobs.push(loadProducts()); if(!state.units.length)jobs.push(loadUnits()); if(!(state.cache.contracts||[]).length)jobs.push(loadContracts()); await Promise.allSettled(jobs);
      const order=row?.id ? await orderDetails(row.id) : null;
      const attachments=order?.id ? await getAttachments('order',order.id) : [];
      const items=(order?.items||[]).map(i=>Object.assign({},i)); if(!items.length)items.push({id:null,product_id:'',article_number:'',description:'',quantity:1,delivered_quantity:0,pending_quantity:0,open_quantity:1,unit:'',unit_price:0,tax_rate:19});
      let orderCustomerPrices={};
      let orderPriceDeviations={};
      if(order?.company_id){ try{ const rel=await api(`/api/v1/companies/${order.company_id}/related`); orderCustomerPrices=Object.fromEntries((rel.products||[]).filter(p=>p.sale_price!==null&&p.sale_price!==undefined&&p.sale_price!=='').map(p=>[String(p.product_id), p.sale_price])); }catch{} }
      const readonly=!canManage||order?.status==='Storniert';
      const companyRows=state.companies.filter(c=>c.is_customer===true && (c.status==='active'||String(order?.company_id||'')===String(c.id)));
      let companyOptions=`<option value="">Bitte wählen</option>`+companyRows.map(c=>`<option value="${c.id}" ${String(order?.company_id||'')===String(c.id)?'selected':''}>${escapeHtml(c.name)}</option>`).join('');
      if(order?.company_id&&!companyRows.some(c=>String(c.id)===String(order.company_id))) companyOptions+=`<option value="${escapeHtml(order.company_id)}" selected>${escapeHtml(order.company||'Unternehmen')}</option>`;
      state.orderEditorType=order?.order_type||'Auftrag';
      const executedLocked=Boolean(order?.documents?.length);
      state.orderEditorExecuted=Boolean(order?.already_executed);
      const preDocs=(order?.pre_documents||[]).map(p=>({doc_type:String(p.doc_type||'Rechnung'),start_number:toNum(p.start_number,1),document_count:toNum(p.document_count,1)}));
      openModal(order?.id?`${order.order_type} · ${order.number}`:'Neuer Auftrag', `<form id="orderForm" class="form-grid order-editor document-shell"><div class="paper document-form-surface"><div class="document-editor-headline"><div><span class="document-editor-kicker">Auftragseditor</span><h2 class="document-editor-title">${escapeHtml(order?.order_type||'Auftrag')}</h2></div></div><div class="document-editor-header-grid order-editor-header"><section class="document-header-panel"><div class="document-header-section-title">Kunde und Adressen</div><label class="document-header-company-field">Kunde<select name="company_id" ${readonly?'disabled':''}>${companyOptions}</select></label><div class="document-address-stack">${[['billing','Rechnungsadresse'],['delivery','Lieferadresse'],['buyer','Auftraggeberadresse']].map(([kind,label])=>`<div class="document-address-row" data-address-kind="${kind}"><label class="check"><input type="checkbox" name="show_${kind}_address" ${(order?.[`show_${kind}_address`]??(kind!=='buyer'))?'checked':''} ${readonly?'disabled':''}> ${label} anzeigen</label><label>${label}<select name="${kind}_address_id" ${readonly?'disabled':''}><option value="">Leer</option></select></label><label>Adresszusatz<input name="${kind}_address_extra" maxlength="160" value="${escapeHtml(order?.[`${kind}_address_extra`]||'')}" ${readonly?'disabled':''}></label></div>`).join('')}</div></section><section class="document-header-panel"><div class="document-header-section-title">Auftragsdaten</div><div class="document-header-meta-grid"><label>Auftragsart<select name="order_type" ${readonly?'disabled':''}><option value="Auftrag">Einzelauftrag</option><option value="Rahmenvertrag">Rahmenvertrag</option></select></label><label>Nummer<input name="number" data-auto-number-input value="${escapeHtml(order?.number||'')}" placeholder="Automatisch nach Nummernkreis" ${readonly?'disabled':''}></label><label>Status<input value="${escapeHtml(order?.status||'Offen')}" disabled></label><label>Auftragsdatum<input type="date" name="order_date" value="${escapeHtml((order?.order_date||today()).slice(0,10))}" ${readonly?'disabled':''}></label><label class="order-reference-field">Kundenreferenz<input name="customer_reference" value="${escapeHtml(order?.customer_reference||'')}" ${readonly?'disabled':''}></label></div></section></div><section id="orderContractDates" class="editor-section order-contract-dates"><div class="section-title-row"><div><h3>Rahmenvertragslaufzeit</h3><p class="muted">Gültigkeitszeitraum des Rahmenvertrags.</p></div></div><div class="grid-2"><label>Gültig ab<input type="date" name="valid_from" value="${escapeHtml((order?.valid_from||'').slice(0,10))}" ${readonly?'disabled':''}></label><label>Gültig bis<input type="date" name="valid_until" value="${escapeHtml((order?.valid_until||'').slice(0,10))}" ${readonly?'disabled':''}></label></div></section><section id="orderContractTerms" class="editor-section order-contract-terms hidden"><div class="section-title-row"><div><h3>Vorgaben für Auftragsbestätigungen</h3><p class="muted">Diese Angaben werden automatisch auf zugehörige ABs vererbt. Nur manuell überschriebene Felder bleiben unabhängig.</p></div></div><div class="grid-4"><label>Zahlungsziel (Tage)<input type="number" min="0" max="36500" step="1" name="rv_payment_days" value="${escapeHtml(order?.rv_payment_days??'')}" placeholder="Nicht vorgegeben" ${readonly?'disabled':''}></label><label>Skonto %<input name="rv_cash_discount_percent" type="number" min="0" max="100" step="any" value="${escapeHtml(order?.rv_cash_discount_percent??'')}" placeholder="Nicht vorgegeben" ${readonly?'disabled':''}></label><label>Skontofrist (Tage)<input name="rv_cash_discount_days" type="number" min="0" max="36500" step="1" value="${escapeHtml(order?.rv_cash_discount_days??'')}" placeholder="Nicht vorgegeben" ${readonly?'disabled':''}></label><label>Liefertermin<input name="rv_delivery_date" type="date" value="${escapeHtml((order?.rv_delivery_date||'').slice(0,10))}" ${readonly?'disabled':''}></label></div><div class="grid-3"><label>Zahlungsbedingungen<textarea name="rv_payment_text" ${readonly?'disabled':''}>${escapeHtml(order?.rv_payment_text||'')}</textarea></label><label>Skontobedingungen<textarea name="rv_skonto_text" ${readonly?'disabled':''}>${escapeHtml(order?.rv_skonto_text||'')}</textarea></label><label>Lieferbedingungen<textarea name="rv_delivery_terms" ${readonly?'disabled':''}>${escapeHtml(order?.rv_delivery_terms||'')}</textarea></label></div></section><section class="editor-section order-executed-section"><div class="section-title-row"><div><h3>Übernahmestand</h3><p class="muted">Nur verwenden, wenn der Auftrag bereits außerhalb von MeliBill ausgeführt wurde.</p></div></div><label class="check no-print order-executed-check"><input type="checkbox" name="already_executed" id="orderAlreadyExecuted" ${order?.already_executed?'checked':''} ${(readonly||executedLocked)?'disabled':''}> Auftrag ist bereits ausgeführt – Belege wurden außerhalb dieser Software erstellt</label><p class="muted order-executed-hint${order?.already_executed?'':' hidden'}" id="orderExecutedHint">${executedLocked?'Der Auftrag enthält bereits Belege – Liefermengen und Beleg-Vorlauf werden ab jetzt automatisch berechnet.':'Trage ein, welche Belege schon erstellt wurden. Die Startnummer ist die Nummer des ersten Belegs, die nächste Nummer des Nummernkreises ist Startnummer + Anzahl.'}</p><div id="orderPreDocuments" class="${order?.already_executed?'':'hidden'}"><div class="order-pre-doc-head"><span>Belegtyp</span><span>Startnummer</span><span>Anzahl</span><span>Belegte Nummern</span><span></span></div><div id="orderPreDocumentRows"></div><button type="button" class="button" id="addOrderPreDocument" ${(readonly||executedLocked)?'disabled':''}>Bereits erstellten Beleg hinzufügen</button></div></section><section class="editor-section order-positions-section"><div class="section-title-row"><div><h3>Positionen</h3><p class="muted">Mengen, Fortschritt und Preise des Auftrags.</p></div></div><div class="order-item-head${(order?.order_type||'')==='Rahmenvertrag'?' contract-item-head':''}"><span>Position</span><span>Beschreibung</span><span>Menge</span><span>Geliefert</span><span>Offen</span><span class="contract-only">Mindestabnahme</span><span class="contract-only">Toleranz</span><span>Einheit</span><span class="order-price-head">Preis netto</span><span>MwSt.</span><span></span></div><div id="orderItems"></div><div id="orderTotals" class="totals"></div><button type="button" class="button" id="addOrderItem" ${readonly?'disabled':''}>Position hinzufügen</button></section><section class="editor-section"><h3>Interne Angaben</h3><label>Interne Notiz<textarea name="notes" ${readonly?'disabled':''}>${escapeHtml(order?.notes||'')}</textarea></label>${attachmentPanelHtml('order',order?.id,attachments,canManage,'order')}</section></div><div class="modal-actions document-editor-actions no-print"><div class="document-action-group document-action-right"><button type="button" class="button" id="cancelOrder">${readonly?'Schließen':'Abbrechen'}</button>${order?.id&&canManage?`<button type="button" class="button" id="orderCreateConfirmation">Auftragsbestätigung</button><button type="button" class="button" id="orderCreateDelivery" ${(order.status==='Erfüllt'||order.status==='Storniert')?'disabled':''}>Lieferschein</button>`:''}${canManage?`<button type="submit" class="button primary" ${readonly?'disabled':''}>Speichern</button>`:''}</div></div></form>`, {wide:true,maximized:true,document:true});
      $('orderCreateConfirmation')?.remove();
      $('orderCreateDelivery')?.remove();
      const form=$('orderForm'); form.order_type.value=order?.order_type||'Auftrag'; $('cancelOrder').onclick=closeModal;
      if(order?.order_type==='Rahmenvertrag')wireLinkedDocumentExport(order, 'order', form);
      const language=document.createElement('label');language.innerHTML='<span>Belegsprache</span><select name="language"><option value="de">Deutsch</option><option value="en">English</option></select>';form.querySelector('.document-header-meta-grid').appendChild(language);form.language.disabled=readonly;form.language.value=order?.language||'de';
      const contacts=document.createElement('div');contacts.className='grid-2';contacts.innerHTML=`<label>Ansprechpartner beim Kunden<select name="company_contact_id" ${readonly?'disabled':''}><option value="">Kein Ansprechpartner</option></select></label><label>Unser Ansprechpartner<select name="document_contact_user_id" ${readonly?'disabled':''}><option value="">Kein Ansprechpartner</option>${(state.documentContactUsers||[]).map(u=>`<option value="${escapeHtml(u.id)}">${escapeHtml(u.document_contact_name||u.display_name||u.username)}${String(u.id)===String(state.user?.id)?' (ich selbst)':''}</option>`).join('')}</select></label>`;
      form.querySelector('.document-header-panel').appendChild(contacts);
      form.document_contact_user_id.value=order?.document_contact_user_id||(order?.id?'':state.user?.id)||'';
      if(order?.id&&order.order_type==='Rahmenvertrag'&&canManage){
        const button=document.createElement('button'); button.type='button'; button.className='button'; button.id='createContractCallOff'; button.textContent='Neue AB / Teilabruf';
        const submit=form.querySelector('button[type="submit"]'); submit?.parentElement?.insertBefore(button,submit);
        button.addEventListener('click',()=>openContractConfirmationPicker(order));
      }
      const contractLink=document.createElement('section'); contractLink.id='orderContractLink'; contractLink.className='editor-section order-contract-link'; contractLink.innerHTML=`<div class="section-title-row"><div><h3>Abruf aus Rahmenvertrag</h3><p class="muted" id="orderContractHint">Ein Einzelauftrag kann offene Positionen eines bestehenden Rahmenvertrags abrufen. Die verfügbare Vertragsmenge sinkt mit dem Speichern.</p></div></div><div class="grid-2"><label>Zugehöriger Rahmenvertrag<select name="contract_id" ${readonly?'disabled':''}><option value="">Kein Rahmenvertrag</option></select></label><div class="order-contract-action"><button type="button" class="button" id="applyOrderContract" ${readonly?'disabled':''}>Offene Rahmenvertragspositionen übernehmen</button></div></div>`; $('orderContractDates').insertAdjacentElement('afterend',contractLink); enhanceSearchableSelects(form);
      wireNumberHintFields(form);
      if(order?.id) wireAttachmentPanel('order',order.id,canManage,'order',async()=>openOrderEditor({id:order.id}));
      const contractRows=Array.isArray(state.cache.contracts)?state.cache.contracts:[];
      const syncContractOptions=()=>{
        const select=form.contract_id; if(!select)return;
        const previous=String(select.value||order?.contract_id||''); const companyId=String(form.company_id.value||''); const orderDay=String(form.order_date.value||today()).slice(0,10);
        const choices=contractRows.filter(contract=>String(contract.company_id||'')===companyId&&String(contract.status||'')!=='Storniert'&&(!contract.valid_from||String(contract.valid_from).slice(0,10)<=orderDay)&&(!contract.valid_until||String(contract.valid_until).slice(0,10)>=orderDay)&&(toNum(contract.contract_available,0)>1e-9||String(contract.id)===previous));
        select.innerHTML='<option value="">Kein Rahmenvertrag</option>'+choices.map(contract=>`<option value="${escapeHtml(contract.id)}">${escapeHtml(contract.number||'Rahmenvertrag')} · verfügbar ${escapeHtml(toNum(contract.contract_available,0).toLocaleString('de-DE'))}</option>`).join('');
        if(choices.some(contract=>String(contract.id)===previous))select.value=previous; else select.value='';
        const linked=Boolean(select.value); const addButton=$('addOrderItem'); if(addButton){addButton.disabled=readonly||linked; addButton.title=linked?'Bei einem Abruf aus einem Rahmenvertrag werden Positionen aus dem Vertrag übernommen.':'';}
      };
      const toggleContract=()=>{ const isMaster=form.order_type.value==='Rahmenvertrag'; $('orderContractDates').classList.toggle('hidden',!isMaster); $('orderContractTerms')?.classList.toggle('hidden',!isMaster); $('orderContractLink').classList.toggle('hidden',isMaster); if(isMaster&&form.contract_id)form.contract_id.value=''; syncContractOptions(); };
      form.order_type.addEventListener('change',toggleContract); form.order_date.addEventListener('change',syncContractOptions); form.contract_id.addEventListener('change',syncContractOptions); toggleContract();      const renderOrderItems=()=>{
        $('orderItems').innerHTML=items.map((it,idx)=>orderItemRowHtml(it,idx,readonly)).join('');
        document.querySelectorAll('.order-item-row').forEach(el=>{
          const idx=Number(el.dataset.idx); const item=items[idx];
          el.querySelectorAll('input,select').forEach(input=>{
            input.addEventListener('input',()=>{
              if(input.name==='quantity') item.quantity=toNum(input.value,0);
              else if(input.name==='delivered_quantity'){ item.delivered_quantity=toNum(input.value,0); const openQtyNow=Math.max(0,toNum(item.quantity,0)-toNum(input.value,0)-toNum(item.pending_quantity,0)); const openCell=el.querySelector('[data-open]'); if(openCell)openCell.textContent=openQtyNow.toLocaleString('de-DE'); }
              else if(input.name==='unit_price'){ item.unit_price=toNum(input.value,0); }
              else if(input.name==='min_order_quantity') item.min_order_quantity=input.value===''?null:toNum(input.value,0);
              else if(input.name==='over_delivery_tolerance') item.over_delivery_tolerance=input.value===''?null:toNum(input.value,0);
              else item[input.name]=input.value;
              if(input.name==='product_id'){
                const prod=state.products.find(p=>String(p.id)===String(input.value));
                if(prod){ item.product_id=prod.id; item.article_number=prod.sku||''; item.description=prod.description||prod.name||''; item.unit=prod.unit_code||''; const cp=orderCustomerPrices[String(prod.id)]; item.unit_price=cp!==undefined&&cp!==null?toNum(cp,0):toNum(prod.sales_price,0); item.tax_rate=toNum(prod.tax_rate,0); item.price_origin=cp!==undefined&&cp!==null?'customer':'list'; delete orderPriceDeviations[String(idx)]; }
                else{ item.product_id=''; item.article_number=''; item.unit_price=0; item.tax_rate=0; item.price_origin=''; }
                renderOrderItems();
              }
            });
            input.addEventListener('blur',()=>{ if(input.name==='unit_price'){ if(item.product_id){ item.price_origin='manual'; const badge=input.parentElement.querySelector('.price-origin-badge'); if(badge) badge.outerHTML=priceOriginBadgeHtml(item,'manual'); const cp=orderCustomerPrices[String(item.product_id??'')]; if(cp!==undefined&&cp!==null&&toNum(item.unit_price,0)!==toNum(cp,0)) orderPriceDeviations[String(idx)]={deviation:toNum(cp,0)}; else delete orderPriceDeviations[String(idx)]; } input.value=fmtMoneyInput(item.unit_price??0); } });
          });
          el.querySelector('.removeOrderItem')?.addEventListener('click',()=>{items.splice(idx,1); if(!items.length)items.push({quantity:1,delivered_quantity:0,pending_quantity:0,open_quantity:1,unit:'',unit_price:0,tax_rate:19}); renderOrderItems();});
        });
        const totals=documentTotalsFor(items,form);
        $('orderTotals').innerHTML=`<div><b>Auftragswert netto</b><span>${fmtMoney(totals.net)}</span></div>${totals.taxGroups.map(({rate,amount})=>`<div><b>Mehrwertsteuer ${String(rate).replace('.',',')} %</b><span>${fmtMoney(amount)}</span></div>`).join('')}<div><b>Auftragswert brutto</b><span>${fmtMoney(totals.gross)}</span></div>`;
        enhanceSearchableSelects($('orderItems'));
      };
      $('orderItems').addEventListener('input',()=>{
        const totals=documentTotalsFor(items,form);
        $('orderTotals').innerHTML=`<div><b>Auftragswert netto</b><span>${fmtMoney(totals.net)}</span></div>${totals.taxGroups.map(({rate,amount})=>`<div><b>Mehrwertsteuer ${String(rate).replace('.',',')} %</b><span>${fmtMoney(amount)}</span></div>`).join('')}<div><b>Auftragswert brutto</b><span>${fmtMoney(totals.gross)}</span></div>`;
      });
      $('applyOrderContract').onclick=()=>{
        const selected=contractRows.find(contract=>String(contract.id)===String(form.contract_id.value||'')); if(!selected)return toast('Bitte zuerst einen Rahmenvertrag auswählen.',true);
        const populated=items.some(item=>item.product_id||String(item.description||'').trim()); if(populated&&!confirm('Die aktuellen Positionen durch die offenen Positionen des Rahmenvertrags ersetzen?'))return;
        const ownQuantities=new Map(); if(String(order?.contract_id||'')===String(selected.id)){ items.forEach(item=>{if(item.contract_item_id)ownQuantities.set(String(item.contract_item_id),(ownQuantities.get(String(item.contract_item_id))||0)+toNum(item.quantity,0));}); }
        const contractItems=(selected.items||[]).map(item=>{const available=toNum(item.contract_available,0)+(ownQuantities.get(String(item.id))||0); return {id:null,contract_item_id:item.id,contract_item_label:item.description||item.article_number||'',product_id:item.product_id||'',article_number:item.article_number||'',description:item.description||'',quantity:available,delivered_quantity:0,pending_quantity:0,open_quantity:available,unit:item.unit||'',unit_price:toNum(item.unit_price,0),tax_rate:toNum(item.tax_rate,0),price_origin:'manual'};}).filter(item=>item.quantity>1e-9);
        if(!contractItems.length)return toast('Dieser Rahmenvertrag hat keine verfügbare Menge mehr.',true);
        items.splice(0,items.length,...contractItems); renderOrderItems(); syncContractOptions();
      };
      const preDocTypes=['Lieferschein','Rechnung','Gutschrift','Mahnung','Auftragsbestätigung'];
      const preDocRangeText=row=>{ const start=Math.max(1,toNum(row.start_number,1)); const count=Math.max(1,toNum(row.document_count,1)); return count>1?`${start}\u2013${start+count-1} \u00b7 n\u00e4chste Nummer: ${start+count}`:`${start} \u00b7 n\u00e4chste Nummer: ${start+1}`; };
      const nextNumberFor=async docType=>{ try{ const d=await api(`/api/v1/document-number-preview?doc_type=${encodeURIComponent(docType)}`); return toNum(d.number,0)>0?toNum(d.number,0):1; }catch{ return 1; } };
      const renderPreDocs=()=>{
        const box=$('orderPreDocumentRows'); if(!box)return;
        if(!preDocs.length){ box.innerHTML='<div class="empty small-empty">Noch keine bereits erstellten Belege erfasst.</div>'; return; }
        const locked=readonly||executedLocked;
        box.innerHTML=preDocs.map((row,idx)=>`<div class="order-pre-doc-row" data-idx="${idx}"><select name="pre_doc_type" aria-label="Belegtyp" ${locked?'disabled':''}>${preDocTypes.map(t=>`<option value="${escapeHtml(t)}" ${t===row.doc_type?'selected':''}>${escapeHtml(t)}</option>`).join('')}</select><input name="pre_doc_start" type="number" min="1" step="1" value="${escapeHtml(row.start_number)}" title="Nummer des ersten bereits erstellten Belegs" aria-label="Startnummer" ${locked?'disabled':''}><input name="pre_doc_count" type="number" min="1" step="1" value="${escapeHtml(row.document_count)}" title="Wie viele Belege mit dieser Startnummer erstellt wurden" aria-label="Anzahl" ${locked?'disabled':''}><span class="order-pre-doc-range" data-range>${escapeHtml(preDocRangeText(row))}</span><button type="button" class="button danger removePreDoc" aria-label="Belegzeile entfernen" ${locked?'disabled':''}>&times;</button></div>`).join('');
        box.querySelectorAll('.order-pre-doc-row').forEach(el=>{
          const idx=Number(el.dataset.idx); const row=preDocs[idx];
          const startEl=el.querySelector('[name="pre_doc_start"]'); const countEl=el.querySelector('[name="pre_doc_count"]'); const rangeEl=el.querySelector('[data-range]');
          const sync=()=>{ row.start_number=Math.max(1,toNum(startEl.value,1)); row.document_count=Math.max(1,toNum(countEl.value,1)); if(rangeEl)rangeEl.textContent=preDocRangeText(row); };
          startEl?.addEventListener('input',sync); countEl?.addEventListener('input',sync);
          el.querySelector('[name="pre_doc_type"]')?.addEventListener('change',async ev=>{ row.doc_type=ev.target.value; row.start_number=await nextNumberFor(row.doc_type); if(startEl)startEl.value=row.start_number; sync(); });
          el.querySelector('.removePreDoc')?.addEventListener('click',()=>{ preDocs.splice(idx,1); renderPreDocs(); });
        });
      };
      const toggleExecuted=()=>{ state.orderEditorExecuted=form.already_executed.checked; $('orderPreDocuments')?.classList.toggle('hidden',!state.orderEditorExecuted); $('orderExecutedHint')?.classList.toggle('hidden',!state.orderEditorExecuted); try{renderOrderItems();}catch(e){} };
      form.already_executed.addEventListener('change',toggleExecuted);
      $('addOrderPreDocument').onclick=async()=>{ const docType=preDocTypes[1]||'Rechnung'; preDocs.push({doc_type:docType,start_number:await nextNumberFor(docType),document_count:1}); renderPreDocs(); };
      renderPreDocs();
      form.order_type.addEventListener('change',()=>{ state.orderEditorType=form.order_type.value; const title=form.querySelector('.document-editor-title'); if(title)title.textContent=state.orderEditorType==='Rahmenvertrag'?'Rahmenvertrag':'Einzelauftrag'; document.querySelector('.order-item-head')?.classList.toggle('contract-item-head',state.orderEditorType==='Rahmenvertrag'); try{renderOrderItems();}catch(e){} });
      const syncOrderCustomerPrices=async()=>{
        const companyId=form.company_id.value;
        orderCustomerPrices={};
        orderPriceDeviations={};
        if(companyId){ try{ const rel=await api(`/api/v1/companies/${companyId}/related`); orderCustomerPrices=Object.fromEntries((rel.products||[]).filter(p=>p.sale_price!==null&&p.sale_price!==undefined&&p.sale_price!=='').map(p=>[String(p.product_id), p.sale_price])); }catch{} }
        if(!order?.id) items.forEach(item=>{
          const key=String(item.product_id??'');
          if(!key) return;
          const cp=orderCustomerPrices[key];
          if(item.id){
            // Gespeicherte Positionen: Preise nie automatisch ueberschreiben
            // (sonst werden manuelle Auftragspreise beim Oeffnen stillschweigend ersetzt).
            // Nur die Herkunft fuer das Badge ableiten.
            const prod=state.products.find(p=>String(p.id)===key);
            if(cp!==undefined&&cp!==null&&toNum(item.unit_price,0)===toNum(cp,0)) item.price_origin='customer';
            else if(prod&&toNum(item.unit_price,0)===toNum(prod.sales_price,0)) item.price_origin='list';
            else if(!item.price_origin) item.price_origin='manual';
            return;
          }
          if(cp!==undefined&&cp!==null){ item.unit_price=toNum(cp,0); item.price_origin='customer'; }
          else if(item.product_id){ const prod=state.products.find(p=>String(p.id)===key); if(prod){ item.unit_price=toNum(prod.sales_price,0); item.price_origin='list'; } }
        });
        renderOrderItems();
      };
      form.company_id.addEventListener('change',()=>{ syncOrderCustomerPrices(); loadOrderAddresses(); syncContractOptions(); });
      let orderAddressGeneration=0;
      const syncOrderAddressRows=()=>{
        for(const kind of ['billing','delivery','buyer']){
          const row=form.querySelector(`[data-address-kind="${kind}"]`);
          row?.querySelectorAll('select,.smart-select-input').forEach(el=>el.disabled=readonly||!form[`show_${kind}_address`].checked);
        }
      };
      form.querySelectorAll('[name^="show_"][name$="_address"]').forEach(el=>el.addEventListener('change',syncOrderAddressRows));
      const loadOrderAddresses=async()=>{
        const generation=++orderAddressGeneration,companyId=form.company_id.value;
        const company=companyId&&has('companies.view')?await companyDetails(companyId):{};
        if(generation!==orderAddressGeneration||!form.isConnected)return;
        if(!order?.language||String(order?.company_id||'')!==String(companyId))form.language.value=company.document_language==='en'?'en':'de';
        const contact=form.company_contact_id;
        contact.innerHTML='<option value="">Kein Ansprechpartner</option>'+(company.contacts||[]).map(c=>`<option value="${escapeHtml(c.id)}">${escapeHtml(c.name||c.display_name||'Ansprechpartner')}</option>`).join('');
        const contactId=String(order?.company_id||'')===String(companyId)?order?.company_contact_id:null;
        if(contactId&&!has('companies.view'))contact.add(new Option('Gespeicherter Ansprechpartner',contactId));
        contact.value=contactId||'';
        const same=String(order?.company_id||'')===String(companyId);
        for(const kind of ['billing','delivery','buyer']){
          const select=form[`${kind}_address_id`];
          const preferred=same?order?.[`${kind}_address_id`]:(company[`${kind}_address_id`]||(kind==='delivery'?company.billing_address_id:null));
          const choices=(company.addresses||[]).filter(a=>a[`is_${kind}`]||String(a.id)===String(preferred));
          const addresses=choices.length?choices:(company.addresses||[]);
          select.innerHTML='<option value="">Leer</option>'+addresses.map(a=>`<option value="${escapeHtml(a.id)}">${escapeHtml(addressOptionLabel(a))}</option>`).join('');
          if(preferred&&!addresses.some(a=>String(a.id)===String(preferred))&&!has('companies.view'))select.add(new Option('Gespeicherte Adresse',preferred));
          select.value=preferred||'';
        }
        enhanceSearchableSelects(form);syncOrderAddressRows();
      };
      $('addOrderItem').onclick=()=>{items.push({id:null,product_id:'',article_number:'',description:'',quantity:1,delivered_quantity:0,pending_quantity:0,open_quantity:1,unit:'',unit_price:0,tax_rate:19});renderOrderItems();};
      form.onsubmit=async ev=>{ ev.preventDefault(); if(!canManage)return;
        const contractWarnings=[];
        if((order?.order_type||form.order_type.value)==='Rahmenvertrag'&&order?.id){ try{ const cur=await orderDetails(order.id); (cur.contract_warnings||[]).forEach(w=>contractWarnings.push(w)); }catch{} }
        const deviationWarnings=[];
        items.forEach((item,idx)=>{
          const cp=orderCustomerPrices[String(item.product_id??'')];
          const manualPrice=toNum(item.unit_price,0);
          if(item.product_id&&cp!==undefined&&cp!==null&&manualPrice!==toNum(cp,0)){
            const prev=orderPriceDeviations[String(idx)];
            const desc=String(item.description||'').trim().slice(0,32)||'Position '+(idx+1);
            deviationWarnings.push({label:desc, manual:manualPrice, customer:toNum(cp,0), known: Boolean(prev)});
          }
        }); const orderNumberValue=String(form.number?.value||'').trim(); const manualOrderNumber=Boolean(orderNumberValue); const payload={number:(manualOrderNumber||order?.id)?orderNumberValue:'',auto_number:!manualOrderNumber&&!order?.id,company_id:form.company_id.value||null,order_type:form.order_type.value,contract_id:form.order_type.value==='Auftrag'?(form.contract_id.value||null):null,order_date:form.order_date.value||today(),valid_from:form.valid_from.value||null,valid_until:form.valid_until.value||null,rv_payment_days:form.order_type.value==='Rahmenvertrag'?(form.rv_payment_days?.value??''):null,rv_cash_discount_percent:form.order_type.value==='Rahmenvertrag'?(form.rv_cash_discount_percent?.value??''):null,rv_cash_discount_days:form.order_type.value==='Rahmenvertrag'?(form.rv_cash_discount_days?.value??''):null,rv_delivery_date:form.order_type.value==='Rahmenvertrag'?(form.rv_delivery_date?.value||null):null,rv_payment_text:form.order_type.value==='Rahmenvertrag'?(form.rv_payment_text?.value||''):'',rv_skonto_text:form.order_type.value==='Rahmenvertrag'?(form.rv_skonto_text?.value||''):'',rv_delivery_terms:form.order_type.value==='Rahmenvertrag'?(form.rv_delivery_terms?.value||''):'',customer_reference:form.customer_reference.value||'',billing_address_id:form.billing_address_id.value||null,delivery_address_id:form.delivery_address_id.value||null,notes:form.notes.value||'',already_executed:state.orderEditorExecuted===true,pre_documents:state.orderEditorExecuted===true?preDocs.map(row=>({doc_type:row.doc_type,start_number:Math.max(1,toNum(row.start_number,1)),document_count:Math.max(1,toNum(row.document_count,1))})):[],items:items.map(i=>({id:i.id||null,contract_item_id:i.contract_item_id||null,product_id:i.product_id||null,article_number:i.article_number||'',description:i.description||'',quantity:toNum(i.quantity,0),delivered_quantity:state.orderEditorExecuted===true?toNum(i.delivered_quantity,0):undefined,unit:i.unit||'',unit_price:toNum(i.unit_price,0),tax_rate:toNum(i.tax_rate,0),min_order_quantity:(form.order_type.value==='Rahmenvertrag'&&i.min_order_quantity!=null&&i.min_order_quantity!=='')?toNum(i.min_order_quantity,0):null,over_delivery_tolerance:(form.order_type.value==='Rahmenvertrag'&&i.over_delivery_tolerance!=null&&i.over_delivery_tolerance!=='')?toNum(i.over_delivery_tolerance,0):null})).filter(i=>i.product_id||i.description)}; payload.language=form.language.value;payload.company_contact_id=form.company_contact_id.value||null;payload.document_contact_user_id=form.document_contact_user_id.value||null; for(const kind of ['billing','delivery','buyer']){payload[`${kind}_address_id`]=form[`${kind}_address_id`].value||null;payload[`show_${kind}_address`]=form[`show_${kind}_address`].checked;payload[`${kind}_address_extra`]=form[`${kind}_address_extra`].value||'';} try{ const data=order?.id?await api(`/api/v1/orders/${order.id}`,{method:'PUT',body:JSON.stringify(payload)}):await api('/api/v1/orders',{method:'POST',body:JSON.stringify(payload)}); closeModal(); await Promise.allSettled([loadOrders(),loadContracts()]); renderActiveTab(); toast(deviationWarnings.length===1
          ? `Achtung: ${deviationWarnings[0].label} – manueller Preis ${fmtMoneyInput(deviationWarnings[0].manual)} € weicht vom Kundenpreis ${fmtMoneyInput(deviationWarnings[0].customer)} € ab.`
          : deviationWarnings.length>1
            ? `Achtung: ${deviationWarnings.length} Preise weichen vom Kundenpreis ab (z. B. ${deviationWarnings[0].label}: ${fmtMoneyInput(deviationWarnings[0].manual)} € statt ${fmtMoneyInput(deviationWarnings[0].customer)} €).`
            : contractWarnings.length===1
              ? `Hinweis: ${contractWarnings[0]}`
              : contractWarnings.length>1
                ? `Hinweise: ${contractWarnings[0]} (+${contractWarnings.length-1} weitere)`
              : 'Auftrag gespeichert.'); if(data.order?.id)openOrder(data.order); }catch(err){toast(err.message,true);} };
      await loadOrderAddresses(); await syncOrderCustomerPrices();
    }catch(err){toast(err.message||String(err),true);}
  }
  async function cancelSelectedOrder(row){
    if(!row?.id)return;
    if(!confirm(`Auftrag ${row.number || ''} wirklich stornieren?`))return;
    try{
      await api(`/api/v1/orders/${row.id}/cancel`,{method:'POST',body:'{}'});
      await loadOrders(); renderActiveTab(); toast('Auftrag storniert.');
    }catch(err){toast(err.message,true);}
  }

  async function createOrderConfirmation(order){
    if(!order?.id)return toast('Bitte zuerst einen Auftrag speichern oder auswählen.',true);
    if(String(order.order_type||'')==='Rahmenvertrag')return openContractConfirmationPicker(order);
    try{ const data=await api(`/api/v1/orders/${order.id}/confirmation`,{method:'POST',body:'{}'}); closeModal(); await loadOrders(); await openDocumentEditor('Auftragsbestätigung',data.document.id); }catch(err){toast(err.message,true);}
  }
  async function openOrder(order){
    if(!order?.id)return openOrderEditor();
    if(String(order.order_type||'Auftrag')==='Rahmenvertrag')return openOrderEditor(order);
    return createOrderConfirmation(order);
  }
  function toggleContractHierarchy(){
    state.contractHierarchyEnabled=!state.contractHierarchyEnabled;
    state.selectedContractDocument=null;
    // Beim naechsten Seitenaufruf startet die Zuordnungsansicht weiterhin aktiv.
    renderOrders();
  }
  function contractSelectedDocument(tableKey='orders'){
    const id=String((tableKey==='archive'?state.selectedArchiveContractDocument:state.selectedContractDocument)||'');
    if(!id)return null;
    for(const contract of state.cache.contracts||[]){
      for(const entry of contract.call_offs||[]){
        if(entry.kind==='Einzelauftrag'){
          const doc=(entry.confirmations||[]).find(item=>String(item.id)===id);
          if(doc)return {...doc,doc_type:'Auftragsbestätigung'};
        }else if(String(entry.id)===id){
          return {...entry,doc_type:entry.kind};
        }
      }
    }
    return null;
  }
  // Dieselbe tabellarische Hierarchie wie Produkte/Stuecklisten:
  // Rahmenvertrag (0) > Einzelauftrag (1) > Auftragsbestaetigung (2).
  // Andere Auftraege erscheinen als normale Wurzelzeilen und bleiben bedienbar.
  function contractHierarchyRows(rows, contracts, tableKey='orders'){
    const orders=Array.isArray(rows)?rows:[];
    const byId=new Map(orders.map(row=>[String(row.id),row]));
    const usedOrders=new Set();
    const entries=[];
    const search=String(globalSearch.value||'').toLocaleLowerCase('de').trim();
    const orderSort=(a,b)=>{
      const sort=state.sort[tableKey];
      if(sort){
        const va=a?.[sort.field]??''; const vb=b?.[sort.field]??'';
        const na=Number(va); const nb=Number(vb);
        const delta=va!==''&&vb!==''&&Number.isFinite(na)&&Number.isFinite(nb)
          ?na-nb:String(va).localeCompare(String(vb),'de',{numeric:true});
        if(delta)return sort.dir==='desc'?-delta:delta;
      }else{
        const delta=(Date.parse(b.order_date||b.created_at)||0)-(Date.parse(a.order_date||a.created_at)||0);
        if(delta)return delta;
      }
      return String(b.number||'').localeCompare(String(a.number||''),'de',{numeric:true});
    };
    const documentNode=(doc,depth,parentOrderId,companyName='')=>({
      kind:'document', depth, treeKey:`document:${doc.id}`, parentOrderId:String(parentOrderId||''),
      row:{...doc,order_type:'Auftragsbestätigung',order_date:doc.issue_date||doc.created_at||'',company:companyName},
      children:[]
    });
    const makeOrderNode=(row,depth)=>({kind:'order',depth,treeKey:`order:${row.id}`,row,children:[]});
    const contractNodes=[];
    for(const contract of contracts||[]){
      const id=String(contract.id);
      const rootRow={...(byId.get(id)||{}),...contract,order_type:'Rahmenvertrag'};
      const root={kind:'order',depth:0,treeKey:`order:${id}`,row:rootRow,children:[]};
      usedOrders.add(id);
      const attached=(contract.call_offs||[]).filter(entry=>entry.kind==='Einzelauftrag');
      const linkedIds=new Set();
      for(const entry of attached){
        const orderId=String(entry.id);
        linkedIds.add(orderId); usedOrders.add(orderId);
        const real=byId.get(orderId);
        const order=real||{
          id:entry.id,number:entry.number,order_type:'Auftrag',company:contract.company,
          order_date:entry.issue_date,status:entry.status,contract_id:contract.id,
          quantity_total:entry.call_off_quantity
        };
        const child=makeOrderNode({...order,order_type:'Einzelauftrag'},1);
        child.children=(entry.confirmations||[]).map(doc=>documentNode(doc,2,orderId,order.company||contract.company||''));
        root.children.push(child);
      }
      // Auch Auftraege ohne Abrufpositionen duerfen nicht verschwinden.
      for(const order of orders){
        if(String(order.contract_id||'')===id&&!linkedIds.has(String(order.id))){
          usedOrders.add(String(order.id));
          root.children.push(makeOrderNode(order,1));
        }
      }
      for(const doc of (contract.call_offs||[]).filter(entry=>entry.kind!=='Einzelauftrag')){
        // Vorhandene direkte Altbelege bleiben als eingerueckte Zeile erkennbar.
        root.children.push({...documentNode(doc,1,id,contract.company||''),row:{...doc,order_type:doc.kind||'Beleg',company:contract.company,order_date:doc.issue_date||''}});
      }
      root.children.sort((a,b)=>orderSort(a.row,b.row));
      contractNodes.push(root);
    }
    const standalone=orders.filter(row=>!usedOrders.has(String(row.id))).map(row=>makeOrderNode(row,0));
    contractNodes.push(...standalone);
    contractNodes.sort((a,b)=>orderSort(a.row,b.row));
    const matches=node=>{
      if(!search)return true;
      const fields=(columns[tableKey]||[]).map(([field])=>String(node.row[field]??''));
      fields.push(String(node.row.kind||''));
      return fields.some(value=>value.toLocaleLowerCase('de').includes(search));
    };
    const branchMatches=node=>matches(node)||node.children.some(branchMatches);
    const visit=(node,parentMatches=false)=>{
      if(search&&!parentMatches&&!branchMatches(node))return;
      const selfMatches=matches(node);
      entries.push({...node,hasChildren:node.children.length>0,searchMatch:Boolean(search&&selfMatches)});
      const isCollapsed=!search&&state.contractTreeCollapsed.has(node.treeKey);
      if(!isCollapsed){
        for(const child of node.children)visit(child,parentMatches||selfMatches);
      }
    };
    contractNodes.forEach(node=>visit(node));
    return entries;
  }
  function renderContractOrderTable(rows,contracts,tableKey='orders'){
    const resolved=resolveTableColumns(tableKey,columns[tableKey]||[]);
    const cols=resolved.visible;
    const sort=state.sort[tableKey];
    tableRenderContexts.set(tableKey,{rows:rows||[],options:{}});
    const header=cols.map(([field,label])=>`<th data-field="${escapeHtml(field)}">${escapeHtml(label)}${sort?.field===field?(sort.dir==='desc'?' ↓':' ↑'):(!sort&&field==='order_date'?' ↓':'')}</th>`).join('');
    const flat=contractHierarchyRows(rows,contracts,tableKey);
    const body=flat.map(({row,kind,depth,treeKey,hasChildren,parentOrderId,searchMatch})=>{
      const collapsed=state.contractTreeCollapsed.has(treeKey);
      const id=String(row.id);
      const cells=cols.map(([field])=>{
        if(field==='number'){
          const number=String(row.number||'');
          return `<td class="product-name-cell"><div class="product-tree-name" style="--product-tree-depth:${depth}">${depth?'<span class="product-tree-branch" aria-hidden="true">↳</span>':''}${hasChildren?`<button type="button" class="product-tree-toggle" data-contract-tree-toggle="${escapeHtml(treeKey)}" aria-expanded="${collapsed?'false':'true'}" aria-label="${collapsed?'Untergeordnete Einträge ausklappen':'Untergeordnete Einträge einklappen'}">${collapsed?'▸':'▾'}</button>`:'<span class="product-tree-toggle-spacer"></span>'}<span>${escapeHtml(number)}</span></div></td>`;
        }
        if(kind==='document'&&['quantity_total','quantity_delivered','fulfillment_percent','valid_until'].includes(field))return '<td>–</td>';
        return formatCell(field,row[field],row);
      }).join('');
      const documentSelection=tableKey==='archive'?state.selectedArchiveContractDocument:state.selectedContractDocument;
      const selected=kind==='document'?String(documentSelection||'')===id:String(state.selected[tableKey]||'')===id;
      const trData=kind==='document'?`data-contract-document="${escapeHtml(id)}" data-document-type="${escapeHtml(row.order_type||'Auftragsbestätigung')}" data-parent-order="${escapeHtml(parentOrderId)}"`:`data-id="${escapeHtml(id)}"`;
      return `<tr ${trData} data-tree-depth="${depth}"${searchMatch?' data-search-match="1"':''} class="${selected?'selected ':''}${depth?'product-tree-child':''} ${kind==='document'?'contract-tree-document':''}">${cells}</tr>`;
    }).join('');
    return `<div class="table-column-shell" data-table-shell="${tableKey}">${tableColumnMenuHtml(tableKey,resolved.definition)}<div class="table-wrap product-table-wrap hierarchy-enabled contract-hierarchy-table-wrap"><table data-table="${tableKey}"><thead><tr>${header}</tr></thead><tbody>${body||`<tr><td colspan="${cols.length}" class="empty">Keine Aufträge vorhanden.</td></tr>`}</tbody></table></div></div>`;
  }
  function contractHierarchySectionHtml(rows,contracts,tableKey='orders'){
    return `<section class="card table-section-card"><div class="table-section-heading"><div><h3>${tableKey==='archive'?'Archiv':'Aufträge'}</h3><p class="muted">Rahmenverträge, Einzelaufträge und Auftragsbestätigungen eingerückt in einer Tabelle. Mit ▸ und ▾ Untereinträge ein- oder ausklappen.</p></div></div>${renderContractOrderTable(rows,contracts,tableKey)}</section>`;
  }
  function wireContractHierarchy(rows,tableKey='orders'){
    // Wie bei den Stuecklisten: Tabellenzeile waehlen, Doppelklick oeffnet.
    // AB-Zeilen verwenden eine eigene Identitaet, damit Dokument-IDs nie
    // faelschlich als Auftrags-IDs im Ribbon landen.
    const table=document.querySelector(`table[data-table="${tableKey}"]`);
    if(!table)return;
    table.querySelectorAll('tr[data-id]').forEach(tr=>tr.addEventListener('click',()=>{
      if(tableKey==='archive')state.selectedArchiveContractDocument=null;
      else state.selectedContractDocument=null;
    },{capture:true}));
    wireTable(tableKey,rows,tableKey==='archive'?row=>openArchiveOrder(row.id):openOrder);
    table.querySelectorAll('[data-contract-tree-toggle]').forEach(button=>button.addEventListener('click',event=>{
      event.preventDefault();event.stopPropagation();
      const key=button.dataset.contractTreeToggle;
      if(state.contractTreeCollapsed.has(key))state.contractTreeCollapsed.delete(key);
      else state.contractTreeCollapsed.add(key);
      if(tableKey==='archive')renderArchive();else renderOrders();
    }));
    table.querySelectorAll('tr[data-contract-document]').forEach(tr=>{
      const id=String(tr.dataset.contractDocument||'');
      const timerKey=`contract-document:${id}`;
      tr.addEventListener('click',event=>{
        if(event.target.closest('button'))return;
        state.selected[tableKey]=null;
        if(tableKey==='archive')state.selectedArchiveContractDocument=id;
        else state.selectedContractDocument=id;
        table.querySelectorAll('tbody tr.selected').forEach(row=>{row.classList.remove('selected');row.setAttribute('aria-selected','false');});
        tr.classList.add('selected');tr.setAttribute('aria-selected','true');
        if(tableClickTimers.has(timerKey))clearTimeout(tableClickTimers.get(timerKey));
        tableClickTimers.set(timerKey,setTimeout(()=>{
          tableClickTimers.delete(timerKey);if(tableKey==='archive')renderArchive();else renderOrders();
        },220));
      });
      tr.addEventListener('dblclick',()=>{
        if(tableClickTimers.has(timerKey))clearTimeout(tableClickTimers.get(timerKey));
        tableClickTimers.delete(timerKey);
        const result=runWithRibbonButtonLoading(tableKey==='archive'?'openArchived':'openOrder',()=>openDocumentEditor(tr.dataset.documentType||'Auftragsbestätigung',Number(id)));
        if(result&&typeof result.catch==='function')result.catch(err=>toast(err.message||String(err),true));
      });
    });
  }
  async function openContractConfirmationPicker(contract){
    if(!contract?.id)return toast('Bitte zuerst einen Rahmenvertrag auswählen.',true);
    try{
      await loadContracts();
      const current=(state.cache.contracts||[]).find(row=>String(row.id)===String(contract.id));
      const full=await orderDetails(contract.id);
      if(!current||String(full?.order_type||'')!=='Rahmenvertrag')return toast('Rahmenvertrag wurde nicht gefunden.',true);
      const availableById=new Map((current.items||[]).map(item=>[String(item.id),toNum(item.contract_available,0)]));
      const positions=(full.items||[]).filter(item=>(availableById.get(String(item.id))||0)>1e-9);
      if(!positions.length)return toast('Dieser Rahmenvertrag hat keine abrufbare Menge mehr.',true);
      openModal(`Neue AB aus ${full.number}`,`<form id="contractCallOffForm" class="form-grid"><p class="muted">Die ausgewählten Mengen werden als eigener Einzelauftrag angelegt. Dessen Auftragsbestätigung öffnet sich anschließend direkt.</p><div class="grid-2"><label>Abrufdatum<input type="date" name="order_date" value="${escapeHtml(today())}"></label><label>Kundenreferenz<input name="customer_reference" value="${escapeHtml(full.customer_reference||'')}"></label></div><div class="order-delivery-head"><span>Position</span><span>Beschreibung</span><span>Vertragsmenge</span><span>Verbraucht</span><span>Verfügbar</span><span>Jetzt abrufen</span></div><div id="contractCallOffRows">${positions.map(item=>{const available=availableById.get(String(item.id))||0; const used=Math.max(0,toNum(item.quantity,0)-available); return `<div class="order-delivery-row" data-id="${escapeHtml(item.id)}"><b>${escapeHtml(item.article_number||'Freie Position')}</b><span>${escapeHtml(item.description||'')}</span><span>${escapeHtml(toNum(item.quantity,0).toLocaleString('de-DE'))}</span><span>${escapeHtml(used.toLocaleString('de-DE'))}</span><span>${escapeHtml(available.toLocaleString('de-DE'))}</span><input type="number" min="0" max="${escapeHtml(available)}" step="any" value="0"></div>`;}).join('')}</div><div class="modal-actions"><button type="button" class="button" id="cancelContractCallOff">Abbrechen</button><button type="submit" class="button primary">Einzelauftrag und AB erstellen</button></div></form>`,{wide:true});
      $('cancelContractCallOff').onclick=closeModal;
      $('contractCallOffForm').onsubmit=async ev=>{ev.preventDefault(); const form=ev.target; const items=[...form.querySelectorAll('.order-delivery-row')].map(row=>({contract_item_id:Number(row.dataset.id),quantity:toNum(row.querySelector('input').value,0)})).filter(item=>item.quantity>0); if(!items.length)return toast('Bitte mindestens eine Abrufmenge eintragen.',true); try{const data=await api(`/api/v1/contracts/${full.id}/call-off`,{method:'POST',body:JSON.stringify({order_date:form.order_date.value||today(),customer_reference:form.customer_reference.value||'',items})}); await Promise.allSettled([loadOrders(),loadContracts()]); toast(`Einzelauftrag ${data.order.number} wurde angelegt.`); await createOrderConfirmation(data.order);}catch(err){toast(err.message,true);}};
    }catch(err){toast(err.message||String(err),true);}
  }
  function contractDetailHtml(row){
    if(!row)return '';
    return `<div class="order-detail-head"><strong>${escapeHtml(row.number||'')}</strong><span class="muted">${escapeHtml(row.company||'')} - ${escapeHtml(row.lifetime_text||'')}</span></div>${renderTable('contractItems',row.items||[],{localTable:true,noColumnMenu:true})}<div class="table-section-heading"><div><h3>Abrufhistorie</h3><p class="muted">Einzelaufträge, Lieferscheine und Auftragsbestätigungen zu diesem Vertrag – chronologisch mit übernommenen Mengen.</p></div></div>${renderTable('contractCallOffs',row.call_offs||[],{localTable:true,noColumnMenu:true})}`;
  }
  function contractsSummaryHtml(rows){
    const stats=[['Verträge',rows.length],['Belege',rows.reduce((sum,c)=>sum+(c.call_off_count||0),0)],['Abgelaufen',rows.filter(c=>c.lifetime_state==='expired').length],['Läuft bald',rows.filter(c=>c.lifetime_state==='soon').length]];
    return `<div class="contract-cockpit-summary">${stats.map(([label,value])=>`<div class="cockpit-stat"><b>${value}</b><span>${escapeHtml(label)}</span></div>`).join('')}</div>`;
  }
  function contractsSectionHtml(rows, picked){
    const heading='<div class="table-section-heading"><div><h3>Rahmenverträge</h3><p class="muted">Verbrauch, Restlaufzeit und Abrufe aller Rahmenverträge. Vertrag auswählen, um Positionen und Abrufhistorie zu sehen.</p></div></div>';
    const table = renderTable('contractsCockpit', rows);
    if(!rows.length) return `<section class="card table-section-card">${heading}${table}</section>`;
    return `<section class="card table-section-card">${heading}${contractsSummaryHtml(rows)}${table}<div id="contractDetailPanel" class="order-detail-panel"${picked?'':' hidden'}>${contractDetailHtml(picked)}</div></section>`;
  }

  async function openOrderDeliveryPicker(order){
    if(!order?.id)return toast('Bitte zuerst einen Auftrag auswählen.',true);
    try{
      const full=await orderDetails(order.id); const isContractPick=String(full.order_type)==='Rahmenvertrag'; const availFor=i=>toNum(i.quantity,0)-toNum(i.delivered_quantity,0)-toNum(i.pending_quantity,0)+toNum(i.over_delivery_tolerance||0,0); const available=(full.items||[]).filter(i=>isContractPick?availFor(i)>1e-9:toNum(i.open_quantity,0)>1e-9);
      if(!available.length)return toast('Für diesen Auftrag ist keine Liefermenge mehr offen.',true);
      openModal(`Lieferschein aus ${full.number}`, `<div class="form-grid"><p class="muted">Trage nur die Mengen ein, die jetzt geliefert werden. Nicht ausgewählte Restmengen bleiben im Auftrag offen.${String(full.order_type)==='Rahmenvertrag'?' Bei Rahmenverträgen gilt die vereinbarte Liefer-Toleranz; Überlieferungen werden protokolliert und als Hinweis gemeldet.':''}</p><div class="order-delivery-head"><span>Position</span><span>Beschreibung</span><span>Gesamt</span><span>Geliefert</span><span>Offen</span><span>Jetzt liefern</span></div><div id="orderDeliveryRows">${available.map(i=>`<div class="order-delivery-row" data-id="${i.id}"><b>${escapeHtml(i.article_number||'Freie Position')}</b><span>${escapeHtml(i.description||'')}</span><span>${escapeHtml(toNum(i.quantity,0).toLocaleString('de-DE'))}</span><span>${escapeHtml(toNum(i.delivered_quantity,0).toLocaleString('de-DE'))}</span><span>${escapeHtml(toNum(i.open_quantity,0).toLocaleString('de-DE'))}</span><input type="number" min="0" max="${escapeHtml(Math.max(0,toNum(i.quantity,0)-toNum(i.delivered_quantity,0)-toNum(i.pending_quantity,0)+toNum(i.over_delivery_tolerance||0,0)))}" step="any" value="${escapeHtml(Math.max(0,toNum(i.open_quantity,0)))}"></div>`).join('')}</div><div class="modal-actions"><button type="button" class="button" id="cancelOrderDelivery">Abbrechen</button><button type="button" class="button primary" id="createOrderDelivery">Lieferschein erstellen</button></div></div>`, {wide:true});
      $('cancelOrderDelivery').onclick=closeModal; $('createOrderDelivery').onclick=async()=>{ const items=[...document.querySelectorAll('.order-delivery-row')].map(el=>({order_item_id:Number(el.dataset.id),quantity:toNum(el.querySelector('input').value,0)})).filter(i=>i.quantity>0); if(!items.length)return toast('Bitte mindestens eine Liefermenge eintragen.',true); try{ const data=await api(`/api/v1/orders/${full.id}/delivery-note`,{method:'POST',body:JSON.stringify({items})}); closeModal(); await Promise.allSettled([loadOrders(),loadDeliveryNotes()]); renderActiveTab(); const ws=Array.isArray(data.warnings)?data.warnings:[]; toast(ws.length===1?`Hinweis: ${ws[0]}`:ws.length>1?`Hinweise: ${ws[0]} (+${ws.length-1} weitere)`:'Lieferschein erstellt.'); await openDocumentEditor('Lieferschein',data.document.id); }catch(err){toast(err.message,true);} };
    }catch(err){toast(err.message||String(err),true);}
  }
  async function loadDocumentNextNumber(type){
    try{
      const data=await api(`/api/v1/documents/next-number?type=${encodeURIComponent(type)}`);
      state.documentNextNumber=String(data.number||'').trim();
    }catch(err){ state.documentNextNumber=''; }
    return state.documentNextNumber;
  }

  async function openDocumentEditor(docType='Rechnung', documentId=null, correctionSource=null){
    if(!documentId&&!canManageDocument(docType))return toast('Für das Anlegen dieses Belegs fehlt die Berechtigung.',true);
    openModal(documentId ? 'Beleg laden' : docType, '<div class="empty loading">Belegeditor wird geladen...</div>', {wide:true, maximized:true, document:true, lockBackdrop:true});
    state.companies = Array.isArray(state.companies) ? state.companies : (state.cache.companies || []);
    state.products = Array.isArray(state.products) ? state.products : (state.cache.products || []);
    state.units = Array.isArray(state.units) ? state.units : (state.cache.units || []);
    const jobs=[];
    if(!state.companies.length&&has('companies.view')) jobs.push(loadCompanies());
    if(!state.products.length&&has('products.view')) jobs.push(loadProducts());
    if(!state.units.length) jobs.push(loadUnits());
    if(!(state.cache.taxes||[]).length) jobs.push(loadTaxes());
    jobs.push(loadPresets());
    jobs.push(loadPaymentTerms());
    jobs.push(loadDocumentSender());
    jobs.push(api('/api/v1/documents/contact-users').then(data=>{state.documentContactUsers=data.users||[];}));
    const loadResults = await Promise.allSettled(jobs);
    const loadErrors = loadResults.filter(r=>r.status==='rejected').map(r=>r.reason?.message || String(r.reason));
    let doc=null;
    try {
      if(documentId) doc=(await api(`/api/v1/documents/${documentId}`)).document;
      if(correctionSource){
        doc={...correctionSource,id:null,number:'',status:'Entwurf',archived:0,
          source_document_id:correctionSource.id,
          intro_text:`Korrektur zu Lieferschein ${correctionSource.number||''}\n${correctionSource.intro_text||''}`.trim(),
          items:(correctionSource.items||[]).map(item=>({...item,id:null}))};
      }
      const type=doc?.doc_type||doc?.type||docType;
      state.documentNextNumber='';
      const canManage=canManageDocument(type);
      const readonly=!canManage||Boolean(doc?.archived);
      if(doc?.id){ try{doc.attachments=await getAttachments('document',doc.id);}catch{doc.attachments=[];} }
      const items=(doc?.items||[]).map(i=>normalizeItem(doc?.tax_exempt&&i.tax_rate_before_exemption!==null&&i.tax_rate_before_exemption!==undefined?{...i,tax_rate:i.tax_rate_before_exemption}:i));
      if(!items.length) items.push(emptyItem(type==='Lieferschein'||type==='Auftragsbestätigung'?0:19));
      modalTitle.textContent = `${documentEditorTitle(type,doc)}${doc?.number?' · '+doc.number:''}`;
      modalBody.innerHTML = renderDocumentForm(type, doc, items, readonly);
      const documentForm=$('documentForm');
      const metaGrid=documentForm?.querySelector('.document-header-meta-grid');
      if(metaGrid){
        const languageLabel=document.createElement('label');
        languageLabel.className='document-language-field no-print';
        languageLabel.innerHTML=`Belegsprache<select name="language" ${readonly?'disabled':''}><option value="de">Deutsch</option><option value="en">English</option></select>`;
        const statusLabel=metaGrid.querySelector('[data-document-status]')?.closest('label');
        metaGrid.insertBefore(languageLabel,statusLabel||metaGrid.children[1]||null);
        languageLabel.querySelector('select').value=String(doc?.language||'de')==='en'?'en':'de';
        if(type==='Rechnung'){
          const vatLabel=document.createElement('label');
          vatLabel.className='document-recipient-vat-field';
          const selectedCompany=(state.companies||[]).find(c=>String(c.id)===String(doc?.company_id||''));
          vatLabel.innerHTML=`<span>USt-IdNr. des Empfängers <small class="field-hint">optional</small></span><input name="recipient_vat_id" value="${escapeHtml(doc?.recipient_vat_id ?? selectedCompany?.vat_id ?? '')}" ${readonly?'disabled':''}>`;
          metaGrid.appendChild(vatLabel);
          const proformaLabel=document.createElement('label');
          proformaLabel.className='check no-print document-proforma-field';
          proformaLabel.innerHTML=`<input type="checkbox" name="is_proforma" ${doc?.is_proforma?'checked':''} ${readonly?'disabled':''}> Proforma Rechnung`;
          metaGrid.appendChild(proformaLabel);
        }
      }
      const editorHeading=modalBody.querySelector('.document-editor-title');
      if(editorHeading)editorHeading.textContent=doc?.is_proforma?(String(doc?.language||'de')==='en'?'Proforma Invoice':'Proforma Rechnung'):documentEditorTitle(type,doc);
      if(doc?.status==='Abgeschlossen'){
        const finalizeButton=modalBody.querySelector('#finalizeDoc');
        if(finalizeButton) finalizeButton.remove();
        const finalizeAndPrintButton=modalBody.querySelector('#finalizeAndPrintDoc');
        if(finalizeAndPrintButton) finalizeAndPrintButton.remove();
        const saveButton=modalBody.querySelector('#saveDraft');
        if(saveButton) saveButton.textContent='Änderungen speichern';
      }
      upgradeDateInputs(modalBody);
      setupDocumentForm(type, doc, items, readonly, canManage);
      moveModalActionsToHeader();
      wireLinkedDocumentExport(doc, 'document', documentForm);
      if(!doc?.number){
        void loadDocumentNextNumber(type).then(()=>{
          updateDocumentPreview(type,items,$('documentForm'));
          if(state.documentNextNumber){
            modalTitle.textContent = `${documentEditorTitle(type,doc)} · ${state.documentNextNumber}`;
            const numberInput=$('documentForm')?.querySelector('[data-auto-number-input]');
            if(numberInput && !numberInput.value.trim()) numberInput.placeholder=state.documentNextNumber;
          }
        });
      }
      if(loadErrors.length) toast(`Stammdaten konnten nicht vollständig geladen werden: ${loadErrors.join(' / ')}`, true);
    } catch (err) {
      modalTitle.textContent = 'Beleg';
      modalBody.innerHTML = `<div class="empty error-box"><b>Belegeditor konnte nicht geöffnet werden.</b><br>${escapeHtml(err.message || String(err))}<div class="modal-actions"><button type="button" class="button primary" id="closeModalError">OK</button></div></div>`;
      $('closeModalError')?.addEventListener('click', closeModal);
      toast(err.message || String(err), true);
    }
  }
  // Auswahl im Positionsfeld: neben „Freie Position" gibt es den Eintrag
  // „Rabatt". Er ist kein Produkt, sondern eine Zeile, die den Beleg mindert -
  // deshalb der eigene Wert statt einer Produktnummer.
  const DISCOUNT_OPTION='__discount__';
  function emptyItem(defaultTaxRate=19){ return {product_id:'', article_number:'', description:'', quantity:1, unit:'', unit_price:0, tax_rate:defaultTaxRate, source_order_item_id:null, is_discount:0, use_theoretical_stock:0}; }
  function emptyDiscountItem(defaultTaxRate=19){ return Object.assign(emptyItem(defaultTaxRate),{is_discount:1,description:'Rabatt',unit:'Stk.',quantity:1,unit_price:0}); }
  function normalizeItem(i){ return {product_id:i.product_id||'', article_number:i.article_number||'', description:i.description||'', quantity:i.quantity||1, unit:i.unit||'', unit_price:i.unit_price||0, tax_rate:i.tax_rate??19, source_order_item_id:i.source_order_item_id||null, is_discount:i.is_discount?1:0, use_theoretical_stock:i.use_theoretical_stock?1:0}; }
  function addDaysIso(isoDate, days){
    if(!isoDate) return '';
    const d=new Date(`${String(isoDate).slice(0,10)}T12:00:00`);
    if(Number.isNaN(d.getTime())) return '';
    d.setDate(d.getDate()+Math.max(0,Math.trunc(toNum(days,0))));
    return `${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`;
  }
  function daysBetweenIso(fromDate,toDate){
    if(!fromDate||!toDate) return 0;
    const a=new Date(`${String(fromDate).slice(0,10)}T12:00:00`), b=new Date(`${String(toDate).slice(0,10)}T12:00:00`);
    if(Number.isNaN(a.getTime())||Number.isNaN(b.getTime())) return 0;
    return Math.max(0,Math.round((b-a)/86400000));
  }
  function skontoDateFromDocument(doc){
    if(!doc) return '';
    const base=(doc.issue_date||doc.created_at||today()).slice(0,10);
    const days=Math.max(0,Math.trunc(toNum(doc.cash_discount_days,0)));
    return days ? addDaysIso(base,days) : '';
  }
  function isNonFinancialDocument(type){ return type==='Lieferschein'||type==='Auftragsbestätigung'; }
  function isCreditDocument(type){ return type==='Gutschrift'; }
  function documentLanguage(form){ return String(form?.language?.value||form?.__documentData?.language||'de')==='en'?'en':'de'; }
  const DOCUMENT_EN={Rechnung:'Invoice',Lieferschein:'Delivery note',Gutschrift:'Credit note',Mahnung:'Payment reminder','Auftragsbestätigung':'Order confirmation',Bestellung:'Purchase order'};
  function documentDisplayTitle(type,language='de'){ return language==='en'?(DOCUMENT_EN[type]||type):(isCreditDocument(type)?'Rechnungskorrektur':type); }
  function documentTitleForForm(type,form){
    if(form?.__frameworkContract)return documentLanguage(form)==='en'?'Framework order confirmation':'Rahmenauftragsbestätigung';
    if(type==='Rechnung'&&form?.is_proforma?.checked)return documentLanguage(form)==='en'?'Proforma Invoice':'Proforma Rechnung';
    return documentDisplayTitle(type,documentLanguage(form));
  }
  function documentWord(form,de,en){ return documentLanguage(form)==='en'?en:de; }
  function localizedUnitLabel(value,form){
    if(documentLanguage(form)!=='en')return unitLabel(value);
    const raw=String(value||'').trim();
    const unit=mergeUnits((Array.isArray(state.units)&&state.units.length)?state.units:(state.cache.units||[])).find(u=>[u.code,u.symbol,u.name].map(String).includes(raw));
    return String(unit?.symbol_en||unit?.name_en||unit?.symbol||unit?.code||raw);
  }
  function documentEditorTitle(type,doc){ return type==='Auftragsbestätigung'&&doc?.order_id?'Auftrag':documentDisplayTitle(type); }
  function sourceInvoiceLabel(doc){
    const src=doc?.source_document;
    if(!src?.number) return 'keine Rechnung verknüpft';
    const raw=String(src.issue_date||'').slice(0,10);
    let dateLabel='';
    if(/^\d{4}-\d{2}-\d{2}$/.test(raw)){
      const [y,m,d]=raw.split('-'); dateLabel=` · ${d}.${m}.${y}`;
    }
    return `${src.number}${dateLabel}`;
  }
  
  function setDocumentEditorFeedback(form, message = '', tone = 'info'){
    const box = form?.querySelector?.('#documentEditorFeedback');
    if(!box) return;
    const text = String(message || '').trim();
    box.classList.remove('success','error','loading','info');
    if(!text){
      box.classList.add('hidden');
      box.textContent = '';
      return;
    }
    box.classList.remove('hidden');
    box.classList.add(['success','error','loading'].includes(tone) ? tone : 'info');
    box.textContent = text;
  }
  function documentSaveSuccessMessage(type, saved){
    const number = String(saved?.number || '').trim();
    return `${documentDisplayTitle(type)}${number ? ' ' + number : ''} als Entwurf gespeichert.`;
  }

  // Zahlungsvorlagen steuern ausschliesslich Zahlungsziel, Skonto und Fristen.
  // Bedingungstexte bleiben davon voellig unabhaengig.
  function documentPaymentTemplateData(value){
    const [source,id]=String(value||'').split(':');
    const row=source==='term'?(state.cache.paymentTerms||[]).find(p=>String(p.id)===id)
      :(state.cache.presets||[]).find(p=>String(p.id)===id);
    if(!row)return null;
    return {
      paymentDays:Math.max(0,Math.trunc(toNum(row.payment_days,0))),
      discountDays:Math.max(0,Math.trunc(toNum(row.cash_discount_days??row.skonto_days,0))),
      discountPercent:Math.max(0,toNum(row.cash_discount_percent??row.skonto_percent,0))
    };
  }
  function documentTemplatePickerHtml(field,type,readonly=false){
    if(readonly||field==='delivery_terms')return '';
    const isPayment=field==='payment_text';
    const presets=(state.cache.presets||[]).filter(p=>p.active!==false&&p.active!==0);
    const options=isPayment?
      (state.cache.paymentTerms||[]).filter(p=>p.active!==false&&p.active!==0).map(p=>({id:`term:${p.id}`,name:p.name||'Zahlungsvorlage'})):
      presets.filter(p=>(p.applies_to==='Alle Belege'||p.applies_to===type)&&String(p.footer_text||'').trim()).map(p=>({id:`preset:${p.id}`,name:p.name||'Fußtext'}));
    return `<div class="document-template-picker no-print" data-template-field="${field}"><select ${isPayment?'disabled':''} aria-label="${isPayment?'Zahlungsvorlage':'Fußtextvorlage'} auswählen"><option value="">Vorlage auswählen</option>${options.map(p=>`<option value="${escapeHtml(p.id)}">${escapeHtml(p.name)}</option>`).join('')}</select>${isPayment?'':'<button type="button" class="button" data-apply-template>Übernehmen</button>'}</div>`;
  }
  function wireDocumentTemplatePickers(form,type,readonly,refresh){
    if(readonly)return;
    form.querySelectorAll('.document-template-picker[data-template-field]').forEach(box=>{
      const field=box.dataset.templateField;
      const select=box.querySelector('select');
      if(field==='payment_text'){
        // Die Zahlungsvorlage setzt nur Fristen und Skontowerte.
        // Sie bleibt vom Textinhalt getrennt, folgt aber der Freigabe-Checkbox im Editor.
        select.disabled=Boolean(readonly);
        const baseDays=()=>form.__paymentDefaultDays||{paymentDays:0,discountDays:0,discountPercent:0};
        select.addEventListener('change',()=>{
          const chosen=documentPaymentTemplateData(select.value);
          const values=chosen||baseDays();
          const date=String(form.created_at?.value||form.order_date?.value||today()).slice(0,10);
          if(form.payment_days)form.payment_days.value=values.paymentDays;
          if(form.cash_discount_days)form.cash_discount_days.value=values.discountDays;
          if(form.due_date){form.due_date.value=addDaysIso(date,values.paymentDays);syncDateOverlay(form.due_date);}
          if(form.cash_discount_percent)form.cash_discount_percent.value=values.discountPercent;
          if(form.cash_discount_date){form.cash_discount_date.value=values.discountDays?addDaysIso(date,values.discountDays):'';syncDateOverlay(form.cash_discount_date);}
          if(form.override_due_date)form.override_due_date.checked=Boolean(chosen);
          if(form.override_discount)form.override_discount.checked=Boolean(chosen);
          form.__selectedPaymentDays=chosen;
          form.__refreshFinancialOverrides?.();
          refresh?.();
        });
        box._syncPaymentTemplate=()=>{select.disabled=Boolean(readonly);};
      }else{
        box.querySelector('[data-apply-template]')?.addEventListener('click',()=>{
          const value=documentPaymentTemplateData(select.value);
          if(!value)return toast('Bitte zuerst eine Vorlage auswählen.',true);
          const row=(state.cache.presets||[]).find(p=>String(p.id)===String(select.value).split(':')[1]);
          const input=form.elements.namedItem('footer_text');
          if(input&&row){input.value=String(documentLanguage(form)==='en'?(row.footer_text_en||''):(row.footer_text||''));input.dispatchEvent(new Event('input',{bubbles:true}));}
          refresh?.();
        });
      }
    });
  }
  function syncPaymentTemplatePicker(form){
    form.querySelector('.document-template-picker[data-template-field="payment_text"]')?._syncPaymentTemplate?.();
  }
function renderDocumentForm(type, doc, items, readonly){
    const nonFinancial=isNonFinancialDocument(type);
    const credit=isCreditDocument(type);
    const reminder=type==='Mahnung';
    const companyRows=(state.companies||[]).filter(c=>c.is_customer===true||String(doc?.company_id||'')===String(c.id));
    const companyOptions=`<option value="">Bitte wählen</option>`+companyRows.map(c=>`<option value="${c.id}" data-customer-number="${escapeHtml(c.customer_number||'')}" data-supplier-number="${escapeHtml(c.supplier_number||'')}" data-vat-id="${escapeHtml(c.vat_id||'')}" ${String(doc?.company_id||'')===String(c.id)?'selected':''}>${escapeHtml(c.name)}</option>`).join('');
    const addressLabel=nonFinancial?'Lieferadresse':'Rechnungsadresse';
    const thirdSecondRow=type==='Lieferschein'
      ? `<label>Auftrag<input name="order_reference_view" value="${escapeHtml(doc?.order_reference||'—')}" disabled></label>`
      : type==='Auftragsbestätigung'
        ? `<div class="document-due-override"><label class="check no-print"><input type="checkbox" name="override_due_date" ${readonly?'disabled':''}> Zahlungsziel überschreiben</label><label>Zahlungsziel · Tage ab Rechnung<input name="payment_days" type="number" min="0" step="1" value="${escapeHtml(doc?.payment_days??0)}" ${readonly?'disabled':''}></label></div>`
      : credit||reminder
        ? `<label>Ursprungsrechnung<input class="credit-source-reference" value="${escapeHtml(sourceInvoiceLabel(doc))}" disabled></label>`
        : `<div class="document-due-override"><label class="check no-print"><input type="checkbox" name="override_due_date" ${readonly?'disabled':''}> Zahlungsfrist manuell überschreiben</label><label>Fällig<input name="due_date" type="date" value="${escapeHtml((doc?.due_date||'').slice(0,10))}" ${readonly?'disabled':''}></label></div>`;
    // Adressbereich: Hauptadresstyp immer aktiv. Die beiden anderen Typen
    // sind ueber gesammelte Checkboxen darueber zugeschaltet (Standard: an);
    // wenn eine Checkbox aus ist, bleibt die Zeile sichtbar, aber ihr Dropdown
    // ist deaktiviert. Neben jedem Dropdown steht ein Manuell-Feld - nie
    // deaktiviert, leer mit Platzhalter; erst eine Eingabe ueberschreibt die
    // ausgewaehlte Adresse.
    const mainBilling=!nonFinancial;
    const mainDelivery=nonFinancial;
    const mainKind=mainBilling?'billing':'delivery';
    const addressToggle=(kind,label)=>{
      const checked=doc&&doc[`show_${kind}_address`]!==undefined?Boolean(doc[`show_${kind}_address`]):(kind===mainKind);
      return `<label class="check"><input type="checkbox" name="show_${kind}_address" ${checked?'checked':''} ${readonly?'disabled':''}> ${label} anzeigen</label>`;
    };
    const manualPlaceholder='Firma\nStraße\nPLZ Ort';
    const addressRow=(kind,label,selectName,selectId,main=false)=>{
      const text=String(doc?.[`${kind}_address_text`]||'');
      return `<div class="document-address-row${main?' document-address-row-main':''}" data-address-kind="${kind}">`
        +`<label>${label}<select name="${selectName}" id="${selectId}" data-address-role="${kind}" ${readonly?'disabled':''}><option value="">${main?label:'Leer'}</option></select></label>`
        +`<label class="document-address-extra-label">Adresszusatz<input type="text" name="${kind}_address_extra" maxlength="160" placeholder="z. B. Halle 2" value="${escapeHtml(doc?.[`${kind}_address_extra`]||'')}" ${readonly?'disabled':''}></label>`
        +`<textarea class="hidden" name="${kind}_address_text" aria-hidden="true" tabindex="-1">${escapeHtml(text)}</textarea>`
        +`</div>`;
    };
    const addressTogglesHtml=`<div class="document-address-toggles no-print">${mainDelivery?addressToggle('billing','Rechnungsadresse'):addressToggle('delivery','Lieferadresse')}${mainDelivery?addressToggle('delivery','Lieferadresse'):addressToggle('billing','Rechnungsadresse')}${addressToggle('buyer','Auftraggeberadresse')}</div>`;
    const mainRow=addressRow(mainKind,addressLabel,'recipient_address_id','docAddress',true);
    const otherRow=mainDelivery?addressRow('billing','Rechnungsadresse','billing_address_id','docBillingAddress'):addressRow('delivery','Lieferadresse','delivery_address_id','docDeliveryAddress');
    const buyerRow=addressRow('buyer','Auftraggeberadresse','buyer_address_id','docBuyerAddress');
    const recipientCellHtml=`<div class="document-address-stack">${addressTogglesHtml}${mainRow}${otherRow}${buyerRow}</div>`;
    const referenceFieldHtml=`<label>Kundenreferenz / Bestellnr.<input name="customer_reference" value="${escapeHtml(doc?.customer_reference||'')}" ${readonly?'disabled':''}></label>`;
    const contactFieldHtml=`<label>Ansprechpartner beim Empfänger<select name="company_contact_id" id="docContact" ${readonly?'disabled':''}><option value="">Standardansprechpartner</option></select></label>`;
    const docTaxExempt=Boolean(doc?.tax_exempt);
    const itemHeader=nonFinancial
      ? `<div class="item-row-head nonfinancial${type==='Auftragsbestätigung'?' confirmation-prices':''}"><span>Position</span><span>Beschreibung</span><span>Menge</span>${type==='Auftragsbestätigung'?'<span>AB-Einzelpreis netto</span><span>MwSt.</span>':''}<span></span></div>`
      : credit
        ? `<div class="item-row-head credit${docTaxExempt?' no-tax':''}"><span>Beschreibung</span><span>Menge</span><span>Einheit</span><span>Nettobetrag</span>${docTaxExempt?'':'<span class="tax-col-label">Steuer</span>'}<span>Gesamt</span><span></span></div>`
        : `<div class="item-row-head${docTaxExempt?' no-tax':''}"><span>Position</span><span>Beschreibung</span><span>Menge</span><span>Einheit</span><span>Einzelpreis</span>${docTaxExempt?'':'<span class="tax-col-label">Steuer</span>'}<span>Gesamt</span><span></span></div>`;
    const customerDiscountHtml=type==='Rechnung'
      ?`<div class="document-customer-discount no-print"><label>Kundenrabatt %<input name="discount_percent" type="number" min="0" max="100" step="any" value="${escapeHtml(doc?.discount_percent??0)}" ${readonly?'disabled':''}></label><span class="field-hint">Für diesen Beleg ändern. 0 % deaktiviert den Kundenrabatt.</span></div>`
      :`<input type="hidden" name="discount_percent" value="${escapeHtml(doc?.discount_percent||0)}">`;
    let financialTail='';
    if(type==='Auftragsbestätigung'){
      financialTail=`<div id="documentTotals" class="totals"></div><div class="line"></div><label class="check no-print document-discount-override"><input type="checkbox" name="override_discount" ${readonly?'disabled':''}> Skonto manuell überschreiben</label><div class="document-terms-grid"><label>Skonto %<input name="cash_discount_percent" inputmode="decimal" value="${escapeHtml(doc?.cash_discount_percent||0)}" ${readonly?'disabled':''}></label><label>Skontofrist · Tage ab Rechnung<input name="cash_discount_days" type="number" min="0" step="1" value="${escapeHtml(doc?.cash_discount_days??0)}" ${readonly?'disabled':''}></label></div>`;
    }else if(reminder){
      financialTail='<div id="documentTotals" class="totals"></div>';
    }else if(!nonFinancial){
      financialTail=credit
        ? `<div class="line"></div><div class="totals credit-totals" id="documentTotals"></div>`
        : `<div class="line"></div><label class="check no-print document-discount-override"><input type="checkbox" name="override_discount" ${readonly?'disabled':''}> Skonto manuell überschreiben</label><div class="document-terms-grid"><label>Skonto %<input name="cash_discount_percent" inputmode="decimal" value="${escapeHtml(doc?.cash_discount_percent||0)}" ${readonly?'disabled':''}></label><label>Skontofrist<input name="cash_discount_date" type="date" value="${escapeHtml(skontoDateFromDocument(doc))}" ${readonly?'disabled':''}></label></div><div class="totals" id="documentTotals"></div>`;
    }
    const showInvoiceConditions=!credit&&type!=='Lieferschein';
    const showDeliveryConditions=!credit&&type!=='Mahnung';
    const showSkontoConditions=(!nonFinancial||type==='Auftragsbestätigung')&&!credit&&!reminder;
    const paymentTemplateHtml=showInvoiceConditions&&!reminder?documentTemplatePickerHtml('payment_text',type,readonly):'';
    const conditionFields=[
      showInvoiceConditions?`<label class="condition-payment">Zahlungsbedingungen<textarea name="payment_text" ${readonly?'disabled':''}>${escapeHtml(doc?.payment_text||'')}</textarea></label>`:'',
      showSkontoConditions?`<label class="condition-skonto">Skontobedingungen<textarea name="skonto_text" ${readonly?'disabled':''}>${escapeHtml(doc?.skonto_text||'')}</textarea></label>`:'',
      showDeliveryConditions?`<label class="condition-delivery">Lieferbedingungen<textarea name="delivery_terms" ${readonly?'disabled':''}>${escapeHtml(doc?.delivery_terms||'')}</textarea></label>`:''
    ].filter(Boolean).join('');
    const conditionLayoutClass=type==='Lieferschein'?'condition-delivery-only':'condition-three-columns';
    const conditionFieldsHtml=conditionFields?`<section class="document-conditions-shell"><label class="check no-print document-condition-override"><input type="checkbox" name="override_conditions"> Bedingungen für diesen Beleg manuell überschreiben</label>${paymentTemplateHtml?`<div class="document-payment-template-slot no-print">${paymentTemplateHtml}</div>`:''}<section class="document-conditions-editor ${conditionLayoutClass}">${conditionFields}</section></section>`:'';
    const freeSourceNeedsPrice=type==='Rechnung'&&doc?.status!=='Abgeschlossen'&&(doc?.source_documents||[]).some(x=>x.doc_type==='Lieferschein'||x.type==='Lieferschein')&&items.some(i=>!i.product_id&&!i.source_order_item_id&&Math.abs(toNum(i.unit_price,0))<1e-12);
    const invoiceSourceHtml=type==='Rechnung' ? `<div class="document-invoice-source no-print"><label>Lieferscheinbezug<select name="manual_source_document_id" id="invoiceDeliverySource"><option value="">Kein Lieferschein verknüpft</option></select></label><span class="muted">Kann auch nachträglich geändert werden. Eine neue Auswahl ersetzt vorhandene Lieferscheinverknüpfungen.</span></div>` : '';
    const sourcePriceWarning=freeSourceNeedsPrice?`<div class="info-box warning-box no-print source-price-warning"><div><b>Preis prüfen</b> <span>Mindestens eine freie Lieferscheinposition besitzt keinen gespeicherten Verkaufspreis. Bitte den Preis vor dem Abschließen der Rechnung ergänzen. Falls 0,00 € bewusst korrekt ist, bestätige das ausdrücklich.</span></div><label class="check"><input type="checkbox" name="confirm_zero_source_prices"> 0,00 € für die verbleibenden freien Positionen ist korrekt</label></div>`:'';
    const deliveryStockShortfallOption=type==='Lieferschein'&&!readonly?`<div class="info-box warning-box no-print delivery-stock-shortfall-option"><label class="check"><input type="checkbox" name="allow_stock_shortfall"> Trotz Fehlbestand buchen</label><span>Nur beim Abschließen verwenden, wenn die Lieferung trotz fehlendem Lagerbestand erfolgt. Der Bestand kann dadurch negativ werden; die Buchung wird in der Lieferscheintabelle gekennzeichnet.</span></div>`:'';
    const creditNegativeHint=credit?'<div class="small-note no-print credit-negative-hint">Negative Korrekturbeträge sind erlaubt: Eine Position mit negativem Nettobetrag mindert nichts, sondern erhöht den offenen Betrag der Rechnung.</div>':'';
    const paymentHistory=type==='Rechnung'&&doc?.id&&!doc?.is_proforma?`<section class="editor-section financial-history no-print"><div class="section-title-row"><div><h3>Zahlungen und Rückzahlungen</h3>${toNum(doc.customer_credit_amount,0)>0.005?`<p class="muted">Aktuelles Kundenguthaben: <b>${escapeHtml(fmtMoney(doc.customer_credit_amount))}</b></p>`:''}</div></div>${(doc.payments||[]).length?`<div class="attachment-list">${(doc.payments||[]).map(x=>`<div class="attachment-row"><div><b>${escapeHtml(x.entry_type||'Zahlung')}</b><span>${escapeHtml(String(x.paid_at||'').slice(0,10))}${x.payment_method?` · ${escapeHtml(x.payment_method)}`:''}${x.reference?` · ${escapeHtml(x.reference)}`:''}</span></div><strong>${escapeHtml(fmtMoney(x.amount))}</strong></div>`).join('')}</div>`:'<div class="empty small-empty">Noch keine Zahlungen oder Rückzahlungen gebucht.</div>'}</section>`:'';
    const attachmentPanel=attachmentPanelHtml('document',doc?.id,doc?.attachments||[],canManageDocument(type)&&!doc?.archived,'document');
    const outputsPanel=documentOutputsHtml(doc,canManageDocument(type));
    const shellClasses=['document-shell'];
    if(nonFinancial) shellClasses.push('nonfinancial-document');
    if(credit) shellClasses.push('credit-document');
    if(state.documentSplitViewEnabled) shellClasses.push('split-view');
    return `<form id="documentForm" class="${shellClasses.join(' ')}" data-doc-type="${escapeHtml(type)}" data-document-id="${escapeHtml(doc?.id||'')}"><div class="document-editor-view"><div class="paper document-form-surface"><input type="hidden" name="order_id" value="${escapeHtml(doc?.order_id||'')}"><div class="document-header-shell"><div class="document-editor-headline"><div><span class="document-editor-kicker">Belegeditor</span><h2 class="document-editor-title">${escapeHtml(documentDisplayTitle(type))}</h2></div></div><div class="document-editor-header-grid"><section class="document-header-panel document-header-recipient-panel"><div class="document-header-section-title">Empfänger</div><label class="document-header-company-field">Unternehmen<select name="company_id" id="docCompany" ${readonly?'disabled':''}>${companyOptions}</select></label>${recipientCellHtml}</section><section class="document-header-panel document-header-meta-panel"><div class="document-header-meta-grid"><label class="document-number-field">Belegnummer<input name="number" data-auto-number-input value="${escapeHtml(doc?.number||'')}" placeholder="${escapeHtml(doc?.number || state.documentNextNumber || 'Automatisch nach Nummernkreis')}" ${readonly?'disabled':''}></label><label>Belegstatus<input data-document-status value="${escapeHtml(doc?.status||'Entwurf')}" disabled></label>${type==='Auftragsbestätigung'&&doc?.order_status?`<label>Auftragsstatus<input value="${escapeHtml(doc.order_status)}" disabled></label>`:''}<label>Belegdatum<input name="created_at" type="date" value="${escapeHtml((doc?.issue_date||doc?.created_at||today()).slice(0,10))}" ${readonly?'disabled':''}></label>${thirdSecondRow}${type==='Auftragsbestätigung'?`<label class="document-rv-delivery-date">Liefertermin<input name="rv_delivery_date" type="date" value="${escapeHtml((doc?.rv_delivery_date||doc?.rv_defaults?.rv_delivery_date||'').slice(0,10))}" ${readonly?'disabled':''}></label><label class="check document-rv-delivery-override no-print"><input type="checkbox" name="rv_override_delivery_date" ${doc?.rv_override_delivery_date?'checked':''} ${readonly?'disabled':''}> Liefertermin manuell überschreiben</label>`:''}${contactFieldHtml}${referenceFieldHtml}</div></section></div></div><div id="documentEditorFeedback" class="document-editor-feedback hidden no-print" role="status" aria-live="polite"></div>${credit&&doc?.source_document?.number?`<div class="credit-reference-note">Diese Rechnungskorrektur mindert die Ursprungsrechnung <b>${escapeHtml(doc.source_document.number)}</b>.</div>`:''}${sourcePriceWarning}${deliveryStockShortfallOption}${creditNegativeHint}<label>Einleitung<textarea name="intro_text" ${readonly?'disabled':''}>${escapeHtml(doc?.intro_text||'')}</textarea></label>${!nonFinancial&&!reminder?`<label class="check no-print tax-exempt-check"><input type="checkbox" name="tax_exempt" ${doc?.tax_exempt?'checked':''} ${readonly?'disabled':''}> Keine Mehrwertsteuer auf diesem Beleg berechnen (keine Steuer auf dem Beleg anzeigen)</label>`:''}${invoiceSourceHtml}<div class="items-editor${type==='Mahnung'?' hidden':''}"><h3>Positionen</h3>${itemHeader}<div id="documentItems"></div><button type="button" class="button no-print" id="addItem" ${readonly?'disabled':''}>Position hinzufügen</button></div>${customerDiscountHtml}${financialTail}${conditionFieldsHtml}<label class="document-additional-info">Zusätzliche Informationen<textarea name="additional_info" placeholder="Optionaler Hinweis unter den Bedingungen" ${readonly?'disabled':''}>${escapeHtml(doc?.additional_info||'')}</textarea></label><label>Fußtext<textarea name="footer_text" ${readonly?'disabled':''}>${escapeHtml(doc?.footer_text||'')}</textarea></label>${documentTemplatePickerHtml('footer_text',type,readonly)}<label class="check no-print"><input type="checkbox" name="show_user_contact" ${doc?.show_user_contact===false?'':'checked'} ${readonly?'disabled':''}> Ansprechpartner auf dem Beleg anzeigen</label><label class="no-print">Interner Ansprechpartner<select name="document_contact_user_id" id="docInternalContact" ${readonly?'disabled':''}></select></label><label class="check no-print"><input type="checkbox" name="override_document_contact" ${readonly?'disabled':''}> Ansprechpartner überschreiben</label><label class="check no-print"><input type="checkbox" name="show_customer_number" ${doc?.show_customer_number===false||doc?.show_customer_number===0?'':'checked'} ${readonly?'disabled':''}> Kundennummer im Infoblock anzeigen</label>${paymentHistory}${attachmentPanel}${outputsPanel}</div><aside class="document-preview-pane no-print"><div class="section-title-row"><div><h3>PDF-Vorschau</h3><p class="muted">Live-Vorschau im aktuellen Stand. Fehlende Felder werden als Platzhalter angezeigt.</p></div></div><div id="documentLivePreview" class="document-live-preview"></div></aside></div><div class="modal-actions document-editor-actions no-print"><div class="document-action-group document-action-left"><button type="button" class="button" id="toggleDocumentPreview">PDF-Vorschau</button></div><div class="document-action-group document-action-right">${doc?.id&&!readonly?'<button type="button" class="button danger" id="discardDoc">Entwurf verwerfen</button>':''}<button type="button" class="button" id="saveDraft" ${readonly?'disabled':''}>Entwurf speichern</button><button type="button" class="button" id="finalizeAndPrintDoc" ${readonly?'disabled':''}>Abschließen und Drucken</button><button type="button" class="button primary" id="finalizeDoc" ${readonly?'disabled':''}>Abschließen</button></div></div></form>`;
  }
  function selectedOptionText(select, fallback=''){
    if(!select)return fallback;
    const text=select.options?.[select.selectedIndex]?.textContent || '';
    return text.replace(/^Bitte wählen\s*/,'').trim() || fallback;
  }
  const cleanImportedAddressLabel=value=>String(value||'').replace(/^\s*Import\s*(?:[-–—·:]\s*)?/i,'').trim();
  const cleanAddressDisplayLabel=value=>cleanImportedAddressLabel(value).replace(/^\s*(?:Rechnung|Rechnungsadresse|Lieferung|Lieferadresse|Auftraggeber|Auftraggeberadresse|Adresse)\s*(?:[-–—·:]\s*)?/i,'').trim();
  const addressOptionLabel=a=>{
    const city=[a?.postal_code,a?.city].filter(Boolean).join(' ');
    const head=cleanAddressDisplayLabel(a?.company_name||a?.label||'');
    return [head,a?.street,city].filter(Boolean).join(' · ');
  };
  // Smart-Select Overlay: readonly Input mit Suchfeld + Liste + optional "Hinzufügen"-Eintrag.
  // Das Overlay wird unter dem Input positioniert und verdunkelt das umgebende Formular.
  // ESC oder Klick außerhalb schließt das Overlay; nach 2 Sekunden ohne ESC auch automatisch.
  let smartSelectStack=[];
  function closeSmartSelect(){ while(smartSelectStack.length){ smartSelectStack.pop()(); }
  }
  function createSmartSelect(container,config){
    const{
      options=[], valueField='id', displayField='label', value='', selectedLabel='', 
      placeholder='Auswählen', searchPlaceholder='Suchen…', 
      addLabel=null, onCreateNew=null, maxHeight='240px',
      onSelect, onOpen,
    }=config;
    const overlay=document.createElement('div');
    overlay.className='smart-select-overlay';
    overlay.setAttribute('role','dialog');
    overlay.setAttribute('aria-label','Auswahl');
    // Backdrop hinter dem Formular (nicht über das ganze Fenster, nur den unmittelbaren Bereich)
    const backdrop=document.createElement('div');
    backdrop.className='smart-select-backdrop';
    overlay.appendChild(backdrop);
    // Inhalt des Overlays
    const panel=document.createElement('div');
    panel.className='smart-select-panel';
    overlay.appendChild(panel);
    const inputLine=document.createElement('div');
    inputLine.className='smart-select-input-line';
    const searchInput=document.createElement('input');
    searchInput.type='text';
    searchInput.className='smart-select-search';
    searchInput.value='';
    searchInput.placeholder=searchPlaceholder||'Suchen…';
    searchInput.setAttribute('autocomplete','off');
    searchInput.setAttribute('aria-label',searchPlaceholder||'Suchen');
    const clearButton=document.createElement('button');
    clearButton.type='button';
    clearButton.className='smart-select-clear';
    clearButton.textContent='×';
    clearButton.setAttribute('aria-label','Auswahl aufheben');
    clearButton.addEventListener('click',()=>{ searchInput.value=''; renderList(''); searchInput.focus(); });
    inputLine.appendChild(searchInput);
    inputLine.appendChild(clearButton);
    panel.appendChild(inputLine);
    const listContainer=document.createElement('div');
    listContainer.className='smart-select-list';
    listContainer.style.maxHeight=maxHeight||'240px';
    panel.appendChild(listContainer);
    let selectedValue=String(value||'');
    let currentOptions=[];
    let escTimer=null;
    let isOpen=false;
    function renderList(query){
      const q=String(query||'').toLowerCase().trim();
      const filtered=q? options.filter(opt=>{
        const label=String(opt[displayField]??'').toLowerCase();
        const val=String(opt[valueField]??'').toLowerCase();
        return label.includes(q)||val.includes(q);
      }): options.slice();
      currentOptions=filtered;
      if(!filtered.length){
        if(q){
          listContainer.innerHTML=`<div class="smart-select-empty">Keine Treffer für <b>${escapeHtml(q)}</b></div>`;
        } else {
          listContainer.innerHTML='<div class="smart-select-empty">Keine Optionen</div>';
        }
        return;
      }
      listContainer.innerHTML=filtered.map(opt=>{
        const v=String(opt[valueField]??'');
        const label=String(opt[displayField]??'');
        const selected=v===String(selectedValue);
        return `<div class="smart-select-option${selected?' selected':''}" data-value="${escapeHtml(v)}" role="option" aria-selected="${selected?'true':'false'}">${escapeHtml(label)}</div>`;
      }).join('');
      listContainer.querySelectorAll('.smart-select-option').forEach(el=>{
        el.addEventListener('click',()=>{
          const v=el.dataset.value;
          if(v===null)return;
          selectedValue=v;
          const chosen=options.find(o=>String(o[valueField]??'')===v)||{};
          input.value=String(chosen[displayField]??'');
          input.dataset.value=v;
          close();
          if(onSelect) onSelect(chosen);
        });
        el.addEventListener('mouseenter',()=>{
          listContainer.querySelectorAll('.smart-select-option').forEach(o=>o.classList.remove('selected'));
          el.classList.add('selected');
          el.setAttribute('aria-selected','true');
        });
      });
    }
    function open(){
      if(isOpen)return;
      isOpen=true;
      document.body.classList.add('smart-select-open');
      searchInput.value='';
      selectedValue=String(input.dataset.value||'');
      renderList('');
      searchInput.focus();
      if(onOpen) onOpen();
      startEscTimer();
    }
    function close(){
      if(!isOpen)return;
      isOpen=false;
      document.body.classList.remove('smart-select-open');
      overlay.remove();
      if(escTimer){ clearTimeout(escTimer); escTimer=null; }
      smartSelectStack=smartSelectStack.filter(s=>s!==close);
    }
    function startEscTimer(){
      // Kein automatisches Schliessen: Die Suche bleibt offen, bis der Nutzer
      // auswählt, ESC drückt oder bewusst ausserhalb klickt.
    }
    function resetEscTimer(){}
    // Reagiere auf Tastatureingaben
    searchInput.addEventListener('input',()=>renderList(searchInput.value));
    searchInput.addEventListener('keydown',(e)=>{
      if(e.key==='Escape'){ e.preventDefault(); close(); return; }
      if(e.key==='ArrowDown'||e.key==='ArrowUp'){
        e.preventDefault();
        const optionsEl=listContainer.querySelectorAll('.smart-select-option');
        if(!optionsEl.length)return;
        const idx=Array.from(optionsEl).findIndex(o=>o.classList.contains('selected'));
        const nextIdx=e.key==='ArrowDown'? Math.min(optionsEl.length-1, idx+1): Math.max(0, idx-1);
        optionsEl.forEach(o=>o.classList.remove('selected'));
        optionsEl[nextIdx]?.classList.add('selected');
        optionsEl[nextIdx]?.setAttribute('aria-selected','true');
        optionsEl[nextIdx]?.scrollIntoView({block:'nearest'});
      }
      if(e.key==='Enter'){
        const sel=listContainer.querySelector('.smart-select-option.selected');
        if(sel){ sel.click(); }
      }
      resetEscTimer();
    });
    // Klick außerhalb schließt
    document.addEventListener('mousedown',(e)=>{
      if(!isOpen)return;
      if(overlay.contains(e.target))return;
      if(container.contains(e.target))return;
      close();
    },true);
    // "Hinzufügen"-Eintrag am Ende
    let addOptEl=null;
    if(addLabel&&onCreateNew){
      addOptEl=document.createElement('div');
      addOptEl.className='smart-select-option smart-select-add';
      addOptEl.textContent=addLabel;
      addOptEl.setAttribute('role','option');
      addOptEl.addEventListener('click',async()=>{
        overlay.classList.add('loading');
        try{
          if(onCreateNew){
            const result=await onCreateNew();
            if(result&&result.id!=null){
              selectedValue=String(result.id);
              input.value=String(result[displayField]??result.label??result.name??result.id);
              input.dataset.value=String(result.id);
              close();
              if(onSelect) onSelect(result);
            }
          }
        }catch(err){ toast(err?.message||String(err),true); }
        overlay.classList.remove('loading');
      });
      panel.appendChild(addOptEl);
    }
    // Positionierung: direkt unter dem Container
    function positionOverlay(){
      const rect=container.getBoundingClientRect();
      const spaceBelow=window.innerHeight-rect.bottom;
      const spaceAbove=rect.top;
      let top=rect.bottom+2;
      if(spaceBelow<180 && spaceAbove>spaceBelow){
        top=rect.top-180;
        if(top<8) top=8;
      }
      panel.style.minWidth=Math.max(rect.width,260)+'px';
      overlay.style.top=top+'px';
      const width=Math.max(overlay.offsetWidth,panel.offsetWidth,rect.width,260);
      overlay.style.left=Math.max(8,Math.min(rect.left,window.innerWidth-width-8))+'px';
    }
    overlay.addEventListener('mousedown',e=>e.stopPropagation());
    panel.addEventListener('mousedown',e=>e.stopPropagation());
    const reposition=()=>{ if(isOpen) positionOverlay(); };
    // Wenn sich Fenster oder scrollende Modale bewegen, neu positionieren.
    window.addEventListener('resize',reposition,{passive:true});
    window.addEventListener('scroll',reposition,{passive:true,capture:true});
    // Komplettes Overlay-Template
    const input=document.createElement('input');
    input.type='text';
    input.className='smart-select-input';
    input.value=selectedLabel||value||'';
    input.placeholder=placeholder||'Auswählen';
    input.readOnly=true;
    input.setAttribute('aria-label','Auswahl');
    input.dataset.value=value||'';
    container.appendChild(input);
    container.addEventListener('click',(e)=>{
      if(e.target!==input)return;
      if(isOpen){ close(); return; }
      // Overlay bewusst am body platzieren: so ist es nicht vom scrollenden
      // Modal-/Tabellen-Container abhängig und bleibt direkt am Feld.
      document.body.appendChild(overlay);
      open();
      positionOverlay();
      requestAnimationFrame(positionOverlay);
    });
    // ESC zum Schließen des Overlays (wenn offen)
    const escHandler=(e)=>{
      if(e.key==='Escape'&&isOpen){
        e.preventDefault(); close();
      }
    };
    document.addEventListener('keydown',escHandler);
    // Store cleanup
    const cleanup=()=>{
      document.removeEventListener('keydown',escHandler);
      window.removeEventListener('resize',reposition);
      window.removeEventListener('scroll',reposition,{capture:true});
      if(isOpen) close();
    };
    smartSelectStack.push(cleanup);
    return{ input, close, cleanup, setValue:v=>{ selectedValue=v; const opt=options.find(o=>String(o[valueField]??'')===String(v)); input.value=opt?String(opt[displayField]??''):''; input.dataset.value=v; } };
  }
  function enhanceSearchableSelects(root=document){
    const excludedNames=new Set([
      'price_basis','order_type','status','tax_rate','unit','unit_code','movement_type','payment_method','active','supplier_id','order_id',
      'reset_mode','doc_type','pre_doc_type','applies_to','footer_layout','default_tax_rate','is_default',
      'importDuplicateMode','importTargetType','importHasHeader','footer_layout'
    ]);
    const excludedIds=new Set(['importDuplicateMode','importTargetType','importHasHeader','importSheet']);
    const entityNames=new Set([
      'product_id','cp_product_id','company_id','supplier_id','order_id','company_contact_id',
      'recipient_address_id','billing_address_id','delivery_address_id','buyer_address_id','article_series_id'
    ]);
    root.querySelectorAll('select').forEach(select=>{
      const name=String(select.name||'');
      const id=String(select.id||'');
      if(select.dataset.smartEnhanced==='1'||select.disabled||select.closest('.smart-select-skip'))return;
      if(excludedNames.has(name)||excludedIds.has(id))return;
      if(select.closest('.price-basis-row')||select.classList.contains('price-basis-select'))return;
      const entity=entityNames.has(name)||select.matches('.item-product,[data-article-series]');
      const meaningfulOptions=[...select.options].filter(opt=>String(opt.value||'').trim()||String(opt.textContent||'').trim());
      const force=entity && meaningfulOptions.length>1;
      if(!force && select.options.length<12)return;
      const holder=document.createElement('span');
      holder.className='smart-select-holder';
      select.parentNode.insertBefore(holder,select);
      holder.appendChild(select);
      select.classList.add('smart-select-native-hidden');
      select.dataset.smartEnhanced='1';
      const options=[...select.options].map(opt=>({id:opt.value,label:opt.textContent||''}));
      const current=select.options[select.selectedIndex]?.textContent||'';
      createSmartSelect(holder,{options,valueField:'id',displayField:'label',value:select.value,selectedLabel:current,placeholder:current||'Auswählen',searchPlaceholder:'Suchen…',maxHeight:'320px',onSelect:opt=>{
        select.value=String(opt.id??'');
        select.dispatchEvent(new Event('input',{bubbles:true}));
        select.dispatchEvent(new Event('change',{bubbles:true}));
      }});
    });
  }
  // Steuersatz der einzelnen Position, bei steuerbefreiten Belegen 0 %.
  function previewItemTaxPercent(item, exempt=false){
    const rate=exempt ? 0 : toNum(item?.tax_rate,0);
    return `${rate.toLocaleString('de-DE',{maximumFractionDigits:3})} %`;
  }
  function previewTotals(items, form){
    return documentTotalsFor(items, form);
  }
  // Dieselbe prozentuale Rabattberechnung wie im Server; feste Rabattpositionen
  // bleiben als eigene Positionen erhalten.
  function decimalRatio(value){
      const text=String(value).toLowerCase();
      const [coefficient,exponent='0']=text.split('e');
      const decimals=(coefficient.split('.')[1]||'').length;
      let numerator=BigInt(coefficient.replace('.','')),denominator=1n;
      const scale=decimals-Number(exponent);
      if(scale>=0)denominator*=10n**BigInt(scale);else numerator*=10n**BigInt(-scale);
      return [numerator,denominator];
  }
  function roundDecimalRatio(numerator,denominator){
    const sign=numerator<0n?-1n:1n,absolute=numerator*sign;
    return sign*((absolute+denominator/2n)/denominator);
  }
  function decimalProductCents(...values){
    // Decimal multiplication and ROUND_HALF_UP, matching document_math.py.
    let numerator=100n,denominator=1n;
    for(const value of values){const [n,d]=decimalRatio(value);numerator*=n;denominator*=d;}
    return roundDecimalRatio(numerator,denominator);
  }
  function documentTotalsFor(items, form){
    let subtotal=0n,netCents=0n; const byRate=new Map();
    const discount=Math.min(100,Math.max(0,toNum(form?.discount_percent?.value,0)));
    const [discountNumerator,discountDenominator]=decimalRatio(discount);
    for(const item of items||[]){
      const before=decimalProductCents(toNum(item.quantity,0),toNum(item.unit_price,0));
      const lineNet=roundDecimalRatio(before*(100n*discountDenominator-discountNumerator),100n*discountDenominator);
      const rate=toNum(item.tax_rate,0);
      subtotal+=before;netCents+=lineNet;
      byRate.set(rate,(byRate.get(rate)||0n)+lineNet);
    }
    // Negative Gruppen (Korrekturposition, Rabatt) bleiben echte Steuerzeilen -
    // sie fallen nur in der Sortierung nach hinten.
    const groups=[...byRate.entries()]
      .map(([rate,base])=>({rate,base:Number(base)/100}))
      .sort((a,b)=>b.base-a.base);
    let tax=0n;
    const taxGroups=groups.map(group=>{
      const amount=decimalProductCents(group.base,group.rate,.01);
      tax+=amount;
      return {rate:group.rate,base:group.base,amount:Number(amount)/100};
    });
    return {netBeforeDiscount:Number(subtotal)/100,net:Number(netCents)/100,tax:Number(tax)/100,gross:Number(netCents+tax)/100,taxGroups};
  }
  function documentTaxExemptNoteHtml(form){
    if(!state.documentTaxExempt) return '';
    const source=documentSenderSource(form);
    const note=senderValue(source,'sender/tax_exempt_note');
    if(!note) return '';
    return `<div class="preview-tax-exempt-note">${escapeHtml(note)}</div>`;
  }
  function documentSenderSource(form){
    const doc=form?.__documentData || {};
    const snap=doc.sender_snapshot && typeof doc.sender_snapshot === 'object' ? doc.sender_snapshot : {};
    const snapHasValue=Object.values(snap).some(value => String(value ?? '').trim());
    // An empty sender cache must not hide valid general settings. Keep both
    // sources, so a failed first request cannot make the footer disappear.
    const settings={
      ...(state.cache.generalSettings || {}),
      ...(state.cache.documentSenderSettings || {}),
    };
    return {snapshot: snapHasValue ? snap : null, settings};
  }
  function senderValue(source, key){
    const shortKey=key.replace(/^sender\//,'');
    // Historical snapshots sometimes have empty short keys and populated
    // namespaced keys (or vice versa). Use the first non-empty value.
    const candidates=[
      source?.snapshot?.[shortKey], source?.snapshot?.[key],
      source?.settings?.[key], source?.settings?.[shortKey]
    ];
    const value=candidates.find(candidate=>String(candidate??'').trim());
    return String(value??'').trim();
  }
  function documentSenderHtml(form){
    const source=documentSenderSource(form);
    const company=[senderValue(source,'sender/company_name'), senderValue(source,'sender/legal_form')].filter(Boolean).join(' ');
    const address=[senderValue(source,'sender/street'), [senderValue(source,'sender/postal_code'), senderValue(source,'sender/city')].filter(Boolean).join(' ')].filter(Boolean);
    const country=senderValue(source,'sender/country');
    const contact=[senderValue(source,'sender/phone'), senderValue(source,'sender/email')].filter(Boolean);
    const lines=[company, ...address, country && country !== 'Deutschland' ? country : '', contact.join(' · ')].filter(Boolean);
    if(!lines.length) return '<div class="preview-sender-block preview-sender-placeholder"><b>Absenderdaten noch nicht hinterlegt</b><span>Einstellungen → Allgemein → Absenderdaten</span></div>';
    return `<div class="preview-sender-block"><b>${escapeHtml(lines[0])}</b>${lines.slice(1).map(line=>`<span>${escapeHtml(line)}</span>`).join('')}</div>`;
  }
  function isDomesticGermanCountry(country){
    const value=String(country||'').trim().toLowerCase();
    return !value || ['de','deu','deutschland','germany','bundesrepublik deutschland'].includes(value);
  }
  function cityLine(postalCode, city){
    return [postalCode, city].map(value=>String(value||'').trim()).filter(Boolean).join(' ');
  }
  // Absenderangabe im Geschaeftsbrief (DIN 5008): nur Firmenname und
  // Anschrift, eine Zeile ueber der Empfaengeranschrift. Kontaktdaten stehen
  // bereits an anderer Stelle des Belegs.
  function documentSenderLine(form){
    const source=documentSenderSource(form);
    const company=[senderValue(source,'sender/company_name'),senderValue(source,'sender/legal_form')].filter(Boolean).join(' ');
    const address=[
      senderValue(source,'sender/street'),
      cityLine(senderValue(source,'sender/postal_code'), senderValue(source,'sender/city'))
    ].filter(Boolean).join(', ');
    const country=senderValue(source,'sender/country');
    const parts=[company,address,country && !isDomesticGermanCountry(country) ? country : ''].filter(Boolean);
    if(!parts.length) return '';
    return `<div class="preview-sender-block-inline"><div class="preview-sender-line">${escapeHtml(parts.join(' \u00b7 '))}</div></div>`;
  }
  // Kundennummer und USt-IdNr. des Empfaengers fuer den Infoblock.
  function documentCustomerFacts(form){
    const option=form?.company_id?.selectedOptions?.[0] || null;
    return {
      customerNumber:String(option?.dataset?.customerNumber||'').trim(),
      supplierNumber:String(option?.dataset?.supplierNumber||'').trim(),
      vatId:form?.recipient_vat_id ? String(form.recipient_vat_id.value||'').trim() : String(option?.dataset?.vatId||'').trim()
    };
  }
  function documentLogoHtml(){
    const logo=state.cache.companyLogo || null;
    if(!logo?.content_base64) return '';
    const mime=escapeHtml(logo.mime_type || 'image/png');
    return `<div class="preview-logo"><img src="data:${mime};base64,${logo.content_base64}" alt="Firmenlogo"></div>`;
  }
  function documentContactForPreview(form){
    if(form?.show_user_contact && !form.show_user_contact.checked) return null;
    const selectedId=String(form?.document_contact_user_id?.value||'').trim();
    const selectedUser=selectedId ? (state.documentContactUsers||[]).find(u=>String(u.id)===selectedId) : null;
    const doc=form?.__documentData || {};
    const snapshot=doc.document_contact_snapshot && typeof doc.document_contact_snapshot==='object' ? doc.document_contact_snapshot : {};
    const snapHasValue=Object.values(snapshot).some(value=>String(value??'').trim());
    const user=state.user || {};
    // Die explizite Auswahl hat stets Vorrang vor dem Snapshot des bisherigen Benutzers.
    // Ein gespeicherter Snapshot bleibt als Fallback erhalten, falls der Benutzer inzwischen inaktiv ist.
    const source=doc.id&&!form?.__frameworkContract&&!form?.override_document_contact?.checked
      ? snapshot
      : selectedId
      ? (selectedUser ? selectedUser : (String(snapshot.user_id||'')===selectedId ? snapshot : {}))
      : (snapHasValue ? snapshot : {
          name:user.document_contact_name || user.display_name || user.username || '',
          email:user.document_contact_email || user.email || '',
          phone:user.document_contact_phone || user.phone || ''
        });
    const contact={
      name:String(source.name||source.username||'').trim(),
      email:String(source.email||'').trim(),
      phone:String(source.phone||'').trim()
    };
    return (contact.name||contact.email||contact.phone) ? contact : null;
  }
  function previewContactDetailsHtml(values){
    const rows=(values||[]).map(value=>String(value||'').trim()).filter(Boolean);
    if(!rows.length) return '';
    return `<small class="preview-contact-details">${rows.map(value=>`<span>${escapeHtml(value)}</span>`).join('')}</small>`;
  }
  function previewContactBlockHtml(form,contact,extraRows=[]){
    if(!contact) return '';
    const contactEmail=String(contact.email||'').trim();
    const contactPhone=String(contact.phone||'').trim();
    const phoneLabel=contactPhone ? `${documentWord(form,'Tel.','Phone')} ${contactPhone}` : '';
    const details=previewContactDetailsHtml([...(extraRows||[]),contactEmail,phoneLabel]);
    return `<div class="preview-contact-block"><span>${documentWord(form,'Ansprechpartner','Contact')}</span>${contact.name?`<b>${escapeHtml(contact.name)}</b>`:''}${details}</div>`;
  }
  // Ansprechpartner des Kunden, der im Belegeditor ausgewaehlt wurde.
  function customerContactHtml(form){
    const select=form?.company_contact_id;
    const contactId=String(select?.value||'').trim();
    const contacts=(state.documentCompany?.contacts||[]);
    let contact=contactId ? contacts.find(c=>String(c.id)===contactId) : null;
    if(!contact && !contactId){
      contact=contacts.find(c=>c.is_default===true||c.is_default===1) || contacts[0] || null;
    }
    if(!contact) return '';
    const extraRows=[];
    if(contact.function) extraRows.push(String(contact.function).trim());
    // Bei Kunden im Ausland wird die Umsatzsteuer-Identifikationsnummer
    // hier im Ansprechpartnerblock ausgegeben (Reverse-Charge-Praxis).
    if(!isDomesticGermanCountry(documentRecipientCountry(form))){
      const vatId=documentCustomerFacts(form).vatId;
      if(vatId) extraRows.push(`${documentWord(form,'USt-IdNr.','VAT ID')} ${vatId}`);
    }
    return previewContactBlockHtml(form,contact,extraRows);
  }

  function documentContactHtml(form){
    return previewContactBlockHtml(form,documentContactForPreview(form));
  }
  function formattedSenderValue(source,key,prefix=''){
    const value=senderValue(source,key);
    return value ? `${prefix}${value}` : '';
  }
  // Mehrteilige Platzhalter liefern bewusst eine Zeile pro Element, damit sie auf
  // dem Beleg nicht in einer Reihe mit Umbrruch laufen.
  function lineJoin(values){
    return values.map(value=>String(value||'').trim()).filter(Boolean).join('\n');
  }
  // Zahlung und Skonto werden als EINE Bedingung aus den tatsaechlichen
  // Belegdaten berechnet. Skonto basiert auf dem BRUTTO-Zahlbetrag.
  // Die Daten sind unabhaengig von den Textfeldern der Beleg-Presets.
  function automaticPaymentConditions(form,items){
    const issueDate=String(form?.created_at?.value||form?.order_date?.value||'').slice(0,10);
    const dueDate=String(form?.due_date?.value||'').slice(0,10);
    const cashDate=String(form?.cash_discount_date?.value||'').slice(0,10);
    const percent=toNum(form?.cash_discount_percent?.value,0);
    const dueDays=form?.payment_days?toNum(form.payment_days.value,0):(dueDate&&issueDate?daysBetweenIso(issueDate,dueDate):null);
    const cashDays=form?.cash_discount_days?toNum(form.cash_discount_days.value,0):(cashDate&&issueDate?daysBetweenIso(issueDate,cashDate):null);
    const english=documentLanguage(form)==='en';
    const locale=english?'en-GB':'de-DE';
    const netTerm=dueDays===null?'':`${dueDays.toLocaleString(locale)} ${english?'days net':'Tage netto'}`;
    if(percent>0 && cashDays!==null){
      const gross=previewTotals(items,form).gross;
      const remaining=Math.round(gross*(1-percent/100)*100)/100;
      const cashTerm=`${cashDays.toLocaleString(locale)} ${english?'days':'Tage'} ${percent.toLocaleString(locale,{maximumFractionDigits:3})} % ${english?'cash discount':'Skonto'}${form?.payment_days||form?.__frameworkContract?'':` (${fmtMoney(remaining)})`}`;
      return `${cashTerm}${netTerm?`, ${netTerm}`:''}.`;
    }
    return netTerm?`${netTerm}.`:'';
  }
  // Der hinterlegte Kundentext hat Vorrang vor automatisch erzeugten Fristsaetzen.
  // Alte Vorlagen mit {SKONTO_TEXT} behalten die bisherige Sonderbehandlung.
  function paymentConditionsForPreview(type,form,items,overrideForm=form){
    const current=String(overrideForm?.payment_text?.value||'').trim();
    if(current && !/\{SKONTO_TEXT\}/i.test(current)){
      const resolved=replaceDocumentPlaceholders(current,type,form,items);
      let text=resolved.replace(/^Zahlungsbedingungen\s*:\s*/i,'').trim();
      if(!['Lieferschein','Gutschrift'].includes(type)){
        const explicit=String(overrideForm?.skonto_text?.value||'').trim();
        const percent=toNum(form?.cash_discount_percent?.value,0);
        let extra=explicit?replaceDocumentPlaceholders(explicit,type,form,items):'';
        if(!extra&&percent>0&&!/skonto|cash discount/i.test(text))extra=automaticPaymentConditions(form,items).split(/,\s*(?=\d+\s+(?:Tage netto|days net))/)[0].replace(/[,.]$/,'')+'.';
        if(extra&&!text.includes(extra)&&!(/skonto|cash discount/i.test(text)&&!explicit))text=[text,extra].filter(Boolean).join(' ');
      }
      return text;
    }
    const generated=automaticPaymentConditions(form,items);
    if(generated)return generated;
    // Daten alter Belege ohne hinterlegtes Zahlungsziel nicht verlieren.
    return cleanPaymentConditionText(replaceDocumentPlaceholders(current.replace(/\{SKONTO_TEXT\}/gi,''),type,form,items));
  }
  function documentPlaceholderValues(type,form,items){
    const source=documentSenderSource(form);
    const companyName=[senderValue(source,'sender/company_name'), senderValue(source,'sender/legal_form')].filter(Boolean).join(' ');
    const senderCity=[senderValue(source,'sender/postal_code'), senderValue(source,'sender/city')].filter(Boolean).join(' ');
    const totals=previewTotals(items,form);
    const issueDate=String(form?.created_at?.value||today()).slice(0,10);
    const dueDate=String(form?.due_date?.value||'').slice(0,10);
    const skontoDate=String(form?.cash_discount_date?.value||'').slice(0,10);
    const skontoPercent=toNum(form?.cash_discount_percent?.value,0);
    const paymentConditions=automaticPaymentConditions(form,items);
    const bankData=lineJoin([
      formattedSenderValue(source,'sender/bank_name'),
      formattedSenderValue(source,'sender/iban','IBAN '),
      formattedSenderValue(source,'sender/bic','BIC ')
    ]);
    const bankData2=lineJoin([
      formattedSenderValue(source,'sender/bank_purpose_2'),
      formattedSenderValue(source,'sender/bank_name_2'),
      formattedSenderValue(source,'sender/iban_2','IBAN '),
      formattedSenderValue(source,'sender/bic_2','BIC ')
    ]);
    const legalData=lineJoin([
      formattedSenderValue(source,'sender/vat_id','USt-IdNr. '),
      formattedSenderValue(source,'sender/commercial_register'),
      formattedSenderValue(source,'sender/managing_director','GF: ')
    ]);
    const contactData=lineJoin([
      senderValue(source,'sender/email'),
      formattedSenderValue(source,'sender/phone','Tel. ')
    ]);
    const documentContact=documentContactForPreview(form);
    const documentContactData=documentContact ? lineJoin([documentContact.name, documentContact.email, documentContact.phone?`Tel. ${documentContact.phone}`:'']) : '';
    const values={
      BELEGNUMMER:String(form?.number?.value||'').trim() || String(state.documentNextNumber||'').trim() || documentWord(form,'Automatisch','Automatic'),
      BELEGART:documentTitleForForm(type,form),
      DATUM:fmtDateCell(issueDate),
      KUNDE:selectedOptionText(form?.company_id,''),
      KUNDENREFERENZ:String(form?.customer_reference?.value||'').trim(),
      BESTELLNUMMER:String(form?.customer_reference?.value||'').trim(),
      AUFTRAGSNUMMER:documentOrderReference(form),
      KONTRAKTNUMMER:String(form?.__documentData?.contract_reference||'').trim(),
      ANSPRECHPARTNER:documentContact?.name || '',
      ANSPRECHPARTNER_EMAIL:documentContact?.email || '',
      ANSPRECHPARTNER_TELEFON:documentContact?.phone || '',
      ANSPRECHPARTNER_KONTAKT:documentContactData,
      FAELLIG:dueDate ? fmtDateCell(dueDate) : '',
      BETRAG:fmtMoney(totals.gross),
      OFFEN:fmtMoney(totals.gross),
      SKONTO_PROZENT:skontoPercent ? `${skontoPercent.toLocaleString('de-DE')} %` : '',
      SKONTO_BETRAG:skontoPercent>0 ? fmtMoney(Math.round(totals.gross*(1-skontoPercent/100)*100)/100) : '',
      SKONTO_DATUM:skontoDate ? fmtDateCell(skontoDate) : '',
      SKONTO_TEXT:paymentConditions,
      ZAHLUNGSBEDINGUNGEN:paymentConditions,
      ZAHLUNGSZIEL:form?.payment_days?String(toNum(form.payment_days.value,0)):(dueDate ? String(Math.max(0,daysBetweenIso(issueDate,dueDate))) : ''),
      ABSENDER_FIRMA:companyName,
      ABSENDER_STRASSE:senderValue(source,'sender/street'),
      ABSENDER_PLZ:senderValue(source,'sender/postal_code'),
      ABSENDER_ORT:senderValue(source,'sender/city'),
      ABSENDER_LAND:senderValue(source,'sender/country'),
      ABSENDER_TELEFON:senderValue(source,'sender/phone'),
      ABSENDER_EMAIL:senderValue(source,'sender/email'),
      ABSENDER_ORTSZEILE:senderCity,
      BANK:senderValue(source,'sender/bank_name'),
      BANKDATEN:bankData,
      BANKDATEN2:bankData2,
      KONTAKTANGABEN:contactData,
      IBAN:formattedSenderValue(source,'sender/iban','IBAN '),
      BIC:formattedSenderValue(source,'sender/bic','BIC '),
      UST_ID:formattedSenderValue(source,'sender/vat_id','USt-IdNr. '),
      STEUERNUMMER:formattedSenderValue(source,'sender/tax_number','St.-Nr. '),
      HANDELSREGISTER:senderValue(source,'sender/commercial_register'),
      GESCHAEFTSFUEHRUNG:formattedSenderValue(source,'sender/managing_director','GF: '),
      FIRMENANGABEN:legalData
    };
    return values;
  }
  function replaceDocumentPlaceholders(text,type,form,items){
    const sourceText=String(text||'');
    if(!sourceText.includes('{')) return sourceText;
    const values=documentPlaceholderValues(type,form,items);
    return sourceText.replace(/\{([A-Z0-9_ÄÖÜ]+)\}/g,(match,key)=>Object.prototype.hasOwnProperty.call(values,key)?values[key]:match)
      .split('\n')
      .map(line=>line.replace(/(?:\s*[·•|,;\-]\s*){2,}/g,' · ').replace(/^[\s·•|,;\-]+|[\s·•|,;\-]+$/g,''))
      .filter(line=>line.trim())
      .join('\n')
      .trim();
  }
  // Reihenfolge der Fussbereich-Spalten. "payment2" traegt eine optionale
  // zweite Bankverbindung und entfaellt, wenn sie nicht belegt ist.
  const FOOTER_COLUMN_KEYS = [
    {key:'contact', title:'Kontakt'},
    {key:'payment', title:'Zahlungsinfos'},
    {key:'payment2', title:'Zahlungsinfos 2'},
    {key:'legal', title:'Handelsregister'}
  ];
  function defaultFooterColumns(){
    return {
      contact: '{KONTAKTANGABEN}',
      payment: '{BANKDATEN}',
      payment2: '{BANKDATEN2}',
      legal: '{FIRMENANGABEN}'
    };
  }
  function emptyFooterColumns(){
    return {contact:'',payment:'',payment2:'',legal:''};
  }
  function footerColumnsTemplate(columns=defaultFooterColumns()){
    const safe={...defaultFooterColumns(),...(columns||{})};
    // Leere Spalten werden nicht geschrieben, damit der Fuss beim Lesen
    // wieder sauber als "Spalte vorhanden, aber ohne Inhalt" erkennbar bleibt.
    const blocks=FOOTER_COLUMN_KEYS
      .filter(({key})=>String(safe[key]||'').trim())
      .map(({key})=>`[[COLUMN:${key==='payment2'?'Zahlungsinfos2':key}]]\n${String(safe[key]||'').trim()}`);
    return `[[FOOTER_COLUMNS]]\n${blocks.join('\n')}\n[[/FOOTER_COLUMNS]]`;
  }
  function parseFooterColumns(text){
    const raw=String(text||'');
    if(raw.trim().replace(/\r\n/g,'\n')==='{KONTAKTANGABEN}\n{BANKDATEN}\n{FIRMENANGABEN}'){
      return {...defaultFooterColumns(),payment2:''};
    }
    if(!raw.includes('[[FOOTER_COLUMNS]]')) return null;
    const result=emptyFooterColumns();
    const map={
      contact:'contact',kontakt:'contact',
      payment:'payment',zahlungsinfos:'payment',zahlungsinfo:'payment',zahlung:'payment',bank:'payment',
      payment2:'payment2',zahlungsinfos2:'payment2',zahlungsinfo2:'payment2',zahlung2:'payment2',bank2:'payment2',
      legal:'legal',handelsregister:'legal',firmendaten:'legal',firmenangaben:'legal',register:'legal'
    };
    let current=null;
    raw.split(/\r?\n/).forEach(line=>{
      const trimmed=line.trim();
      if(!trimmed || /^\[\[\/?FOOTER_COLUMNS\]\]$/i.test(trimmed)) return;
      const match=trimmed.match(/^\[\[COLUMN:([^\]]+)\]\]$/i);
      if(match){ current=map[match[1].trim().toLowerCase()] || null; return; }
      if(current) result[current]+=(result[current]?'\n':'')+line;
    });
    return result;
  }
  function documentFooterPreviewHtml(type, form, items){
    const raw=String(form?.footer_text?.value||'').trim();
    const columns=parseFooterColumns(raw);
    if(columns){
      // Nur belegte Spalten ausgeben; die Anzahl bestimmt das Raster.
      const entries=FOOTER_COLUMN_KEYS
        .map(({key,title})=>[documentLanguage(form)==='en'?({contact:'Contact',payment:'Payment details',payment2:'Payment details',legal:'Company information'}[key]||title):title,replaceDocumentPlaceholders(String(columns[key]||'').trim(),type,form,items)])
        .filter(([,value])=>value);
      if(entries.length){
        const columnClass=`preview-footer-columns cols-${entries.length}`;
        return `<div class="${columnClass}">${entries.map(([title,value])=>`<section><h4>${escapeHtml(title)}</h4><p>${escapeHtml(value)}</p></section>`).join('')}</div>`;
      }
      // Empty optional columns do not mean that the company information was
      // never configured. Do not display a misleading diagnostic in the PDF.
      return '';
    }
    const footer=replaceDocumentPlaceholders(raw,type,form,items).trim();
    if(!footer) return `<p class="preview-text preview-footer preview-placeholder">${documentWord(form,'Fu\u00dftext','Footer text')}</p>`;
    return `<p class="preview-text preview-footer">${escapeHtml(footer)}</p>`;
  }

  // Jede manuelle Eingabe ersetzt die gesamte Adresse (Firma, Strasse, Ort).
  // Die erste Zeile ist der Firmenname und wird fett dargestellt.
  function manualDocumentAddressHtml(value){
    const lines=String(value||'').split(/\r?\n/).map(line=>line.trim()).filter(Boolean);
    return lines.map((line,index)=>index===0?`<b>${escapeHtml(line)}</b>`:`<span>${escapeHtml(line)}</span>`).join('');
  }
  function documentAddressDetails(form,kind){
    const select=kind==='recipient' ? form?.recipient_address_id : form?.[`${kind}_address_id`];
    const option=select?.selectedOptions?.[0] || null;
    const id=String(select?.value||'');
    const master=(state.documentCompany?.addresses||[]).find(address=>String(address.id)===id)||{};
    const stored=form?.__documentData||{};
    const snapshot=kind==='recipient' ? (stored.recipient_snapshot||{}) :
      kind==='delivery' ? (stored.delivery_address_snapshot||{}) : {};
    const pick=(...values)=>values.map(value=>String(value??'').trim()).find(Boolean)||'';
    return {
      companyName:pick(master.company_name,option?.dataset?.companyName,snapshot.company_name,snapshot.name),
      street:pick(master.street,option?.dataset?.street,snapshot.street),
      postalCode:pick(master.postal_code,option?.dataset?.postalCode,snapshot.postal_code),
      city:pick(master.city,option?.dataset?.city,snapshot.city),
      country:pick(master.country,option?.dataset?.country,snapshot.country),
      id
    };
  }
  function recipientAddressHtml(form){
    const mainKind=form?.recipient_address_id?.dataset?.addressRole||(form?.__frameworkContract?'delivery':'billing');
    if(form?.[`show_${mainKind}_address`]?.checked===false)return '';
    const manual=String(form?.[`${mainKind}_address_text`]?.value||'').trim();
    if(manual) return `<div class="preview-address">${manualDocumentAddressHtml(manual)}</div>`;
    const company=selectedOptionText(form?.company_id,'Empfänger noch nicht ausgewählt');
    const isPlaceholder=!String(form?.company_id?.value||'').trim();
    const address=documentAddressDetails(form,'recipient');
    const rows=[`<b>${escapeHtml(plainAddressText(address.companyName||company))}</b>`];
    if(address.street) rows.push(`<span>${escapeHtml(plainAddressText(address.street))}</span>`);
    const extra=String(form?.[`${mainKind}_address_extra`]?.value||'').trim();
    if(extra) rows.push(`<span>${escapeHtml(extra)}</span>`);
    const location=cityLine(address.postalCode,address.city);
    if(location) rows.push(`<span>${escapeHtml(plainAddressText(location))}</span>`);
    if(address.country && !isDomesticGermanCountry(address.country)) rows.push(`<span>${escapeHtml(address.country)}</span>`);
    return `<div class="preview-address${isPlaceholder?' preview-placeholder':''}">${rows.join('')}</div>`;
  }
  function buyerAddressHtml(form){
    return extraAddressHtml(form,'buyer',documentWord(form,'Auftraggeberadresse','Buyer address'));
  }
  function extraAddressHtml(form,kind,label){
    if(kind===(form?.recipient_address_id?.dataset?.addressRole||(form?.__frameworkContract?'delivery':'billing')))return '';
    if(!form?.[`show_${kind}_address`]?.checked) return '';
    const option=form?.[`${kind}_address_id`]?.selectedOptions?.[0] || null;
    const manual=String(form?.[`${kind}_address_text`]?.value||'').trim();
    let content='';
    if(manual){
      content=manualDocumentAddressHtml(manual);
    } else if(option?.value){
      const address=documentAddressDetails(form,kind);
      const companyName=address.companyName || selectedOptionText(form?.company_id,'');
      const location=cityLine(address.postalCode,address.city);
      content=`<b>${escapeHtml(plainAddressText(companyName))}</b>`;
      if(address.street) content+=`<span>${escapeHtml(plainAddressText(address.street))}</span>`;
      const extra=String(form?.[`${kind}_address_extra`]?.value||'').trim();
      if(extra) content+=`<span>${escapeHtml(extra)}</span>`;
      if(location) content+=`<span>${escapeHtml(plainAddressText(location))}</span>`;
      if(address.country && !isDomesticGermanCountry(address.country)) content+=`<span>${escapeHtml(address.country)}</span>`;
    }
    if(!content) return '';
    return `<div class="preview-delivery-address"><span>${escapeHtml(label)}</span>${content}</div>`;
  }
  function deliveryAddressHtml(type,form){
    // Nicht eingeblendete Nebenadressen erzeugen weder Text noch Leerraum.
    return extraAddressHtml(form,'delivery',documentWord(form,'Lieferadresse','Delivery address'));
  }
  // Land des Empfaengers. Fuer Kunden im Ausland gehoert die USt-IdNr. in
  // den Ansprechpartnerblock, nicht in die Kopfdaten.
  function documentRecipientCountry(form){
    const option=form?.recipient_address_id?.selectedOptions?.[0] || null;
    return String(option?.dataset?.country||'').trim();
  }
  // Nummer des mit dem Beleg verknuepften Auftrags (Lieferschein aus Auftrag).
  // Der Wert ist abhaengig vom Auftrag und daher nicht editierbar. Reihenfolge:
  // sichtbares Formularfeld, dann die Belegdaten aus dem Backend.
  function documentOrderReference(form){
    const doc=form?.__documentData || {};
    const selectedId=String(form?.order_id?.value||doc.order_id||'');
    if(!selectedId)return '';
    const cachedOrder=(state.cache.orders||[]).find(row=>String(row.id)===selectedId);
    const changed=selectedId!==String(doc.order_id||'');
    const candidates=changed?[cachedOrder?.number]:[form?.order_reference_view?.value, doc.order_reference, cachedOrder?.number];
    for(const candidate of candidates){
      const value=String(candidate||'').trim();
      if(value && value!=='\u2014') return value;
    }
    return '';
  }
  // Rechter Infoblock eines Geschaeftsbriefs: Belegart, Belegnummer, Datum,
  // Faelligkeit, Kundennummer, Referenz/Bestellnummer des Kunden, die Nummer
  // des verknuepften Auftrags sowie die Ansprechpartner beider Seiten. Eine
  // abweichende Lieferadresse steht darunter, damit sie im Fensterumschlag
  // nicht die Empfängeranschrift verdraengt.
  function documentInfoBlockHtml(type, form, items){
    const number=String(form?.number?.value||'').trim() || String(state.documentNextNumber||'').trim() || documentWord(form,'Automatisch','Automatic');
    const dateValue=String(form?.created_at?.value||today()).slice(0,10);
    const dueValue=String(form?.due_date?.value||'').slice(0,10);
    const customerReference=String(form?.customer_reference?.value||'').trim();
    const orderReference=documentOrderReference(form);
    const contractReference=String(form?.__documentData?.contract_reference||'').trim();
    const facts=documentCustomerFacts(form);
    const ownVat=String(senderValue(documentSenderSource(form),'sender/vat_id')||'').trim();
    // Die Kundennummer ist eine Option des Belegs und kann abgewahlt werden.
    const showCustomerNumber=!(form?.show_customer_number && !form.show_customer_number.checked);
    // Bei Auslandskunden steht die USt-IdNr. im Ansprechpartnerblock.
    const foreignRecipient=!isDomesticGermanCountry(documentRecipientCountry(form));
    const rows=[
      [documentWord(form,'Datum','Date'),fmtDateCell(dateValue)],
      ownVat ? [documentWord(form,'Unsere USt-IdNr.','Our VAT ID'),ownVat] : '',
      facts.vatId ? [documentWord(form,'Ihre USt-IdNr.','Your VAT ID'),facts.vatId] : '',
      customerReference ? [documentWord(form,'Ihre Referenz','Your reference'),customerReference] : '',
      orderReference ? [documentWord(form,'Auftragsnummer','Order number'),orderReference] : '',
      contractReference ? [documentWord(form,'Rahmenvertrag','Framework contract'),contractReference] : '',
      !['Rechnung','Mahnung'].includes(type)||form?.__frameworkContract?'':(dueValue?[documentWord(form,'Fällig am','Due date'),fmtDateCell(dueValue)]:''),
      type==='Auftragsbestätigung' && form?.rv_delivery_date?.value ? [documentWord(form,'Liefertermin','Delivery date'),fmtDateCell(form.rv_delivery_date.value)] : '',
      showCustomerNumber && (facts.customerNumber || facts.supplierNumber) ? [facts.customerNumber?documentWord(form,'Kundennummer','Customer number'):documentWord(form,'Lieferantennummer','Supplier number'),facts.customerNumber || facts.supplierNumber] : '',
    ].filter(Boolean);
    const ownContact=documentContactHtml(form);
    const theirContact=customerContactHtml(form);
      return `<div class="preview-info-block">
      <dl class="preview-info-facts">${rows.map(([label,value])=>`<div><dt>${escapeHtml(label)}</dt><dd>${escapeHtml(value)}</dd></div>`).join('')}</dl>
      ${theirContact?`<section class="preview-info-contacts"><h4>${documentWord(form,'Ihr Ansprechpartner','Your contact')}</h4>${theirContact}</section>`:''}
      ${ownContact?`<section class="preview-info-contacts"><h4>${documentWord(form,'Unser Ansprechpartner','Our contact')}</h4>${ownContact}</section>`:''}
    </div>`;
  }
  // Show per-position tax only when the actual priced positions have different rates.
  function previewTaxGrouping(items, taxExempt=false){
    const values=(items||[]).filter(i=>i.description||i.product_id||toNum(i.quantity,0)).map(i=>taxExempt?0:toNum(i.tax_rate,0));
    const unique=[...new Set(values.map(rate=>Math.round(rate*10000)/10000))];
    const mixed=unique.length>1;
    const uniform=unique.length===1?`${unique[0].toLocaleString('de-DE')} %`:'';
    return {mixed,uniform,label:mixed||!uniform?'Steuer':`Steuer (${uniform})`};
  }
  function cleanPaymentConditionText(text){
    let value=String(text||'').trim();
    if(!value)return '';
    value=value.replace(/\{SKONTO_TEXT\}/gi,'');
    value=value.replace(/\s{2,}/g,' ');
    value=value.replace(/\s+([,.;:])/g,'$1');
    value=value.replace(/([,.;:])\s*([,.;:])/g,'$1 ');
    return value.trim().replace(/[,.]\s*$/,'').trim();
  }
  function invoiceSourceReferences(form){
    const doc=form?.__documentData||{};
    const selector=form?.manual_source_document_id;
    if(selector && (form.__invoiceSourceChanged || !doc.id)){
      const option=selector.selectedOptions?.[0];
      return option?.value ? [{number:option.dataset.number||option.textContent||'',issue_date:option.dataset.issueDate||''}] : [];
    }
    const existing=(doc.source_documents||[]).filter(x=>x.doc_type==='Lieferschein');
    if(existing.length)return existing;
    return doc.source_document?.doc_type==='Lieferschein'?[doc.source_document]:[];
  }
  function invoiceSourceReferenceHtml(type,form){
    if(type==='Gutschrift'||type==='Mahnung'){
      const source=form?.__documentData?.source_document;
      if(!source?.number)return '';
      const date=source.issue_date?documentWord(form,' vom ',' dated ')+fmtDateCell(source.issue_date):'';
      const label=type==='Gutschrift'?documentWord(form,'Korrektur zu Rechnung','Credit for invoice'):documentWord(form,'Bezug zur Rechnung','Invoice reference');
      return `<p class="preview-source-reference">${escapeHtml(label)} ${escapeHtml(source.number+date)}</p>`;
    }
    if(type!=='Rechnung')return '';
    const rows=invoiceSourceReferences(form).filter(x=>x.number);
    if(!rows.length)return '';
    const refs=rows.map(x=>`${escapeHtml(x.number)}${x.issue_date?` ${documentWord(form,'vom','dated')} ${escapeHtml(fmtDateCell(x.issue_date))}`:''}`);
    return `<p class="preview-source-reference">${documentLanguage(form)==='en'?(refs.length===1?'From delivery note':'From delivery notes'):(refs.length===1?'Aus Lieferschein':'Aus Lieferscheinen')} ${refs.join(' · ')}</p>`;
  }
  function reminderTotalsHtml(form){
    const reminder=form?.__documentData||{};
    const fee=toNum(reminder.reminder_fee,0);
    const total=toNum(reminder.gross_total,0);
    const base=reminder.reminder_base_amount==null?total-fee:toNum(reminder.reminder_base_amount,0);
    return `<div class="preview-totals">
      <div><span>${documentWord(form,'Offener Rechnungsbetrag','Outstanding invoice amount')}</span><b>${fmtMoney(base)}</b></div>
      ${fee?`<div><span>${documentWord(form,'Mahngebühr','Reminder fee')}</span><b>${fmtMoney(fee)}</b></div>`:''}
      <div><span>${documentWord(form,'Zu zahlen','Amount due')}</span><b>${fmtMoney(total)}</b></div>
    </div>`;
  }

  function documentPreviewHtml(type, form, items){
    const nonFinancial=type==='Lieferschein';
    const confirmation=type==='Auftragsbestätigung';
    const reminder=type==='Mahnung';
    const credit=isCreditDocument(type);
    const dueValue=['Rechnung','Mahnung'].includes(type)?String(form?.due_date?.value||'').slice(0,10):'';
    const rawIntro=String(form?.intro_text?.value||'').trim();
    const introText=type==='Lieferschein'&&!documentOrderReference(form)
      && ['Aus Auftrag {AUFTRAGSNUMMER}','From order {AUFTRAGSNUMMER}'].includes(rawIntro)
      ? '' : replaceDocumentPlaceholders(rawIntro,type,form,items);
    const intro=introText?`<p class="preview-text">${escapeHtml(introText)}</p>`:'';
    const payment=paymentConditionsForPreview(type,form,items);
    const deliveryTerms=replaceDocumentPlaceholders(String(form?.delivery_terms?.value||'').trim(),type,form,items);
    const additionalInfo=replaceDocumentPlaceholders(String(form?.additional_info?.value||'').trim(),type,form,items);
    const showInvoiceConditions=!credit&&type!=='Lieferschein'&&(!reminder||form?.override_conditions?.checked);
    const showDeliveryConditions=!isCreditDocument(type)&&type!=='Mahnung';
    const logoHtml=documentLogoHtml();
    const taxGrouping=previewTaxGrouping(items,state.documentTaxExempt);
    if(confirmation)taxGrouping.mixed=true;
    const rows=(items||[]).filter(i=>i.description||i.product_id||toNum(i.quantity,0)).map((item,idx)=>{
      const qty=toNum(item.quantity,0);
      const price=toNum(item.unit_price,0);
      const line=Number(decimalProductCents(qty,price))/100;
      return `<tr><td>${idx+1}</td><td>${escapeHtml(item.article_number||'')}</td><td>${escapeHtml(item.description||documentWord(form,'Position','Item'))}</td><td class="right preview-quantity">${escapeHtml(qty.toLocaleString(documentLanguage(form)==='en'?'en-GB':'de-DE'))}</td><td>${escapeHtml(localizedUnitLabel(item.unit,form))}</td>${nonFinancial?'':`<td class="right preview-unit-price">${fmtMoney(price)}</td>${taxGrouping.mixed?`<td class="right preview-tax">${escapeHtml(previewItemTaxPercent(item,state.documentTaxExempt))}</td>`:''}<td class="right preview-line-total">${fmtMoney(line)}</td>`}</tr>`;
    }).join('') || `<tr><td colspan="${nonFinancial?5:(taxGrouping.mixed?8:7)}" class="empty">${documentWord(form,'Noch keine Positionen','No items yet')}</td></tr>`;
    const totals=previewTotals(items,form);
    const customerDiscountPercent=toNum(form?.discount_percent?.value,0);
    const customerDiscountLine=customerDiscountPercent>0
      ?`<div><span>${documentWord(form,'Rabatt','Discount')} ${Number(customerDiscountPercent).toLocaleString(documentLanguage(form)==='en'?'en-GB':'de-DE')} %</span><b>−${fmtMoney(totals.netBeforeDiscount-totals.net)}</b></div>`:'';
    // Geschaeftsbrief: Belegart oben links, Logo oben rechts auf gleicher
    // Hoehe. Der Platz ueber dem Logo ist reserviert, damit ein grosses Logo
    // nichts ueberdeckt. Darunter der Fensterbereich: links der Absender als
    // eine Zeile mit Trennlinie und direkt darunter die Empfaengeranschrift,
    // rechts der Infoblock. Beide Spalten beginnen oben gleichauf, damit die
    // Belegnummer auf der Hoehe der Absenderadresse steht. Bei abweichender
    // Lieferadresse steht die Rechnungsadresse oben (dort kommt der Beleg an),
    // die Lieferadresse direkt darunter.
    const previewHtml = `<div class="document-pdf-preview-paper">
      <div class="preview-page-head">
        <h2 class="preview-doc-title">${escapeHtml(documentTitleForForm(type,form))} <span class="preview-doc-number">${escapeHtml(String(form?.number?.value||'').trim() || String(state.documentNextNumber||'').trim() || documentWord(form,'Automatisch','Automatic'))}</span></h2>
        ${logoHtml}
      </div>
      <div class="preview-window-zone">
        <div class="preview-window-left">${documentSenderLine(form)}${recipientAddressHtml(form)}${extraAddressHtml(form,'billing',documentWord(form,'Rechnungsadresse','Billing address'))}${deliveryAddressHtml(type,form)}${buyerAddressHtml(form)}</div>
        ${documentInfoBlockHtml(type,form,items)}
      </div>
      ${intro}
      ${invoiceSourceReferenceHtml(type,form)}
      ${reminder?'':`<table class="preview-items"><thead><tr><th>${documentWord(form,'Pos.','Item')}</th><th>${documentWord(form,'Art.','Item no.')}</th><th>${documentWord(form,'Beschreibung','Description')}</th><th class="right preview-quantity">${documentWord(form,'Menge','Qty')}</th><th>${documentWord(form,'Einheit','Unit')}</th>${nonFinancial?'':`<th class="right preview-unit-price">${documentWord(form,'Einzelpreis','Unit price')}</th>${taxGrouping.mixed?`<th class="right preview-tax">${documentWord(form,'Steuer %','VAT %')}</th>`:''}<th class="right preview-line-total">${documentWord(form,'Gesamt','Total')}</th>`}</tr></thead><tbody>${rows}</tbody></table>`}
      ${reminder?reminderTotalsHtml(form):confirmation?`<div class="preview-totals"><div><span>${documentWord(form,'Auftragswert netto','Net order value')}</span><b>${fmtMoney(totals.net)}</b></div>${totals.taxGroups.map(({rate,amount})=>`<div><span>${documentWord(form,'Mehrwertsteuer','VAT')} ${escapeHtml(String(rate).replace('.',','))} %</span><b>${fmtMoney(amount)}</b></div>`).join('')}<div><span>${documentWord(form,'Auftragswert brutto','Gross order value')}</span><b>${fmtMoney(totals.gross)}</b></div></div>`:nonFinancial?'':(state.documentTaxExempt?`<div class="preview-totals">${customerDiscountLine}<div><span>${documentWord(form,'Netto','Net')}</span><b>${fmtMoney(totals.net)}</b></div><div><span>${documentWord(form,'Gesamt','Total')}</span><b>${fmtMoney(totals.gross)}</b></div>${dueValue?`<small>${documentWord(form,'Fällig am','Due date')} ${escapeHtml(fmtDateCell(dueValue))}</small>`:''}</div>${documentTaxExemptNoteHtml(form)}`:`<div class="preview-totals">${customerDiscountLine}<div><span>${documentWord(form,'Netto','Net')}</span><b>${fmtMoney(totals.net)}</b></div><div><span>${documentLanguage(form)==='en'?'VAT':escapeHtml(taxGrouping.label)}</span><b>${fmtMoney(totals.tax)}</b></div><div><span>${documentWord(form,'Gesamt','Total')}</span><b>${fmtMoney(totals.gross)}</b></div>${dueValue?`<small>${documentWord(form,'Fällig am','Due date')} ${escapeHtml(fmtDateCell(dueValue))}</small>`:''}</div>`)}
      ${showInvoiceConditions&&payment?`<p class="preview-text preview-condition"><b>${documentWord(form,'Zahlungsbedingungen:','Payment terms:')}</b> ${escapeHtml(payment)}</p>`:''}
      ${showDeliveryConditions&&deliveryTerms?`<p class="preview-text preview-condition"><b>${documentWord(form,'Lieferbedingungen:','Delivery terms:')}</b> ${escapeHtml(deliveryTerms)}</p>`:''}
      ${additionalInfo?`<p class="preview-text preview-condition"><b>${documentWord(form,'Zusätzliche Informationen:','Additional information:')}</b> ${escapeHtml(additionalInfo)}</p>`:''}
      ${documentFooterPreviewHtml(type,form,items)}
    </div>`;
    return window.MyOfficeBelegDesign?.apply(previewHtml,form.__designOverride||form.__documentData?.document_design)||previewHtml;
  }
  function wireDocumentHeaderResize(){
    const form=$('documentForm'),grid=form?.querySelector('.document-editor-header-grid');
    if(!form||!grid||grid.children.length!==2)return;
    // Der Belegkopf ist bei allen Belegtypen gleich aufgebaut. Ein fester
    // Schluessel teilt seine Breite deshalb ueber alle Belegtypen hinweg.
    const preferenceType='Rechnung';
    const apply=widths=>{
      if(!Array.isArray(widths)||widths.length!==2)return;
      const values=widths.map(Number),sum=values[0]+values[1];
      if(!sum||values.some(n=>!Number.isFinite(n)||n<=0))return;
      form.style.setProperty('--editor-header-columns',values.map(n=>`minmax(0,${(n/sum*100).toFixed(3)}fr)`).join(' '));
      form.dataset.headerWidths='yes';
    };
    if(!form.__headerWidthsLoaded){
      form.__headerWidthsLoaded=true;
      api('/api/v1/account/editor-columns?doc_type='+encodeURIComponent(preferenceType)+'&variant=header').then(data=>{
        if(form.isConnected)apply(data.widths);
      }).catch(error=>toast('Blockbreiten konnten nicht geladen werden: '+error.message,true));
    }
    const first=grid.children[0];
    if(first.querySelector('.editor-header-resizer'))return;
    const handle=document.createElement('span');
    handle.className='editor-header-resizer';
    handle.setAttribute('aria-hidden','true');
    first.append(handle);
    handle.addEventListener('pointerdown',event=>{
      if(event.button!==0)return;
      const widths=getComputedStyle(grid).gridTemplateColumns.split(/\s+/).map(parseFloat);
      if(widths.length!==2||widths.some(n=>!Number.isFinite(n)))return;
      const total=widths[0]+widths[1],minimum=Math.min(260,total*.3);
      if(total<=minimum*2)return;
      event.preventDefault();event.stopPropagation();
      const start=event.clientX,initial=widths[0];
      handle.setPointerCapture(event.pointerId);
      const move=e=>{
        const left=Math.max(minimum,Math.min(total-minimum,initial+e.clientX-start));
        widths[0]=left;widths[1]=total-left;apply(widths);
      };
      const cleanup=()=>{
        handle.removeEventListener('pointermove',move);
        handle.removeEventListener('pointerup',finish);
        handle.removeEventListener('pointercancel',cancel);
      };
      const finish=()=>{
        cleanup();
        api('/api/v1/account/editor-columns',{method:'PUT',body:JSON.stringify({doc_type:preferenceType,variant:'header',widths})}).catch(error=>toast('Blockbreiten konnten nicht gespeichert werden: '+error.message,true));
      };
      const cancel=()=>{cleanup();apply([initial,total-initial]);};
      handle.addEventListener('pointermove',move);
      handle.addEventListener('pointerup',finish);
      handle.addEventListener('pointercancel',cancel);
    });
  }

  function wireEditorColumnResize(){
    const form=$('documentForm'),head=form?.querySelector('.item-row-head');
    if(!form||!head)return;
    const cells=[...head.children].filter(cell=>!cell.classList.contains('editor-column-resizer'));
    const variant=([head.classList.contains('credit')?'credit':'regular',head.classList.contains('nonfinancial')?'nonfinancial':'financial',head.classList.contains('no-tax')?'notax':'tax',cells.length]).join('-');
    const type=form.dataset.docType;
    const apply=widths=>{
      if(widths?.length!==cells.length)return;
      const values=widths.map(Number),sum=values.reduce((a,b)=>a+b,0);
      if(!sum||values.some(n=>!Number.isFinite(n)||n<=0))return;
      form.style.setProperty('--editor-item-columns',values.map(n=>`minmax(0,${(n/sum*100).toFixed(3)}fr)`).join(' '));
      form.dataset.columnWidths='yes';
    };
    if(form.__columnVariant!==variant){
      form.__columnVariant=variant;
      form.style.removeProperty('--editor-item-columns');delete form.dataset.columnWidths;
      const defaultWidths=getComputedStyle(head).gridTemplateColumns.split(/\s+/).map(parseFloat);
      if(defaultWidths.length===cells.length)apply(defaultWidths);
      api('/api/v1/account/editor-columns?doc_type='+encodeURIComponent(type)+'&variant='+variant).then(data=>{if(form.isConnected&&form.__columnVariant===variant)apply(data.widths);}).catch(error=>toast('Spaltenbreiten konnten nicht geladen werden: '+error.message,true));
    }
    cells.slice(0,-1).forEach((cell,index)=>{
      let handle=cell.querySelector('.editor-column-resizer');
      if(!handle){
        cell.style.position='relative';handle=document.createElement('span');handle.className='editor-column-resizer';handle.setAttribute('aria-hidden','true');cell.append(handle);
        handle.addEventListener('pointerdown',event=>{
          if(event.button!==0||innerWidth<981)return;
          event.preventDefault();event.stopPropagation();
          const widths=getComputedStyle(head).gridTemplateColumns.split(/\s+/).map(parseFloat);
          if(widths.length!==cells.length||widths.some(n=>!Number.isFinite(n)))return;
          const start=event.clientX,total=widths[index]+widths[index+1],initial=widths[index];
          handle.setPointerCapture(event.pointerId);
          const move=e=>{const left=Math.max(48,Math.min(total-48,initial+e.clientX-start));widths[index]=left;widths[index+1]=total-left;apply(widths);};
          const finish=()=>{handle.removeEventListener('pointermove',move);handle.removeEventListener('pointerup',finish);handle.removeEventListener('pointercancel',cancel);api('/api/v1/account/editor-columns',{method:'PUT',body:JSON.stringify({doc_type:type,variant,widths})}).catch(error=>toast('Spaltenbreiten konnten nicht gespeichert werden: '+error.message,true));};
          const cancel=()=>{handle.removeEventListener('pointermove',move);handle.removeEventListener('pointerup',finish);handle.removeEventListener('pointercancel',cancel);};
          handle.addEventListener('pointermove',move);handle.addEventListener('pointerup',finish);handle.addEventListener('pointercancel',cancel);
        });
      }
      const rows=$('documentItems');handle.style.height=Math.max(head.offsetHeight,(rows?.getBoundingClientRect().bottom||head.getBoundingClientRect().bottom)-head.getBoundingClientRect().top)+'px';
    });
  }

  const largePdfBox=target=>target.closest?.('.document-shell.preview-mode .document-live-preview');
  document.addEventListener('wheel',event=>{
    if(!event.ctrlKey)return;
    event.preventDefault();event.stopImmediatePropagation();
    const box=largePdfBox(event.target);if(!box)return;
    const paper=box.querySelector(':scope>.document-pdf-preview-paper');if(!paper)return;
    const old=box.__pdfZoom||1,next=Math.min(4,Math.max(.4,old*Math.exp(-event.deltaY*.002)));
    const scale=Number.parseFloat(getComputedStyle(document.body).zoom)||1,rect=box.getBoundingClientRect();
    const x=(event.clientX-rect.left)/scale,y=(event.clientY-rect.top)/scale;
    const left=(box.scrollLeft+x)/old,top=(box.scrollTop+y)/old;
    box.__pdfZoom=next;scheduleA4PreviewFit();requestAnimationFrame(()=>{box.scrollLeft=left*next-x;box.scrollTop=top*next-y;});
  },{capture:true,passive:false});
  let pdfDrag=null;
  document.addEventListener('pointerdown',event=>{
    const box=largePdfBox(event.target);if(!box||event.button!==0)return;
    event.preventDefault();const scale=Number.parseFloat(getComputedStyle(document.body).zoom)||1;
    pdfDrag={box,id:event.pointerId,x:event.clientX,y:event.clientY,left:box.scrollLeft,top:box.scrollTop,scale};box.setPointerCapture(event.pointerId);box.classList.add('pdf-panning');
  });
  document.addEventListener('pointermove',event=>{if(!pdfDrag||event.pointerId!==pdfDrag.id)return;pdfDrag.box.scrollLeft=pdfDrag.left-(event.clientX-pdfDrag.x)/pdfDrag.scale;pdfDrag.box.scrollTop=pdfDrag.top-(event.clientY-pdfDrag.y)/pdfDrag.scale;});
  const endPdfDrag=()=>{if(pdfDrag){pdfDrag.box.classList.remove('pdf-panning');if(pdfDrag.box.hasPointerCapture(pdfDrag.id))pdfDrag.box.releasePointerCapture(pdfDrag.id);pdfDrag=null;}};
  document.addEventListener('pointerup',endPdfDrag);document.addEventListener('pointercancel',endPdfDrag);window.addEventListener('blur',endPdfDrag);

  let a4FitFrame=0;
  function scheduleA4PreviewFit(){
    cancelAnimationFrame(a4FitFrame);
    a4FitFrame=requestAnimationFrame(()=>{
      if(document.body.classList.contains('print-document-preview'))return;
      modalBody.querySelectorAll('.document-live-preview').forEach(box=>{
        const paper=box.querySelector(':scope > .document-pdf-preview-paper');
        if(!paper||box.clientWidth<=0)return;
        const width=210*96/25.4;
        const uiScale=window.MyOfficeTabChild?(window.myofficeDesktop?.uiScale||100)/100:(Number.parseFloat(getComputedStyle(document.body).zoom)||1);
        paper.style.zoom=String(Math.min(1/uiScale,Math.max(.1,box.clientWidth/width))*(box.closest('.preview-mode')?(box.__pdfZoom||1):1));
      });
    });
  }
  new MutationObserver(()=>{scheduleA4PreviewFit();wireEditorColumnResize();wireDocumentHeaderResize();}).observe(modalBody,{childList:true,subtree:true});
  new ResizeObserver(scheduleA4PreviewFit).observe(modalBody);
  window.addEventListener('resize',scheduleA4PreviewFit);

  function updateDocumentPreview(type, items, form){
    const box=$('documentLivePreview');
    if(!box||!form)return;
    box.innerHTML=documentPreviewHtml(type,form,items);
    window.MyOfficePages?.layout(box.firstElementChild);
  }

  function setupDocumentForm(type, doc, items, readonly, canManage=canManageDocument(type)){
    const form=$('documentForm'); if(form) { form.__documentData = doc || {}; wireNumberHintFields(form); enhanceSearchableSelects(form); }
    if(state.documentSplitViewEnabled)setModalActionButtonLabel($('toggleDocumentPreview'),'PDF groß');
    const internalContactSelect=form?.querySelector('[name="document_contact_user_id"]');
    if(internalContactSelect){
      const users=[...(state.documentContactUsers||[])];
      const currentId=String(state.user?.id||'');
      if(currentId&&!users.some(user=>String(user.id)===currentId))users.push({...state.user,name:state.user.document_contact_name||state.user.display_name||state.user.username});
      const snapshot=doc?.document_contact_snapshot||{};
      const selected=doc?.id?String(snapshot.user_id||''):currentId;
      internalContactSelect.innerHTML='';
      for(const user of users){
        const option=document.createElement('option');
        option.value=String(user.id);
        option.textContent=(user.name||user.username)+(String(user.id)===currentId?' (ich selbst)':'');
        internalContactSelect.appendChild(option);
      }
      if(!selected||!users.some(user=>String(user.id)===selected)){
        const option=document.createElement('option');option.value=selected;
        option.textContent=snapshot.name||'Kein gespeicherter Ansprechpartner';
        internalContactSelect.appendChild(option);
      }
      internalContactSelect.value=selected;
      const override=form.override_document_contact;
      const syncContact=()=>{
        const allowed=!readonly&&Boolean(override?.checked);
        internalContactSelect.disabled=!allowed;
        if(!allowed)internalContactSelect.value=selected;
        else if(!internalContactSelect.value)internalContactSelect.value=currentId;
        form.__contactUserChanged=allowed;
        updateDocumentPreview(type,items,form);
      };
      override?.addEventListener('change',syncContact);
      internalContactSelect.addEventListener('change',()=>updateDocumentPreview(type,items,form));
      syncContact();
    }

    // Automatische Hoehe und normales Layout-Reflow auch beim Ziehen des Feldes.
    form?.querySelectorAll('.document-address-manual textarea').forEach(area=>{
      let lastAutoHeight=0;
      const fit=()=>{
        const current=area.getBoundingClientRect().height;
        if(current > lastAutoHeight+3 && lastAutoHeight) return; // Benutzer hat manuell vergroessert.
        area.style.height='auto';
        area.style.height=Math.max(45,area.scrollHeight)+'px';
        lastAutoHeight=area.getBoundingClientRect().height;
      };
      area.addEventListener('input',fit);
      fit();
    }); const nonFinancial=isNonFinancialDocument(type); const credit=isCreditDocument(type);
    if(doc?.id) wireAttachmentPanel('document',doc.id,canManage&&!doc.archived,'document',async()=>openDocumentEditor(type,doc.id));
    wireDocumentOutputs(doc,canManage);
    let selectedAddress=(nonFinancial ? (doc?.delivery_address_id||doc?.recipient_address_id) : (doc?.billing_address_id||doc?.recipient_address_id)) || '';
    let selectedContactId=doc?.company_contact_id||'';
    state.documentCompany=null;
    const configuredTax=(state.cache.taxes||[]).find(t=>t.is_default===true||t.is_default===1);
    let effectiveDefaultTaxRate=toNum(configuredTax?.rate,19);
    // Steuerbefreite Kunden: keine Umsatzsteuer, egal was am Artikel steht.
    // Beim Öffnen eines gespeicherten Belegs entscheidet der Empfänger, bei neuen
    // Belegen applyDefaults() (über /document-defaults, tax_exempt).
    state.documentTaxExempt=Boolean(doc?.tax_exempt);
    state.documentCustomerPrices={};
    const syncTaxExemptUi=()=>{ const head=form.querySelector('.item-row-head'); if(head&&!nonFinancial){ head.classList.toggle('no-tax',state.documentTaxExempt); const lbl=head.querySelector('.tax-col-label'); if(lbl) lbl.style.display=state.documentTaxExempt?'none':''; } };
    const syncTaxExempt=async()=>{
      const companyId=form.company_id?.value;
      state.documentCustomerPrices={};
      if(!companyId){ state.documentTaxExempt=false; renderItems(); updateTotals(items,form); return; }
      try{ const company=await companyDetails(companyId); state.documentTaxExempt=Boolean(company?.tax_exempt); state.documentCustomerPrices=Object.fromEntries((company?.customer_product_prices||[]).map(e=>[String(e.product_id), e.sale_price])); }
      catch{ state.documentTaxExempt=false; }
      if(form.tax_exempt){ form.tax_exempt.checked=state.documentTaxExempt; }
      syncTaxExemptUi();
      renderItems(); updateTotals(items,form);
    };
    const renderItems=()=>{
      $('documentItems').innerHTML=items.map((item,idx)=>itemRowHtml(item,idx,readonly,type)).join('');
      document.querySelectorAll('.item-row').forEach(row=>{
        const idx=Number(row.dataset.idx);
        row.querySelectorAll('input,select,textarea').forEach(input=>input.addEventListener('input',()=>{
          const key=input.name;
          if(key==='use_theoretical_stock'){
            items[idx].use_theoretical_stock=input.checked?1:0;
            input.closest('.theoretical-stock-option')?.classList.toggle('active',input.checked);
            return;
          }
          if(credit&&key==='line_total'){
            const qty=toNum(items[idx].quantity,0);
            const lineTotal=toNum(input.value,0);
            items[idx].unit_price=qty>0?lineTotal/qty:0;
            updateTotals(items,form);
            return;
          }
          items[idx][key]=(key==='quantity'||key==='unit_price')?toNum(input.value,0):input.value;
          if(key==='unit_price'&&items[idx].is_discount){
            // Rabattposition: eingegeben wird der positive Betrag, gerechnet
            // wird der negative Preis.
            items[idx].unit_price=-Math.abs(toNum(input.value,0));
          }
          if(key==='product_id'){
            if(input.value===DISCOUNT_OPTION){
              // „Rabatt" ist keine Position mit Produkt, sondern eine Zeile, die
              // den Beleg mindert. Umschaltet wird ohne Extra-Knopf.
              const wasDiscount=Boolean(items[idx].is_discount);
              items[idx].is_discount=1;
              items[idx].product_id=null;
              items[idx].article_number='';
              items[idx].description=wasDiscount?(items[idx].description||'Rabatt'):'Rabatt';
              items[idx].unit='Stk.';
              items[idx].quantity=1;
              items[idx].price_origin='';
              items[idx].tax_rate=effectiveDefaultTaxRate;
              if(!wasDiscount) items[idx].unit_price=0;
              renderItems();
              return;
            }
            items[idx].is_discount=0;
            items[idx].use_theoretical_stock=0;
            const product=state.products.find(p=>String(p.id)===String(input.value));
            const sourceId=items[idx].source_order_item_id;
            if(product){
              items[idx].article_number=product.sku||'';
              items[idx].description=product.description||product.name||'';
              items[idx].unit=product.unit_code||'';
              const cp=(state.documentCustomerPrices||{})[String(product.id)];
              items[idx].unit_price=cp!==undefined&&cp!==null?toNum(cp,0):(product.sales_price||0);
              items[idx].price_origin=cp!==undefined&&cp!==null?'customer':'list';
              items[idx].tax_rate=product.tax_rate??effectiveDefaultTaxRate;
              items[idx].source_order_item_id=sourceId;
            } else {
              items[idx]=Object.assign(emptyItem(effectiveDefaultTaxRate),{source_order_item_id:sourceId,price_origin:''});
            }
            renderItems();
          } else updateTotals(items,form);
        }));
        row.querySelector('.item-price')?.addEventListener('blur',ev=>{ const wasDiscount=Boolean(items[idx].is_discount); items[idx].unit_price=wasDiscount?-Math.abs(toNum(ev.target.value,0)):toNum(ev.target.value,0); if(items[idx].product_id){ items[idx].price_origin='manual'; const badge=ev.target.parentElement.querySelector('.price-origin-badge'); if(badge) badge.outerHTML=priceOriginBadgeHtml(items[idx],'manual'); } ev.target.value=fmtMoneyInput(Math.abs(items[idx].unit_price)); updateTotals(items,form); });
        row.querySelector('.item-line-total')?.addEventListener('blur',ev=>{ const total=toNum(ev.target.value,0); const qty=toNum(items[idx].quantity,0); items[idx].unit_price=qty>0?total/qty:0; ev.target.value=fmtMoneyInput(total); updateTotals(items,form); });
        row.querySelector('.item-quantity')?.addEventListener('change',ev=>{ items[idx].quantity=toNum(ev.target.value,0); const totalField=row.querySelector('.item-line-total'); if(totalField) totalField.value=fmtMoneyInput(items[idx].quantity*toNum(items[idx].unit_price,0)); updateTotals(items,form); });
        row.querySelector('.removeItem')?.addEventListener('click',()=>{ items.splice(idx,1); if(!items.length) items.push(emptyItem(effectiveDefaultTaxRate)); renderItems(); updateTotals(items,form); });
      });
      enhanceSearchableSelects($('documentItems'));
      updateTotals(items,form);
    };
    const addressMatchesType=(a,preferredType)=>{
      if(!a)return false;
      if(preferredType==='rechnung'&&a.is_billing)return true;
      if(preferredType==='liefer'&&a.is_delivery)return true;
      if(preferredType==='auftraggeber'&&a.is_buyer)return true;
      const t=String(a.address_type||'').toLowerCase();
      if(preferredType==='rechnung')return t.includes('rechnung')||t.includes('haupt')||t.includes('adresse');
      if(preferredType==='auftraggeber')return t.includes('auftraggeber')||t.includes('haupt')||t.includes('adresse');
      return t.includes('liefer')||t.includes('versand')||t.includes('haupt')||t.includes('adresse');
    };
    const addressSortScore=(address,preferredType)=>{
      const t=String(address?.address_type||'').toLowerCase();
      if(addressMatchesType(address,preferredType))return 100;
      if(preferredType==='rechnung'){
        if(t.includes('liefer')||t.includes('versand'))return 20;
        return 0;
      }
      if(t.includes('rechnung')||t.includes('haupt')||t.includes('adresse'))return 20;
      return 0;
    };    const loadAddresses=async()=>{
      const companyId=form.company_id.value; const select=$('docAddress'); const buyerSelect=$('docBuyerAddress'); const billingSelect=$('docBillingAddress'); const addressLabel=nonFinancial?'Lieferadresse':'Rechnungsadresse';
      const preferredType=nonFinancial?'liefer':'rechnung';
      select.innerHTML=`<option value="">${addressLabel}</option>`;
      if(buyerSelect) buyerSelect.innerHTML=`<option value="">Leer</option>`;
      if(billingSelect) billingSelect.innerHTML=`<option value="">Leer</option>`;
      if(!companyId){ state.documentCompany=null; loadContacts(); return; }
      if(!has('companies.view')){
        const existing=nonFinancial?(doc?.delivery_address_id||doc?.recipient_address_id):(doc?.billing_address_id||doc?.recipient_address_id);
        if(existing){const opt=document.createElement('option');opt.value=existing;opt.textContent=addressLabel;opt.selected=true;select.appendChild(opt);}
        const buyerExisting=doc?.buyer_address_id;
        if(buyerSelect&&buyerExisting){const opt=document.createElement('option');opt.value=buyerExisting;opt.textContent=addressLabel;opt.selected=true;buyerSelect.appendChild(opt);}
        // Ausgeblendete Nebenadressen bleiben auf Leer.
        if(billingSelect && !form.show_billing_address?.checked) billingSelect.value='';
        if(buyerSelect && !form.show_buyer_address?.checked) buyerSelect.value='';
        return; }
      try{
        const company=await companyDetails(companyId);
        const preferred=nonFinancial?(company.delivery_address_id||company.billing_address_id):(company.billing_address_id||company.delivery_address_id);
        const sorted=(company.addresses||[]).slice().sort((a,b)=>addressSortScore(b,preferredType)-addressSortScore(a,preferredType));
        const primaryOptions=sorted.filter(a=>addressMatchesType(a,preferredType));
        const buyerOptions=sorted.filter(a=>addressMatchesType(a,'auftraggeber')||String(a.id)===String(selectedBuyerAddress));
        sorted.forEach(a=>{
          if(!addressMatchesType(a,preferredType)&&String(a.id)!==String(selectedAddress))return;
          const label=addressOptionLabel(a);
          const opt=document.createElement('option'); opt.value=a.id; opt.textContent=label;
          opt.dataset.label=cleanAddressDisplayLabel(a.label||'');
          opt.dataset.companyName=String(a.company_name||'');
          opt.dataset.street=String(a.street||'');
          opt.dataset.postalCode=String(a.postal_code||'');
          opt.dataset.city=String(a.city||'');
          opt.dataset.country=String(a.country||'');
          if(String(selectedAddress)===String(a.id)||(!selectedAddress&&String(preferred||'')===String(a.id))) opt.selected=true;
          select.appendChild(opt);
        });
        const optionAttrs=a=>` data-label="${escapeHtml(cleanAddressDisplayLabel(a.label||''))}" data-company-name="${escapeHtml(String(a.company_name||''))}" data-street="${escapeHtml(String(a.street||''))}" data-postal-code="${escapeHtml(String(a.postal_code||''))}" data-city="${escapeHtml(String(a.city||''))}" data-country="${escapeHtml(String(a.country||''))}"`;
        sorted.filter(a=>addressMatchesType(a,'rechnung')||String(a.id)===String(doc?.billing_address_id)).forEach(a=>{
          if(billingSelect){
            const selected=Boolean(doc?.show_billing_address) && String(doc?.billing_address_id||'')===String(a.id);
            billingSelect.insertAdjacentHTML('beforeend',`<option value="${escapeHtml(a.id)}"${optionAttrs(a)} ${selected?'selected':''}>${escapeHtml(addressOptionLabel(a))}</option>`);
          }
        });
        (buyerOptions.length?buyerOptions:sorted).forEach(a=>{
          const label=addressOptionLabel(a);
          if(buyerSelect){
            const bOpt=document.createElement('option'); bOpt.value=a.id; bOpt.textContent=label;
            bOpt.dataset.label=cleanAddressDisplayLabel(a.label||''); bOpt.dataset.companyName=String(a.company_name||''); bOpt.dataset.street=String(a.street||''); bOpt.dataset.postalCode=String(a.postal_code||''); bOpt.dataset.city=String(a.city||''); bOpt.dataset.country=String(a.country||'');
            if(String(selectedBuyerAddress)===String(a.id)) bOpt.selected=true;
            buyerSelect.appendChild(bOpt); }
        });
        if(!select.value && !selectedAddress && (primaryOptions[0]||sorted[0])){ select.value=String((primaryOptions[0]||sorted[0]).id); selectedAddress=select.value; }
        state.documentCompany=company;
        const currentBuyer=(doc?.buyer_address_id||'');
        // Nebenadressen niemals aus Firmen-Stammdaten vorbelegen.
        // Die leere Auswahl ist ein gespeicherter Wert, kein fehlender Wert.
        if(billingSelect && (!form.show_billing_address?.checked || !doc?.billing_address_id)) billingSelect.value='';
        if(buyerSelect && (!form.show_buyer_address?.checked || !doc?.buyer_address_id)) buyerSelect.value='';
        loadContacts(); loadDeliveryAddressSelect(); }
      catch{}
    };
    // Checkboxen ueber den Adressfeldern schalten die beiden Nebentypen zu:
    // aus = Zeile bleibt sichtbar, aber das Dropdown ist gesperrt. Das
    // Manuell-Feld daneben ist nie deaktiviert.
    let selectedBuyerAddress=doc?.buyer_address_id||'';
    const syncAddressRows=()=>{
      ['billing','delivery','buyer'].forEach(kind=>{
        const row=form.querySelector(`.document-address-row[data-address-kind="${kind}"]`);
        if(!row)return;
        const toggle=form[`show_${kind}_address`];
        const active=!toggle||toggle.checked;
        const select=row.querySelector('select');
        const smart=row.querySelector('.smart-select-input');
        if(select) select.disabled=!active||Boolean(readonly);
        if(smart) smart.disabled=!active||Boolean(readonly);
      });
    };
    form.querySelectorAll('input[name^="show_"][name$="_address"]').forEach(el=>el.addEventListener('change',()=>{ syncAddressRows(); updateDocumentPreview(type,items,form); }));
    syncAddressRows();
    form.buyer_address_id?.addEventListener('change',()=>{ selectedBuyerAddress=form.buyer_address_id.value||''; updateDocumentPreview(type,items,form); });
    let selectedDeliveryAddress=doc?.delivery_address_id||'';
    const loadDeliveryAddressSelect=()=>{
      const select=$('docDeliveryAddress');
      if(!select) return;
      const company=state.documentCompany||{};
      const preferred=String(form.show_delivery_address?.checked ? selectedDeliveryAddress : '');
      // Gespeicherte Lieferadressen auch dann anzeigen, wenn ihr Stammdaten-Typ
      // nicht explizit als Lieferadresse markiert wurde.
      const available=(company.addresses||[]).filter(a=>addressMatchesType(a,'liefer') || (preferred && String(a.id)===preferred));
      select.innerHTML='<option value="">Leer</option>'
        +available.map(a=>{
          const label=addressOptionLabel(a);
          const data=document.createElement('option');
          data.value=a.id;
          data.textContent=label;
          if(String(a.id)===preferred) data.selected=true;
          data.dataset.label=cleanAddressDisplayLabel(a.label||'');
          data.dataset.companyName=String(a.company_name||'');
          data.dataset.street=String(a.street||'');
          data.dataset.postalCode=String(a.postal_code||'');
          data.dataset.city=String(a.city||'');
          data.dataset.country=String(a.country||'');
          return data.outerHTML;
        }).join('');
      // Explizites Leer bleibt Leer; sonst gespeicherte Auswahl wiederherstellen.
      select.value=preferred && available.some(a=>String(a.id)===preferred) ? preferred : '';
    };
    const loadContacts=()=>{
      const select=$('docContact');
      if(!select) return;
      const contacts=(state.documentCompany?.contacts||[]);
      const current=String(select.dataset.selected||selectedContactId||'');
      select.innerHTML='<option value="">Standardansprechpartner</option>'
        +contacts.map(contact=>{
          const bits=[contact.name,contact.function].filter(Boolean).join(', ');
          return `<option value="${escapeHtml(contact.id)}" ${String(contact.id)===current?'selected':''}>${escapeHtml(bits)}</option>`;
        }).join('');
    };
    // Aeltere Belege koennen einen Prozentrabatt aus einer aelteren Fassung
    // haben. Das Feld gibt es im Editor nicht mehr, der Rabatt bleibt aber
    // gespeichert und wird weiterhin gerechnet - nur sichtbar gemacht.
    const showLegacyPercentDiscount=()=>{
      if(nonFinancial||credit) return;
      const percent=toNum(doc?.discount_percent,0);
      if(percent<=0) return;
      const note=$('legacyDiscountNote');
      if(note){ note.textContent=`Dieser Beleg trägt noch den Rabatt von ${Number(percent).toLocaleString('de-DE')} % aus einer älteren Fassung. Er wird weiterhin abgezogen. Zum Ändern bitte eine Rabattposition aus dem Positionsfeld wählen.`; note.classList.remove('hidden'); }
    };
    // Zahlungsfrist und Skonto sind zwei eigenständige, gleichrangige Bereiche.
    // Die Text-Checkbox sitzt bewusst direkt bei den Bedingungstexten.
    const dueEditor=form.querySelector('.document-due-override');
    const skontoEditor=form.querySelector('.document-discount-override');
    const skontoGrid=form.querySelector('.document-terms-grid');
    const conditionShell=form.querySelector('.document-conditions-shell');
    if(conditionShell&&(dueEditor||skontoEditor||skontoGrid)){
      const panel=document.createElement('section');
      panel.className='document-financial-settings no-print';
      conditionShell.parentNode.insertBefore(panel,conditionShell);
      const cards=document.createElement('div');
      cards.className='document-financial-card-grid';
      panel.appendChild(cards);
      if(dueEditor){
        const dueCard=document.createElement('div');
        dueCard.className='document-financial-card document-financial-due';
        dueCard.appendChild(dueEditor);
        cards.appendChild(dueCard);
      }
      if(skontoEditor||skontoGrid){
        const skontoCard=document.createElement('div');
        skontoCard.className='document-financial-card document-financial-skonto';
        if(skontoEditor)skontoCard.appendChild(skontoEditor);
        if(skontoGrid)skontoCard.appendChild(skontoGrid);
        cards.appendChild(skontoCard);
      }
      const paymentTemplatePicker=form.querySelector('.document-template-picker[data-template-field="payment_text"]');
      if(paymentTemplatePicker){
        const templateRow=document.createElement('div');
        templateRow.className='document-financial-template-row';
        const templateLabel=document.createElement('label');
        templateLabel.className='document-financial-template-label';
        templateLabel.textContent='Zahlungsvorlage';
        templateLabel.htmlFor='documentPaymentPreset';
        paymentTemplatePicker.querySelector('select')?.setAttribute('id','documentPaymentPreset');
        templateRow.appendChild(templateLabel);
        templateRow.appendChild(paymentTemplatePicker);
        panel.appendChild(templateRow);
      }
    }
    const syncConditionLock=()=>{
      const locked=!form.override_conditions?.checked;
      ['payment_text','delivery_terms','skonto_text'].forEach(name=>{ if(form[name]) form[name].disabled=readonly||locked; }); syncPaymentTemplatePicker(form);
    };
    let companyConditions={payment_text:'',delivery_terms:''};
    let financialDefaults={due:'',discountPercent:0,discountDate:'',dueDays:0,discountDays:0};
    const refreshPaymentDates=()=>{
      const base=form.created_at?.value||today();
      const chosenDays=form.__selectedPaymentDays;
      const dueDays=chosenDays?chosenDays.paymentDays:financialDefaults.dueDays;
      const skontoDays=chosenDays?chosenDays.discountDays:financialDefaults.discountDays;
      financialDefaults.due=dueDays>0?addDaysIso(base,dueDays):'';
      financialDefaults.discountDate=skontoDays>0?addDaysIso(base,skontoDays):'';
      if(chosenDays){
        if(form.due_date){form.due_date.value=financialDefaults.due;syncDateOverlay(form.due_date);}
        if(form.cash_discount_date){form.cash_discount_date.value=financialDefaults.discountDate;syncDateOverlay(form.cash_discount_date);}
      }
      if(form.due_date&&!form.override_due_date?.checked){form.due_date.value=financialDefaults.due;syncDateOverlay(form.due_date);}
      if(form.cash_discount_date&&!form.override_discount?.checked){form.cash_discount_date.value=financialDefaults.discountDate;syncDateOverlay(form.cash_discount_date);}
    };
    const syncFinancialOverrides=()=>{
      if(form.due_date)form.due_date.disabled=readonly||!form.override_due_date?.checked;
      ['cash_discount_percent','cash_discount_date'].forEach(name=>{
        if(form[name])form[name].disabled=readonly||!form.override_discount?.checked;
      });
    };
    form.__refreshFinancialOverrides=syncFinancialOverrides;
    if(type==='Auftragsbestätigung'){
      const syncRvDelivery=()=>{
        if(form.rv_delivery_date)form.rv_delivery_date.disabled=readonly||!form.rv_override_delivery_date?.checked;
        if(!form.rv_override_delivery_date?.checked&&form.rv_delivery_date){
          form.rv_delivery_date.value=doc?.rv_defaults?.rv_delivery_date||'';
          syncDateOverlay(form.rv_delivery_date);
        }
      };
      form.rv_override_delivery_date?.addEventListener('change',()=>{syncRvDelivery();updateDocumentPreview(type,items,form);});
      syncRvDelivery();
    }
    let skontoTextDefault="";
    let introEdited=Boolean(doc?.id),defaultsGeneration=0;
    form.intro_text?.addEventListener('input',()=>{introEdited=true;});
    const applyDefaults=async({companyChanged=false}={})=>{
      const generation=++defaultsGeneration;
      try{
        const companyId=form.company_id.value;
        const data=await api(`/api/v1/document-defaults?doc_type=${encodeURIComponent(type)}${companyId?`&company_id=${encodeURIComponent(companyId)}`:''}&language=${encodeURIComponent(documentLanguage(form))}`);
        if(generation!==defaultsGeneration||!form.isConnected)return;
        let d=data.defaults||{};
        if(!doc?.id||companyChanged)form.__useTemplateConditions=Boolean(d.custom_template_conditions);
        const rv=type==='Auftragsbestätigung'&&!companyChanged?doc?.rv_defaults:null;
        if(rv){
          d={...d,
            payment_days:rv.rv_payment_days??d.payment_days,
            cash_discount_percent:rv.rv_cash_discount_percent??d.cash_discount_percent,
            cash_discount_days:rv.rv_cash_discount_days??d.cash_discount_days,
            payment_text:rv.rv_payment_text??d.payment_text,
            skonto_text:rv.rv_skonto_text??d.skonto_text,
            delivery_terms:rv.rv_delivery_terms??d.delivery_terms};
        }
        skontoTextDefault=String(d.skonto_text||'');
        const savedSkontoOverride=Boolean(rv?doc?.rv_override_conditions:(doc?.id&&!companyChanged&&String(doc.skonto_text||'')!==skontoTextDefault));
        if(form.skonto_text)form.skonto_text.value=savedSkontoOverride?String(doc.skonto_text||''):skontoTextDefault;
        const issueDate=form.created_at.value||today();
        const defaultDueDays=Math.max(0,Math.trunc(toNum(d.payment_days,0)));
        const defaultDiscountDays=Math.max(0,Math.trunc(toNum(d.cash_discount_days,0)));
        const defaultDiscountPercent=toNum(d.cash_discount_percent,0);
        const presetDue=defaultDueDays>0?addDaysIso(issueDate,defaultDueDays):'';
        const presetDiscountDate=defaultDiscountDays>0?addDaysIso(issueDate,defaultDiscountDays):'';
        const hasDuePreset=Boolean(d.has_payment_days_preset);
        const hasDiscountPreset=Boolean(d.has_discount_preset);
        const existingDue=String(doc?.due_date||'').slice(0,10);
        const existingDiscountDate=skontoDateFromDocument(doc);
        const manualDue=Boolean(rv?doc?.rv_override_due_date:(doc?.id&&!companyChanged&&existingDue!==presetDue));
        const manualDiscount=Boolean(rv?doc?.rv_override_discount:(doc?.id&&!companyChanged&&(
          Math.abs(toNum(doc?.cash_discount_percent,0)-defaultDiscountPercent)>0.00001 ||
          existingDiscountDate!==presetDiscountDate)));
        // Bereits gespeicherte, abweichende Fristen nicht beim Oeffnen loeschen.
        // Neue Belege beginnen weiterhin mit deaktivierten Override-Checkboxen.
        if(form.override_due_date)form.override_due_date.checked=manualDue;
        if(form.override_discount)form.override_discount.checked=manualDiscount;
        if(form.due_date){form.due_date.value=manualDue?existingDue:presetDue;syncDateOverlay(form.due_date);}
        if(form.cash_discount_percent)form.cash_discount_percent.value=manualDiscount?toNum(doc.cash_discount_percent,0):defaultDiscountPercent;
        if(form.cash_discount_date){form.cash_discount_date.value=manualDiscount?existingDiscountDate:presetDiscountDate;syncDateOverlay(form.cash_discount_date);}
        financialDefaults={due:presetDue,discountPercent:defaultDiscountPercent,discountDate:presetDiscountDate,dueDays:defaultDueDays,discountDays:defaultDiscountDays};
        form.__paymentDefaultDays={paymentDays:defaultDueDays,discountDays:defaultDiscountDays,discountPercent:defaultDiscountPercent};
        syncFinancialOverrides();
        if(!doc?.id && !introEdited && d.intro_text!==undefined) form.intro_text.value=d.intro_text||'';
        const previous=companyConditions;
        companyConditions={payment_text:String(d.payment_text||''),delivery_terms:String(d.delivery_terms||'')};
        // A saved value differing from the defaults is an intentional historical override.
        const savedOverride=Boolean(rv?doc?.rv_override_conditions:(doc?.id&&!companyChanged&&['payment_text','delivery_terms'].some(name=>
          form[name]&&String(doc[name]||'')!==String(companyConditions[name]||''))));
        const hasConditionPreset=['payment_text','delivery_terms'].some(name=>form[name]&&companyConditions[name].trim());
        if(form.override_conditions) form.override_conditions.checked=(savedOverride||savedSkontoOverride);
        ['payment_text','delivery_terms'].forEach(name=>{
          if(form[name]&&!savedOverride) form[name].value=companyConditions[name];
        });
        form.dataset.companyConditionDefaults='1';
        syncConditionLock();
        if(d.footer_text!==undefined&&!doc?.id) form.footer_text.value=d.footer_text||'';
        if(!doc?.id) state.documentTaxExempt=Boolean(d.tax_exempt);
        if(!doc?.id && form.tax_exempt){ form.tax_exempt.checked=state.documentTaxExempt; }
        syncTaxExemptUi();
        if(!doc?.id && state.documentTaxExempt){ items.forEach(item=>{ item.tax_rate=0; }); }
        else if(!doc?.id && !nonFinancial&&d.default_tax_rate!==null&&d.default_tax_rate!==undefined&&d.default_tax_rate!==''){
          effectiveDefaultTaxRate=toNum(d.default_tax_rate,19); items.forEach(item=>{ if(!item.product_id) item.tax_rate=effectiveDefaultTaxRate; });
        }
        const priceMap=d.customer_prices||{};
        let pricesApplied=false;
        if(!doc?.id) items.forEach(item=>{
          const key=String(item.product_id??'');
          if(key&&priceMap[key]!==undefined&&priceMap[key]!==null){ item.unit_price=toNum(priceMap[key],item.unit_price); item.price_origin='customer'; pricesApplied=true; }
        });
        // Der Prozentrabatt aus den Belegvorgaben wird fuer neue Belege als
        // Rabattposition angelegt - so bleibt er sichtbar und bearbeitbar.
        const defaultPercent=Math.min(100,Math.max(0,toNum(d.discount_percent,0)));
        if(!doc?.id && defaultPercent>0&&!nonFinancial&&!credit&&!items.some(item=>item.is_discount)){
          const base=items.reduce((sum,item)=>sum+toNum(item.quantity,0)*toNum(item.unit_price,0),0);
          const amount=Math.round(base*defaultPercent/100*100)/100;
          if(amount>0) items.push(Object.assign(emptyDiscountItem(effectiveDefaultTaxRate),{description:'Rabatt (Belegvorgabe)',unit_price:-amount}));
        }
        renderItems();
        updateTotals(items,form);
        if(pricesApplied) setDocumentEditorFeedback(form,'Kundenspezifische Preise uebernommen.','info');
      }catch(err){ toast(`Beleg-Preset konnte nicht geladen werden: ${err.message}`,true); }
    };
    const invoiceSourceSelect=form.manual_source_document_id;
    const loadInvoiceSourceOptions=async({companyChanged=false}={})=>{
      if(!invoiceSourceSelect)return;
      const current=String(companyChanged?'':(invoiceSourceSelect.value||doc?.source_document_id||
        (doc?.source_documents||[]).find(x=>x.doc_type==='Lieferschein')?.id||''));
      const companyId=form.company_id?.value;
      const choices=companyId ? (await api(`/api/v1/invoice-delivery-options?company_id=${encodeURIComponent(companyId)}`)).delivery_notes||[] : [];
      const linked=(doc?.source_documents||[]).filter(x=>x.doc_type==='Lieferschein');
      const merged=[...choices];
      if(!companyChanged)for(const row of linked){if(!merged.some(x=>String(x.id)===String(row.id)))merged.push(row);}
      invoiceSourceSelect.innerHTML='<option value="">Kein Lieferschein verknüpft</option>'+
        merged.map(x=>`<option value="${escapeHtml(x.id)}" data-number="${escapeHtml(x.number)}" data-issue-date="${escapeHtml(x.issue_date||'')}">${escapeHtml(x.number)} · ${escapeHtml(fmtDateCell(x.issue_date))}</option>`).join('');
      invoiceSourceSelect.value=merged.some(x=>String(x.id)===current)?current:'';
      if(companyChanged)form.__invoiceSourceChanged=true;
      updateDocumentPreview(type,items,form);
    };
    form.__invoiceSourceChanged=false;
    if(invoiceSourceSelect){
      invoiceSourceSelect.addEventListener('change',()=>{form.__invoiceSourceChanged=true;updateDocumentPreview(type,items,form);});
      form.__invoiceSourceReady=loadInvoiceSourceOptions().catch(error=>{toast(`Lieferscheinbezug konnte nicht geladen werden: ${error.message}`,true);});
    }
    form.override_conditions?.addEventListener('change',()=>{ if(!form.override_conditions.checked){ ['payment_text','delivery_terms'].forEach(name=>{ if(form[name]) form[name].value=companyConditions[name]||''; }); if(form.skonto_text)form.skonto_text.value=skontoTextDefault; } syncConditionLock(); updateDocumentPreview(type,items,form); });
    form.override_due_date?.addEventListener('change',()=>{
      if(!form.override_due_date.checked&&form.due_date){form.due_date.value=financialDefaults.due;syncDateOverlay(form.due_date);}
      syncFinancialOverrides();updateDocumentPreview(type,items,form);
    });
    form.override_discount?.addEventListener('change',()=>{
      if(!form.override_discount.checked){
        if(form.cash_discount_percent)form.cash_discount_percent.value=financialDefaults.discountPercent;
        if(form.cash_discount_date){form.cash_discount_date.value=financialDefaults.discountDate;syncDateOverlay(form.cash_discount_date);}
      }
      syncFinancialOverrides();updateDocumentPreview(type,items,form);
    });
    syncFinancialOverrides();
    syncConditionLock();
    form.company_id.addEventListener('change',()=>{if(!doc?.id&&!form.__languageTouched&&form.language){const company=(state.companies||[]).find(row=>String(row.id)===String(form.company_id.value));form.language.value=String(company?.document_language||'de')==='en'?'en':'de';}});
    form.company_id.addEventListener('change',()=>{if(!doc?.id&&!form.__recipientVatTouched&&form.recipient_vat_id){const company=(state.companies||[]).find(row=>String(row.id)===String(form.company_id.value));form.recipient_vat_id.value=String(company?.vat_id||'');}});
    form.company_id.addEventListener('change',()=>{ form.__companyChangeReady=(async()=>{selectedAddress=''; selectedContactId=''; selectedDeliveryAddress=''; await loadAddresses(); await applyDefaults({companyChanged:true}); await loadInvoiceSourceOptions({companyChanged:true}); await syncTaxExempt(); updateDocumentPreview(type,items,form);})(); });
    form.language?.addEventListener('change',async()=>{ form.__languageTouched=true; await applyDefaults({companyChanged:true}); updateDocumentPreview(type,items,form); });
    form.recipient_vat_id?.addEventListener('input',()=>{form.__recipientVatTouched=true;updateDocumentPreview(type,items,form);});
    form.is_proforma?.addEventListener('change',()=>{
      const title=documentTitleForForm(type,form);
      const heading=form.querySelector('.document-editor-title');if(heading)heading.textContent=title;
      modalTitle.textContent=`${title}${form.number?.value?' · '+form.number.value:''}`;
      updateDocumentPreview(type,items,form);
    });
    form.delivery_address_id?.addEventListener('change',()=>{ selectedDeliveryAddress=form.delivery_address_id.value||''; updateDocumentPreview(type,items,form); });
    form.company_contact_id?.addEventListener('change',()=>{ selectedContactId=form.company_contact_id.value||''; updateDocumentPreview(type,items,form); });
    form.created_at.addEventListener('change',()=>{ if(!form.created_at.value) form.created_at.value=today(); syncDateOverlay(form.created_at); refreshPaymentDates(); updateDocumentPreview(type,items,form); });
    form.created_at.addEventListener('input',()=>{ refreshPaymentDates(); updateDocumentPreview(type,items,form); });
    form.querySelectorAll('input[name="cash_discount_percent"]').forEach(i=>i.addEventListener('input',()=>updateTotals(items,form)));
    form.addEventListener('submit', ev => ev.preventDefault());
    form.querySelectorAll('input,select,textarea').forEach(el=>el.addEventListener('input',()=>updateDocumentPreview(type,items,form)));
    form.tax_exempt?.addEventListener('change',()=>{ const on=Boolean(form.tax_exempt.checked); state.documentTaxExempt=on; if(on){ items.forEach(item=>{ item.tax_rate=0; }); } else { items.forEach(item=>{ if(item.product_id){ const prod=(Array.isArray(state.products)?state.products:[]).find(p=>String(p.id)===String(item.product_id)); if(prod) item.tax_rate=toNum(prod.tax_rate,0); } }); } syncTaxExemptUi(); renderItems(); updateTotals(items,form); });
    form.querySelectorAll('select,input[type="date"]').forEach(el=>el.addEventListener('change',()=>updateDocumentPreview(type,items,form)));
    $('addItem').onclick=()=>{ items.push(emptyItem(state.documentTaxExempt?0:effectiveDefaultTaxRate)); renderItems(); };
    $('toggleDocumentPreview')?.addEventListener('click',()=>{
      const showing=form.classList.toggle('preview-mode');
      updateDocumentPreview(type,items,form);
      const btn=$('toggleDocumentPreview');
      if(btn) setModalActionButtonLabel(btn, showing?(state.documentSplitViewEnabled?'Splitansicht':'Bearbeiten'):(state.documentSplitViewEnabled?'PDF groß':'PDF-Vorschau'));
    });
    $('discardDoc')?.addEventListener('click',async()=>{
      if(!doc?.id||!confirm('Diesen Belegentwurf wirklich verwerfen?'))return;
      try{
        await api(`/api/v1/documents/${doc.id}/discard`,{method:'POST',body:'{}'});
        closeModal();
        await Promise.allSettled([loadOrders(),loadDeliveryNotes(),loadInvoices(),loadCredits(),loadCreditInvoiceSources(),loadReminders(),loadArchive(),loadDashboard()]);
        renderActiveTab(); toast('Belegentwurf verworfen.');
      }catch(err){toast(err.message,true);}
    });
    const saveDraftButton = $('saveDraft');
    const finalizeButton = $('finalizeDoc');
    const finalizeAndPrintButton = $('finalizeAndPrintDoc');
    if(saveDraftButton) saveDraftButton.onclick = ev => { ev.preventDefault(); void saveDocument(type,doc?.id,form,items,false,doc,ev.currentTarget); };
    if(finalizeButton) finalizeButton.onclick = ev => { ev.preventDefault(); void saveDocument(type,doc?.id,form,items,true,doc,ev.currentTarget); };
    if(finalizeAndPrintButton) finalizeAndPrintButton.onclick = ev => { ev.preventDefault(); void saveDocument(type,doc?.id,form,items,true,doc,ev.currentTarget,true); };
    form.__refreshCompanyRecord=async(id,creating)=>{
      refreshRecordSelect(form.company_id,'company',creating?id:form.company_id.value);
      if(creating){form.company_id.dispatchEvent(new Event('input',{bubbles:true}));form.company_id.dispatchEvent(new Event('change',{bubbles:true}));await(form.__companyChangeReady||Promise.resolve());}
      else{
        const selections=[...form.querySelectorAll('select[name*=address],select[name=company_contact_id]')].map(field=>[field,field.value]);
        selectedAddress=$('docAddress')?.value||'';selectedBuyerAddress=$('docBuyerAddress')?.value||'';selectedDeliveryAddress=$('docDeliveryAddress')?.value||'';
        await loadAddresses();
        for(const [field,value]of selections)if([...field.options].some(o=>o.value===value))field.value=value;
      }
      for(const field of form.querySelectorAll('select'))field.__smartControl?.setOptions([...field.options].map(o=>({id:o.value,label:o.textContent})),field.value);
      updateDocumentPreview(type,items,form);
    };
    const addressReady=loadAddresses().finally(()=>updateDocumentPreview(type,items,form));
    renderItems();
    showLegacyPercentDiscount();
    const defaultsReady=applyDefaults().finally(()=>updateDocumentPreview(type,items,form));
    form.__previewReady=Promise.all([addressReady,defaultsReady,form.__invoiceSourceReady||Promise.resolve()])
      .then(()=>{updateDocumentPreview(type,items,form);return true;});
    wireDocumentTemplatePickers(form,type,readonly,()=>updateDocumentPreview(type,items,form));
    form.__workspaceTools={readonly,sourceId:doc?.source_document_id,get count(){return type==='Mahnung'?0:items.length;},discount:!isNonFinancialDocument(type)&&!isCreditDocument(type)&&type!=='Mahnung',async run(action,index=0){
      if(type==='Mahnung'&&['add','remove','duplicate','up','down','discount'].includes(action))return;
      const selected=Math.max(0,Math.min(items.length-1,index));
      if(action==='fit'){const box=$('documentLivePreview');if(box)box.__pdfZoom=1;scheduleA4PreviewFit();return;}
      if(action==='attachments'){form.querySelector('[data-attachment-panel]')?.scrollIntoView({block:'center',behavior:'smooth'});return;}
      if(action==='source'){if(doc?.source_document_id&&confirm('Aktuellen Beleg schließen und Quellbeleg öffnen? Nicht gespeicherte Änderungen gehen verloren.')){closeModal();await openDocumentEditor(doc?.source_document?.doc_type||doc?.source_document?.type||(type==='Lieferschein'?'Lieferschein':'Rechnung'),doc.source_document_id);}return;}
      if(action==='template'&&!readonly){
        const presets=(state.cache.presets||[]).filter(p=>p.active!==false&&p.active!==0&&(p.applies_to==='Alle Belege'||p.applies_to===type));
        const chosen=await MyOfficeDialog.choose({title:'Belegvorlage wählen',message:'Die Vorlage ersetzt die Belegtexte. Positionen, Preise und Zahlungsfristen bleiben erhalten.',choices:[...presets.map(p=>({label:p.name,value:String(p.id)})),{label:'Abbrechen',value:null}]});
        const preset=presets.find(p=>String(p.id)===chosen);if(!preset)return;
        if(form.override_conditions){form.override_conditions.checked=true;form.override_conditions.dispatchEvent(new Event('change',{bubbles:true}));}
        for(const name of ['intro_text','payment_text','skonto_text','delivery_terms','footer_text'])if(form[name]){form[name].value=String(preset[documentLanguage(form)==='en'?name+'_en':name]||'');form[name].dispatchEvent(new Event('input',{bubbles:true}));}
        updateDocumentPreview(type,items,form);return;
      }
      if(['export','print'].includes(action)){

        const result=await fetch('/desktop/pdf/render',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({html:documentPreviewHtml(type,form,items)})}).then(r=>r.json());
        if(result.error)throw Error(result.error);
        const api=window.pywebview?.api;if(!api)throw Error('Die Desktop-Verbindung ist noch nicht bereit.');
        const output=action==='print'?await api.print_pdf(result.data):await api.save_pdf_files([{name:(String(form.number.value||state.documentNextNumber||type).replace(/[\\/:*?"<>|]/g,'_'))+'.pdf',data:result.data}]);
        if(output.error)throw Error(output.error);return;
      }
      if(readonly)return;
      if(action==='add')items.push(emptyItem(effectiveDefaultTaxRate));
      if(action==='discount'){const item=emptyItem(effectiveDefaultTaxRate);Object.assign(item,{is_discount:1,description:'Rabatt',quantity:1,unit_price:0});items.push(item);}
      if(action==='duplicate'){const item={...items[selected]};delete item.id;delete item.source_order_item_id;items.splice(selected+1,0,item);}
      if(action==='remove'){items.splice(selected,1);if(!items.length)items.push(emptyItem(effectiveDefaultTaxRate));}
      if(action==='up'&&selected>0)[items[selected-1],items[selected]]=[items[selected],items[selected-1]];
      if(action==='down'&&selected<items.length-1)[items[selected+1],items[selected]]=[items[selected],items[selected+1]];
      if(['intro','conditions','footer'].includes(action)){
        const data=await api(`/api/v1/document-defaults?doc_type=${encodeURIComponent(type)}&company_id=${encodeURIComponent(form.company_id.value||'')}&language=${encodeURIComponent(documentLanguage(form))}`);
        const fields=action==='intro'?['intro_text']:action==='footer'?['footer_text']:['payment_text','skonto_text','delivery_terms'];
        for(const name of fields)if(form[name]){form[name].value=data.defaults?.[name]||'';form[name].dispatchEvent(new Event('input',{bubbles:true}));}
        if(action==='conditions'&&form.override_conditions){form.override_conditions.checked=false;form.override_conditions.dispatchEvent(new Event('change',{bubbles:true}));}
      }
      renderItems();form.dispatchEvent(new Event('input',{bubbles:true}));window.MyOfficeTabChild?.changed();
    }};
  }
  function documentUnitOptionsHtml(selected){
    const units=mergeUnits((Array.isArray(state.units)&&state.units.length)?state.units:(state.cache.units||[])); const selectedText=String(selected||'').trim(); let matched=false;
    // Ohne Code heisst die Einheit "keine Einheit" - nicht "Einheit". Sonst
    // stehen zweimal derselbe Eintrag im Dropdown (Code "" und Code "unit").
    const options=units.map(u=>{ const value=String(u.code||u.symbol||'').trim(); const symbol=String(u.symbol||u.code||value).trim(); const name=String(u.name||'').trim(); const label=value ? (symbol || value) : (name || 'Ohne Einheit'); const isSelected=(selectedText===''&&value==='')||(selectedText&&(selectedText===value||selectedText===symbol||selectedText===name)); if(isSelected)matched=true; return `<option value="${escapeHtml(value)}" title="${escapeHtml([symbol,name].filter(Boolean).join(' · '))}" ${isSelected?'selected':''}>${escapeHtml(label||value)}</option>`; }).join('');
    if(selectedText&&!matched) return `<option value="${escapeHtml(selectedText)}" selected>${escapeHtml(selectedText)}</option>`+options; return options;
  }
  function documentTaxOptionsHtml(selected){
    const taxes=(state.cache.taxes||[]).filter(t=>t.active!==false&&t.active!==0); const selectedText=String(selected??'').trim(); const selectedNumber=Number(String(selectedText).replace(',','.')); let matched=false;
    const options=taxes.map(t=>{ const rate=Number(t.rate??t.tax_rate??0); const isSelected=selectedText!==''&&!Number.isNaN(selectedNumber)&&Math.abs(rate-selectedNumber)<0.0001; if(isSelected)matched=true; return `<option value="${escapeHtml(rate)}" ${isSelected?'selected':''}>${escapeHtml(rate.toLocaleString('de-DE'))} %</option>`; }).join('');
    const fallback=`<option value="0" ${selectedText===''||selectedText==='0'?'selected':''}>0 %</option><option value="7" ${selectedText==='7'?'selected':''}>7 %</option><option value="19" ${selectedText==='19'?'selected':''}>19 %</option>`;
    if(taxes.length){ if(selectedText&&!matched)return `<option value="${escapeHtml(selectedText)}" selected>${escapeHtml(selectedText)} %</option>`+options; return options; } return fallback;
  }
  // Gesamtbetrag einer Position inklusive Steuer. Wird nur angezeigt - die
  // verbindliche Rechnung macht weiterhin der Server. Das Minuszeichen steht
  // bei einem Rabatt wie beim Einzelpreis vor der Zahl.
  function lineGross(item){
    const net=toNum(item.quantity,0)*toNum(item.unit_price,0);
    const rate=state.documentTaxExempt?0:toNum(item.tax_rate,0);
    return net*(1+rate/100);
  }
  function lineGrossHtml(item){ return `<div class="item-line-gross-field"><output class="item-line-gross" aria-label="Gesamtpreis der Position inklusive Steuer">${escapeHtml(fmtMoney(lineGross(item)))}</output></div>`; }
  // Nach jeder Aenderung neu eintragen - sonst zeigt die Spalte einen
  // Betrag, der nicht mehr zum Beleg gehoert.
  function refreshLineGross(items){
    document.querySelectorAll('#documentItems .item-row').forEach(row=>{
      const out=row.querySelector('.item-line-gross');
      const item=items[Number(row.dataset.idx)];
      if(out&&item) out.textContent=fmtMoney(lineGross(item));
    });
  }
  function itemRowHtml(item,idx,readonly,type='Rechnung'){
    const nonFinancial=isNonFinancialDocument(type); const credit=isCreditDocument(type); const docTaxExempt=state.documentTaxExempt||Boolean(item.__forceNoTax);
    delete item.__forceNoTax;
    const isDiscount=Boolean(item.is_discount)&&!nonFinancial&&!credit;
    const freePosition=!String(item.product_id??'').trim();
    const rowClass=(freePosition?' free-position':'')+(isDiscount?' is-discount':'');
    const descriptionField=(placeholder)=>freePosition
      ? `<textarea name="description" class="item-description" rows="2" placeholder="${escapeHtml(placeholder)}" ${readonly?'readonly':''}>${escapeHtml(item.description)}</textarea>`
      : `<input name="description" class="item-description" placeholder="${escapeHtml(placeholder)}" value="${escapeHtml(item.description)}" ${readonly?'disabled':''}>`;
    const discountEntry=nonFinancial||credit?'':`<option value="${DISCOUNT_OPTION}" ${isDiscount?'selected':''}>Rabatt</option>`;
    // Produktauswahl als echtes select: renderItems() haengt input-Listener an
    // name="product_id" und traegt Artikelnummer, Beschreibung, Einheit, Preis
    // und Steuer ein. "Rabatt" steht direkt neben "Freie Position", vor den
    // Artikeln. Die Smart-Select-Variante ist nicht ausgeliefert.
    const productSelectValue=String(item.product_id??'');
    const selectedProduct=(Array.isArray(state.products)?state.products:[]).find(p=>String(p.id)===productSelectValue);
    const theoreticalAvailable=toNum(selectedProduct?.theoretical_stock,0);
    const physicalAvailable=toNum(selectedProduct?.available_stock, toNum(selectedProduct?.stock,0)-toNum(selectedProduct?.reserved,0));
    const theoreticalOption=type==='Lieferschein'&&selectedProduct&&Number(selectedProduct.has_bom||0)
      ? `<label class="theoretical-stock-option${item.use_theoretical_stock?' active':''}"><input type="checkbox" name="use_theoretical_stock" ${item.use_theoretical_stock?'checked':''} ${readonly?'disabled':''}><span><b>Theoretischen Bestand verwenden</b><small>Physisch verfügbar: ${escapeHtml(physicalAvailable.toLocaleString('de-DE'))} · aus Einzelteilen herstellbar: ${escapeHtml(theoreticalAvailable.toLocaleString('de-DE',{maximumFractionDigits:3}))}</small></span></label>`
      : '';
    const productOptions=`<option value="">Freie Position</option>`+discountEntry+(Array.isArray(state.products)?state.products:[]).filter(p=>p.status==='active'||!p.status||String(item.product_id||'')===String(p.id)).map(p=>`<option value="${p.id}"${productSelectValue===String(p.id)?' selected':''}>${escapeHtml(p.sku)} · ${escapeHtml(p.name)}${Number(p.is_service||0)?' · Dienstleistung':''}</option>`).join('');
    const productSelectConfig={
      options:[ {id:'',label:'Freie Position'}, ...productOptions, ...(nonFinancial||credit?[]:[{id:DISCOUNT_OPTION,label:'Rabatt'}]), ...((nonFinancial||credit||!item.product_id)?[]:[])],
      value:item.product_id||'',
      displayField:'label',
      valueField:'id',
      placeholder:'Produkt auswählen',
      searchPlaceholder:'Artikelnummer, Name…',
      addLabel: 'Neuen Artikel anlegen',
      onCreateNew: async()=>{
        const form=$('documentForm');
        const saved=await openRecordWindow('product',null,form,form.querySelector(`.item-row[data-idx="${idx}"] select[name=product_id]`));
        return saved?{id:saved.id,label:(state.products.find(p=>String(p.id)===String(saved.id))||{}).name||''}:null;
      },
      readonly,
      onSelect: (opt)=>{
        if(opt.id===DISCOUNT_OPTION){
          items[idx].is_discount=1;
          items[idx].product_id=null;
          items[idx].article_number='';
          items[idx].description=items[idx].description||'Rabatt';
          items[idx].unit='Stk.';
          items[idx].quantity=1;
          items[idx].price_origin='';
          items[idx].tax_rate=state.documentTaxExempt?0:effectiveDefaultTaxRate;
          if(!items[idx].unit_price) items[idx].unit_price=0;
          renderItems();
          return;
        }
        if(opt.id){ items[idx].product_id=opt.id; items[idx].is_discount=0; onProductSelected(idx,opt.id); renderItems(); }
        else { items[idx].product_id=''; items[idx].is_discount=0; renderItems(); }
      },
    };
    if(nonFinancial){ const productLocked=readonly||Boolean(item.source_order_item_id); return `<div class="item-row nonfinancial${type==='Auftragsbestätigung'?' confirmation-prices':''}${rowClass}" data-idx="${idx}"><select name="product_id" class="item-product" aria-label="Produkt" ${productLocked?'disabled':''}>${productOptions}</select>${descriptionField('Beschreibung')}<input name="quantity" class="item-quantity" type="number" min="0" step="any" value="${escapeHtml(item.quantity)}" ${readonly?'disabled':''}>${type==='Auftragsbestätigung'?`<div class="item-price-field"><input name="unit_price" class="item-price" inputmode="decimal" aria-label="AB-Einzelpreis netto" title="Individueller Nettopreis für diese AB je ${escapeHtml(item.unit||'Einheit')}. Der Artikelstamm bleibt unverändert." value="${escapeHtml(fmtMoneyInput(toNum(item.unit_price,0)))}" ${readonly?'disabled':''}><span class="item-price-currency" aria-hidden="true">€</span></div><select name="tax_rate" class="item-tax" aria-label="Mehrwertsteuer" ${readonly?'disabled':''}>${documentTaxOptionsHtml(item.tax_rate??0)}</select>`:''}<button type="button" class="button danger removeItem" ${readonly?'disabled':''}>×</button>${theoreticalOption}</div>`; }
    const unitOptions=documentUnitOptionsHtml(item.unit); const taxOptions=documentTaxOptionsHtml(item.tax_rate);
    if(credit){ const lineTotal=toNum(item.quantity,0)*toNum(item.unit_price,0); const taxSelectHtml=state.documentTaxExempt?'':`<select name="tax_rate" class="item-tax" ${readonly?'disabled':''}>${taxOptions}</select>`; return `<div class="item-row credit${docTaxExempt?' no-tax':''}" data-idx="${idx}"><input name="description" class="item-description" placeholder="Korrekturposition" value="${escapeHtml(item.description)}" ${readonly?'disabled':''}><input name="quantity" class="item-quantity" type="number" min="0" step="any" value="${escapeHtml(item.quantity)}" ${readonly?'disabled':''}><select name="unit" class="item-unit" aria-label="Einheit" ${readonly?'disabled':''}>${unitOptions}</select><div class="item-price-field"><input name="line_total" class="item-line-total" inputmode="decimal" title="Nettobetrag der Korrekturposition. Ein negativer Betrag mindert nicht, sondern erhöht den offenen Betrag der Rechnung." value="${escapeHtml(fmtMoneyInput(lineTotal))}" ${readonly?'disabled':''}><span class="item-price-currency" aria-hidden="true">€</span></div>${taxSelectHtml}${lineGrossHtml(item)}<button type="button" class="button danger removeItem" ${readonly?'disabled':''}>×</button></div>`; }
    const taxSelectHtml=state.documentTaxExempt?'':`<select name="tax_rate" class="item-tax" ${readonly?'disabled':''}>${taxOptions}</select>`;
    const originBadge=priceOriginBadgeHtml(item,item.price_origin);
    const priceTitle=isDiscount?' title="Rabattbetrag. Der Beleg wird um diesen Betrag gemindert; das Minuszeichen steht nur zur Anzeige."':'';
    const priceSign=isDiscount?'<span class="item-price-sign" aria-hidden="true">&minus;</span>':'';
    return `<div class="item-row${rowClass}${docTaxExempt?' no-tax':''}" data-idx="${idx}"><select name="product_id" class="item-product" aria-label="Produkt" ${readonly?'disabled':''}>${productOptions}</select>${descriptionField(isDiscount?'Rabattart':'Beschreibung')}<input name="quantity" class="item-quantity" type="number" min="0" step="any" value="${escapeHtml(item.quantity)}" ${readonly?'disabled':''}><select name="unit" class="item-unit" aria-label="Einheit" ${readonly?'disabled':''}>${unitOptions}</select><div class="item-price-field${originBadge?' has-origin':''}${isDiscount?' has-sign':''}">${originBadge}${priceSign}<input name="unit_price" class="item-price" inputmode="decimal"${priceTitle} value="${escapeHtml(fmtMoneyInput(isDiscount?Math.abs(toNum(item.unit_price,0)):toNum(item.unit_price,0)))}" ${readonly?'disabled':''}><span class="item-price-currency" aria-hidden="true">€</span></div>${taxSelectHtml}${lineGrossHtml(item)}<button type="button" class="button danger removeItem" ${readonly?'disabled':''}>×</button></div>`;
  }
  function updateTotals(items,form){
    // Vor allem anderen: die Gesamt-Spalte mitziehen, sonst zeigt sie nach
    // einer Aenderung einen Betrag, der nicht mehr zum Beleg gehoert.
    refreshLineGross(items);
    const box=$('documentTotals'); if(!box){ updateDocumentPreview(form?.dataset?.docType,items,form); return; }
    if(form.dataset.docType==='Mahnung'){
      box.innerHTML=reminderTotalsHtml(form);
      updateDocumentPreview('Mahnung',items,form);
      return;
    }
    const totals=documentTotalsFor(items,form);
    const net=totals.net;
    const tax=totals.tax;
    const gross=totals.gross;
    const taxes=totals.taxGroups;
    if(isCreditDocument(form.dataset.docType)){
      const taxRows=state.documentTaxExempt?'':taxes.map(({rate,amount})=>`<div><b>${rate===0?'Steuerfrei / 0 %':`Umsatzsteuer ${String(rate).replace('.',',')} %`}</b><span>${fmtMoney(amount)}</span></div>`).join('');
      // Eine negative Korrekturposition erhoeht den offenen Betrag der
      // Rechnung - dann ist es keine Minderung mehr und heisst auch nicht so.
      const netLabel=net<0?'Nettoerhöhung':'Nettominderung';
      const grandLabel=gross<0?'Korrekturerhöhung':'Korrekturbetrag';
      box.innerHTML=`<div><b>${netLabel}</b><span>${fmtMoney(net)}</span></div>${taxRows}<div class="totals-grand"><b>${grandLabel}</b><span>${fmtMoney(gross)}</span></div>`;
      updateDocumentPreview(form?.dataset?.docType,items,form);
      return;
    }
    const taxTotalHtml=state.documentTaxExempt?'':'<div><b>Steuer</b><span>'+fmtMoney(tax)+'</span></div>';
    box.innerHTML=`<div><b>Netto</b><span>${fmtMoney(totals.net)}</span></div>${taxTotalHtml}<div><b>Gesamt</b><span>${fmtMoney(gross)}</span></div>`;
    updateDocumentPreview(form?.dataset?.docType,items,form);
  }
  async function saveDocument(type,documentId,form,items,finalize,doc=null,actionButton=null,printAfter=false){
    if(!form) return;
    if(form.__documentSaveBusy){
      setDocumentEditorFeedback(form,'Speichern läuft bereits. Bitte kurz warten.','loading');
      return;
    }
    const printWindow=printAfter?window.open('','_blank'):null;
    if(printAfter&&printWindow){
      printWindow.document.write('<!doctype html><html lang="de"><head><meta charset="utf-8"><title>Druck wird vorbereitet</title></head><body style="font-family:system-ui;padding:32px">Druckansicht wird vorbereitet …</body></html>');
      printWindow.document.close();
    }else if(printAfter){
      toast('Das Druckfenster wurde vom Browser blockiert. Der Beleg wird trotzdem abgeschlossen.',true);
    }
    const currentDoc=form.__documentData || doc || {};
    const effectiveDocumentId=Number(form.dataset.documentId || documentId || currentDoc.id || 0) || null;
    const nonFinancial=isNonFinancialDocument(type);
    const credit=isCreditDocument(type);
    const noPaymentTerms=type==='Lieferschein'||credit;
    const cleanItems=items.map(i=>({product_id:(credit||i.is_discount)?null:(i.product_id||null),article_number:(credit||i.is_discount)?'':(i.article_number||''),description:i.description||'',quantity:toNum(i.quantity,0),unit:i.unit||'Stk.',unit_price:i.is_discount?-Math.abs(toNum(i.unit_price,0)):toNum(i.unit_price,0),tax_rate:toNum(i.tax_rate,0),source_order_item_id:credit?null:(i.source_order_item_id||null),is_discount:i.is_discount?1:0,use_theoretical_stock:type==='Lieferschein'&&i.use_theoretical_stock?1:0})).filter(i=>i.description||i.product_id||i.source_order_item_id);
    const address=form.recipient_address_id.value||null;
    const manualNumber=String(form.number?.value||'').trim();
    const manualNumberEnabled=Boolean(manualNumber);
    const showBillingAddress=Boolean(form.show_billing_address?.checked);
    const showDeliveryAddress=Boolean(form.show_delivery_address?.checked);
    const showBuyerAddress=Boolean(form.show_buyer_address?.checked);
    const billingAddressId=showBillingAddress ? (nonFinancial ? (form.billing_address_id?.value||null) : address) : null;
    const deliveryAddressId=showDeliveryAddress ? (nonFinancial ? address : (form.delivery_address_id?.value||null)) : null;
    const buyerAddressId=showBuyerAddress ? (form.buyer_address_id?.value||null) : null;
    const payload={doc_type:type,number:(manualNumberEnabled||effectiveDocumentId)?manualNumber:'',auto_number:!manualNumberEnabled&&!effectiveDocumentId,company_id:form.company_id.value||null,recipient_address_id:address,billing_address_id:billingAddressId,delivery_address_id:deliveryAddressId,buyer_address_id:buyerAddressId,billing_address_extra:form.billing_address_extra?.value||'',delivery_address_extra:form.delivery_address_extra?.value||'',buyer_address_extra:form.buyer_address_extra?.value||'',delivery_id:currentDoc.delivery_id||null,order_id:form.order_id?.value||currentDoc.order_id||null,source_document_id:(type==='Rechnung'&&form.__invoiceSourceChanged?(form.manual_source_document_id?.value||null):(currentDoc.source_document_id||null)),manual_invoice_source_override: Boolean(type==='Rechnung'&&form.__invoiceSourceChanged),created_at:form.created_at.value||today(),payment_days:type==='Auftragsbestätigung'?toNum(form.payment_days?.value,0):undefined,due_date:noPaymentTerms||type==='Auftragsbestätigung'?null:(form.due_date?.value||null),discount_percent:(nonFinancial||credit)?0:toNum(form.discount_percent?.value,0),cash_discount_percent:noPaymentTerms?0:toNum(form.cash_discount_percent?.value,0),cash_discount_days:noPaymentTerms?0:(type==='Auftragsbestätigung'?toNum(form.cash_discount_days?.value,0):String(daysBetweenIso(form.created_at.value||today(),form.cash_discount_date?.value||''))),rv_override_due_date:Boolean(form.override_due_date?.checked),rv_override_discount:Boolean(form.override_discount?.checked),rv_override_conditions:type==='Auftragsbestätigung'?Boolean(form.override_conditions?.checked):false,rv_override_delivery_date:type==='Auftragsbestätigung'?Boolean(form.rv_override_delivery_date?.checked):false,rv_delivery_date:type==='Auftragsbestätigung'?(form.rv_delivery_date?.value||''):null,intro_text:form.intro_text.value||'',payment_text:noPaymentTerms?'':(form.payment_text?.value||''),skonto_text:noPaymentTerms?'':(form.skonto_text?.value||''),delivery_terms:form.delivery_terms?.value||'',additional_info:form.additional_info?.value||'',footer_text:form.footer_text.value||'',customer_reference:form.customer_reference?.value?.trim()||'',company_contact_id:form.company_contact_id?.value||null,document_contact_user_id:form.document_contact_user_id?.value||null,document_contact_changed:Boolean(form.override_document_contact?.checked),document_contact_override:Boolean(form.override_document_contact?.checked),show_user_contact:form.show_user_contact?.checked!==false,show_customer_number:form.show_customer_number?.checked!==false,show_billing_address:showBillingAddress,show_delivery_address:showDeliveryAddress,show_buyer_address:showBuyerAddress,billing_address_text:form.billing_address_text?.value||'',delivery_address_text:form.delivery_address_text?.value||'',buyer_address_text:form.buyer_address_text?.value||'',billing_address_text_enabled:Boolean(String(form.billing_address_text?.value||'').trim()),delivery_address_text_enabled:Boolean(String(form.delivery_address_text?.value||'').trim()),buyer_address_text_enabled:Boolean(String(form.buyer_address_text?.value||'').trim()),confirm_zero_source_prices:Boolean(form.confirm_zero_source_prices?.checked),conditions_override:Boolean(form.override_conditions?.checked),allow_stock_shortfall:type==='Lieferschein'&&Boolean(form.allow_stock_shortfall?.checked),tax_exempt:form.tax_exempt?Boolean(form.tax_exempt.checked):Boolean(state.documentTaxExempt),items:cleanItems,finalize};
    payload.language=documentLanguage(form);
    payload.is_proforma=type==='Rechnung'&&Boolean(form.is_proforma?.checked);
    payload.recipient_vat_id=type==='Rechnung'?String(form.recipient_vat_id?.value||'').trim():'';
    const buttons=Array.from(new Set([actionButton,$('saveDraft'),$('finalizeDoc'),$('finalizeAndPrintDoc'),null].filter(Boolean)));
    const originalButtonLabels = new Map(buttons.map(btn => [btn, String(btn.textContent || '').replace(/^[•✓×↩↗⎙▣✎＋⇪⇧]\s*/, '').trim() || btn.textContent || 'Aktion']));
    form.__documentSaveBusy=true;
    setDocumentEditorFeedback(form, finalize ? 'Beleg wird gespeichert und abgeschlossen ...' : 'Entwurf wird gespeichert ...', 'loading');
    buttons.forEach(btn=>{btn.disabled=true; btn.setAttribute('aria-busy','true');});
    if(actionButton) setModalActionButtonLabel(actionButton, finalize ? 'Schließe ab ...' : 'Speichere ...');
    try{
      const data=effectiveDocumentId?await api(`/api/v1/documents/${effectiveDocumentId}`,{method:'PUT',body:JSON.stringify(payload)}):await api('/api/v1/documents',{method:'POST',body:JSON.stringify(payload)});
      const saved=data.document||{};
      if(saved.id) form.dataset.documentId=String(saved.id);
      form.__documentData=Object.assign({}, currentDoc, saved);
      if(saved.number && form.number) form.number.value=saved.number;
      const statusField=form.querySelector('[data-document-status]');
      if(statusField) statusField.value=saved.status||'Entwurf';
      modalTitle.textContent=`${documentEditorTitle(type,saved)}${saved.number?' · '+saved.number:''}`;
      updateDocumentPreview(type,items,form);
      // Entwurf und abgeschlossener Beleg verhalten sich gleich: das
      // Belegfenster geht zu, danach aktualisieren alle Tabellen einmal direkt.
      const message=finalize ? `${documentDisplayTitle(type)} abgeschlossen.` : documentSaveSuccessMessage(type,saved);
      const finalMessage=message;
      setDocumentEditorFeedback(form,finalMessage,'success');
      if(!window.MyOfficeTabChild?.committed(saved,finalize))closeModal();
      toast(finalMessage);
      await refreshAllDocumentTables();
      if(printAfter&&finalize&&saved.id){
        if(!printWindow)return;
        try{
          const row={kind:'document',id:saved.id,doc_type:type,number:saved.number||''};
          const html=await printCenterPreviewFor(row);
          openCombinedBrowserPrint(printWindow,[row],[{html}],{singleCopy:true});
        }catch(printError){
          try{printWindow.close();}catch{}
          toast(`Beleg wurde abgeschlossen, aber die Druckansicht konnte nicht geöffnet werden: ${printError?.message||String(printError)}`,true);
        }
      }
    }catch(err){
      if(printWindow){try{printWindow.close();}catch{}}
      const message=err.message||String(err);
      setDocumentEditorFeedback(form,message,'error');
      toast(message,true);
    }finally{
      form.__documentSaveBusy=false;
      buttons.forEach(btn=>{btn.disabled=false; btn.removeAttribute('aria-busy'); const label=originalButtonLabels.get(btn); if(label) setModalActionButtonLabel(btn,label);});
    }
  }
  function openPaymentDialog(invoice, refund=false){
    if(!invoice?.id)return;
    const max=refund?toNum(invoice.customer_credit_amount,0):toNum(invoice.open_amount,0);
    const title=refund?'Rückzahlung buchen':'Zahlung buchen';
    openModal(title,`<form id="paymentForm" class="form-grid"><div class="info-box"><b>${escapeHtml(invoice.number||'Rechnung')}</b><span>${refund?'Verfügbares Kundenguthaben':'Offener Betrag'}: ${fmtMoney(max)}</span></div><div class="grid-2"><label>Betrag<div class="money-input"><input name="amount" inputmode="decimal" value="${escapeHtml(fmtMoneyInput(max))}" required><span>€</span></div></label><label>Datum<input name="paid_at" type="date" value="${today()}" required></label></div><div class="grid-2"><label>Zahlungsart<select name="payment_method"><option>Banküberweisung</option><option>Bar</option><option>Karte</option><option>Sonstige</option></select></label><label>Referenz<input name="reference" placeholder="z. B. Kontoauszug / Buchungsreferenz"></label></div><label>Notiz<textarea name="note"></textarea></label><div class="modal-actions"><button type="button" class="button" id="cancelModal">Abbrechen</button><button class="button primary">${title}</button></div></form>`);
    $('cancelModal').onclick=closeModal;
    $('paymentForm').onsubmit=async ev=>{
      ev.preventDefault(); const payload=Object.fromEntries(new FormData(ev.target).entries()); payload.amount=toNum(payload.amount,0);
      if(payload.amount<=0||payload.amount>max+0.005)return toast(`Der Betrag muss zwischen 0,01 € und ${fmtMoney(max)} liegen.`,true);
      try{
        const endpoint=refund?`/api/v1/documents/${invoice.id}/refunds`:`/api/v1/documents/${invoice.id}/payments`;
        await api(endpoint,{method:'POST',body:JSON.stringify(payload)}); closeModal();
        await Promise.allSettled([loadInvoices(),loadCredits(),loadCreditInvoiceSources(),loadReminders(),loadDashboard()]); renderActiveTab();
        toast(refund?'Rückzahlung gebucht.':'Zahlung gebucht.');
      }catch(err){toast(err.message,true);}
    };
  }

  async function createInvoiceFromDelivery(delivery){
    if(!delivery?.id||delivery.doc_type!=='Lieferschein') return toast('Bitte einen abrechenbaren Lieferschein auswählen.',true);
    try{
      const data=await api('/api/v1/documents/from-delivery-note',{method:'POST',body:JSON.stringify({document_id:delivery.id})});
      delete state.selected.invoiceDeliveryCandidates;
      await loadInvoices();
      renderActiveTab();
      await openDocumentEditor('Rechnung',data.document.id);
    }catch(err){toast(err.message,true);}
  }
  async function creditFromSelectedInvoice(rows){ const row=rows.find(r=>String(r.id)===String(state.selected.invoices)); if(!row||row.doc_type!=='Rechnung') return toast('Bitte eine Rechnung auswählen.',true); try{ const data=await api(`/api/v1/invoices/${row.id}/credit`,{method:'POST',body:'{}'}); await Promise.allSettled([loadCredits(),loadCreditInvoiceSources()]); await openDocumentEditor('Gutschrift',data.document.id); }catch(err){toast(err.message,true);} }
  async function chooseCreditInvoice(){
    try{await loadCreditInvoiceSources();}catch(error){return toast(error.message,true);}
    const invoices=state.cache.creditInvoiceSources||[];
    const dialog=document.createElement('dialog');dialog.className='workflow-dialog';
    const heading=document.createElement('h2');heading.textContent='Gutschrift aus Rechnung';
    const hint=document.createElement('p');hint.textContent='Abgeschlossene Rechnungen aller Kunden, auch bereits bezahlte. Vollständig gutgeschriebene Rechnungen sind nicht erneut auswählbar.';
    const search=document.createElement('input');search.type='search';search.placeholder='Nummer oder Kunde suchen';search.setAttribute('aria-label','Rechnung suchen');
    const label=document.createElement('label');label.textContent='Rechnung';const select=document.createElement('select');select.setAttribute('aria-label','Rechnung für Gutschrift');label.append(select);
    const actions=document.createElement('div');actions.className='actions';const cancel=document.createElement('button');cancel.type='button';cancel.className='button';cancel.textContent='Abbrechen';cancel.onclick=()=>dialog.close();
    const create=document.createElement('button');create.type='button';create.className='button primary';create.textContent='Gutschrift erstellen';create.onclick=()=>{const invoice=invoices.find(row=>String(row.id)===select.value);if(invoice){dialog.close();void createCreditFromInvoice(invoice);}};
    function render(){const selected=select.value;select.replaceChildren();for(const invoice of invoices.filter(row=>(row.number+' '+row.company).toLocaleLowerCase('de').includes(search.value.toLocaleLowerCase('de')))){const option=document.createElement('option');option.value=String(invoice.id);option.disabled=toNum(invoice.creditable_amount,0)<=.005;option.textContent=[invoice.number,invoice.company,fmtMoney(invoice.creditable_amount),option.disabled?'vollständig gutgeschrieben':''].filter(Boolean).join(' · ');select.append(option);}const usable=[...select.options].filter(option=>!option.disabled);select.value=usable.some(option=>option.value===selected)?selected:(usable[0]?.value||'');create.disabled=!select.value;}
    search.oninput=render;actions.append(cancel,create);dialog.append(heading,hint,search,label,actions);dialog.onclose=()=>dialog.remove();document.body.append(dialog);render();dialog.showModal();search.focus();
  }
  async function createCreditFromInvoice(invoice){
    if(!invoice?.id) return toast('Bitte eine Rechnung auswählen.', true);
    if(toNum(invoice.creditable_amount,0)<=0) return toast('Diese Rechnung wurde bereits vollständig gutgeschrieben.', true);
    try{
      const data=await api(`/api/v1/invoices/${invoice.id}/credit`,{method:'POST',body:'{}'});
      delete state.selected.creditInvoiceCandidates;
      await Promise.allSettled([loadCredits(),loadCreditInvoiceSources()]); renderActiveTab(); await openDocumentEditor('Gutschrift',data.document.id);
    }catch(err){ toast(err.message || String(err), true); }
  }
  async function reminderFromSelectedInvoice(rows, selectionKey='invoices'){ const row=rows.find(r=>String(r.id)===String(state.selected[selectionKey])); if(!row||row.doc_type!=='Rechnung') return toast('Bitte eine Rechnung auswählen.',true); try{ const data=await api(`/api/v1/invoices/${row.id}/reminder`,{method:'POST',body:'{}'}); await loadReminders(); await openDocumentEditor('Mahnung',data.document.id); }catch(err){toast(err.message,true);} }
  async function unarchiveSelected(rows){ const row=rows.find(r=>String(r.id)===String(state.selected.archive)); if(!row) return toast('Bitte einen Archivbeleg auswählen.',true); try{ await api(`/api/v1/documents/${row.id}/unarchive`,{method:'POST',body:'{}'}); await loadArchive(); renderActiveTab(); toast('Beleg wurde aus dem Archiv genommen.'); }catch(err){toast(err.message,true);} }
  function openStockBooking(){
    const products=(Array.isArray(state.products)&&state.products.length)?state.products:(state.cache.products||[]);
    const movementOptions=[has('stock.receive')?'<option value="Wareneingang">Wareneingang</option>':'',has('stock.adjust')?'<option value="Korrektur">Korrektur</option>':''].join('');
    if(!movementOptions)return toast('Für Lagerbuchungen fehlt die Berechtigung.',true);
    const activeProducts=products.filter(p=>p.status==='active'||!p.status);
    openModal('Lagerbuchung', `<form id="stockForm" class="form-grid"><label>Produkt<select name="product_id">${activeProducts.map(p=>`<option value="${p.id}">${escapeHtml(p.sku)} · ${escapeHtml(p.name)}</option>`).join('')}</select></label><div class="grid-4 stock-booking-grid"><label>Typ<select name="movement_type">${movementOptions}</select></label><label>Menge<input name="quantity" type="number" step="any" required></label><label id="stockUnitCostLabel">Einkaufspreis je Einheit<div class="money-input"><input name="unit_cost" inputmode="decimal"><span>€</span></div></label><label>Referenz<input name="reference"></label></div><label id="stockCorrectionDirectionLabel" class="hidden">Bestandskorrektur<select name="correction_direction"><option value="in">Einbuchen (+)</option><option value="out">Ausbuchen (−)</option></select></label><small id="stockCorrectionHint" class="hidden">Beim Ausbuchen wird die angegebene Menge vom verfügbaren Bestand abgezogen. Negative Lagerbestände und das Unterschreiten reservierter Mengen sind nicht zulässig.</small><label>Notiz<textarea name="note"></textarea></label><div class="modal-actions"><button type="button" class="button" id="cancelModal">Abbrechen</button><button type="button" class="button primary" id="confirmStockBooking">Speichern</button></div></form>`);
    const form=$('stockForm'); $('cancelModal').onclick=closeModal;
    const unitCostLabel=$('stockUnitCostLabel');
    const fillUnitCost=()=>{const product=activeProducts.find(p=>String(p.id)===String(form.product_id.value));if(form.unit_cost)form.unit_cost.value=fmtMoneyInput(product?.purchase_price||0);};
    const applyQuantityRule=()=>{const q=form.quantity;const receipt=form.movement_type.value==='Wareneingang';q.removeAttribute('min');q.placeholder=receipt?'Menge (positiv)':'Menge (z. B. 5 oder -5)';$('stockCorrectionDirectionLabel')?.classList.toggle('hidden',receipt);$('stockCorrectionHint')?.classList.toggle('hidden',receipt);if(receipt){unitCostLabel?.classList.remove('hidden');form.unit_cost.disabled=false;}else{unitCostLabel?.classList.add('hidden');form.unit_cost.disabled=true;}};
    form.product_id.addEventListener('change',fillUnitCost);form.movement_type.addEventListener('change',()=>{applyQuantityRule();if(form.movement_type.value==='Wareneingang')fillUnitCost();});fillUnitCost();applyQuantityRule();
    const saveStockBooking=async ev=>{ ev?.preventDefault?.(); if(!form.reportValidity())return; const payload=Object.fromEntries(new FormData(form).entries()); const amount=toNum(payload.quantity); if(!Number.isFinite(amount)||amount===0)return toast('Bitte eine Menge ungleich 0 eingeben.',true); if(payload.movement_type==='Wareneingang'&&amount<0)return toast('Ein Wareneingang benötigt eine positive Menge.',true); payload.quantity=payload.movement_type==='Korrektur'?((payload.correction_direction==='out'||amount<0)?-Math.abs(amount):Math.abs(amount)):amount; delete payload.correction_direction; if(payload.unit_cost!==undefined)payload.unit_cost=toNum(payload.unit_cost); try{ await api('/api/v1/stock/book',{method:'POST',body:JSON.stringify(payload)}); closeModal(); await Promise.allSettled([loadStock(),loadProducts(),loadStockMovements(),canViewFinance()?loadFinance():Promise.resolve()]); renderActiveTab(); toast('Lagerbuchung gespeichert.'); }catch(err){toast(err.message||String(err),true);} };
    form.addEventListener('submit',saveStockBooking);
    $('confirmStockBooking')?.addEventListener('click',saveStockBooking);
  }

  function openImportAssistant(){
    state.activeTab='importApp';
    globalSearch.value='';
    persistSession();
    renderActiveTab();
    void refreshActiveTab();
  }

  function returnFromImportAssistant(){
    state.activeTab='settings';
    state.settingsSection='appearance';
    persistSession();
    globalSearch.value='';
    renderActiveTab();
    void loadSettingsData().then(()=>renderActiveTab()).catch(err=>toast(err.message,true));
  }

  function importTypeOptionsHtml(selected){
    const schemas=state.importApp.schemas||{};
    const order=['companies','contacts','products','product_bom','units','tax_rates','payment_terms','orders','order_items','stock_movements','documents','document_items','generic'];
    const keys=order.filter(k=>schemas[k]).concat(Object.keys(schemas).filter(k=>!order.includes(k)));
    return keys.map(key=>`<option value="${escapeHtml(key)}" ${key===selected?'selected':''}>${escapeHtml(schemas[key]?.label||key)}</option>`).join('');
  }

  function importFieldList(targetType=state.importApp.targetType){
    return (state.importApp.schemas?.[targetType]?.fields || []);
  }

  function importMappingFromDom(){
    const mapping={};
    document.querySelectorAll('[data-import-field]').forEach(row=>{
      const field=row.dataset.importField;
      mapping[field]={
        source: row.querySelector('[data-import-source]')?.value || '',
        fixed: row.querySelector('[data-import-fixed]')?.value || ''
      };
    });
    return mapping;
  }

  function importOptionsFromDom(){
    return {duplicate_mode: $('importDuplicateMode')?.value || state.importApp.duplicateMode || 'skip'};
  }

  function importSummaryCards(summary={}){
    const items=[['Gesamt',summary.total||0],['Bereit',summary.ready||0],['Warnungen',summary.warning||0],['Fehler',summary.error||0],['Neu',summary.new||0],['Update',summary.update||0]];
    return `<div class="import-summary-grid">${items.map(([label,value])=>`<div><b>${escapeHtml(value)}</b><span>${escapeHtml(label)}</span></div>`).join('')}</div>`;
  }

  function importHistoryHtml(){
    const rows=state.importApp.history||[];
    if(!rows.length) return '<div class="empty small-empty">Noch keine Importvorgänge vorhanden.</div>';
    const cols=[['filename','Datei'],['target_label','Typ'],['row_count','Zeilen'],['status','Status'],['stored_rows','Nicht importiert'],['updated_at','Geändert']];
    return renderTable('importHistory', rows, {columns:cols, noColumnMenu:true, localTable:true});
  }

  function importMappingHtml(){
    const app=state.importApp;
    const fields=importFieldList(app.targetType);
    if(!app.batch) return '';
    if(!fields.length) return '<div class="import-mapping-empty">Für diesen Zieltyp gibt es keine feste MyOffice-Zuordnung. Die Daten bleiben in der Import-App-Datenbank gespeichert.</div>';
    const headers=app.headers||[];
    const mapping=app.mapping||{};
    const headerOptions=(selected)=>`<option value="">Nicht zuordnen / Festwert</option>${headers.map(h=>`<option value="${escapeHtml(h)}" ${h===selected?'selected':''}>${escapeHtml(h)}</option>`).join('')}`;
    return `<div class="import-mapping-list">${fields.map(field=>{
      const rule=mapping[field.name]||{};
      return `<div class="import-mapping-row" data-import-field="${escapeHtml(field.name)}"><div><b>${escapeHtml(field.label)}</b>${field.required?'<span class="required-pill">Pflicht</span>':''}<small>${escapeHtml(field.name)}</small></div><label>Quellspalte<select data-import-source>${headerOptions(rule.source||'')}</select></label><label>Festwert / Standard<input data-import-fixed value="${escapeHtml(rule.fixed||field.default||'')}"></label></div>`;
    }).join('')}</div>`;
  }

  function importPreviewHtml(){
    const preview=state.importApp.preview;
    if(!state.importApp.batch) return '<div class="empty small-empty">Nach dem Hochladen erscheint hier die MyOffice-Vorschau.</div>';
    const fields=importFieldList(state.importApp.targetType);
    // Zielfelder kommen mit Praefix "f_", damit ein Feld wie `status` den
    // Zeilenstatus der Vorschau nicht ueberschreibt.
    const cols=[['row_index','Zeile'],['status','Status'],['message','Prüfung']].concat(fields.slice(0,10).map(f=>[`f_${f.name}`,f.label]));
    return `${importSummaryCards(preview?.summary||{})}${renderTable('importPreview', preview?.rows||[], {columns:cols, noColumnMenu:true, localTable:true})}`;
  }

  const IMPORT_FILE_PATTERN = /\.(csv|tsv|txt|xlsx|xlsm)$/i;
  const IMPORT_FILE_ACCEPT = '.csv,.tsv,.txt,.xlsx,.xlsm';

  function applyImportAnalysis(data){
    const app=state.importApp;
    app.batch=data.batch||null;
    app.headers=data.headers||[];
    app.rawRows=data.raw_rows||[];
    app.candidates=data.candidates||[];
    app.mapping=data.mapping||{};
    app.schemas=data.schemas||{};
    app.preview=data.preview||null;
    app.targetType=app.batch?.selected_type || app.batch?.detected_type || 'generic';
    app.duplicateMode='skip';
    app.format=app.batch?.format||'';
    app.sheets=app.batch?.sheets||[];
    app.sheet=app.batch?.sheet||'';
  }

  async function analyzeImportFile(file){
    if(!file) return;
    if(!IMPORT_FILE_PATTERN.test(file.name||'')){
      if(!confirm('Diese Dateiendung wird nicht unterstützt. Erlaubt sind CSV, TSV, TXT, XLSX und XLSM. Trotzdem analysieren?')) return;
    }
    const app=state.importApp;
    const form=new FormData();
    form.append('file', file);
    form.append('has_header', app.headerMode==='auto' ? '' : app.headerMode);
    if(app.sheet) form.append('sheet', app.sheet);
    const data=await api('/api/v1/import/analyze',{method:'POST',body:form});
    applyImportAnalysis(data);
    await loadImportHistory();
    renderActiveTab();
    const kind=app.format==='excel' ? 'Excel-Datei' : 'CSV-Datei';
    toast(`${kind} analysiert. Die Vorschau ist bereit.`);
  }

  // Gleiche Datei mit anderer Ueberschriften- oder Blattwahl erneut einlesen.
  async function reparseImportFile(options={}){
    const app=state.importApp;
    if(!app.batch) return;
    const data=await api('/api/v1/import/reparse',{method:'POST',body:JSON.stringify({batch_id:app.batch.id,has_header:app.headerMode,sheet:app.sheet||''})});
    applyImportAnalysis(data);
    await loadImportHistory();
    renderActiveTab();
    if(!options.silent) toast('Datei neu eingelesen. Spalten und Zuordnung wurden neu bestimmt.');
  }

  function wireImportDropZone(){
    const zones=document.querySelectorAll('[data-import-dropzone]');
    if(!zones.length) return;
    let depth=0;
    const setActive=active=>zones.forEach(zone=>zone.classList.toggle('import-dragover',active));
    const hasFiles=event=>Array.from(event.dataTransfer?.types||[]).includes('Files');
    zones.forEach(zone=>{
      if(zone.dataset.dropWired==='1') return;
      zone.dataset.dropWired='1';
      zone.addEventListener('dragenter',event=>{ if(!hasFiles(event)) return; event.preventDefault(); depth+=1; setActive(true); });
      zone.addEventListener('dragover',event=>{ if(!hasFiles(event)) return; event.preventDefault(); event.dataTransfer.dropEffect='copy'; setActive(true); });
      zone.addEventListener('dragleave',event=>{ if(!hasFiles(event)) return; depth=Math.max(0,depth-1); if(!depth) setActive(false); });
      zone.addEventListener('drop',event=>{
        event.preventDefault();
        depth=0; setActive(false);
        const file=event.dataTransfer?.files?.[0];
        if(file) analyzeImportFile(file).catch(err=>toast(err.message,true));
      });
    });
  }

  async function updateImportPreview(options={}){
    const app=state.importApp;
    const silent=!!options.silent;
    if(!app.batch){ if(!silent) toast('Bitte zuerst eine CSV- oder Excel-Datei auswählen oder ablegen.',true); return; }
    app.mapping=importMappingFromDom();
    app.targetType=$('importTargetType')?.value || app.targetType || 'generic';
    app.duplicateMode=$('importDuplicateMode')?.value || 'skip';
    const data=await api('/api/v1/import/preview',{method:'POST',body:JSON.stringify({batch_id:app.batch.id,target_type:app.targetType,mapping:app.mapping,options:importOptionsFromDom()})});
    app.mapping=data.mapping||app.mapping;
    app.preview=data.preview||null;
    app.schemas=data.schemas||app.schemas;
    renderActiveTab();
    if(!silent) toast('Vorschau neu berechnet.');
  }

  let importPreviewTimer=null;
  function scheduleImportPreviewUpdate(){
    if(!state.importApp.batch) return;
    window.clearTimeout(importPreviewTimer);
    importPreviewTimer=window.setTimeout(()=>updateImportPreview({silent:true}).catch(err=>toast(err.message,true)), 450);
  }

  async function executeImport(){
    const app=state.importApp;
    if(!app.batch) return toast('Bitte zuerst eine CSV- oder Excel-Datei auswählen oder ablegen.',true);
    app.mapping=importMappingFromDom();
    app.targetType=$('importTargetType')?.value || app.targetType || 'generic';
    app.duplicateMode=$('importDuplicateMode')?.value || 'skip';
    const summary=app.preview?.summary||{};
    if((summary.error||0)>0 && !confirm('Die Vorschau enthält fehlerhafte Zeilen. Importierbare Zeilen werden übernommen, fehlerhafte bleiben in der Import-App-Datenbank. Fortfahren?')) return;
    const data=await api('/api/v1/import/execute',{method:'POST',body:JSON.stringify({batch_id:app.batch.id,target_type:app.targetType,mapping:app.mapping,options:importOptionsFromDom()})});
    app.preview=data.preview||app.preview;
    await Promise.allSettled([loadImportHistory(),loadCompanies(),loadProducts(),loadUnits(),loadTaxes()]);
    renderActiveTab();
    const s=data.summary||{};
    toast(`Import abgeschlossen: ${s.imported||0} importiert, ${s.updated||0} aktualisiert, ${s.skipped||0} übersprungen, ${s.errors||0} nicht importiert.`);
  }

  function renderImportApp(){
    const app=state.importApp;
    setRibbonActions([
      {id:'importBackRibbon',label:'Zurück',icon:'bi-arrow-left',wide:true,onClick:returnFromImportAssistant},
      {id:'importPreviewRibbon',label:'Vorschau aktualisieren',icon:'bi-arrow-counterclockwise',wide:true,disabled:!app.batch,onClick:updateImportPreview},
      {id:'importExecuteRibbon',label:'Importieren',icon:'bi-download',wide:true,disabled:!app.batch,onClick:executeImport}
    ], 'Import (CSV/Excel)');
    const candidateText=(app.candidates||[]).length ? (app.candidates||[]).map(c=>`${c.label}: ${Math.round((c.confidence||0)*100)} %`).join(' · ') : 'Noch keine Datei analysiert.';
    const formatLabel=app.format==='excel' ? 'Excel' : 'CSV';
    const headerMode=app.headerMode||'auto';
    const headerModeOptions=[['auto','automatisch erkennen'],['1','erste Zeile ist Überschrift'],['0','jede Zeile ist eine Datenzeile']];
    const sheetSelect=(app.sheets||[]).length>1
      ? `<label>Excel-Arbeitsblatt<select id="importSheet">${app.sheets.map(name=>`<option value="${escapeHtml(name)}" ${name===app.sheet?'selected':''}>${escapeHtml(name)}</option>`).join('')}</select></label>`
      : '';
    const meta=app.batch?`<div class="import-meta"><span>Datei: <b>${escapeHtml(app.batch.filename)}</b></span><span>Format: ${formatLabel}</span>${app.sheet?`<span>Blatt: ${escapeHtml(app.sheet)}</span>`:''}${app.format==='excel'?'':`<span>Kodierung: ${escapeHtml(app.batch.encoding||'')}</span>`}${app.batch.delimiter?`<span>Trenner: ${escapeHtml(app.batch.delimiter)}</span>`:''}<span>Überschrift: ${app.batch.has_header?'ja':'nein'}</span><span>Zeilen: ${escapeHtml(app.batch.row_count||0)}</span></div>`:'';
    const schemas=app.schemas||{};
    content.innerHTML=`${tabHeadingHtml('Import (CSV & Excel)','CSV-, TSV- und Excel-Dateien per Auswahl oder Drag & Drop analysieren, zuordnen und kontrolliert übernehmen.')}
      <div class="import-page" data-import-dropzone>
        <section class="card import-control-card">
          <div><h3>Import-App</h3><p class="muted">Links siehst du die Originaldatei, rechts dauerhaft die MyOffice-Vorschau. Änderungen an Zuordnung oder Optionen werden über „Vorschau aktualisieren“ neu simuliert; es gibt keinen dauerhaft aktivierbaren Modus.</p>${meta}</div>
          <div class="import-control-actions"><button type="button" class="button" id="importBackInline">Zurück zu Einstellungen</button><label class="button primary import-file-button">Datei auswählen<input id="importFileInput" type="file" accept="${IMPORT_FILE_ACCEPT}" hidden></label></div>
        </section>
        <section class="card import-drop-target" data-import-dropzone>
          <div class="import-drop-icon" aria-hidden="true">⤓</div>
          <b>Datei hierher ziehen</b>
          <span>CSV, TSV, TXT, XLSX oder XLSM bis 15 MB. Die Datei wird nicht verändert gespeichert, nur zur Analyse gelesen.</span>
        </section>
        <section class="card import-options-card">
          <div><h3>Leseoptionen</h3><p class="muted">Diese Optionen gelten für die aktuell geladene Datei. Ein Wechsel liest dieselbe Datei sofort neu ein.</p></div>
          <div class="import-settings-grid">
            <label>Erste Zeile<select id="importHasHeader">${headerModeOptions.map(([value,label])=>`<option value="${value}" ${value===headerMode?'selected':''}>${label}</option>`).join('')}</select></label>
            ${sheetSelect}
          </div>
          <p class="muted import-hint">Bei „jede Zeile ist eine Datenzeile“ entfallen die Namen der Quellspalten; die Zuordnung erfolgt dann über die Spaltennummern.</p>
        </section>
        <section class="import-split">
          <div class="card import-pane import-left-pane"><div class="section-title-row"><div><h3>Originaldatei</h3><p class="muted">Unveränderte Spalten und Werte aus der hochgeladenen Datei.</p></div></div>${app.batch?renderTable('importRaw',app.rawRows||[],{columns:(app.headers||[]).map(h=>[h,h]),noColumnMenu:true,localTable:true}):'<div class="import-drop-zone"><b>Noch keine Datei geladen</b><span>Die Analyse erkennt Trennzeichen, Encoding, Spalten und mögliche Zieltabellen.</span></div>'}</div>
          <div class="card import-pane import-right-pane"><div class="section-title-row"><div><h3>MyOffice-Vorschau</h3><p class="muted">So würden die Daten nach der aktuellen Zuordnung gespeichert oder als Fehler zurückgestellt. Diese Ansicht ist die Simulation, es wird noch nichts importiert.</p></div></div>
            <div class="import-settings-grid"><label>Zieltyp<select id="importTargetType">${importTypeOptionsHtml(app.targetType)}</select></label><label>Duplikate<select id="importDuplicateMode"><option value="skip" ${app.duplicateMode==='skip'?'selected':''}>vorhandene überspringen</option><option value="fill" ${app.duplicateMode==='fill'?'selected':''}>nur leere Felder ergänzen</option><option value="update" ${app.duplicateMode==='update'?'selected':''}>vorhandene aktualisieren</option></select></label></div>
            <p class="muted import-candidates">Erkennung: ${escapeHtml(candidateText)}</p>
            <details class="import-mapping-details" open><summary>Spaltenzuordnung und Festwerte</summary>${importMappingHtml()}</details>
            <div class="import-preview-actions"><button type="button" class="button" id="importPreviewInline" ${app.batch?'':'disabled'}>Vorschau aktualisieren</button><button type="button" class="button primary" id="importExecuteInline" ${app.batch?'':'disabled'}>Daten importieren</button></div>
            <div id="importPreviewArea">${importPreviewHtml()}</div>
          </div>
        </section>
        <section class="card"><h3>Import-Historie</h3><p class="muted">Hier erscheinen nur ausgeführte Importe. Laufende Vorschauen bleiben oben in der Importansicht und werden nicht als hängender Import gespeichert.</p>${importHistoryHtml()}</section>
      </div>`;
    wireImportApp();
  }

  function wireImportApp(){
    $('importBackInline')?.addEventListener('click',returnFromImportAssistant);
    $('importFileInput')?.addEventListener('change',ev=>{const file=ev.target.files?.[0]; if(file) analyzeImportFile(file).catch(err=>toast(err.message,true)).finally(()=>{ev.target.value='';});});
    $('importHasHeader')?.addEventListener('change',ev=>{
      state.importApp.headerMode=ev.target.value||'auto';
      if(state.importApp.batch) reparseImportFile().catch(err=>toast(err.message,true));
    });
    $('importSheet')?.addEventListener('change',ev=>{
      state.importApp.sheet=ev.target.value||'';
      if(state.importApp.batch) reparseImportFile().catch(err=>toast(err.message,true));
    });
    wireImportDropZone();
    $('importPreviewInline')?.addEventListener('click',()=>updateImportPreview({silent:false}).catch(err=>toast(err.message,true)));
    $('importExecuteInline')?.addEventListener('click',()=>executeImport().catch(err=>toast(err.message,true)));
    $('importTargetType')?.addEventListener('change',ev=>{
      const previous=state.importApp.mapping||{};
      state.importApp.targetType=ev.target.value;
      state.importApp.mapping=Object.assign({}, previous);
      const suggested={};
      importFieldList(state.importApp.targetType).forEach(field=>{ suggested[field.name]=previous[field.name]||{source:'',fixed:field.default||''}; });
      state.importApp.mapping=suggested;
      state.importApp.preview=null;
      renderActiveTab();
      window.setTimeout(scheduleImportPreviewUpdate, 0);
    });
    $('importDuplicateMode')?.addEventListener('change',ev=>{state.importApp.duplicateMode=ev.target.value; scheduleImportPreviewUpdate();});
    document.querySelectorAll('[data-import-source]').forEach(el=>el.addEventListener('change',scheduleImportPreviewUpdate));
    document.querySelectorAll('[data-import-fixed]').forEach(el=>el.addEventListener('input',scheduleImportPreviewUpdate));
    wireTable('importRaw',state.importApp.rawRows||[],null,{localTable:true});
    wireTable('importPreview',state.importApp.preview?.rows||[],null,{localTable:true});
    wireTable('importHistory',state.importApp.history||[],async row=>{
      try{
        const data=await api(`/api/v1/import/batches/${encodeURIComponent(row.id)}`);
        state.importApp.batch=data.batch;
        state.importApp.schemas=data.schemas||{};
        state.importApp.targetType=data.batch?.selected_type||'generic';
        state.importApp.mapping=data.batch?.mapping||{};
        state.importApp.preview={rows:(data.rows||[]).map(r=>r.preview||{}),summary:data.batch?.summary||{}};
        state.importApp.rawRows=(data.rows||[]).map(r=>r.raw||{});
        state.importApp.headers=Object.keys(state.importApp.rawRows[0]||{});
        state.importApp.format=data.batch?.format||'';
        state.importApp.sheets=data.batch?.sheets||[];
        state.importApp.sheet=data.batch?.sheet||'';
        state.importApp.headerMode=data.batch?.has_header?'1':'0';
        renderActiveTab();
      }catch(err){toast(err.message,true);}
    },{localTable:true});
  }


  const SETTINGS_INTROS = {
    appearance: ['Oberfläche', 'Hier kannst du die Oberfläche nach deinen Wünschen gestalten.'],
    databases: ['Datenbankverwaltung', 'Wählen Sie selbst zwischen lokalen Datenbanken und einer Serververbindung.'],
    system: ['Systemcheck', 'Hier prüfst du den aktuellen technischen Zustand von MyOffice.'],
    users: ['Benutzer', 'Hier verwaltest du Benutzerkonten und deren persönliche Belegdaten.'],
    roles: ['Rollen', 'Hier legst du Rollen und die zugehörigen Berechtigungen fest.'],
    general: ['Allgemein', 'Hier pflegst du allgemeine Unternehmens- und Archivierungseinstellungen.'],
    units: ['Einheiten', 'Hier verwaltest du die Einheiten für Produkte und Belegpositionen.'],
    taxes: ['Steuern', 'Hier verwaltest du verfügbare Steuersätze und den Standardsteuersatz.'],
    presets: ['Beleg-Presets', 'Hier legst du Standardwerte und Texte für neue Belege fest.'],
    paymentTerms: ['Zahlungsbedingungen', 'Hier verwaltest du Zahlungsziele und Skontobedingungen.'],
    numberSequences: ['Nummernkreise', 'Hier legst du Muster und feste Startnummern für Belege und Stammdaten fest. Die nächste freie Nummer wird aus vorhandenen Daten berechnet.'],
    audit: ['Auditlog', 'Hier kannst du protokollierte Änderungen und Aktionen nachvollziehen.'],
    recycleBin: ['Papierkorb', 'Hier liegen gelöschte Unternehmen und Artikel. Sie sind wiederherstellbar oder – sobald keine aktiven Belege mehr gebucht sind – endgültig löschbar.']
  };
  function settingsIntroHtml(key){
    const [title,text]=SETTINGS_INTROS[key]||['Einstellungen','Hier verwaltest du die Einstellungen dieses Bereichs.'];
    return `<section class="card settings-section-intro"><h3>${escapeHtml(title)}</h3><p>${escapeHtml(text)}</p></section>`;
  }
  function settingsNav(){    const sections=[['appearance','Oberfläche'],['databases','Datenbankverwaltung'],['system','Systemcheck'],['users','Benutzer'],['roles','Rollen'],['general','Allgemein'],['units','Einheiten'],['taxes','Steuern'],['presets','Beleg-Presets'],['payment','Zahlungsbedingungen'],['numbers','Nummernkreise'],['reminders','Mahnstufen'],['audit','Auditlog'],['recycleBin','Papierkorb']].filter(([id])=>settingsSectionAllowed(id)); return `<div class="settings-nav">${sections.map(([id,label])=>`<button class="${state.settingsSection===id?'active':''}" data-settings-section="${id}">${label}</button>`).join('')}<button class="settings-nav-launch" data-open-import-app>Import&nbsp;(CSV &amp; Excel)</button></div>`; }
  function wireSettingsNav(){
    
    document.querySelectorAll('[data-open-import-app]').forEach(btn => btn.addEventListener('click', openImportAssistant));
    document.querySelectorAll('[data-settings-section]').forEach(btn => btn.addEventListener('click', async () => {
      state.settingsSection = normalizeSettingsSection(btn.dataset.settingsSection);
      persistSession();
      renderActiveTab();
      content.classList.add('loading');
      try {
        await loadSettingsData();
        if (state.token) renderActiveTab();
      } catch (err) {
        if (!err.sessionHandled) toast(err.message, true);
      } finally {
        content.classList.remove('loading');
      }
    }));
  }
  function renderSettingsRibbonActions(section) {
    if (section === 'appearance') return setRibbonActions([], 'Oberfläche');
    if (section === 'databases') return setRibbonActions([], 'Datenbankverwaltung');
    if (section === 'system') return setRibbonActions([{id:'runSystemRibbon',label:'Systemcheck',icon:'bi-check-lg',primary:true,wide:true,onClick:async()=>{ try{ await loadSystem(); renderActiveTab(); toast('Systemcheck ausgeführt.'); }catch(err){ toast(err.message,true); } }}], 'Systemcheck');
    if (section === 'users') {
      const rows=state.cache.users||[]; const picked=selectedRow('users', rows);
      const ownUser = picked && state.user && String(picked.username || '') === String(state.user.username || '');
      // Der Standardadministrator ist löschbar, sobald ein weiterer aktiver
      // Benutzer mit Benutzerverwaltungs-Rechten existiert.
      const otherAdmins=(state.cache.users||[]).filter(u=>String(u.username||'')!=='admin' && (u.active===1||u.active===true) && String(u.role||'')==='Administrator').length;
      const systemUser = String(picked?.username || '') === 'admin' && otherAdmins===0;
      return setRibbonActions([
        window.myofficeDesktop?.mode==='local'?null:{id:'linkCentralUser',label:'MeliDB-Benutzer zuweisen',icon:'bi-person-plus',onClick:openCentralUserEditor},
        {id:'newUser',label:'Neuer Benutzer',icon:'bi-plus',primary:true,wide:true,onClick:()=>openUserEditor()},
        {id:'openUser',label:'Bearbeiten',icon:'bi-pencil',disabled:!picked,onClick:()=>openSelected('users',rows,openUserEditor)},
        {id:'deleteUser',label:'Löschen',icon:'bi-x-lg',disabled:!picked || ownUser || systemUser,onClick:()=>deleteSelectedUser(rows)}
      ], 'Benutzer');
    }
    if (section === 'roles') {
      const rows=state.cache.roles||[]; const picked=selectedRow('roles', rows);
      return setRibbonActions([
        {id:'newRole',label:'Neue Rolle',icon:'bi-plus',primary:true,wide:true,onClick:()=>openRoleEditor()},
        {id:'openRole',label:'Bearbeiten',icon:'bi-pencil',disabled:!picked,onClick:()=>openSelected('roles',rows,openRoleEditor)},
        {id:'deleteRole',label:'Löschen',icon:'bi-x-lg',disabled:!picked || Boolean(picked?.protected),onClick:()=>deleteSelectedRole(rows)}
      ], 'Rollen');
    }
    if (section === 'general') return setRibbonActions([{id:'saveGeneralSettingsRibbon',label:'Speichern',icon:'bi-check-lg',primary:true,onClick:()=>$('generalSettingsForm')?.requestSubmit()}], 'Allgemein');
    if (section === 'units') {
      const rows=state.cache.units||[]; const picked=selectedRow('units', rows);
      return setRibbonActions([
        {id:'newUnit',label:'Neue Einheit',icon:'bi-plus',primary:true,wide:true,onClick:()=>openUnitEditor()},
        {id:'openUnit',label:'Bearbeiten',icon:'bi-pencil',disabled:!picked,onClick:()=>openSelected('units', rows, openUnitEditor)},
        {id:'deleteUnit',label:'Löschen',icon:'bi-x-lg',disabled:!picked,onClick:()=>deleteSelectedUnit(rows)}
      ], 'Einheiten');
    }
    if (section === 'taxes') {
      const rows=state.cache.taxes||[]; const picked=selectedRow('taxes', rows);
      const lockedTax = Boolean(picked?.protected) || Boolean(picked?.is_default);
      return setRibbonActions([
        {id:'newTax',label:'Neuer Steuersatz',icon:'bi-plus',primary:true,wide:true,onClick:()=>openTaxEditor()},
        {id:'openTax',label:'Bearbeiten',icon:'bi-pencil',disabled:!picked,onClick:()=>openSelected('taxes', rows, openTaxEditor)},
        {id:'deleteTax',label:'Löschen',icon:'bi-x-lg',disabled:!picked || lockedTax,onClick:()=>deleteSelectedTax(rows)}
      ], 'Steuern');
    }
    if (section === 'presets') {
      const rows=state.cache.presets||[]; const picked=selectedRow('presets', rows);
      return setRibbonActions([
        {id:'newPreset',label:'Neues Preset',icon:'bi-plus',primary:true,wide:true,onClick:()=>openPresetEditor()},
        {id:'openPreset',label:'Bearbeiten',icon:'bi-pencil',disabled:!picked,onClick:()=>openSelected('presets', rows, openPresetEditor)},
        {id:'belegDesign',label:'Corporate Design',icon:'bi-palette',onClick:()=>openBelegDesigner({global:true})},
        {id:'deletePreset',label:'Löschen',icon:'bi-x-lg',disabled:!picked,onClick:()=>deleteSelectedPreset(rows)}
      ], 'Beleg-Presets');
    }
    if (section === 'payment') {
      const rows=state.cache.paymentTerms||[]; const picked=selectedRow('paymentTerms', rows);
      return setRibbonActions([
        {id:'newPaymentTerm',label:'Neue Zahlungsbedingung',icon:'bi-plus',primary:true,wide:true,onClick:()=>openPaymentTermEditor()},
        {id:'openPaymentTerm',label:'Bearbeiten',icon:'bi-pencil',disabled:!picked,onClick:()=>openSelected('paymentTerms', rows, openPaymentTermEditor)},
        {id:'deletePaymentTerm',label:'Löschen',icon:'bi-x-lg',disabled:!picked || Boolean(picked?.is_default),onClick:()=>deleteSelectedPaymentTerm(rows)}
      ], 'Zahlungsbedingungen');
    }
    if (section === 'numbers') {
      const rows=state.cache.articleSeries||[]; const picked=selectedRow('articleSeries', rows);
      const numberRows=state.cache.numberSequences||[]; const pickedNumber=selectedRow('numberSequences', numberRows);
      return setRibbonActions([
        {id:'newArticleSeries',label:'Neuer Artikel-Nummernkreis',icon:'bi-plus',primary:true,wide:true,onClick:()=>openArticleSeriesEditor()},
        {id:'openArticleSeries',label:'Bearbeiten',icon:'bi-pencil',disabled:!picked&&!pickedNumber,onClick:()=>pickedNumber?openSelected('numberSequences', numberRows, openNumberSequenceEditor):openSelected('articleSeries', rows, openArticleSeriesEditor)},
        {id:'deleteArticleSeries',label:'Löschen',icon:'bi-x-lg',danger:true,disabled:!picked,onClick:()=>deleteArticleSeries(picked)}
      ], 'Nummernkreise');
    }
    if (section === 'reminders') {
      const rows=state.cache.reminderPresets||[]; const picked=selectedRow('reminderPresets', rows);
      return setRibbonActions([{id:'openReminderPreset',label:'Bearbeiten',icon:'bi-pencil',disabled:!picked,onClick:()=>openSelected('reminderPresets', rows, openReminderPresetEditor)}], 'Mahnstufen');
    }
    if (section === 'recycleBin') {
      const companies=state.cache.recycleBinCompanies||[]; const products=state.cache.recycleBinProducts||[];
      const all=companies.concat(products);
      const picked=selectedRow('recycleBin', all);
      const isCompany=picked?.kind==='company';
      return setRibbonActions([
        {id:'restoreRecycleEntry',label:'Wiederherstellen',icon:'bi-arrow-return-left',primary:true,wide:true,disabled:!picked,onClick:()=>restoreRecycleEntry(all)},
        {id:'purgeRecycleEntry',label:'Endgültig löschen',icon:'bi-x-lg',danger:true,disabled:!picked,onClick:()=>purgeRecycleEntry(all)}
      ], 'Papierkorb');
    }
    return setRibbonActions([], 'Einstellungen');
  }
  function renderSettings(){ state.settingsSection=normalizeSettingsSection(state.settingsSection); if(!settingsSectionAllowed(state.settingsSection))state.settingsSection='appearance'; content.innerHTML=tabHeadingHtml('Einstellungen','Darstellung, Stammdaten, Nummernkreise und weitere Systemvorgaben verwalten.')+settingsNav()+`<div id="settingsContent" class="settings-content"></div>`; wireSettingsNav(); const box=$('settingsContent'); const section=state.settingsSection; if(section==='appearance') renderSettingsAppearance(box); else if(section==='databases') renderSettingsDatabases(box); else if(section==='system') renderSettingsSystem(box); else if(section==='users') renderSettingsUsers(box); else if(section==='roles') renderSettingsRoles(box); else if(section==='general') renderSettingsGeneral(box); else if(section==='units') renderSettingsUnits(box); else if(section==='taxes') renderSimpleSettings(box,'taxes',state.cache.taxes||[],'Steuersätze'); else if(section==='presets') renderSimpleSettings(box,'presets',state.cache.presets||[],'Beleg-Presets'); else if(section==='payment') renderSimpleSettings(box,'paymentTerms',state.cache.paymentTerms||[],'Zahlungsbedingungen'); else if(section==='numbers') renderSettingsNumberSeries(box); else if(section==='reminders') renderSettingsReminders(box); else if(section==='audit') renderSettingsAudit(box); else if(section==='recycleBin') renderSettingsRecycleBin(box); renderSettingsRibbonActions(section); }
  function renderSettingsAppearance(box){
    box.innerHTML = `${settingsIntroHtml('appearance')}
      <div class="card">
        <h3>Darstellung</h3>
        <div class="form-grid">
          <div class="choice-field" role="group" aria-labelledby="themeChoiceLabel">
            <span id="themeChoiceLabel" class="choice-field-label">Darstellung</span>
            <div class="theme-choice-grid">
              <button type="button" class="button theme-choice ${state.theme==='light'?'active':''}" data-theme-choice="light">Hell</button>
              <button type="button" class="button theme-choice ${state.theme==='dark'?'active':''}" data-theme-choice="dark">Dunkel</button>
              <button type="button" class="button theme-choice ${state.theme==='system'?'active':''}" data-theme-choice="system">System</button>
            </div>
          </div>
          ${window.UniversalRibbon?.settingsSelect||''}
          <label>Größe der Oberfläche<select id="desktopUiScale">${[90,95,100].map(value=>`<option value="${value}" ${value===(window.MyOfficeDesktop?.getUiScale?.()||100)?'selected':''}>${value} %</option>`).join('')}</select></label>
          <label>Browser für Exporte
            <select id="browserPreference">
              <option value="auto" ${state.browserPreference==='auto'?'selected':''}>Automatisch erkennen</option>
              <option value="edge" ${state.browserPreference==='edge'?'selected':''}>Microsoft Edge</option>
              <option value="firefox" ${state.browserPreference==='firefox'?'selected':''}>Firefox / Zen</option>
              <option value="chrome" ${state.browserPreference==='chrome'?'selected':''}>Chrome / Chromium</option>
              <option value="other" ${state.browserPreference==='other'?'selected':''}>Anderer Browser</option>
            </select>
            <small>Für Edge wird bei mehreren PDF-Dateien ein ZIP geladen. Andere Browser behalten die direkten Downloads. Diese Auswahl gilt für Ihren Benutzer.</small>
          </label>
          <p class="muted">Der Exportbrowser wird für Ihren Benutzer gespeichert. Darstellung und Oberflächengröße gelten für diesen Arbeitsplatz. Die Aktionsfarben passen sich automatisch an Hell und Dunkel an. Die geteilte Belegansicht ist immer aktiv.</p>
        </div>
      </div>
      <div class="card"><h3>Mein Passwort</h3><p>Dieses Passwort gilt für alle verbundenen Apps. Eine Änderung wirkt sich auf alle Ihre App-Anmeldungen aus.</p><form id="ownPasswordForm" class="form-grid"><div class="grid-2"><label>Aktuelles Passwort<input name="old_password" type="password" autocomplete="current-password" required></label><label>Neues Passwort<input name="new_password" type="password" autocomplete="new-password" required></label></div><div><button class="button primary">Passwort ändern</button></div></form></div>`;
    window.UniversalRibbon?.bind(box);
    box.querySelectorAll('[data-theme-choice]').forEach(btn=>btn.addEventListener('click',()=>applyTheme(btn.dataset.themeChoice,true)));
    $('desktopUiScale')?.addEventListener('change',async event=>{try{await window.MyOfficeDesktop.setUiScale(Number(event.target.value));}catch(error){toast(error.message,true);event.target.value=String(window.MyOfficeDesktop.getUiScale());}});
    $('browserPreference')?.addEventListener('change',event=>applyBrowserPreference(event.target.value,true));
    $('ownPasswordForm')?.addEventListener('submit',async ev=>{ev.preventDefault(); const payload=Object.fromEntries(new FormData(ev.target).entries()); try{await api('/api/v1/account/change-password',{method:'POST',body:JSON.stringify(payload)}); ev.target.reset(); toast('Passwort geändert. Andere Sitzungen wurden abgemeldet.');}catch(err){toast(err.message,true);}});
    applyTheme(state.theme,false); applyAccentColor(state.accentColor, false);
  }
  async function renderSettingsDatabases(box){
    if(window.MyOfficeDesktop?.renderDatabaseSettings){await window.MyOfficeDesktop.renderDatabaseSettings(box);return;}
    box.innerHTML='<section class="card"><h2>Datenbankverwaltung</h2><p>Die Datenbankverwaltung ist in MyOffice verfügbar.</p></section>';
  }
  function renderSettingsSystem(box){ const r=state.cache.system; if(!r){ box.innerHTML=settingsIntroHtml('system')+'<div class="card empty">Systemcheck noch nicht geladen.</div>'; return; } const items=r.items||[]; box.innerHTML=`${settingsIntroHtml('system')}<div class="cards"><div class="card"><h3>Status</h3><div class="metric">${escapeHtml(r.status||'OK')}</div></div><div class="card"><h3>Warnungen</h3><div class="metric">${items.filter(i=>i.status==='warning').length}</div></div><div class="card"><h3>Fehler</h3><div class="metric">${items.filter(i=>i.status==='error').length}</div></div></div>${renderTable('systemItems',items)}`; wireTable('systemItems',items); }
  function renderSettingsUsers(box){ const rows=state.cache.users||[]; box.innerHTML=settingsIntroHtml('users')+renderTable('users',rows); wireTable('users',rows,openUserEditor); }
  async function openCentralUserEditor(){
    let accounts,roles;
    try{
      const [result] = await Promise.all([api('/api/v1/users/available-central'),loadRoles()]);
      accounts=result.users||[];
      roles=(state.cache.roles||[]).filter(role=>Boolean(role.active));
    }catch(error){
      toast(error.message,true);
      return;
    }
    if(!accounts.length||!roles.length){
      toast(accounts.length?'Es ist keine aktive ERP-Rolle verfügbar.':'Alle aktiven MeliDB-Benutzer sind bereits zugewiesen.');
      return;
    }
    openModal('MeliDB-Benutzer zuweisen',`<form id="centralUserForm" class="form-grid">
      <label>MeliDB-Konto<select name="central_user_id" required><option value="">Bitte wählen</option>
        ${accounts.map(a=>`<option value="${a.id}">${escapeHtml(a.display_name&&a.display_name!==a.username?a.display_name+' · '+a.username:a.username)}</option>`).join('')}
      </select></label>
      <label>ERP-Rolle<select name="role" required><option value="">Bitte wählen</option>
        ${roles.map(role=>`<option value="${escapeHtml(role.name)}">${escapeHtml(role.name)}</option>`).join('')}
      </select></label>
      <label class="check"><input type="checkbox" name="active" checked> ERP-Zugang aktiv</label>
      <div class="grid-2">
        <label>ERP-E-Mail<input name="erp_email" type="email" maxlength="254"></label>
        <label>Name auf Belegen<input name="document_contact_name" maxlength="254"></label>
        <label>E-Mail auf Belegen<input name="document_contact_email" type="email" maxlength="254"></label>
        <label>Telefon auf Belegen<input name="document_contact_phone" type="tel" maxlength="254"></label>
      </div>
      <p class="hidden" role="alert" data-central-error></p>
      <div class="modal-actions"><button type="button" class="button" id="centralUserCancel">Abbrechen</button>
        <button type="submit" class="button primary" id="centralUserSubmit">Zuweisen</button></div></form>`);
    const form=$('centralUserForm');
    const submit=$('centralUserSubmit');
    const errorBox=form.querySelector('[data-central-error]');
    $('centralUserCancel').onclick=closeModal;
    form.central_user_id.onchange=()=>{
      const account=accounts.find(row=>String(row.id)===form.central_user_id.value);
      form.role.value=account?.erp_role||'';
      form.active.checked=account?.erp_active==null||Boolean(account.erp_active);
      for(const name of ['erp_email','document_contact_name','document_contact_email','document_contact_phone']){
        form.elements.namedItem(name).value=account?.[name]||'';
      }
      errorBox.classList.add('hidden');
    };
    form.onsubmit=async event=>{
      event.preventDefault();
      const payload=Object.fromEntries(new FormData(form).entries());
      payload.central_user_id=Number(payload.central_user_id);
      payload.active=form.active.checked;
      submit.disabled=true;
      errorBox.classList.add('hidden');
      try{
        await api('/api/v1/users/link-central',{method:'POST',body:JSON.stringify(payload)});
        if(form.isConnected)closeModal();
        try{await loadUsers();renderActiveTab();}
        catch(error){toast('Zugewiesen. Die Benutzerliste konnte nicht aktualisiert werden.',true);return;}
        toast('MeliDB-Benutzer zugewiesen.');
      }catch(error){
        errorBox.textContent=error.message;
        errorBox.classList.remove('hidden');
      }finally{submit.disabled=false;}
    };
  }
  function openUserEditor(row=null){ const roles=state.cache.roles||[]; openModal(row?'Benutzer bearbeiten':'Benutzer hinzufügen',`<form id="userForm" class="form-grid"><div class="grid-2"><label>Benutzername<input name="username" value="${escapeHtml(row?.username||'')}" required></label><label>Anzeigename<input name="display_name" value="${escapeHtml(row?.display_name||'')}"></label></div><div class="grid-2"><label>Rolle<select name="role">${roles.map(r=>`<option value="${escapeHtml(r.name)}" ${row?.role===r.name?'selected':''}>${escapeHtml(r.name)}</option>`).join('')}</select></label><label>Passwort ${row?'(leer lassen = unverändert)':''}<input name="password" type="password" ${row?'':'required'} autocomplete="new-password"></label></div><label class="check"><input type="checkbox" name="active" ${(row?.active===false||row?.active===0)?'':'checked'}> Aktiv</label><h3>Kontaktdaten</h3><div class="grid-3"><label>Konto-E-Mail<input name="email" type="email" value="${escapeHtml(row?.email||'')}"></label><label>ERP-E-Mail<input name="erp_email" type="email" value="${escapeHtml(row?.erp_email||'')}"></label><label>Telefon<input name="phone" value="${escapeHtml(row?.phone||'')}"></label></div><h3>Belegdaten / Ansprechpartner</h3><p class="muted">Leer gelassen werden Anzeigename sowie die Kontaktdaten aus dem Benutzerkonto auf dem Beleg verwendet.</p><div class="grid-3"><label>Name auf Beleg<input name="document_contact_name" value="${escapeHtml(row?.document_contact_name||'')}"></label><label>E-Mail auf Beleg<input name="document_contact_email" value="${escapeHtml(row?.document_contact_email||'')}"></label><label>Telefon auf Beleg<input name="document_contact_phone" value="${escapeHtml(row?.document_contact_phone||'')}"></label></div><div class="modal-actions"><button type="button" class="button" id="cancelModal">Abbrechen</button><button class="button primary">Speichern</button></div></form>`); $('cancelModal').onclick=closeModal; $('userForm').onsubmit=async ev=>{ev.preventDefault(); const f=ev.target; const payload=Object.fromEntries(new FormData(f).entries()); payload.active=f.active.checked; try{ if(row?.id) await api(`/api/v1/users/${row.id}`,{method:'PUT',body:JSON.stringify(payload)}); else await api('/api/v1/users',{method:'POST',body:JSON.stringify(payload)}); await restoreSession(); closeModal(); if(has('users.manage')) await Promise.allSettled([loadUsers(),loadRoles()]); renderActiveTab(); toast('Benutzer gespeichert.'); }catch(err){toast(err.message,true);} }; }

  const PERMISSION_DEFINITIONS = [
    ['dashboard.view', 'Dashboard anzeigen'],
    ['finance.view', 'Finanzen anzeigen'],
    ['sender.manage', 'Absender verwalten'],
    ['companies.view', 'Unternehmen ansehen'],
    ['companies.manage', 'Unternehmen verwalten'],
    ['products.view', 'Produkte ansehen'],
    ['products.manage', 'Produkte verwalten'],
    ['stock.view', 'Lager ansehen'],
    ['stock.receive', 'Wareneingänge buchen'],
    ['stock.adjust', 'Lager verwalten'],
    ['purchasing.view', 'Bestellungen ansehen'],
    ['purchasing.manage', 'Bestellungen verwalten'],
    ['purchasing.receive', 'Wareneingänge buchen'],
    ['orders.view', 'Aufträge ansehen'],
    ['orders.manage', 'Aufträge verwalten'],
    ['deliveries.view', 'Lieferungen ansehen'],
    ['deliveries.manage', 'Lieferungen verwalten'],
    ['invoices.view', 'Rechnungen ansehen'],
    ['invoices.manage', 'Rechnungen verwalten'],
    ['payments.manage', 'Zahlungen verwalten'],
    ['credits.view', 'Rechnungskorrekturen ansehen'],
    ['credits.manage', 'Rechnungskorrekturen verwalten'],
    ['reminders.view', 'Mahnungen ansehen'],
    ['reminders.manage', 'Mahnungen verwalten'],
    ['xrechnung.view', 'XRechnungen anzeigen'],
    ['archive.view', 'Archiv ansehen'],
    ['archive.manage', 'Archiv verwalten'],
    ['settings.manage', 'Einstellungen verwalten'],
    ['users.manage', 'Benutzer und Rollen verwalten'],
    ['audit.view', 'Auditlog anzeigen']
  ];
  const PERMISSION_LABELS = new Map(PERMISSION_DEFINITIONS);

  function normalizeClientPermissions(permissions = []) {
    const normalized = new Set((permissions || []).map(permission => String(permission || '').trim()).filter(Boolean));
    if (normalized.has('stock.manage')) {
      normalized.delete('stock.manage');
      normalized.add('stock.receive');
      normalized.add('stock.adjust');
    }
    return Array.from(normalized);
  }

  function permissionCatalog(selected = []) {
    const known = PERMISSION_DEFINITIONS.map(([permission]) => permission);
    const fromRoles = (state.cache.roles || []).flatMap(role => normalizeClientPermissions(role.permissions || []));
    const selectedNormalized = normalizeClientPermissions(selected);
    const all = new Set([...known, ...fromRoles, ...selectedNormalized]);
    const knownOrder = new Map(known.map((permission, index) => [permission, index]));
    return Array.from(all).sort((a, b) => {
      const ai = knownOrder.has(a) ? knownOrder.get(a) : Number.MAX_SAFE_INTEGER;
      const bi = knownOrder.has(b) ? knownOrder.get(b) : Number.MAX_SAFE_INTEGER;
      return ai === bi ? String(a).localeCompare(String(b), 'de', {numeric:true}) : ai - bi;
    });
  }

  function permissionLabel(permission) {
    return PERMISSION_LABELS.get(permission) || permission;
  }
  function openRoleEditor(row=null){
    const selectedPermissions = normalizeClientPermissions(row?.permissions || []);
    const permissions = permissionCatalog(selectedPermissions);
    openModal(row?'Rolle bearbeiten':'Rolle hinzufügen',`<form id="roleForm" class="form-grid"><div class="grid-2"><label>Rollenname<input name="name" value="${escapeHtml(row?.name||'')}" ${row?.protected?'disabled':''} required></label><label>Status<select name="active"><option value="1">Aktiv</option><option value="0">Inaktiv</option></select></label></div><label>Beschreibung<input name="description" value="${escapeHtml(row?.description||'')}"></label><div><h3>Rechte</h3><div class="permission-grid">${permissions.map(permission=>`<label class="check"><input type="checkbox" name="permissions" value="${escapeHtml(permission)}" ${selectedPermissions.includes(permission)?'checked':''}> ${escapeHtml(permissionLabel(permission))}</label>`).join('')}</div></div>${row?.protected?'<p class="muted">Systemrolle: Der Rollenname ist geschützt.</p>':''}<div class="modal-actions"><button type="button" class="button" id="cancelModal">Abbrechen</button><button class="button primary">Speichern</button></div></form>`, true);
    const form=$('roleForm'); form.active.value = (row?.active===false||row?.active===0) ? '0' : '1'; $('cancelModal').onclick=closeModal;
    form.onsubmit=async ev=>{ ev.preventDefault(); const payload={name:row?.protected ? row.name : form.name.value, description:form.description.value, active:form.active.value==='1', permissions:normalizeClientPermissions(Array.from(form.querySelectorAll('input[name="permissions"]:checked')).map(input=>input.value))}; try{ if(row?.id) await api(`/api/v1/roles/${row.id}`,{method:'PUT',body:JSON.stringify(payload)}); else await api('/api/v1/roles',{method:'POST',body:JSON.stringify(payload)}); await restoreSession(); closeModal(); if(has('users.manage')) await Promise.allSettled([loadRoles(),loadUsers()]); renderActiveTab(); toast('Rolle gespeichert.'); }catch(err){toast(err.message,true);} };
  }
  function renderSettingsRoles(box){ const rows=state.cache.roles||[]; box.innerHTML=settingsIntroHtml('roles')+renderTable('roles',rows); wireTable('roles',rows,openRoleEditor); }
  function companyLogoPreviewHtml(logo){
    if(!logo?.content_base64)return '<div class="company-logo-placeholder">Kein Logo hinterlegt</div>';
    const src=`data:${escapeHtml(logo.mime_type||'image/png')};base64,${logo.content_base64}`;
    return `<img src="${src}" alt="Firmenlogo">`;
  }
  function renderSettingsGeneral(box){
    const settings=state.cache.generalSettings||{};
    const logo=state.cache.companyLogo||null;
    const canSender=has('settings.manage','sender.manage');
    const value=(key,fallback='')=>settings[key]??fallback;
    const senderCard=canSender?`<section class="card settings-general-card"><div class="section-title-row"><div><h3>Absenderdaten</h3><p class="muted">Stammdaten des eigenen Unternehmens für Belege und unveränderliche Beleg-Snapshots.</p></div></div><div class="company-logo-settings"><div class="company-logo-preview" id="companyLogoPreview">${companyLogoPreviewHtml(logo)}</div><div class="company-logo-copy"><b>Firmenlogo</b><span id="companyLogoFilename" class="muted">${escapeHtml(logo?.filename||'Noch kein Logo hochgeladen')}</span><small>PNG, JPEG oder WebP · maximal 2 MB</small><div class="company-logo-actions"><button type="button" class="button" id="chooseCompanyLogo">Logo hochladen</button><button type="button" class="button danger" id="removeCompanyLogo" ${logo?'':'disabled'}>Logo entfernen</button><input type="file" id="companyLogoFile" class="hidden" accept="image/png,image/jpeg,image/webp"></div></div></div><div class="grid-3"><label>Firmenname<input name="sender/company_name" value="${escapeHtml(value('sender/company_name'))}"></label><label>Rechtsform<input name="sender/legal_form" value="${escapeHtml(value('sender/legal_form'))}"></label><label>USt-IdNr.<input name="sender/vat_id" value="${escapeHtml(value('sender/vat_id'))}"></label></div><div class="grid-3"><label>Straße<input name="sender/street" value="${escapeHtml(value('sender/street'))}"></label><label>PLZ<input name="sender/postal_code" value="${escapeHtml(value('sender/postal_code'))}"></label><label>Ort<input name="sender/city" value="${escapeHtml(value('sender/city'))}"></label></div><div class="grid-3"><label>Land<input name="sender/country" value="${escapeHtml(value('sender/country','Deutschland'))}"></label><label>E-Mail<input name="sender/email" type="email" value="${escapeHtml(value('sender/email'))}"></label><label>Telefon<input name="sender/phone" value="${escapeHtml(value('sender/phone'))}"></label></div><div class="grid-3"><label>Steuernummer<input name="sender/tax_number" value="${escapeHtml(value('sender/tax_number'))}"></label><label>Handelsregister<input name="sender/commercial_register" value="${escapeHtml(value('sender/commercial_register'))}"></label><label>Geschäftsführung<input name="sender/managing_director" value="${escapeHtml(value('sender/managing_director'))}"></label></div><div class="grid-3"><label>Bank<input name="sender/bank_name" value="${escapeHtml(value('sender/bank_name'))}"></label><label>IBAN<input name="sender/iban" value="${escapeHtml(value('sender/iban'))}"></label><label>BIC<input name="sender/bic" value="${escapeHtml(value('sender/bic'))}"></label></div><div class="grid-4 sender-second-bank"><label>2. Bank<input name="sender/bank_name_2" value="${escapeHtml(value('sender/bank_name_2'))}"></label><label>IBAN<input name="sender/iban_2" value="${escapeHtml(value('sender/iban_2'))}"></label><label>BIC<input name="sender/bic_2" value="${escapeHtml(value('sender/bic_2'))}"></label><label>Verwendungszweck<input name="sender/bank_purpose_2" value="${escapeHtml(value('sender/bank_purpose_2'))}" placeholder="z. B. Sparbuch, Depot"></label></div><p class="muted sender-second-bank-hint">Nur ausfüllen, wenn eine zweite Bankverbindung auf dem Beleg erscheinen soll. Dann steht sie in der eigenen Spalte des Fußbereichs.</p><div class="grid-1"><label>Hinweistext bei Steuerbefreiung<input name="sender/tax_exempt_note" value="${escapeHtml(value('sender/tax_exempt_note','Steuerbefreit gemäß § 4 Nr. 1 UStG'))}" placeholder="z. B. Steuerbefreit gemäß § 4 Nr. 1 UStG"><span class="field-hint">Erscheint dezent auf steuerbefreiten Belegen. Leer lassen, um keinen Hinweis anzuzeigen.</span></label></div></section>`:'';
    box.innerHTML=`${settingsIntroHtml('general')}<form id="generalSettingsForm" class="form-grid settings-general-form">${senderCard}</form>`;
    const f=$('generalSettingsForm');
    const logoInput=$('companyLogoFile');
    $('chooseCompanyLogo')?.addEventListener('click',()=>logoInput?.click());
    logoInput?.addEventListener('change',async()=>{
      const file=logoInput.files?.[0];if(!file)return;
      if(!['image/png','image/jpeg','image/webp'].includes(file.type))return toast('Bitte ein Firmenlogo als PNG, JPEG oder WebP auswählen.',true);
      if(file.size>2*1024*1024)return toast('Das Firmenlogo darf maximal 2 MB groß sein.',true);
      try{
        const content_base64=await fileToBase64(file);
        const data=await api('/api/v1/settings/company-logo',{method:'POST',body:JSON.stringify({filename:file.name,mime_type:file.type,content_base64})});
        state.cache.companyLogo=data.logo||null;
        const preview=$('companyLogoPreview');if(preview)preview.innerHTML=companyLogoPreviewHtml(state.cache.companyLogo);
        const filename=$('companyLogoFilename');if(filename)filename.textContent=state.cache.companyLogo?.filename||'Noch kein Logo hochgeladen';
        const remove=$('removeCompanyLogo');if(remove)remove.disabled=!state.cache.companyLogo;
        logoInput.value='';toast('Firmenlogo gespeichert.');
      }catch(err){toast(err.message,true);}
    });
    $('removeCompanyLogo')?.addEventListener('click',async()=>{
      if(!state.cache.companyLogo||!confirm('Firmenlogo wirklich entfernen?'))return;
      try{
        await api('/api/v1/settings/company-logo',{method:'DELETE',body:'{}'});state.cache.companyLogo=null;
        const preview=$('companyLogoPreview');if(preview)preview.innerHTML=companyLogoPreviewHtml(null);
        const filename=$('companyLogoFilename');if(filename)filename.textContent='Noch kein Logo hochgeladen';
        const remove=$('removeCompanyLogo');if(remove)remove.disabled=true;toast('Firmenlogo entfernt.');
      }catch(err){toast(err.message,true);}
    });
    if(f) f.onsubmit=async ev=>{
      ev.preventDefault();
      const values=Object.fromEntries(new FormData(f).entries());
      try{
        await api('/api/v1/settings/general',{method:'POST',body:JSON.stringify({values})});
        await loadGeneralSettings(); renderActiveTab(); toast('Einstellungen gespeichert.');
      }catch(err){toast(err.message,true);}
    };
  }
  function renderSettingsReminders(box){
    const rows=state.cache.reminderPresets||[];
    box.innerHTML=`<section class="card settings-reminder-intro"><h3>Mahnstufen für Mahnungen</h3><p>Hier legst du fest, welcher Text und welche Mahngebühr beim Erstellen der nächsten Mahnung zu einer überfälligen Rechnung vorgeschlagen werden. Die Stufe ergibt sich automatisch aus den bereits abgeschlossenen Mahnungen der Rechnung.</p><p class="muted"><b>Aktiv</b> bedeutet, dass diese Mahnstufe verwendet werden darf. Ist die nächste Stufe deaktiviert, kann für die Rechnung keine weitere Mahnung dieser Stufe erzeugt werden, bis sie wieder aktiviert wird.</p></section>${renderTable('reminderPresets',rows)}`;
    wireTable('reminderPresets',rows,openReminderPresetEditor);
  }

  function renderSettingsUnits(box){ const rows=state.cache.units||[]; box.innerHTML=settingsIntroHtml('units')+renderTable('units',rows); wireTable('units',rows,openUnitEditor); }
  async function refreshUnitsAfterChange(message){
    await Promise.allSettled([loadUnits(), has('products.view') ? loadProducts() : Promise.resolve()]);
    renderActiveTab();
    if(message) toast(message);
  }
  async function deleteSelectedUnit(rows){
    const row=selectedRow('units',rows);
    if(!row)return toast('Bitte zuerst eine Einheit auswählen.',true);
    const label=[row.symbol,row.name].filter(Boolean).join(' · ') || row.code || 'Einheit';
    if(!confirm(`Einheit "${label}" wirklich löschen? Bereits gespeicherte Belege und Produkte behalten ihren bisherigen Einheitentext.`))return;
    try{
      await api(`/api/v1/settings/units/${encodeURIComponent(row.id)}`,{method:'DELETE',body:'{}'});
      state.selected.units=null;
      await refreshUnitsAfterChange('Einheit gelöscht.');
    }catch(err){toast(err.message,true);}
  }

  async function deleteSelectedTax(rows){
    const row=selectedRow('taxes',rows);
    if(!row)return toast('Bitte zuerst einen Steuersatz auswählen.',true);
    if(row.protected)return toast('Standard-Steuersätze können nicht gelöscht werden.',true);
    if(row.is_default)return toast('Der aktuelle Standardsteuersatz kann nicht gelöscht werden. Bitte zuerst einen anderen Standard festlegen.',true);
    const label=`${row.name || 'Steuersatz'} (${Number(row.rate || 0).toLocaleString('de-DE')} %)`;
    if(!confirm(`Steuersatz "${label}" wirklich löschen? Bereits gespeicherte Belege behalten ihre gespeicherten Steuerwerte.`))return;
    try{
      await api(`/api/v1/settings/taxes/${encodeURIComponent(row.id)}`,{method:'DELETE',body:'{}'});
      state.selected.taxes=null;
      await loadTaxes();
      renderActiveTab();
      toast('Steuersatz gelöscht.');
    }catch(err){toast(err.message,true);}
  }

  async function deleteSelectedPreset(rows){
    const row=selectedRow('presets',rows);
    if(!row)return toast('Bitte zuerst ein Beleg-Preset auswählen.',true);
    const refs=Number(row.company_count || 0);
    const extra=refs>0 ? `\n\nDieses Preset ist bei ${refs.toLocaleString('de-DE')} Unternehmen hinterlegt. Die Verknüpfungen werden beim Löschen entfernt.` : '';
    if(!confirm(`Beleg-Preset "${row.name || ''}" wirklich löschen?${extra}`))return;
    try{
      await api(`/api/v1/settings/presets/${encodeURIComponent(row.id)}`,{method:'DELETE',body:'{}'});
      state.selected.presets=null;
      await Promise.allSettled([loadPresets(), has('companies.view') ? loadCompanies() : Promise.resolve()]);
      renderActiveTab();
      toast('Beleg-Preset gelöscht.');
    }catch(err){toast(err.message,true);}
  }

  async function deleteSelectedPaymentTerm(rows){
    const row=selectedRow('paymentTerms',rows);
    if(!row)return toast('Bitte zuerst eine Zahlungsbedingung auswählen.',true);
    if(row.is_default)return toast('Die aktuelle Standard-Zahlungsbedingung kann nicht gelöscht werden. Bitte zuerst eine andere als Standard festlegen.',true);
    if(!confirm(`Zahlungsbedingung "${row.name || ''}" wirklich löschen?`))return;
    try{
      await api(`/api/v1/settings/payment-terms/${encodeURIComponent(row.id)}`,{method:'DELETE',body:'{}'});
      state.selected.paymentTerms=null;
      await loadPaymentTerms();
      renderActiveTab();
      toast('Zahlungsbedingung gelöscht.');
    }catch(err){toast(err.message,true);}
  }

  async function deleteSelectedRole(rows){
    const row=selectedRow('roles',rows);
    if(!row)return toast('Bitte zuerst eine Rolle auswählen.',true);
    if(row.protected)return toast('Systemrollen können nicht gelöscht werden.',true);
    if(!confirm(`Rolle "${row.name || ''}" wirklich löschen? Rollen können nur gelöscht werden, wenn sie keinem Benutzer mehr zugewiesen sind.`))return;
    try{
      await api(`/api/v1/roles/${encodeURIComponent(row.id)}`,{method:'DELETE',body:'{}'});
      state.selected.roles=null;
      await loadRoles();
      renderActiveTab();
      toast('Rolle gelöscht.');
    }catch(err){toast(err.message,true);}
  }

  async function deleteSelectedUser(rows){
    const row=selectedRow('users',rows);
    if(!row)return toast('Bitte zuerst einen Benutzer auswählen.',true);
    if(String(row.username || '')==='admin'){
      const otherAdmins=(rows||[]).filter(u=>String(u.username||'')!=='admin' && (u.active===1||u.active===true) && String(u.role||'')==='Administrator').length;
      if(otherAdmins===0)return toast('Der letzte Administrator kann nicht gelöscht werden. Bitte zuerst einen weiteren Benutzer mit Administratorrechten anlegen.',true);
    }
    if(state.user && String(row.username || '')===String(state.user.username || ''))return toast('Der eigene Benutzer kann nicht gelöscht werden.',true);
    if(!confirm(`Benutzer "${row.display_name || row.username || ''}" wirklich löschen? Der Benutzer wird abgemeldet und kann sich danach nicht mehr anmelden.`))return;
    try{
      await api(`/api/v1/users/${encodeURIComponent(row.id)}`,{method:'DELETE',body:'{}'});
      state.selected.users=null;
      await loadUsers();
      renderActiveTab();
      toast('Benutzer gelöscht.');
    }catch(err){toast(err.message,true);}
  }
  function openUnitEditor(row=null){ openModal(row?'Einheit bearbeiten':'Einheit hinzufügen',`<form id="unitForm" class="form-grid"><div class="grid-2"><label>Name<input name="name" value="${escapeHtml(row?.name||'')}" required></label><label>Kurzname<input name="symbol" value="${escapeHtml(row?.symbol||'')}" required></label></div><div class="grid-2"><label>Englischer Name<input name="name_en" value="${escapeHtml(row?.name_en||'')}"></label><label>Englischer Kurzname<input name="symbol_en" value="${escapeHtml(row?.symbol_en||'')}"></label></div><div class="grid-2"><label>Code<input name="code" value="${escapeHtml(row?.code||'')}"></label><label>Kategorie<input name="category" value="${escapeHtml(row?.category||'Allgemein')}"></label></div><label class="check"><input type="checkbox" name="active" ${(row?.active===false||row?.active===0)?'':'checked'}> Aktiv</label><div class="modal-actions"><button type="button" id="cancelModal" class="button">Abbrechen</button><button class="button primary">Speichern</button></div></form>`); $('cancelModal').onclick=closeModal; $('unitForm').onsubmit=async ev=>{ev.preventDefault(); const f=ev.target; const payload=Object.fromEntries(new FormData(f).entries()); payload.category=String(payload.category||'Allgemein').trim()||'Allgemein'; payload.active=Boolean(f.elements.namedItem('active')?.checked); if(row?.id) payload.id=row.id; try{ await api('/api/v1/settings/units',{method:'POST',body:JSON.stringify(payload)}); closeModal(); await refreshUnitsAfterChange('Einheit gespeichert.'); }catch(err){toast(err.message,true);} }; }

  function openTaxEditor(row=null){
    openModal(row?'Steuersatz bearbeiten':'Steuersatz hinzufügen',`<form id="taxForm" class="form-grid"><div class="grid-2"><label>Name<input name="name" value="${escapeHtml(row?.name||'')}"></label><label>Satz %<input name="rate" value="${escapeHtml(row?.rate??19)}"></label></div><label class="check"><input type="checkbox" name="is_default" ${(row?.is_default===true||row?.is_default===1)?'checked':''}> Standard</label><label class="check"><input type="checkbox" name="active" ${(row?.active===false||row?.active===0)?'':'checked'}> Aktiv</label><div class="modal-actions"><button type="button" id="cancelModal" class="button">Abbrechen</button><button class="button primary">Speichern</button></div></form>`);
    $('cancelModal').onclick=closeModal; $('taxForm').onsubmit=async ev=>{ev.preventDefault(); const f=ev.target; const payload=Object.fromEntries(new FormData(f).entries()); payload.rate=toNum(payload.rate); payload.is_default=f.is_default.checked; payload.active=f.active.checked; if(row?.id) payload.id=row.id; try{ await api('/api/v1/settings/taxes',{method:'POST',body:JSON.stringify(payload)}); closeModal(); await loadTaxes(); renderActiveTab(); toast('Steuersatz gespeichert.'); }catch(err){toast(err.message,true);} };
  }
  function openPaymentTermEditor(row=null){
    openModal(row?'Zahlungsbedingung bearbeiten':'Zahlungsbedingung hinzufügen',`<form id="paymentTermForm" class="form-grid"><label>Name<input name="name" value="${escapeHtml(row?.name||'')}"></label><div class="grid-3"><label>Zahlungsziel Tage<input name="payment_days" value="${escapeHtml(row?.payment_days??row?.days??14)}"></label><label>Skonto %<input name="cash_discount_percent" value="${escapeHtml(row?.cash_discount_percent??0)}"></label><label>Skontofrist Tage<input name="cash_discount_days" value="${escapeHtml(row?.cash_discount_days??0)}"></label></div><label class="check"><input type="checkbox" name="is_default" ${(row?.is_default===true||row?.is_default===1)?'checked':''}> Standard</label><label class="check"><input type="checkbox" name="active" ${(row?.active===false||row?.active===0)?'':'checked'}> Aktiv</label><div class="modal-actions"><button type="button" id="cancelModal" class="button">Abbrechen</button><button class="button primary">Speichern</button></div></form>`);
    $('cancelModal').onclick=closeModal; $('paymentTermForm').onsubmit=async ev=>{ev.preventDefault(); const f=ev.target; const payload=Object.fromEntries(new FormData(f).entries()); payload.payment_days=Math.trunc(toNum(payload.payment_days)); payload.cash_discount_percent=toNum(payload.cash_discount_percent); payload.cash_discount_days=Math.trunc(toNum(payload.cash_discount_days)); payload.is_default=f.is_default.checked; payload.active=f.active.checked; if(row?.id) payload.id=row.id; try{ await api('/api/v1/settings/payment-terms',{method:'POST',body:JSON.stringify(payload)}); closeModal(); await loadPaymentTerms(); renderActiveTab(); toast('Zahlungsbedingung gespeichert.'); }catch(err){toast(err.message,true);} };
  }
  function placeholderLegendHtml(kind='document'){
    const groups = kind === 'numbers'
      ? [
          ['Nummernkreis', [
            ['{TYPE}', 'Beleg- oder Bereichstyp, z. B. Rechnung oder Artikel'],
            ['{YEAR}', 'vierstelliges Jahr, z. B. 2026'],
            ['{YEAR2}', 'zweistelliges Jahr, z. B. 26'],
            ['{MONTH}', 'Monat zweistellig, z. B. 08'],
            ['{NUMBER}', 'laufende Nummer ohne feste Länge'],
            ['{NUMBER:05}', 'laufende Nummer mit führenden Nullen, z. B. 00042']
          ]]
        ]
      : kind === 'reminder'
        ? [
            ['Mahnung', [
              ['{RECHNUNG}', 'Rechnungsnummer'],
              ['{KUNDE}', 'Kunden-/Unternehmensname'],
              ['{DATUM}', 'heutiges Datum'],
              ['{FAELLIG}', 'Fälligkeitsdatum der Rechnung'],
              ['{OFFEN}', 'offener Rechnungsbetrag'],
              ['{MAHNSTUFE}', 'aktuelle Mahnstufe'],
              ['{MAHNGEBUEHR}', 'hinterlegte Mahngebühr']
            ]]
          ]
        : [
            ['Beleg / Kunde', [
              ['{BELEGNUMMER}', 'Belegnummer, sobald vorhanden'],
              ['{KUNDENREFERENZ}', 'Kundenreferenz bzw. Bestellnummer des Kunden'],
              ['{BESTELLNUMMER}', 'Bestellnummer des Kunden, wie {KUNDENREFERENZ}'],
              ['{AUFTRAGSNUMMER}', 'Nummer des mit dem Beleg verknuepften Auftrags'],
              ['{KONTRAKTNUMMER}', 'Nummer des Rahmenvertrags zum Auftrag'],
              ['{BELEGART}', 'Rechnung, Lieferschein, Rechnungskorrektur usw.'],
              ['{DATUM}', 'Belegdatum'],
              ['{KUNDE}', 'Kunden-/Unternehmensname'],
              ['{ANSPRECHPARTNER}', 'Ansprechpartner aus den Belegdaten'],
              ['{ANSPRECHPARTNER_EMAIL}', 'E-Mail des Beleg-Ansprechpartners'],
              ['{ANSPRECHPARTNER_TELEFON}', 'Telefon des Beleg-Ansprechpartners'],
              ['{ANSPRECHPARTNER_KONTAKT}', 'Name, E-Mail und Telefon des Beleg-Ansprechpartners, je ein Element pro Zeile']
            ]],
            ['Absender / Footer', [
              ['{ABSENDER_FIRMA}', 'eigener Firmenname'],
              ['{ABSENDER_STRASSE}', 'eigene Straße'],
              ['{ABSENDER_PLZ}', 'eigene PLZ'],
              ['{ABSENDER_ORT}', 'eigener Ort'],
              ['{ABSENDER_TELEFON}', 'eigene Telefonnummer'],
              ['{ABSENDER_EMAIL}', 'eigene E-Mail-Adresse'],
              ['{KONTAKTANGABEN}', 'Telefon und E-Mail, je ein Element pro Zeile'],
              ['{BANKDATEN}', 'Bank, IBAN und BIC, je ein Element pro Zeile'],
              ['{FIRMENANGABEN}', 'USt-ID, Handelsregister und Geschäftsführung, je ein Element pro Zeile'],
              ['{BANK}', 'Bankname'],
              ['{IBAN}', 'IBAN'],
              ['{BIC}', 'BIC'],
              ['{UST_ID}', 'USt-IdNr.'],
              ['{HANDELSREGISTER}', 'Handelsregister'],
              ['{GESCHAEFTSFUEHRUNG}', 'Geschäftsführung'],
              ['{STEUERNUMMER}', 'Steuernummer, nur falls bewusst gewünscht']
            ]],
            ['Zahlung', [
              ['{FAELLIG}', 'Fälligkeitsdatum'],
              ['{BETRAG}', 'Belegbetrag'],
              ['{OFFEN}', 'offener Betrag'],
              ['{SKONTO_PROZENT}', 'Skontosatz'],
              ['{SKONTO_BETRAG}', 'Zahlbetrag nach Skonto (brutto, in Euro)'],
              ['{SKONTO_DATUM}', 'Skontofrist als Datum'],
              ['{ZAHLUNGSBEDINGUNGEN}', 'Komplette automatische Zahlungsbedingung mit oder ohne Skonto'],
              ['{SKONTO_TEXT}', 'Komplette automatische Zahlungsbedingung (auch ohne Skonto)']
            ]]
          ];
    return `<div class="placeholder-legend"><div><b>Platzhalter-Legende</b><span>Diese Werte können in geschweiften Klammern in Template-Texten verwendet werden.</span></div><div class="placeholder-legend-grid">${groups.map(([title,items])=>`<section><h4>${escapeHtml(title)}</h4>${items.map(([code,label])=>`<p><code>${escapeHtml(code)}</code><span>${escapeHtml(label)}</span></p>`).join('')}</section>`).join('')}</div></div>`;
  }

  function openPresetEditor(row=null){
    void openBelegDesigner({row});return;
  }
  function openLegacyPresetEditor(row=null){
    const taxOptions=(state.cache.taxes||[]).map(t=>`<option value="${escapeHtml(t.rate)}" ${String(row?.default_tax_rate??'')===String(t.rate)?'selected':''}>${escapeHtml(t.name)} · ${escapeHtml(t.rate)} %</option>`).join('');
    const footerColumns=parseFooterColumns(row?.footer_text||'');
    const footerDefaults=footerColumns || defaultFooterColumns();
    const footerMode=!footerColumns ? 'free' : (String(footerColumns.payment2||'').trim() ? 'columns4' : 'columns');
    openModal(row?'Beleg-Preset bearbeiten':'Beleg-Preset hinzufügen',`<form id="presetForm" class="form-grid"><div class="grid-2"><label>Name<input name="name" value="${escapeHtml(row?.name||'')}"></label><label>Gilt für<select name="applies_to"><option>Alle Belege</option><option>Rechnung</option><option>Lieferschein</option><option>Gutschrift</option><option>Auftragsbestätigung</option><option>Mahnung</option></select></label></div>${placeholderLegendHtml('document')}<label>Einleitung<textarea name="intro_text">${escapeHtml(row?.intro_text||'')}</textarea></label><label id="presetPaymentText">Zahlungsbedingungen Vorlage<textarea name="payment_text">${escapeHtml(row?.payment_text||'')}</textarea></label><label>Skontobedingungen Vorlage<textarea name="skonto_text">${escapeHtml(row?.skonto_text||'')}</textarea></label><section class="footer-layout-card"><div class="section-title-row"><div><h3>Fußbereich</h3><p class="muted">Freier Text oder übliche dreispaltige Rechnungsaufteilung. Mehrteilige Platzhalter wie {BANKDATEN} oder {FIRMENANGABEN} setzen jedes Element auf eine eigene Zeile.</p></div><label>Darstellung<select name="footer_layout"><option value="free">Freier Text</option><option value="columns">3 Spalten</option><option value="columns4">4 Spalten mit zweiter Bank</option></select></label></div><label id="presetFooterFree">Freier Fußtext<textarea name="footer_text_free">${escapeHtml(footerColumns?'':(row?.footer_text||''))}</textarea></label><div id="presetFooterColumns" class="footer-columns-editor grid-3"><label>Kontakt<textarea name="footer_contact">${escapeHtml(footerDefaults.contact||'')}</textarea><span class="field-hint">z. B. {KONTAKTANGABEN}</span></label><label>Zahlungsinfos<textarea name="footer_payment">${escapeHtml(footerDefaults.payment||'')}</textarea><span class="field-hint">z. B. {BANKDATEN}</span></label><label class="footer-fourth-column">Zahlungsinfos 2<textarea name="footer_payment2">${escapeHtml(footerDefaults.payment2||'')}</textarea><span class="field-hint">z. B. {BANKDATEN2} für eine zweite Bankverbindung</span></label><label>Handelsregister<textarea name="footer_legal">${escapeHtml(footerDefaults.legal||'')}</textarea><span class="field-hint">z. B. {FIRMENANGABEN}</span></label></div></section><label class="check"><input type="checkbox" name="is_default" ${(row?.is_default===true||row?.is_default===1)?'checked':''}> Standard für diesen Belegtyp</label><label class="check"><input type="checkbox" name="active" ${(row?.active===false||row?.active===0)?'':'checked'}> Aktiv</label><div class="modal-actions"><button type="button" id="cancelModal" class="button">Abbrechen</button><button class="button primary">Speichern</button></div></form>`, true);
    const form=$('presetForm'); form.applies_to.value=row?.applies_to||'Alle Belege'; form.footer_layout.value=footerMode; $('cancelModal').onclick=closeModal;
    const englishFilled=['intro_text_en','payment_text_en','skonto_text_en','footer_text_en'].some(key=>String(row?.[key]||'').trim());
    const englishPanel=document.createElement('details');
    englishPanel.className='language-variant-panel';
    englishPanel.open=englishFilled;
    englishPanel.innerHTML=`<summary>Englische Variante dieses Presets ${englishFilled?'':'(optional)'}</summary><p class="muted">Diese Texte gehören fest zu diesem Preset und werden ausschließlich bei englischen Belegen verwendet. Es wird kein zusätzliches Preset angelegt.</p><label>Introduction<textarea name="intro_text_en">${escapeHtml(row?.intro_text_en||'')}</textarea></label><label data-english-payment>Payment terms template<textarea name="payment_text_en">${escapeHtml(row?.payment_text_en||'')}</textarea></label><label data-english-skonto>Cash discount terms template<textarea name="skonto_text_en">${escapeHtml(row?.skonto_text_en||'')}</textarea></label><label>English footer<textarea name="footer_text_en" placeholder="Die gleichen Platzhalter und [[FOOTER_COLUMNS]]-Blöcke wie im deutschen Fußtext sind möglich.">${escapeHtml(row?.footer_text_en||'')}</textarea></label>`;
    form.querySelector('.footer-layout-card')?.insertAdjacentElement('afterend',englishPanel);
    const toggleFinancial=()=>{
      const nf=isNonFinancialDocument(form.applies_to.value), credit=isCreditDocument(form.applies_to.value);
      $('presetPaymentText').classList.toggle('hidden',nf||credit);
      englishPanel.querySelector('[data-english-payment]')?.classList.toggle('hidden',nf||credit);
      englishPanel.querySelector('[data-english-skonto]')?.classList.toggle('hidden',credit);
    };
    let columns=form.footer_layout.value!=='free';
    const toggleFooterLayout=()=>{
      columns=form.footer_layout.value!=='free';
      $('presetFooterFree')?.classList.toggle('hidden',columns);
      $('presetFooterColumns')?.classList.toggle('hidden',!columns);
    };
    form.applies_to.addEventListener('change',toggleFinancial); toggleFinancial();
    form.footer_layout.addEventListener('change',toggleFooterLayout); toggleFooterLayout();
    form.onsubmit=async ev=>{ ev.preventDefault(); const f=ev.target; const payload=Object.fromEntries(new FormData(f).entries()); const nf=isNonFinancialDocument(payload.applies_to), credit=isCreditDocument(payload.applies_to), textOnly=nf||credit; payload.default_tax_rate=null; payload.payment_days=0; payload.cash_discount_percent=0; payload.cash_discount_days=0; payload.payment_text=textOnly?'':(payload.payment_text||''); payload.payment_text_en=textOnly?'':(payload.payment_text_en||''); payload.skonto_text=credit?'':(payload.skonto_text||''); payload.skonto_text_en=credit?'':(payload.skonto_text_en||''); payload.footer_text=columns?footerColumnsTemplate({contact:payload.footer_contact,payment:payload.footer_payment,payment2:form.footer_layout.value==='columns4'?(payload.footer_payment2||''):'',legal:payload.footer_legal}):(payload.footer_text_free||''); delete payload.footer_layout; delete payload.footer_text_free; delete payload.footer_contact; delete payload.footer_payment; delete payload.footer_payment2; delete payload.footer_legal; payload.is_default=f.is_default.checked; payload.active=f.active.checked; if(row?.id)payload.id=row.id; try{await api('/api/v1/settings/presets',{method:'POST',body:JSON.stringify(payload)});closeModal();await loadPresets();renderActiveTab();toast('Beleg-Preset gespeichert.');}catch(err){toast(err.message,true);} };
  }
  function openNumberSequenceEditor(row){
    if(!row) return toast('Bitte einen Nummernkreis auswählen.',true);
    const preview=row.next_preview||'';
    openModal('Nummernkreis bearbeiten',`<form id="numberSequenceForm" class="form-grid"><label>Bereich<input name="doc_type" value="${escapeHtml(row.doc_type||'')}" disabled></label>${placeholderLegendHtml('numbers')}<div class="grid-3"><label>Muster<input name="pattern" value="${escapeHtml(row.pattern||'')}"><span class="field-hint">Das Muster muss {NUMBER} enthalten.</span></label><label>Startnummer<input name="start_number" type="number" min="1" step="1" value="${escapeHtml(row.start_number??row.next_number??1)}"><span class="field-hint">Feste Untergrenze.</span></label><label>Zurücksetzung<select name="reset_mode"><option value="jährlich">jährlich</option><option value="monatlich">monatlich</option><option value="nie">nie</option></select><span class="field-hint">Bei Jahres-/Monatswechsel beginnt die neue Periode wieder bei 1.</span></label></div><label>Nächste freie Nummer<input value="${escapeHtml(preview)}" disabled><span class="field-hint">Aus vorhandenen Daten berechnet.</span></label><div id="numberSequencePreview"></div><label class="check"><input type="checkbox" name="active" ${(row?.active===false||row?.active===0)?'':'checked'}> Aktiv</label><div class="modal-actions"><button type="button" id="cancelModal" class="button">Abbrechen</button><button class="button primary">Speichern</button></div></form>`);
    const form=$('numberSequenceForm'); form.reset_mode.value=row.reset_mode||'jährlich'; $('cancelModal').onclick=closeModal;
    const previewBox=$('numberSequencePreview');
    const nextPreviewField=[...form.querySelectorAll('input:disabled')].find(el=>!el.name);
    const refreshPreview=()=>{
      if(!previewBox) return;
      const liveNext=sequenceNextPreviewValue(form.pattern.value,form.start_number.value,row.next_preview,row.doc_type);
      if(nextPreviewField)nextPreviewField.value=liveNext;
      previewBox.innerHTML=sequencePreviewHtml(form.pattern.value, form.start_number.value, form.reset_mode.value, liveNext, row.doc_type);
    };
    ['input','change'].forEach(evt=>{
      form.pattern?.addEventListener(evt,refreshPreview);
      form.start_number?.addEventListener(evt,refreshPreview);
      form.reset_mode?.addEventListener(evt,refreshPreview);
    });
    refreshPreview(); form.onsubmit=async ev=>{ev.preventDefault(); const payload=Object.fromEntries(new FormData(form).entries()); payload.start_number=Math.max(1,Math.trunc(toNum(payload.start_number,1))); payload.active=form.active.checked; try{ await api(`/api/v1/settings/number-sequences/${encodeURIComponent(row.doc_type)}`,{method:'POST',body:JSON.stringify(payload)}); closeModal(); await loadNumberSequences(); renderActiveTab(); toast('Nummernkreis gespeichert.'); }catch(err){toast(err.message,true);} };
  }
  function renderSettingsNumberSeries(box){
    const series=state.cache.articleSeries||[];
    // Gleiche Kopfzeilen wie in allen anderen Tabs: normale Schriftgroesse,
    // keine Grossbuchstaben und ein Abstand zur Tabelle.
    box.innerHTML=`<section class="card table-section-card"><div class="table-section-heading"><div><h3>Artikelspezifische Nummernkreise</h3><p class="muted">Eigene Kreise für Artikel, zum Beispiel je Material. Jeder Kreis zählt unabhängig weiter und wird beim Anlegen eines Artikels ausgewählt.</p></div></div>${renderTable('articleSeries',series,{localTable:true})}</section><section class="card table-section-card"><div class="table-section-heading"><div><h3>Nummernkreise</h3><p class="muted">Die festen Nummernkreise aller übrigen Bereiche wie Belege, Aufträge und Stammdaten.</p></div></div>${renderTable('numberSequences',state.cache.numberSequences||[])}</section>`;
    wireTable('articleSeries',series,openArticleSeriesEditor,{clearSelectionKeys:['numberSequences']});
    wireTable('numberSequences',state.cache.numberSequences||[],openNumberSequenceEditor,{clearSelectionKeys:['articleSeries']});
  }
  /** Muster wie der Server formatieren: {TYPE}, {YEAR}, {YEAR2}, {MONTH}, {NUMBER:0N}. */
  function formatSequenceNumber(pattern, number, when, seriesName){
    const value=String(pattern||'')
      .replace(/\{TYPE\}/g, seriesName||'Artikel')
      .replace(/\{YEAR\}/g, String(when.getFullYear()))
      .replace(/\{YEAR2\}/g, String(when.getFullYear()).slice(-2))
      .replace(/\{MONTH\}/g, String(when.getMonth()+1).padStart(2,'0'));
    return value.replace(/\{NUMBER(?::0?(\d+))?\}/g, (_match,width)=>String(number).padStart(Number(width||0),'0'));
  }
  /** Muster als Regex mit genau einer Capture-Gruppe fuer die laufende Zahl. */
  function sequencePatternRegex(pattern, when, seriesName){
    const source=String(pattern||'');
    const any=/\{NUMBER(?::0?\d+)?\}/g;
    if(!any.test(source)) return null;
    const literal=part=>part
      .replace(/\{TYPE\}/g, String(seriesName||'Artikel'))
      .replace(/\{YEAR\}/g, String(when.getFullYear()))
      .replace(/\{YEAR2\}/g, String(when.getFullYear()).slice(-2))
      .replace(/\{MONTH\}/g, String(when.getMonth()+1).padStart(2,'0'))
      .replace(/[.*+?^${}()|[\]\\]/g,'\\$&');
    const parts=[]; let last=0; let match;
    while((match=any.exec(source))!==null){
      parts.push(literal(source.slice(last,match.index)));
      parts.push('(\\d+)');
      last=match.end();
    }
    parts.push(literal(source.slice(last)));
    try{ return new RegExp('^'+parts.join('')+'$'); }catch(err){ return null; }
  }
  /**
   * Zaehlerstand aus einer bereits vergebenen Nummer zurueckrechnen.
   * Nur wenn die Nummer zum aktuellen Muster passt, wird sie verwendet -
   * sonst beginnt die Vorschau bei der Startnummer.
   */
  function sequenceCounterFromNumber(pattern, number, when, seriesName){
    const value=String(number||'').trim();
    if(!value) return null;
    const regex=sequencePatternRegex(pattern, when, seriesName);
    if(!regex) return null;
    const match=regex.exec(value);
    if(!match) return null;
    const parsed=Number(match[1]);
    return Number.isFinite(parsed) ? parsed : null;
  }
  function sequenceNextPreviewValue(pattern,startNumber,actualNext,seriesName){
    const start=Math.max(1,Math.trunc(toNum(startNumber,1))||1);
    const today=new Date();
    const base=sequenceCounterFromNumber(pattern,actualNext,today,seriesName);
    return formatSequenceNumber(pattern,base!==null&&base>=start?base:start,today,seriesName);
  }
  /**
   * Vorschau der kommenden Nummern eines Nummernkreises - fuer Artikelkreise
   * und die uebrigen Bereiche (Rechnung, Auftrag, ...) identisch, weil der
   * Server beide gleich behandelt.
   * Die aktuelle Periode beginnt bei der bereits vergebenen Nummer, sonst bei
   * der Startnummer. Bei jaehrlicher oder monatlicher Zuecksetzung beginnt die
   * neue Periode - genau wie im Server - wieder bei 1. Ohne Zuecksetzung
   * laeuft die Nummer einfach weiter.
   */
  function sequencePreviewHtml(pattern, startNumber, resetMode, actualNext, seriesName){
    const start=Math.max(1, Math.trunc(toNum(startNumber,1))||1);
    const today=new Date();
    const base=sequenceCounterFromNumber(pattern, actualNext, today, seriesName);
    const from=base&&base>=start ? base : start;
    const current=[];
    for(let i=0;i<5;i+=1) current.push(formatSequenceNumber(pattern, from+i, today, seriesName));
    const resets=resetMode==='jährlich' || resetMode==='monatlich';
    let switchTitle=resetMode==='jährlich' ? 'Ab Jahreswechsel' : 'Ab Monatswechsel';
    let nextWhen=resetMode==='jährlich' ? new Date(today.getFullYear()+1, today.getMonth(), 1) : new Date(today.getFullYear(), today.getMonth()+1, 1);
    let afterSwitch=[];
    let note='';
    const usesPeriod=/\{(YEAR|YEAR2|MONTH)\}/.test(String(pattern||''));
    if (resets && usesPeriod) {
      // Nur wenn das Muster Jahr oder Monat enthaelt, aendern sich die Nummern
      // zum Periodenwechsel - dann startet die Zaehlung bei 1.
      for(let i=0;i<3;i+=1) afterSwitch.push(formatSequenceNumber(pattern, 1+i, nextWhen, seriesName));
      note = 'Zurücksetzung auf „'+(resetMode==='jährlich'?'jährlich':'monatlich')+'“: Das Muster enthält '
        +(resetMode==='jährlich'?'das Jahr':'den Monat')
        +', daher startet die neue Periode mit 1.';
    } else if (resets) {
      // Ohne Jahr/Monat im Muster treffen die neuen Nummern auf dieselbe Serie
      // wie die alten: Die Zaehlung laeuft genau wie der Server weiter.
      switchTitle='Fortsetzung';
      for(let i=5;i<8;i+=1) afterSwitch.push(formatSequenceNumber(pattern, from+i, today, seriesName));
      note='Zurücksetzung auf „'+(resetMode==='jährlich'?'jährlich':'monatlich')
        +'“ ist gesetzt, das Muster enthält aber weder Jahr noch Monat. Deshalb bleibt die Nummer unverändert und die Zählung läuft weiter. Für eine echte jährliche Nummerierung {YEAR} oder {YEAR2} ins Muster aufnehmen.';
    } else {
      switchTitle='Fortsetzung';
      for(let i=5;i<8;i+=1) afterSwitch.push(formatSequenceNumber(pattern, from+i, today, seriesName));
      note='Zurücksetzung ist auf „nie“ gestellt: Die Nummern laufen ohne Unterbrechung weiter.';
    }
    // Die gespeicherte Nummer laesst sich nur rueckwaerts lesen, wenn sie zum
    // Muster passt und ihre Ziffern eindeutig sind ("V2026100" laesst sich z. B.
    // nicht in Monat und Zahl trennen). Sonst verweist die Vorschau auf die
    // Startnummer und benennt das offen, statt eine Zahl zu behaupten.
    const actual=String(actualNext||'').trim();
    const actualFits=!!actual && sequenceCounterFromNumber(pattern, actual, today, seriesName)!==null;
    const actualRow=`<div class="series-preview-row"><span>Wird als Nächstes vergeben</span><b>${escapeHtml(actualFits?actual:current[0])}</b></div>`;
    return `<div class="series-preview"><div class="series-preview-title">Vorschau der kommenden Nummern</div>
      ${actualRow}
      <div class="series-preview-row"><span>Aktuelle Periode</span><b>${current.map(n=>escapeHtml(n)).join(' · ')}</b></div>
      <div class="series-preview-row"><span>${escapeHtml(switchTitle)}</span><b>${afterSwitch.map(n=>escapeHtml(n)).join(' · ')}</b></div>
      <p class="series-preview-note">${escapeHtml(note)}</p>
      ${actual && !actualFits ? `<p class="series-preview-note">Hinweis: Die bisher berechnete Nummer ${escapeHtml(actual)} passt nicht zum Muster oder lässt sich nicht eindeutig zurückrechnen. Die Vorschau oben startet deshalb bei der Startnummer. Nach dem Speichern wird neu berechnet.</p>` : ''}</div>`;
  }

  function openArticleSeriesEditor(row){
    const editing=Boolean(row?.id);
    const series=activeArticleSeries();
    const isDefaultSeries=(state.cache.articleSeries||[]).find(s=>s.is_default);
    const preselect=editing?String(row.id):'';
    openModal(editing?`Nummernkreis bearbeiten · ${row.name}`:'Neuer Artikel-Nummernkreis', `<form id="articleSeriesForm" class="form-grid"><div class="grid-3"><label>Name<input name="name" value="${escapeHtml(row?.name||'')}" required><span class="field-hint">z. B. „Material 1"</span></label><label>Muster<input name="pattern" value="${escapeHtml(row?.pattern||'ART-{NUMBER:05}')}"><span class="field-hint">Muss {NUMBER} enthalten, z. B. Y{NUMBER:04}.</span></label><label>Startnummer<input name="start_number" type="number" min="1" step="1" value="${escapeHtml(row?.start_number??row?.next_number??1)}"><span class="field-hint">z. B. 5001 für Y5001.</span></label></div><div class="grid-2"><label>Zurücksetzung<select name="reset_mode"><option value="nie">nie</option><option value="jährlich">jährlich</option><option value="monatlich">monatlich</option></select><span class="field-hint">Neue Periode beginnt bei 1.</span></label><label>Nächste Nummer<input value="${escapeHtml(row?.next_preview||'')}" disabled><span class="field-hint">Aus den Artikeln dieses Kreises berechnet.</span></label></div><div id="articleSeriesPreview"></div><label class="check"><input type="checkbox" name="active" ${(row&&(row.active===false||row.active===0))?'':'checked'}> Aktiv</label><label class="check"><input type="checkbox" name="is_default" ${row?.is_default?'':''} ${isDefaultSeries&&!editing?'disabled':''}> Standardkreis für neue Artikel${isDefaultSeries&&!editing?' (bereits gesetzt: '+escapeHtml(isDefaultSeries.name)+')':''}</label><div class="modal-actions"><button type="button" id="cancelModal" class="button">Abbrechen</button><button class="button primary">Speichern</button></div></form>`);
    const form=$('articleSeriesForm');
    form.reset_mode.value=row?.reset_mode||'nie';
    $('cancelModal').onclick=closeModal;
    const previewBox=$('articleSeriesPreview');
    const nextPreviewField=[...form.querySelectorAll('input:disabled')].find(el=>!el.name);
    const refreshPreview=()=>{
      if(!previewBox)return;
      const liveNext=sequenceNextPreviewValue(form.pattern.value,form.start_number.value,row?.next_preview,form.name.value);
      if(nextPreviewField)nextPreviewField.value=liveNext;
      previewBox.innerHTML=sequencePreviewHtml(form.pattern.value, form.start_number.value, form.reset_mode.value, liveNext, form.name.value);
    };
    ['input','change'].forEach(evt=>{
      form.pattern?.addEventListener(evt,refreshPreview);
      form.start_number?.addEventListener(evt,refreshPreview);
      form.name?.addEventListener(evt,refreshPreview);
      form.reset_mode?.addEventListener(evt,refreshPreview);
    });
    refreshPreview();
    form.onsubmit=async ev=>{
      ev.preventDefault();
      const payload=Object.fromEntries(new FormData(form).entries());
      payload.start_number=Math.max(1,Math.trunc(toNum(payload.start_number,1)));
      payload.active=form.active.checked;
      payload.is_default=form.is_default.checked;
      if(editing) payload.id=row.id;
      try{ await api('/api/v1/settings/article-number-series',{method:'POST',body:JSON.stringify(payload)}); closeModal(); await loadArticleSeries(); renderActiveTab(); toast('Artikel-Nummernkreis gespeichert.'); }catch(err){toast(err.message,true);}
    };
  }
  async function deleteArticleSeries(row){
    if(!row) return;
    if(!confirm(`Nummernkreis „${row.name}" wirklich löschen?`))return;
    try{ await api(`/api/v1/settings/article-number-series/${encodeURIComponent(row.id)}`,{method:'DELETE'}); await loadArticleSeries(); renderActiveTab(); toast('Nummernkreis gelöscht.'); }catch(err){toast(err.message,true);}
  }
  function articleSeriesOptionsHtml(selected){
    const rows=activeArticleSeries();
    // "Nächste Nummer" je Kreis, damit vor dem Speichern sichtbar ist, was
    // der Kreis als Nächstes vergibt. Die Nummer wird hier nur angezeigt und
    // nicht reserviert.
    const nextOf = series => String(series?.next_preview||'').trim();
    const withNext = (label, series) => nextOf(series) ? `${label} → ${nextOf(series)}` : label;
    const general = (state.cache.numberSequences||[]).find(row => row.doc_type==='Artikel Allgemein' || row.doc_type==='Artikel');
    const defaultSeries=rows.find(s=>s.is_default);
    const standardLabel = defaultSeries
      ? `Standard: ${defaultSeries.name||'Nummernkreis der Einstellungen'}`
      : (general ? `Standard: ${general.doc_type==='Artikel'?'Artikel Allgemein':general.doc_type}` : 'Nummernkreis der Einstellungen');
    const standardNext = nextOf(defaultSeries) || nextOf(general);
    const options = [`<option value="">${escapeHtml(withNext(standardLabel, defaultSeries||general))}</option>`]
      .concat(rows.map(s=>`<option value="${escapeHtml(s.id)}" ${String(selected||'')===String(s.id)?'selected':''}>${escapeHtml(withNext(`${s.name} · ${s.pattern||''}`, s))}</option>`));
    return options.join('');
  }
  function escNumHint(series){
    if(!series) return 'Nummernkreis der Einstellungen';
    return `${series.name||'Standard'}: ${series.next_preview||'—'}`;
  }
  /** Naechste Nummer eines Nummernkreises fuer Anzeigen ausserhalb des Dropdowns. */
  function articleSeriesNextNumber(series){
    if(series && String(series.next_preview||'').trim()) return String(series.next_preview).trim();
    const general=(state.cache.numberSequences||[]).find(row => row.doc_type==='Artikel Allgemein' || row.doc_type==='Artikel');
    return String(general?.next_preview||'').trim();
  }
  function openReminderPresetEditor(row){
    if(!row) return toast('Bitte eine Mahnstufe auswählen.',true);
    openModal('Mahnstufe bearbeiten',`<form id="reminderPresetForm" class="form-grid"><div class="grid-3"><label>Stufe<input name="level" value="${escapeHtml(row.level||'')}" disabled><span class="field-hint">Wird automatisch aus der bisherigen Mahnhistorie bestimmt.</span></label><label>Name<input name="name" value="${escapeHtml(row.name||'')}"><span class="field-hint">Interne Bezeichnung der Mahnstufe.</span></label><label>Mahngebühr<input name="fee" value="${escapeHtml(row.fee??0)}"><span class="field-hint">Wird zum offenen Rechnungsbetrag addiert.</span></label></div>${placeholderLegendHtml('reminder')}<label>Standardtext<textarea name="text">${escapeHtml(row.text||'')}</textarea><span class="field-hint">Dieser Text wird beim Erstellen der Mahnung in den Beleg übernommen und kann dort vor dem Abschluss noch bearbeitet werden.</span></label><details class="language-variant-panel" ${String(row.text_en||'').trim()?'open':''}><summary>Englische Variante dieser Mahnstufe</summary><label>Reminder text<textarea name="text_en">${escapeHtml(row.text_en||'')}</textarea></label></details><label class="check"><input type="checkbox" name="active" ${(row?.active===false||row?.active===0)?'':'checked'}> Mahnstufe aktiv und verwendbar</label><div class="modal-actions"><button type="button" id="cancelModal" class="button">Abbrechen</button><button class="button primary">Speichern</button></div></form>`);
    const form=$('reminderPresetForm'); $('cancelModal').onclick=closeModal; form.onsubmit=async ev=>{ev.preventDefault(); const payload=Object.fromEntries(new FormData(form).entries()); payload.fee=toNum(payload.fee); payload.active=form.active.checked; try{ await api(`/api/v1/settings/reminders/${encodeURIComponent(row.level)}`,{method:'POST',body:JSON.stringify(payload)}); closeModal(); await loadReminderPresets(); renderActiveTab(); toast('Mahnstufe gespeichert.'); }catch(err){toast(err.message,true);} };
  }
  function renderSimpleSettings(box,key,rows,title){ box.innerHTML=settingsIntroHtml(key)+renderTable(key,rows); const editors={taxes:openTaxEditor,presets:openPresetEditor,paymentTerms:openPaymentTermEditor,numberSequences:openNumberSequenceEditor,reminderPresets:openReminderPresetEditor}; wireTable(key,rows,editors[key]); }
  function renderSettingsAudit(box){ const rows=state.cache.audit||[]; box.innerHTML=settingsIntroHtml('audit')+renderTable('audit',rows); wireTable('audit',rows); }
  async function loadRecycleBin(){
    const d=await api('/api/v1/recycle-bin');
    state.cache.recycleBinCompanies=d.companies||[];
    state.cache.recycleBinProducts=d.products||[];
    return d;
  }
  function recycleBinEntries(){ return (state.cache.recycleBinCompanies||[]).concat(state.cache.recycleBinProducts||[]); }
  function renderSettingsRecycleBin(box){
    const rows=recycleBinEntries();
    box.innerHTML=settingsIntroHtml('recycleBin')
      +`<section class="card"><h3>Gelöschte Unternehmen (${rows.filter(r=>r.kind==='company').length})</h3><p class="muted">Aus Listen und Editoren sind sie bereits ausgeblendet. Archivierte Aufträge zeigen den Namen mit dem Zusatz „(gelöscht)“.</p>${renderTable('recycleBin',rows.filter(r=>r.kind==='company'),{localTable:true})}</section>`
      +`<section class="card"><h3>Gelöschte Artikel (${rows.filter(r=>r.kind==='product').length})</h3><p class="muted">Bestände und Lagerhistorie bleiben erhalten; die Lagerhistorie zeigt den Artikel als „(gelöscht)“ an.</p>${renderTable('recycleBin',rows.filter(r=>r.kind==='product'),{localTable:true})}</section>`;
    wireTable('recycleBin',rows,null,{localTable:true});
  }
  async function restoreRecycleEntry(rows){
    const row=selectedRow('recycleBin',rows);
    if(!row||!row.id)return toast('Bitte zuerst einen Eintrag auswählen.',true);
    const isCompany=row.kind==='company';
    const label=[row.sku||row.article_number||row.customer_number||row.supplier_number||row.number,row.name].filter(Boolean).join(' · ');
    if(!confirm(`Diesen Eintrag wiederherstellen?\n\n${label}\n\nEr erscheint danach wieder in den normalen Listen.`))return;
    try{
      await api(isCompany?`/api/v1/recycle-bin/companies/${row.id}/restore`:`/api/v1/recycle-bin/products/${row.id}/restore`,{method:'POST'});
      delete state.selected.recycleBin;
      await loadRecycleBin();
      await Promise.allSettled([loadCompanies(),loadProducts(),loadStock()]);
      renderActiveTab();
      toast(isCompany?'Unternehmen wiederhergestellt.':'Artikel wiederhergestellt.');
    }catch(err){toast(err.message,true);}
  }
  async function purgeRecycleEntry(rows){
    const row=selectedRow('recycleBin',rows);
    if(!row||!row.id)return toast('Bitte zuerst einen Eintrag auswählen.',true);
    const isCompany=row.kind==='company';
    const label=[row.sku||row.article_number||row.customer_number||row.supplier_number||row.number,row.name].filter(Boolean).join(' · ');
    const blockers=row.active_blockers||[];
    if(blockers.length)return toast(`Endgültig löschen ist erst möglich, wenn keine aktiven Belege mehr gebucht sind (${blockers.join('; ')}).`,true);
    if(!confirm(`ENDGÜLTIG löschen?\n\n${label}\n\nDas kann nicht widerrufen werden. Der Eintrag und seine Stammdaten/Anhänge werden endgültig entfernt; historische Belege bleiben unverändert bestehen.`))return;
    try{
      await api(isCompany?`/api/v1/recycle-bin/companies/${row.id}/purge`:`/api/v1/recycle-bin/products/${row.id}/purge`,{method:'POST'});
      delete state.selected.recycleBin;
      await loadRecycleBin();
      renderActiveTab();
      toast(isCompany?'Unternehmen endgültig gelöscht.':'Artikel endgültig gelöscht.');
    }catch(err){toast(err.message,true);}
  }

  async function restoreSession() {
    if (!state.token) return false;
    try {
      const data = await api('/api/v1/session');
      state.database = data.database || state.database;
      state.user = data.user || state.user;
      state.permissions = data.permissions || data.user?.permissions || state.permissions || [];
      state.sessionExpiresAt = data.expires_at || state.sessionExpiresAt || '';
      persistSession();
      scheduleSessionExpiry();
      return true;
    } catch (err) {
      if (!err.sessionHandled) {
        $('loginMessage').textContent = `Sitzung konnte nicht geprüft werden: ${err.message}`;
      }
      return false;
    }
  }

  function checkLocalSessionExpiry() {
    if (!state.token || !state.sessionExpiresAt) return;
    const expiresMs = Date.parse(state.sessionExpiresAt);
    if (Number.isFinite(expiresMs) && expiresMs <= Date.now()) {
      void invalidateClientSession('Die Sitzung ist abgelaufen. Bitte erneut anmelden.');
    }
  }

  window.matchMedia('(prefers-color-scheme: dark)').addEventListener('change',()=>{if(state.theme==='system')applyTheme('system',false);});
  window.addEventListener('myoffice-design-changed', () => {
    $('purchaseForm')?.__refreshPurchaseDesign?.().catch(error=>toast(error.message,true));
  });
  window.addEventListener('focus', checkLocalSessionExpiry);
  document.addEventListener('visibilitychange', () => { if (!document.hidden) checkLocalSessionExpiry(); });

  async function init(){
    // Statischer Ribbon-Button (Aktualisieren) bekommt dasselbe Bootstrap-Icon
    // wie die dynamischen Aktionen, statt eines Text-Glyphs.
    const refreshIcon = $('refreshBtn')?.querySelector('.ribbon-command-icon');
    if (refreshIcon && !refreshIcon.querySelector('svg')) refreshIcon.innerHTML = ribbonIconHtml('bi-arrow-counterclockwise');
    restoreInterfaceScale();
    applyTheme(state.theme, false);
    applyAccentColor(state.accentColor, false);
    await loadDatabases();
    if(window.myofficeDesktop?.mode==='local'){
      state.token='desktop-local';
      const local=await api('/api/v1/session');
      state.database=local.database;state.user=local.user;state.permissions=local.permissions;state.sessionExpiresAt='';
      persistSession();await bootstrapAfterLogin();return;
    }
    if (state.token && state.user) {
      const restored = await restoreSession();
      if (restored) { restoreBrowserPreference(); await Promise.all([loadInterfaceScale(),loadBrowserPreference()]); await bootstrapAfterLogin(); }
      return;
    }
    setSessionUI();
  }
  window.MyOfficeAppearance={apply(values){if(values.theme){state.theme=values.theme;applyTheme(values.theme,false);}if(values.accent){state.accentColor=values.accent;applyAccentColor(values.accent,false);}}};

  async function openBelegDesigner(options={}){
    try{
      await Promise.all([loadDocumentSender(),loadPresets()]);
      if(options.row?.id)options.row=(state.cache.presets||[]).find(row=>row.id===options.row.id)||options.row;
      const company=options.company?{...options.company,...((options.company.addresses||[]).find(a=>a.is_default)||(options.company.addresses||[])[0]||{}),name:options.company.name}:{name:'Musterkunde GmbH',street:'Beispielstraße 12',postal_code:'10115',city:'Berlin',country:'Deutschland'};
      if(options.companyId&&!String(options.row?.name||'').startsWith('Unternehmen '+options.companyId+' ·')){options.row={...options.row};for(const key of ['payment_text','skonto_text','delivery_terms','payment_text_en','skonto_text_en','delivery_terms_en'])if(company[key])options.row[key]=company[key];}
      const sample={number:'BEISPIEL-2026-0001',created_at:today(),due_date:addDaysIso(today(),14),language:'de',intro_text:'Vielen Dank für Ihren Auftrag. Wir berechnen Ihnen folgende Leistungen:',payment_text:'Zahlbar innerhalb von 14 Tagen ohne Abzug.',skonto_text:'',footer_text:'Ihr Unternehmen · Musterstraße 1 · 10115 Berlin',company_id:options.companyId||'sample',recipient_snapshot:{company_name:company.name,street:company.street||'Beispielstraße 12',postal_code:company.postal_code||'10115',city:company.city||'Berlin',country:company.country||'Deutschland'}};
      const items=[{description:'Beratung und Konzeption',article_number:'ART-001',quantity:2,unit:'Std.',unit_price:95,tax_rate:19},{description:'Umsetzung nach Vereinbarung',article_number:'ART-002',quantity:1,unit:'Stk.',unit_price:350,tax_rate:19},{description:'Dokumentation und Übergabe',article_number:'ART-003',quantity:1,unit:'Stk.',unit_price:75,tax_rate:19}];
      await window.MyOfficeBelegDesign.open({...options,api,footer:{parse:parseFooterColumns,defaults:defaultFooterColumns,serialize:footerColumnsTemplate},refresh:loadPresets,preview(values,profile){const type=values.applies_to==='Alle Belege'?'Rechnung':values.applies_to;const form=document.createElement('form');const data={...sample,...values};for(const name of ['number','created_at','due_date','language','intro_text','payment_text','skonto_text','footer_text','delivery_terms','cash_discount_percent','cash_discount_days','discount_percent','customer_reference','order_id']){const input=document.createElement('input');input.name=name;input.value=data[name]??'';form.append(input);}const select=document.createElement('select');select.name='company_id';select.add(new Option(company.name,String(sample.company_id),true,true));form.append(select);form.__documentData={...sample};form.__designOverride=profile;form.__useTemplateConditions=true;return documentPreviewHtml(type,form,items);}});
    }catch(error){toast(error.message,true);}
  }
  window.MyOfficeBelegTemplates={open:openBelegDesigner};
  const pageOptions = new URLSearchParams(location.search);
  if (pageOptions.get('printCapture') === '1' && window.parent !== window) {
    window.MyOfficePrintCapture = async (row, session) => {
      Object.assign(state, session);
      return printCenterPreviewFor(row);
    };
  } else {
    void init().then(() => { if(pageOptions.get('designer')==='global') void openBelegDesigner({global:true}); });
  }
})();









