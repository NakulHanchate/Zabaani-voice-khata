/* Zabaani modular client logic: MediaRecorder, Gemini voice API, speechSynthesis TTS, and safe DOM rendering. */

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

const state = {
  apiKeyConfigured: false,
  serverHasEnvKey: false,
  isRecording: false,
  isProcessing: false,
  ttsMuted: false,
  lastReplyText: '',
  lastTtsLocale: 'hi-IN',
  lastTransactionId: null,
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
};

const els = {
  totalReceivableBadge: document.getElementById('total-receivable-badge'),
  apiStatusPill: document.getElementById('api-status-pill'),
  apiStatusIcon: document.getElementById('api-status-icon'),
  apiStatusText: document.getElementById('api-status-text'),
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
  micIconIdle: document.getElementById('mic-icon-idle'),
  micIconStop: document.getElementById('mic-icon-stop'),
  micButtonLabel: document.getElementById('mic-button-label'),
  recordingTelemetry: document.getElementById('recording-telemetry'),
  recordingTimer: document.getElementById('recording-timer'),
  waveformBars: Array.from(document.querySelectorAll('#waveform .wave-bar')),
  processingIndicator: document.getElementById('processing-indicator'),
  exampleButtons: Array.from(document.querySelectorAll('.example-phrase-btn')),
  resultSection: document.getElementById('result-section'),
  resultIntentBadge: document.getElementById('result-intent-badge'),
  resultLangBadge: document.getElementById('result-lang-badge'),
  resultHeading: document.getElementById('result-heading'),
  resultAmountLabel: document.getElementById('result-amount-label'),
  resultAmount: document.getElementById('result-amount'),
  resultTranscript: document.getElementById('result-transcript'),
  resultItemsContainer: document.getElementById('result-items-container'),
  resultItemsBody: document.getElementById('result-items-body'),
  resultReply: document.getElementById('result-reply'),
  speakingBadge: document.getElementById('speaking-badge'),
  replayReplyBtn: document.getElementById('replay-reply-btn'),
  resultWhatsappLink: document.getElementById('result-whatsapp-link'),
  resultUndoBtn: document.getElementById('result-undo-btn'),
  ledgerSection: document.getElementById('ledger-section'),
  ledgerCountSummary: document.getElementById('ledger-count-summary'),
  toggleAllBtn: document.getElementById('toggle-all-btn'),
  ledgerSearchForm: document.getElementById('ledger-search-form'),
  customerSearchInput: document.getElementById('customer-search'),
  clearSearchBtn: document.getElementById('clear-search-btn'),
  ledgerList: document.getElementById('ledger-list'),
  ledgerEmpty: document.getElementById('ledger-empty'),
  livePolite: document.getElementById('live-polite'),
  liveAssertive: document.getElementById('live-assertive'),
};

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

function formatDate(isoString) {
  try {
    return dateFormatter.format(new Date(isoString));
  } catch {
    return isoString;
  }
}

