import { API_BASE, api, session } from './api.js';
import { i18n } from './i18n.js';

export function setupVoiceInput({ onTranscript, onPendingChange }) {
  const bn = i18n.lang === 'bn';
  const mic = document.getElementById('micBtn');
  const status = document.getElementById('voiceStatus');
  const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
  const canRecord = Boolean(window.MediaRecorder && navigator.mediaDevices?.getUserMedia);
  let recorder;
  let recordingTimer;
  let listening = false;
  let recordingAvailable;
  let preferRecording = !Recognition;
  let pageActive = true;

  function setListening(value) {
    listening = value;
    mic.setAttribute('aria-pressed', String(value));
    mic.setAttribute('aria-label', value
      ? (bn ? 'রেকর্ডিং থামান' : 'Stop recording')
      : i18n.t('triage.speak'));
  }

  function fillTranscript(text) {
    if (!text.trim()) status.textContent = i18n.t('triage.voiceNoSpeech');
    else if (onTranscript(text)) status.textContent = bn
      ? 'লেখাটি মিলিয়ে প্রয়োজনে ঠিক করুন, তারপর পরীক্ষা করুন।'
      : 'Review or edit the transcript, then check your symptoms.';
    else status.textContent = bn ? 'আগের লেখা ছোট করে আবার চেষ্টা করুন।'
      : 'Shorten the existing description and try again.';
  }

  function probeRecording() {
    return api.get('/ai/data-sources/status')
      .then((data) => Boolean(data.voice?.server_transcription_configured))
      .catch(() => false);
  }

  async function record() {
    mic.disabled = true;
    onPendingChange(true);
    const chunks = [];
    let stream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      recorder = new MediaRecorder(stream);
      recorder.addEventListener('dataavailable', (event) => {
        if (event.data.size) chunks.push(event.data);
      });
      recorder.addEventListener('stop', async () => {
        clearTimeout(recordingTimer);
        stream.getTracks().forEach((track) => track.stop());
        if (!pageActive) return;
        setListening(false);
        mic.disabled = true;
        status.textContent = bn ? 'কথা থেকে লেখা হচ্ছে…' : 'Transcribing…';
        try {
          const type = recorder.mimeType || chunks[0]?.type || 'audio/webm';
          const form = new FormData();
          const extension = type.includes('mp4') ? 'mp4' : type.includes('ogg') ? 'ogg' : 'webm';
          form.append('audio', new Blob(chunks, { type }), `microphone.${extension}`);
          form.append('language', i18n.lang === 'bn' ? 'bn' : 'en');
          const response = await fetch(`${API_BASE}/ai/voice/transcribe`, {
            method: 'POST', body: form, headers: { Authorization: `Bearer ${session.token}` },
            signal: AbortSignal.timeout(25_000),
          });
          const data = await response.json();
          if (!pageActive) return;
          if (!response.ok || typeof data.transcript !== 'string') throw new Error('transcription failed');
          fillTranscript(data.transcript);
        } catch {
          status.textContent = bn ? 'কথা থেকে লেখা যায়নি। আবার বলুন বা উপসর্গ লিখুন।'
            : 'Speech could not be transcribed. Try again or type your symptoms.';
        } finally {
          recorder = null;
          mic.disabled = false;
          onPendingChange(false);
        }
      }, { once: true });
      recorder.start();
      setListening(true);
      status.textContent = bn ? 'বলুন। শেষ হলে মাইকের বোতাম আবার চাপুন।'
        : 'Speak, then press the microphone again to finish.';
      recordingTimer = setTimeout(() => {
        if (recorder?.state === 'recording') recorder.stop();
      }, 29000);
    } catch (error) {
      stream?.getTracks().forEach((track) => track.stop());
      recorder = null;
      setListening(false);
      onPendingChange(false);
      status.textContent = i18n.t(error.name === 'NotAllowedError'
        ? 'triage.voiceMicDenied' : 'triage.voiceNoMic');
    } finally {
      mic.disabled = false;
    }
  }

  const recognition = Recognition ? new Recognition() : null;
  if (recognition) {
    recognition.continuous = false;
    recognition.interimResults = false;
    recognition.addEventListener('result', (event) => {
      fillTranscript(Array.from(event.results).map((result) => result[0].transcript).join(' '));
    });
    recognition.addEventListener('end', () => {
      setListening(false);
      onPendingChange(false);
    });
    recognition.addEventListener('error', async ({ error }) => {
      setListening(false);
      onPendingChange(false);
      const errors = {
        'not-allowed': 'triage.voiceMicDenied', 'service-not-allowed': 'triage.voiceMicDenied',
        'no-speech': 'triage.voiceNoSpeech', 'audio-capture': 'triage.voiceNoMic',
        network: 'triage.voiceNetwork',
      };
      status.textContent = i18n.t(errors[error] || 'status.error');
      if (canRecord && ['network', 'service-not-allowed', 'language-not-supported'].includes(error)) {
        recordingAvailable ??= probeRecording();
        if (await recordingAvailable) {
          preferRecording = true;
          status.textContent = bn ? 'আবার মাইক চাপলে সরাসরি রেকর্ড হবে।'
            : 'Press the microphone again to record directly.';
        }
      }
    });
  } else if (canRecord) {
    recordingAvailable = probeRecording();
    recordingAvailable.then((available) => {
      if (available) mic.hidden = false;
      else status.textContent = bn ? 'এই ব্রাউজারে ভয়েস লেখা চালু নেই। উপসর্গ লিখুন।'
        : 'Voice transcription is unavailable in this browser. Enter your symptoms in the text box.';
    });
  }

  if (recognition) {
    mic.hidden = false;
  }

  mic.addEventListener('click', async () => {
    if (listening) {
      if (recorder?.state === 'recording') recorder.stop();
      else recognition?.stop();
      return;
    }
    if (preferRecording) {
      if (canRecord && await recordingAvailable) await record();
      return;
    }
    try {
      recognition.lang = i18n.lang === 'bn' ? 'bn-BD' : 'en-US';
      recognition.start();
      setListening(true);
      onPendingChange(true);
      status.textContent = i18n.t('triage.listening');
    } catch {
      status.textContent = i18n.t('status.error');
    }
  });

  window.addEventListener('pagehide', () => {
    pageActive = false;
    onPendingChange(false);
    clearTimeout(recordingTimer);
    recognition?.abort();
    if (recorder) {
      recorder.stream.getTracks().forEach((track) => track.stop());
      recorder = null;
    }
  });
  window.addEventListener('pageshow', () => { pageActive = true; });
}
