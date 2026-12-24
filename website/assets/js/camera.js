/**
 * FindTrack AI - camera capture console (getUserMedia).
 * Explicit start/stop, device selection, photo capture, short video recording
 * (MediaRecorder), heartbeats to the AI session registry, uploads via the API.
 * NO hidden or background recording: media is only produced by button presses.
 */
(function () {
  'use strict';

  const state = {
    stream: null,
    devices: [],
    recorder: null,
    chunks: [],
    recordStart: 0,
    recordTimer: null,
    heartbeatTimer: null,
    maxVideoSeconds: 120,
    config: {},
  };

  const $ = (id) => document.getElementById(id);

  async function listCameras() {
    const devices = await navigator.mediaDevices.enumerateDevices();
    state.devices = devices.filter((d) => d.kind === 'videoinput');
    const sel = $('deviceSelect');
    sel.innerHTML = '';
    state.devices.forEach((d, i) => {
      const opt = document.createElement('option');
      opt.value = d.deviceId || i;
      opt.textContent = d.label || ('Camera ' + (i + 1));
      sel.appendChild(opt);
    });
  }

  async function startCamera(deviceId) {
    stopCamera(true);
    const constraints = deviceId
      ? { video: { deviceId: { exact: deviceId } }, audio: false }
      : { video: true, audio: false };
    state.stream = await navigator.mediaDevices.getUserMedia(constraints);
    $('preview').srcObject = state.stream;
    $('btnPhoto').disabled = false;
    $('btnRecord').disabled = false;
    $('btnStopCam').disabled = false;
    $('btnStartCam').disabled = true;
    await listCameras();
    heartbeat('HEARTBEAT');
  }

  function stopCamera(silent) {
    if (state.recorder && state.recorder.state === 'recording') {
      state.recorder.stop();
    }
    if (state.stream) {
      state.stream.getTracks().forEach((t) => t.stop());
      state.stream = null;
    }
    $('preview').srcObject = null;
    $('btnPhoto').disabled = true;
    $('btnRecord').disabled = true;
    $('btnStopCam').disabled = true;
    $('btnStartCam').disabled = false;
    if (!silent) note('Camera stopped.');
  }

  function note(text, isError) {
    const el = $('captureNote');
    if (el) {
      el.textContent = text;
      el.className = 'form-text mt-2' + (isError ? ' text-danger' : '');
    }
  }

  async function heartbeat(action) {
    const fd = new FormData();
    fd.append('session_id', state.config.sessionId);
    fd.append('camera_id', $('cameraId').value);
    fd.append('action', action);
    try {
      await window.ftFetch(state.config.heartbeatUrl, fd);
    } catch (e) {
      /* heartbeat failures are non-fatal; admin sees stale status */
    }
  }

  async function capturePhoto() {
    const video = $('preview');
    if (!state.stream || !video.videoWidth) { note('Start the camera first.', true); return; }
    const canvas = $('canvas');
    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;
    canvas.getContext('2d').drawImage(video, 0, 0);
    const blob = await new Promise((resolve) => canvas.toBlob(resolve, 'image/jpeg', 0.92));
    await uploadBlob(blob, 'photo');
    heartbeat('CAPTURE_PHOTO');
  }

  function startRecording() {
    if (!state.stream) { note('Start the camera first.', true); return; }
    if (!window.MediaRecorder) { note('MediaRecorder is not supported in this browser; use photo capture.', true); return; }
    state.chunks = [];
    const mimeType = MediaRecorder.isTypeSupported('video/webm;codecs=vp8')
      ? 'video/webm;codecs=vp8' : 'video/webm';
    state.recorder = new MediaRecorder(state.stream, { mimeType });
    state.recorder.ondataavailable = (e) => { if (e.data.size) state.chunks.push(e.data); };
    state.recorder.onstop = async () => {
      $('recDot').classList.add('d-none');
      $('btnRecord').textContent = 'Start recording';
      const blob = new Blob(state.chunks, { type: 'video/webm' });
      state.chunks = [];
      if (blob.size > 0) await uploadBlob(blob, 'video');
    };
    state.recorder.start();
    state.recordStart = Date.now();
    $('recDot').classList.remove('d-none');
    $('btnRecord').textContent = 'Stop recording';
    note('Recording... the server limit is ' + state.maxVideoSeconds + 's.');
    state.recordTimer = setTimeout(() => {
      if (state.recorder && state.recorder.state === 'recording') {
        state.recorder.stop();
        note('Recording stopped automatically at the server limit.');
      }
    }, state.maxVideoSeconds * 1000);
  }

  function stopRecording() {
    clearTimeout(state.recordTimer);
    if (state.recorder && state.recorder.state === 'recording') {
      state.recorder.stop();
    }
  }

  async function uploadBlob(blob, kind) {
    const caseId = $('caseSelect').value;
    if (!caseId) { note('Select a case before uploading.', true); return; }
    const li = document.createElement('li');
    li.className = 'small';
    li.textContent = 'Uploading ' + kind + ' (' + Math.round(blob.size / 1024) + ' KB)...';
    $('uploadList').appendChild(li);
    const fd = new FormData();
    fd.append('file', blob, 'capture_' + Date.now() + (kind === 'video' ? '.webm' : '.jpg'));
    fd.append('kind', kind);
    fd.append('case_id', caseId);
    fd.append('session_id', state.config.sessionId);
    fd.append('location_label', $('sightLoc').value || '');
    fd.append('lat', $('sightLat').value || '');
    fd.append('lng', $('sightLng').value || '');
    fd.append('notes', $('sightNotes').value || '');
    try {
      const res = await window.ftFetch(state.config.uploadUrl, fd);
      if (res.ok) {
        li.textContent = 'Sighting #' + res.sighting_id + ' created' +
          (res.job_id ? ' - AI job ' + res.job_id.slice(0, 8) + ' queued' : '') +
          (res.warning ? ' - ' + res.warning : '');
        li.className = 'small text-success';
      } else {
        li.textContent = 'Upload failed: ' + (res.error || 'unknown');
        li.className = 'small text-danger';
      }
    } catch (e) {
      li.textContent = 'Upload failed: ' + e;
      li.className = 'small text-danger';
    }
  }

  window.ftCamera = {
    init(cfg) {
      state.config = cfg;
      state.maxVideoSeconds = parseInt($('maxVideoSeconds').value || '120', 10);
      $('btnStartCam').addEventListener('click', async () => {
        try {
          await startCamera($('deviceSelect').value || null);
        } catch (e) {
          note('Camera permission denied or unavailable: ' + e.message, true);
        }
      });
      $('btnStopCam').addEventListener('click', () => stopCamera(false));
      $('btnPhoto').addEventListener('click', capturePhoto);
      $('btnRecord').addEventListener('click', () => {
        if (state.recorder && state.recorder.state === 'recording') stopRecording();
        else startRecording();
      });
      $('btnGeo').addEventListener('click', () => {
        if (!navigator.geolocation) { note('Geolocation not supported.', true); return; }
        navigator.geolocation.getCurrentPosition(
          (pos) => {
            $('sightLat').value = pos.coords.latitude.toFixed(7);
            $('sightLng').value = pos.coords.longitude.toFixed(7);
            note('GPS position filled in.');
          },
          () => note('Geolocation denied.', true)
        );
      });
      $('deviceSelect').addEventListener('change', () => {
        if (state.stream) startCamera($('deviceSelect').value || null);
      });
      // session heartbeat every 20s keeps the AI registry "ONLINE"
      state.heartbeatTimer = setInterval(() => heartbeat('HEARTBEAT'), 20000);
      if (!window.isSecureContext) {
        note('WARNING: getUserMedia needs HTTPS or localhost. Open this page via the Cloudflare tunnel URL or http://localhost.', true);
      }
    },
  };
})();
