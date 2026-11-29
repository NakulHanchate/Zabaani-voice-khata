/* Zabaani modular client logic: MediaRecorder, Gemini voice API, speechSynthesis TTS, and safe DOM rendering. */

import { createQrSvgElement } from '/static/qr.js';

const inrFormatter = new Intl.NumberFormat('en-IN', {
  style: 'currency',
  currency: 'INR',
  minimumFractionDigits: 0,
  maximumFractionDigits: 2,
});

const dateFormatter = new Intl.DateTimeFormat('en-IN', {
  day: 'numeric',
  month: 'short',
  hour: 'numeric',
  minute: '2-digit',
});

const SESSION_KEY_STORAGE = 'zabaani_gemini_api_key';
const THEME_STORAGE_KEY = 'zabaani_theme';
const LARGE_TEXT_STORAGE_KEY = 'zabaani_large_text';

const state = {
  apiKeyConfigured: false,
  demoMode: false,
  handsfreeFlag: false,
  handsfreeActive: false,
  handsfreeStream: null,
  handsfreeAudioCtx: null,
  handsfreeTimerId: null,
  handsfreeRecorder: null,
  handsfreeChunks: [],
  handsfreeSpeaking: false,
  handsfreeUtteranceStartedAt: 0,
  handsfreeLastVoiceAt: 0,
  pinRequired: false,
  pinAuthenticated: true,
  serverHasEnvKey: false,
  shopUpiId: 'zabaani.shop@upi',
  shopName: 'Sharma Kirana Store',
  isRecording: false,
  isProcessing: false,
  ttsMuted: false,
  lastReplyText: '',
  lastTtsLocale: 'hi-IN',
  lastTransactionId: null,
  lastResultPayload: null,
  activeUpiUrl: '',
  activeQrCustomer: null,
  copyStatusTimerId: null,
  lastCopyMessage: '',
  searchQuery: '',
  mediaRecorder: null,
  mediaStream: null,
  audioChunks: [],
  audioContext: null,
  analyser: null,
  waveformFrameId: null,
  timerIntervalId: null,
  recordingStartedAt: 0,
  pointerHoldActive: false,
  pointerDownAt: 0,
  justStoppedByHold: false,
  speechUnlocked: false,
  speechSessionId: 0,
  speechKeepAliveId: null,
  activeAudioEl: null,
  activeAudioUrl: null,
  chatHistory: [],
  pendingDeleteCustomer: null,
  deleteDialogTrigger: null,
  toastTimerId: null,
  toastUndoTxId: null,
  amountAnimFrameId: null,
  lastDisplayedAmount: 0,
  recoveryItems: [],
  recoveryCursor: 0,
  lastRecoveryPayload: null,
  remindedIds: new Set(),
  currentRoute: 'home',
  photoImportRows: [],
};

const els = {
  totalReceivableBadge: document.getElementById('total-receivable-badge'),
  apiStatusPill: document.getElementById('api-status-pill'),
  apiStatusIcon: document.getElementById('api-status-icon'),
  apiStatusText: document.getElementById('api-status-text'),
  offlineStatusBadge: document.getElementById('offline-status-badge'),
  demoModeBanner: document.getElementById('demo-mode-banner'),
  keyWarningBanner: document.getElementById('key-warning-banner'),
  openKeyDialogBtn: document.getElementById('open-key-dialog-btn'),
  apiKeyDialog: document.getElementById('api-key-dialog'),
  closeKeyDialogX: document.getElementById('close-key-dialog-x'),
  apiKeyForm: document.getElementById('api-key-form'),
  geminiKeyInput: document.getElementById('gemini-key-input'),
  toggleKeyVisibilityBtn: document.getElementById('toggle-key-visibility-btn'),
  geminiKeyError: document.getElementById('gemini-key-error'),
  feedbackBanner: document.getElementById('feedback-banner'),
  feedbackBannerText: document.getElementById('feedback-banner-text'),
  dismissFeedbackBtn: document.getElementById('dismiss-feedback-btn'),
  muteTtsBtn: document.getElementById('mute-tts-btn'),
  muteTtsIcon: document.getElementById('mute-tts-icon'),
  muteTtsLabel: document.getElementById('mute-tts-label'),
  micShell: document.querySelector('.mic-shell'),
  micButton: document.getElementById('mic-button'),
  mobileCenterMicBtn: document.getElementById('mobile-center-mic-btn'),
  mobileCenterMicLabel: document.getElementById('mobile-center-mic-label'),
  micIconIdle: document.getElementById('mic-icon-idle'),
  micIconStop: document.getElementById('mic-icon-stop'),
  micButtonLabel: document.getElementById('mic-button-label'),
  handsfreeControls: document.getElementById('handsfree-controls'),
  handsfreeToggleBtn: document.getElementById('handsfree-toggle-btn'),
  handsfreeToggleLabel: document.getElementById('handsfree-toggle-label'),
  handsfreeStateBadge: document.getElementById('handsfree-state-badge'),
  voiceChatForm: document.getElementById('voice-chat-form'),
  voiceChatInput: document.getElementById('voice-chat-input'),
  voiceChatSendBtn: document.getElementById('voice-chat-send-btn'),
  ttsFallbackNotice: document.getElementById('tts-fallback-notice'),
  chatThreadSection: document.getElementById('chat-thread-section'),
  chatThreadList: document.getElementById('chat-thread-list'),
  clearChatBtn: document.getElementById('clear-chat-btn'),
  voiceSection: document.getElementById('voice-section'),
  settingsSection: document.getElementById('settings-section'),
  settingsKeyBtn: document.getElementById('settings-key-btn'),
  settingsTtsBtn: document.getElementById('settings-tts-btn'),
  themeChoiceBtns: Array.from(document.querySelectorAll('.theme-choice-btn')),
  largeTextToggleBtn: document.getElementById('large-text-toggle-btn'),
  settingsShopInfo: document.getElementById('settings-shop-info'),
  lockKhataBtn: document.getElementById('lock-khata-btn'),
  pinLockSection: document.getElementById('pin-lock-section'),
  pinAuthForm: document.getElementById('pin-auth-form'),
  shopPinInput: document.getElementById('shop-pin-input'),
  pinErrorText: document.getElementById('pin-error-text'),
  primaryNav: document.getElementById('primary-nav'),
  navLinks: Array.from(document.querySelectorAll('#primary-nav .nav-link')),
  recordingTelemetry: document.getElementById('recording-telemetry'),
  recordingTimer: document.getElementById('recording-timer'),
  waveformBars: Array.from(document.querySelectorAll('#waveform .wave-bar')),
  processingIndicator: document.getElementById('processing-indicator'),
  exampleButtons: Array.from(document.querySelectorAll('.example-phrase-btn')),
  resultSection: document.getElementById('result-section'),
  resultIntentBadge: document.getElementById('result-intent-badge'),
  resultLangBadge: document.getElementById('result-lang-badge'),
  resultHeading: document.getElementById('result-heading'),
  resultAmountWrap: document.getElementById('result-amount-wrap'),
  resultAmountLabel: document.getElementById('result-amount-label'),
  resultAmount: document.getElementById('result-amount'),
  resultEditAmountBtn: document.getElementById('result-edit-amount-btn'),
  resultEditForm: document.getElementById('result-edit-form'),
  resultEditAmountInput: document.getElementById('result-edit-amount-input'),
  resultEditCancelBtn: document.getElementById('result-edit-cancel-btn'),
  resultTranscript: document.getElementById('result-transcript'),
  resultParsedChips: document.getElementById('result-parsed-chips'),
  resultNoiseTip: document.getElementById('result-noise-tip'),
  resultLimitWarning: document.getElementById('result-limit-warning'),
  resultSuggestionsContainer: document.getElementById('result-suggestions-container'),
  resultSuggestionsPrompt: document.getElementById('result-suggestions-prompt'),
  resultSuggestionsList: document.getElementById('result-suggestions-list'),
  resultDailySummaryContainer: document.getElementById('result-daily-summary-container'),
  dailyCreditToday: document.getElementById('daily-credit-today'),
  dailyPaidToday: document.getElementById('daily-paid-today'),
  dailyReceivable: document.getElementById('daily-receivable'),
  resultItemsContainer: document.getElementById('result-items-container'),
  resultItemsBody: document.getElementById('result-items-body'),
  resultReply: document.getElementById('result-reply'),
  speakingBadge: document.getElementById('speaking-badge'),
  replayReplyBtn: document.getElementById('replay-reply-btn'),
  resultWhatsappLink: document.getElementById('result-whatsapp-link'),
  resultUpiQrBtn: document.getElementById('result-upi-qr-btn'),
  resultUndoBtn: document.getElementById('result-undo-btn'),
  upiQrDialog: document.getElementById('upi-qr-dialog'),
  closeUpiDialogX: document.getElementById('close-upi-dialog-x'),
  upiQrShopName: document.getElementById('upi-qr-shop-name'),
  upiQrCustomer: document.getElementById('upi-qr-customer'),
  upiQrAmount: document.getElementById('upi-qr-amount'),
  upiQrSvgContainer: document.getElementById('upi-qr-svg-container'),
  upiQrVpa: document.getElementById('upi-qr-vpa'),
  upiQrDeepLink: document.getElementById('upi-qr-deep-link'),
  upiMarkPaidBtn: document.getElementById('upi-mark-paid-btn'),
  copyUpiLinkBtn: document.getElementById('copy-upi-link-btn'),
  copyUpiStatus: document.getElementById('copy-upi-status'),
  deleteCustomerDialog: document.getElementById('delete-customer-dialog'),
  deleteCustomerName: document.getElementById('delete-customer-name'),
  deleteCustomerSummary: document.getElementById('delete-customer-summary'),
  cancelDeleteCustomerBtn: document.getElementById('cancel-delete-customer-btn'),
  confirmDeleteCustomerBtn: document.getElementById('confirm-delete-customer-btn'),
  ledgerSection: document.getElementById('ledger-section'),
  ledgerCountSummary: document.getElementById('ledger-count-summary'),
  recoverySection: document.getElementById('recovery-section'),
  dashboardSection: document.getElementById('dashboard-section'),
  kpiCreditToday: document.getElementById('kpi-credit-today'),
  kpiPaidToday: document.getElementById('kpi-paid-today'),
  kpiTotalPending: document.getElementById('kpi-total-pending'),
  dashboardSvgChart: document.getElementById('dashboard-svg-chart'),
  topDebtorsList: document.getElementById('top-debtors-list'),
  weeklySummarySection: document.getElementById('weekly-summary-section'),
  weeklyRangeLabel: document.getElementById('weekly-range-label'),
  weeklyCreditTotal: document.getElementById('weekly-credit-total'),
  weeklyPaidTotal: document.getElementById('weekly-paid-total'),
  weeklyPendingTotal: document.getElementById('weekly-pending-total'),
  speakWeeklyBtn: document.getElementById('speak-weekly-btn'),
  recoverySummaryText: document.getElementById('recovery-summary-text'),
  remindAllBtn: document.getElementById('remind-all-btn'),
  recoveryList: document.getElementById('recovery-list'),
  recoveryEmpty: document.getElementById('recovery-empty'),
  askLedgerSection: document.getElementById('ask-ledger-section'),
  askLedgerForm: document.getElementById('ask-ledger-form'),
  askLedgerInput: document.getElementById('ask-ledger-input'),
  askLedgerMicBtn: document.getElementById('ask-ledger-mic-btn'),
  askLedgerSubmitBtn: document.getElementById('ask-ledger-submit-btn'),
  askLedgerAnswer: document.getElementById('ask-ledger-answer'),
  askLedgerReply: document.getElementById('ask-ledger-reply'),
  askLedgerFnBadge: document.getElementById('ask-ledger-fn-badge'),
  photoImportForm: document.getElementById('photo-import-form'),
  photoImportInput: document.getElementById('photo-import-input'),
  scanPhotoBtn: document.getElementById('scan-photo-btn'),
  photoImportPreview: document.getElementById('photo-import-preview'),
  photoImportNote: document.getElementById('photo-import-note'),
  photoImportTbody: document.getElementById('photo-import-tbody'),
  cancelPhotoImportBtn: document.getElementById('cancel-photo-import-btn'),
  confirmPhotoImportBtn: document.getElementById('confirm-photo-import-btn'),
  toggleAllBtn: document.getElementById('toggle-all-btn'),
  ledgerSearchForm: document.getElementById('ledger-search-form'),
  customerSearchInput: document.getElementById('customer-search'),
  clearSearchBtn: document.getElementById('clear-search-btn'),
  ledgerList: document.getElementById('ledger-list'),
  ledgerEmpty: document.getElementById('ledger-empty'),
  toastSnackbar: document.getElementById('toast-snackbar'),
  toastMessage: document.getElementById('toast-message'),
  toastUndoBtn: document.getElementById('toast-undo-btn'),
  toastDismissBtn: document.getElementById('toast-dismiss-btn'),
  livePolite: document.getElementById('live-polite'),
  liveAssertive: document.getElementById('live-assertive'),
};

function readStoredTheme() {
  try {
    const val = window.localStorage.getItem(THEME_STORAGE_KEY);
    return val === 'light' || val === 'dark' ? val : 'system';
  } catch {
    return 'system';
  }
}

function applyThemePreference(mode, persist = true) {
  const normalized = mode === 'light' || mode === 'dark' ? mode : 'system';
  const metaScheme = document.querySelector('meta[name="color-scheme"]');
  if (metaScheme) {
    metaScheme.setAttribute('content', normalized === 'system' ? 'light dark' : normalized);
  }
  if (persist) {
    try {
      if (normalized === 'system') {
        window.localStorage.removeItem(THEME_STORAGE_KEY);
      } else {
        window.localStorage.setItem(THEME_STORAGE_KEY, normalized);
      }
    } catch {
      // Ignore storage failures
    }
  }
  for (const btn of els.themeChoiceBtns || []) {
    const isSelected = btn.dataset.themeChoice === normalized;
    btn.setAttribute('aria-pressed', String(isSelected));
  }
}

function readStoredLargeText() {
  try {
    return window.localStorage.getItem(LARGE_TEXT_STORAGE_KEY) === '1';
  } catch {
    return false;
  }
}

function applyLargeTextPreference(enabled, persist = true) {
  const isLarge = Boolean(enabled);
  document.documentElement.classList.toggle('text-large', isLarge);
  if (persist) {
    try {
      window.localStorage.setItem(LARGE_TEXT_STORAGE_KEY, isLarge ? '1' : '0');
    } catch {
      // Ignore storage failures
    }
  }
  if (els.largeTextToggleBtn) {
    els.largeTextToggleBtn.setAttribute('aria-pressed', String(isLarge));
    els.largeTextToggleBtn.textContent = isLarge ? 'Large Text: On' : 'Large Text: Off';
  }
}

function getSessionApiKey() {
  try {
    return (window.sessionStorage.getItem(SESSION_KEY_STORAGE) || '').trim();
  } catch {
    return '';
  }
}

function setSessionApiKey(key) {
  try {
    const cleaned = (key || '').trim();
    if (cleaned) {
      window.sessionStorage.setItem(SESSION_KEY_STORAGE, cleaned);
    } else {
      window.sessionStorage.removeItem(SESSION_KEY_STORAGE);
    }
  } catch {
    // Ignore storage restrictions in private modes
  }
}

function isLikelyValidApiKey(key) {
  const cleaned = (key || '').trim();
  if (cleaned.length < 10) return false;
  const lowered = cleaned.toLowerCase();
  return !lowered.startsWith('your_') && !lowered.startsWith('your-') && !lowered.startsWith('placeholder');
}

function formatInr(value) {
  return inrFormatter.format(Number(value) || 0);
}

function animateAmountDisplay(el, targetValue, startValue = 0) {
  if (!el) return;
  const target = Number(targetValue) || 0;
  const start = Number(startValue) || 0;
  if (state.amountAnimFrameId) {
    cancelAnimationFrame(state.amountAnimFrameId);
    state.amountAnimFrameId = null;
  }
  const prefersReduced =
    typeof window.matchMedia === 'function' &&
    window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  if (prefersReduced || Math.abs(target - start) < 0.01) {
    el.textContent = formatInr(target);
    return;
  }
  const durationMs = 280;
  const startedAt = performance.now();
  const step = (now) => {
    const elapsed = now - startedAt;
    const progress = Math.min(1, elapsed / durationMs);
    const eased = 1 - Math.pow(1 - progress, 3);
    const current = start + (target - start) * eased;
    el.textContent = formatInr(current);
    if (progress < 1) {
      state.amountAnimFrameId = requestAnimationFrame(step);
    } else {
      el.textContent = formatInr(target);
      state.amountAnimFrameId = null;
    }
  };
  state.amountAnimFrameId = requestAnimationFrame(step);
}

