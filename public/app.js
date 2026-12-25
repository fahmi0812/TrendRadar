const FOCUS_MARKETS = ["CN", "KR", "JP"];

const state = {
  period: "week",
  periodKey: "",
  platform: "",
  format: "",
  country: "",
  region: "focus",
  topicKey: "",
  meta: null,
  periods: [],
  opportunities: [],
  samples: [],
  posts: [],
};

const $ = (id) => document.getElementById(id);

async function load() {
  const [meta, periods, opportunities, samples, posts] = await Promise.all([
    fetch("data/meta.json").then((r) => r.json()),
    fetch("data/periods.json").then((r) => r.json()),
    fetch("data/opportunities.json").then((r) => r.json()),
    fetch("data/samples.json").then((r) => r.json()),
    fetch("data/posts.json").then((r) => (r.ok ? r.json() : [])),
  ]);
  state.meta = meta;
  state.periods = periods;
  state.opportunities = opportunities;
  state.samples = samples;
  state.posts = Array.isArray(posts) ? posts : [];
  if (!state.posts.length) {
    try {
      const live = await fetch("api/posts").then((r) => (r.ok ? r.json() : null));
      if (live && Array.isArray(live.posts) && live.posts.length) {
        state.posts = live.posts;
      }
    } catch (error) {
      console.warn("live post sample skipped", error);
    }
  }
  fillFilters();
  render();
}

function fillFilters() {
  const platform = $("platform");
  state.meta.platforms.forEach((name) => {
    const option = document.createElement("option");
    option.value = name;
    option.textContent = name;
    platform.appendChild(option);
  });
  const country = $("country");
  state.meta.countries.forEach((row) => {
    const option = document.createElement("option");
    option.value = row.code;
    option.textContent = row.name;
    country.appendChild(option);
  });
  $("stamp").textContent = `${state.meta.counts.observations || 0} observations · updated ${state.meta.generated_at}`;
}

function keysForPeriod() {
  return state.meta.period_keys[state.period] || [];
}

function countryAllowed(code) {
  if (state.country) return code === state.country;
  if (state.region === "focus") return FOCUS_MARKETS.includes(code);
  return true;
}

function matches(row) {
  if (row.period_type && row.period_type !== state.period) return false;
  if (state.periodKey && row.period_key && row.period_key !== state.periodKey) return false;
  if (state.platform && row.platform !== state.platform) return false;
  if (state.format && row.format !== state.format) return false;
  if (!countryAllowed(row.country)) return false;
  return true;
}