function announce(message, urgent = false) {
  const region = urgent ? els.liveAssertive : els.livePolite;
  region.textContent = '';
  requestAnimationFrame(() => {
    region.textContent = message;
  });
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

function updateApiStatusUI(configured) {
  state.apiKeyConfigured = Boolean(configured);
  if (state.apiKeyConfigured) {
    els.apiStatusPill.className =
      'min-h-[40px] px-3 py-1.5 rounded-xl border text-xs font-bold flex items-center gap-1.5 bg-emerald-50 border-emerald-300 text-emerald-900 hover:bg-emerald-100 transition-colors';
    els.apiStatusIcon.textContent = '✓';
    els.apiStatusText.textContent = 'Ready';
    els.apiStatusPill.setAttribute('aria-label', 'Gemini API status: Ready. Click to manage API key.');
    els.keyWarningBanner.hidden = true;
  } else {
    els.apiStatusPill.className =
      'min-h-[40px] px-3 py-1.5 rounded-xl border text-xs font-bold flex items-center gap-1.5 bg-red-50 border-red-300 text-red-900 hover:bg-red-100 transition-colors';
    els.apiStatusIcon.textContent = '⚠';
    els.apiStatusText.textContent = 'key not set';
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

function speakText(text, locale = 'hi-IN') {
  if (!text) return;
  state.lastReplyText = text;
  state.lastTtsLocale = locale;
  if (state.ttsMuted || !('speechSynthesis' in window)) {
    els.speakingBadge.hidden = true;
    return;
  }

  try {
    window.speechSynthesis.cancel();
    const utterance = new SpeechSynthesisUtterance(text);
    utterance.lang = locale;
    utterance.rate = 0.98;

    const voices = window.speechSynthesis.getVoices();
    const prefix = locale.split('-')[0].toLowerCase();
    const preferredVoice =
      voices.find((v) => v.lang.toLowerCase() === locale.toLowerCase()) ||
      voices.find((v) => v.lang.toLowerCase().startsWith(prefix)) ||
      voices.find((v) => v.lang.toLowerCase() === 'en-in');

    if (preferredVoice) {
      utterance.voice = preferredVoice;
    }

    utterance.addEventListener('start', () => {
      els.speakingBadge.hidden = false;
    });
    utterance.addEventListener('end', () => {
      els.speakingBadge.hidden = true;
    });
    utterance.addEventListener('error', () => {
      els.speakingBadge.hidden = true;
    });

    window.speechSynthesis.speak(utterance);
  } catch {
    els.speakingBadge.hidden = true;
  }
}

function toggleTtsMute() {
  state.ttsMuted = !state.ttsMuted;
  els.muteTtsBtn.setAttribute('aria-pressed', String(state.ttsMuted));
  els.muteTtsIcon.textContent = state.ttsMuted ? '🔇' : '🔊';
  els.muteTtsLabel.textContent = state.ttsMuted ? 'Voice Reply Muted' : 'Voice Reply On';
  if (state.ttsMuted && 'speechSynthesis' in window) {
    window.speechSynthesis.cancel();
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
}

function setProcessingUI(active) {
  state.isProcessing = active;
  els.processingIndicator.hidden = !active;
  els.micButton.disabled = active;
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

  if (!state.apiKeyConfigured) {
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
    throw new Error(data.detail || data.message || `Request failed (${response.status})`);
  }
  return data;
}

async function submitAudioBlob(blob, mimeType) {
  setProcessingUI(true);
  try {
    const ext = mimeType.includes('mp4') ? 'm4a' : mimeType.includes('ogg') ? 'ogg' : 'webm';
    const formData = new FormData();
    formData.append('audio', blob, `voice-note.${ext}`);
    formData.append('mime_type', mimeType);

    const payload = await fetchJson(
      '/api/voice',
      { method: 'POST', body: formData },
      35_000,
    );
    await handleVoiceResponse(payload);
  } catch (err) {
    showFeedback(err.message || 'Voice upload failed. Please try again.');
  } finally {
    setProcessingUI(false);
  }
}

async function submitPhraseText(phrase) {
  if (state.isProcessing || state.isRecording) return;
  hideFeedback();
  setProcessingUI(true);
  try {
    const payload = await fetchJson(
      '/api/voice/text',
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ text: phrase }),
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
  updateApiStatusUI(payload.api_key_configured);
  if (typeof payload.total_receivable === 'number') {
    updateTotalReceivable(payload.total_receivable);
  }

  if (payload.status === 'key_not_set') {
    showFeedback('Gemini API key not set — add GEMINI_API_KEY in .env to process voice.');
    els.keyWarningBanner.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    return;
  }

  if (!payload.ok) {
    if (payload.transcript) {
      renderResultCard(payload);
    }
    showFeedback(payload.message || 'Could not understand the command. Please try again.');
    if (payload.spoken_reply) {
      speakText(payload.spoken_reply, payload.tts_locale || 'hi-IN');
    }
    return;
  }

  renderResultCard(payload);
  speakText(payload.spoken_reply, payload.tts_locale || 'hi-IN');
  announce(payload.spoken_reply || 'Khata updated');
  await loadLedger(state.searchQuery, payload.customer?.id ?? null);
}

function renderResultCard(payload) {
  els.resultSection.hidden = false;

  const badgeMeta = {
    add_credit: {
      label: '+ Udhaar Added',
      classes: 'bg-orange-50 border-orange-300 text-[#9A3412]',
      amountLabel: 'Credit Added',
    },
    record_payment: {
      label: '✓ Payment Received',
      classes: 'bg-emerald-50 border-emerald-300 text-emerald-900',
      amountLabel: 'Payment Received',
    },
    check_balance: {
      label: '? Balance Checked',
      classes: 'bg-sky-50 border-sky-300 text-sky-900',
      amountLabel: 'Current Balance',
    },
    unknown: {
      label: '! Needs Clarification',
      classes: 'bg-amber-50 border-amber-300 text-amber-900',
      amountLabel: 'Amount',
    },
  }[payload.intent] || {
    label: 'Result',
    classes: 'bg-stone-100 border-stone-300 text-zinc-800',
    amountLabel: 'Amount',
  };

  els.resultIntentBadge.textContent = badgeMeta.label;
  els.resultIntentBadge.className = `inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-extrabold border ${badgeMeta.classes}`;
  els.resultLangBadge.textContent = payload.detected_language ? `Detected: ${payload.detected_language.toUpperCase()}` : '';
  els.resultHeading.textContent = payload.customer_name ? `${payload.customer_name}'s Khata` : 'Voice Entry';
  els.resultAmountLabel.textContent = badgeMeta.amountLabel;
  els.resultAmount.textContent = formatInr(payload.total_amount);
  els.resultTranscript.textContent = payload.transcript ? `“${payload.transcript}”` : '—';
  els.resultReply.textContent = payload.spoken_reply || payload.message || '';

  // Render itemized breakdown safely via DOM nodes (zero innerHTML sinks)
  if (Array.isArray(payload.items) && payload.items.length > 0) {
    const rows = payload.items.map((item) => {
      const tr = document.createElement('tr');
      const tdName = document.createElement('td');
      tdName.className = 'py-2 px-3 font-medium text-zinc-900';
      tdName.textContent = item.name;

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

  if (payload.transaction?.id) {
    state.lastTransactionId = payload.transaction.id;
    els.resultUndoBtn.hidden = false;
  } else {
    state.lastTransactionId = null;
    els.resultUndoBtn.hidden = true;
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
    ? 'px-2 py-0.5 rounded-md text-xs font-extrabold bg-orange-100 text-[#9A3412] border border-orange-300'
    : 'px-2 py-0.5 rounded-md text-xs font-extrabold bg-emerald-100 text-emerald-900 border border-emerald-300';
  typeBadge.textContent = isCredit ? '+ Udhaar' : '✓ Jama';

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
      label.textContent = item.quantity ? `${item.name} (${item.quantity})` : item.name;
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

  const nameSpan = document.createElement('span');
  nameSpan.textContent = customer.name;

  const countSpan = document.createElement('span');
  countSpan.className = 'text-xs font-semibold text-zinc-600';
  countSpan.textContent = `(${customer.transaction_count} ${customer.transaction_count === 1 ? 'entry' : 'entries'})`;

  leftWrap.append(nameSpan, countSpan);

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

  const waLink = document.createElement('a');
  waLink.href = customer.whatsapp_url;
  waLink.target = '_blank';
  waLink.rel = 'noopener noreferrer';
  waLink.className =
    'min-h-[40px] inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-xl bg-[#047857] hover:bg-[#065F46] text-white text-xs font-bold shadow-xs';
  waLink.textContent = `💬 WhatsApp Bill (${customer.name})`;

  actionBar.append(statsText, waLink);
  body.appendChild(actionBar);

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

async function loadLedger(search = '', openCustomerId = null) {
  const url = search ? `/api/ledger?q=${encodeURIComponent(search)}` : '/api/ledger';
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

async function undoTransaction(transactionId) {
  try {
    const res = await fetchJson(`/api/transactions/${transactionId}`, { method: 'DELETE' }, 8_000);
    updateTotalReceivable(res.total_receivable);
    if (state.lastTransactionId === transactionId) {
      state.lastTransactionId = null;
      els.resultUndoBtn.hidden = true;
      els.resultReply.textContent = 'Entry undone and removed from ledger.';
    }
    announce('Transaction removed and balance recalculated.');
    await loadLedger(state.searchQuery, res.customer?.id ?? null);
  } catch (err) {
    showFeedback(err.message || 'Could not undo entry.');
  }
}

async function refreshApiStatus() {
  try {
    const status = await fetchJson('/api/status', {}, 6_000);
    updateApiStatusUI(status.api_key_configured);
    return status.api_key_configured;
  } catch {
    updateApiStatusUI(false);
    return false;
  }
}

async function initApp() {
  await refreshApiStatus();
  await loadLedger('');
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
if (!('closedBy' in HTMLDialogElement.prototype)) {
  const isOutsideDialog = (event, dialog) => {
    const rect = dialog.getBoundingClientRect();
    return (
      event.clientX < rect.left ||
      event.clientX > rect.right ||
      event.clientY < rect.top ||
      event.clientY > rect.bottom
    );
  };
  let pressedOutside = false;
  els.apiKeyDialog.addEventListener('pointerdown', (event) => {
    pressedOutside = isOutsideDialog(event, els.apiKeyDialog);
  });
  els.apiKeyDialog.addEventListener('pointerup', (event) => {
    if (pressedOutside && isOutsideDialog(event, els.apiKeyDialog)) {
      els.apiKeyDialog.close('cancel');
    }
    pressedOutside = false;
  });
}

// Event listeners
els.dismissFeedbackBtn.addEventListener('click', hideFeedback);
els.muteTtsBtn.addEventListener('click', toggleTtsMute);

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

if ('speechSynthesis' in window) {
  window.speechSynthesis.getVoices();
}

void initApp();