function formatDate(isoString) {
  try {
    return dateFormatter.format(new Date(isoString));
  } catch {
    return isoString;
  }
}

function createSpriteIcon(iconId, className = 'w-4 h-4 shrink-0') {
  const svgNs = 'http://www.w3.org/2000/svg';
  const svg = document.createElementNS(svgNs, 'svg');
  svg.setAttribute('aria-hidden', 'true');
  svg.setAttribute('class', className);
  const use = document.createElementNS(svgNs, 'use');
  use.setAttribute('href', `#${iconId}`);
  svg.appendChild(use);
  return svg;
}

function setSpriteIconHref(svgEl, iconId) {
  if (!svgEl) return;
  const use = svgEl.querySelector('use');
  if (use) {
    use.setAttribute('href', `#${iconId}`);
  }
}

function announce(message, urgent = false) {
  const region = urgent ? els.liveAssertive : els.livePolite;
  region.textContent = '';
  requestAnimationFrame(() => {
    region.textContent = message;
  });
}

function hideToast() {
  clearTimeout(state.toastTimerId);
  state.toastUndoTxId = null;
  if (els.toastSnackbar) els.toastSnackbar.hidden = true;
  if (els.toastUndoBtn) els.toastUndoBtn.hidden = true;
  if (els.toastMessage) els.toastMessage.textContent = '';
}

function showToast(message, undoTransactionId = null) {
  if (!els.toastSnackbar || !els.toastMessage) return;
  clearTimeout(state.toastTimerId);
  state.toastUndoTxId = undoTransactionId || null;
  els.toastMessage.textContent = message;
  if (els.toastUndoBtn) {
    els.toastUndoBtn.hidden = !state.toastUndoTxId;
  }
  els.toastSnackbar.hidden = false;
  state.toastTimerId = window.setTimeout(() => {
    hideToast();
  }, 6000);
}

function showFeedback(message) {
  els.feedbackBannerText.textContent = message;
  els.feedbackBanner.hidden = false;
  announce(message, true);
}

function hideFeedback() {
  els.feedbackBanner.hidden = true;
  els.feedbackBannerText.textContent = '';
}

function updateApiStatusUI(configured, demoMode = state.demoMode) {
  state.apiKeyConfigured = Boolean(configured);
  state.demoMode = Boolean(demoMode);
  if (els.demoModeBanner) {
    els.demoModeBanner.hidden = !state.demoMode;
  }
  if (state.demoMode && !state.apiKeyConfigured) {
    els.apiStatusPill.className =
      'min-h-[40px] px-3 py-1.5 rounded-xl border text-xs font-bold flex items-center gap-1.5 bg-indigo-50 border-indigo-300 text-indigo-950 hover:bg-indigo-100 transition-colors';
    setSpriteIconHref(els.apiStatusIcon, 'icon-sparkles');
    els.apiStatusText.textContent = 'Demo mode';
    els.apiStatusPill.title = 'Pre-loaded sample khata · Live Gemini 2.5 Flash AI when key is added';
    els.apiStatusPill.setAttribute('aria-label', 'Pre-loaded sample khata. Click to enter live Gemini 2.5 Flash API key.');
    els.keyWarningBanner.hidden = true;
    return;
  }
  if (state.apiKeyConfigured) {
    els.apiStatusPill.className =
      'min-h-[40px] px-3 py-1.5 rounded-xl border text-xs font-bold flex items-center gap-1.5 bg-emerald-50 border-emerald-300 text-emerald-900 hover:bg-emerald-100 transition-colors';
    setSpriteIconHref(els.apiStatusIcon, 'icon-check');
    els.apiStatusText.textContent = 'Ready';
    els.apiStatusPill.title = 'Live Gemini 2.5 Flash AI active';
    els.apiStatusPill.setAttribute('aria-label', 'Gemini API status: Ready. Click to manage API key.');
    els.keyWarningBanner.hidden = true;
  } else {
    els.apiStatusPill.className =
      'min-h-[40px] px-3 py-1.5 rounded-xl border text-xs font-bold flex items-center gap-1.5 bg-red-50 border-red-300 text-red-900 hover:bg-red-100 transition-colors';
    setSpriteIconHref(els.apiStatusIcon, 'icon-alert-triangle');
    els.apiStatusText.textContent = 'key not set';
    els.apiStatusPill.title = 'Add a Gemini API key to enable live voice AI';
    els.apiStatusPill.setAttribute('aria-label', 'Gemini API status: key not set. Click to enter API key.');
    els.keyWarningBanner.hidden = false;
  }
}

function updateTotalReceivable(amount) {
  els.totalReceivableBadge.textContent = formatInr(amount);
}

function unlockSpeechSynthesis() {
  if (state.speechUnlocked || state.ttsMuted || !('speechSynthesis' in window)) return;
  try {
    const warmup = new SpeechSynthesisUtterance('');
    warmup.volume = 0;
    window.speechSynthesis.speak(warmup);
    state.speechUnlocked = true;
  } catch {
    // Ignore on platforms restricting silent speech warmup
  }
}

function showTtsNotice(msg = '') {
  if (!els.ttsFallbackNotice) return;
  if (!msg) {
    els.ttsFallbackNotice.hidden = true;
    els.ttsFallbackNotice.textContent = '';
  } else {
    els.ttsFallbackNotice.textContent = msg;
    els.ttsFallbackNotice.hidden = false;
  }
}

function stopActiveSpeech() {
  state.speechSessionId += 1;
  if (state.speechKeepAliveId) {
    clearInterval(state.speechKeepAliveId);
    state.speechKeepAliveId = null;
  }
  if ('speechSynthesis' in window) {
    try {
      window.speechSynthesis.cancel();
    } catch {
      // Ignore cancel errors
    }
  }
  if (state.activeAudioEl) {
    try {
      state.activeAudioEl.pause();
    } catch {
      // Ignore audio pause errors
    }
    state.activeAudioEl = null;
  }
  if (state.activeAudioUrl) {
    URL.revokeObjectURL(state.activeAudioUrl);
    state.activeAudioUrl = null;
  }
  if (els.speakingBadge) els.speakingBadge.hidden = true;
}

function splitSpeechChunks(text) {
  const cleaned = String(text || '').replace(/\s+/g, ' ').trim();
  if (!cleaned) return [];
  const rawParts = cleaned.split(/(?<=[.!?।॥])\s+/);
  const chunks = [];
  for (const part of rawParts) {
    const piece = part.trim();
    if (!piece) continue;
    if (piece.length <= 180) {
      chunks.push(piece);
      continue;
    }
    const words = piece.split(' ');
    let cur = '';
    for (const w of words) {
      if ((cur + ' ' + w).trim().length > 160 && cur) {
        chunks.push(cur.trim());
        cur = w;
      } else {
        cur = cur ? `${cur} ${w}` : w;
      }
    }
    if (cur.trim()) chunks.push(cur.trim());
  }
  return chunks.length > 0 ? chunks : [cleaned];
}

function ensureVoicesLoaded(timeoutMs = 600) {
  if (!('speechSynthesis' in window)) return Promise.resolve([]);
  const existing = window.speechSynthesis.getVoices();
  if (existing && existing.length > 0) return Promise.resolve(existing);
  return new Promise((resolve) => {
    let settled = false;
    const finish = () => {
      if (settled) return;
      settled = true;
      window.speechSynthesis.removeEventListener?.('voiceschanged', onChanged);
      resolve(window.speechSynthesis.getVoices() || []);
    };
    const onChanged = () => finish();
    window.speechSynthesis.addEventListener?.('voiceschanged', onChanged);
    window.setTimeout(finish, timeoutMs);
  });
}

function pickBrowserVoice(voices, locale) {
  if (!Array.isArray(voices) || voices.length === 0) return null;
  const target = String(locale || 'en-IN').toLowerCase();
  const prefix = target.split('-')[0];
  return (
    voices.find((v) => v.lang && v.lang.toLowerCase() === target) ||
    voices.find((v) => v.lang && v.lang.toLowerCase().split('-')[0] === prefix) ||
    null
  );
}

async function speakViaServerTts(text, locale, sessionId) {
  try {
    const headers = { 'Content-Type': 'application/json' };
    const sessionKey = getSessionApiKey();
    if (sessionKey) headers['X-Gemini-Api-Key'] = sessionKey;
    const res = await fetch('/api/tts', {
      method: 'POST',
      headers,
      body: JSON.stringify({ text: String(text || '').slice(0, 1200), locale }),
    });
    if (!res.ok || sessionId !== state.speechSessionId) {
      return false;
    }
    const wavBlob = await res.blob();
    if (sessionId !== state.speechSessionId || wavBlob.size < 44) {
      return false;
    }
    const url = URL.createObjectURL(wavBlob);
    const audio = new Audio(url);
    state.activeAudioEl = audio;
    state.activeAudioUrl = url;
    if (els.speakingBadge) els.speakingBadge.hidden = false;
    audio.addEventListener('ended', () => {
      if (sessionId === state.speechSessionId && els.speakingBadge) els.speakingBadge.hidden = true;
      URL.revokeObjectURL(url);
      if (state.activeAudioUrl === url) state.activeAudioUrl = null;
      if (state.activeAudioEl === audio) state.activeAudioEl = null;
    });
    audio.addEventListener('error', () => {
      if (sessionId === state.speechSessionId && els.speakingBadge) els.speakingBadge.hidden = true;
      URL.revokeObjectURL(url);
      if (state.activeAudioUrl === url) state.activeAudioUrl = null;
    });
    await audio.play();
    return true;
  } catch {
    return false;
  }
}

async function speakText(text, locale = 'en-IN') {
  if (!text) return;
  state.lastReplyText = text;
  state.lastTtsLocale = locale || 'en-IN';
  showTtsNotice('');
  stopActiveSpeech();
  const sessionId = state.speechSessionId;

  if (state.ttsMuted) {
    return;
  }

  const canSynth = 'speechSynthesis' in window && typeof SpeechSynthesisUtterance !== 'undefined';
  const voices = canSynth ? await ensureVoicesLoaded(600) : [];
  if (sessionId !== state.speechSessionId) return;

  const matchedVoice = canSynth ? pickBrowserVoice(voices, state.lastTtsLocale) : null;
  if (matchedVoice) {
    const chunks = splitSpeechChunks(text);
    // Delay slightly after cancel() so Chromium/Safari never drops the first utterance
    await new Promise((r) => window.setTimeout(r, 60));
    if (sessionId !== state.speechSessionId) return;

    // Chrome long-speech keep-alive workaround
    state.speechKeepAliveId = window.setInterval(() => {
      if (sessionId !== state.speechSessionId || !window.speechSynthesis.speaking) {
        clearInterval(state.speechKeepAliveId);
        state.speechKeepAliveId = null;
        return;
      }
      try {
        window.speechSynthesis.pause();
        window.speechSynthesis.resume();
      } catch {
        // Ignore platform pause/resume restrictions
      }
    }, 10_000);

    let failed = false;
    for (let i = 0; i < chunks.length; i += 1) {
      if (sessionId !== state.speechSessionId) return;
      const spokenOk = await new Promise((resolve) => {
        const utterance = new SpeechSynthesisUtterance(chunks[i]);
        utterance.lang = state.lastTtsLocale;
        utterance.voice = matchedVoice;
        utterance.rate = 0.98;
        utterance.addEventListener('start', () => {
          if (sessionId === state.speechSessionId && els.speakingBadge) els.speakingBadge.hidden = false;
        });
        utterance.addEventListener('end', () => resolve(true));
        utterance.addEventListener('error', () => resolve(false));
        window.speechSynthesis.speak(utterance);
      });
      if (!spokenOk) {
        failed = true;
        break;
      }
    }
    if (state.speechKeepAliveId) {
      clearInterval(state.speechKeepAliveId);
      state.speechKeepAliveId = null;
    }
    if (sessionId === state.speechSessionId && els.speakingBadge) els.speakingBadge.hidden = true;
    if (!failed) return;
  }

  // Fallback to Gemini /api/tts if no local browser voice exists or speechSynthesis errored
  const serverOk = await speakViaServerTts(text, state.lastTtsLocale, sessionId);
  if (!serverOk && sessionId === state.speechSessionId) {
    if (els.speakingBadge) els.speakingBadge.hidden = true;
    showTtsNotice(`Spoken voice for "${state.lastTtsLocale}" is unavailable on this device — showing full reply text.`);
  }
}

function toggleTtsMute() {
  state.ttsMuted = !state.ttsMuted;
  els.muteTtsBtn.setAttribute('aria-pressed', String(state.ttsMuted));
  setSpriteIconHref(els.muteTtsIcon, state.ttsMuted ? 'icon-volume-x' : 'icon-volume-2');
  els.muteTtsLabel.textContent = state.ttsMuted ? 'Voice Reply Muted' : 'Voice Reply On';
  if (els.settingsTtsBtn) {
    els.settingsTtsBtn.textContent = state.ttsMuted ? 'Voice Reply: Muted (Turn On)' : 'Voice Reply: On (Mute)';
  }
  if (state.ttsMuted) {
    stopActiveSpeech();
  }
}

function pickSupportedMimeType() {
  if (typeof MediaRecorder === 'undefined') return '';
  const candidates = [
    'audio/webm;codecs=opus',
    'audio/webm',
    'audio/ogg;codecs=opus',
    'audio/mp4',
  ];
  return candidates.find((type) => MediaRecorder.isTypeSupported(type)) || '';
}

function setRecordingUI(active) {
  state.isRecording = active;
  els.micShell.classList.toggle('is-recording', active);
  els.micButton.setAttribute('aria-pressed', String(active));
  els.micIconIdle.hidden = active;
  els.micIconStop.hidden = !active;
  els.micButtonLabel.textContent = active ? 'Tap to Stop' : 'Tap to Speak';
  els.recordingTelemetry.hidden = !active;
  if (els.mobileCenterMicBtn) {
    els.mobileCenterMicBtn.classList.toggle('is-recording', active);
    els.mobileCenterMicBtn.setAttribute('aria-pressed', String(active));
    els.mobileCenterMicBtn.setAttribute('aria-label', active ? 'Stop recording' : 'Tap to Speak');
    if (els.mobileCenterMicLabel) {
      els.mobileCenterMicLabel.textContent = active ? 'Stop recording' : 'Tap to Speak';
    }
  }
}

function setProcessingUI(active) {
  state.isProcessing = active;
  els.processingIndicator.hidden = !active;
  els.micButton.disabled = active;
  if (els.mobileCenterMicBtn) {
    els.mobileCenterMicBtn.disabled = active;
  }
  for (const btn of els.exampleButtons) {
    btn.disabled = active;
  }
}

function startWaveformAndTimer(stream) {
  state.recordingStartedAt = Date.now();
  els.recordingTimer.textContent = '00:00';

  state.timerIntervalId = window.setInterval(() => {
    const elapsedSec = Math.floor((Date.now() - state.recordingStartedAt) / 1000);
    const mins = String(Math.floor(elapsedSec / 60)).padStart(2, '0');
    const secs = String(elapsedSec % 60).padStart(2, '0');
    els.recordingTimer.textContent = `${mins}:${secs}`;
  }, 250);

  try {
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    if (!AudioCtx) return;
    state.audioContext = new AudioCtx();
    if (state.audioContext.state === 'suspended') {
      void state.audioContext.resume();
    }
    const source = state.audioContext.createMediaStreamSource(stream);
    state.analyser = state.audioContext.createAnalyser();
    state.analyser.fftSize = 32;
    source.connect(state.analyser);

    const bins = new Uint8Array(state.analyser.frequencyBinCount);
    const tick = () => {
      if (!state.isRecording || !state.analyser) return;
      state.analyser.getByteFrequencyData(bins);
      els.waveformBars.forEach((bar, index) => {
        const raw = bins[index % bins.length] || 0;
        const level = Math.max(0.25, Math.min(1.4, raw / 140));
        bar.style.setProperty('--level', level.toFixed(2));
      });
      state.waveformFrameId = requestAnimationFrame(tick);
    };
    state.waveformFrameId = requestAnimationFrame(tick);
  } catch {
    // Static waveform fallback remains visible
  }
}

