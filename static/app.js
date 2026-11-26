const byId = (id) => document.getElementById(id);
const form = byId('editor');
const profile = byId('profile');
const outputFolder = byId('output-folder');
const chooseFolder = byId('choose-folder');
let folderError;
const frequency = byId('frequency');
const manual = byId('manual');
const submit = byId('submit');
const drop = byId('drop');
const progress = byId('progress');
const preview = byId('preview');
let previewUrl;
const result = byId('result');
const note = byId('note');
const download = byId('download');
let file;
let busy = false;
let currentJob;
let uploadRequest;
let stopping = false;
const stop = byId('stop');
let language = 'en';
let phaseText = '';
let phaseValue = null;
let rendered;
let resultError;
let noteText;
try {
  const savedLanguage = localStorage.getItem('antiflicker-language');
  language = savedLanguage === 'fr' || savedLanguage === 'en'
    ? savedLanguage : (navigator.language.startsWith('fr') ? 'fr' : 'en');
} catch {
  language = navigator.language.startsWith('fr') ? 'fr' : 'en';
}

const english = {
  'Langue': 'Language',
  'Corriger le scintillement vidéo': 'Reduce video flicker',
  'Dépose un rush ici': 'Drop a video here',
  'MP4, MOV, M4V, MKV · ou clique pour choisir': 'MP4, MOV, M4V, MKV · or click to browse',
  'Format de sortie': 'Export format',
  'Dossier de sortie': 'Output folder',
  'Choisir…': 'Browse…',
  'Le sélecteur de dossier est disponible sur macOS.': 'The folder picker is available on macOS.',
  'Le sélecteur de dossier est déjà ouvert.': 'The folder picker is already open.',
  'Impossible d’ouvrir le sélecteur de dossier.': 'Could not open the folder picker.',
  'Identique à la source': 'Match source',
  'MP4 · Haute qualité avec perte': 'MP4 · High quality (lossy)',
  'Même conteneur et codec H.264 ou HEVC, mêmes dimensions et cadence. Vidéo réencodée.':
    'Keeps the container, H.264 or HEVC codec, resolution and frame rate. Video is re-encoded.',
  'Indique le chemin absolu d’un dossier existant.': 'Enter the absolute path of an existing folder.',
  'Le mode identique accepte les sources H.264 et HEVC.': 'Match source supports H.264 and HEVC inputs.',
  'Fréquence': 'Frequency',
  'Auto · toutes les 5 s': 'Auto · every 5 s',
  'Auto · toutes les 2 s': 'Auto · every 2 s',
  'Auto · référence stable, blocs de 5 s': 'Auto · stable frequency, 5 s blocks',
  'Fixe · 5 Hz, blocs de 5 s': 'Fixed · 5 Hz, 5 s blocks',
  'Correction par blocs de 2 s': 'Calculating correction in 2-second blocks',
  'Saisie manuelle': 'Set manually',
  'Fréquence en Hz': 'Frequency in Hz',
  'Bilan avec Ollama': 'Ollama summary',
  'Modèle local': 'Local model',
  'Facultatif. Le modèle reçoit les chiffres du rendu pour les résumer.':
    'Optional. The model summarizes the render statistics.',
  'Corriger la vidéo': 'Correct video',
  'Traitement local': 'Local processing',
  'MP4 · Taille proche de la source': 'MP4 · Near source file size',
  'MP4 · H.264 haute qualité': 'MP4 · High-quality H.264',
  'MOV · H.264 haute qualité': 'MOV · High-quality H.264',
  'MP4 · H.264 sans perte': 'MP4 · Lossless H.264',
  'Vise le débit vidéo d’origine. La taille finale peut varier.':
    'Targets the original video bitrate. Final file size may vary.',
  'H.264 10 bits avec perte, CRF 17.':
    'Lossy 10-bit H.264 at CRF 17.',
  'H.264 10 bits en conteneur QuickTime.': '10-bit H.264 in a QuickTime container.',
  'Format de montage. Fichier généralement plus volumineux.':
    'Editing format. Typically produces a larger file.',
  'Préserve les pixels corrigés. Fichier très volumineux et lecture selon le logiciel.':
    'Preserves the corrected pixels. Produces large files and has limited playback compatibility.',
  'Copie locale du fichier': 'Copying the file locally',
  'En attente': 'Waiting',
  'Arrêter': 'Stop',
  'Arrêt en cours': 'Stopping',
  'Arrêté': 'Stopped',
  'Lecture du rush': 'Reading the video',
  'Analyse des images': 'Analyzing frames',
  'Correction par blocs de 5 s': 'Calculating correction in 5-second blocks',
  'Encodage': 'Encoding',
  'Prêt': 'Ready',
  'Échec': 'Failed',
  'Rendu interrompu': 'Render interrupted',
  'Interface indisponible': 'Interface unavailable',
  'Aucun scintillement périodique détecté': 'No periodic flicker detected',
  'images': 'frames',
  'blocs': 'blocks',
  'Ollama indisponible. Le rendu est prêt.': 'Ollama is unavailable. The render is ready.',
  'Le serveur local ne répond plus.': 'The local server is no longer responding.',
  'Le transfert a échoué.': 'The transfer failed.',
  'Accès local uniquement.': 'Local access only.',
  'Rendu introuvable.': 'Render not found.',
  'Le fichier est indisponible.': 'The file is unavailable.',
  'Vidéo brute attendue.': 'Expected a video upload.',
  'Sélectionne un MP4, MOV, M4V ou MKV et un format de sortie.':
    'Select an MP4, MOV, M4V, or MKV file and an export format.',
  'Fréquence invalide.': 'Invalid frequency.',
  'Nom de modèle Ollama invalide.': 'Invalid Ollama model name.',
  'Place insuffisante pour copier le rush dans le dossier de rendu.':
    'There is not enough space to copy the video into the render directory.',
  'Le transfert du fichier a été interrompu.': 'The file transfer was interrupted.',
  'Le fichier ne contient aucune vidéo.': 'The file contains no video.',
  'Il faut une cadence connue et deux dimensions paires.':
    'The video needs a known frame rate and even dimensions.',
  'Désentrelace le rush avant le traitement.': 'Deinterlace the video before processing it.',
  'Exporte le rush avec la rotation appliquée avant le traitement.':
    'Apply the rotation to the video before processing it.',
  'Ce moteur est prévu pour la vidéo SDR en plage limitée.':
    'The engine requires limited-range SDR video.',
  'Ce moteur accepte les sources YUV 4:2:0 en 8 ou 10 bits.':
    'The engine accepts 8-bit or 10-bit YUV 4:2:0 sources.',
  'La vidéo doit durer au moins une seconde.': 'The video must be at least one second long.',
  'La cadence des images ne peut pas être vérifiée.': 'The frame rate could not be verified.',
  'La vidéo doit être à cadence constante.': 'The video must have a constant frame rate.',
  'Compilateur C introuvable. Sur macOS, installe les outils Xcode.':
    'No C compiler found. On macOS, install the Xcode command-line tools.',
  'Débit vidéo source indisponible. Utilise le mode haute qualité.':
    'The source video bitrate is unavailable. Use the high-quality mode.',
  'La fréquence doit être positive et inférieure à la moitié de la cadence.':
    'The frequency must be positive and below half the frame rate.',
  'Le calcul des images a été interrompu.': 'Frame processing was interrupted.',
  'Les caractéristiques du rendu diffèrent du rush.': 'The render does not match the source video properties.'
};