function render() {
  const keys = keysForPeriod();
  const select = $("periodKey");
  const previous = state.periodKey;
  select.innerHTML = "";
  keys.forEach((key) => {
    const option = document.createElement("option");
    option.value = key;
    option.textContent = key;
    select.appendChild(option);
  });
  state.periodKey = keys.includes(previous) ? previous : keys[keys.length - 1] || "";
  select.value = state.periodKey;

  const rows = state.periods.filter(matches);
  const grouped = new Map();
  rows.forEach((row) => {
    const current = grouped.get(row.topic_key) || {
      topic_key: row.topic_key,
      topic: row.topic,
      score: 0,
      phase: row.phase,
      platforms: new Set(),
      countries: new Set(),
    };
    current.score += row.score;
    current.platforms.add(row.platform);
    current.countries.add(row.country);
    if (row.score >= (current.best || 0)) {
      current.best = row.score;
      current.phase = row.phase;
      current.topic = row.topic;
    }
    grouped.set(row.topic_key, current);
  });
  const topics = [...grouped.values()].sort((a, b) => b.score - a.score).slice(0, 40);
  if (!state.topicKey || !topics.some((row) => row.topic_key === state.topicKey)) {
    state.topicKey = topics[0] ? topics[0].topic_key : "";
  }
  $("topicCount").textContent = `${topics.length} topics in this view`;
  const list = $("topics");
  list.innerHTML = "";
  topics.forEach((row, index) => {
    const item = document.createElement("li");
    const button = document.createElement("button");
    button.type = "button";
    button.innerHTML = `<strong>${index + 1}. ${escapeHtml(row.topic)}</strong>
      <div class="meta">${[...row.platforms].join(", ")} · ${[...row.countries].join(", ")} · score ${row.score.toFixed(2)}</div>
      <div class="phase ${row.phase}">${row.phase}</div>`;
    button.addEventListener("click", () => {
      state.topicKey = row.topic_key;
      drawChart();
      renderPostSamples();
    });
    item.appendChild(button);
    list.appendChild(item);
  });

  const opps = state.opportunities.filter((row) => {
    if (row.period_type !== state.period || row.period_key !== state.periodKey) return false;
    if (!countryAllowed(row.country)) return false;
    if (state.platform && !row.hot_platforms.includes(state.platform) && !row.quiet_platforms.includes(state.platform)) return false;
    return true;
  }).slice(0, 12);
  const oppList = $("opportunities");
  oppList.innerHTML = "";
  if (!opps.length) {
    oppList.innerHTML = "<li class='meta'>No cross-platform gap in this slice.</li>";
  }
  opps.forEach((row) => {
    const item = document.createElement("li");
    item.innerHTML = `<strong>${escapeHtml(row.topic)}</strong>
      <div class="meta">${row.country} · hot on ${row.hot_platforms.join(", ")}</div>
      <div class="meta">quiet on ${row.quiet_platforms.join(", ")}</div>`;
    oppList.appendChild(item);
  });

  renderSamples();
  renderPostSamples();
  drawChart();
}

function renderSamples() {
  const rows = state.samples.filter((row) => {
    if (state.platform && row.platform !== state.platform) return false;
    if (state.format && row.format !== state.format) return false;
    if (!countryAllowed(row.country)) return false;
    return true;
  });
  fillSampleList($("tops"), rows.filter((row) => row.is_top).slice(0, 8));
  fillSampleList($("unders"), rows.filter((row) => !row.is_top).slice(0, 8));
}

function topicKeyOf(row) {
  return (row.topic_key || String(row.topic || "").toLowerCase().replace(/[^a-z0-9]+/g, " ").trim());
}

function renderPostSamples() {
  let rows = state.posts.filter((row) => {
    if (state.topicKey && topicKeyOf(row) !== state.topicKey) return false;
    if (state.platform && row.platform !== state.platform) return false;
    if (state.format && row.format !== state.format) return false;
    if (!countryAllowed(row.country || "")) return false;
    return true;
  });
  const topic = state.periods.find((row) => row.topic_key === state.topicKey);
  const name = topic ? topic.topic : state.topicKey || "this topic";
  if (!rows.length && state.posts.length) {
    const fallbackKey = topicKeyOf(state.posts[0]);
    rows = state.posts.filter((row) => {
      if (topicKeyOf(row) !== fallbackKey) return false;
      if (state.platform && row.platform !== state.platform) return false;
      if (state.format && row.format !== state.format) return false;
      return true;
    });
    const fallbackName = rows[0] ? rows[0].topic : fallbackKey;
    $("postCaption").textContent = `No samples for ${name} yet; showing ${fallbackName} from this week's public Apify run.`;
  } else {
    $("postCaption").textContent = rows.length
      ? `${name}: hook, duration, format, and posting time versus each account's baseline.`
      : `No public post samples for ${name} yet. Weekly Apify collection fills this panel.`;
  }
  const tops = rows.filter((row) => row.is_top);
  const unders = rows.filter((row) => !row.is_top);
  $("postDiff").textContent = rows.length ? describePostDiff(tops, unders) : "";
  fillPostList($("postTops"), tops);
  fillPostList($("postUnders"), unders);
}

