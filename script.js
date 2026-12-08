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

// Day 3: navigation and in-memory mock workflows.
let currentPage = 'overview';
let acknowledgedAt = null;
const samples = {};
let manualStatus = null;
let settingsStatus = null;
let savedPond = '';
let savedSettings = null;
const limitKeys = ['lowCritical', 'lowWarning', 'highWarning', 'highCritical'];
const limitIds = ['lc', 'lw', 'hw', 'hc'];

function showPage(page) {
    if (!['overview', 'login', 'alerts', 'detail', 'manual', 'settings'].includes(page)) page = 'overview';
    currentPage = page;
    document.querySelectorAll('[data-view]').forEach(el => {
        el.hidden = el.dataset.view !== page;
    });
    document.querySelectorAll('nav [data-page]').forEach(el => {
        if (el.dataset.page === page) el.setAttribute('aria-current', 'page');
        else el.removeAttribute('aria-current');
    });
    renderPages();
    window.scrollTo(0, 0);
}
function navigate(page) {
    if (location.hash === '#' + page) showPage(page);
    else location.hash = page;
}
window.addEventListener('hashchange', () => showPage(location.hash.slice(1)));
document.querySelectorAll('[data-page]').forEach(el => {
    el.addEventListener('click', event => {
        event.preventDefault();
        navigate(el.dataset.page);
    });
});
$('loginForm').addEventListener('submit', event => {
    event.preventDefault();
    event.target.reset();
    navigate('overview'); // Mock navigation only; not an authentication check.
});

function renderPages() {
    const ack = acknowledgedAt !== null;
    const filter = $('alertFilter').value;
    const visible = filter === (ack ? 'ack' : 'open');
    $('alertListText').textContent = visible ? t('phAlert') : t('noAlertData');
    $('viewAlert').hidden = !visible;
    $('detailStatus').textContent = t(ack ? 'ackStatus' : 'openStatus');
    $('ackTime').textContent = ack ? acknowledgedAt.toLocaleString(language === 'vi' ? 'vi-VN' : 'en-GB') : '—';
    $('ack').disabled = ack;
    $('lastDO').textContent = samples.do ? String(samples.do.value) : t('noData');
    $('lastTAN').textContent = samples.tan ? String(samples.tan.value) : t('noData');
    $('lastNH3').textContent = samples.tan ? samples.tan.nh3.toFixed(3) : t('noData');
    $('manualMessage').textContent = manualStatus ? t(manualStatus) : '';
    $('settingsMessage').textContent = settingsStatus ? t(settingsStatus.key, settingsStatus.values ? {field:t(settingsStatus.values.field)} : {}) : '';
    if (savedPond) document.querySelector('h1[data-i18n="pondName"]').textContent = savedPond;
}
$('alertFilter').onchange = renderPages;
$('ack').onclick = () => { acknowledgedAt = new Date(); $('alertFilter').value = 'ack'; renderPages(); };

function localDateTime(date) {
    return new Date(date.getTime() - date.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
}
$('sampleTime').value = localDateTime(new Date());
function calculateNH3(tan, temp, ph) {
    const pKa = 0.09018 + 2729.92 / (temp + 273.15);
    return tan / (1 + 10 ** (pKa - ph));
}
function updateManual() {
    const tan = $('testKind').value === 'tan';
    $('tanFields').hidden = !tan;
    $('testTemp').required = tan;
    $('testPh').required = tan;
    $('testValue').max = tan ? '10' : '20';
    const fields = ['testValue', 'testTemp', 'testPh'].map($);
    $('nhPreview').textContent = tan && fields.every(el => el.value !== '' && el.checkValidity())
        ? calculateNH3(...fields.map(el => Number(el.value))).toFixed(3) : '—';
}
$('manualForm').addEventListener('input', updateManual);
$('manualForm').addEventListener('submit', event => {
    event.preventDefault();
    const when = new Date($('sampleTime').value).getTime();
    if (!Number.isFinite(when) || when > Date.now() || Date.now() - when > 86400000) {
        manualStatus = 'badTime'; renderPages(); return;
    }
    const kind = $('testKind').value;
    const sample = {value:Number($('testValue').value), time:when, method:$('testMethod').value, note:$('testNote').value};
    if (kind === 'tan') {
        sample.temperature = Number($('testTemp').value);
        sample.ph = Number($('testPh').value);
        sample.nh3 = calculateNH3(sample.value, sample.temperature, sample.ph);
    }
    samples[kind] = sample;
    manualStatus = 'sampleSaved'; renderPages();
});
updateManual();
$('resetPreset').onclick = () => {
    [6.5, 6.8, 8.2, 8.5].forEach((value, i) => $(limitIds[i]).value = value);
    $('hyst').value = 0.1;
    settingsStatus = null; renderPages();
};
$('settingsForm').addEventListener('submit', event => {
    event.preventDefault();
    const values = limitIds.map(id => Number($(id).value));
    const invalid = values.findIndex((value, i) => i > 0 && value <= values[i-1]);
    if (invalid !== -1) {
        settingsStatus = {key:'badLimit', values:{field:limitKeys[invalid]}};
        renderPages(); $(limitIds[invalid]).focus(); return;
    }
    $('settingsChanges').textContent = `${$('pondInput').value} · pH: ${values.join(' / ')} · ${t('hysteresis')}: ${$('hyst').value}`;
    $('settingsConfirm').showModal();
});
$('cancelSettings').onclick = () => $('settingsConfirm').close();
$('applySettings').onclick = () => {
    savedPond = $('pondInput').value;
    savedSettings = {name:savedPond, volume:$('pondVolume').value, note:$('pondNote').value, limits:limitIds.map(id => Number($(id).value)), hysteresis:Number($('hyst').value)};
    settingsStatus = {key:'settingsSaved'};
    $('settingsConfirm').close(); renderPages();
};
// Re-render dynamic page text whenever language changes.
const translateDashboard = setLanguage;
setLanguage = function (nextLanguage) {
    translateDashboard(nextLanguage);
    renderPages();
};
showPage(location.hash.slice(1) || 'overview');
