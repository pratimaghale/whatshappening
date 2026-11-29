(function () {
  "use strict";

  var DATA_URL = "data/latest.json";
  var X_WIDGETS = "https://platform.twitter.com/widgets.js";
  var REDDIT_WIDGETS = "https://embed.reddit.com/widgets.js";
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
      browse.append("No news links found. ");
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
    if (/(^|\.)reddit\.com$/.test(host) && path[0] === "r" && path[2] === "comments") {
      return { kind: "reddit", url: "https://www.reddit.com" + u.pathname, who: "r/" + path[1] };
    }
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
    who.append(el("span", "badge", info.kind === "reddit" ? "r/" : "𝕏"));
    who.append(el("strong", null, info.who));
    who.append(info.kind === "reddit" ? " on Reddit" : " on X");
    bq.append(who);
    bq.append(el("p", null, item.title || "View post"));

    if (info.kind === "x") {
      bq.classList.add("twitter-tweet");
      bq.setAttribute("data-dnt", "true");
      bq.setAttribute("data-conversation", "none");
      bq.setAttribute("data-width", "340");
      if (isDark()) bq.setAttribute("data-theme", "dark");
      // widgets.js reads the last link in the blockquote as the post URL.
      bq.append(link(info.url, "View on X →", "open"));
    } else {
      bq.classList.add("reddit-embed-bq");
      bq.setAttribute("data-embed-height", "360");
      bq.setAttribute("data-embed-showmedia", "true");
      if (isDark()) bq.setAttribute("data-embed-theme", "dark");
      bq.append(link(info.url, "View on Reddit →", "open"));
    }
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
      browse.append("No posts found. ");
    }
    browse.append(posts.length ? "See more on " : "Browse ");
    if (s.reddit) browse.append(link(s.reddit, "Reddit"));
    if (s.reddit && s.x) browse.append(" · ");
    if (s.x) browse.append(link(s.x, "X"));
    if (posts.length) setupCarousel(section);
    return posts.length;
  }

  /* ---------- Embed scripts (loaded once, when posts near the viewport) ---------- */

  var embedsLoaded = false;
  function loadEmbedScripts() {
    if (embedsLoaded) return;
    embedsLoaded = true;
    [X_WIDGETS, REDDIT_WIDGETS].forEach(function (src) {
      var sc = document.createElement("script");
      sc.src = src;
      sc.async = true;
      sc.charset = "utf-8";
      document.body.append(sc);
    });
  }

  function watchForEmbeds(sections) {
    if (!sections.length) return;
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

  function renderArticle(tpl, a) {
    var node = tpl.content.firstElementChild.cloneNode(true);
    $(".rank", node).textContent = "No. " + a.rank;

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

    $(".summary", node).textContent = a.summary || "A summary isn't available for this article today.";
    return node;
  }

  function showError(msg) {
    var s = $("#status");
    s.textContent = msg;
    s.hidden = false;
  }

  $("#today").textContent = formatDate(new Date().toISOString().slice(0, 10));

  fetch(DATA_URL, { cache: "no-cache" })
    .then(function (r) {
      if (!r.ok) throw new Error("HTTP " + r.status);
      return r.json();
    })
    .then(function (data) {
      if (!data || !Array.isArray(data.articles) || !data.articles.length) throw new Error("empty");

      $("#today").textContent = formatDate(data.date);
      $("#today").dateTime = data.date;
      if (data.views_date) {
        $("#views-note").textContent = "Ranked by page views on " +
          formatDate(data.views_date, { month: "long", day: "numeric", year: "numeric" });
      }
      if (data.generated_at) {
        $("#generated").textContent = "Last updated " + new Date(data.generated_at).toLocaleString();
      }

      var tpl = $("#article-tpl");
      var list = $("#articles");
      var withPosts = [];
      data.articles.forEach(function (a) {
        var node = renderArticle(tpl, a);
        list.append(node);
        // Carousel setup measures layout, so render it once the card is in the DOM.
        renderNews($(".news-block", node), a.news, a);
        var section = $(".discourse-block", node);
        if (renderDiscourse(section, a.discourse, a)) withPosts.push(section);
      });
      list.hidden = false;
      $("#status").hidden = true;
      watchForEmbeds(withPosts);
    })
    .catch(function () {
      showError("Today's list hasn't been published yet. Check back soon.");
    });
})();