function describePostDiff(tops, unders) {
  if (!tops.length || !unders.length) {
    return tops.length ? "Only above-baseline posts in this slice." : "Only below-baseline posts in this slice.";
  }
  const parts = [];
  const topDur = average(tops.map((row) => Number(row.duration) || 0).filter(Boolean));
  const underDur = average(unders.map((row) => Number(row.duration) || 0).filter(Boolean));
  if (topDur && underDur) {
    parts.push(`Top clips run about ${Math.round(topDur)}s vs ${Math.round(underDur)}s.`);
  }
  const topFmt = common(tops.map((row) => row.format));
  const underFmt = common(unders.map((row) => row.format));
  if (topFmt && underFmt && topFmt !== underFmt) {
    parts.push(`Leaders lean ${topFmt}; weaker posts lean ${underFmt}.`);
  }
  const topHour = average(tops.map(postedHour).filter((value) => value !== null));
  const underHour = average(unders.map(postedHour).filter((value) => value !== null));
  if (topHour !== null && underHour !== null) {
    parts.push(`Typical post time ${formatHour(topHour)} vs ${formatHour(underHour)}.`);
  }
  const topVs = average(tops.map((row) => Number(row.vs_baseline) || 0));
  const underVs = average(unders.map((row) => Number(row.vs_baseline) || 0));
  parts.push(`Engagement vs account baseline ${topVs.toFixed(1)}× vs ${underVs.toFixed(1)}×.`);
  return parts.join(" ");
}

function fillPostList(node, rows) {
  node.innerHTML = "";
  if (!rows.length) {
    node.innerHTML = "<li class='meta'>No posts in this column.</li>";
    return;
  }
  rows.slice(0, 8).forEach((row) => {
    const item = document.createElement("li");
    item.className = "post-card";
    const vs = Number(row.vs_baseline) || 0;
    const vsClass = vs >= 1 ? "up" : "down";
    const duration = row.duration ? `${Math.round(Number(row.duration))}s` : "n/a";
    const posted = row.posted_at ? String(row.posted_at).replace("T", " ").slice(0, 16) : "unknown time";
    const safeUrl = row.source_url && /^https?:\/\//.test(row.source_url) ? row.source_url : "";
    const link = safeUrl ? `<a href="${escapeHtml(safeUrl)}" target="_blank" rel="noopener">open</a>` : "";
    item.innerHTML = `<strong>${escapeHtml(row.platform)} · ${escapeHtml(row.format)}</strong>
      <div class="hook">${escapeHtml(row.hook || row.caption || row.topic)}</div>
      <div class="stat">
        <span>${duration}</span>
        <span>${escapeHtml(posted)}</span>
        <span class="vs ${vsClass}">${vs.toFixed(1)}× baseline</span>
        <span>${Math.round(Number(row.engagement) || 0)} eng</span>
        ${link}
      </div>
      <div class="meta">${escapeHtml(row.author || "unknown")} · ${Math.round(Number(row.likes) || 0)} likes</div>`;
    node.appendChild(item);
  });
}

function average(values) {
  if (!values.length) return null;
  return values.reduce((sum, value) => sum + value, 0) / values.length;
}

function common(values) {
  const counts = {};
  values.filter(Boolean).forEach((value) => {
    counts[value] = (counts[value] || 0) + 1;
  });
  return Object.entries(counts).sort((a, b) => b[1] - a[1])[0]?.[0] || "";
}

function postedHour(row) {
  const stamp = String(row.posted_at || "");
  const match = stamp.match(/T(\d{2})/);
  if (!match) return null;
  return Number(match[1]);
}

function formatHour(value) {
  const hour = Math.round(value) % 24;
  return `${String(hour).padStart(2, "0")}:00`;
}

function fillSampleList(node, rows) {
  node.innerHTML = "";
  if (!rows.length) {
    node.innerHTML = "<li class='meta'>No rows for this filter.</li>";
    return;
  }
  rows.forEach((row) => {
    const item = document.createElement("li");
    const title = row.metrics && row.metrics.title ? row.metrics.title : row.topic;
    const safeUrl = row.source_url && /^https?:\/\//.test(row.source_url) ? row.source_url : "";
    const link = safeUrl ? `<a href="${escapeHtml(safeUrl)}" target="_blank" rel="noopener">source</a>` : "";
    item.innerHTML = `<strong>${escapeHtml(title)}</strong>
      <div class="meta">${row.platform} · ${row.country} · ${row.observed_on} · rank ${row.rank ?? "–"} ${link}</div>`;
    node.appendChild(item);
  });
}