function stopWaveformAndTimer() {
  if (state.timerIntervalId !== null) {
    clearInterval(state.timerIntervalId);
    state.timerIntervalId = null;
  }
  if (state.waveformFrameId !== null) {
    cancelAnimationFrame(state.waveformFrameId);
    state.waveformFrameId = null;
  }
  if (state.audioContext) {
    state.audioContext.close().catch(() => {});
    state.audioContext = null;
    state.analyser = null;
  }
  for (const bar of els.waveformBars) {
    bar.style.setProperty('--level', '0.3');
  }
}

function cleanupMediaStream() {
  if (state.mediaStream) {
    for (const track of state.mediaStream.getTracks()) {
      track.stop();
    }
    state.mediaStream = null;
  }
}

async function startRecording() {
  if (state.isRecording || state.isProcessing) return;
  hideFeedback();

  if (!state.apiKeyConfigured && !state.demoMode) {
    updateApiStatusUI(false);
    els.keyWarningBanner.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    showFeedback('Cannot record voice: Gemini API key not set.');
    return;
  }

  if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === 'undefined') {
    showFeedback('Audio recording is not supported in this browser. Try Chrome, Edge, or Safari, or tap an example phrase below.');
    return;
  }

  try {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    state.mediaStream = stream;
    state.audioChunks = [];

    const mimeType = pickSupportedMimeType();
    const recorder = mimeType ? new MediaRecorder(stream, { mimeType }) : new MediaRecorder(stream);
    state.mediaRecorder = recorder;

    recorder.addEventListener('dataavailable', (event) => {
      if (event.data && event.data.size > 0) {
        state.audioChunks.push(event.data);
      }
    });

    recorder.addEventListener('stop', () => {
      const recordedDurationMs = Date.now() - state.recordingStartedAt;
      stopWaveformAndTimer();
      cleanupMediaStream();
      setRecordingUI(false);

      const finalMime = recorder.mimeType || mimeType || 'audio/webm';
      const blob = new Blob(state.audioChunks, { type: finalMime });
      state.audioChunks = [];
      state.mediaRecorder = null;

      if (blob.size < 200 || recordedDurationMs < 250) {
        showFeedback('Recording was too short. Tap to Speak, finish speaking, then tap Stop.');
        return;
      }
      void submitAudioBlob(blob, finalMime);
    });

    recorder.start();
    setRecordingUI(true);
    startWaveformAndTimer(stream);
    announce('Recording started. Speak now.');
  } catch (err) {
    cleanupMediaStream();
    stopWaveformAndTimer();
    setRecordingUI(false);
    if (err?.name === 'NotAllowedError' || err?.name === 'PermissionDeniedError') {
      showFeedback('Microphone permission denied. Please allow mic access or tap an example phrase below.');
    } else {
      showFeedback('Could not access microphone. Please check your device settings.');
    }
  }
}

function stopHandsfreeLoop() {
  state.handsfreeActive = false;
  state.handsfreeSpeaking = false;
  if (state.handsfreeTimerId) {
    clearInterval(state.handsfreeTimerId);
    state.handsfreeTimerId = null;
  }
  if (state.handsfreeRecorder && state.handsfreeRecorder.state !== 'inactive') {
    try {
      state.handsfreeRecorder.stop();
    } catch {
      // Ignore already stopped recorder
    }
  }
  state.handsfreeRecorder = null;
  state.handsfreeChunks = [];
  if (state.handsfreeStream) {
    for (const track of state.handsfreeStream.getTracks()) track.stop();
    state.handsfreeStream = null;
  }
  if (state.handsfreeAudioCtx) {
    try {
      void state.handsfreeAudioCtx.close();
    } catch {
      // Ignore AudioContext close error
    }
    state.handsfreeAudioCtx = null;
  }
  if (els.handsfreeToggleBtn) els.handsfreeToggleBtn.setAttribute('aria-pressed', 'false');
  if (els.handsfreeToggleLabel) els.handsfreeToggleLabel.textContent = 'Hands-Free Mode: Off';
  if (els.handsfreeStateBadge) els.handsfreeStateBadge.hidden = true;
}

async function startHandsfreeLoop() {
  if (!state.handsfreeFlag || state.handsfreeActive) return;
  if (!state.apiKeyConfigured && !state.demoMode) {
    showFeedback('Cannot enable hands-free mode: Gemini API key not set.');
    return;
  }
  if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === 'undefined') {
    showFeedback('Continuous audio listening is not supported in this browser.');
    return;
  }
  unlockSpeechSynthesis();
  try {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    state.handsfreeStream = stream;
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    if (!AudioCtx) {
      stopHandsfreeLoop();
      showFeedback('Web Audio API unavailable for hands-free voice detection.');
      return;
    }
    const audioCtx = new AudioCtx();
    state.handsfreeAudioCtx = audioCtx;
    const source = audioCtx.createMediaStreamSource(stream);
    const analyser = audioCtx.createAnalyser();
    analyser.fftSize = 1024;
    source.connect(analyser);

    state.handsfreeActive = true;
    if (els.handsfreeToggleBtn) els.handsfreeToggleBtn.setAttribute('aria-pressed', 'true');
    if (els.handsfreeToggleLabel) els.handsfreeToggleLabel.textContent = 'Hands-Free Mode: On (Stop)';
    if (els.handsfreeStateBadge) {
      els.handsfreeStateBadge.textContent = 'Auto-listening...';
      els.handsfreeStateBadge.hidden = false;
    }

    const pcmBuf = new Float32Array(analyser.fftSize);
    const speechThreshold = 0.025;
    const silenceStopMs = 1200;
    const minUtteranceMs = 400;

    state.handsfreeTimerId = window.setInterval(() => {
      if (!state.handsfreeActive || state.isProcessing || state.isRecording) return;
      if ('speechSynthesis' in window && window.speechSynthesis.speaking) return;

      analyser.getFloatTimeDomainData(pcmBuf);
      let sumSq = 0;
      for (let i = 0; i < pcmBuf.length; i += 1) {
        sumSq += pcmBuf[i] * pcmBuf[i];
      }
      const rms = Math.sqrt(sumSq / pcmBuf.length);
      const now = Date.now();

      if (rms >= speechThreshold) {
        state.handsfreeLastVoiceAt = now;
        if (!state.handsfreeSpeaking) {
          state.handsfreeSpeaking = true;
          state.handsfreeUtteranceStartedAt = now;
          state.handsfreeChunks = [];
          const mimeType = pickSupportedMimeType();
          const rec = mimeType ? new MediaRecorder(stream, { mimeType }) : new MediaRecorder(stream);
          state.handsfreeRecorder = rec;
          rec.addEventListener('dataavailable', (evt) => {
            if (evt.data && evt.data.size > 0) state.handsfreeChunks.push(evt.data);
          });
          rec.addEventListener('stop', () => {
            const elapsed = Date.now() - state.handsfreeUtteranceStartedAt;
            const effectiveMime = rec.mimeType || mimeType || 'audio/webm';
            const blob = new Blob(state.handsfreeChunks, { type: effectiveMime });
            state.handsfreeChunks = [];
            state.handsfreeRecorder = null;
            if (state.handsfreeActive && elapsed >= minUtteranceMs && blob.size >= 300) {
              if (els.handsfreeStateBadge) els.handsfreeStateBadge.textContent = 'Processing speech...';
              void submitAudioBlob(blob, effectiveMime).finally(() => {
                if (state.handsfreeActive && els.handsfreeStateBadge) {
                  els.handsfreeStateBadge.textContent = 'Auto-listening...';
                }
              });
            }
          });
          rec.start();
          if (els.handsfreeStateBadge) els.handsfreeStateBadge.textContent = 'Hearing voice...';
        }
      } else if (state.handsfreeSpeaking && now - state.handsfreeLastVoiceAt >= silenceStopMs) {
        state.handsfreeSpeaking = false;
        if (state.handsfreeRecorder && state.handsfreeRecorder.state === 'recording') {
          state.handsfreeRecorder.stop();
        }
      }
    }, 80);
  } catch {
    stopHandsfreeLoop();
    showFeedback('Microphone access denied for hands-free listening.');
  }
}

function stopRecording() {
  if (!state.isRecording || !state.mediaRecorder) return;
  if (state.mediaRecorder.state !== 'inactive') {
    state.mediaRecorder.stop();
  }
}

async function fetchJson(url, options = {}, timeoutMs = 10_000) {
  const signal = options.signal
    ? AbortSignal.any([options.signal, AbortSignal.timeout(timeoutMs)])
    : AbortSignal.timeout(timeoutMs);

  const headers = new Headers(options.headers || {});
  const sessionKey = getSessionApiKey();
  if (sessionKey && !headers.has('X-Gemini-Api-Key')) {
    headers.set('X-Gemini-Api-Key', sessionKey);
  }

  const response = await fetch(url, { ...options, headers, signal });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    if (response.status === 401 && state.pinRequired && url !== '/api/auth') {
      state.pinAuthenticated = false;
      applyHashRoute(false);
    }
    throw new Error(data.detail || data.message || `Request failed (${response.status})`);
  }
  return data;
}

const VOICE_QUEUE_DB = 'zabaani_offline_db';
const VOICE_QUEUE_STORE = 'voice_queue';

function openVoiceQueueDb() {
  return new Promise((resolve, reject) => {
    try {
      if (!('indexedDB' in window)) {
        reject(new Error('IndexedDB unavailable'));
        return;
      }
      const req = window.indexedDB.open(VOICE_QUEUE_DB, 1);
      req.onupgradeneeded = () => {
        const db = req.result;
        if (!db.objectStoreNames.contains(VOICE_QUEUE_STORE)) {
          db.createObjectStore(VOICE_QUEUE_STORE, { keyPath: 'id', autoIncrement: true });
        }
      };
      req.onsuccess = () => resolve(req.result);
      req.onerror = () => reject(req.error || new Error('IndexedDB open failed'));
    } catch (err) {
      reject(err);
    }
  });
}

async function enqueueOfflineVoiceBlob(blob, mimeType) {
  try {
    const db = await openVoiceQueueDb();
    await new Promise((resolve, reject) => {
      const tx = db.transaction(VOICE_QUEUE_STORE, 'readwrite');
      tx.objectStore(VOICE_QUEUE_STORE).add({
        blob,
        mimeType: mimeType || 'audio/webm',
        createdAt: Date.now(),
      });
      tx.oncomplete = () => resolve();
      tx.onerror = () => reject(tx.error || new Error('Queue write failed'));
    });
    db.close();
    return true;
  } catch {
    return false;
  }
}

async function listQueuedVoiceBlobs() {
  try {
    const db = await openVoiceQueueDb();
    const items = await new Promise((resolve, reject) => {
      const tx = db.transaction(VOICE_QUEUE_STORE, 'readonly');
      const req = tx.objectStore(VOICE_QUEUE_STORE).getAll();
      req.onsuccess = () => resolve(req.result || []);
      req.onerror = () => reject(req.error || new Error('Queue read failed'));
    });
    db.close();
    return items;
  } catch {
    return [];
  }
}

async function deleteQueuedVoiceBlob(id) {
  try {
    const db = await openVoiceQueueDb();
    await new Promise((resolve, reject) => {
      const tx = db.transaction(VOICE_QUEUE_STORE, 'readwrite');
      tx.objectStore(VOICE_QUEUE_STORE).delete(id);
      tx.oncomplete = () => resolve();
      tx.onerror = () => reject(tx.error || new Error('Queue delete failed'));
    });
    db.close();
  } catch {
    // Ignore storage errors in restricted environments
  }
}

async function updateOfflineBadgeUI() {
  if (!els.offlineStatusBadge) return;
  const isOffline = typeof navigator !== 'undefined' && navigator.onLine === false;
  let queuedCount = 0;
  try {
    const queued = await listQueuedVoiceBlobs();
    queuedCount = queued.length;
  } catch {
    queuedCount = 0;
  }

  if (!isOffline && queuedCount === 0) {
    els.offlineStatusBadge.hidden = true;
    return;
  }
  els.offlineStatusBadge.hidden = false;
  if (isOffline && queuedCount > 0) {
    els.offlineStatusBadge.textContent = `Offline · ${queuedCount} queued`;
  } else if (isOffline) {
    els.offlineStatusBadge.textContent = 'Offline';
  } else {
    els.offlineStatusBadge.textContent = `Syncing ${queuedCount}...`;
  }
}

async function postVoiceFormData(blob, mimeType) {
  const safeMime = mimeType || 'audio/webm';
  const ext = safeMime.includes('mp4') ? 'm4a' : safeMime.includes('ogg') ? 'ogg' : 'webm';
  const formData = new FormData();
  formData.append('audio', blob, `voice-note.${ext}`);
  formData.append('mime_type', safeMime);
  if (Array.isArray(state.chatHistory) && state.chatHistory.length > 0) {
    const recent = state.chatHistory.slice(-6).map((t) => ({ role: t.role, text: t.text }));
    formData.append('history', JSON.stringify(recent));
  }
  return fetchJson('/api/voice', { method: 'POST', body: formData }, 35_000);
}

async function flushOfflineVoiceQueue() {
  if (typeof navigator !== 'undefined' && navigator.onLine === false) {
    await updateOfflineBadgeUI();
    return;
  }
  const queued = await listQueuedVoiceBlobs();
  if (queued.length === 0) {
    await updateOfflineBadgeUI();
    return;
  }
  for (const item of queued) {
    try {
      const payload = await postVoiceFormData(item.blob, item.mimeType);
      await deleteQueuedVoiceBlob(item.id);
      await handleVoiceResponse(payload);
    } catch {
      break;
    }
  }
  await updateOfflineBadgeUI();
}

async function registerPwaServiceWorker() {
  try {
    if ('serviceWorker' in navigator) {
      await navigator.serviceWorker.register('/sw.js', { scope: '/' });
    }
  } catch {
    // Ignore SW registration restriction in test/private contexts
  }
}

async function submitAudioBlob(blob, mimeType) {
  if (typeof navigator !== 'undefined' && navigator.onLine === false) {
    const saved = await enqueueOfflineVoiceBlob(blob, mimeType);
    await updateOfflineBadgeUI();
    if (saved) {
      announce('You are offline. Voice note queued and will upload automatically when back online.');
      showFeedback('Offline: voice note queued and will sync automatically when online.');
    } else {
      showFeedback('Offline and unable to queue audio in browser storage.');
    }
    return;
  }

  setProcessingUI(true);
  try {
    const payload = await postVoiceFormData(blob, mimeType);
    await handleVoiceResponse(payload);
  } catch (err) {
    if (typeof navigator !== 'undefined' && navigator.onLine === false) {
      const saved = await enqueueOfflineVoiceBlob(blob, mimeType);
      await updateOfflineBadgeUI();
      if (saved) {
        showFeedback('Connection lost: voice note saved offline and will replay when back online.');
        return;
      }
    }
    showFeedback(err.message || 'Voice upload failed. Please try again.');
  } finally {
    setProcessingUI(false);
  }
}

