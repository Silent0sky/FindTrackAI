/* FindTrack AI - shared app behaviour */
// CSRF-protected JSON helper used by all fetch calls
window.ftFetch = function (url, opts) {
  opts = opts || {};
  opts.headers = Object.assign(
    { "X-CSRF-Token": (document.querySelector('meta[name="csrf-token"]') || {}).content || "" },
    opts.headers || {});
  if (opts.json !== undefined) {
    opts.headers["Content-Type"] = "application/json";
    opts.body = JSON.stringify(opts.json);
    delete opts.json;
  }
  return fetch(url, opts);
};

document.addEventListener("DOMContentLoaded", () => {
  // mobile sidebar
  const sidebar = document.getElementById("sidebar");
  const btnSidebar = document.getElementById("btnSidebar");
  const sidebarBackdrop = document.getElementById("sidebarBackdrop");
  const setSidebarOpen = open => {
    if (!sidebar || !btnSidebar) return;
    sidebar.classList.toggle("open", open);
    if (sidebarBackdrop) sidebarBackdrop.classList.toggle("show", open);
    btnSidebar.setAttribute("aria-expanded", String(open));
  };
  if (btnSidebar && sidebar) {
    btnSidebar.addEventListener("click", () => setSidebarOpen(!sidebar.classList.contains("open")));
    sidebarBackdrop?.addEventListener("click", () => setSidebarOpen(false));
    sidebar.querySelectorAll(".sidebar-nav a").forEach(link =>
      link.addEventListener("click", () => setSidebarOpen(false)));
    document.addEventListener("keydown", e => {
      if (e.key === "Escape") setSidebarOpen(false);
    });
  }

  // AI status badge
  const badge = document.getElementById("aiBadge");
  if (badge) {
    fetch("/detections/api/status").then(r => r.json()).then(s => {
      const modelsReady = s.yolo_state === "loaded" && s.dino_state === "loaded";
      badge.classList.add(modelsReady ? "ok" : "bad");
      badge.title = `YOLO: ${s.yolo_state} | DINOv2: ${s.dino_state} | device: ${s.device} | refs: ${s.reference_embeddings}`;
      badge.innerHTML = `<i class="bi bi-cpu"></i> AI ${modelsReady ? "READY" : "LIMITED"}`;
    }).catch(() => badge.classList.add("bad"));
  }

  // In-app candidate notifications. The browser remembers the latest
  // detection it has shown, so a new camera match produces one toast.
  const candidateToast = document.getElementById("candidateToast");
  const candidateToastText = document.getElementById("candidateToastText");
  const candidateToastLink = document.getElementById("candidateToastLink");
  if (candidateToast && candidateToastText && candidateToastLink) {
    const seenKey = "ft-last-candidate-id";
    const notifyCandidate = candidate => {
      const id = Number(candidate.detection_id || 0);
      let seen = 0;
      try {
        seen = Number(localStorage.getItem(seenKey) || 0);
      } catch (_) {}
      if (!id || id <= seen) return;

      const similarity = Number(candidate.similarity_score || 0);
      candidateToastText.textContent =
        `${candidate.full_name} (${candidate.case_code}) was detected by ` +
        `${candidate.camera_name} · similarity ${similarity.toFixed(2)}`;
      candidateToastLink.href = "/verification?status=new_candidate";
      try {
        localStorage.setItem(seenKey, String(id));
      } catch (_) {}
      if (window.bootstrap && bootstrap.Toast) {
        bootstrap.Toast.getOrCreateInstance(candidateToast).show();
      }
    };
    const pollCandidate = () => {
      fetch("/detections/api/latest-candidate")
        .then(r => r.ok ? r.json() : null)
        .then(data => {
          if (data && data.candidate) notifyCandidate(data.candidate);
        })
        .catch(() => {});
    };
    pollCandidate();
    setInterval(pollCandidate, 5000);
  }

  // confirmation dialogs
  document.querySelectorAll("form[data-confirm]").forEach(f => {
    f.addEventListener("submit", e => {
      if (!confirm(f.dataset.confirm || "Are you sure?")) e.preventDefault();
    });
  });

  // image input previews
  document.querySelectorAll("input[type=file][data-preview]").forEach(inp => {
    inp.addEventListener("change", () => {
      const wrap = document.getElementById(inp.dataset.preview);
      if (!wrap) return;
      wrap.innerHTML = "";
      [...inp.files].forEach(file => {
        if (!file.type.startsWith("image/")) return;
        const img = document.createElement("img");
        img.className = "person-thumb ms-1 mb-1";
        img.src = URL.createObjectURL(file);
        wrap.appendChild(img);
      });
    });
  });
});
