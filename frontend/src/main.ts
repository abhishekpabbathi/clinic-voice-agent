const root = document.getElementById('app');
if (!root) throw new Error('App root not found');

root.innerHTML = `
  <div class="container">
    <h1>Clinic Voice Agent</h1>
    <div class="controls">
      <button id="recordBtn">Start Recording</button>
      <button id="sendTextBtn">Send Text</button>
      <button id="outboundReminderBtn">Send Reminder</button>
      <button id="outboundFollowupBtn">Send Follow-up</button>
      <input id="textInput" placeholder="Type a message or ask to book/reschedule" />
    </div>
    <div class="status">Status: <span id="status">waiting</span></div>
    <div class="live-transcript" id="liveTranscript"></div>
    <div class="history" id="history"></div>
  </div>
`;

const recordBtn = document.getElementById('recordBtn') as HTMLButtonElement;
const sendTextBtn = document.getElementById('sendTextBtn') as HTMLButtonElement;
const outboundReminderBtn = document.getElementById('outboundReminderBtn') as HTMLButtonElement;
const outboundFollowupBtn = document.getElementById('outboundFollowupBtn') as HTMLButtonElement;
const textInput = document.getElementById('textInput') as HTMLInputElement;
const statusEl = document.getElementById('status') as HTMLElement;
const liveTranscriptEl = document.getElementById('liveTranscript') as HTMLElement;
const historyEl = document.getElementById('history') as HTMLElement;

let mediaRecorder: MediaRecorder | null = null;
let chunks: BlobPart[] = [];
let recognition: any = null;
let isRecording = false;

const API_BASE = 'http://localhost:8000';
const ws = new WebSocket(`${API_BASE}/ws/voice`);

ws.addEventListener('open', () => {
  statusEl.textContent = 'connected';
});

ws.addEventListener('message', async (event) => {
  const data = JSON.parse(event.data);
  if (data.type === 'response') {
    appendHistory('Agent', data.response_text);
    liveTranscriptEl.textContent = '';
    if (data.audio_base64) {
      const audio = new Audio('data:audio/mp3;base64,' + data.audio_base64);
      audio.play();
    }
    statusEl.textContent = 'response received';
  } else if (data.type === 'error') {
    appendHistory('Error', data.detail);
    liveTranscriptEl.textContent = '';
    statusEl.textContent = 'error';
  }
});

function appendHistory(role: string, text: string) {
  const item = document.createElement('div');
  item.className = 'message';
  const textSpan = document.createElement('span');
  textSpan.innerHTML = `<strong>${role}:</strong> ${text}`;
  const copyBtn = document.createElement('button');
  copyBtn.className = 'copy-btn';
  copyBtn.textContent = '📋 Copy';
  copyBtn.title = 'Copy to clipboard';
  copyBtn.addEventListener('click', async () => {
    try {
      await navigator.clipboard.writeText(text);
      copyBtn.textContent = '✅ Copied';
      setTimeout(() => copyBtn.textContent = '📋 Copy', 2000);
    } catch (err) {
      console.error('Failed to copy: ', err);
      copyBtn.textContent = '❌ Failed';
      setTimeout(() => copyBtn.textContent = '📋 Copy', 2000);
    }
  });
  item.appendChild(textSpan);
  item.appendChild(copyBtn);
  historyEl.prepend(item);
}