function drawChart() {
  const svg = $("chart");
  svg.innerHTML = "";
  const seriesRows = state.periods.filter((row) => {
    if (row.period_type !== state.period) return false;
    if (row.topic_key !== state.topicKey) return false;
    if (state.platform && row.platform !== state.platform) return false;
    if (state.format && row.format !== state.format) return false;
    if (!countryAllowed(row.country)) return false;
    return true;
  });
  const byKey = new Map();
  seriesRows.forEach((row) => {
    byKey.set(row.period_key, (byKey.get(row.period_key) || 0) + row.score);
  });
  const points = keysForPeriod()
    .map((key) => ({ key, score: byKey.get(key) || 0 }))
    .filter((point) => point.score > 0);
  const topic = seriesRows[0] ? seriesRows[0].topic : "No topic";
  $("chartCaption").textContent = state.topicKey
    ? `${topic} across ${state.period} windows`
    : "Pick a topic to see its score across the selected window.";
  if (!points.length) return;

  const width = 640;
  const height = 220;
  const pad = 28;
  const max = Math.max(...points.map((point) => point.score), 1);
  const coords = points.map((point, index) => {
    const x = pad + (index * (width - pad * 2)) / Math.max(points.length - 1, 1);
    const y = height - pad - (point.score / max) * (height - pad * 2);
    return { ...point, x, y };
  });
  const path = coords.map((point, index) => `${index ? "L" : "M"}${point.x},${point.y}`).join(" ");
  const line = document.createElementNS("http://www.w3.org/2000/svg", "path");
  line.setAttribute("d", path);
  line.setAttribute("fill", "none");
  line.setAttribute("stroke", "#b8431f");
  line.setAttribute("stroke-width", "3");
  svg.appendChild(line);
  coords.forEach((point) => {
    const dot = document.createElementNS("http://www.w3.org/2000/svg", "circle");
    dot.setAttribute("cx", point.x);
    dot.setAttribute("cy", point.y);
    dot.setAttribute("r", point.key === state.periodKey ? 5 : 3);
    dot.setAttribute("fill", "#1d1914");
    svg.appendChild(dot);
  });
  [coords[0], coords[coords.length - 1]].forEach((point) => {
    if (!point) return;
    const label = document.createElementNS("http://www.w3.org/2000/svg", "text");
    label.setAttribute("x", point.x);
    label.setAttribute("y", height - 8);
    label.setAttribute("text-anchor", "middle");
    label.setAttribute("font-size", "11");
    label.setAttribute("fill", "#6d6458");
    label.textContent = point.key;
    svg.appendChild(label);
  });
}

function escapeHtml(value) {
  return String(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

document.querySelectorAll('[aria-label="Review window"] button').forEach((button) => {
  button.addEventListener("click", () => {
    document.querySelectorAll('[aria-label="Review window"] button').forEach((node) => node.classList.remove("active"));
    button.classList.add("active");
    state.period = button.dataset.period;
    state.periodKey = "";
    render();
  });
});
document.querySelectorAll('[aria-label="Focus markets"] button').forEach((button) => {
  button.addEventListener("click", () => {
    document.querySelectorAll('[aria-label="Focus markets"] button').forEach((node) => node.classList.remove("active"));
    button.classList.add("active");
    state.region = button.dataset.region;
    render();
  });
});
$("periodKey").addEventListener("change", (event) => {
  state.periodKey = event.target.value;
  render();
});
["platform", "format", "country"].forEach((id) => {
  $(id).addEventListener("change", (event) => {
    state[id] = event.target.value;
    render();
  });
});

load().catch((error) => {
  $("stamp").textContent = "Could not load dashboard data. Run backfill, then export.";
  console.error(error);
});
