const $ = id => document.getElementById(id);

// English is the default; remember a previous choice if storage is available.
let language = 'en';
try {
    const saved = localStorage.getItem('phoenix-language');
    if (saved === 'en' || saved === 'vi') language = saved;
} catch (error) {
    // Some browsers restrict storage for local HTML files.
}

// Look up a translation and optionally substitute values such as {hours}.
function t(key, values = {}) {
    const template = translations[language][key] ?? translations.en[key] ?? key;
    return template.replace(/\{(\w+)\}/g, (match, name) => values[name] ?? match);
}

let scenario = 'normal';
let selected = 'on';
let pending = null;
let state = null;
let delivered = false;
let applied = null;
let hint = null;

const readings = [
    { id: 'temp', n: '27.5', s: 'good', c: 'good' },
    { id: 'ph', n: '6.2', s: 'warning', c: 'warning' },
    { id: 'turb', n: '20', s: 'good', c: 'good' }
];

function renderScenario() {
    scenario = $('scenario').value;
    const offline = scenario === 'offline';
    const empty = scenario === 'empty';
    const fault = scenario === 'fault';
    const denied = scenario === 'denied';

    $('connection').textContent = t(offline ? 'connectionOffline' : empty ? 'connectionEmpty' : 'online');
    $('connection').className = offline || empty ? 'unknown' : 'good';
    $('overall').textContent = t(offline ? 'offline' : empty ? 'noData' : fault ? 'faultWarning' : 'warningIcon');
    $('overall').className = offline || empty ? 'unknown' : 'warning';
    $('nextAction').textContent = t(offline ? 'checkConnection' : empty ? 'waitData' : fault ? 'checkSensor' : 'checkPhAlert');
    $('updated').textContent = t(empty ? 'noReading' : offline ? 'updatedStale' : 'updatedDemo');

    readings.forEach(reading => {
        const el = $(reading.id);
        const missing = empty || (fault && reading.id === 'ph');
        el.querySelector('.number').textContent = missing ? '—' : reading.n;
        el.querySelector('.unit').hidden = missing;
        const status = el.querySelector('.state');
        status.textContent = t(empty ? 'noData' : missing ? 'sensorFault' : offline ? 'stale' : reading.s);
        status.className = 'state ' + (empty || offline ? 'unknown' : missing ? 'critical' : reading.c);
        el.querySelector('.age').textContent = t(empty ? 'noSample' : missing ? 'ageFault' : offline ? 'ageStale' : 'ageFresh');
        el.querySelector('.spark').hidden = missing || offline;
        el.querySelector('.trend').hidden = missing || offline;
    });

    $('alertText').textContent = t(empty ? 'noAlertData' : offline ? 'offlineAlert' : fault ? 'phFault' : 'phAlert');
    document.querySelectorAll('.request').forEach(button => {
        button.disabled = denied || empty || !!pending;
    });
    $('permission').hidden = !denied && !empty;
    $('permission').textContent = denied ? t('permissionDenied') : empty ? t('noDevice') : '';
}

const allowed = {
    Queued: ['Delivered', 'Expired', 'Cancelled'],
    Delivered: ['Unconfirmed', 'Done', 'Failed', 'Rejected', 'Expired'],
    Unconfirmed: ['Done', 'Failed', 'Rejected', 'Expired']
};

function renderCommand() {
    const details = {
        Queued: 'queuedDetail', Delivered: 'deliveredDetail',
        Unconfirmed: 'unconfirmedDetail', Rejected: 'rejectedDetail',
        Failed: 'failedDetail', Cancelled: 'cancelledDetail',
        Expired: delivered ? 'expiredDelivered' : 'expiredQueued', Done: 'doneDetail'
    };
    $('cmdState').textContent = t(state || 'noCommand');
    $('cmdDetail').textContent = t(state ? details[state] : 'simulationOnly');
    $('advance').disabled = !pending;
    $('mode').textContent = !applied || applied.mode === 'auto' ? t('auto') : t('manualMode', {mode: t(applied.mode)});
    $('output').textContent = !applied ? t('off') : applied.mode === 'auto' ? t('waitSchedule') : t(applied.mode);
    $('source').textContent = !applied || applied.mode === 'auto' ? t('schedule') : t('userRequest');
    $('expiry').textContent = !applied || applied.mode === 'auto' ? '—' : t('expiryAfter', {hours: applied.duration});
    $('simHint').textContent = hint ? t(hint.key, hint.values) : '';
}

function renderConfirmation() {
    $('confirmTitle').textContent = t('confirmMode', {mode: t(selected)});
    $('durationBox').hidden = selected === 'auto';
    $('offlineNote').hidden = scenario !== 'offline';
}

// Translate the static HTML, then render dynamic information in the same language.
function setLanguage(nextLanguage) {
    language = nextLanguage;
    document.documentElement.lang = language;
    document.querySelectorAll('[data-i18n]').forEach(element => {
        element.textContent = t(element.dataset.i18n);
    });
    document.querySelectorAll('[data-i18n-aria]').forEach(element => {
        element.setAttribute('aria-label', t(element.dataset.i18nAria));
    });
    $('languageToggle').textContent = language === 'en' ? 'VI' : 'EN';
    $('languageToggle').setAttribute('aria-label', language === 'en' ? 'Switch to Vietnamese' : 'Chuyển sang tiếng Anh');
    try { localStorage.setItem('phoenix-language', language); } catch (error) { /* storage unavailable */ }
    renderScenario();
    renderCommand();
    renderConfirmation();
}

$('languageToggle').onclick = () => setLanguage(language === 'en' ? 'vi' : 'en');

document.querySelectorAll('.request').forEach(button => {
    button.addEventListener('click', () => {
        selected = button.dataset.mode;
        renderConfirmation();
        $('confirm').showModal();
    });
});
$('cancel').onclick = () => $('confirm').close();

$('confirmForm').onsubmit = event => {
    event.preventDefault();
    if (scenario === 'denied' || scenario === 'empty' || pending) {
        $('confirm').close();
        return;
    }
    pending = { mode: selected, duration: new FormData(event.target).get('duration') };
    delivered = false;
    state = 'Queued';
    hint = { key: 'chooseResponse' };
    $('confirm').close();
    renderScenario();
    renderCommand();
};

$('advance').onclick = () => {
    if (!pending) return;
    const next = $('result').value;
    if (!(allowed[state] || []).includes(next)) {
        hint = { key: 'invalidTransition', values: { from: state, to: next } };
        renderCommand();
        return;
    }
    state = next;
    if (next === 'Delivered') delivered = true;
    if (next === 'Done') applied = { ...pending };
    if (!allowed[next]) pending = null;
    hint = { key: 'transitionSuccess', values: { state: next } };
    renderScenario();
    renderCommand();
};

$('scenario').onchange = renderScenario;
$('reset').onclick = () => location.reload();
setLanguage(language);
