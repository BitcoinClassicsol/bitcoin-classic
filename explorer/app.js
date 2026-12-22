"use strict";

const $ = id => document.getElementById(id);
const fmt = n => n.toLocaleString("en-US");
const date = time => new Date(time * 1000).toISOString().slice(0, 19).replace("T", " ");
const escapeText = value => String(value).replaceAll("&", "&amp;").replaceAll("<", "&lt;")
  .replaceAll(">", "&gt;").replaceAll('"', "&quot;").replaceAll("'", "&#39;");
const idRegex = /^[0-9a-f]{64}$/i;
const route = () => location.hash.slice(2).split("/");
const latest = () => !route()[0];
const back = '<a href="#/" class="back">← Recent blocks</a>';
const copyIcon = '<svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.5" aria-hidden="true"><rect x="7" y="7" width="10" height="11" rx="2"/><path d="M13 5V4a2 2 0 0 0-2-2H5a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2"/></svg>';
let tip = "", version = 0, online = false, timer, displayedTip = "";
const heading = (title, label = "") => `<div class="toolbar"><h2>${title}</h2><span class="muted">${label}</span></div>`;
const panel = html => `<div class="panel">${html}</div>`;
const link = (href, label) => `<a href="#/${href}">${label}</a>`;
const pager = links => `<nav class="pager" aria-label="Pagination">${links.join("")}</nav>`;
const facts = rows => panel('<dl class="facts">' + rows.map(([key, value]) =>
  `<div><dt>${key}</dt><dd>${value}</dd></div>`).join("") + '</dl>');
const entry = (label, value) => `<div class="listrow"><div class="item-label">${label}</div><div>${value}</div></div>`;
const hashLink = (value, href, shorten = false) => {
  const safe = escapeText(value);
  const text = shorten ? safe.slice(0, 14) + "…" + safe.slice(-12) : safe;
  return `<div class="hashwrap">${href ? link(href, text) : "<span>" + text + "</span>"}
    <button class="copy" data-copy="${safe}" type="button" title="Copy" aria-label="Copy ${safe}">${copyIcon}</button></div>`;
};

async function api(path) {
  const response = await fetch("/api/" + path, {cache: "no-store"});
  const data = await response.json();
  if (!response.ok) {
    const error = new Error(data.error || "Request failed.");
    error.status = response.status;
    throw error;
  }
  return data;
}

async function refreshStatus() {
  try {
    const info = await api("status");
    $("status").textContent = info.syncing ? "Node syncing" : "Node connected";
    $("lamp").className = "live";
    for (const key of ["peers", "mempool"]) $(key).textContent = fmt(info[key]);
    $("tip").textContent = fmt(info.height);
    $("warning").hidden = true;
    tip = info.hash;
    const recovered = !online;
    online = true;
    if (recovered || (latest() && tip !== displayedTip)) await render(false);
  } catch (error) {
    online = false;
    ++version;
    $("status").textContent = "Node unavailable";
    $("lamp").className = "";
    $("warning").textContent = error.message + " Retrying automatically.";
    $("warning").hidden = false;
    for (const id of ["peers", "mempool", "tip"]) $(id).textContent = "—";
    $("view").replaceChildren();
  }
}

function blocks(data, before) {
  const rows = data.blocks;
  if (!rows.length) return back + '<p class="message">No earlier blocks.</p>';
  const links = [];
  const first = rows[0].height, last = rows.at(-1).height;
  if (first < data.tip) {
    links.push(link("", "Latest"), link(first + 10 >= data.tip ? "" : "before/" + (first + 11), "← Newer"));
  }
  if (last > 0) links.push(link("before/" + last, "Older →"));
  return heading(before ? "Blocks" : "Recent blocks", before ? link("", "Back to latest") : "Refreshes every 10s") +
    panel(`<table class="rows">
      <thead><tr><th>Height</th><th class="hashcol">Block hash</th><th>Time (UTC)</th><th>Txs</th></tr></thead>
      <tbody>${rows.map(row => `<tr><td>${link("block/" + row.hash, fmt(row.height))}</td>
        <td class="hashcol">${hashLink(row.hash, "block/" + row.hash, true)}</td>
        <td>${date(row.time)}</td><td>${fmt(row.nTx)}</td></tr>`).join("")}</tbody></table>`) +
    pager(links);
}

function blockPage(b, page) {
  const navigation = [];
  if (b.previousblockhash) navigation.push(link("block/" + b.previousblockhash, "← Previous block"));
  if (b.nextblockhash) navigation.push(link("block/" + b.nextblockhash, "Next block →"));
  const start = Math.max(0, Math.min(page, Math.ceil(b.nTx / 25) - 1)) * 25;
  const txLinks = [];
  if (start > 0) txLinks.push(link(`block/${b.hash}/${start / 25 - 1}`, "← Previous"));
  if (start + 25 < b.nTx) txLinks.push(link(`block/${b.hash}/${start / 25 + 1}`, "Next →"));
  return back + heading("Block " + fmt(b.height), b.height ? date(b.time) + " UTC" : "Genesis block") +
    facts([["Block hash", hashLink(b.hash)], ["Confirmations", b.confirmations < 0 ? "Off the active chain" : fmt(b.confirmations)],
      ["Timestamp (UTC)", date(b.time)], ["Size", fmt(b.size) + " bytes"], ["Merkle root", hashLink(b.merkleroot)],
      ["Nonce", fmt(b.nonce)], ["Bits", escapeText(b.bits)]]) +
    pager(navigation) +
    `<h3>Transactions (${fmt(b.nTx)})</h3>` +
    panel(b.tx.slice(start, start + 25).map((tx, i) =>
      entry(start + i === 0 ? "Coinbase" : "Tx " + fmt(start + i + 1), hashLink(tx, "tx/" + tx + "/" + b.hash))).join("")) +
    pager(txLinks);
}