function escapeRegExp(str) {
  return String(str).replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

function buildClarifiedPhrase(payload, chosenName) {
  const transcript = (payload.transcript || '').trim();
  const heardName = (payload.customer_name || '').trim();
  if (transcript && heardName) {
    const re = new RegExp(escapeRegExp(heardName), 'i');
    if (re.test(transcript)) {
      return transcript.replace(re, chosenName);
    }
  }
  const amount = Number(payload.total_amount) || 0;
  if (payload.intent === 'record_payment') {
    return `${chosenName} ne ₹${amount} jama kiye`;
  }
  if (payload.intent === 'add_credit') {
    const itemDesc = Array.isArray(payload.items) && payload.items.length > 0
      ? payload.items.map((it) => `${it.quantity || ''} ${it.name} ${it.price || ''}`.trim()).join(', ')
      : `₹${amount} udhaar`;
    return `${chosenName} ko ${itemDesc} total ₹${amount} udhaar likho`;
  }
  return `${chosenName} ka baaki kitna hai?`;
}

function renderChatThread() {
  if (!els.chatThreadSection || !els.chatThreadList) return;
  if (!Array.isArray(state.chatHistory) || state.chatHistory.length === 0) {
    els.chatThreadList.replaceChildren();
    els.chatThreadSection.hidden = true;
    return;
  }
  const nodes = state.chatHistory.map((turn) => {
    const isUser = turn.role === 'user';
    const wrapper = document.createElement('div');
    wrapper.className = isUser ? 'flex justify-end' : 'flex justify-start';

    const bubble = document.createElement('div');
    bubble.className = isUser
      ? 'chat-bubble-user max-w-[85%] rounded-2xl px-3.5 py-2.5 text-xs sm:text-sm font-medium space-y-1'
      : 'chat-bubble-assistant max-w-[90%] rounded-2xl px-3.5 py-2.5 text-xs sm:text-sm space-y-2';

    const textP = document.createElement('p');
    textP.className = isUser ? 'font-semibold' : 'leading-relaxed';
    textP.textContent = turn.text;
    bubble.appendChild(textP);

    if (!isUser) {
      const footer = document.createElement('div');
      footer.className = 'flex items-center justify-between gap-2';
      const langSpan = document.createElement('span');
      langSpan.className = 'text-[11px] font-semibold text-zinc-600';
      langSpan.textContent = turn.locale || '';

      const replayBtn = document.createElement('button');
      replayBtn.type = 'button';
      replayBtn.className =
        'min-h-[36px] px-2.5 py-1 rounded-xl border border-stone-300 bg-white hover:bg-stone-100 text-xs font-bold text-zinc-800 inline-flex items-center gap-1';
      const replayTxt = document.createElement('span');
      replayTxt.textContent = 'Replay';
      replayBtn.replaceChildren(createSpriteIcon('icon-volume-2', 'w-3.5 h-3.5 shrink-0'), replayTxt);
      replayBtn.addEventListener('click', () => {
        unlockSpeechSynthesis();
        void speakText(turn.text, turn.locale || 'en-IN');
      });

      footer.append(langSpan, replayBtn);
      bubble.appendChild(footer);
    }

    wrapper.appendChild(bubble);
    return wrapper;
  });

  els.chatThreadList.replaceChildren(...nodes);
  els.chatThreadSection.hidden = false;
  els.chatThreadList.scrollTop = els.chatThreadList.scrollHeight;
}

function recordConversationExchange(userText, assistantText, locale = 'en-IN') {
  const u = String(userText || '').trim();
  const a = String(assistantText || '').trim();
  if (u) state.chatHistory.push({ role: 'user', text: u });
  if (a) state.chatHistory.push({ role: 'assistant', text: a, locale });
  if (state.chatHistory.length > 6) {
    state.chatHistory = state.chatHistory.slice(-6);
  }
  renderChatThread();
}

async function submitPhraseText(phrase, options = {}) {
  if (state.isProcessing || state.isRecording) return;
  hideFeedback();
  setProcessingUI(true);
  try {
    const historyPayload = state.chatHistory.slice(-6).map((t) => ({ role: t.role, text: t.text }));
    const payload = await fetchJson(
      '/api/voice/text',
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          text: phrase,
          confirm_new: Boolean(options.confirmNew),
          history: historyPayload,
        }),
      },
      30_000,
    );
    await handleVoiceResponse(payload);
  } catch (err) {
    showFeedback(err.message || 'Could not process example phrase.');
  } finally {
    setProcessingUI(false);
  }
}

async function handleVoiceResponse(payload) {
  updateApiStatusUI(payload.api_key_configured, payload.demo_mode ?? state.demoMode);
  if (typeof payload.total_receivable === 'number') {
    updateTotalReceivable(payload.total_receivable);
  }

  if (payload.status === 'key_not_set') {
    showFeedback('Gemini API key not set — add GEMINI_API_KEY in .env to process voice.');
    els.keyWarningBanner.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    return;
  }

  if (!payload.ok) {
    const hasSuggestions = Array.isArray(payload.suggestions) && payload.suggestions.length > 0;
    if (payload.transcript || hasSuggestions || payload.can_confirm_new) {
      renderResultCard(payload);
    }
    showFeedback(payload.message || 'Could not understand the command. Please try again.');
    if (payload.spoken_reply) {
      speakText(payload.spoken_reply, payload.tts_locale || 'hi-IN');
    }
    return;
  }

  renderResultCard(payload);
  const replyLocale = payload.tts_locale || 'en-IN';
  const replyText = payload.spoken_reply || payload.message || '';
  recordConversationExchange(payload.transcript, replyText, replyLocale);
  void speakText(replyText, replyLocale);
  announce(replyText || 'Khata updated');
  if (payload.transaction?.id) {
    const actionWord = payload.intent === 'record_payment' ? 'Jama' : 'Udhaar';
    const verb = payload.intent === 'record_payment' ? 'Recorded' : 'Added';
    const label = payload.customer_name
      ? `${verb} ${formatInr(payload.total_amount)} ${actionWord} for ${payload.customer_name}`
      : 'Khata entry saved';
    showToast(label, payload.transaction.id);
  }
  if (payload.intent !== 'chat') {
    await Promise.all([
      loadLedger(state.searchQuery, payload.customer?.id ?? null),
      loadRecovery(),
      loadWeeklySummary(), loadDashboard(),
    ]);
  }
}

const LANGUAGE_LABELS = {
  hi: 'Hindi',
  hinglish: 'Hinglish',
  kn: 'Kannada (ಕನ್ನಡ)',
  en: 'English',
  ta: 'Tamil (தமிழ்)',
  te: 'Telugu (తెలుగు)',
  mr: 'Marathi (मराठी)',
  bn: 'Bengali (বাংলা)',
};

function renderResultCard(payload) {
  state.lastResultPayload = payload;
  els.resultSection.hidden = false;
  els.resultEditForm.hidden = true;

  if (payload.shop_upi_id) state.shopUpiId = payload.shop_upi_id;
  if (payload.shop_name) state.shopName = payload.shop_name;

  const badgeMeta = {
    add_credit: {
      iconId: 'icon-plus',
      label: 'Udhaar Added',
      classes: 'bg-orange-50 border-orange-300 text-[#9A3412]',
      amountLabel: 'Credit Added',
    },
    record_payment: {
      iconId: 'icon-check',
      label: 'Payment Received',
      classes: 'bg-emerald-50 border-emerald-300 text-emerald-900',
      amountLabel: 'Payment Received',
    },
    check_balance: {
      iconId: 'icon-help-circle',
      label: 'Balance Checked',
      classes: 'bg-sky-50 border-sky-300 text-sky-900',
      amountLabel: 'Current Balance',
    },
    daily_summary: {
      iconId: 'icon-bar-chart-2',
      label: 'Daily Summary',
      classes: 'bg-amber-50 border-amber-300 text-amber-900',
      amountLabel: 'Total Pending',
    },
    weekly_summary: {
      iconId: 'icon-calendar',
      label: 'Weekly Summary',
      classes: 'bg-amber-50 border-amber-300 text-amber-900',
      amountLabel: 'Total Pending',
    },
    correct_last: {
      iconId: 'icon-pencil',
      label: 'Corrected Last Entry',
      classes: 'bg-sky-50 border-sky-300 text-sky-900',
      amountLabel: 'Updated Amount',
    },
    chat: {
      iconId: 'icon-message-circle',
      label: 'Assistant Reply',
      classes: 'bg-sky-50 border-sky-300 text-sky-900',
      amountLabel: '',
    },
    unknown: {
      iconId: 'icon-alert-triangle',
      label: 'Needs Clarification',
      classes: 'bg-amber-50 border-amber-300 text-amber-900',
      amountLabel: 'Amount',
    },
  }[payload.intent] || {
    iconId: 'icon-circle-dot',
    label: 'Result',
    classes: 'bg-stone-100 border-stone-300 text-zinc-800',
    amountLabel: 'Amount',
  };

  const badgeText = document.createElement('span');
  badgeText.textContent = badgeMeta.label;
  els.resultIntentBadge.replaceChildren(createSpriteIcon(badgeMeta.iconId, 'w-3.5 h-3.5 shrink-0'), badgeText);
  els.resultIntentBadge.className = `inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-extrabold border ${badgeMeta.classes}`;
  const langName = LANGUAGE_LABELS[payload.detected_language] || (payload.detected_language || '').toUpperCase();
  els.resultLangBadge.textContent = langName ? `Detected: ${langName}` : '';
  els.resultHeading.textContent =
    payload.intent === 'chat'
      ? 'Zabaani Assistant'
      : payload.intent === 'daily_summary'
        ? "Today's Shop Hisaab"
        : payload.customer_name
          ? `${payload.customer_name}'s Khata`
          : 'Voice Entry';
  if (els.resultAmountWrap) {
    els.resultAmountWrap.hidden = payload.intent === 'chat';
  }
  els.resultAmountLabel.textContent = badgeMeta.amountLabel;
  const prevAmt = state.lastDisplayedAmount || 0;
  const nextAmt = Number(payload.total_amount) || 0;
  animateAmountDisplay(els.resultAmount, nextAmt, prevAmt);
  state.lastDisplayedAmount = nextAmt;
  els.resultTranscript.textContent = payload.transcript ? `“${payload.transcript}”` : '—';
  if (els.resultParsedChips) {
    const chips = [];
    const addChip = (labelText, toneClasses = 'bg-white border-stone-300 text-zinc-800') => {
      const span = document.createElement('span');
      span.className = `px-2.5 py-0.5 rounded-full border text-[11px] font-bold ${toneClasses}`;
      span.textContent = labelText;
      chips.push(span);
    };
    if (payload.intent === 'add_credit' || payload.intent === 'record_payment') {
      const isUdhaar = payload.intent === 'add_credit';
      addChip(
        `Type: ${isUdhaar ? 'Udhaar' : 'Jama'}`,
        isUdhaar ? 'bg-orange-50 border-orange-300 text-[#9A3412]' : 'bg-emerald-50 border-emerald-300 text-emerald-900',
      );
    }
    if (payload.customer_name) {
      addChip(`Customer: ${payload.customer_name}`, 'bg-orange-50 border-orange-300 text-[#9A3412]');
    }
    if (Array.isArray(payload.items)) {
      for (const item of payload.items.slice(0, 3)) {
        const qty = item.quantity ? ` ${item.quantity}` : '';
        addChip(`Item: ${item.name}${qty}`);
      }
    }
    if (payload.intent !== 'chat' && Number(payload.total_amount) > 0) {
      addChip(`Amount: ${formatInr(payload.total_amount)}`, 'bg-emerald-50 border-emerald-300 text-emerald-900');
    }
    if (chips.length > 0) {
      els.resultParsedChips.replaceChildren(...chips);
      els.resultParsedChips.hidden = false;
    } else {
      els.resultParsedChips.replaceChildren();
      els.resultParsedChips.hidden = true;
    }
  }
  const suggestions = Array.isArray(payload.suggestions) ? payload.suggestions : [];
  const showConfirmNew = Boolean(payload.can_confirm_new && payload.customer_name);
  els.resultNoiseTip.hidden = payload.status !== 'needs_clarification' || suggestions.length > 0;
  els.resultReply.textContent = payload.spoken_reply || payload.message || '';
  if (els.resultLimitWarning) {
    if (payload.limit_warning) {
      els.resultLimitWarning.textContent = payload.limit_warning;
      els.resultLimitWarning.hidden = false;
    } else {
      els.resultLimitWarning.hidden = true;
      els.resultLimitWarning.textContent = '';
    }
  }

  if (els.resultSuggestionsContainer && els.resultSuggestionsList) {
    if (!payload.ok && (suggestions.length > 0 || showConfirmNew)) {
      const chips = [];
      for (const name of suggestions) {
        const chip = document.createElement('button');
        chip.type = 'button';
        chip.className = 'suggestion-chip min-h-[44px] px-3.5 py-2 rounded-xl border-2 border-amber-500 bg-white hover:bg-amber-100 text-xs font-extrabold text-zinc-900';
        chip.textContent = `Did you mean ${name}?`;
        chip.addEventListener('click', () => {
          submitPhraseText(buildClarifiedPhrase(payload, name));
        });
        chips.push(chip);
      }
      if (showConfirmNew) {
        const newChip = document.createElement('button');
        newChip.type = 'button';
        newChip.className = 'confirm-new-chip min-h-[44px] px-3.5 py-2 rounded-xl border border-stone-400 bg-stone-50 hover:bg-stone-100 text-xs font-bold text-zinc-800';
        newChip.textContent = `Create new "${payload.customer_name}"`;
        newChip.addEventListener('click', () => {
          const phrase = (payload.transcript || '').trim() || buildClarifiedPhrase(payload, payload.customer_name);
          submitPhraseText(phrase, { confirmNew: true });
        });
        chips.push(newChip);
      }
      if (els.resultSuggestionsPrompt) {
        els.resultSuggestionsPrompt.textContent = suggestions.length > 0
          ? `Did you mean an existing customer instead of "${payload.customer_name}"?`
          : `Create a new customer "${payload.customer_name}"?`;
      }
      els.resultSuggestionsList.replaceChildren(...chips);
      els.resultSuggestionsContainer.hidden = false;
    } else {
      els.resultSuggestionsList.replaceChildren();
      els.resultSuggestionsContainer.hidden = true;
    }
  }

  if (payload.daily_summary) {
    els.dailyCreditToday.textContent = formatInr(payload.daily_summary.total_credit_today);
    els.dailyPaidToday.textContent = formatInr(payload.daily_summary.total_paid_today);
    els.dailyReceivable.textContent = formatInr(payload.daily_summary.total_receivable);
    els.resultDailySummaryContainer.hidden = false;
  } else if (payload.weekly_summary) {
    els.dailyCreditToday.textContent = formatInr(payload.weekly_summary.total_credit_week);
    els.dailyPaidToday.textContent = formatInr(payload.weekly_summary.total_paid_week);
    els.dailyReceivable.textContent = formatInr(payload.weekly_summary.total_receivable);
    els.resultDailySummaryContainer.hidden = false;
  } else {
    els.resultDailySummaryContainer.hidden = true;
  }

  // Render itemized breakdown safely via DOM nodes (zero innerHTML sinks)
  if (Array.isArray(payload.items) && payload.items.length > 0) {
    const rows = payload.items.map((item, idx) => {
      const tr = document.createElement('tr');
      tr.className = 'bill-item-row';
      tr.style.setProperty('--sibling-index', String(idx));
      const tdName = document.createElement('td');
      tdName.className = 'py-2 px-3 font-medium text-zinc-900';
      const nameWrap = document.createElement('span');
      nameWrap.className = 'inline-flex flex-wrap items-center gap-1.5';
      const nameText = document.createElement('span');
      nameText.textContent = item.name;
      nameWrap.appendChild(nameText);
      if (item.price_source === 'remembered') {
        const memTag = document.createElement('span');
        memTag.className = 'px-1.5 py-0.5 rounded-md bg-sky-100 text-sky-900 border border-sky-300 text-[10px] font-extrabold uppercase tracking-wide';
        memTag.textContent = 'remembered';
        nameWrap.appendChild(memTag);
      }
      tdName.appendChild(nameWrap);

      const tdQty = document.createElement('td');
      tdQty.className = 'py-2 px-3 text-zinc-700';
      tdQty.textContent = item.quantity || '1';

      const tdPrice = document.createElement('td');
      tdPrice.className = 'py-2 px-3 text-right font-bold text-zinc-900 tabular-nums';
      tdPrice.textContent = formatInr(item.price);

      tr.append(tdName, tdQty, tdPrice);
      return tr;
    });
    els.resultItemsBody.replaceChildren(...rows);
    els.resultItemsContainer.hidden = false;
  } else {
    els.resultItemsBody.replaceChildren();
    els.resultItemsContainer.hidden = true;
  }

  if (payload.whatsapp_url) {
    els.resultWhatsappLink.href = payload.whatsapp_url;
    els.resultWhatsappLink.hidden = false;
  } else {
    els.resultWhatsappLink.hidden = true;
  }

  if (payload.upi_url) {
    els.resultUpiQrBtn.hidden = false;
  } else {
    els.resultUpiQrBtn.hidden = true;
  }

  if (payload.transaction?.id) {
    state.lastTransactionId = payload.transaction.id;
    els.resultUndoBtn.hidden = false;
    els.resultEditAmountBtn.hidden = false;
  } else {
    state.lastTransactionId = null;
    els.resultUndoBtn.hidden = true;
    els.resultEditAmountBtn.hidden = true;
  }
}

function buildBalancePill(balance) {
  const pill = document.createElement('span');
  pill.className = 'inline-flex items-center gap-1.5 px-3 py-1 rounded-xl text-sm font-extrabold tabular-nums border';

  if (balance > 0) {
    pill.className += ' bg-orange-50 border-orange-300 text-[#9A3412]';
    pill.textContent = `${formatInr(balance)} Udhaar`;
  } else if (balance === 0) {
    pill.className += ' bg-emerald-50 border-emerald-300 text-emerald-900';
    pill.textContent = '₹0 Settled';
  } else {
    pill.className += ' bg-sky-50 border-sky-300 text-sky-900';
    pill.textContent = `${formatInr(Math.abs(balance))} Advance`;
  }
  return pill;
}

