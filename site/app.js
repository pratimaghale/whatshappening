(function () {
  "use strict";

  var DATA_URL = "data/latest.json";
  var $ = function (sel, root) { return (root || document).querySelector(sel); };

  function formatDate(iso, opts) {
    // Parse YYYY-MM-DD as a calendar date (not a UTC instant) so it never shifts a day.
    var parts = String(iso).slice(0, 10).split("-").map(Number);
    var d = new Date(parts[0], parts[1] - 1, parts[2]);
    return d.toLocaleDateString(undefined, opts || { weekday: "long", year: "numeric", month: "long", day: "numeric" });
  }

  function safeUrl(url) {
    try {
      var u = new URL(url);
      return u.protocol === "https:" || u.protocol === "http:" ? u.href : null;
    } catch (e) { return null; }
  }

  function link(url, text) {
    var a = document.createElement("a");
    a.href = url;
    a.target = "_blank";
    a.rel = "noopener noreferrer";
    a.textContent = text;
    return a;
  }

  function hostOf(url) {
    try { return new URL(url).hostname.replace(/^www\./, ""); } catch (e) { return ""; }
  }

  function emptyItem(text, href, label) {
    var li = document.createElement("li");
    li.className = "empty";
    li.append(text);
    if (href) { li.append(" "); li.append(link(href, label)); }
    return li;
  }

  function renderNews(ul, items, article) {
    var valid = (items || []).filter(function (n) { return safeUrl(n.url); });
    if (!valid.length) {
      var s = article.search_links || {};
      ul.append(emptyItem("No news links found.", s.news && safeUrl(s.news), "Search news →"));
      return;
    }
    valid.forEach(function (n) {
      var li = document.createElement("li");
      li.append(link(safeUrl(n.url), n.title || hostOf(n.url)));
      var meta = [n.source || hostOf(n.url), n.date ? formatDate(n.date, { month: "short", day: "numeric", year: "numeric" }) : ""]
        .filter(Boolean).join(" · ");
      if (meta) {
        var span = document.createElement("span");
        span.className = "meta";
        span.textContent = meta;
        li.append(span);
      }
      ul.append(li);
    });
  }

  function renderDiscourse(ul, items, article) {
    var valid = (items || []).filter(function (n) { return safeUrl(n.url); });
    valid.forEach(function (n) {
      var li = document.createElement("li");
      var isReddit = /reddit/i.test(n.platform || "") || /reddit\.com|redd\.it/.test(n.url);
      var chip = document.createElement("span");
      chip.className = "chip " + (isReddit ? "reddit" : "x");
      chip.textContent = isReddit ? "Reddit" : "X";
      li.append(chip, link(safeUrl(n.url), n.title || hostOf(n.url)));
      ul.append(li);
    });
    var s = article.search_links || {};
    var li = document.createElement("li");
    li.className = "empty";
    li.append(valid.length ? "More: " : "No posts found. Browse: ");
    if (s.reddit) li.append(link(s.reddit, "Reddit"));
    if (s.reddit && s.x) li.append(" · ");
    if (s.x) li.append(link(s.x, "X"));
    ul.append(li);
  }

  function renderArticle(tpl, a) {
    var node = tpl.content.firstElementChild.cloneNode(true);
    $(".rank", node).textContent = a.rank;

    var wiki = safeUrl(a.url) || "https://en.wikipedia.org/";
    var title = $(".title", node);
    title.href = wiki;
    title.textContent = a.title;

    $(".description", node).textContent = a.description || "";
    $(".views", node).textContent = typeof a.views === "number" ? a.views.toLocaleString() + " views" : "";

    var img = $(".thumb", node);
    if (a.thumbnail && safeUrl(a.thumbnail.url)) {
      img.src = safeUrl(a.thumbnail.url);
      img.alt = a.title;
      img.addEventListener("error", function () { img.hidden = true; });
    } else {
      img.hidden = true;
    }

    $(".extract", node).textContent = a.extract || "";
    var wl = $(".wiki-link", node);
    wl.href = wiki;
    wl.textContent = wiki;

    $(".summary", node).textContent = a.summary || "A summary isn't available for this article today.";

    renderNews($(".news", node), a.news, a);
    renderDiscourse($(".discourse", node), a.discourse, a);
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
      if (!data || !Array.isArray(data.articles) || !data.articles.length) {
        throw new Error("empty");
      }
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
      data.articles.forEach(function (a) { list.append(renderArticle(tpl, a)); });
      list.hidden = false;
      $("#status").hidden = true;
    })
    .catch(function () {
      showError("Today's list hasn't been published yet. Check back soon.");
    });
})();
