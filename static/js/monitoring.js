/* FindTrack AI - live monitoring grid.
   Real MJPEG <img> streams + polled status JSON. No fake frames: what you see
   is the worker's annotated JPEG buffer; when offline a placeholder is shown. */
(function () {
  const grid = document.getElementById("camGrid");
  if (!grid) return;
  let camIds = window.FT_CAMS || [];
  let layout = "auto";
  const panels = new Map();

  const STATE_LABEL = { online: "LIVE", connecting: "CONNECTING", waiting_frames: "WAITING",
                        offline: "OFFLINE", error: "ERROR", paused: "PAUSED",
                        idle: "NOT STARTED", stopped: "STOPPED" };

  function fmtTime(ts) { return ts ? ts.slice(11, 19) + " UTC" : "—"; }

  function buildPanel(cam) {
    const el = document.createElement("div");
    el.className = "cam-card";
    el.id = "cam-" + cam.id;
    el.innerHTML = `
      <div class="cam-head">
        <div class="min-w-0">
          <div class="cam-name">${cam.name}</div>
          <div class="cam-loc"><i class="bi bi-geo-alt"></i> ${cam.location || "no location"} · ${cam.camera_type}</div>
        </div>
        <div class="ms-auto d-flex gap-1">
          <button class="btn btn-sm btn-outline-secondary" data-act="fullscreen" title="Full screen"><i class="bi bi-arrows-fullscreen"></i></button>
          <a class="btn btn-sm btn-outline-secondary" href="/cameras/" title="Camera details"><i class="bi bi-info-circle"></i></a>
        </div>
      </div>
      <div class="cam-video">
        <img alt="camera stream" src="/monitoring/stream/${cam.id}?t=${Date.now()}">
        <span class="live-dot off">CONNECTING</span>
        <span class="cand-flag"><i class="bi bi-exclamation-triangle"></i> POSSIBLE MATCH</span>
        <div class="cam-meta">
          <span class="cam-fps">FPS: —</span>
          <span class="cam-time">last frame: —</span>
        </div>
      </div>
      <div class="cam-controls">
        <button class="btn btn-outline-success" data-act="start"><i class="bi bi-play-fill"></i> Start</button>
        <button class="btn btn-outline-secondary" data-act="pause"><i class="bi bi-pause-fill"></i> Pause</button>
        <button class="btn btn-outline-secondary" data-act="resume"><i class="bi bi-skip-forward-fill"></i> Resume</button>
        <button class="btn btn-outline-danger" data-act="stop"><i class="bi bi-stop-fill"></i> Stop</button>
        <div class="form-check form-switch ms-auto m-0">
          <input class="form-check-input" type="checkbox" role="switch" data-act="ai" ${cam.ai_enabled_cfg ? "checked" : ""} id="ai-sw-${cam.id}">
          <label class="form-check-label small" for="ai-sw-${cam.id}">AI detection</label>
        </div>
      </div>
      <div class="cam-error text-danger small px-3 pb-2" style="min-height:0"></div>`;
    el.addEventListener("click", onControl);
    grid.appendChild(el);
    panels.set(cam.id, { el, img: el.querySelector("img"), dot: el.querySelector(".live-dot"),
                          fps: el.querySelector(".cam-fps"), time: el.querySelector(".cam-time"),
                          err: el.querySelector(".cam-error"), flag: el.querySelector(".cand-flag") });
  }

  function onControl(e) {
    const btn = e.target.closest("[data-act]");
    if (!btn) return;
    const cid = btn.closest(".cam-card").id.split("-")[1];
    const act = btn.dataset.act;
    if (act === "fullscreen") {
      const card = btn.closest(".cam-card");
      document.querySelectorAll(".cam-card.full").forEach(c => c.classList.remove("full"));
      if (card && !card.classList.contains("full")) card.classList.add("full");
      return;
    }
    if (act === "ai") {
      ftFetch(`/cameras/api/${cid}/ai`, { method: "POST", json: { enabled: btn.checked } });
      return;
    }
    ftFetch(`/cameras/api/${cid}/control`, { method: "POST", json: { action: act } })
      .then(r => r.json()).then(res => {
        if (act === "stop" || act === "start") reloadStream(cid);
      }).catch(() => {});
  }

  function reloadStream(cid) {
    const p = panels.get(Number(cid));
    if (!p) return;
    p.img.src = `/monitoring/stream/${cid}?t=${Date.now()}`;
  }

  function applyLayout(n) {
    layout = n;
    grid.className = "cam-grid " + (n === "auto" ? "g-auto" : "g-" + n);
  }

  document.querySelectorAll("[data-layout]").forEach(b =>
    b.addEventListener("click", () => {
      document.querySelectorAll("[data-layout]").forEach(x => x.classList.remove("active"));
      b.classList.add("active");
      applyLayout(b.dataset.layout);
    }));

  document.getElementById("btnStartAll").addEventListener("click", () =>
    camIds.forEach(id => ftFetch(`/cameras/api/${id}/control`, { method: "POST", json: { action: "start" } })
      .then(() => setTimeout(() => reloadStream(id), 800))));
  document.getElementById("btnStopAll").addEventListener("click", () =>
    camIds.forEach(id => ftFetch(`/cameras/api/${id}/control`, { method: "POST", json: { action: "stop" } })));

  document.addEventListener("keydown", e => {
    if (e.key === "Escape") document.querySelectorAll(".cam-card.full").forEach(c => c.classList.remove("full"));
  });

  function paint(status) {
    const byId = new Map(status.cameras.map(s => [s.camera_id, s]));
    // rebuild if camera set changed
    if (byId.size !== panels.size) {
      grid.innerHTML = ""; panels.clear();
      for (const id of camIds) buildPanel({ id, name: "Camera " + id, location: "", camera_type: "", ai_enabled_cfg: true });
    }
    for (const [id, s] of byId) {
      const p = panels.get(id);
      if (!p) continue;
      p.el.querySelector(".cam-name").textContent = s.name || ("Camera " + id);
      p.el.querySelector(".cam-loc").innerHTML =
        `<i class="bi bi-geo-alt"></i> ${s.location || "no location"} · ${s.camera_type || ""}`;
      const on = s.running && ["online", "connecting", "waiting_frames"].includes(s.status) && !s.paused;
      p.dot.className = "live-dot " + (on ? "on" : "off");
      p.dot.textContent = STATE_LABEL[s.status] || s.status.toUpperCase();
      p.fps.textContent = `FPS: ${s.fps || 0}`;
      p.time.textContent = `last frame: ${fmtTime(s.last_frame_at)}`;
      p.err.textContent = s.status === "error" ? (s.last_error || "connection error") : "";
      const cands = Object.values(s.candidates || {});
      if (cands.length) {
        p.flag.style.display = "block";
        p.flag.innerHTML = `<i class="bi bi-exclamation-triangle"></i> POSSIBLE MATCH ${cands[0].similarity.toFixed(2)}`;
      } else p.flag.style.display = "none";
    }
    const ai = status.ai || {};
    const pill = document.getElementById("aiPill");
    if (pill) pill.innerHTML = `AI: YOLO <strong>${ai.yolo_state || "?"}</strong> · DINOv2 <strong>${ai.dino_state || "?"}</strong> · refs ${ai.reference_embeddings ?? 0}`;
  }

  function poll() {
    fetch("/monitoring/api/status").then(r => r.json()).then(paint).catch(() => {});
  }

  if (!camIds.length) document.getElementById("emptyCams").hidden = false;
  camIds.forEach(id => buildPanel({ id, name: "Camera " + id, location: "", camera_type: "", ai_enabled_cfg: true }));
  poll();
  setInterval(poll, 2500);
})();