function buildTransactionRow(customer, tx) {
  const li = document.createElement('li');
  li.className = 'rounded-2xl border border-stone-200 bg-stone-50 p-3.5 space-y-2';

  const topRow = document.createElement('div');
  topRow.className = 'flex flex-wrap items-center justify-between gap-2';

  const metaLeft = document.createElement('div');
  metaLeft.className = 'flex flex-wrap items-center gap-2';

  const typeBadge = document.createElement('span');
  const isCredit = tx.tx_type === 'credit';
  typeBadge.className = isCredit
    ? 'inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-xs font-extrabold bg-orange-100 text-[#9A3412] border border-orange-300'
    : 'inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-xs font-extrabold bg-emerald-100 text-emerald-900 border border-emerald-300';
  const typeLabel = document.createElement('span');
  typeLabel.textContent = isCredit ? 'Udhaar' : 'Jama';
  typeBadge.replaceChildren(createSpriteIcon(isCredit ? 'icon-plus' : 'icon-check', 'w-3 h-3 shrink-0'), typeLabel);

  const timeSpan = document.createElement('span');
  timeSpan.className = 'text-xs font-medium text-zinc-600';
  timeSpan.textContent = formatDate(tx.created_at);

  metaLeft.append(typeBadge, timeSpan);

  const metaRight = document.createElement('div');
  metaRight.className = 'flex items-center gap-2';

  const amountSpan = document.createElement('span');
  amountSpan.className = 'text-sm font-extrabold text-zinc-900 tabular-nums';
  amountSpan.textContent = `${isCredit ? '+' : '-'}${formatInr(tx.total_amount)}`;

  const undoBtn = document.createElement('button');
  undoBtn.type = 'button';
  undoBtn.className =
    'min-h-[36px] px-2.5 py-1 rounded-lg border border-red-300 bg-white hover:bg-red-50 text-xs font-bold text-red-900';
  undoBtn.textContent = 'Delete';
  undoBtn.setAttribute(
    'aria-label',
    `Delete ${isCredit ? 'credit' : 'payment'} entry of ${formatInr(tx.total_amount)} for ${customer.name}`,
  );
  undoBtn.addEventListener('click', () => {
    void undoTransaction(tx.id);
  });

  metaRight.append(amountSpan, undoBtn);
  topRow.append(metaLeft, metaRight);
  li.appendChild(topRow);

  if (Array.isArray(tx.items) && tx.items.length > 0) {
    const itemsUl = document.createElement('ul');
    itemsUl.className = 'space-y-1 text-xs text-zinc-800 pl-2 border-l-2 border-stone-300';
    for (const item of tx.items) {
      const itemLi = document.createElement('li');
      itemLi.className = 'flex items-center justify-between gap-2';
      const label = document.createElement('span');
      label.className = 'inline-flex flex-wrap items-center gap-1.5';
      const labelText = document.createElement('span');
      labelText.textContent = item.quantity ? `${item.name} (${item.quantity})` : item.name;
      label.appendChild(labelText);
      if (item.price_source === 'remembered') {
        const memTag = document.createElement('span');
        memTag.className = 'px-1.5 py-0.5 rounded bg-sky-100 text-sky-900 border border-sky-300 text-[10px] font-bold';
        memTag.textContent = 'remembered';
        label.appendChild(memTag);
      }
      const price = document.createElement('span');
      price.className = 'font-bold tabular-nums';
      price.textContent = formatInr(item.price);
      itemLi.append(label, price);
      itemsUl.appendChild(itemLi);
    }
    li.appendChild(itemsUl);
  }

  if (tx.transcript) {
    const transcriptP = document.createElement('p');
    transcriptP.className = 'text-xs italic text-zinc-600';
    transcriptP.textContent = `“${tx.transcript}”`;
    li.appendChild(transcriptP);
  }

  return li;
}

function getCustomerInitials(name) {
  const parts = String(name || '')
    .trim()
    .split(/\s+/)
    .filter(Boolean);
  if (parts.length === 0) return '?';
  if (parts.length === 1) {
    return Array.from(parts[0])[0].toUpperCase();
  }
  return `${Array.from(parts[0])[0]}${Array.from(parts[1])[0]}`.toUpperCase();
}

function getAvatarPaletteIndex(name) {
  const key = String(name || '').trim().toLowerCase();
  let hash = 0;
  for (let i = 0; i < key.length; i += 1) {
    hash = (hash * 31 + key.charCodeAt(i)) >>> 0;
  }
  return hash % 6;
}