function txPage(tx) {
  const confirmed = tx.blockhash && tx.confirmations > 0;
  const details = [["Transaction ID", hashLink(tx.txid)]];
  if (tx.blockhash) details.push(["Block", hashLink(tx.blockhash, "block/" + tx.blockhash)]);
  if (tx.blocktime) details.push(["Timestamp (UTC)", date(tx.blocktime)]);
  details.push(["Confirmations", fmt(tx.confirmations || 0)], ["Size", fmt(tx.size) + " bytes"],
    ["Virtual size", fmt(tx.vsize) + " vB"], ["Version", fmt(tx.version)], ["Lock time", fmt(tx.locktime)]);
  const state = confirmed ? "Confirmed" : tx.blockhash ? "Off the active chain" : "Unconfirmed";
  return (tx.blockhash ? link("block/" + tx.blockhash, "← Containing block") : back) + heading("Transaction", state) +
    facts(details) +
    `<h3>Inputs (${fmt(tx.inputs.length)})</h3>` +
    panel(tx.inputs.map((item, i) => item.coinbase ? entry("Coinbase", "Block reward transaction") :
      entry(`Input ${i} · Output ${item.vout}`, hashLink(item.txid, "tx/" + item.txid))).join("")) +
    `<h3>Outputs (${fmt(tx.outputs.length)})</h3>` +
    panel(tx.outputs.map(item => entry("Output " + item.n,
      `<span class="amount">${escapeText(item.value)} tBC</span> · ${escapeText(item.type)}` +
      (item.address ? hashLink(item.address) : ""))).join(""));
}

async function render(navigate) {
  const current = ++version, currentTip = tip;
  const [type, value = "", aux = ""] = route();
  let html = "";
  if (navigate) $("view").innerHTML = '<p class="muted">Reading the local node…</p>';
  try {
    if (type === "" || (type === "before" && /^\d{1,10}$/.test(value))) {
      html = blocks(await api(type ? "blocks?before=" + value : "blocks"), type);
    } else if ((type === "block" || type === "find") && (/^\d{1,10}$/.test(value) || idRegex.test(value))) {
      try {
        html = blockPage(await api("block/" + value), /^\d{1,8}$/.test(aux) ? Number(aux) : 0);
      } catch (error) {
        if (error.status !== 404 || type !== "find" || !idRegex.test(value)) throw error;
        html = txPage(await api("tx/" + value));
      }
    } else if (type === "tx" && idRegex.test(value) && (!aux || idRegex.test(aux))) {
      html = txPage(await api("tx/" + value + (aux ? "?block=" + aux : "")));
    } else {
      throw new Error("Enter a block height, 64-character block hash or transaction ID.");
    }
    if (current === version && latest()) displayedTip = currentTip;
  } catch (error) {
    html = back + `<p role="alert" class="message">${escapeText(error.message)}</p>`;
    if (latest()) displayedTip = "";
  }
  if (current !== version) return;
  $("view").innerHTML = html;
  if (navigate) $("view").focus({preventScroll: true});
}

$("search").addEventListener("submit", event => {
  event.preventDefault();
  const value = $("query").value.trim();
  const target = "#/find/" + encodeURIComponent(value);
  if (location.hash === target) render(true);
  else location.hash = target;
});
$("view").addEventListener("click", async event => {
  const copy = event.target.closest("[data-copy]");
  if (!copy) return;
  try {
    await navigator.clipboard.writeText(copy.dataset.copy);
    $("toast").textContent = "Copied to clipboard";
  } catch {
    $("toast").textContent = "Clipboard access unavailable";
  }
  clearTimeout(timer);
  timer = setTimeout(() => $("toast").textContent = "", 2200);
});
window.addEventListener("hashchange", () => {
  if (window.scrollY > $("view").offsetTop || (!latest() && window.innerWidth < 620)) {
    window.scrollTo(0, latest() ? 0 : $("view").offsetTop - 16);
  }
  if (!route()[0]) $("query").value = "";
  render(true);
});
const mobile = matchMedia("(max-width: 620px)");
const setHint = () => $("query").placeholder = mobile.matches ? "Height, hash or tx ID" : "Search by block height, hash or transaction ID";
mobile.addEventListener("change", setHint);
setHint();
async function tick() {
  if (!document.hidden) await refreshStatus();
  setTimeout(tick, 10000);
}
tick();