function startLiveTranscription() {
  if (!('webkitSpeechRecognition' in window) && !('SpeechRecognition' in window)) {
    liveTranscriptEl.textContent = 'Live transcription not supported in this browser.';
    return;
  }
  const SpeechRecognition = (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition;
  recognition = new SpeechRecognition();
  recognition.continuous = true;
  recognition.interimResults = true;
  recognition.lang = 'en-US';
  let accumulatedTranscript = '';

  recognition.onresult = (event: any) => {
    let interimTranscript = '';
    for (let i = event.resultIndex; i < event.results.length; i++) {
      const transcript = event.results[i][0].transcript;
      if (event.results[i].isFinal) {
        accumulatedTranscript += transcript + ' ';
      } else {
        interimTranscript += transcript;
      }
    }
    liveTranscriptEl.textContent = accumulatedTranscript + interimTranscript;
  };

  recognition.onerror = (event: any) => {
    console.error('Speech recognition error:', event.error);
    liveTranscriptEl.textContent = 'Transcription error.';
  };

  recognition.start();
}

function stopLiveTranscription() {
  if (recognition) {
    recognition.stop();
    recognition = null;
  }
}

recordBtn.addEventListener('click', async () => {
  if (isRecording) {
    mediaRecorder?.stop();
    stopLiveTranscription();
    recordBtn.textContent = 'Start Recording';
    isRecording = false;
    statusEl.textContent = 'processing audio';
    return;
  }
  const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
  mediaRecorder = new MediaRecorder(stream);
  chunks = [];
  isRecording = true;
  recordBtn.textContent = 'Stop Recording';
  statusEl.textContent = 'recording';
  startLiveTranscription();

  mediaRecorder.ondataavailable = (event) => {
    chunks.push(event.data);
  };

  mediaRecorder.onstop = async () => {
    const blob = new Blob(chunks, { type: 'audio/webm' });
    const arrayBuffer = await blob.arrayBuffer();
    const audioContext = new AudioContext();
    const decoded = await audioContext.decodeAudioData(arrayBuffer);
    const wavBuffer = audioBufferToWav(decoded);
    const base64 = arrayBufferToBase64(wavBuffer);
    ws.send(JSON.stringify({ type: 'audio', audio_base64: base64, patient_id: 'patient_001', patient_name: 'Asha' }));
    appendHistory('You', '[voice message sent]');
  };

  mediaRecorder.start();
});

sendTextBtn.addEventListener('click', () => {
  const text = textInput.value.trim();
  if (!text) return;
  ws.send(JSON.stringify({ type: 'text', text, patient_id: 'patient_001', patient_name: 'Asha' }));
  appendHistory('You', text);
  textInput.value = '';
  statusEl.textContent = 'text sent';
});

outboundReminderBtn.addEventListener('click', async () => {
  await sendOutboundCampaign('reminder');
});

outboundFollowupBtn.addEventListener('click', async () => {
  await sendOutboundCampaign('followup');
});

async function sendOutboundCampaign(campaignType: string) {
  try {
    statusEl.textContent = `sending ${campaignType}`;
    const response = await fetch(`${API_BASE}/api/outbound?patient_id=patient_001&campaign_type=${campaignType}`);
    if (!response.ok) {
      const err = await response.text();
      appendHistory('Error', `Outbound failed: ${err}`);
      statusEl.textContent = 'error';
      return;
    }
    const result = await response.json();
    appendHistory('Campaign', result.campaign.text);
    if (result.audio_base64) {
      const audio = new Audio('data:audio/mp3;base64,' + result.audio_base64);
      audio.play();
    }
    statusEl.textContent = `${campaignType} sent`;
  } catch (error) {
    appendHistory('Error', String(error));
    statusEl.textContent = 'error';
  }
}

function arrayBufferToBase64(buffer: ArrayBuffer) {
  let binary = '';
  const bytes = new Uint8Array(buffer);
  const len = bytes.byteLength;
  for (let i = 0; i < len; i++) {
    binary += String.fromCharCode(bytes[i]);
  }
  return window.btoa(binary);
}

function audioBufferToWav(buffer: AudioBuffer) {
  const numOfChan = buffer.numberOfChannels;
  const length = buffer.length * numOfChan * 2 + 44;
  const bufferArray = new ArrayBuffer(length);
  const view = new DataView(bufferArray);
  const channels = [];
  let sampleRate = buffer.sampleRate;
  let offset = 0;
  let pos = 0;

  function setUint16(data: number) {
    view.setUint16(pos, data, true);
    pos += 2;
  }

  function setUint32(data: number) {
    view.setUint32(pos, data, true);
    pos += 4;
  }

  setUint32(0x46464952);
  setUint32(length - 8);
  setUint32(0x45564157);
  setUint32(0x20746d66);
  setUint32(16);
  setUint16(1);
  setUint16(numOfChan);
  setUint32(sampleRate);
  setUint32(sampleRate * 2 * numOfChan);
  setUint16(numOfChan * 2);
  setUint16(16);
  setUint32(0x61746164);
  setUint32(length - pos - 4);

  for (let i = 0; i < numOfChan; i++) {
    channels.push(buffer.getChannelData(i));
  }

  while (pos < length) {
    for (let i = 0; i < numOfChan; i++) {
      const sample = Math.max(-1, Math.min(1, channels[i][offset]));
      view.setInt16(pos, sample < 0 ? sample * 0x8000 : sample * 0x7fff, true);
      pos += 2;
    }
    offset++;
  }
  return bufferArray;
}
