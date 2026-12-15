/* Renders data/feed.json into News and Drops.
   The scheduled update writes that file. This script does not change
   decks, rules, or the playtester. If the file is missing, the baked
   HTML stays as it is. */
(function () {
  function esc(value) {
    return String(value == null ? "" : value).replace(/[&<>"']/g, function (ch) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch];
    });
  }

  function linksHtml(links) {
    return (links || []).map(function (link) {
      return '<a href="' + esc(link.url) + '" target="_blank" rel="noopener">' + esc(link.label) + "</a>";
    }).join(" · ");
  }

  function dateLine(item) {
    if (item.date_label) return item.date_label;
    var published = item.published || "";
    var match = /^(\d{4})-(\d{2})-(\d{2})/.exec(published);
    var months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
    if (!match) return item.source || "";
    return months[+match[2] - 1] + " " + (+match[3]) + ", " + match[1] + (item.source ? " · " + item.source : "");
  }

  function longStamp(iso) {
    var match = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso || "");
    var months = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
    if (!match) return "";
    return months[+match[2] - 1] + " " + (+match[3]) + ", " + match[1];
  }

  function monthDate(text) {
    var months = {
      january: 1, february: 2, march: 3, april: 4, may: 5, june: 6,
      july: 7, august: 8, september: 9, october: 10, november: 11, december: 12
    };
    var match = /(January|February|March|April|May|June|July|August|September|October|November|December)\s+(\d{1,2}),\s+(\d{4})/i.exec(text || "");
    if (!match) return "";
    var monthNum = months[match[1].toLowerCase()];
    var month = (monthNum < 10 ? "0" : "") + monthNum;
    var day = (+match[2] < 10 ? "0" : "") + (+match[2]);
    return match[3] + "-" + month + "-" + day;
  }

  function render(feed) {
    var grid = document.getElementById("dailyNews");
    if (grid && feed.news) {
      var have = {};
      grid.querySelectorAll("a[href]").forEach(function (anchor) { have[anchor.href] = true; });
      var html = [];
      feed.news.forEach(function (item) {
        if (!item.url || have[item.url] || grid.querySelector('[data-feed-url="' + item.url.replace(/"/g, "") + '"]')) return;
        have[item.url] = true;
        html.push(
          '<article class="news-card" data-feed-url="' + esc(item.url) + '">' +
            '<div class="news-date">' + esc(dateLine(item)) + "</div>" +
            "<h3>" + esc(item.title) + "</h3>" +
            "<p>" + esc(item.summary) + "</p>" +
            '<p class="small">' + linksHtml(item.links) + "</p>" +
          "</article>"
        );
      });
      if (html.length) {
        var holder = document.createElement("template");
        holder.innerHTML = html.join("");
        var pinned = grid.querySelectorAll('article[data-pinned="true"]');
        var anchor = pinned.length ? pinned[pinned.length - 1].nextSibling : grid.querySelector("article");
        grid.insertBefore(holder.content, anchor);
      }
    }

    var dates = document.querySelector("#view-home ul.dates");
    if (dates && feed.home_dates) {
      var blob = dates.textContent.toLowerCase();
      var rows = feed.home_dates.filter(function (row) {
        return row.name && blob.indexOf(row.name.toLowerCase()) === -1;
      });
      for (var i = rows.length - 1; i >= 0; i--) {
        var row = rows[i];
        var li = document.createElement("li");
        li.innerHTML = "<b>" + esc(row.label) + "</b><span>" + esc(row.text) + " " +
          '<a href="' + esc(row.url) + '" target="_blank" rel="noopener">' + esc(row.link_label) + "</a></span>";
        dates.insertBefore(li, dates.firstChild);
      }
    }

    var timeline = document.querySelector("#view-releases .timeline");
    if (timeline && feed.drops) {
      feed.drops.forEach(function (drop) {
        var longDate = longStamp(drop.date);
        var blocks = timeline.querySelectorAll(".tl");
        var unnamed = null;
        var named = null;
        blocks.forEach(function (block) {
          var text = block.textContent;
          if (drop.name && text.toLowerCase().indexOf(drop.name.toLowerCase()) !== -1) named = block;
          if (!named && /unannounced/i.test(text) && longDate && text.indexOf(longDate) !== -1) unnamed = block;
        });
        if (unnamed) {
          var heading = unnamed.querySelector("h3");
          var copy = unnamed.querySelector("p");
          if (heading) heading.textContent = drop.name;
          if (copy) copy.innerHTML = "<b>Releases " + esc(longDate) + ".</b> " + esc(drop.summary) + " " + linksHtml(drop.links);
          unnamed.setAttribute("data-feed-url", drop.url);
        } else if (named) {
          var missing = (drop.links || []).filter(function (link) {
            return named.textContent.indexOf(link.label) === -1 && named.innerHTML.indexOf(link.url) === -1;
          });
          if (missing.length) {
            var paragraph = named.querySelector("p");
            if (paragraph) paragraph.insertAdjacentHTML("beforeend", " " + linksHtml(missing));
          }
        } else {
          var node = document.createElement("div");
          node.className = "tl";
          node.setAttribute("data-feed-url", drop.url);
          node.innerHTML =
            '<h3 style="margin:0">' + esc(drop.name) + (drop.kind === "secret-lair" ? ' <span class="pill">Secret Lair</span>' : "") + "</h3>" +
            '<p style="margin:2px 0"><b>' + esc(longDate) + ".</b> " + esc(drop.summary) + " " + linksHtml(drop.links) + "</p>";
          var placed = false;
          timeline.querySelectorAll(".tl").forEach(function (block) {
            if (placed) return;
            var existing = monthDate(block.textContent);
            if (existing && drop.date && existing > drop.date) {
              timeline.insertBefore(node, block);
              placed = true;
            }
          });
          if (!placed) timeline.appendChild(node);
        }
      });

      timeline.querySelectorAll(".tl").forEach(function (block) {
        block.classList.remove("next");
        block.querySelectorAll(".pill").forEach(function (pill) {
          if (pill.textContent.trim() === "NEXT UP") pill.remove();
        });
      });
      var highlight = null;
      feed.drops.forEach(function (drop) {
        if (!drop.highlight || highlight) return;
        timeline.querySelectorAll(".tl").forEach(function (block) {
          if (!highlight && block.textContent.toLowerCase().indexOf(drop.name.toLowerCase()) !== -1) highlight = block;
        });
      });
      if (highlight) {
        highlight.classList.add("next");
        var title = highlight.querySelector("h3");
        if (title) title.insertAdjacentHTML("beforeend", ' <span class="pill">NEXT UP</span>');
      }
    }

    var note = document.querySelector("#view-releases > p.muted");
    if (note && feed.drops_note) note.textContent = feed.drops_note;

    var stamp = "";
    try {
      stamp = new Date(feed.generated_at).toLocaleDateString("en-US", {
        timeZone: "America/Los_Angeles", month: "long", day: "numeric", year: "numeric"
      });
    } catch (e) { stamp = longStamp(feed.generated_at); }
    var pinnedDate = document.querySelector('#dailyNews article[data-pinned="true"] .news-date');
    var pinnedStamp = pinnedDate ? pinnedDate.textContent : "";
    var pinnedMatch = /(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\s+(\d{1,2}),\s+(\d{4})/.exec(pinnedStamp);
    if (pinnedMatch) {
      var monthNames = {Jan:"January",Feb:"February",Mar:"March",Apr:"April",May:"May",Jun:"June",Jul:"July",Aug:"August",Sep:"September",Oct:"October",Nov:"November",Dec:"December"};
      var pinnedLong = monthNames[pinnedMatch[1]] + " " + (+pinnedMatch[2]) + ", " + pinnedMatch[3];
      if (!stamp || new Date(pinnedLong) > new Date(stamp)) stamp = pinnedLong;
    }
    var pinnedDate = document.querySelector('#dailyNews article[data-pinned="true"] .news-date');
    var pinnedStamp = pinnedDate ? pinnedDate.textContent : "";
    var pinnedMatch = /(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\s+(\d{1,2}),\s+(\d{4})/.exec(pinnedStamp);
    if (pinnedMatch) {
      var monthNames = {Jan:"January",Feb:"February",Mar:"March",Apr:"April",May:"May",Jun:"June",Jul:"July",Aug:"August",Sep:"September",Oct:"October",Nov:"November",Dec:"December"};
      var pinnedLong = monthNames[pinnedMatch[1]] + " " + (+pinnedMatch[2]) + ", " + pinnedMatch[3];
      if (!stamp || new Date(pinnedLong) > new Date(stamp)) stamp = pinnedLong;
    }
    if (stamp) {
      var kicker = document.querySelector("#view-home .kicker");
      if (kicker) kicker.textContent = "Updated " + stamp;
      var lede = document.querySelector("#view-home .section-head .lede");
      if (lede) lede.textContent = "Updated " + stamp + " from Wizards, Secret Lair, Scryfall, and creator feeds.";
    }
  }

  function start() {
    fetch("data/feed.json", { cache: "no-cache" })
      .then(function (response) { if (!response.ok) throw new Error("feed"); return response.json(); })
      .then(render)
      .catch(function () {});
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
})();