function buildCustomerCard(customer, openCustomerId) {
  const details = document.createElement('details');
  details.className = 'customer-card shadow-xs';
  if (openCustomerId !== null && customer.id === openCustomerId) {
    details.open = true;
  }

  const summary = document.createElement('summary');
  summary.className = 'customer-summary';

  const leftWrap = document.createElement('span');
  leftWrap.className = 'customer-summary-title';

  const avatar = document.createElement('span');
  const paletteIdx = getAvatarPaletteIndex(customer.normalized_name || customer.name);
  avatar.className = `customer-avatar customer-avatar--${paletteIdx}`;
  avatar.setAttribute('aria-hidden', 'true');
  avatar.textContent = getCustomerInitials(customer.name);

  const nameSpan = document.createElement('span');
  nameSpan.textContent = customer.name;

  const countSpan = document.createElement('span');
  countSpan.className = 'text-xs font-semibold text-zinc-600';
  countSpan.textContent = `(${customer.transaction_count} ${customer.transaction_count === 1 ? 'entry' : 'entries'})`;

  leftWrap.append(avatar, nameSpan, countSpan);

  const aging = customer.aging || {};
  const isOverdue = Number(aging.days_8_30 || 0) > 0 || Number(aging.days_30_plus || 0) > 0;
  if (isOverdue && Number(customer.balance) > 0) {
    const overdueChip = document.createElement('span');
    overdueChip.className = 'status-chip status-chip--overdue px-2 py-0.5 rounded-md bg-red-100 text-red-950 border border-red-300 text-[11px] font-extrabold';
    overdueChip.textContent = 'Overdue';
    leftWrap.appendChild(overdueChip);
  }

  if (customer.over_limit) {
    const overChip = document.createElement('span');
    overChip.className = 'over-limit-chip status-chip status-chip--over-limit px-2 py-0.5 rounded-md bg-red-100 text-red-950 border border-red-400 text-[11px] font-extrabold';
    const excess = Math.max(0, Number(customer.balance) - Number(customer.credit_limit || 0));
    overChip.textContent = excess > 0 ? `Over limit (+${formatInr(excess)})` : 'Over limit';
    leftWrap.appendChild(overChip);
  } else if (customer.near_limit) {
    const limitChip = document.createElement('span');
    limitChip.className = 'near-limit-chip status-chip status-chip--near-limit px-2 py-0.5 rounded-md bg-amber-100 text-amber-950 border border-amber-300 text-[11px] font-extrabold';
    limitChip.textContent = 'Near limit';
    leftWrap.appendChild(limitChip);
  }

  if (Number(customer.balance) === 0) {
    const settledChip = document.createElement('span');
    settledChip.className = 'status-chip status-chip--settled px-2 py-0.5 rounded-md bg-emerald-100 text-emerald-950 border border-emerald-300 text-[11px] font-extrabold';
    settledChip.textContent = 'Settled';
    leftWrap.appendChild(settledChip);
  }

  const balancePill = buildBalancePill(customer.balance);
  summary.append(leftWrap, balancePill);

  const body = document.createElement('div');
  body.className = 'px-4 pb-4 pt-2 border-t border-stone-200 space-y-3 bg-white';

  // Summary totals + WhatsApp link
  const actionBar = document.createElement('div');
  actionBar.className = 'flex flex-wrap items-center justify-between gap-2';

  const statsText = document.createElement('p');
  statsText.className = 'text-xs font-semibold text-zinc-700 tabular-nums';
  statsText.textContent = `Total Credit: ${formatInr(customer.total_credit)} · Paid: ${formatInr(customer.total_paid)}`;

  const actionButtons = document.createElement('div');
  actionButtons.className = 'flex flex-wrap items-center gap-2';

  const waLink = document.createElement('a');
  waLink.href = customer.whatsapp_url;
  waLink.target = '_blank';
  waLink.rel = 'noopener noreferrer';
  waLink.className =
    'min-h-[40px] inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-xl bg-[#047857] hover:bg-[#065F46] text-white text-xs font-bold shadow-xs';
  const waText = document.createElement('span');
  waText.textContent = `WhatsApp Bill (${customer.name})`;
  waLink.replaceChildren(createSpriteIcon('icon-message-circle', 'w-4 h-4 shrink-0'), waText);
  actionButtons.appendChild(waLink);

  if (customer.upi_url) {
    const qrBtn = document.createElement('button');
    qrBtn.type = 'button';
    qrBtn.className =
      'min-h-[40px] inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl border border-[#C2410C] bg-orange-50 hover:bg-orange-100 text-[#9A3412] text-xs font-extrabold';
    const qrText = document.createElement('span');
    qrText.textContent = 'Show UPI QR';
    qrBtn.replaceChildren(createSpriteIcon('icon-qr-code', 'w-4 h-4 shrink-0'), qrText);
    qrBtn.setAttribute('aria-label', `Show UPI QR code for ${customer.name} (${formatInr(customer.balance)})`);
    qrBtn.addEventListener('click', () => {
      openUpiQrDialog({
        upiUrl: customer.upi_url,
        customerName: customer.name,
        amount: customer.balance,
        shopName: state.shopName,
        shopUpiId: state.shopUpiId,
        transactionId: customer.transactions?.[0]?.id ?? null,
        customerId: customer.id,
      });
    });
    actionButtons.appendChild(qrBtn);
  }

  const pdfLink = document.createElement('a');
  pdfLink.href = `/api/customers/${customer.id}/statement.pdf`;
  pdfLink.download = `zabaani-statement-${customer.id}.pdf`;
  pdfLink.className =
    'min-h-[44px] inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl border border-stone-300 bg-white hover:bg-stone-100 text-zinc-900 text-xs font-bold';
  const pdfText = document.createElement('span');
  pdfText.textContent = 'PDF Statement';
  pdfLink.replaceChildren(createSpriteIcon('icon-download', 'w-3.5 h-3.5 shrink-0'), pdfText);
  pdfLink.setAttribute('aria-label', `Download PDF statement for ${customer.name}`);
  actionButtons.appendChild(pdfLink);

  const deleteCustomerBtn = document.createElement('button');
  deleteCustomerBtn.type = 'button';
  deleteCustomerBtn.className =
    'delete-customer-btn min-h-[44px] inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl border border-red-300 bg-red-50 hover:bg-red-100 text-red-900 text-xs font-bold';
  deleteCustomerBtn.textContent = 'Delete Customer';
  deleteCustomerBtn.setAttribute(
    'aria-label',
    `Delete ${customer.name} (${customer.transaction_count} entries, balance ${formatInr(customer.balance)})`,
  );
  deleteCustomerBtn.addEventListener('click', () => {
    openDeleteCustomerDialog(customer, deleteCustomerBtn);
  });
  actionButtons.appendChild(deleteCustomerBtn);

  actionBar.append(statsText, actionButtons);
  body.appendChild(actionBar);

  // Per-customer credit limit setter
  const limitForm = document.createElement('form');
  limitForm.className = 'flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-stone-200 bg-stone-50 px-3 py-2';
  const limitLabel = document.createElement('label');
  const limitInputId = `credit-limit-${customer.id}`;
  limitLabel.htmlFor = limitInputId;
  limitLabel.className = 'text-xs font-bold text-zinc-700';
  limitLabel.textContent = customer.credit_limit
    ? `Credit Limit: ${formatInr(customer.credit_limit)}`
    : 'Credit Limit (₹ optional):';

  const limitControls = document.createElement('div');
  limitControls.className = 'flex items-center gap-2';
  const limitInput = document.createElement('input');
  limitInput.id = limitInputId;
  limitInput.type = 'number';
  limitInput.min = '0';
  limitInput.step = '1';
  limitInput.placeholder = 'No limit';
  limitInput.value = customer.credit_limit ? String(customer.credit_limit) : '';
  limitInput.className = 'w-28 min-h-[44px] px-2.5 py-1 rounded-xl border border-stone-300 bg-white text-xs font-bold text-zinc-900 tabular-nums';

  const saveLimitBtn = document.createElement('button');
  saveLimitBtn.type = 'submit';
  saveLimitBtn.textContent = 'Set Limit';
  saveLimitBtn.className = 'min-h-[44px] px-3 py-1 rounded-xl border border-stone-300 bg-white hover:bg-stone-100 text-xs font-bold text-zinc-900';

  limitControls.append(limitInput, saveLimitBtn);
  limitForm.append(limitLabel, limitControls);
  limitForm.addEventListener('submit', async (event) => {
    event.preventDefault();
    const rawVal = limitInput.value.trim();
    const parsedVal = rawVal === '' ? null : Number(rawVal);
    if (parsedVal !== null && (!Number.isFinite(parsedVal) || parsedVal < 0)) {
      showFeedback('Credit limit must be zero or positive.');
      return;
    }
    saveLimitBtn.disabled = true;
    try {
      await fetchJson(`/api/customers/${customer.id}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ credit_limit: parsedVal }),
      }, 8_000);
      announce(`Updated credit limit for ${customer.name}.`);
      await loadLedger(state.searchQuery, customer.id);
    } catch (err) {
      showFeedback(err.message || 'Could not update credit limit.');
    } finally {
      saveLimitBtn.disabled = false;
    }
  });
  body.appendChild(limitForm);

  if (Array.isArray(customer.transactions) && customer.transactions.length > 0) {
    const txList = document.createElement('ul');
    txList.className = 'space-y-2';
    for (const tx of customer.transactions) {
      txList.appendChild(buildTransactionRow(customer, tx));
    }
    body.appendChild(txList);
  } else {
    const noTx = document.createElement('p');
    noTx.className = 'text-xs text-zinc-600 py-2';
    noTx.textContent = 'No transactions recorded yet.';
    body.appendChild(noTx);
  }

  details.append(summary, body);
  return details;
}

function syncToggleAllButton() {
  const cards = Array.from(els.ledgerList.querySelectorAll(':scope > details'));
  if (cards.length === 0) {
    els.toggleAllBtn.setAttribute('aria-expanded', 'false');
    els.toggleAllBtn.disabled = true;
    return;
  }
  els.toggleAllBtn.disabled = false;
  const allOpen = cards.every((card) => card.open);
  els.toggleAllBtn.setAttribute('aria-expanded', String(allOpen));
}

function renderLedgerSkeletons(count = 3) {
  const placeholders = [];
  for (let i = 0; i < count; i += 1) {
    const row = document.createElement('div');
    row.className = 'ledger-skeleton-card';
    row.setAttribute('aria-hidden', 'true');

    const left = document.createElement('div');
    left.className = 'flex items-center gap-2.5';
    const circle = document.createElement('span');
    circle.className = 'skeleton-line w-8 h-8 rounded-full';
    const bar = document.createElement('span');
    bar.className = 'skeleton-line w-32 h-4';
    left.append(circle, bar);

    const pill = document.createElement('span');
    pill.className = 'skeleton-line w-20 h-6';

    row.append(left, pill);
    placeholders.push(row);
  }
  els.ledgerEmpty.hidden = true;
  els.ledgerList.replaceChildren(...placeholders);
}

async function loadLedger(search = '', openCustomerId = null) {
  const url = search ? `/api/ledger?q=${encodeURIComponent(search)}` : '/api/ledger';
  if (!els.ledgerList.querySelector('details.customer-card')) {
    renderLedgerSkeletons(3);
  }
  try {
    const data = await fetchJson(url, {}, 8_000);
    updateTotalReceivable(data.total_receivable);
    els.ledgerCountSummary.textContent = `${data.customer_count} ${data.customer_count === 1 ? 'customer' : 'customers'} in khata`;

    if (!data.customers || data.customers.length === 0) {
      els.ledgerList.replaceChildren();
      els.ledgerEmpty.hidden = false;
      syncToggleAllButton();
      return;
    }

    els.ledgerEmpty.hidden = true;
    const cards = data.customers.map((customer) => buildCustomerCard(customer, openCustomerId));
    els.ledgerList.replaceChildren(...cards);
    syncToggleAllButton();
  } catch (err) {
    showFeedback(err.message || 'Could not load khata ledger.');
  }
}

function updateRemindAllButton() {
  if (!els.remindAllBtn) return;
  const items = state.recoveryItems || [];
  if (items.length === 0) {
    els.remindAllBtn.hidden = true;
    return;
  }
  els.remindAllBtn.hidden = false;
  if (state.recoveryCursor >= items.length) {
    els.remindAllBtn.textContent = 'Start Reminders Over (1 by 1)';
    return;
  }
  if (state.recoveryCursor === 0) {
    els.remindAllBtn.textContent = `Remind All (${items.length}, 1 by 1)`;
  } else {
    const nextItem = items[state.recoveryCursor];
    els.remindAllBtn.textContent = `Remind Next: ${nextItem.name} (${state.recoveryCursor + 1}/${items.length})`;
  }
}

function renderRecoveryList(data) {
  if (!els.recoveryList || !els.recoveryEmpty || !els.recoverySummaryText) return;
  const items = Array.isArray(data.items) ? data.items : [];
  state.recoveryItems = items;
  if (state.recoveryCursor > items.length) {
    state.recoveryCursor = 0;
  }

  els.recoverySummaryText.textContent =
    `${items.length} pending · 8–30d: ${formatInr(data.total_8_30 || 0)} · 30+d: ${formatInr(data.total_30_plus || 0)}`;

  if (items.length === 0) {
    els.recoveryList.replaceChildren();
    els.recoveryEmpty.hidden = false;
    updateRemindAllButton();
    return;
  }

  els.recoveryEmpty.hidden = true;
  const rows = items.map((item) => {
    const row = document.createElement('div');
    row.className = 'rounded-2xl border border-stone-200 bg-stone-50 p-3 flex flex-wrap items-center justify-between gap-2.5';

    const info = document.createElement('div');
    info.className = 'space-y-1';

    const titleRow = document.createElement('div');
    titleRow.className = 'flex flex-wrap items-center gap-2';

    const nameEl = document.createElement('span');
    nameEl.className = 'text-sm font-extrabold text-zinc-900';
    nameEl.textContent = item.name;

    const amtEl = document.createElement('span');
    amtEl.className = 'text-sm font-extrabold text-[#9A3412] tabular-nums';
    amtEl.textContent = formatInr(item.balance);

    const ageChip = document.createElement('span');
    if (item.aging.days_30_plus > 0) {
      ageChip.className = 'px-2 py-0.5 rounded-md text-[11px] font-extrabold bg-red-100 text-red-900 border border-red-300';
      ageChip.textContent = `30+ days overdue (${item.oldest_days}d)`;
    } else if (item.aging.days_8_30 > 0) {
      ageChip.className = 'px-2 py-0.5 rounded-md text-[11px] font-extrabold bg-amber-100 text-amber-950 border border-amber-300';
      ageChip.textContent = `8–30 days (${item.oldest_days}d)`;
    } else {
      ageChip.className = 'px-2 py-0.5 rounded-md text-[11px] font-bold bg-stone-200 text-zinc-800 border border-stone-300';
      ageChip.textContent = `0–7 days (${item.oldest_days}d)`;
    }

    titleRow.append(nameEl, amtEl, ageChip);
    if (state.remindedIds.has(item.customer_id)) {
      const doneChip = document.createElement('span');
      doneChip.className = 'px-2 py-0.5 rounded-md text-[11px] font-bold bg-emerald-100 text-emerald-900 border border-emerald-300';
      doneChip.textContent = 'Opened';
      titleRow.appendChild(doneChip);
    }

    const bucketDetail = document.createElement('p');
    bucketDetail.className = 'text-[11px] font-medium text-zinc-600 tabular-nums';
    bucketDetail.textContent =
      `0–7d: ${formatInr(item.aging.days_0_7)} · 8–30d: ${formatInr(item.aging.days_8_30)} · 30+d: ${formatInr(item.aging.days_30_plus)}`;

    info.append(titleRow, bucketDetail);

    const waBtn = document.createElement('a');
    waBtn.href = item.whatsapp_reminder_url;
    waBtn.target = '_blank';
    waBtn.rel = 'noopener noreferrer';
    waBtn.className =
      'min-h-[44px] inline-flex items-center justify-center gap-1.5 px-3.5 py-2 rounded-xl bg-[#047857] hover:bg-[#065F46] text-white text-xs font-bold shadow-xs';
    waBtn.textContent = `WhatsApp Reminder (${item.name})`;
    waBtn.addEventListener('click', () => {
      state.remindedIds.add(item.customer_id);
      renderRecoveryList({ ...data, items });
    });

    row.append(info, waBtn);
    return row;
  });

  els.recoveryList.replaceChildren(...rows);
  updateRemindAllButton();
}

async function loadRecovery() {
  if (!els.recoverySection) return;
  try {
    const data = await fetchJson('/api/recovery', {}, 8_000);
    state.lastRecoveryPayload = data;
    renderRecoveryList(data);
  } catch {
    // Non-fatal UI panel refresh
  }
}

async function loadWeeklySummary() {
  if (!els.weeklySummarySection) return;
  try {
    const data = await fetchJson('/api/summary/week', {}, 8_000);
    state.lastWeeklySummary = data;
    if (els.weeklyRangeLabel && data.start_date && data.end_date) {
      els.weeklyRangeLabel.textContent = `${data.start_date} to ${data.end_date}`;
    }
    if (els.weeklyCreditTotal) els.weeklyCreditTotal.textContent = formatInr(data.total_credit_week);
    if (els.weeklyPaidTotal) els.weeklyPaidTotal.textContent = formatInr(data.total_paid_week);
    if (els.weeklyPendingTotal) els.weeklyPendingTotal.textContent = formatInr(data.total_receivable);
  } catch {
    // Non-fatal summary panel refresh
  }
}

function renderDashboardSvgChart(series) {
  const svg = els.dashboardSvgChart;
  if (!svg) return;
  const ns = 'http://www.w3.org/2000/svg';
  const days = Array.isArray(series) ? series : [];

  const padL = 46;
  const padR = 10;
  const padT = 14;
  const padB = 28;
  const chartW = 420 - padL - padR;
  const chartH = 180 - padT - padB;

  const rawMax = days.reduce((acc, d) => Math.max(acc, Number(d.credit) || 0, Number(d.paid) || 0), 0);
  const niceMax = rawMax <= 0 ? 100 : Math.ceil(rawMax / 50) * 50;

  const nodes = [];
  // Horizontal Y gridlines & axis labels (0, mid, max) in currentColor for light/dark readability
  for (const frac of [0, 0.5, 1]) {
    const val = Math.round(niceMax * frac);
    const y = padT + chartH - frac * chartH;

    const line = document.createElementNS(ns, 'line');
    line.setAttribute('x1', String(padL));
    line.setAttribute('x2', String(420 - padR));
    line.setAttribute('y1', y.toFixed(1));
    line.setAttribute('y2', y.toFixed(1));
    line.setAttribute('stroke', 'currentColor');
    line.setAttribute('stroke-opacity', frac === 0 ? '0.45' : '0.18');
    if (frac > 0) line.setAttribute('stroke-dasharray', '3 3');
    nodes.push(line);

    const lbl = document.createElementNS(ns, 'text');
    lbl.setAttribute('x', String(padL - 6));
    lbl.setAttribute('y', (y + 3.5).toFixed(1));
    lbl.setAttribute('text-anchor', 'end');
    lbl.setAttribute('font-size', '10');
    lbl.setAttribute('fill', 'currentColor');
    lbl.textContent = `₹${val}`;
    nodes.push(lbl);
  }

  // Y & X axis spines
  const yAxis = document.createElementNS(ns, 'line');
  yAxis.setAttribute('x1', String(padL));
  yAxis.setAttribute('x2', String(padL));
  yAxis.setAttribute('y1', String(padT));
  yAxis.setAttribute('y2', String(padT + chartH));
  yAxis.setAttribute('stroke', 'currentColor');
  yAxis.setAttribute('stroke-opacity', '0.45');
  nodes.push(yAxis);

  const count = Math.max(days.length, 1);
  const slotW = chartW / count;
  const barW = Math.min(16, Math.max(8, (slotW - 12) / 2));

  days.forEach((day, idx) => {
    const cx = padL + idx * slotW + slotW / 2;
    const creditVal = Number(day.credit) || 0;
    const paidVal = Number(day.paid) || 0;

    const creditH = (creditVal / niceMax) * chartH;
    const paidH = (paidVal / niceMax) * chartH;

    const cRect = document.createElementNS(ns, 'rect');
    cRect.setAttribute('x', (cx - barW - 1.5).toFixed(1));
    cRect.setAttribute('y', (padT + chartH - creditH).toFixed(1));
    cRect.setAttribute('width', barW.toFixed(1));
    cRect.setAttribute('height', Math.max(creditH, creditVal > 0 ? 2 : 0).toFixed(1));
    cRect.setAttribute('rx', '2');
    cRect.setAttribute('fill', '#c2410c');
    nodes.push(cRect);

    const pRect = document.createElementNS(ns, 'rect');
    pRect.setAttribute('x', (cx + 1.5).toFixed(1));
    pRect.setAttribute('y', (padT + chartH - paidH).toFixed(1));
    pRect.setAttribute('width', barW.toFixed(1));
    pRect.setAttribute('height', Math.max(paidH, paidVal > 0 ? 2 : 0).toFixed(1));
    pRect.setAttribute('rx', '2');
    pRect.setAttribute('fill', '#047857');
    nodes.push(pRect);

    const dayText = document.createElementNS(ns, 'text');
    dayText.setAttribute('x', cx.toFixed(1));
    dayText.setAttribute('y', String(padT + chartH + 16));
    dayText.setAttribute('text-anchor', 'middle');
    dayText.setAttribute('font-size', '10');
    dayText.setAttribute('font-weight', '600');
    dayText.setAttribute('fill', 'currentColor');
    dayText.textContent = day.label || day.date.slice(5);
    nodes.push(dayText);
  });

  svg.setAttribute('aria-label', `7-day credit vs payment chart up to ${formatInr(niceMax)}`);
  svg.replaceChildren(...nodes);
}

function renderTopDebtors(debtors) {
  if (!els.topDebtorsList) return;
  const list = Array.isArray(debtors) ? debtors : [];
  if (list.length === 0) {
    const li = document.createElement('li');
    li.className = 'text-xs text-zinc-600 py-2';
    li.textContent = 'No pending debtors right now.';
    els.topDebtorsList.replaceChildren(li);
    return;
  }

  const items = list.map((d, idx) => {
    const li = document.createElement('li');
    li.className = 'flex items-center justify-between gap-2 rounded-xl bg-white border border-stone-200 px-2.5 py-2 text-xs';
    const left = document.createElement('span');
    left.className = 'font-bold text-zinc-900 truncate';
    left.textContent = `${idx + 1}. ${d.name}`;
    const right = document.createElement('span');
    right.className = 'font-extrabold text-[#9A3412] tabular-nums shrink-0';
    right.textContent = formatInr(d.balance);
    li.append(left, right);
    return li;
  });
  els.topDebtorsList.replaceChildren(...items);
}

async function loadDashboard() {
  if (!els.dashboardSection) return;
  try {
    const data = await fetchJson('/api/dashboard', {}, 8_000);
    if (els.kpiCreditToday && data.today) {
      els.kpiCreditToday.textContent = formatInr(data.today.total_credit_today);
    }
    if (els.kpiPaidToday && data.today) {
      els.kpiPaidToday.textContent = formatInr(data.today.total_paid_today);
    }
    if (els.kpiTotalPending && data.today) {
      els.kpiTotalPending.textContent = formatInr(data.today.total_receivable);
    }
    renderDashboardSvgChart(data.daily_series);
    renderTopDebtors(data.top_debtors);
  } catch {
    // Keep stable layout on offline dashboard error
  }
}

function renderPhotoImportPreview() {
  if (!els.photoImportPreview || !els.photoImportTbody) return;
  const rows = state.photoImportRows || [];
  if (rows.length === 0) {
    els.photoImportTbody.replaceChildren();
    els.photoImportPreview.hidden = true;
    return;
  }

  const trNodes = rows.map((row, idx) => {
    const tr = document.createElement('tr');

    const tdName = document.createElement('td');
    tdName.className = 'p-2';
    const nameInput = document.createElement('input');
    nameInput.type = 'text';
    nameInput.value = row.name || '';
    nameInput.setAttribute('aria-label', `Customer name row ${idx + 1}`);
    nameInput.className = 'w-full min-h-[44px] px-2.5 py-1.5 rounded-lg border border-stone-300 bg-white text-xs font-bold text-zinc-900';
    nameInput.addEventListener('input', () => {
      state.photoImportRows[idx].name = nameInput.value;
    });
    tdName.appendChild(nameInput);

    const tdBal = document.createElement('td');
    tdBal.className = 'p-2';
    const balInput = document.createElement('input');
    balInput.type = 'number';
    balInput.min = '0';
    balInput.step = '0.01';
    balInput.inputMode = 'decimal';
    balInput.value = String(Number(row.balance) || 0);
    balInput.setAttribute('aria-label', `Balance in INR row ${idx + 1}`);
    balInput.className = 'w-28 min-h-[44px] px-2.5 py-1.5 rounded-lg border border-stone-300 bg-white text-xs font-bold text-zinc-900 tabular-nums';
    balInput.addEventListener('input', () => {
      state.photoImportRows[idx].balance = Math.max(0, Number(balInput.value) || 0);
      state.photoImportRows[idx].entries = [];
    });
    tdBal.appendChild(balInput);

    const tdAct = document.createElement('td');
    tdAct.className = 'p-2 text-right';
    const removeBtn = document.createElement('button');
    removeBtn.type = 'button';
    removeBtn.textContent = 'Remove';
    removeBtn.className = 'min-h-[44px] px-3 py-1.5 rounded-lg border border-red-300 bg-red-50 hover:bg-red-100 text-red-900 text-xs font-bold';
    removeBtn.setAttribute('aria-label', `Remove ${row.name || 'row'}`);
    removeBtn.addEventListener('click', () => {
      state.photoImportRows.splice(idx, 1);
      renderPhotoImportPreview();
    });
    tdAct.appendChild(removeBtn);

    tr.append(tdName, tdBal, tdAct);
    return tr;
  });

  els.photoImportTbody.replaceChildren(...trNodes);
  els.photoImportPreview.hidden = false;
}

async function undoTransaction(transactionId) {
  try {
    const res = await fetchJson(`/api/transactions/${transactionId}`, { method: 'DELETE' }, 8_000);
    updateTotalReceivable(res.total_receivable);
    if (state.lastTransactionId === transactionId) {
      state.lastTransactionId = null;
      els.resultUndoBtn.hidden = true;
      els.resultEditAmountBtn.hidden = true;
      els.resultEditForm.hidden = true;
      els.resultUpiQrBtn.hidden = true;
      if (res.customer?.whatsapp_url) {
        els.resultWhatsappLink.href = res.customer.whatsapp_url;
      } else {
        els.resultWhatsappLink.hidden = true;
      }
      els.resultReply.textContent = res.customer
        ? `Entry undone. ${res.customer.name}'s balance reverted to ${formatInr(res.customer.balance)}.`
        : 'Entry undone and removed from ledger.';
    }
    announce('Transaction removed and balance reverted.');
    showToast('Entry undone and balance reverted.');
    await Promise.all([
      loadLedger(state.searchQuery, res.customer?.id ?? null),
      loadRecovery(),
      loadWeeklySummary(), loadDashboard(),
    ]);
  } catch (err) {
    showFeedback(err.message || 'Could not undo entry.');
  }
}

async function saveEditedAmount(transactionId, newAmount) {
  try {
    const res = await fetchJson(
      `/api/transactions/${transactionId}`,
      {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ total_amount: newAmount }),
      },
      8_000,
    );
    updateTotalReceivable(res.total_receivable);
    els.resultEditForm.hidden = true;
    els.resultAmount.textContent = formatInr(res.transaction.total_amount);

    if (state.lastResultPayload) {
      state.lastResultPayload = {
        ...state.lastResultPayload,
        total_amount: res.transaction.total_amount,
        customer: res.customer,
        transaction: res.transaction,
        whatsapp_url: res.whatsapp_url || '',
        upi_url: res.upi_url || '',
        total_receivable: res.total_receivable,
      };
    }

    if (res.whatsapp_url) {
      els.resultWhatsappLink.href = res.whatsapp_url;
      els.resultWhatsappLink.hidden = false;
    }
    els.resultUpiQrBtn.hidden = !res.upi_url;

    const updatedReply = `Amount updated to ${formatInr(res.transaction.total_amount)}. ${res.customer.name}'s balance: ${formatInr(res.customer.balance)}.`;
    els.resultReply.textContent = updatedReply;
    speakText(updatedReply, state.lastTtsLocale);
    announce(updatedReply);
    await Promise.all([
      loadLedger(state.searchQuery, res.customer?.id ?? null),
      loadRecovery(),
      loadWeeklySummary(), loadDashboard(),
    ]);
  } catch (err) {
    showFeedback(err.message || 'Could not update amount.');
  }
}

