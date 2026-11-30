(function () {
  "use strict";

  var LANGS = { en: "English", de: "Deutsch", fr: "Français", sv: "Svenska", es: "Español", nl: "Nederlands" };
  // English names, for messages shown in the (English) page interface.
  var LANG_NAMES_EN = { en: "English", de: "German", fr: "French", sv: "Swedish", es: "Spanish", nl: "Dutch" };
  var DEFAULT_LANG = "en";
  var LANG_KEY = "whatshappening.lang";
  function dataUrl(lang) { return "data/" + lang + "/latest.json"; }
  var X_WIDGETS = "https://platform.twitter.com/widgets.js";
  var TIME_ZONE = "America/Los_Angeles"; // Pacific time, for every date shown
  var MAX_TILES = 4;

  var $ = function (sel, root) { return (root || document).querySelector(sel); };

  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }

  function formatDate(iso, opts) {
    // Parse YYYY-MM-DD as a calendar date (not a UTC instant) so it never shifts a day.
    var parts = String(iso).slice(0, 10).split("-").map(Number);
    var d = new Date(parts[0], parts[1] - 1, parts[2]);
    if (isNaN(d)) return "";
    return d.toLocaleDateString(undefined, opts || { weekday: "long", year: "numeric", month: "long", day: "numeric" });
  }

  // Today's calendar date in Pacific time, as YYYY-MM-DD.
  function pacificToday() {
    var parts = new Intl.DateTimeFormat("en-CA", { timeZone: TIME_ZONE, year: "numeric", month: "2-digit", day: "2-digit" })
      .formatToParts(new Date());
    var get = function (t) { return parts.find(function (p) { return p.type === t; }).value; };
    return get("year") + "-" + get("month") + "-" + get("day");
  }

  function safeUrl(url) {
    try {
      var u = new URL(url);
      return u.protocol === "https:" || u.protocol === "http:" ? u : null;
    } catch (e) { return null; }
  }

  function link(href, text, cls) {
    var a = el("a", cls, text);
    a.href = href;
    a.target = "_blank";
    a.rel = "noopener noreferrer";
    return a;
  }

  function isDark() {
    var t = document.documentElement.getAttribute("data-theme");
    if (t) return t === "dark";
    return window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches;
  }

  /* ---------- News ---------- */

  function renderNews(section, items, article) {
    var track = $(".track", section);
    var valid = (items || []).filter(function (n) { return safeUrl(n.url); }).slice(0, MAX_TILES);
    valid.forEach(function (n) {
      var u = safeUrl(n.url);
      var a = link(u.href, null, "card");
      a.append(el("span", "source", n.source || u.hostname.replace(/^www\./, "")));
      a.append(el("span", "headline", n.title || u.href));
      if (n.date) a.append(el("span", "date", formatDate(n.date, { month: "short", day: "numeric", year: "numeric" })));
      var li = el("li");
      li.append(a);
      track.append(li);
    });
    var s = article.search_links || {};
    var browse = $(".browse", section);
    if (!valid.length) {
      $(".carousel", section).hidden = true;
      $(".carousel-nav", section).hidden = true;
      browse.append("No news coverage was found. ");
    }
    if (s.news && safeUrl(s.news)) browse.append(link(s.news, valid.length ? "More news coverage →" : "Search news →"));
    if (valid.length) setupCarousel(section);
  }

  /* ---------- Discourse carousel ---------- */

  function postInfo(item) {
    var u = safeUrl(item.url);
    if (!u) return null;
    var host = u.hostname.replace(/^(www|old|new)\./, "");
    var path = u.pathname.split("/").filter(Boolean);
    if (/^(x|twitter)\.com$/.test(host) && path[1] === "status") {
      // X's embed script expects twitter.com status URLs.
      return { kind: "x", url: "https://twitter.com/" + path[0] + "/status/" + path[2], who: "@" + path[0], href: u.href };
    }
    return null;
  }

  function postSlide(item, info) {
    var slide = el("div", "slide");
    var bq = el("blockquote", "post " + info.kind);
    var who = el("div", "who");
    who.append(el("span", "badge", "X"));
    who.append(el("strong", null, info.who));
    bq.append(who);
    bq.append(el("p", null, item.title || "View post"));

    bq.classList.add("twitter-tweet");
    bq.setAttribute("data-dnt", "true");
    bq.setAttribute("data-conversation", "none");
    bq.setAttribute("data-width", "340");
    if (isDark()) bq.setAttribute("data-theme", "dark");
    // widgets.js reads the last link in the blockquote as the post URL.
    bq.append(link(info.url, "View on X →", "open"));
    slide.append(bq);
    return slide;
  }

  function setupCarousel(section) {
    var scroller = $(".carousel", section);
    var prev = $(".prev", section);
    var next = $(".next", section);
    var nav = $(".carousel-nav", section);

    function update() {
      var max = scroller.scrollWidth - scroller.clientWidth;
      nav.hidden = max <= 4;
      prev.disabled = scroller.scrollLeft <= 4;
      next.disabled = scroller.scrollLeft >= max - 4;
    }
    function step(dir) {
      var slide = $(".track > *", scroller);
      var w = slide ? slide.getBoundingClientRect().width + 12 : scroller.clientWidth * 0.8;
      scroller.scrollBy({ left: dir * w, behavior: "smooth" });
    }
    prev.addEventListener("click", function () { step(-1); });
    next.addEventListener("click", function () { step(1); });
    scroller.addEventListener("scroll", update, { passive: true });
    scroller.addEventListener("keydown", function (e) {
      if (e.key === "ArrowRight") { e.preventDefault(); step(1); }
      if (e.key === "ArrowLeft") { e.preventDefault(); step(-1); }
    });
    // Embeds change size as they load; keep the buttons in sync.
    if ("ResizeObserver" in window) new ResizeObserver(update).observe($(".track", scroller));
    window.addEventListener("resize", update);
    update();
  }

  function renderDiscourse(section, items, article) {
    var track = $(".track", section);
    var posts = (items || []).map(function (i) { return [i, postInfo(i)]; })
      .filter(function (p) { return p[1]; }).slice(0, MAX_TILES);

    posts.forEach(function (p) { track.append(postSlide(p[0], p[1])); });

    var s = article.search_links || {};
    var browse = $(".browse", section);
    if (!posts.length) {
      $(".carousel", section).hidden = true;
      $(".carousel-nav", section).hidden = true;
    }
    if (s.x) browse.append(link(s.x, posts.length ? "See more on X →" : "Browse posts on X →"));
    if (posts.length) setupCarousel(section);
    return posts.length;
  }

  /* ---------- Embed scripts (loaded once, when posts near the viewport) ---------- */

  var embedsLoaded = false;
  function loadEmbedScripts() {
    if (embedsLoaded) return;
    embedsLoaded = true;
    var sc = document.createElement("script");
    sc.src = X_WIDGETS;
    sc.async = true;
    sc.charset = "utf-8";
    document.body.append(sc);
  }

  function watchForEmbeds(sections) {
    if (!sections.length) return;
    if (embedsLoaded) {
      // Script already on the page (e.g. after a language switch): embed the new posts.
      if (window.twttr && window.twttr.widgets) window.twttr.widgets.load($("#articles"));
      return;
    }
    if (!("IntersectionObserver" in window)) { loadEmbedScripts(); return; }
    var io = new IntersectionObserver(function (entries) {
      if (entries.some(function (e) { return e.isIntersecting; })) {
        loadEmbedScripts();
        io.disconnect();
      }
    }, { rootMargin: "600px 0px" });
    sections.forEach(function (s) { io.observe(s); });
  }

  /* ---------- Article ---------- */

  function renderArticle(tpl, a, position, lang) {
    var node = tpl.content.firstElementChild.cloneNode(true);
    // Number by position (1, 2, 3...) rather than trusting the stored rank.
    $(".rank-num", node).textContent = position;

    var wiki = (safeUrl(a.url) || new URL("https://en.wikipedia.org/")).href;
    var title = $(".title", node);
    title.href = wiki;
    title.textContent = a.title;
    $(".description", node).textContent = a.description || "";
    $(".wiki-link", node).href = wiki;

    var img = $(".thumb", node);
    var thumb = a.thumbnail && safeUrl(a.thumbnail.url);
    if (thumb) {
      img.src = thumb.href;
      img.alt = a.title;
      img.addEventListener("error", function () {
        img.hidden = true;
        img.parentNode.classList.add("empty");
      });
    } else {
      img.hidden = true;
      $(".thumb-wrap", node).classList.add("empty");
    }

    renderSummary(node, a.summary, lang, position);
    return node;
  }

  // Split into sentences with the browser's language-aware segmenter, which
  // copes with abbreviations like "U.S." or "z. B."; fall back to a regex.
  function splitSentences(text, lang) {
    if (window.Intl && Intl.Segmenter) {
      var seg = new Intl.Segmenter(lang, { granularity: "sentence" });
      return Array.from(seg.segment(text), function (s) { return s.segment; });
    }
    return text.match(/[^.!?]+[.!?]+["'”’)]*\s*|[^.!?]+$/g) || [text];
  }

  function renderSummary(node, summary, lang, position) {
    var lead = $(".summary-lead", node);
    var rest = $(".summary-rest", node);
    var toggle = $(".summary-toggle", node);
    if (!summary) {
      lead.textContent = "A summary isn't available for this article today.";
      return;
    }
    var parts = splitSentences(summary.trim(), lang);
    lead.textContent = parts[0].trim();
    var more = parts.slice(1).join("").trim();
    if (!more) return; // one sentence: nothing to expand
    rest.textContent = " " + more;
    rest.id = "summary-rest-" + position;
    toggle.setAttribute("aria-controls", rest.id);
    toggle.hidden = false;
    toggle.addEventListener("click", function () {
      var open = toggle.getAttribute("aria-expanded") === "true";
      toggle.setAttribute("aria-expanded", String(!open));
      toggle.textContent = open ? "Read more" : "Show less";
      rest.hidden = open;
    });
  }

  function showError(msg) {
    var s = $("#status");
    s.textContent = msg;
    s.hidden = false;
  }

  function initialLang() {
    var fromUrl = new URLSearchParams(location.search).get("lang");
    if (fromUrl && LANGS[fromUrl]) return fromUrl;
    try {
      var saved = localStorage.getItem(LANG_KEY);
      if (saved && LANGS[saved]) return saved;
    } catch (e) { /* storage unavailable: use the default */ }
    return DEFAULT_LANG;
  }

  var loadToken = 0;
  function load(lang) {
    var token = ++loadToken;
    var list = $("#articles");
    var status = $("#status");
    list.hidden = true;
    list.textContent = "";
    list.lang = lang; // article text is in the chosen Wikipedia's language
    $("#generated").textContent = "";
    status.textContent = "Loading today's list…";
    status.hidden = false;

    fetch(dataUrl(lang), { cache: "no-cache" })
      .then(function (r) {
        if (!r.ok) throw new Error("HTTP " + r.status);
        return r.json();
      })
      .then(function (data) {
        if (token !== loadToken) return; // a newer language was chosen meanwhile
        if (!data || !Array.isArray(data.articles) || !data.articles.length) throw new Error("empty");

        $("#today").textContent = formatDate(data.date);
        $("#today").dateTime = data.date;
        if (data.generated_at) {
          try {
            $("#generated").textContent = "Last updated " + new Date(data.generated_at).toLocaleString(undefined, {
              timeZone: TIME_ZONE, month: "short", day: "numeric", year: "numeric",
              hour: "numeric", minute: "2-digit", timeZoneName: "short"
            });
          } catch (e) { /* a formatting problem must never hide the list */ }
        }

        var tpl = $("#article-tpl");
        var withPosts = [];
        data.articles.forEach(function (a, i) {
          var node = renderArticle(tpl, a, i + 1, lang);
          list.append(node);
          // Carousel setup measures layout, so render it once the card is in the DOM.
          renderNews($(".news-block", node), a.news, a);
          var section = $(".discourse-block", node);
          if (renderDiscourse(section, a.discourse, a)) withPosts.push(section);
        });
        list.hidden = false;
        status.hidden = true;
        watchForEmbeds(withPosts);
      })
      .catch(function () {
        if (token !== loadToken) return;
        showError(lang === DEFAULT_LANG
          ? "Today's list hasn't been published yet. Check back soon."
          : "Today's " + LANG_NAMES_EN[lang] + " list hasn't been published yet. Check back soon.");
      });
  }

  $("#today").textContent = formatDate(pacificToday());

  var picker = $("#lang");
  var current = initialLang();
  picker.value = current;
  picker.addEventListener("change", function () {
    var lang = picker.value;
    var url = new URL(location.href);
    if (lang === DEFAULT_LANG) url.searchParams.delete("lang"); else url.searchParams.set("lang", lang);
    history.replaceState(null, "", url);
    try { localStorage.setItem(LANG_KEY, lang); } catch (e) { /* not critical */ }
    load(lang);
  });
  load(current);
})();
