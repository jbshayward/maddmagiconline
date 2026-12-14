/* Navigation: home view (logo), tab URL hashes, back/forward, back-to-top.
   Views keep their existing ids. The News tab shows #view-home (the full news page),
   and the home view is #view-start. Daily feed rendering is untouched; the home
   view copies the already-rendered news cards and drops. */
(function () {
  var HASH_FOR = { start: "home", home: "news", releases: "drops", discuss: "discussion", play: "playtester", rules: "rules", decks: "decks", upload: "upload" };
  var VIEW_FOR = {};
  Object.keys(HASH_FOR).forEach(function (k) { VIEW_FOR[HASH_FOR[k]] = k; });
  VIEW_FOR.releases = "releases";
  VIEW_FOR.news = "home";
  var current = "start";
  var reduceMotion = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  function scrollTop(smooth) {
    window.scrollTo({ top: 0, left: 0, behavior: smooth && !reduceMotion ? "smooth" : "instant" });
  }

  function show(name) {
    if (!HASH_FOR[name] || !document.getElementById("view-" + name)) name = "start";
    current = name;
    document.querySelectorAll(".view").forEach(function (v) { v.classList.toggle("active", v.id === "view-" + name); });
    document.querySelectorAll(".tab").forEach(function (t) {
      t.setAttribute("aria-selected", t.getAttribute("data-view") === name ? "true" : "false");
    });
    var active = document.querySelector('.tab[aria-selected="true"]');
    if (active && active.scrollIntoView) {
      try { active.scrollIntoView({ block: "nearest", inline: "nearest" }); } catch (e) {}
    }
    scrollTop(false);
    updateTop();
  }

  function go(name, replace) {
    if (!HASH_FOR[name]) name = "start";
    var hash = "#" + HASH_FOR[name];
    if (location.hash !== hash) {
      if (replace) history.replaceState(null, "", hash);
      else history.pushState(null, "", hash);
    }
    show(name);
  }

  function fromHash() {
    var h = (location.hash || "").replace(/^#/, "").toLowerCase();
    if (h === "main") return; // skip link
    if (!h) { show("start"); return; }
    show(VIEW_FOR[h] || "start");
  }

  window.MMONav = { go: function (name) { go(name); }, show: show, current: function () { return current; } };

  document.querySelectorAll(".tab").forEach(function (t) {
    t.addEventListener("click", function () { go(t.getAttribute("data-view")); });
  });

  var brand = document.getElementById("brandHome");
  if (brand) brand.addEventListener("click", function (e) {
    e.preventDefault();
    go("start");
    scrollTop(false);
  });

  window.addEventListener("popstate", fromHash);
  window.addEventListener("hashchange", function () {
    var h = (location.hash || "").replace(/^#/, "").toLowerCase();
    if (h === "main") return;
    var want = VIEW_FOR[h] || "start";
    if (want !== current) show(want);
  });

  /* Back to top */
  var top = document.getElementById("toTop");
  function updateTop() {
    if (!top) return;
    var y = window.scrollY || document.documentElement.scrollTop || 0;
    top.hidden = y < 480;
  }
  if (top) top.addEventListener("click", function () { scrollTop(true); });
  window.addEventListener("scroll", updateTop, { passive: true });

  /* Home "Latest": copy what the News and Drops views already rendered. */
  function fillHome() {
    var news = document.getElementById("dailyNews");
    var out = document.getElementById("homeLatestNews");
    if (news && out) {
      var cards = Array.prototype.slice.call(news.querySelectorAll("article.news-card"), 0, 3);
      var frag = document.createDocumentFragment();
      cards.forEach(function (c) {
        var copy = c.cloneNode(true);
        copy.removeAttribute("data-pinned");
        copy.querySelectorAll("[id]").forEach(function (n) { n.removeAttribute("id"); });
        frag.appendChild(copy);
      });
      out.innerHTML = "";
      out.appendChild(frag);
    }
    var tl = document.querySelector("#view-releases .timeline");
    var drops = document.getElementById("homeLatestDrops");
    if (tl && drops) {
      var blocks = Array.prototype.slice.call(tl.querySelectorAll(".tl"));
      var start = 0;
      for (var i = 0; i < blocks.length; i++) { if (blocks[i].classList.contains("next")) { start = i; break; } }
      var frag2 = document.createDocumentFragment();
      blocks.slice(start, start + 4).forEach(function (b) {
        var copy = b.cloneNode(true);
        copy.querySelectorAll("[id]").forEach(function (n) { n.removeAttribute("id"); });
        frag2.appendChild(copy);
      });
      drops.innerHTML = "";
      drops.appendChild(frag2);
    }
    var kicker = document.querySelector("#view-home .kicker");
    var hk = document.getElementById("homeKicker");
    if (kicker && hk && /^Updated/.test(kicker.textContent)) hk.textContent = kicker.textContent;
  }

  function watch() {
    var targets = [document.getElementById("dailyNews"), document.querySelector("#view-releases .timeline"), document.querySelector("#view-home .kicker")];
    var pending = false;
    var obs = new MutationObserver(function () {
      if (pending) return;
      pending = true;
      setTimeout(function () { pending = false; fillHome(); }, 30);
    });
    targets.forEach(function (t) { if (t) obs.observe(t, { childList: true, subtree: true, characterData: true }); });
  }

  function init() {
    if ("scrollRestoration" in history) history.scrollRestoration = "manual";
    fillHome();
    watch();
    fromHash();
    // Feed arrives asynchronously; refresh the copies once more after load.
    window.addEventListener("load", function () { setTimeout(fillHome, 300); });
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