async function removeCustomer(customerId, customerName) {
  try {
    const res = await fetchJson(`/api/customers/${customerId}`, { method: 'DELETE' }, 8_000);
    updateTotalReceivable(res.total_receivable);
    if (state.lastResultPayload?.customer?.id === customerId) {
      state.lastTransactionId = null;
      els.resultUndoBtn.hidden = true;
      els.resultEditAmountBtn.hidden = true;
      els.resultEditForm.hidden = true;
      els.resultWhatsappLink.hidden = true;
      els.resultUpiQrBtn.hidden = true;
    }
    announce(`Deleted ${customerName}'s khata.`);
    await Promise.all([loadLedger(state.searchQuery), loadRecovery(), loadWeeklySummary(), loadDashboard()]);
    const firstSummary = els.ledgerList.querySelector('details > summary');
    if (firstSummary) {
      firstSummary.focus();
    } else {
      els.customerSearchInput.focus();
    }
  } catch (err) {
    showFeedback(err.message || 'Could not delete customer.');
  }
}

function openDeleteCustomerDialog(customer, triggerEl = null) {
  state.pendingDeleteCustomer = customer;
  state.deleteDialogTrigger = triggerEl;
  const count = Number(customer.transaction_count) || 0;
  const entryWord = count === 1 ? 'entry' : 'entries';
  const balLabel = customer.balance < 0
    ? `${formatInr(Math.abs(customer.balance))} Advance`
    : formatInr(customer.balance);
  els.deleteCustomerName.textContent = customer.name;
  els.deleteCustomerSummary.textContent = `${count} ${entryWord} · Balance: ${balLabel}`;
  els.deleteCustomerDialog.showModal();
}

function enrichUpiUrlWithRef(upiUrl, customerName, transactionId = null, customerId = null) {
  let enriched = String(upiUrl || '');
  if (!enriched) return '';
  if (customerName && !enriched.includes('&tn=')) {
    const note = `${customerName} Khata`.trim().slice(0, 80);
    enriched += `&tn=${encodeURIComponent(note)}`;
  }
  const refCode = transactionId ? `ZAB-${transactionId}` : (customerId ? `ZAB-C${customerId}` : '');
  if (refCode && !enriched.includes('&tr=')) {
    enriched += `&tr=${encodeURIComponent(refCode)}`;
  }
  return enriched;
}

function openUpiQrDialog({ upiUrl, customerName, amount, shopName, shopUpiId, transactionId = null, customerId = null }) {
  if (!upiUrl) return;
  const resolvedUrl = enrichUpiUrlWithRef(upiUrl, customerName, transactionId, customerId);
  state.activeUpiUrl = resolvedUrl;
  const numericAmount = Number(amount) || 0;
  state.activeQrCustomer = customerId && numericAmount > 0 ? { id: customerId, name: customerName || 'Customer', amount: numericAmount } : null;
  if (els.upiMarkPaidBtn) {
    els.upiMarkPaidBtn.hidden = !state.activeQrCustomer;
    els.upiMarkPaidBtn.disabled = false;
  }
  els.upiQrShopName.textContent = shopName || state.shopName;
  els.upiQrCustomer.textContent = customerName ? `Payment from ${customerName}` : 'Pending Balance';
  els.upiQrAmount.textContent = formatInr(amount);
  els.upiQrVpa.textContent = shopUpiId || state.shopUpiId;
  els.upiQrDeepLink.href = resolvedUrl;

  const svg = createQrSvgElement(resolvedUrl, `UPI QR code for ${customerName || 'customer'} ${formatInr(amount)}`);
  els.upiQrSvgContainer.replaceChildren(svg);

  clearTimeout(state.copyStatusTimerId);
  els.copyUpiStatus.classList.remove('is-visible');
  els.copyUpiStatus.textContent = '';

  els.upiQrDialog.showModal();
}

function showCopyFeedback(ok) {
  clearTimeout(state.copyStatusTimerId);
  let msg = ok ? 'Copied' : 'Copy failed';
  if (msg === state.lastCopyMessage) msg += '\u00A0';
  state.lastCopyMessage = msg;

  els.copyUpiStatus.textContent = '';
  els.copyUpiStatus.classList.add('is-visible');
  requestAnimationFrame(() => {
    els.copyUpiStatus.textContent = msg;
  });
  state.copyStatusTimerId = window.setTimeout(() => {
    els.copyUpiStatus.classList.remove('is-visible');
    els.copyUpiStatus.textContent = '';
  }, 2200);
}

async function copyActiveUpiLink() {
  if (!state.activeUpiUrl) return;
  try {
    await navigator.clipboard.writeText(state.activeUpiUrl);
    showCopyFeedback(true);
  } catch {
    showCopyFeedback(false);
  }
}

async function refreshApiStatus() {
  try {
    const status = await fetchJson('/api/status', {}, 6_000);
    if (status.shop_upi_id) state.shopUpiId = status.shop_upi_id;
    if (status.shop_name) state.shopName = status.shop_name;
    state.pinRequired = Boolean(status.pin_required);
    state.pinAuthenticated = status.pin_authenticated !== false;
    state.handsfreeFlag = Boolean(status.handsfree);
    if (els.handsfreeControls) {
      els.handsfreeControls.hidden = !state.handsfreeFlag;
    }
    if (!state.handsfreeFlag && state.handsfreeActive) {
      stopHandsfreeLoop();
    }
    if (els.lockKhataBtn) {
      els.lockKhataBtn.hidden = !state.pinRequired;
    }
    if (els.settingsShopInfo) {
      els.settingsShopInfo.textContent = `${state.shopName} · ${state.shopUpiId}`;
    }
    updateApiStatusUI(status.api_key_configured, status.demo_mode);
    return status.api_key_configured;
  } catch {
    updateApiStatusUI(false, state.demoMode);
    return false;
  }
}

const VALID_ROUTES = new Set(['home', 'khata', 'reports', 'settings']);

function resolveRouteFromHash() {
  const raw = (window.location.hash || '#home').replace(/^#/, '').toLowerCase();
  return VALID_ROUTES.has(raw) ? raw : 'home';
}

function applyHashRoute(announceChange = false) {
  const locked = state.pinRequired && !state.pinAuthenticated;
  if (els.pinLockSection) {
    els.pinLockSection.hidden = !locked;
  }
  if (els.primaryNav) {
    els.primaryNav.hidden = locked;
  }
  if (els.mobileCenterMicBtn) {
    els.mobileCenterMicBtn.hidden = locked || route === 'home';
  }

  if (locked) {
    if (els.demoModeBanner) els.demoModeBanner.hidden = true;
    if (els.keyWarningBanner) els.keyWarningBanner.hidden = true;
    if (els.voiceSection) els.voiceSection.hidden = true;
    if (els.resultSection) els.resultSection.hidden = true;
    if (els.ledgerSection) els.ledgerSection.hidden = true;
    if (els.dashboardSection) els.dashboardSection.hidden = true;
    if (els.recoverySection) els.recoverySection.hidden = true;
    if (els.weeklySummarySection) els.weeklySummarySection.hidden = true;
    if (els.askLedgerSection) els.askLedgerSection.hidden = true;
    if (els.settingsSection) els.settingsSection.hidden = true;
    return;
  }

  const route = resolveRouteFromHash();
  state.currentRoute = route;

  for (const link of els.navLinks) {
    if (link.dataset.route === route) {
      link.setAttribute('aria-current', 'page');
    } else {
      link.removeAttribute('aria-current');
    }
  }

  const showHome = route === 'home';
  if (els.demoModeBanner) els.demoModeBanner.hidden = !state.demoMode;
  if (els.keyWarningBanner) els.keyWarningBanner.hidden = state.apiKeyConfigured || state.demoMode;
  if (els.voiceSection) els.voiceSection.hidden = !showHome;
  if (els.resultSection) {
    const hasResult = Boolean(state.lastResultPayload);
    els.resultSection.hidden = !(showHome && hasResult);
  }
  if (els.ledgerSection) els.ledgerSection.hidden = !(showHome || route === 'khata');
  if (els.dashboardSection) els.dashboardSection.hidden = !(showHome || route === 'reports');
  if (els.weeklySummarySection) els.weeklySummarySection.hidden = !(showHome || route === 'reports');
  if (els.recoverySection) els.recoverySection.hidden = !(showHome || route === 'reports');
  if (els.askLedgerSection) els.askLedgerSection.hidden = !(showHome || route === 'reports');
  if (els.settingsSection) els.settingsSection.hidden = route !== 'settings';

  if (announceChange) {
    window.scrollTo({ top: 0, behavior: 'auto' });
    const labels = {
      home: 'Home view',
      khata: 'Customer Khata view',
      reports: 'Reports view',
      settings: 'Settings view',
    };
    announce(`Switched to ${labels[route] || 'Home view'}`);
  }
}

async function initApp() {
  void registerPwaServiceWorker();
  await updateOfflineBadgeUI();
  await refreshApiStatus();
  applyHashRoute(false);
  if (!state.pinRequired || state.pinAuthenticated) {
    await Promise.all([loadLedger(''), loadRecovery(), loadWeeklySummary(), loadDashboard()]);
    void flushOfflineVoiceQueue();
  }
}

function clearKeyInputError() {
  els.geminiKeyInput.removeAttribute('aria-invalid');
  els.geminiKeyError.hidden = true;
  els.geminiKeyError.textContent = '';
}

function showKeyInputError(message) {
  els.geminiKeyInput.setAttribute('aria-invalid', 'true');
  els.geminiKeyError.textContent = message;
  els.geminiKeyError.hidden = false;
  els.geminiKeyInput.focus();
}

function openApiKeyDialog() {
  clearKeyInputError();
  els.geminiKeyInput.value = getSessionApiKey();
  els.geminiKeyInput.type = 'password';
  els.toggleKeyVisibilityBtn.setAttribute('aria-pressed', 'false');
  els.toggleKeyVisibilityBtn.setAttribute('aria-label', 'Show API key');
  els.toggleKeyVisibilityBtn.textContent = 'Show';
  els.apiKeyDialog.showModal();
}

els.apiStatusPill.addEventListener('click', openApiKeyDialog);
els.openKeyDialogBtn.addEventListener('click', openApiKeyDialog);
els.closeKeyDialogX.addEventListener('click', () => {
  els.apiKeyDialog.close('cancel');
});

els.toggleKeyVisibilityBtn.addEventListener('click', () => {
  const show = els.geminiKeyInput.type === 'password';
  els.geminiKeyInput.type = show ? 'text' : 'password';
  els.toggleKeyVisibilityBtn.setAttribute('aria-pressed', String(show));
  els.toggleKeyVisibilityBtn.setAttribute('aria-label', show ? 'Hide API key' : 'Show API key');
  els.toggleKeyVisibilityBtn.textContent = show ? 'Hide' : 'Show';
});

els.geminiKeyInput.addEventListener('input', clearKeyInputError);

els.apiKeyForm.addEventListener('submit', (event) => {
  const action = event.submitter?.value || 'save';
  if (action !== 'save') return;

  const candidate = els.geminiKeyInput.value.trim();
  if (!isLikelyValidApiKey(candidate)) {
    event.preventDefault();
    showKeyInputError('Please enter a valid Gemini API key (e.g., starting with AIza...).');
  }
});

els.apiKeyDialog.addEventListener('close', () => {
  const result = els.apiKeyDialog.returnValue;
  els.apiKeyDialog.returnValue = '';

  if (result === 'save') {
    const candidate = els.geminiKeyInput.value.trim();
    if (isLikelyValidApiKey(candidate)) {
      setSessionApiKey(candidate);
      hideFeedback();
      void refreshApiStatus().then((ready) => {
        if (ready) {
          announce('Gemini API key applied. Tap to Speak is ready.');
        }
      });
    }
  } else if (result === 'clear') {
    setSessionApiKey('');
    void refreshApiStatus().then(() => {
      announce('Switched to keyless demo mode.');
    });
  }
});

// Fallback light-dismiss for browsers without <dialog closedby="any"> (e.g. Safari)
function enableDialogLightDismissFallback(dialog) {
  if ('closedBy' in HTMLDialogElement.prototype) return;
  const isOutsideDialog = (event) => {
    const rect = dialog.getBoundingClientRect();
    return (
      event.clientX < rect.left ||
      event.clientX > rect.right ||
      event.clientY < rect.top ||
      event.clientY > rect.bottom
    );
  };
  let pressedOutside = false;
  dialog.addEventListener('pointerdown', (event) => {
    pressedOutside = isOutsideDialog(event);
  });
  dialog.addEventListener('pointerup', (event) => {
    if (pressedOutside && isOutsideDialog(event)) {
      dialog.close('cancel');
    }
    pressedOutside = false;
  });
}

enableDialogLightDismissFallback(els.apiKeyDialog);
enableDialogLightDismissFallback(els.upiQrDialog);
enableDialogLightDismissFallback(els.deleteCustomerDialog);

els.deleteCustomerDialog.addEventListener('close', () => {
  const result = els.deleteCustomerDialog.returnValue;
  els.deleteCustomerDialog.returnValue = '';
  const target = state.pendingDeleteCustomer;
  const trigger = state.deleteDialogTrigger;
  state.pendingDeleteCustomer = null;
  state.deleteDialogTrigger = null;

  if (result === 'confirm' && target) {
    void removeCustomer(target.id, target.name);
  } else if (trigger && trigger.isConnected) {
    trigger.focus();
  }
});

els.closeUpiDialogX.addEventListener('click', () => {
  els.upiQrDialog.close('cancel');
});

els.upiQrDialog.addEventListener('close', () => {
  els.upiQrDialog.returnValue = '';
});

els.copyUpiLinkBtn.addEventListener('click', () => {
  void copyActiveUpiLink();
});

els.resultUpiQrBtn.addEventListener('click', () => {
  const payload = state.lastResultPayload;
  if (!payload?.upi_url) return;
  openUpiQrDialog({
    upiUrl: payload.upi_url,
    customerName: payload.customer_name || payload.customer?.name || '',
    amount: payload.customer?.balance ?? payload.total_amount,
    shopName: payload.shop_name || state.shopName,
    shopUpiId: payload.shop_upi_id || state.shopUpiId,
    transactionId: payload.transaction?.id ?? null,
    customerId: payload.customer?.id ?? null,
  });
});

els.resultEditAmountBtn.addEventListener('click', () => {
  if (state.lastTransactionId === null) return;
  const currentAmt = state.lastResultPayload?.transaction?.total_amount ?? state.lastResultPayload?.total_amount ?? '';
  els.resultEditAmountInput.value = currentAmt ? String(currentAmt) : '';
  els.resultEditForm.hidden = false;
  els.resultEditAmountInput.focus();
  els.resultEditAmountInput.select();
});

els.resultEditCancelBtn.addEventListener('click', () => {
  els.resultEditForm.hidden = true;
  els.resultEditAmountBtn.focus();
});

els.resultEditAmountInput.addEventListener('keydown', (event) => {
  if (event.key === 'Enter') {
    event.preventDefault();
    if (event.isComposing || event.keyCode === 229) return;
    els.resultEditForm.requestSubmit();
  }
});

els.resultEditForm.addEventListener('submit', (event) => {
  event.preventDefault();
  if (state.lastTransactionId === null) return;
  const value = Number(els.resultEditAmountInput.value);
  if (!Number.isFinite(value) || value <= 0) {
    showFeedback('Please enter an amount greater than ₹0.');
    els.resultEditAmountInput.focus();
    return;
  }
  void saveEditedAmount(state.lastTransactionId, value);
});

// Event listeners
els.dismissFeedbackBtn.addEventListener('click', hideFeedback);
els.muteTtsBtn.addEventListener('click', toggleTtsMute);
if (els.settingsKeyBtn) {
  els.settingsKeyBtn.addEventListener('click', openApiKeyDialog);
}
if (els.settingsTtsBtn) {
  els.settingsTtsBtn.addEventListener('click', toggleTtsMute);
}
if (els.pinAuthForm) {
  els.pinAuthForm.addEventListener('submit', async (event) => {
    event.preventDefault();
    const pin = (els.shopPinInput?.value || '').trim();
    if (!pin) {
      if (els.pinErrorText) {
        els.pinErrorText.textContent = 'Please enter your Shop PIN.';
        els.pinErrorText.hidden = false;
      }
      els.shopPinInput?.focus();
      return;
    }
    try {
      if (els.pinErrorText) {
        els.pinErrorText.hidden = true;
        els.pinErrorText.textContent = '';
      }
      await fetchJson('/api/auth', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ pin }),
      }, 8_000);
      if (els.shopPinInput) els.shopPinInput.value = '';
      state.pinAuthenticated = true;
      applyHashRoute(false);
      announce('Khata unlocked.');
      await Promise.all([loadLedger(state.searchQuery), loadRecovery(), loadWeeklySummary(), loadDashboard()]);
    } catch (err) {
      if (els.pinErrorText) {
        els.pinErrorText.textContent = err.message || 'Incorrect Shop PIN.';
        els.pinErrorText.hidden = false;
      }
      els.shopPinInput?.focus();
      els.shopPinInput?.select();
    }
  });
}
if (els.lockKhataBtn) {
  els.lockKhataBtn.addEventListener('click', async () => {
    try {
      await fetchJson('/api/auth/logout', { method: 'POST' }, 6_000);
    } catch {
      // Fall through to locking UI state locally
    }
    state.pinAuthenticated = false;
    applyHashRoute(false);
    announce('Khata locked.');
    els.shopPinInput?.focus();
  });
}
if (els.mobileCenterMicBtn) {
  els.mobileCenterMicBtn.addEventListener('click', () => {
    if (state.isProcessing) return;
    unlockSpeechSynthesis();
    if (state.currentRoute !== 'home') {
      window.location.hash = '#home';
    }
    if (state.isRecording) {
      stopRecording();
    } else {
      void startRecording();
    }
  });
}
window.addEventListener('hashchange', () => applyHashRoute(true));
window.addEventListener('offline', () => {
  void updateOfflineBadgeUI();
  announce('You are offline. Showing cached khata data.');
});
window.addEventListener('online', () => {
  void updateOfflineBadgeUI();
  void flushOfflineVoiceQueue();
});

