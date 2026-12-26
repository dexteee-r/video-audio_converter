/* ============================================================
   da.js — « Noir braise » extras: LED background, particle mascot and progress
   meter. It only watches the app; app.js keeps all the logic.
   ============================================================ */
(() => {
  const byId = (id) => document.getElementById(id);
  const calm = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  // French fallbacks; the translated texts come from ui.mascot_* / ui.meter_*.
  const TEXT = {
    idle: ["Colle un lien, je m'en charge.", "au repos"],
    eat: ["Miam. Donne-moi ça.", "au repos"],
    thinking: ["Je regarde ça…", "analyse"],
    working: ["Je télécharge…", "en cours"],
    done: ["C'est prêt. Sers-toi.", "terminé"],
    error: ["Aïe. Quelque chose coince.", "échec"],
  };

  /* ---------- background: a dot matrix with waves centred on the mascot ---------- */
  class DotField {
    constructor(canvas, anchor) {
      this.canvas = canvas;
      this.anchor = anchor;
      this.ctx = canvas.getContext("2d");
      this.phase = 0;
      this.last = 0;
      this.resize();
      window.addEventListener("resize", () => this.resize());
    }

    resize() {
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      this.width = window.innerWidth;
      this.height = window.innerHeight;
      this.canvas.width = Math.round(this.width * dpr);
      this.canvas.height = Math.round(this.height * dpr);
      this.ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      this.last = 0;
    }

    frame(t, busy) {
      if (calm && this.last) return;                 // draw once, no motion
      if (t - this.last < 1 / 30) return;            // 30 fps is plenty here
      this.phase += Math.min(0.1, t - this.last) * (busy ? 6 : 2);
      this.last = t;

      const r = this.anchor.getBoundingClientRect();
      const cx = r.left + r.width / 2, cy = r.top + r.height / 2;
      const { ctx } = this;
      ctx.clearRect(0, 0, this.width, this.height);
      for (let x = 8; x < this.width; x += 16) {
        for (let y = 8; y < this.height; y += 16) {
          const d = Math.hypot(x - cx, y - cy);
          const wave = Math.max(0, Math.sin(d * 0.028 - this.phase));
          ctx.globalAlpha = 0.05 + wave * wave * Math.exp(-d / 330) * 0.55;
          ctx.fillStyle = d < 230 ? "#ffd75e" : d < 430 ? "#ff8a2a" : "#b9381f";
          ctx.fillRect(x, y, 2.3, 2.3);
        }
      }
      ctx.globalAlpha = 1;
    }
  }

  const mascot = new window.Mascot(byId("mascot"));
  const field = new DotField(byId("bg"), byId("mascot"));
  const leds = Array.from({ length: 28 }, () => byId("leds").appendChild(document.createElement("i")));

  /* ---------- mood ---------- */
  let outcome = null;       // "done" | "error" once a run has finished
  let failed = false;       // a task of the current run failed
  let stopped = false;      // the user pressed stop: not an error
  let eating = false;

  // A data-i18n attribute lets app.js retranslate these on a language change.
  function say(node, key, fallback) {
    node.dataset.i18n = key;
    const text = t(key);
    node.textContent = text === key ? fallback : text;
  }

  function refresh() {
    const running = document.querySelector("#queueList .row.is-downloading");
    const lastLine = byId("statusLog").lastElementChild;
    let mood = "idle";
    if (eating) mood = "eat";
    else if (!byId("analyzing").classList.contains("hidden")) mood = "thinking";
    else if (running) mood = "working";
    else if (outcome) mood = outcome;
    else if (lastLine && lastLine.classList.contains("l-err")) mood = "error";

    let pct = 0;
    if (mood === "working") pct = parseInt(running.querySelector(".row-pct").textContent, 10) || 0;
    if (mood === "done") pct = 100;

    mascot.progress = pct / 100;
    mascot.setMood(mood);
    say(byId("speech"), `ui.mascot_${mood}`, TEXT[mood][0]);
    say(byId("meterLabel"), `ui.meter_${mood === "eat" ? "idle" : mood}`, TEXT[mood][1]);
    byId("meterPct").textContent = pct + "%";
    leds.forEach((led, i) => led.classList.toggle("on", (i + 0.5) / leds.length <= pct / 100));
  }

  // The end of a run is only known from Python's events: the log ends with
  // "all downloads finished" even when one of them failed.
  const push = window.onPush;
  window.onPush = (event, data) => {
    if (event === "task_start") outcome = null;
    if (event === "task_complete" && !data.success) failed = true;
    if (event === "queue_empty") {
      outcome = stopped ? null : failed ? "error" : "done";
      failed = stopped = false;
    }
    push(event, data);
    refresh();
  };

  byId("stopBtn").addEventListener("click", () => { stopped = true; });
  byId("urlInput").addEventListener("input", () => { outcome = null; refresh(); });
  byId("urlInput").addEventListener("paste", () => {
    eating = true;
    refresh();
    setTimeout(() => { eating = false; refresh(); }, 900);
  });

  new MutationObserver(refresh).observe(document.querySelector(".content"), {
    subtree: true, childList: true, characterData: true, attributes: true, attributeFilter: ["class"],
  });
  refresh();

  function loop(previous) {
    const now = performance.now() / 1000;
    const steps = Math.max(1, Math.min(3, Math.round((now - previous) * 60)));
    field.frame(now, mascot.mood === "working");
    mascot.frame(now, steps);
    requestAnimationFrame(() => loop(now));
  }
  requestAnimationFrame(() => loop(performance.now() / 1000));
})();