function translate(text) {
  return language === 'en' ? (english[text] ?? text) : text;
}

function renderResult() {
  if (resultError) {
    result.textContent = translate(resultError);
  } else if (rendered) {
    const r = rendered;
    const hz = (value) => value.toLocaleString(language, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
    const detected = r.frequency_range
      ? [...new Set(r.frequency_range.map(hz))].join('–') + ' Hz'
      : r.frequency === null
        ? translate('Aucun scintillement périodique détecté')
        : hz(r.frequency) + ' Hz';
    result.textContent = [r.width + ' × ' + r.height, r.frames.toLocaleString(language) + ' ' + translate('images'),
      r.blocks + ' ' + translate('blocs'), detected, formatBytes(r.output_bytes)].join(' · ');
  }
  if (noteText) note.textContent = translate(noteText);
}

function applyLanguage() {
  document.documentElement.lang = language;
  byId('language').value = language;
  for (const element of document.querySelectorAll('[data-i18n]')) {
    if (file && (element.id === 'filename' || element.id === 'filehint')) continue;
    element.textContent = translate(element.dataset.i18n);
  }
  if (file) byId('filehint').textContent = formatBytes(file.size);
  for (const option of profile.options) option.textContent = translate(option.dataset.label);
  if (profile.value) byId('profile-note').textContent = translate(notes[profile.value]);
  if (phaseText) status(phaseText, phaseValue);
  renderResult();
  if (folderError) byId('folder-error').textContent = translate(folderError);
}

const notes = {
  source: 'Même conteneur et codec H.264 ou HEVC, mêmes dimensions et cadence. Vidéo réencodée.',
  size: 'Vise le débit vidéo d’origine. La taille finale peut varier.',
  mp4: 'H.264 10 bits avec perte, CRF 17.',
  mov: 'H.264 10 bits en conteneur QuickTime.',
  prores: 'Format de montage. Fichier généralement plus volumineux.',
  lossless: 'Préserve les pixels corrigés. Fichier très volumineux et lecture selon le logiciel.'
};

function formatBytes(size) {
  const large = size >= 1e9;
  const digits = large ? 2 : 1;
  const unit = language === 'fr' ? (large ? 'Go' : 'Mo') : (large ? 'GB' : 'MB');
  return (size / (large ? 1e9 : 1e6)).toLocaleString(language, {
    minimumFractionDigits: digits, maximumFractionDigits: digits
  }) + ' ' + unit;
}

function choose(next) {
  if (busy || !next) return;
  file = next;
  drop.classList.add('has-file');
  preview.hidden = true;
  if (previewUrl) URL.revokeObjectURL(previewUrl);
  previewUrl = URL.createObjectURL(file);
  preview.src = previewUrl;
  byId('filename').textContent = file.name;
  byId('filehint').textContent = formatBytes(file.size);
  submit.disabled = !profile.value;
}

function status(phase, value) {
  byId('status').hidden = false;
  phaseText = phase;
  phaseValue = value;
  byId('phase').textContent = translate(phase);
  byId('percent').textContent = value === null ? '' : value + ' %';
  byId('meter').hidden = value === null;
  byId('meter-fill').style.transform = 'scaleX(' + (value ?? 0) / 100 + ')';
  progress.value = value || 0;
}

async function getJson(url) {
  const response = await fetch(url);
  const payload = await response.json();
  if (!response.ok) throw new Error(payload.error);
  return payload;
}

function upload(id, ollama) {
  return new Promise((resolve, reject) => {
    const request = new XMLHttpRequest();
    uploadRequest = request;
    request.open('POST', '/api/jobs');
    request.setRequestHeader('X-Job-Id', id);
    request.responseType = 'json';
    request.setRequestHeader('Content-Type', 'application/octet-stream');
    request.setRequestHeader('X-File-Name', encodeURIComponent(file.name));
    request.setRequestHeader('X-Output-Profile', profile.value);
    request.setRequestHeader('X-Output-Folder', encodeURIComponent(outputFolder.value.trim()));
    request.setRequestHeader('X-Frequency', frequency.value === 'manual' ? manual.value : frequency.value);
    request.setRequestHeader('X-Language', language);
    if (ollama) request.setRequestHeader('X-Ollama-Model', ollama);
    request.upload.onprogress = (event) => {
      if (event.lengthComputable) {
        status('Copie locale du fichier', Math.round(100 * event.loaded / event.total));
      }
    };
    request.onabort = () => reject(new Error('Arrêté'));
    request.onerror = () => reject(new Error('Le serveur local ne répond plus.'));
    request.onload = () => {
      if (request.status === 202 && request.response?.id) resolve(request.response.id);
      else reject(new Error(request.response?.error || 'Le transfert a échoué.'));
    };
    request.send(file);
  });
}

async function waitForJob(id) {
  for (;;) {
    const job = await getJson('/api/jobs/' + id);
    status(job.phase, job.progress);
    if (job.state === 'error') throw new Error(job.error);
    if (job.state === 'done' || job.state === 'stopped') return job;
    await new Promise((resolve) => setTimeout(resolve, 1200));
  }
}

async function showOllama(id, initial) {
  for (let i = 0; busy === false && i < 18; i++) {
    if (download.dataset.job !== id) return;
    const message = i === 0 ? initial : (await getJson('/api/jobs/' + id)).note;
    if (message) {
      noteText = message;
      renderResult();
      note.hidden = false;
      return;
    }
    await new Promise((resolve) => setTimeout(resolve, 2000));
  }
}

preview.addEventListener('loadedmetadata', () => { preview.hidden = false; });
preview.addEventListener('error', () => { preview.hidden = true; });
byId('file').addEventListener('change', (event) => choose(event.target.files[0]));
for (const event of ['dragover', 'dragleave', 'drop']) {
  drop.addEventListener(event, (e) => {
    e.preventDefault();
    drop.classList.toggle('dragging', event === 'dragover' && !busy);
    if (event === 'drop') choose(e.dataTransfer.files[0]);
  });
}
frequency.addEventListener('change', () => {
  byId('manual-label').hidden = frequency.value !== 'manual';
  manual.required = frequency.value === 'manual';
});
profile.addEventListener('change', () => {
  byId('profile-note').textContent = translate(notes[profile.value]);
});
byId('language').addEventListener('change', (event) => {
  language = event.target.value;
  try { localStorage.setItem('antiflicker-language', language); } catch {}
  applyLanguage();
});
async function track(id, sendFile) {
  busy = true;
  stopping = false;
  currentJob = id;
  submit.disabled = true;
  stop.hidden = false;
  stop.disabled = false;
  result.hidden = note.hidden = download.hidden = true;
  rendered = resultError = noteText = undefined;
  download.dataset.job = '';
  status(sendFile ? 'Copie locale du fichier' : 'En attente', 0);
  const ollama = sendFile ? byId('ollama').value.trim() : '';
  let job;
  try {
    if (sendFile) {
      await upload(id, ollama);
      uploadRequest = undefined;
    }
    job = await waitForJob(id);
    if (job.state === 'stopped') {
      status('Arrêté', null);
      return;
    }
    rendered = job.result;
    if (job.output_dir) byId('output').textContent = job.output_dir;
    renderResult();
    result.hidden = false;
    download.href = '/api/jobs/' + id + '/download';
    download.dataset.job = id;
    download.textContent = job.filename;
    download.hidden = false;
  } catch (error) {
    if (stopping && error.message === 'Arrêté') {
      status('Arrêté', null);
    } else {
      status('Rendu interrompu', null);
      resultError = error.message;
      renderResult();
      result.hidden = false;
    }
  } finally {
    currentJob = uploadRequest = undefined;
    busy = stopping = false;
    stop.hidden = true;
    submit.disabled = !file;
  }
  if (job && ollama) showOllama(id, job.note).catch(() => {});
}

stop.addEventListener('click', async () => {
  if (!currentJob || stopping) return;
  stopping = true;
  stop.disabled = true;
  status('Arrêt en cours', phaseValue);
  const id = currentJob;
  const request = uploadRequest;
  // Abort the browser copy immediately. The stop request also covers a copy
  // that reached the queue just before the browser received its response.
  if (request) request.abort();
  try {
    const response = await fetch('/api/jobs/' + id + '/stop', {method: 'POST'});
    if (!response.ok && !(request && response.status === 404)) {
      const payload = await response.json();
      throw new Error(payload.error);
    }
    if (request && response.ok && !busy) {
      const job = await response.json();
      if (job.state !== 'done') await track(id, false);
    }
  } catch (error) {
    if (currentJob === id) {
      stopping = false;
      stop.disabled = false;
    }
    resultError = error.message;
    renderResult();
    result.hidden = false;
  }
});

form.addEventListener('submit', (event) => {
  event.preventDefault();
  if (busy || !file) return;
  const id = crypto.randomUUID().replaceAll('-', '');
  track(id, true);
});
applyLanguage();
try { outputFolder.value = localStorage.getItem('antiflicker-output-folder') || ''; } catch {}
outputFolder.addEventListener('change', () => {
  try { localStorage.setItem('antiflicker-output-folder', outputFolder.value.trim()); } catch {}
});
chooseFolder.addEventListener('click', async () => {
  chooseFolder.disabled = true;
  folderError = undefined;
  const message = byId('folder-error');
  message.hidden = true;
  try {
    const response = await fetch('/api/output-folder', {
      method: 'POST', headers: {'X-Language': language}
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error);
    if (result.path) {
      outputFolder.value = result.path;
      outputFolder.dispatchEvent(new Event('change'));
    }
  } catch (error) {
    folderError = error.message;
    message.textContent = translate(folderError);
    message.hidden = false;
  } finally {
    chooseFolder.disabled = false;
  }
});
getJson('/api/settings').then((settings) => {
  chooseFolder.hidden = !settings.folder_picker;
  outputFolder.placeholder = settings.output;
  byId('output').textContent = settings.output;
}).catch(() => {});
getJson('/api/jobs/active').then(({job}) => {
  if (job && !busy) track(job.id, false);
}).catch(() => {});


// Give each page its own lease so closing one of several windows leaves the app running.
const newPresenceUrl = () => '/api/presence/' + crypto.randomUUID().replaceAll('-', '') + '/';
let presenceUrl = newPresenceUrl();
let pageOpen = true;

function heartbeat() {
  if (pageOpen) fetch(presenceUrl + 'alive', {method: 'POST'}).catch(() => {});
}

window.addEventListener('pageshow', () => {
  if (!pageOpen) presenceUrl = newPresenceUrl();
  pageOpen = true;
  heartbeat();
});
window.addEventListener('pagehide', () => {
  pageOpen = false;
  if (!navigator.sendBeacon(presenceUrl + 'closed')) {
    fetch(presenceUrl + 'closed', {method: 'POST', keepalive: true}).catch(() => {});
  }
});
document.addEventListener('visibilitychange', () => {
  if (document.visibilityState === 'visible') heartbeat();
});
heartbeat();
setInterval(heartbeat, 10000);