els.replayReplyBtn.addEventListener('click', () => {
  if (!state.lastReplyText) return;
  const wasMuted = state.ttsMuted;
  state.ttsMuted = false;
  speakText(state.lastReplyText, state.lastTtsLocale);
  state.ttsMuted = wasMuted;
});

els.resultUndoBtn.addEventListener('click', () => {
  if (state.lastTransactionId !== null) {
    void undoTransaction(state.lastTransactionId);
  }
});

// Support both Tap-to-Speak and Hold-to-Speak seamlessly on pointer devices
els.micButton.addEventListener('pointerdown', (event) => {
  if (event.button !== 0 && event.pointerType === 'mouse') return;
  if (state.isRecording || state.isProcessing) return;
  unlockSpeechSynthesis();
  state.justStoppedByHold = false;
  state.pointerDownAt = Date.now();
  state.pointerHoldActive = true;
  void startRecording();
});

window.addEventListener('pointerup', () => {
  if (!state.pointerHoldActive) return;
  state.pointerHoldActive = false;
  const heldMs = Date.now() - state.pointerDownAt;
  // If held >= 550ms, treat as Hold-to-Speak and stop on release; quick tap stays recording until second tap.
  if (heldMs >= 550 && state.isRecording) {
    state.justStoppedByHold = true;
    stopRecording();
  }
});

window.addEventListener('pointercancel', () => {
  state.pointerHoldActive = false;
});

els.micButton.addEventListener('click', () => {
  if (state.isProcessing) return;
  if (state.justStoppedByHold) {
    state.justStoppedByHold = false;
    state.pointerDownAt = 0;
    return;
  }
  const justStartedFromPointer = state.pointerDownAt > 0 && Date.now() - state.pointerDownAt < 500;
  if (state.isRecording && !justStartedFromPointer) {
    stopRecording();
  } else if (!state.isRecording && !state.pointerDownAt) {
    // Keyboard activation (Enter / Space)
    unlockSpeechSynthesis();
    void startRecording();
  }
  state.pointerDownAt = 0;
});

for (const btn of els.exampleButtons) {
  btn.addEventListener('click', () => {
    const phrase = btn.dataset.phrase;
    if (phrase) {
      unlockSpeechSynthesis();
      void submitPhraseText(phrase);
    }
  });
}

let searchDebounceId = null;
els.ledgerSearchForm.addEventListener('submit', (event) => {
  event.preventDefault();
});

els.customerSearchInput.addEventListener('input', () => {
  state.searchQuery = els.customerSearchInput.value.trim();
  els.clearSearchBtn.hidden = state.searchQuery.length === 0;
  if (searchDebounceId !== null) {
    clearTimeout(searchDebounceId);
  }
  searchDebounceId = window.setTimeout(() => {
    void loadLedger(state.searchQuery);
  }, 180);
});

els.clearSearchBtn.addEventListener('click', () => {
  els.customerSearchInput.value = '';
  state.searchQuery = '';
  els.clearSearchBtn.hidden = true;
  void loadLedger('');
  els.customerSearchInput.focus();
});

els.toggleAllBtn.addEventListener('click', () => {
  const expand = els.toggleAllBtn.getAttribute('aria-expanded') !== 'true';
  for (const card of els.ledgerList.querySelectorAll(':scope > details')) {
    card.open = expand;
  }
  syncToggleAllButton();
});

els.ledgerList.addEventListener(
  'toggle',
  (event) => {
    if (event.target instanceof HTMLDetailsElement) {
      syncToggleAllButton();
    }
  },
  { capture: true },
);

if (els.photoImportForm) {
  els.photoImportForm.addEventListener('submit', async (event) => {
    event.preventDefault();
    const file = els.photoImportInput?.files?.[0];
    if (!file) {
      showFeedback('Please select or capture a khata photo first.');
      return;
    }
    hideFeedback();
    if (els.scanPhotoBtn) els.scanPhotoBtn.disabled = true;
    try {
      const fd = new FormData();
      fd.append('photo', file, file.name || 'khata.jpg');
      const res = await fetchJson('/api/import/photo', { method: 'POST', body: fd }, 35_000);
      if (res.status === 'key_not_set') {
        showFeedback('Gemini API key not set — add GEMINI_API_KEY to scan khata photos.');
        return;
      }
      if (!res.ok) {
        showFeedback(res.message || 'Could not scan photo.');
        return;
      }
      state.photoImportRows = Array.isArray(res.customers) ? res.customers : [];
      if (els.photoImportNote) {
        els.photoImportNote.textContent = res.notes || `${state.photoImportRows.length} rows found. Review & edit before saving.`;
      }
      renderPhotoImportPreview();
      announce(`Found ${state.photoImportRows.length} customer rows in photo preview.`);
    } catch (err) {
      showFeedback(err.message || 'Photo scan failed.');
    } finally {
      if (els.scanPhotoBtn) els.scanPhotoBtn.disabled = false;
    }
  });
}

if (els.cancelPhotoImportBtn) {
  els.cancelPhotoImportBtn.addEventListener('click', () => {
    state.photoImportRows = [];
    if (els.photoImportInput) els.photoImportInput.value = '';
    renderPhotoImportPreview();
  });
}

if (els.confirmPhotoImportBtn) {
  els.confirmPhotoImportBtn.addEventListener('click', async () => {
    const valid = (state.photoImportRows || []).filter((r) => (r.name || '').trim() && Number(r.balance) > 0);
    if (valid.length === 0) {
      showFeedback('No valid customer rows with positive balance to save.');
      return;
    }
    els.confirmPhotoImportBtn.disabled = true;
    try {
      const res = await fetchJson('/api/import/commit', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ customers: valid }),
      }, 15_000);
      state.photoImportRows = [];
      if (els.photoImportInput) els.photoImportInput.value = '';
      renderPhotoImportPreview();
      announce(`Imported ${res.imported_count} customers into khata.`);
      await Promise.all([loadLedger(state.searchQuery), loadRecovery(), loadWeeklySummary(), loadDashboard()]);
    } catch (err) {
      showFeedback(err.message || 'Could not commit imported rows.');
    } finally {
      els.confirmPhotoImportBtn.disabled = false;
    }
  });
}

function handleAskResponse(res) {
  if (res.status === 'key_not_set') {
    showFeedback('Gemini API key not set — add GEMINI_API_KEY in settings to ask your khata.');
    return;
  }
  if (!res.ok) {
    showFeedback(res.message || 'Could not answer your question.');
    return;
  }
  if (els.askLedgerReply) els.askLedgerReply.textContent = res.spoken_reply || res.message || '';
  if (els.askLedgerFnBadge) {
    els.askLedgerFnBadge.textContent = res.function_name ? `Grounded via ${res.function_name}` : 'Grounded ledger query';
  }
  if (els.askLedgerAnswer) els.askLedgerAnswer.hidden = false;
  speakText(res.spoken_reply || '', res.tts_locale || 'hi-IN');
  announce(res.spoken_reply || 'Ledger answer ready.');
}

if (els.askLedgerForm) {
  els.askLedgerForm.addEventListener('submit', async (event) => {
    event.preventDefault();
    const question = (els.askLedgerInput?.value || '').trim();
    if (!question) {
      els.askLedgerInput?.focus();
      return;
    }
    hideFeedback();
    if (els.askLedgerSubmitBtn) els.askLedgerSubmitBtn.disabled = true;
    try {
      const res = await fetchJson('/api/ask', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ question }),
      }, 30_000);
      handleAskResponse(res);
    } catch (err) {
      showFeedback(err.message || 'Could not query khata.');
    } finally {
      if (els.askLedgerSubmitBtn) els.askLedgerSubmitBtn.disabled = false;
    }
  });
}

let askRecorder = null;
let askStream = null;
let askChunks = [];

if (els.askLedgerMicBtn) {
  els.askLedgerMicBtn.addEventListener('click', async () => {
    if (askRecorder && askRecorder.state === 'recording') {
      askRecorder.stop();
      return;
    }
    if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === 'undefined') {
      showFeedback('Voice question recording unavailable in this browser. Type your question above.');
      return;
    }
    unlockSpeechSynthesis();
    try {
      askStream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const mimeType = pickSupportedMimeType();
      askChunks = [];
      askRecorder = mimeType ? new MediaRecorder(askStream, { mimeType }) : new MediaRecorder(askStream);
      askRecorder.addEventListener('dataavailable', (evt) => {
        if (evt.data && evt.data.size > 0) askChunks.push(evt.data);
      });
      askRecorder.addEventListener('stop', async () => {
        if (askStream) {
          for (const track of askStream.getTracks()) track.stop();
          askStream = null;
        }
        els.askLedgerMicBtn.setAttribute('aria-pressed', 'false');
        els.askLedgerMicBtn.textContent = 'Speak Question';
        const effectiveMime = askRecorder?.mimeType || mimeType || 'audio/webm';
        const blob = new Blob(askChunks, { type: effectiveMime });
        askRecorder = null;
        if (blob.size > 0) {
          try {
            const fd = new FormData();
            fd.append('audio', blob, 'ask.webm');
            const res = await fetchJson('/api/ask', { method: 'POST', body: fd }, 35_000);
            handleAskResponse(res);
          } catch (err) {
            showFeedback(err.message || 'Voice question failed.');
          }
        }
      });
      askRecorder.start();
      els.askLedgerMicBtn.setAttribute('aria-pressed', 'true');
      els.askLedgerMicBtn.textContent = 'Stop Question';
    } catch {
      showFeedback('Microphone permission denied for voice question.');
    }
  });
}

if (els.speakWeeklyBtn) {
  els.speakWeeklyBtn.addEventListener('click', () => {
    const w = state.lastWeeklySummary;
    if (!w) return;
    unlockSpeechSynthesis();
    const text = `Is hafte ka hisaab: ${formatInr(w.total_credit_week)} udhaar, ${formatInr(w.total_paid_week)} jama hua, aur kul baaki ${formatInr(w.total_receivable)} hai.`;
    speakText(text, 'hi-IN');
    announce(text);
  });
}

if (els.remindAllBtn) {
  els.remindAllBtn.addEventListener('click', () => {
    const items = state.recoveryItems || [];
    if (items.length === 0) return;
    if (state.recoveryCursor >= items.length) {
      state.recoveryCursor = 0;
      state.remindedIds.clear();
    }
    const current = items[state.recoveryCursor];
    if (!current?.whatsapp_reminder_url) return;
    window.open(current.whatsapp_reminder_url, '_blank', 'noopener,noreferrer');
    state.remindedIds.add(current.customer_id);
    state.recoveryCursor += 1;
    announce(`Opened WhatsApp reminder for ${current.name} (${state.recoveryCursor} of ${items.length}).`);
    if (state.lastRecoveryPayload) {
      renderRecoveryList(state.lastRecoveryPayload);
    } else {
      updateRemindAllButton();
    }
  });
}

if (els.toastUndoBtn) {
  els.toastUndoBtn.addEventListener('click', () => {
    const txId = state.toastUndoTxId;
    hideToast();
    if (txId) {
      void undoTransaction(txId);
    }
  });
}

if (els.toastDismissBtn) {
  els.toastDismissBtn.addEventListener('click', () => {
    hideToast();
  });
}

if (els.toastDismissBtn) {
  els.toastDismissBtn.addEventListener('click', () => {
    hideToast();
  });
}

for (const btn of els.themeChoiceBtns || []) {
  btn.addEventListener('click', () => {
    const choice = btn.dataset.themeChoice || 'system';
    applyThemePreference(choice, true);
    announce(`Theme set to ${choice}.`);
  });
}

if (els.largeTextToggleBtn) {
  els.largeTextToggleBtn.addEventListener('click', () => {
    const next = !document.documentElement.classList.contains('text-large');
    applyLargeTextPreference(next, true);
    announce(next ? 'Large text enabled.' : 'Standard text size enabled.');
  });
}

if (els.handsfreeToggleBtn) {
  els.handsfreeToggleBtn.addEventListener('click', () => {
    if (state.handsfreeActive) {
      stopHandsfreeLoop();
      announce('Hands-free listening stopped.');
    } else {
      void startHandsfreeLoop();
    }
  });
}

window.addEventListener('storage', (event) => {
  if (event.key === THEME_STORAGE_KEY) {
    applyThemePreference(readStoredTheme(), false);
  } else if (event.key === LARGE_TEXT_STORAGE_KEY) {
    applyLargeTextPreference(readStoredLargeText(), false);
  }
});

applyThemePreference(readStoredTheme(), false);
applyLargeTextPreference(readStoredLargeText(), false);

if (els.voiceChatForm) {
  els.voiceChatForm.addEventListener('submit', (event) => {
    event.preventDefault();
    const q = (els.voiceChatInput?.value || '').trim();
    if (!q || state.isProcessing || state.isRecording) return;
    unlockSpeechSynthesis();
    els.voiceChatInput.value = '';
    void submitPhraseText(q);
  });
}

if (els.clearChatBtn) {
  els.clearChatBtn.addEventListener('click', () => {
    state.chatHistory = [];
    renderChatThread();
    announce('Conversation cleared.');
  });
}

if (els.upiMarkPaidBtn) {
  els.upiMarkPaidBtn.addEventListener('click', async () => {
    const target = state.activeQrCustomer;
    if (!target?.id) return;
    els.upiMarkPaidBtn.disabled = true;
    try {
      const res = await fetchJson(`/api/customers/${target.id}/pay`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ amount: target.amount }),
      }, 10_000);
      els.upiQrDialog.close();
      updateTotalReceivable(res.total_receivable);
      announce(res.message || `Marked ${target.name} as paid.`);
      if (res.transaction?.id) {
        showToast(`${target.name}: ${formatInr(target.amount)} marked paid`, res.transaction.id);
      }
      await Promise.all([
        loadLedger(state.searchQuery, target.id),
        loadRecovery(),
        loadWeeklySummary(),
        loadDashboard(),
      ]);
    } catch (err) {
      showFeedback(err.message || 'Could not mark balance as paid.');
      els.upiMarkPaidBtn.disabled = false;
    }
  });
}

if ('speechSynthesis' in window) {
  window.speechSynthesis.getVoices();
}

void initApp();
