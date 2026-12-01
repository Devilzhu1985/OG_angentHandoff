/**
 * Art Asset Miro Board — state + render + pan/zoom
 * Storage key: artAssetMiroBoard_v1
 *
 * Works from file:// when board-app.js is inlined in index.html (see scripts/inline_board_app.py).
 */
(function () {
  "use strict";

  const STORAGE_KEY = "artAssetMiroBoard_v1";
  const DEFAULT_URL = "data/default_project.json";

  const viewport = document.getElementById("viewport");
  const boardInner = document.getElementById("board-inner");
  const projectNameEl = document.getElementById("project-name");
  const lanesRoot = document.getElementById("lanes-root");
  const zoomLabel = document.getElementById("zoom-label");
  const fileInput = document.getElementById("file-import");

  let state = null;
  let scale = 0.85;
  let tx = 40;
  let ty = 40;
  let isPanning = false;
  let panStart = { x: 0, y: 0, tx: 0, ty: 0 };
  let spaceDown = false;
  let controlsWired = false;

  function showLoadError(msg) {
    const el = document.getElementById("load-error");
    if (el) {
      el.style.display = "block";
      el.textContent = msg;
    }
  }

  function minimalFallbackState() {
    return {
      version: 1,
      projectName: "Board load error — see banner",
      lanes: [
        {
          id: "recovery",
          title: "Recovery",
          titleCN: "恢复",
          color: "#ffebee",
          steps: [
            {
              id: "fix",
              title: "Run rebuild_embed.ps1 or open via serve_miro_board.ps1",
              titleCN: "运行 rebuild_embed 或用 HTTP 打开",
              status: "blocked",
              aiTemplate:
                "If the board is empty: (1) Close this page. (2) From repo run: scripts\\rebuild_embed.ps1 then scripts\\open_miro_board.ps1. (3) Or run scripts\\serve_miro_board.ps1 and use http://127.0.0.1:8765/. Clear site data if localStorage has corrupt state, then Reset to default.",
              userAdjustments: "",
              attachmentUrls: [],
            },
          ],
        },
      ],
    };
  }

  async function loadDefaultEmbedded() {
    const el = document.getElementById("embedded-default-json");
    if (el && el.textContent.trim()) {
      try {
        return JSON.parse(el.textContent);
      } catch (e) {
        console.warn("Embedded JSON parse failed", e);
      }
    }
    if (location.protocol === "file:") {
      throw new Error(
        "Embedded JSON missing or invalid. Run scripts/rebuild_embed.ps1 from the repo, or use scripts/serve_miro_board.ps1."
      );
    }
    const r = await fetch(DEFAULT_URL);
    if (!r.ok) throw new Error("Could not load " + DEFAULT_URL);
    return r.json();
  }

  function saveState() {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(state));
    } catch (e) {
      console.warn("localStorage save failed", e);
    }
  }

  function loadState() {
    try {
      const raw = localStorage.getItem(STORAGE_KEY);
      if (raw) return JSON.parse(raw);
    } catch (e) {
      console.warn("localStorage load failed", e);
    }
    return null;
  }

  function applyTransform() {
    if (!boardInner || !zoomLabel) return;
    boardInner.style.transform = "translate(" + tx + "px, " + ty + "px) scale(" + scale + ")";
    zoomLabel.textContent = Math.round(scale * 100) + "%";
  }

  function render() {
    if (!projectNameEl || !lanesRoot || !state || !state.lanes) return;
    projectNameEl.value = state.projectName || "";
    lanesRoot.innerHTML = "";

    state.lanes.forEach(function (lane) {
      const laneEl = document.createElement("div");
      laneEl.className = "lane";
      laneEl.style.background = lane.color || "#f0f0f0";

      const head = document.createElement("div");
      head.className = "lane-head";
      head.innerHTML =
        '<span class="lane-title">' +
        escapeHtml(lane.title) +
        '</span><span class="lane-title-cn">' +
        escapeHtml(lane.titleCN || "") +
        "</span>";
      laneEl.appendChild(head);

      const row = document.createElement("div");
      row.className = "lane-cards";

      lane.steps.forEach(function (step) {
        const card = buildCard(lane, step);
        row.appendChild(card);
      });

      laneEl.appendChild(row);
      lanesRoot.appendChild(laneEl);
    });

    applyTransform();
  }

  function escapeHtml(s) {
    if (!s) return "";
    const d = document.createElement("div");
    d.textContent = s;
    return d.innerHTML;
  }

  function buildCard(lane, step) {
    const wrap = document.createElement("div");
    wrap.className = "step-card";
    wrap.dataset.laneId = lane.id;
    wrap.dataset.stepId = step.id;

    const head = document.createElement("div");
    head.className = "step-card-head";
    head.innerHTML =
      "<h3>" +
      escapeHtml(step.title) +
      '</h3><p class="step-cn">' +
      escapeHtml(step.titleCN || "") +
      "</p>";

    const statusRow = document.createElement("div");
    statusRow.className = "status-row";
    const sel = document.createElement("select");
    sel.className = "status-select";
    ["pending", "in_progress", "done", "blocked"].forEach(function (v) {
      const o = document.createElement("option");
      o.value = v;
      o.textContent =
        v === "in_progress"
          ? "In progress"
          : v === "done"
            ? "Done"
            : v === "blocked"
              ? "Blocked"
              : "Pending";
      if (step.status === v) o.selected = true;
      sel.appendChild(o);
    });
    sel.addEventListener("change", function () {
      step.status = sel.value;
      saveState();
    });
    statusRow.appendChild(document.createTextNode("Status "));
    statusRow.appendChild(sel);
    head.appendChild(statusRow);

    const aiWin = document.createElement("div");
    aiWin.className = "ai-window";
    aiWin.innerHTML =
      '<label class="lbl">Prewrite for AI / 给 AI 的预设指令</label>';

    const pre = document.createElement("textarea");
    pre.className = "ai-template";
    pre.rows = 5;
    pre.value = step.aiTemplate || "";
    pre.addEventListener("input", function () {
      step.aiTemplate = pre.value;
      saveState();
    });
    aiWin.appendChild(pre);

    const adjLabel = document.createElement("label");
    adjLabel.className = "lbl";
    adjLabel.textContent = "Your adjustments / 你的修改与反馈";
    aiWin.appendChild(adjLabel);

    const adj = document.createElement("textarea");
    adj.className = "user-adjust";
    adj.rows = 4;
    adj.placeholder =
      "e.g. darker palette, wider gate, no text on images, use jimeng MCP…";
    adj.value = step.userAdjustments || "";
    adj.addEventListener("input", function () {
      step.userAdjustments = adj.value;
      saveState();
    });
    aiWin.appendChild(adj);

    const actions = document.createElement("div");
    actions.className = "card-actions";
    const copyBtn = document.createElement("button");
    copyBtn.type = "button";
    copyBtn.className = "btn primary";
    copyBtn.textContent = "Copy full prompt / 复制完整提示";
    copyBtn.addEventListener("click", function () {
      const full = buildFullPrompt(lane, step);
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(full).then(
          function () {
            alert("Copied to clipboard.");
          },
          function () {
            prompt("Copy manually:", full);
          }
        );
      } else {
        prompt("Copy manually:", full);
      }
    });
    actions.appendChild(copyBtn);

    const attachLabel = document.createElement("label");
    attachLabel.className = "lbl";
    attachLabel.textContent =
      "Reference image URLs (one per line) / 参考图链接";
    aiWin.appendChild(attachLabel);

    const urlTa = document.createElement("textarea");
    urlTa.className = "urls";
    urlTa.rows = 2;
    urlTa.value = (step.attachmentUrls || []).join("\n");

    const thumbs = document.createElement("div");
    thumbs.className = "thumbs";
    renderThumbs(thumbs, step.attachmentUrls || []);

    urlTa.addEventListener("input", function () {
      step.attachmentUrls = urlTa.value
        .split("\n")
        .map(function (s) {
          return s.trim();
        })
        .filter(Boolean);
      saveState();
      thumbs.innerHTML = "";
      renderThumbs(thumbs, step.attachmentUrls);
    });
    aiWin.appendChild(urlTa);
    aiWin.appendChild(thumbs);

    wrap.appendChild(head);
    wrap.appendChild(aiWin);
    wrap.appendChild(actions);

    return wrap;
  }

  function renderThumbs(container, urls) {
    urls.forEach(function (u) {
      if (!u) return;
      if (
        /\.(png|jpe?g|gif|webp)(\?|$)/i.test(u) ||
        u.indexOf("data:image") === 0
      ) {
        const img = document.createElement("img");
        img.src = u;
        img.alt = "ref";
        img.referrerPolicy = "no-referrer";
        img.onerror = function () {
          img.style.display = "none";
        };
        container.appendChild(img);
      }
    });
  }

  function buildFullPrompt(lane, step) {
    const lines = [
      "---",
      "Art asset workflow step (H_ArtAssetPlanner board)",
      "Project: " + (state.projectName || "(unnamed)"),
      "Lane: " + lane.title,
      "Step: " + step.title + (step.titleCN ? " / " + step.titleCN : ""),
      "Status: " + (step.status || "pending"),
      "---",
      "",
      "## Prewrite (agent instruction block)",
      step.aiTemplate || "",
      "",
      "## User adjustments (must honor)",
      step.userAdjustments || "(none)",
      "",
    ];
    if (step.attachmentUrls && step.attachmentUrls.length) {
      lines.push("## Reference URLs");
      step.attachmentUrls.forEach(function (u) {
        lines.push("- " + u);
      });
      lines.push("");
    }
    lines.push("---");
    return lines.join("\n");
  }

  function wireControls() {
    if (controlsWired) return;
    controlsWired = true;

    projectNameEl.addEventListener("input", function () {
      state.projectName = projectNameEl.value;
      saveState();
    });

    viewport.addEventListener(
      "wheel",
      function (e) {
        if (!e.ctrlKey) return;
        e.preventDefault();
        const delta = e.deltaY > 0 ? -0.06 : 0.06;
        scale = Math.min(2.5, Math.max(0.35, scale + delta));
        applyTransform();
      },
      { passive: false }
    );

    window.addEventListener("keydown", function (e) {
      if (e.code === "Space" && !isTypingTarget(e.target)) {
        e.preventDefault();
        spaceDown = true;
        viewport.classList.add("pan-ready");
      }
      if (e.key === "+" || e.key === "=") {
        scale = Math.min(2.5, scale + 0.08);
        applyTransform();
      }
      if (e.key === "-" || e.key === "_") {
        scale = Math.max(0.35, scale - 0.08);
        applyTransform();
      }
      if (e.key === "0") {
        scale = 0.85;
        tx = 40;
        ty = 40;
        applyTransform();
      }
    });

    window.addEventListener("keyup", function (e) {
      if (e.code === "Space") {
        spaceDown = false;
        isPanning = false;
        viewport.classList.remove("pan-ready");
      }
    });

    viewport.addEventListener("mousedown", function (e) {
      if (e.button === 1) e.preventDefault();
      if (e.target.closest("textarea, input, select, button")) return;
      if (e.button === 0) {
        if (!spaceDown) return;
        if (e.target.closest(".step-card")) return;
      }
      if (e.button !== 0 && e.button !== 1) return;
      isPanning = true;
      panStart = { x: e.clientX, y: e.clientY, tx: tx, ty: ty };
    });

    window.addEventListener("mousemove", function (e) {
      if (!isPanning) return;
      tx = panStart.tx + (e.clientX - panStart.x);
      ty = panStart.ty + (e.clientY - panStart.y);
      applyTransform();
    });

    window.addEventListener("mouseup", function () {
      isPanning = false;
    });

    document.getElementById("btn-export").addEventListener("click", function () {
      const blob = new Blob([JSON.stringify(state, null, 2)], {
        type: "application/json",
      });
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download =
        "art_asset_board_" +
        (state.projectName || "export").replace(/[^\w\-]+/g, "_") +
        ".json";
      a.click();
      URL.revokeObjectURL(a.href);
    });

    document.getElementById("btn-import").addEventListener("click", function () {
      fileInput.click();
    });

    fileInput.addEventListener("change", function () {
      const f = fileInput.files && fileInput.files[0];
      if (!f) return;
      const reader = new FileReader();
      reader.onload = function () {
        try {
          state = JSON.parse(reader.result);
          saveState();
          render();
        } catch (err) {
          alert("Invalid JSON: " + err.message);
        }
      };
      reader.readAsText(f, "UTF-8");
      fileInput.value = "";
    });

    document.getElementById("btn-reset").addEventListener("click", function () {
      if (
        !confirm(
          "Reset board to factory default? Current work is lost unless exported."
        )
      )
        return;
      loadDefaultEmbedded()
        .then(function (s) {
          state = s;
          saveState();
          render();
        })
        .catch(function (err) {
          alert(err.message || String(err));
        });
    });

    document.getElementById("btn-save").addEventListener("click", function () {
      saveState();
      alert("Saved to browser localStorage.");
    });
  }

  function isTypingTarget(el) {
    const t = el && el.tagName;
    return (
      t === "TEXTAREA" ||
      t === "INPUT" ||
      t === "SELECT" ||
      (el && el.isContentEditable)
    );
  }

  async function init() {
    if (!viewport || !boardInner || !projectNameEl || !lanesRoot || !zoomLabel || !fileInput) {
      showLoadError("Board HTML is incomplete (missing ids).");
      return;
    }

    try {
      state = loadState();
      if (!state || !state.lanes || !Array.isArray(state.lanes)) {
        try {
          state = await loadDefaultEmbedded();
        } catch (e) {
          console.warn(e);
          showLoadError(e.message || String(e));
          state = minimalFallbackState();
        }
        saveState();
      }
      wireControls();
      render();
    } catch (e) {
      console.error(e);
      showLoadError(e.message || String(e));
      state = minimalFallbackState();
      wireControls();
      render();
    }
  }

  init();
})();

