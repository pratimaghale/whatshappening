(function () {
  "use strict";

  var LANGS = { en: "English", de: "Deutsch", fr: "Français", sv: "Svenska", es: "Español", nl: "Nederlands" };
  // Interface text for each language. Arrows ("→") are added in code.
  var I18N = {
    en: {
      tagline: "Top 10 on Wikipedia today, and why they're trending.", langLabel: "Wikipedia language",
      wikiLink: "Wikipedia article", why: "Why people are interested", more: "More", less: "Less",
      news: "News", discourse: "Discourse",
      prevNews: "Previous news stories", nextNews: "Next news stories", newsCarousel: "News coverage",
      prevPosts: "Previous posts", nextPosts: "Next posts", postsCarousel: "Posts on X",
      moreNews: "More news coverage", searchNews: "Search news", noNews: "No news coverage was found.",
      seeMoreX: "See more on X", browseX: "Browse posts on X", viewOnX: "View on X", viewPost: "View post",
      loading: "Loading today's list…", notPublished: "Today's list hasn't been published yet. Check back soon.",
      noSummary: "A summary isn't available for this article today.", lastUpdated: "Last updated {time}",
      footerSource1: "Rankings, descriptions and pictures from the",
      footerSource2: ". Summaries and links are gathered by Claude using web search and may contain mistakes — follow the sources to check.",
      newHeading: "New today", noNew: "No new articles today."
    },
    de: {
      tagline: "Die Top 10 auf Wikipedia heute – und warum sie im Trend liegen.", langLabel: "Wikipedia-Sprache",
      wikiLink: "Wikipedia-Artikel", why: "Warum sich Leute dafür interessieren", more: "Mehr", less: "Weniger",
      news: "Nachrichten", discourse: "Diskussion",
      prevNews: "Vorherige Nachrichten", nextNews: "Nächste Nachrichten", newsCarousel: "Berichterstattung",
      prevPosts: "Vorherige Beiträge", nextPosts: "Nächste Beiträge", postsCarousel: "Beiträge auf X",
      moreNews: "Weitere Berichte", searchNews: "Nachrichten suchen", noNews: "Es wurden keine Berichte gefunden.",
      seeMoreX: "Mehr auf X", browseX: "Beiträge auf X ansehen", viewOnX: "Auf X ansehen", viewPost: "Beitrag ansehen",
      loading: "Die heutige Liste wird geladen …", notPublished: "Die heutige Liste ist noch nicht veröffentlicht. Bitte später noch einmal vorbeischauen.",
      noSummary: "Für diesen Artikel ist heute keine Zusammenfassung verfügbar.", lastUpdated: "Zuletzt aktualisiert: {time}",
      footerSource1: "Ranglisten, Beschreibungen und Bilder stammen aus der",
      footerSource2: ". Zusammenfassungen und Links werden von Claude per Websuche zusammengestellt und können Fehler enthalten – bitte die Quellen prüfen.",
      newHeading: "Neu heute", noNew: "Heute keine neuen Artikel."
    },
    fr: {
      tagline: "Le top 10 de Wikipédia aujourd'hui, et pourquoi ces articles font tendance.", langLabel: "Langue de Wikipédia",
      wikiLink: "Article Wikipédia", why: "Pourquoi le public s'y intéresse", more: "Plus", less: "Moins",
      news: "Actualités", discourse: "Discussions",
      prevNews: "Articles précédents", nextNews: "Articles suivants", newsCarousel: "Couverture médiatique",
      prevPosts: "Publications précédentes", nextPosts: "Publications suivantes", postsCarousel: "Publications sur X",
      moreNews: "Plus d'actualités", searchNews: "Rechercher dans l'actualité", noNews: "Aucune couverture médiatique n'a été trouvée.",
      seeMoreX: "Voir plus sur X", browseX: "Parcourir les publications sur X", viewOnX: "Voir sur X", viewPost: "Voir la publication",
      loading: "Chargement de la liste du jour…", notPublished: "La liste du jour n'a pas encore été publiée. Revenez un peu plus tard.",
      noSummary: "Aucun résumé n'est disponible aujourd'hui pour cet article.", lastUpdated: "Dernière mise à jour : {time}",
      footerSource1: "Classements, descriptions et images :",
      footerSource2: ". Les résumés et les liens sont rassemblés par Claude à l'aide d'une recherche sur le Web et peuvent contenir des erreurs ; vérifiez les sources.",
      newHeading: "Nouveau aujourd'hui", noNew: "Aucun nouvel article aujourd'hui."
    },
    sv: {
      tagline: "Topp 10 på Wikipedia i dag – och varför de trendar.", langLabel: "Wikipediaspråk",
      wikiLink: "Wikipediaartikel", why: "Varför folk är intresserade", more: "Mer", less: "Mindre",
      news: "Nyheter", discourse: "Diskussion",
      prevNews: "Föregående nyheter", nextNews: "Nästa nyheter", newsCarousel: "Nyhetsbevakning",
      prevPosts: "Föregående inlägg", nextPosts: "Nästa inlägg", postsCarousel: "Inlägg på X",
      moreNews: "Mer nyhetsbevakning", searchNews: "Sök nyheter", noNews: "Ingen nyhetsbevakning hittades.",
      seeMoreX: "Se mer på X", browseX: "Bläddra bland inlägg på X", viewOnX: "Visa på X", viewPost: "Visa inlägget",
      loading: "Dagens lista laddas …", notPublished: "Dagens lista har inte publicerats än. Titta in igen senare.",
      noSummary: "Ingen sammanfattning finns för den här artikeln i dag.", lastUpdated: "Senast uppdaterad {time}",
      footerSource1: "Rankningar, beskrivningar och bilder från",
      footerSource2: ". Sammanfattningar och länkar sammanställs av Claude med webbsökning och kan innehålla fel – kontrollera källorna.",
      newHeading: "Nytt i dag", noNew: "Inga nya artiklar i dag."
    },
    es: {
      tagline: "Los 10 más leídos de Wikipedia hoy y por qué son tendencia.", langLabel: "Idioma de Wikipedia",
      wikiLink: "Artículo de Wikipedia", why: "Por qué interesa", more: "Más", less: "Menos",
      news: "Noticias", discourse: "Conversación",
      prevNews: "Noticias anteriores", nextNews: "Noticias siguientes", newsCarousel: "Cobertura informativa",
      prevPosts: "Publicaciones anteriores", nextPosts: "Publicaciones siguientes", postsCarousel: "Publicaciones en X",
      moreNews: "Más cobertura informativa", searchNews: "Buscar noticias", noNews: "No se encontró cobertura informativa.",
      seeMoreX: "Ver más en X", browseX: "Ver publicaciones en X", viewOnX: "Ver en X", viewPost: "Ver publicación",
      loading: "Cargando la lista de hoy…", notPublished: "La lista de hoy aún no se ha publicado. Vuelve a consultarla más tarde.",
      noSummary: "Hoy no hay un resumen disponible para este artículo.", lastUpdated: "Última actualización: {time}",
      footerSource1: "Clasificaciones, descripciones e imágenes de la",
      footerSource2: ". Claude recopila los resúmenes y enlaces mediante búsquedas web y pueden contener errores: consulta las fuentes.",
      newHeading: "Nuevo hoy", noNew: "No hay artículos nuevos hoy."
    },
    nl: {
      tagline: "De top 10 op Wikipedia vandaag, en waarom ze trending zijn.", langLabel: "Wikipedia-taal",
      wikiLink: "Wikipedia-artikel", why: "Waarom mensen geïnteresseerd zijn", more: "Meer", less: "Minder",
      news: "Nieuws", discourse: "Discussie",
      prevNews: "Vorige nieuwsberichten", nextNews: "Volgende nieuwsberichten", newsCarousel: "Nieuwsberichtgeving",
      prevPosts: "Vorige berichten", nextPosts: "Volgende berichten", postsCarousel: "Berichten op X",
      moreNews: "Meer nieuws", searchNews: "Nieuws zoeken", noNews: "Er is geen nieuwsberichtgeving gevonden.",
      seeMoreX: "Meer op X", browseX: "Berichten op X bekijken", viewOnX: "Bekijken op X", viewPost: "Bericht bekijken",
      loading: "De lijst van vandaag wordt geladen…", notPublished: "De lijst van vandaag is nog niet gepubliceerd. Kom later nog eens terug.",
      noSummary: "Voor dit artikel is vandaag geen samenvatting beschikbaar.", lastUpdated: "Laatst bijgewerkt: {time}",
      footerSource1: "Ranglijsten, beschrijvingen en afbeeldingen afkomstig van de",
      footerSource2: ". Samenvattingen en links worden door Claude via zoekopdrachten op het web verzameld en kunnen fouten bevatten – controleer de bronnen.",
      newHeading: "Nieuw vandaag", noNew: "Vandaag geen nieuwe artikelen."
    }
  };
  var uiLang = "en";
  function t(key) { return (I18N[uiLang] && I18N[uiLang][key]) || I18N.en[key] || key; }

  // Fill every [data-i18n] text and [data-i18n-aria] label under root.
  function translate(root) {
    root.querySelectorAll("[data-i18n]").forEach(function (e) { e.textContent = t(e.getAttribute("data-i18n")); });
    root.querySelectorAll("[data-i18n-aria]").forEach(function (e) { e.setAttribute("aria-label", t(e.getAttribute("data-i18n-aria"))); });
  }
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
    return d.toLocaleDateString(uiLang, opts || { weekday: "long", year: "numeric", month: "long", day: "numeric" });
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
      browse.append(t("noNews") + " ");
    }
    if (s.news && safeUrl(s.news)) browse.append(link(s.news, (valid.length ? t("moreNews") : t("searchNews")) + " →"));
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
    bq.append(el("p", null, item.title || t("viewPost")));

    bq.classList.add("twitter-tweet");
    bq.setAttribute("data-dnt", "true");
    bq.setAttribute("data-conversation", "none");
    bq.setAttribute("data-width", "340");
    bq.setAttribute("data-lang", uiLang); // X's own embed text in the same language
    if (isDark()) bq.setAttribute("data-theme", "dark");
    // widgets.js reads the last link in the blockquote as the post URL.
    bq.append(link(info.url, t("viewOnX") + " →", "open"));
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
    if (s.x) browse.append(link(s.x, (posts.length ? t("seeMoreX") : t("browseX")) + " →"));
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
    translate(node); // template text is English until filled in
    node.id = "article-" + position; // target for links from the New section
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
      lead.textContent = t("noSummary");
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
      toggle.textContent = open ? t("more") : t("less");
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

  /* ---------- New since yesterday ---------- */

  function dayBefore(iso) {
    var p = String(iso).slice(0, 10).split("-").map(Number);
    var d = new Date(Date.UTC(p[0], p[1] - 1, p[2] - 1));
    return d.toISOString().slice(0, 10);
  }

  // Same article across days: its Wikipedia page, ignoring scheme, "www." and
  // a trailing slash (the title is the fallback when there is no URL).
  function articleKey(a) {
    var u = safeUrl(a.url);
    if (u) return (u.hostname.replace(/^www\./, "") + u.pathname.replace(/\/$/, "")).toLowerCase();
    return "title:" + String(a.title || "").toLowerCase();
  }

  // Compare today's list with yesterday's archived list for the same language.
  // The section stays hidden when there is no list from yesterday to compare with.
  function renderNew(data, lang, token) {
    var section = $("#new-today");
    var list = $(".new-list", section);
    var empty = $(".new-empty", section);
    fetch("data/" + lang + "/archive/" + dayBefore(data.date) + ".json", { cache: "no-cache" })
      .then(function (r) {
        if (!r.ok) throw new Error("HTTP " + r.status);
        return r.json();
      })
      .then(function (prev) {
        if (token !== loadToken || !prev || !Array.isArray(prev.articles)) return;
        var seen = {};
        prev.articles.forEach(function (a) { seen[articleKey(a)] = true; });
        list.textContent = "";
        data.articles.forEach(function (a, i) {
          if (seen[articleKey(a)]) return;
          var rank = i + 1; // the same number the article has in the list below
          var link = el("a", "new-item");
          link.href = "#article-" + rank;
          link.append(el("span", "rank-num", String(rank)));
          var text = el("span", "new-text");
          var title = el("span", "new-title", a.title);
          // A chevron, not a down arrow, which could read as "dropped in rank".
          var arrow = el("span", "new-arrow", "›");
          arrow.setAttribute("aria-hidden", "true");
          title.append(arrow);
          text.append(title);
          if (a.description) text.append(el("span", "new-desc", a.description));
          link.append(text);
          var li = el("li");
          li.append(link);
          list.append(li);
        });
        var count = list.children.length;
        list.hidden = !count;
        empty.hidden = !!count;
        section.hidden = false;
      })
      .catch(function () { /* no list from yesterday: leave the section hidden */ })
      .then(function () {
        // Only now is the layout above the list final, so a link straight to
        // an entry (…#article-4) can scroll to the right place.
        if (token === loadToken) goToHash(false);
      });
  }

  // Briefly highlight the entry a link landed on.
  function flash(el) {
    el.classList.remove("arrived");
    void el.offsetWidth; // restart the animation if it ran before
    el.classList.add("arrived");
    el.addEventListener("animationend", function () { el.classList.remove("arrived"); }, { once: true });
  }

  // Scroll to the entry named in the URL (if any) and highlight it once the
  // scroll has finished, so the highlight is still visible on arrival.
  var SCROLL_MARGIN = 16;   // matches .article { scroll-margin-top }
  var MAX_SCROLL_MS = 400;  // however far the entry is, arrive within this

  // Scroll to the entry named in the URL (if any) and highlight it on arrival.
  // The browser's own smooth scroll can take 1-2 s over a long page, so a
  // short eased scroll of our own is used instead.
  function goToHash(smooth) {
    var id = location.hash.slice(1);
    var target = /^article-\d+$/.test(id) && document.getElementById(id);
    if (!target) return;
    var start = window.scrollY;
    var maxY = document.documentElement.scrollHeight - window.innerHeight;
    var end = Math.max(0, Math.min(maxY, start + target.getBoundingClientRect().top - SCROLL_MARGIN));
    var distance = end - start;
    if (!smooth || Math.abs(distance) < 2) {
      window.scrollTo({ top: end, behavior: "instant" });
      flash(target);
      return;
    }
    // Short hops are quicker still: 200 ms plus a little per screen, capped.
    var duration = Math.min(MAX_SCROLL_MS, 200 + Math.abs(distance) / window.innerHeight * 40);
    var t0 = null;
    function step(now) {
      if (t0 === null) t0 = now;
      var t = Math.min(1, (now - t0) / duration);
      var eased = 1 - Math.pow(1 - t, 3); // ease-out: fast start, gentle landing
      window.scrollTo({ top: start + distance * eased, behavior: "instant" });
      if (t < 1) requestAnimationFrame(step);
      else flash(target);
    }
    requestAnimationFrame(step);
  }

  // The title reloads the page in the current language, with no #article-N.
  function updateHomeLink(lang) {
    $("#home").href = location.pathname + (lang === DEFAULT_LANG ? "" : "?lang=" + lang);
  }

  var loadToken = 0;
  function load(lang) {
    var token = ++loadToken;
    updateHomeLink(lang);
    var list = $("#articles");
    var status = $("#status");
    list.hidden = true;
    list.textContent = "";
    $("#new-today").hidden = true;
    $("#generated").textContent = "";
    uiLang = lang;
    document.documentElement.lang = lang;
    translate(document);
    $("#today").textContent = formatDate(pacificToday());
    status.textContent = t("loading");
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
            $("#generated").textContent = t("lastUpdated").replace("{time}", new Date(data.generated_at).toLocaleString(uiLang, {
              timeZone: TIME_ZONE, month: "short", day: "numeric", year: "numeric",
              hour: "numeric", minute: "2-digit", timeZoneName: "short"
            }));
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
        renderNew(data, lang, token);
        watchForEmbeds(withPosts);
      })
      .catch(function () {
        if (token !== loadToken) return;
        showError(t("notPublished"));
      });
  }

  $("#today").textContent = formatDate(pacificToday());

  $("#new-today").addEventListener("click", function (e) {
    var link = e.target.closest(".new-item");
    if (!link) return;
    e.preventDefault();
    history.pushState(null, "", link.getAttribute("href"));
    var smooth = !(window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches);
    goToHash(smooth);
  });

  var picker = $("#lang");
  var current = initialLang();
  picker.value = current;
  picker.addEventListener("change", function () {
    var lang = picker.value;
    var url = new URL(location.href);
    if (lang === DEFAULT_LANG) url.searchParams.delete("lang"); else url.searchParams.set("lang", lang);
    url.hash = ""; // a different language starts fresh: no jump to an entry by number
    history.replaceState(null, "", url);
    try { localStorage.setItem(LANG_KEY, lang); } catch (e) { /* not critical */ }
    load(lang);
  });
  load(current);
})();
