/**
 * FindTrack AI - shared JS helpers.
 * csrfFetch: adds the CSRF header, parses JSON, throws readable errors.
 * ftPollJob: polls api/job_poll.php for a sighting's AI job and reloads
 *            candidates once the job finishes.
 */
(function () {
  'use strict';

  function csrfToken() {
    const meta = document.querySelector('meta[name="csrf-token"]');
    return meta ? meta.content : '';
  }

  window.ftFetch = async function (url, formData) {
    const options = {
      method: 'POST',
      headers: { 'X-CSRF-Token': csrfToken() },
      credentials: 'same-origin',
    };
    if (formData) options.body = formData;
    const res = await fetch(url, options);
    let data = null;
    try { data = await res.json(); } catch (e) { /* fall through */ }
    if (!res.ok) {
      throw (data && (data.error || data.detail)) || ('HTTP ' + res.status);
    }
    return data;
  };

  window.ftPollJob = function (sightingId, pollUrl, pollRemote) {
    const stateEl = document.getElementById('pollState');
    const statusEl = document.getElementById('jobStatus');
    const progressEl = document.getElementById('jobProgress');
    let ticks = 0;
    const timer = setInterval(async () => {
      ticks++;
      if (stateEl) stateEl.textContent = 'polling (' + ticks + ')';
      try {
        const res = await fetch(pollUrl + '?sighting_id=' + sightingId, {
          headers: { 'X-CSRF-Token': csrfToken() },
          credentials: 'same-origin',
        });
        const data = await res.json();
        if (!data.ok) { clearInterval(timer); return; }
        if (!data.job) { clearInterval(timer); return; }
        if (progressEl) progressEl.textContent = data.job.progress || '';
        if (statusEl) {
          const map = {
            QUEUED: ['badge bg-secondary', 'Queued'],
            PROCESSING: ['badge bg-info text-dark', 'Processing'],
            COMPLETED: ['badge bg-success', 'Completed'],
            FAILED: ['badge bg-danger', 'Failed'],
          };
          const [cls, label] = map[data.job.status] || ['badge bg-secondary', data.job.status];
          statusEl.className = cls;
          statusEl.textContent = label;
        }
        if (data.job.status === 'COMPLETED' || data.job.status === 'FAILED') {
          clearInterval(timer);
          // reload once so the server renders ingested candidates / errors
          setTimeout(() => window.location.reload(), 800);
        }
      } catch (e) {
        if (stateEl) stateEl.textContent = 'poll error: ' + e;
      }
    }, 4000);
  };
})();

/* Icons for buttons, card headers and headings, chosen by their text. */
(function () {
  const rules = [
    [/log ?in|sign in/i, 'box-arrow-in-right'], [/approve|verify|verified|confirm/i, 'check-circle'],
    [/reject|delete|remove/i, 'x-circle'], [/report|sighting/i, 'geo-alt'], [/upload/i, 'cloud-upload'],
    [/capture|camera|photo|record|video/i, 'camera'], [/search|find|filter/i, 'search'],
    [/telegram|send/i, 'send'], [/export|download|csv/i, 'download'], [/missing|person|user|famil/i, 'person'],
    [/case/i, 'folder2-open'], [/match|candidate|\bAI\b/, 'cpu'], [/map|location/i, 'map'],
    [/timeline|history|recent/i, 'clock-history'], [/health|status/i, 'activity'], [/link/i, 'link-45deg'],
    [/add|create|new|register/i, 'plus-circle'], [/save|update|submit/i, 'save'], [/view|open|detail/i, 'eye'],
    [/found|reunited/i, 'heart'], [/setting/i, 'gear'], [/notification|alert/i, 'bell']
  ];
  document.querySelectorAll('main .btn, main .card-header, main h1, main h2, main h3, main h4').forEach(function (el) {
    if (el.querySelector('.bi') || el.classList.contains('btn-close')) return;
    const text = el.textContent.trim();
    if (!text || /^[\d\s.,%#-]+$/.test(text)) return;
    const hit = rules.find(function (r) { return r[0].test(text); });
    if (!hit) return;
    const icon = document.createElement('i');
    icon.className = 'bi bi-' + hit[1] + ' me-2';
    icon.setAttribute('aria-hidden', 'true');
    el.insertBefore(icon, el.firstChild);
  });
})();
