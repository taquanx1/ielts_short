/* Deterministic scene renderer: window.setScene(scene, meta) builds the DOM,
 * window.renderFrame(t) is a pure function of t (no rAF, no Date, no CSS
 * transitions), so Playwright screenshots are reproducible frame by frame.
 *
 * meta = {duration, captions:[{text,start,end}], scene_start, total_duration,
 *         loop_hook (optional hook_payoff scene json for the cta loop tail)}
 */
(function () {
  "use strict";

  const clamp01 = (v) => Math.max(0, Math.min(1, v));
  const prog = (t, a, b) => clamp01((t - a) / Math.max(b - a, 1e-6));
  const easeOut = (p) => 1 - Math.pow(1 - p, 3);
  // back-out overshoot for pops/springs
  const backOut = (p) => { const c = 1.70158; const q = p - 1; return 1 + (c + 1) * q * q * q + c * q * q; };
  const lerp = (a, b, p) => a + (b - a) * p;

  const CATEGORY_TITLES = {
    grammar: "Grammar fix",
    cohesion: "Cohesion fix",
    vocabulary: "Vocabulary fix",
    task_response: "Task response fix",
  };

  let current = null;

  function el(tag, cls, text) {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function chrome(root, meta) {
    const track = el("div", "progress-track");
    track.appendChild(el("div", "progress-fill"));
    root.appendChild(track);
    const eyebrow = el("div", "eyebrow");
    eyebrow.textContent = "IELTS WRITING";
    const right = el("span", "right", "BAND 6 → 7");
    eyebrow.appendChild(right);
    root.appendChild(eyebrow);
  }

  /* Split paragraph into text nodes + annotated spans (first occurrence each). */
  function annotatedParagraph(container, paragraph, annotations) {
    let cursor = 0;
    const spans = [];
    const sorted = (annotations || [])
      .map((a) => ({ ...a, at: paragraph.indexOf(a.text) }))
      .filter((a) => a.at >= 0)
      .sort((a, b) => a.at - b.at);
    for (const anno of sorted) {
      if (anno.at < cursor) continue;
      if (anno.at > cursor) container.appendChild(document.createTextNode(paragraph.slice(cursor, anno.at)));
      const span = el("span", "anno");
      span.style.setProperty("--anno-color", `var(--${anno.category})`);
      span.appendChild(document.createTextNode(anno.text));
      span.appendChild(el("span", "wash"));
      span.appendChild(el("span", "sweep"));
      span.appendChild(el("span", "pill", String(anno.index)));
      container.appendChild(span);
      spans.push(span);
      cursor = anno.at + anno.text.length;
    }
    if (cursor < paragraph.length) container.appendChild(document.createTextNode(paragraph.slice(cursor)));
    return spans;
  }

  /* ------------------------------------------------------------------ build */

  const builders = {
    hook_payoff(root, scene) {
      chrome(root, null);
      const card = el("div", "doc-card");
      card.style.top = "300px";
      const chip = el("div", "band-chip");
      chip.append(el("span", "", "Band 6 "), el("span", "good", "→ 7"));
      card.appendChild(chip);
      card.appendChild(el("div", "doc-label", "STUDENT ANSWER"));
      const text = el("div", "doc-text big");
      const wrap = el("span", "strike-wrap");
      wrap.appendChild(document.createTextNode(scene.paragraph));
      wrap.appendChild(el("span", "strike"));
      text.appendChild(wrap);
      card.appendChild(text);
      const corrected = el("div", "corrected-block doc-text big");
      corrected.appendChild(el("span", "arrow", "→ "));
      corrected.appendChild(el("span", "typed"));
      card.appendChild(corrected);
      root.appendChild(card);
      if (scene.onscreen_hook) root.appendChild(el("div", "hook-line", scene.onscreen_hook));
      return {
        strike: wrap.querySelector(".strike"),
        struckText: wrap,
        typed: corrected.querySelector(".typed"),
        typedFull: scene.corrected_text,
        chip,
      };
    },

    essay_annotate(root, scene) {
      chrome(root, null);
      const card = el("div", "doc-card");
      card.appendChild(el("div", "doc-label", "STUDENT ANSWER"));
      const text = el("div", "doc-text");
      const spans = annotatedParagraph(text, scene.paragraph, scene.annotations);
      card.appendChild(text);
      root.appendChild(card);
      // Preview of the examiner panel keeps the lower half alive and opens the loop.
      root.appendChild(el("div", "notes-header", "Examiner notes"));
      root.appendChild(el("div", "notes-hint", "live correction"));
      const skeleton = el("div", "notes-skeleton", "Analyzing");
      root.appendChild(skeleton);
      const banner = scene.open_loop ? el("div", "loop-banner", scene.open_loop) : null;
      if (banner) root.appendChild(banner);
      const cursorNode = el("div", "");
      cursorNode.id = "cursor";
      cursorNode.innerHTML =
        '<svg width="44" height="44" viewBox="0 0 24 24"><path d="M4 2l16 11-7 1 4 7-3 2-4-7-6 5z" fill="#111827" stroke="#fff" stroke-width="1.4"/></svg>';
      cursorNode.appendChild(el("span", "ripple"));
      root.appendChild(cursorNode);
      return { spans, banner, skeleton, cursor: cursorNode, focus: scene.focus_index || 1 };
    },

    fix_reveal(root, scene) {
      chrome(root, null);
      const card = el("div", "doc-card");
      card.appendChild(el("div", "doc-label", "STUDENT ANSWER"));
      const text = el("div", "doc-text");
      annotatedParagraph(text, scene.original, [
        { index: scene.annotation_index, text: scene.original, category: scene.category },
      ]);
      card.appendChild(text);
      root.appendChild(card);

      root.appendChild(el("div", "notes-header", "Examiner notes"));
      root.appendChild(el("div", "notes-hint", "live correction"));
      const note = el("div", "note-card");
      note.style.setProperty("--note-color", `var(--${scene.category})`);
      const head = el("div", "note-head");
      head.appendChild(el("span", "pill", String(scene.annotation_index)));
      head.appendChild(el("span", "title", CATEGORY_TITLES[scene.category] || "Fix"));
      head.appendChild(el("span", "tag", scene.category.replace("_", " ")));
      note.appendChild(head);
      const body = el("div");
      const original = el("span", "note-original");
      original.appendChild(document.createTextNode(scene.original));
      original.appendChild(el("span", "strike"));
      body.appendChild(original);
      body.appendChild(el("span", "note-arrow", "→"));
      body.appendChild(el("span", "note-corrected"));
      note.appendChild(body);
      note.appendChild(el("div", "note-explain", scene.explanation));
      let also = null;
      if (scene.also_accepted) {
        also = el("div", "also-box");
        also.appendChild(el("div", "also-label", "ALSO ACCEPTED"));
        also.appendChild(el("div", "", scene.also_accepted));
        note.appendChild(also);
      }
      root.appendChild(note);
      return {
        note,
        strike: original.querySelector(".strike"),
        original,
        typed: note.querySelector(".note-corrected"),
        typedFull: scene.corrected,
        explain: note.querySelector(".note-explain"),
        also,
        spans: root.querySelectorAll(".anno"),
      };
    },

    summary_payoff(root, scene) {
      chrome(root, null);
      const card = el("div", "doc-card");
      card.appendChild(el("div", "doc-label", "BAND 7 VERSION"));
      const text = el("div", "doc-text");
      text.style.color = "var(--good)";
      text.style.fontWeight = "700";
      text.textContent = scene.after;
      card.appendChild(text);
      root.appendChild(card);
      const meter = el("div", "meter-wrap");
      const band = el("div", "meter-band", "6.0");
      meter.appendChild(band);
      meter.appendChild(el("div", "meter-label", "TASK RESPONSE · SPECIFIC & DEVELOPED"));
      const track = el("div", "meter-track");
      const fill = el("div", "meter-fill");
      track.appendChild(fill);
      meter.appendChild(track);
      const checks = el("div", "check-row");
      const items = ["Specific", "Developed", "Linked"];
      const checkNodes = items.map((label) => {
        const c = el("span", "check", "✓ " + label + "  ");
        checks.appendChild(c);
        return c;
      });
      meter.appendChild(checks);
      root.appendChild(meter);
      return { band, fill, checkNodes, from: scene.band_from || 6.0, to: scene.band_to || 7.0 };
    },

    cta_loop(root, scene) {
      const card = el("div", "cta-card");
      const bar = el("div", "cta-topbar");
      bar.appendChild(el("span", "dot"));
      bar.appendChild(el("span", "dot"));
      bar.appendChild(el("span", "dot"));
      bar.appendChild(el("span", "badge", "REAL OUTPUT"));
      card.appendChild(bar);
      const body = el("div", "cta-body");
      body.appendChild(el("div", "cta-sub", "IELTS WRITING FEEDBACK"));
      body.appendChild(el("div", "cta-title", "See exactly how to improve your next paragraph"));
      const bars = el("div", "cta-bars");
      const fills = [];
      for (const [name, target] of [["Task Response", 78], ["Coherence", 70], ["Vocabulary", 82], ["Grammar", 74]]) {
        const item = el("div", "cta-bar");
        item.appendChild(el("div", "name", name));
        const track = el("div", "track");
        const fill = el("div", "fill");
        fill.dataset.target = String(target);
        track.appendChild(fill);
        item.appendChild(track);
        bars.appendChild(item);
        fills.push(fill);
      }
      body.appendChild(bars);
      body.appendChild(el("div", "cta-follow", scene.title || "Follow for daily IELTS tips"));
      const button = el("div", "cta-button", "Practice free at DearKiwi.com");
      body.appendChild(button);
      card.appendChild(body);
      root.appendChild(card);
      return { fills, button };
    },
  };

  /* ------------------------------------------------------------------ frame */

  const animators = {
    hook_payoff(parts, scene, meta, t) {
      // Full payoff lands inside 1.5s: strike 0.2-0.9, type-on 0.5-1.4, chip 1.2-1.5.
      const strikeP = easeOut(prog(t, 0.2, 0.9));
      parts.strike.style.width = strikeP * 100 + "%";
      parts.struckText.className = strikeP > 0.95 ? "strike-wrap struck-red" : "strike-wrap";
      const typeP = easeOut(prog(t, 0.5, 1.4));
      parts.typed.textContent = parts.typedFull.slice(0, Math.round(typeP * parts.typedFull.length));
      parts.chip.style.transform = `scale(${backOut(prog(t, 1.2, 1.5))})`;
    },

    essay_annotate(parts, scene, meta, t) {
      parts.spans.forEach((span, i) => {
        const start = 0.25 + i * 0.35;
        span.querySelector(".sweep").style.width = easeOut(prog(t, start, start + 0.4)) * 100 + "%";
        span.querySelector(".pill").style.transform = `scale(${backOut(prog(t, start + 0.35, start + 0.6))})`;
        const washOn = 0.06 * Math.max(0, Math.sin((t * 1.4 + i) * Math.PI));
        span.querySelector(".wash").style.opacity = String(0.08 + washOn);
      });
      // Cursor drifts in a bezier toward the focused annotation, then clicks.
      const target = parts.spans[Math.min(parts.focus - 1, parts.spans.length - 1)];
      if (target) {
        const rect = target.getBoundingClientRect();
        const p = easeOut(prog(t, 0.8, 2.0));
        const x = lerp(760, rect.left + rect.width * 0.7, p) + Math.sin(t * 2.2) * 8;
        const y = lerp(1350, rect.bottom + 14, p) + Math.cos(t * 1.9) * 6;
        parts.cursor.style.display = "block";
        parts.cursor.style.left = x + "px";
        parts.cursor.style.top = y + "px";
        const rippleP = prog(t, 2.1, 2.55);
        const ripple = parts.cursor.querySelector(".ripple");
        ripple.style.opacity = String(rippleP > 0 ? (1 - rippleP) * 0.9 : 0);
        ripple.style.transform = `scale(${0.4 + rippleP * 1.1})`;
      }
      if (parts.skeleton) {
        parts.skeleton.textContent = "Analyzing" + ".".repeat(1 + (Math.floor(t * 2.5) % 3));
      }
      if (parts.banner) {
        const bp = backOut(prog(t, Math.max(1.6, meta.duration * 0.45), Math.max(2.1, meta.duration * 0.45 + 0.5)));
        parts.banner.style.transform = `translateY(${(1 - bp) * 140}px)`;
        parts.banner.style.opacity = String(clamp01(bp * 1.4));
      }
    },

    fix_reveal(parts, scene, meta, t) {
      // Note card springs up, then strikethrough → typed correction → explanation.
      const springP = backOut(prog(t, 0.1, 0.55));
      parts.note.style.transform = `translateY(${(1 - springP) * 420}px)`;
      parts.note.style.opacity = String(clamp01(springP * 1.6));
      parts.spans.forEach((span) => {
        span.querySelector(".sweep").style.width = "100%";
        span.querySelector(".pill").style.transform = "scale(1)";
        span.querySelector(".wash").style.opacity = String(0.1 + 0.05 * Math.max(0, Math.sin(t * 2.6 * Math.PI * 0.3)));
      });
      parts.strike.style.width = easeOut(prog(t, 0.7, 1.3)) * 100 + "%";
      const typeP = easeOut(prog(t, 1.2, 2.3));
      parts.typed.textContent = parts.typedFull.slice(0, Math.round(typeP * parts.typedFull.length));
      parts.explain.style.opacity = String(easeOut(prog(t, 2.3, 2.9)));
      parts.explain.style.transform = `translateY(${(1 - easeOut(prog(t, 2.3, 2.9))) * 26}px)`;
      if (parts.also) {
        const start = Math.max(2.9, meta.duration * 0.6);
        const p = easeOut(prog(t, start, start + 0.55));
        parts.also.style.opacity = String(p);
        parts.also.style.maxHeight = 40 + p * 200 + "px";
      }
    },

    summary_payoff(parts, scene, meta, t) {
      const p = easeOut(prog(t, 0.3, 1.8));
      const value = lerp(parts.from, parts.to, p);
      parts.band.textContent = value.toFixed(1);
      parts.band.style.color = p > 0.98 ? "var(--good)" : "var(--ink)";
      parts.fill.style.width = p * 100 + "%";
      parts.checkNodes.forEach((node, i) => {
        const cp = backOut(prog(t, 1.6 + i * 0.35, 1.95 + i * 0.35));
        node.style.opacity = String(clamp01(cp));
        node.style.transform = `scale(${0.6 + 0.4 * clamp01(cp)})`;
      });
    },

    cta_loop(parts, scene, meta, t) {
      parts.fills.forEach((fill, i) => {
        const p = easeOut(prog(t, 0.15 + i * 0.12, 0.85 + i * 0.12));
        fill.style.width = p * Number(fill.dataset.target) + "%";
      });
      // one deterministic pulse mid-scene
      const pulse = Math.max(0, Math.sin(prog(t, meta.duration * 0.35, meta.duration * 0.75) * Math.PI));
      parts.button.style.transform = `scale(${1 + pulse * 0.05})`;
    },
  };

  /* ------------------------------------------------------------------ api */

  function build(rootId, scene) {
    const root = document.getElementById(rootId);
    root.innerHTML = "";
    return builders[scene.type](root, scene);
  }

  window.setScene = function (scene, meta) {
    current = { scene, meta, parts: build("scene-root", scene), loopParts: null };
    const loopRoot = document.getElementById("loop-root");
    loopRoot.style.display = "none";
    if (scene.type === "cta_loop" && meta.loop_hook) {
      current.loopParts = build("loop-root", meta.loop_hook);
    }
    window.renderFrame(0);
    return document.fonts.ready.then(() => true);
  };

  window.renderFrame = function (t) {
    if (!current) return;
    const { scene, meta, parts } = current;
    const sceneRoot = document.getElementById("scene-root");
    const loopRoot = document.getElementById("loop-root");
    const loopCut = scene.type === "cta_loop" && current.loopParts &&
      t >= meta.duration - (scene.loop_cut_seconds || 0);
    if (loopCut) {
      // Loop tail: show the hook's frame-0 state so the video replays seamlessly.
      sceneRoot.style.display = "none";
      loopRoot.style.display = "block";
      animators[meta.loop_hook.type](current.loopParts, meta.loop_hook, { duration: 3 }, 0);
      document.getElementById("zoom").style.transform = "scale(1)";
      renderCaption(null, 0);
      return;
    }
    sceneRoot.style.display = "block";
    loopRoot.style.display = "none";
    animators[scene.type](parts, scene, meta, t);
    // idle zoom keeps every frame moving
    const zoom = 1 + 0.03 * clamp01(t / Math.max(meta.duration, 0.1));
    document.getElementById("zoom").style.transform = `scale(${zoom})`;
    const fill = sceneRoot.querySelector(".progress-fill");
    if (fill && meta.total_duration) {
      fill.style.width = clamp01(((meta.scene_start || 0) + t) / meta.total_duration) * 100 + "%";
    }
    renderCaption(meta, t);
  };

  function renderCaption(meta, t) {
    const caption = document.getElementById("caption");
    const event = meta && (meta.captions || []).find((c) => t >= c.start && t < c.end);
    if (!event) { caption.textContent = ""; return; }
    if (caption.textContent !== event.text) {
      caption.textContent = event.text;
      // Chunks are pre-measured to one line; shrink deterministically if the
      // browser font metrics still overflow the 1000px box.
      let size = 54;
      caption.style.fontSize = size + "px";
      while (caption.scrollWidth > caption.clientWidth && size > 34) {
        size -= 2;
        caption.style.fontSize = size + "px";
      }
    }
    const rise = easeOut(prog(t, event.start, event.start + 0.25));
    caption.style.transform = `translateY(${(1 - rise) * 16}px)`;
    caption.style.opacity = String(0.35 + rise * 0.65);
  }
})();
