/* ============================================================
   Craxxus UI — behavior
   ============================================================ */

const API = "";

const $ = (id) => document.getElementById(id);
const messagesEl = $("messages");
const inputEl = $("input");
const sendBtn = $("btn-send");
const stopBtn = $("btn-stop");
const attachBtn = $("btn-attach");
const fileInput = $("file-input");
const chatListEl = $("chat-list");
const searchInput = $("search-input");
const searchResultsEl = $("search-results");
const statusDot = $("status-dot");
const statusText = $("status-text");
const chatTitleEl = $("chat-title");
const appEl = $("app");
const dropOverlay = $("drop-overlay");
const attachmentsEl = $("attachments");
const scrollBottomBtn = $("scroll-bottom");
const modeStatus = $("mode-status");
const modeChooser = $("mode-chooser");
const modeCards = $("mode-cards");
const dataGenerationHint = $("data-generation-hint");

const MODE_KEY = "craxxus.chat.modes"; // legacy key retained only for migration; server is authoritative.
let modeCatalog = [];
let chatMode = null;

function activeMode() { return chatMode || "general"; }
function renderModeState() {
  const locked = !!chatMode;
  if (modeStatus) modeStatus.textContent = locked ? `Mode · ${modeCatalog.find(m => m.id === chatMode)?.label || chatMode}` : "Choose mode";
  if (modeChooser) modeChooser.classList.toggle("hidden", locked || !currentChatId);
  const isData = activeMode() === "data_generation";
  if (dataGenerationHint) dataGenerationHint.classList.toggle("hidden", !isData);
  if (inputEl) inputEl.placeholder = isData ? "Template, topic, evaluation, or generation request…" : "Message Craxxus…";
}
async function loadModes() {
  try {
    const r = await fetch(`${API}/modes`);
    const data = await r.json();
    modeCatalog = data.modes || [];
    if (modeCards) {
      modeCards.innerHTML = modeCatalog.map(m => `<button class="mode-card" data-mode="${escapeHtml(m.id)}"><strong>${escapeHtml(m.label)}</strong><span>${escapeHtml(m.description)}</span></button>`).join("");
      modeCards.querySelectorAll(".mode-card").forEach(btn => btn.addEventListener("click", () => chooseMode(btn.dataset.mode)));
    }
  } catch {}
}
async function chooseMode(mode) {
  if (!currentChatId || chatMode || busy) return;
  try {
    const r = await fetch(`${API}/chats/${encodeURIComponent(currentChatId)}/mode`, {method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify({mode})});
    const data = await r.json();
    if (!r.ok) throw new Error(data.error || "mode is locked");
    chatMode = data.mode;
    renderModeState();
  } catch (e) { alert(String(e.message || e)); }
}
function setMode(mode) { chatMode = mode || null; renderModeState(); }

const tplAssistant = $("tpl-assistant");
const tplUser = $("tpl-user");
const tplChatItem = $("tpl-chat-item");
const tplAttachment = $("tpl-attachment");
const tplSearchHit = $("tpl-search-hit");

let currentChatId = null;
let busy = false;
let activeController = null;
let activeStreamId = null;
let pendingAttachments = [];
let cachedTurns = [];
let routeChip = null;

marked.setOptions({ breaks: true, gfm: true });

const FILE_RE = /([A-Za-z]:\\[^\s"'`]+|\/[\w\-./]+\.(?:png|jpg|jpeg|gif|svg|webp|pdf|txt|md|py|js|json|csv|xlsx?|docx?|zip|tar|gz|log))/g;
const TOOL_FILE_KEYS = ["path", "png", "svg", "file", "out", "dst", "save_to",
                        "extracted_to", "run_dir"];

/* ============================================================
   utils
   ============================================================ */

function escapeHtml(s) {
  return String(s).replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[c]));
}

function escapeRegExp(s) {
  return s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

function formatBytes(n) {
  if (!n && n !== 0) return "";
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  if (n < 1024 * 1024 * 1024) return `${(n / 1024 / 1024).toFixed(1)} MB`;
  return `${(n / 1024 / 1024 / 1024).toFixed(2)} GB`;
}

function formatTime(ts) {
  if (!ts) return "";
  const d = new Date(ts * 1000);
  return d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

function icon(id, cls = "icon") {
  return `<svg class="${cls}"><use href="#${id}"/></svg>`;
}

function isNearBottom() {
  return messagesEl.scrollHeight - messagesEl.scrollTop - messagesEl.clientHeight < 120;
}

function scrollToBottom(force = false) {
  if (force || isNearBottom()) {
    messagesEl.scrollTop = messagesEl.scrollHeight;
    scrollBottomBtn.classList.add("hidden");
  }
}

function updateScrollBtn() {
  if (isNearBottom()) {
    scrollBottomBtn.classList.add("hidden");
  } else {
    scrollBottomBtn.classList.remove("hidden");
  }
}

function setBusy(b, label = null) {
  busy = b;
  sendBtn.classList.toggle("hidden", b);
  stopBtn.classList.toggle("hidden", !b);
  statusDot.classList.toggle("busy", b);
  statusText.textContent = b ? (label || "thinking") : "idle";
}

function setActivity(label) { statusText.textContent = label || (busy ? "thinking" : "idle"); }

async function copyText(text, buttonEl, label = "Copied") {
  try {
    await navigator.clipboard.writeText(text);
    if (buttonEl) {
      const original = buttonEl.innerHTML;
      buttonEl.classList.add("copied");
      buttonEl.innerHTML = `${icon("i-check")}<span>${label}</span>`;
      setTimeout(() => {
        buttonEl.classList.remove("copied");
        buttonEl.innerHTML = original;
      }, 1400);
    }
  } catch (e) {
    console.warn("copy failed", e);
  }
}

/* ============================================================
   markdown rendering
   ============================================================ */

const LANG_ALIASES = { js:"javascript", jsx:"javascript", mjs:"javascript", cjs:"javascript", ts:"typescript", py:"python", sh:"bash", shell:"bash", yml:"yaml", md:"markdown", htm:"html", xhtml:"html" };
const LANG_LABELS = { javascript:"JavaScript", typescript:"TypeScript", python:"Python", html:"HTML", css:"CSS", svg:"SVG", json:"JSON", bash:"Bash", sql:"SQL", yaml:"YAML", markdown:"Markdown", xml:"XML", text:"Text" };
function normalizeLang(lang) { const x=String(lang||"").toLowerCase().trim(); return LANG_ALIASES[x]||x||"text"; }
function langLabel(lang) { const n=normalizeLang(lang); return LANG_LABELS[n] || n.charAt(0).toUpperCase()+n.slice(1); }
function guessLangFromCode(code) {
  const s=code.trim();
  if (/^<svg[\s>]/i.test(s) || /<svg[\s>]/i.test(s)) return "svg";
  if (/^<!doctype\s+html/i.test(s) || /^<html[\s>]/i.test(s) || /^<(head|body|div|section|main|button|style|script)[\s>]/i.test(s)) return "html";
  if (/^\s*(def |import |from |class |print\(|if __name__|async def )/m.test(s)) return "python";
  if (/^\s*(function\b|const |let |var |=>|import\s+[{*]|export\s+)/m.test(s)) return "javascript";
  if (/^\s*[{[]/.test(s) && /:\s*["'\d[{]/.test(s)) return "json";
  if (/^\s*(SELECT|INSERT|UPDATE|DELETE|CREATE\s+TABLE|ALTER\s+TABLE)\b/i.test(s)) return "sql";
  if (/^\s*(#!\/.*\b(?:bash|sh)\b|echo |cd |ls |mkdir |rm )/m.test(s)) return "bash";
  if (/^\s*<\?xml/i.test(s)) return "xml";
  if (/^---\n/.test(s)) return "yaml";
  if (/^\s*[.#]?[\w-]+\s*\{[^}]*\}/s.test(s) && /:\s*[^;]+;/.test(s)) return "css";
  return "text";
}
function codeCapabilities(lang) { const n=normalizeLang(lang); return {run:["python","javascript"].includes(n), preview:["html","svg"].includes(n)}; }
function codePreviewSrcdoc(lang, code, id) {
  const n=normalizeLang(lang);
  if(n==="svg") return `<!doctype html><html><body style="margin:0;padding:20px;background:#fff">${code}</body></html>`;
  if(n==="html") return code;
  if(n==="javascript") { const safe=code.replace(/<\/script/gi,"<\\/script"); return `<!doctype html><html><body style="font-family:system-ui;padding:16px"><pre id="out"></pre><script>const out=document.getElementById('out');const log=(...a)=>{out.textContent+=a.map(x=>typeof x==='object'?JSON.stringify(x):String(x)).join(' ')+'\n';};console.log=log;console.error=log;try{${safe}}catch(e){log(e&&e.stack||e)}window.parent.postMessage({type:'craxxus-js-output',id:${JSON.stringify(id)},text:out.textContent},'*');</script></body></html>`; }
  return "";
}
function showCodeBlockPreview(wrapper, lang, codeEl) {
  const old=wrapper.querySelector(".code-preview"); if(old){old.remove();return;}
  const preview=document.createElement("div"); preview.className="code-preview";
  if(normalizeLang(lang)==="svg") preview.innerHTML=codeEl.textContent;
  else { const frame=document.createElement("iframe"); frame.className="code-preview-frame"; frame.setAttribute("sandbox","allow-scripts"); frame.srcdoc=codePreviewSrcdoc(lang,codeEl.textContent,Math.random().toString(36).slice(2)); preview.appendChild(frame); }
  wrapper.appendChild(preview);
}
async function runCodeBlock(wrapper, lang, codeEl) {
  const n=normalizeLang(lang); let out=wrapper.querySelector(".code-output"); if(!out){out=document.createElement("pre");out.className="code-output";wrapper.appendChild(out);} out.textContent="Running…"; out.classList.remove("error");
  if(n==="python") { let stdin=""; if(/\binput\s*\(/.test(codeEl.textContent)) stdin=window.prompt("Standard input (optional)","")||""; try{const r=await fetch(`${API}/api/code/run`,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({language:n,code:codeEl.textContent,stdin})});const d=await r.json();out.textContent=[d.stdout,d.stderr,d.error].filter(Boolean).join("\n")||(d.ok?"(no output)":"Run failed");out.classList.toggle("error",!d.ok);}catch(e){out.textContent=String(e);out.classList.add("error");} return; }
  if(n==="javascript"){const frame=document.createElement("iframe");frame.className="code-run-frame";frame.setAttribute("sandbox","allow-scripts");const id=Math.random().toString(36).slice(2);frame.dataset.runId=id;frame.srcdoc=codePreviewSrcdoc(n,codeEl.textContent,id);wrapper.appendChild(frame);out.textContent="Running in sandbox…";}
}
function editCodeBlock(wrapper, codeEl) {
  const editor=document.createElement("textarea"); editor.className="code-editor"; editor.value=codeEl.textContent;
  const actions=document.createElement("div"); actions.className="code-editor-actions"; actions.innerHTML='<button type="button" class="save-edit">Apply</button><button type="button" class="cancel-edit">Cancel</button>';
  wrapper.querySelector("pre").replaceWith(editor); wrapper.appendChild(actions); editor.focus();
  const restore=()=>{const pre=document.createElement("pre");pre.appendChild(codeEl);editor.replaceWith(pre);actions.remove();};
  actions.querySelector(".save-edit").onclick=()=>{codeEl.textContent=editor.value;restore();try{hljs.highlightElement(codeEl);}catch{}}; actions.querySelector(".cancel-edit").onclick=restore;
}
function renderMarkdown(text) {
  const tmp=document.createElement("div"); tmp.innerHTML=marked.parse(text||"");
  tmp.querySelectorAll("pre > code").forEach(codeEl=>{
    const pre=codeEl.parentElement; let lang=normalizeLang((codeEl.className.match(/language-([\w-]+)/)||[])[1]); if(!lang||lang==="text")lang=guessLangFromCode(codeEl.textContent||""); codeEl.className=`language-${lang}`;
    const wrapper=document.createElement("div");wrapper.className="code-block";wrapper.dataset.language=lang;
    const header=document.createElement("header");const caps=codeCapabilities(lang);const actions=document.createElement("div");actions.className="code-actions";
    actions.innerHTML=`${caps.preview?'<button class="code-preview-toggle" type="button">Preview</button>':''}${caps.run?'<button class="run-code" type="button">▶ Run</button>':''}<button class="edit-code" type="button">Edit</button><button class="copy-code" type="button">${icon("i-copy")}<span>Copy</span></button>`;
    header.innerHTML=`<span class="lang">${escapeHtml(langLabel(lang))}</span>`;header.appendChild(actions);pre.parentNode.insertBefore(wrapper,pre);wrapper.appendChild(header);wrapper.appendChild(pre);
    try{if(window.hljs)hljs.highlightElement(codeEl);}catch{}
  }); return tmp.innerHTML;
}

function wireCodeBlocks(container) {
  if (!container) return;
  container.querySelectorAll(".code-block").forEach(wrapper => {
    if (wrapper.dataset.wired === "1") return;
    wrapper.dataset.wired = "1";
    const codeEl = wrapper.querySelector("pre > code");
    if (!codeEl) return;
    const lang = normalizeLang(wrapper.dataset.language || (codeEl.className.match(/language-([\w-]+)/)||[])[1]);
    wrapper.querySelector(".copy-code")?.addEventListener("click", e => copyText(codeEl.textContent, e.currentTarget));
    wrapper.querySelector(".edit-code")?.addEventListener("click", () => editCodeBlock(wrapper, codeEl));
    wrapper.querySelector(".code-preview-toggle")?.addEventListener("click", () => showCodeBlockPreview(wrapper, lang, codeEl));
    wrapper.querySelector(".run-code")?.addEventListener("click", () => runCodeBlock(wrapper, lang, codeEl));
  });
}
window.addEventListener("message",event=>{const d=event.data||{};if(d.type!=="craxxus-js-output")return;const frame=[...document.querySelectorAll("iframe.code-run-frame")].find(f=>f.dataset.runId===d.id);if(!frame)return;const out=frame.parentElement.querySelector(".code-output");if(out)out.textContent=d.text||"(no output)";});

/* ============================================================
   messages
   ============================================================ */

function addUserMessage(text, ts, idx) {
  const node = tplUser.content.firstElementChild.cloneNode(true);
  node.querySelector(".body").textContent = text;
  node.querySelector(".ts").textContent = formatTime(ts);
  if (idx !== undefined) node.dataset.idx = idx;

  node.querySelector(".act.copy").addEventListener("click", (e) => {
    copyText(text, e.currentTarget);
  });

  node.querySelector(".act.edit").addEventListener("click", () => {
    inputEl.value = text;
    autoResize();
    inputEl.focus();
    if (idx !== undefined) {
      editIndexPending = idx;
      hint("Editing message — press Enter to resend, Esc to cancel");
    }
  });

  node.querySelector(".act.del").addEventListener("click", () => {
    if (idx === undefined) return;
    deleteMessageAtIndex(idx);
  });

  messagesEl.appendChild(node);
  scrollToBottom(true);
  return node;
}

function addAssistantMessage(ts, idx) {
  const node = tplAssistant.content.firstElementChild.cloneNode(true);
  node.querySelector(".ts").textContent = formatTime(ts);
  if (idx !== undefined) node.dataset.idx = idx;

  const thought = node.querySelector(".thought");
  const thoughtHead = node.querySelector(".thought-head");
  const thoughtLabel = node.querySelector(".thought-label");
  const thoughtMeta = node.querySelector(".thought-meta");
  const thoughtBody = node.querySelector(".thought-body");
  const thoughtProgress = node.querySelector(".thought-progress");
  const spinnerIcon = node.querySelector(".spinner-icon");
  const body = node.querySelector(".body");
  const artifacts = node.querySelector(".artifacts");

  thoughtHead.addEventListener("click", () => {
    thought.classList.toggle("open");
  });

  node.querySelector(".act.copy").addEventListener("click", (e) => {
    copyText(body.innerText, e.currentTarget);
  });

  node.querySelector(".act.retry").addEventListener("click", () => {
    retryLast();
  });

  node.querySelector(".act.del").addEventListener("click", () => {
    if (idx === undefined) return;
    deleteMessageAtIndex(idx);
  });

  messagesEl.appendChild(node);
  scrollToBottom(true);

  return {
    node, thought, thoughtLabel, thoughtMeta, thoughtBody, thoughtProgress, spinnerIcon,
    body, artifacts,
    text: "",
    toolCount: 0,
    toolNames: new Set(),
    sawPlan: false,
    userAskedFirst: false,
    workPhases: [],
    workMode: "general",
    workPhases: [],
    workMode: "general",
  };
}

/* ============================================================
   thought box helpers
   ============================================================ */

function thoughtStep(label, content, opts = {}) {
  const div = document.createElement("div");
  div.className = "thought-step";
  const why = opts.why ? `<span class="why">${escapeHtml(opts.why)}</span>` : "";
  const labelIcon = opts.icon ? icon(opts.icon) : "";
  div.innerHTML = `
    <div class="label">${labelIcon}${escapeHtml(label)}${why}</div>
    ${content ? `<pre>${escapeHtml(content)}</pre>` : ""}
  `;
  return div;
}

function appendThought(a, stepEl) {
  a.thoughtBody.appendChild(stepEl);
  a.thought.hidden = false;
  a.spinnerIcon.classList.remove("hidden");
}

function renderWorkProgress(a) {
  if (!a.thoughtProgress) return;
  if (!a.workPhases.length) { a.thoughtProgress.innerHTML = ""; return; }
  a.thoughtProgress.innerHTML = a.workPhases.map(p => {
    const iconName = p.state === "done" ? "i-check" : p.state === "active" ? "i-spinner" : p.state === "skipped" ? "i-chevron" : "";
    const cls = `work-phase ${escapeHtml(p.state || "pending")}`;
    return `<div class="${cls}">${iconName ? icon(iconName) : '<span class="work-dot"></span>'}<span>${escapeHtml(p.label)}</span></div>`;
  }).join("");
  a.thought.hidden = false;
}

function updateWorkPhase(a, id, state, detail = "") {
  const p = a.workPhases.find(x => x.id === id);
  if (!p) return;
  p.state = state;
  if (detail) p.detail = detail;
  renderWorkProgress(a);
}

function renderWorkProgress(a) {
  if (!a.thoughtProgress) return;
  if (!a.workPhases.length) { a.thoughtProgress.innerHTML = ""; return; }
  a.thoughtProgress.innerHTML = a.workPhases.map(p => {
    const iconName = p.state === "done" ? "i-check" : p.state === "active" ? "i-spinner" : p.state === "skipped" ? "i-chevron" : "";
    const cls = `work-phase ${escapeHtml(p.state || "pending")}`;
    return `<div class="${cls}">${iconName ? icon(iconName) : '<span class="work-dot"></span>'}<span>${escapeHtml(p.label)}</span></div>`;
  }).join("");
  a.thought.hidden = false;
}

function updateWorkPhase(a, id, state, detail = "") {
  const p = a.workPhases.find(x => x.id === id);
  if (!p) return;
  p.state = state;
  if (detail) p.detail = detail;
  renderWorkProgress(a);
}

function updateThoughtHeader(a, thinking) {
  a.spinnerIcon.classList.toggle("hidden", !thinking);
  if (thinking) {
    a.thoughtLabel.textContent = a.toolCount > 0
      ? `working · ${a.toolCount} step${a.toolCount > 1 ? "s" : ""}…`
      : "thinking…";
  } else {
    const t = a._elapsed ?? 0;
    const names = [...a.toolNames].slice(0, 3).join(", ");
    const more = a.toolNames.size > 3 ? `, +${a.toolNames.size - 3}` : "";
    if (a.toolCount === 0 && !a.sawPlan) {
      a.thought.hidden = true;
      return;
    }
    a.thoughtLabel.textContent = `Thought for ${t.toFixed(1)}s`;
    a.thoughtMeta.textContent = names ? `${names}${more}` : "";
  }
}

/* ============================================================
   artifacts
   ============================================================ */

function extractFilePaths(obj, set = new Set()) {
  if (!obj) return set;
  if (typeof obj === "string") {
    const m = obj.match(FILE_RE);
    if (m) m.forEach((p) => set.add(p));
    return set;
  }
  if (Array.isArray(obj)) {
    obj.forEach((o) => extractFilePaths(o, set));
    return set;
  }
  if (typeof obj === "object") {
    for (const [k, v] of Object.entries(obj)) {
      if (TOOL_FILE_KEYS.includes(k) && typeof v === "string" && v) {
        set.add(v);
      } else {
        extractFilePaths(v, set);
      }
    }
  }
  return set;
}

function openWorkspace(cards) {
  const modal=document.getElementById("workspace-modal"), tabs=document.getElementById("workspace-tabs"), body=document.getElementById("workspace-body");
  if(!modal||!tabs||!body)return; tabs.innerHTML=""; body.innerHTML="";
  const items=cards.map(c=>({name:c.dataset.name||c.dataset.path.split(/[/\\]/).pop(),path:c.dataset.path,url:c.dataset.url||"",type:c.dataset.type||"other"}));
  const show=async item=>{
    body.innerHTML="<div style='color:var(--fg-muted)'>Loading…</div>";
    try{const r=await fetch(`${API}/file_raw?path=${encodeURIComponent(item.path)}`);const d=await r.json();const content=d.content||"";const ext=(item.name.match(/\.([^.]+)$/)||[])[1]?.toLowerCase();
      if(["html","htm","svg"].includes(ext)){const frame=document.createElement("iframe");frame.setAttribute("sandbox","allow-scripts");frame.srcdoc=ext==="svg"?`<body style="margin:0;padding:24px;background:white">${content}</body>`:content;body.innerHTML="";body.appendChild(frame);}else{const pre=document.createElement("pre");pre.textContent=content;body.innerHTML="";body.appendChild(pre);}
    }catch(e){body.textContent=String(e);}
  };
  items.forEach((item,i)=>{const b=document.createElement("button");b.textContent=item.name;b.onclick=()=>{tabs.querySelectorAll("button").forEach(x=>x.classList.remove("active"));b.classList.add("active");show(item)};if(i===0)b.classList.add("active");tabs.appendChild(b);});
  modal.classList.remove("hidden"); modal.setAttribute("aria-hidden","false"); if(items[0])show(items[0]);
}
function ensureWorkspaceButton(a) {
  const cards=[...a.artifacts.querySelectorAll(".artifact")]; if(cards.length<2)return;
  let btn=a.artifacts.querySelector(".workspace-open"); if(!btn){btn=document.createElement("button");btn.className="workspace-open";btn.textContent="Open workspace";a.artifacts.insertBefore(btn,a.artifacts.firstChild);}
  btn.onclick=()=>openWorkspace(cards);
}

async function addArtifact(a, rawPath) {
  let meta;
  try {
    const res = await fetch(`${API}/file_meta?path=${encodeURIComponent(rawPath)}`);
    meta = await res.json();
  } catch { return; }
  if (!meta.ok) return;

  // dedupe
  if (a.artifacts.querySelector(`[data-path="${CSS.escape(meta.path)}"]`)) return;

  const card = document.createElement("div");
  card.className = "artifact";
  card.dataset.path = meta.path;
  card.dataset.name = meta.name || "file";
  card.dataset.url = meta.url || "";
  card.dataset.type = meta.type || "other";

  const iconId = {
    image: "i-image", svg: "i-image", code: "i-code",
    pdf: "i-doc", doc: "i-doc", spreadsheet: "i-sheet",
    archive: "i-archive", text: "i-file", other: "i-file",
  }[meta.type] || "i-file";

  const head = document.createElement("div");
  head.className = "artifact-head";
  head.innerHTML = `
    ${icon(iconId)}
    <span class="name">${escapeHtml(meta.name)}</span>
    <span class="size">${formatBytes(meta.size)}</span>
    <a class="open" href="${meta.url}" target="_blank">Open</a>
  `;
  card.appendChild(head);

  if (meta.type === "image" || meta.type === "svg") {
    const tabs = document.createElement("div");
    tabs.className = "artifact-tabs";
    tabs.innerHTML = `
      <button class="active" data-tab="preview">Preview</button>
      <button data-tab="code">Code</button>
    `;
    const bodyWrap = document.createElement("div");
    bodyWrap.className = "artifact-body";
    card.appendChild(tabs);
    card.appendChild(bodyWrap);

    const showPreview = () => {
      bodyWrap.innerHTML = `<img src="${meta.url}?t=${Date.now()}" alt="">`;
    };
    const showCode = async () => {
      bodyWrap.innerHTML = `<pre>loading…</pre>`;
      try {
        const r = await fetch(`${API}/file_raw?path=${encodeURIComponent(meta.path)}`);
        const d = await r.json();
        bodyWrap.innerHTML = `<pre>${escapeHtml(d.content || "")}</pre>`;
      } catch {
        bodyWrap.innerHTML = `<pre>error loading</pre>`;
      }
    };

    tabs.querySelectorAll("button").forEach((btn) => {
      btn.addEventListener("click", () => {
        tabs.querySelectorAll("button").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        if (btn.dataset.tab === "preview") showPreview();
        else showCode();
      });
    });
    showPreview();
  } else if (meta.type === "text" || meta.type === "code") {
    // show snippet inline
    try {
      const r = await fetch(`${API}/file_raw?path=${encodeURIComponent(meta.path)}`);
      const d = await r.json();
      const snippet = (d.content || "").slice(0, 800);
      const bodyWrap = document.createElement("div");
      bodyWrap.className = "artifact-body";
      bodyWrap.innerHTML = `<pre>${escapeHtml(snippet)}</pre>`;
      card.appendChild(bodyWrap);
    } catch {}
  }

  a.artifacts.appendChild(card);
  ensureWorkspaceButton(a);
}

/* ============================================================
   streaming
   ============================================================ */

function handleEvent(ev, a) {
  switch (ev.type) {
    case "stream_id":
      activeStreamId = ev.id;
      break;

        case "work_start":
      a.workMode = ev.mode || "general";
      a.workPhases = (ev.phases || []).map(p => ({...p}));
      renderWorkProgress(a);
      setActivity("understanding");
      break;

    case "progress":
      updateWorkPhase(a, ev.phase, ev.state, ev.detail || "");
      if (ev.state === "active") {
        const p = a.workPhases.find(x => x.id === ev.phase);
        setActivity(p ? p.label.toLowerCase() : ev.phase);
      }
      break;

    case "work_end":
      a.workPhases.forEach(p => { if (p.state === "active") p.state = "done"; });
      renderWorkProgress(a);
      setActivity(ev.status === "completed" ? "done" : (ev.status || "finished"));
      break;

    case "work_start":
      a.workMode = ev.mode || "general";
      a.workPhases = (ev.phases || []).map(p => ({...p}));
      renderWorkProgress(a);
      setActivity("understanding");
      break;

    case "progress":
      updateWorkPhase(a, ev.phase, ev.state, ev.detail || "");
      if (ev.state === "active") {
        const p = a.workPhases.find(x => x.id === ev.phase);
        setActivity(p ? p.label.toLowerCase() : ev.phase);
      }
      break;

    case "work_end":
      a.workPhases.forEach(p => { if (p.state === "active") p.state = "done"; });
      renderWorkProgress(a);
      setActivity(ev.status === "completed" ? "done" : (ev.status || "finished"));
      break;

    case "route":
      setActivity("routing");
      routeChip = {
        mode: ev.mode,
        groups: ev.groups || [],
        source: ev.source,
        elapsed: ev.elapsed,
      };
      a.toolNames.add("router");  // ensures thought box stays visible
      appendThought(a, thoughtStep(
        `router · ${ev.mode}${ev.groups && ev.groups.length ? " · " + ev.groups.join(", ") : ""}`,
        `source: ${ev.source}\nelapsed: ${ev.elapsed}s`,
        { icon: "i-tool" }
      ));
      updateThoughtHeader(a, true);
      break;

    case "route_retry":
      appendThought(a, thoughtStep(
        "retry",
        ev.reason || "under-routed, retrying with all tools",
        { icon: "i-refresh" }
      ));
      break;

    case "effort":
      appendThought(a, thoughtStep(
        `effort · level ${ev.level ?? "?"}`,
        (ev.reasons || []).join(", ") || "standard",
        { icon: "i-tool" }
      ));
      break;

    case "memory_search":
      setActivity(`memory · ${ev.stage || "searching"}`);
      appendThought(a, thoughtStep(
        `memory · ${ev.stage || "search"}`,
        `${ev.detail || ""}${ev.elapsed != null ? ` · ${ev.elapsed}s` : ""}`,
        { icon: "i-eye" }
      ));
      break;

    case "think_start":
      setActivity("thinking");
      appendThought(a, thoughtStep("thinking", "", { icon: "i-tool" }));
      updateThoughtHeader(a, true);
      break;

    case "status":
      setActivity(ev.status || "working");
      break;

    case "decision":
      appendThought(a, thoughtStep(`decision · ${ev.decision || ""}`, ev.reasons ? ev.reasons.join(", ") : "", { icon: "i-tool" }));
      break;

    case "model":
      appendThought(a, thoughtStep(`model · ${ev.model || ""}`, ev.reason || "", { icon: "i-tool" }));
      break;

    case "status":
      setActivity(ev.status || "working");
      break;

    case "decision":
      appendThought(a, thoughtStep(`decision · ${ev.decision || ""}`, ev.reasons ? ev.reasons.join(", ") : "", { icon: "i-tool" }));
      break;

    case "model":
      appendThought(a, thoughtStep(`model · ${ev.model || ""}`, ev.reason || "", { icon: "i-tool" }));
      break;

    case "plan":
      setActivity("planning");
      a.sawPlan = true;
      appendThought(a, thoughtStep("plan", ev.text || "", { icon: "i-tool" }));
      break;

    case "recall":
      appendThought(a, thoughtStep("recall", ev.text || "", { icon: "i-eye" }));
      break;

    case "tool_call": {
      setActivity(`using ${ev.name}`);
      a.toolCount++;
      a.toolNames.add(ev.name);

      // Tool arguments are internal implementation details. Do not dump raw
      // JSON into the chat UI (especially SVG construction specs). Show a
      // concise, human-readable activity message instead.
      const toolLabels = {
        svg_create: "creating SVG",
        svg_render: "rendering SVG",
        delegate_code: "running coder",
        fs_read: "reading file",
        fs_write: "writing file",
        fs_list: "listing files",
      };
      const label = toolLabels[ev.name] || `using ${ev.name}`;
      appendThought(a, thoughtStep(`→ ${label}`, "", { icon: "i-tool" }));
      updateThoughtHeader(a, true);
      break;
    }

    case "tool_result": {
      setActivity("processing result");
      const raw = ev.raw || ev.summary || "";
      const truncated = raw.length > 2000 ? raw.slice(0, 2000) + "\n…" : raw;
      appendThought(a, thoughtStep("result", truncated, { icon: "i-check" }));
      try {
        const parsed = JSON.parse(raw);
        extractFilePaths(parsed).forEach((p) => addArtifact(a, p));
      } catch {
        const m = raw.match(FILE_RE);
        if (m) m.forEach((p) => addArtifact(a, p));
      }
      break;
    }

    case "token":
      a.text += ev.text || "";
      a.body.innerHTML = renderMarkdown(a.text);
      wireCodeBlocks(a.body);
      a.body.classList.add("streaming");
      scrollToBottom();
      break;

    case "think_end":
      setActivity("finishing");
      a.body.classList.remove("streaming");
      a._elapsed = ev.elapsed;
      updateThoughtHeader(a, false);
      break;

    case "title":
      // auto-title fired — refresh sidebar
      loadChats();
      break;

    case "cancelled":
      a.body.innerHTML += `<p style="color:var(--fg-muted);font-style:italic">[stopped]</p>`;
      break;

    case "done":
      a.body.classList.remove("streaming");
      updateThoughtHeader(a, false);
      break;

    case "error":
      a.body.innerHTML += `<p style="color:var(--danger)">Error: ${escapeHtml(ev.error || "unknown")}</p>`;
      break;
  }
}

async function sendMessage() {
  const text = inputEl.value.trim();
  if ((!text && !pendingAttachments.length) || busy) return;

  // editing an existing message?
  if (editIndexPending !== null) {
    await applyEdit(text);
    return;
  }

  inputEl.value = "";
  autoResize();

  addUserMessage(text, Date.now() / 1000);
  setBusy(true);
  scrollToBottom(true);

  const a = addAssistantMessage();
  a.body.classList.add("streaming");

  const streamId = (crypto.randomUUID && crypto.randomUUID()) ||
                   Math.random().toString(36).slice(2);
  activeController = new AbortController();

  const payload = {
    message: text,
    chat_id: currentChatId,
    attachments: pendingAttachments.length ? pendingAttachments : null,
    stream_id: streamId,
    mode: chatMode || "general",
  };

  clearAttachments();

  let sseBuffer = "";
  try {
    const res = await fetch(`${API}/chat`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
      signal: activeController.signal,
    });
    if (!res.ok || !res.body) throw new Error(`server ${res.status}`);

    const reader = res.body.getReader();
    const decoder = new TextDecoder();

    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      sseBuffer += decoder.decode(value, { stream: true });

      let idx;
      while ((idx = sseBuffer.indexOf("\n\n")) !== -1) {
        const chunk = sseBuffer.slice(0, idx);
        sseBuffer = sseBuffer.slice(idx + 2);
        if (!chunk.startsWith("data: ")) continue;
        let ev;
        try { ev = JSON.parse(chunk.slice(6)); } catch { continue; }
        handleEvent(ev, a);
      }
    }
  } catch (e) {
    if (e.name !== "AbortError") {
      a.body.innerHTML += `<p style="color:var(--danger)">Connection error: ${escapeHtml(String(e))}</p>`;
    }
  } finally {
    a.body.classList.remove("streaming");
    updateThoughtHeader(a, false);
    setBusy(false);
    activeController = null;
    activeStreamId = null;
    routeChip = null;
    scrollToBottom();
    await loadChats();
    await loadHistory();
  }
}

async function stopStreaming() {
  if (activeStreamId) {
    try {
      await fetch(`${API}/chat/cancel/${activeStreamId}`, { method: "POST" });
    } catch {}
  }
  if (activeController) {
    activeController.abort();
    activeController = null;
  }
}

/* ============================================================
   edit / delete / retry
   ============================================================ */

let editIndexPending = null;

async function applyEdit(text) {
  const idx = editIndexPending;
  editIndexPending = null;
  hint("");

  if (!text) return;
  inputEl.value = "";
  autoResize();

  try {
    await fetch(`${API}/chats/${encodeURIComponent(currentChatId)}/messages/${idx}/edit`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ content: text }),
    });
  } catch {}
  await loadHistory();
  inputEl.value = text;
  autoResize();
  // immediately resend
  inputEl.value = text;
  await sendMessage();
}

async function deleteMessageAtIndex(idx) {
  const ok = confirm("Delete this message?");
  if (!ok) return;
  try {
    await fetch(`${API}/chats/${encodeURIComponent(currentChatId)}/messages/${idx}`, {
      method: "DELETE",
    });
  } catch {}
  await loadHistory();
}

function retryLast() {
  if (busy) return;
  const userMsgs = [...messagesEl.querySelectorAll(".msg.user .body")];
  if (!userMsgs.length) return;
  const last = userMsgs[userMsgs.length - 1].textContent;
  inputEl.value = last;
  autoResize();
  sendMessage();
}

/* ============================================================
   chat list / search
   ============================================================ */

let searchTimer = null;

async function loadChats() {
  try {
    const res = await fetch(`${API}/chats`);
    const data = await res.json();
    currentChatId = data.current;
    const current = (data.chats || []).find(c => c.id === currentChatId);
    chatMode = current?.mode || null;
    renderModeState();
    chatListEl.innerHTML = "";

    for (const c of data.chats) {
      const li = tplChatItem.content.firstElementChild.cloneNode(true);
      li.dataset.id = c.id;
      li.querySelector(".chat-item-title").textContent = c.title || c.id;
      if (c.id === currentChatId) li.classList.add("active");

      li.addEventListener("click", (e) => {
        if (e.target.closest(".mini")) return;
        switchChat(c.id);
      });

      li.querySelector(".rename").addEventListener("click", (e) => {
        e.stopPropagation();
        startRenameInline(li, c);
      });

      li.querySelector(".delete").addEventListener("click", (e) => {
        e.stopPropagation();
        deleteChatConfirm(c);
      });

      chatListEl.appendChild(li);
    }

    const cur = data.chats.find((c) => c.id === currentChatId);
    chatTitleEl.textContent = cur ? cur.title : "Craxxus";
  } catch (e) {
    console.warn("loadChats failed", e);
  }
}

function startRenameInline(li, chat) {
  const titleSpan = li.querySelector(".chat-item-title");
  const original = titleSpan.textContent;
  const input = document.createElement("input");
  input.className = "rename-input";
  input.value = original;
  titleSpan.replaceWith(input);
  input.focus();
  input.select();

  const commit = async () => {
    const newTitle = input.value.trim() || original;
    if (newTitle !== original) {
      try {
        await fetch(`${API}/chats/${encodeURIComponent(chat.id)}/rename`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ title: newTitle }),
        });
      } catch {}
    }
    await loadChats();
    if (chat.id === currentChatId) chatTitleEl.textContent = newTitle;
  };

  input.addEventListener("keydown", (e) => {
    if (e.key === "Enter") { e.preventDefault(); commit(); }
    if (e.key === "Escape") { e.preventDefault(); loadChats(); }
  });
  input.addEventListener("blur", commit);
}

async function deleteChatConfirm(chat) {
  const ok = confirm(`Delete "${chat.title}"? This cannot be undone.`);
  if (!ok) return;
  try {
    await fetch(`${API}/chats/${encodeURIComponent(chat.id)}`, { method: "DELETE" });
  } catch {}
  if (chat.id === currentChatId) messagesEl.innerHTML = "";
  await loadChats();
  await loadHistory();
}

async function switchChat(id) {
  if (busy) return;
  try {
    await fetch(`${API}/chats/${encodeURIComponent(id)}/switch`, { method: "POST" });
  } catch {}
  currentChatId = id;
  const chat = (await fetch(`${API}/chats`).then(r => r.json()).catch(() => ({}))).chats?.find(c => c.id === id);
  chatMode = chat?.mode || null;
  renderModeState();
  await loadHistory();
  await loadChats();
}

async function newChat() {
  if (busy) return;
  try {
    await fetch(`${API}/chats/new`, { method: "POST" });
  } catch {}
  messagesEl.innerHTML = "";
  editIndexPending = null;
  clearAttachments();
  chatMode = null;
  renderModeState();
  await loadChats();
}

async function loadHistory() {
  messagesEl.innerHTML = "";
  cachedTurns = [];
  if (!currentChatId) return;

  let data;
  try {
    const res = await fetch(`${API}/chats/${encodeURIComponent(currentChatId)}/messages`);
    data = await res.json();
  } catch { return; }
  const turns = data.turns || [];
  cachedTurns = turns;

  let lastAssistant = null;

  turns.forEach((t, idx) => {
    if (t.role === "user") {
      addUserMessage(t.content || "", t.ts, idx);
      lastAssistant = null;
    } else if (t.role === "assistant") {
      const a = addAssistantMessage(t.ts, idx);
      a.body.innerHTML = renderMarkdown(t.content || "");
    wireCodeBlocks(a.body);
      a.text = t.content || "";

      if (t.tool_calls && t.tool_calls.length) {
        a.toolCount = t.tool_calls.length;
        a.sawPlan = true;
        a.thought.hidden = false;
        a.spinnerIcon.classList.add("hidden");
        for (const tc of t.tool_calls) {
          a.toolNames.add(tc.name);
          appendThought(a, thoughtStep(`→ ${tc.name}`,
            JSON.stringify(tc.args || {}, null, 2), { icon: "i-tool" }));
        }
        a._elapsed = 0;
        updateThoughtHeader(a, false);
      } else {
        a.thought.hidden = true;
      }
      lastAssistant = a;
    } else if (t.role === "tool" && lastAssistant) {
      const raw = t.content || "";
      const truncated = raw.length > 2000 ? raw.slice(0, 2000) + "\n…" : raw;
      appendThought(lastAssistant, thoughtStep("result", truncated, { icon: "i-check" }));
      try {
        const parsed = JSON.parse(raw);
        extractFilePaths(parsed).forEach((p) => addArtifact(lastAssistant, p));
      } catch {}
    }
  });

  scrollToBottom(true);
}

/* ============================================================
   search
   ============================================================ */

function showSearchResults(results, query) {
  searchResultsEl.innerHTML = "";
  chatListEl.classList.add("hidden");
  searchResultsEl.classList.remove("hidden");

  if (!results.length) {
    searchResultsEl.innerHTML = `<div style="padding:12px;color:var(--fg-muted);font-size:12px">No matches</div>`;
    return;
  }

  const re = new RegExp(escapeRegExp(query), "gi");

  for (const r of results) {
    const node = tplSearchHit.content.firstElementChild.cloneNode(true);
    node.querySelector(".hit-chat").textContent = r.chat_title || r.chat_id;
    node.querySelector(".hit-role").textContent = r.role || "";
    const snip = escapeHtml(r.snippet || "");
    node.querySelector(".hit-snippet").innerHTML = snip.replace(re, (m) => `<mark>${m}</mark>`);
    node.addEventListener("click", () => {
      searchInput.value = "";
      clearSearch();
      switchChat(r.chat_id).then(() => {
        // scroll to the message
        const target = messagesEl.querySelector(`.msg[data-idx="${r.message_index}"]`);
        if (target) target.scrollIntoView({ block: "center", behavior: "smooth" });
      });
    });
    searchResultsEl.appendChild(node);
  }
}

function clearSearch() {
  searchResultsEl.classList.add("hidden");
  searchResultsEl.innerHTML = "";
  chatListEl.classList.remove("hidden");
}

searchInput.addEventListener("input", () => {
  clearTimeout(searchTimer);
  const q = searchInput.value.trim();
  if (!q) { clearSearch(); return; }
  searchTimer = setTimeout(async () => {
    try {
      const res = await fetch(`${API}/chats/search?q=${encodeURIComponent(q)}&limit=40`);
      const data = await res.json();
      showSearchResults(data.results || [], q);
    } catch {}
  }, 220);
});

/* ============================================================
   attachments
   ============================================================ */

function addAttachmentPill(fileMeta) {
  pendingAttachments.push(fileMeta);
  renderAttachments();
}

function removeAttachment(path) {
  pendingAttachments = pendingAttachments.filter((a) => a.path !== path);
  renderAttachments();
}

function clearAttachments() {
  pendingAttachments = [];
  renderAttachments();
}

function renderAttachments() {
  attachmentsEl.innerHTML=""; if(!pendingAttachments.length){attachmentsEl.classList.add("hidden");return;} attachmentsEl.classList.remove("hidden");
  for(const att of pendingAttachments){const node=tplAttachment.content.firstElementChild.cloneNode(true);const iconId={image:"i-image",svg:"i-image",code:"i-code",pdf:"i-doc",doc:"i-doc",spreadsheet:"i-sheet",archive:"i-archive",text:"i-file",other:"i-file"}[att.type]||"i-file";node.querySelector(".icon use").setAttribute("href",`#${iconId}`);node.querySelector(".attachment-name").textContent=att.name||att.path;node.querySelector(".attachment-size").textContent=formatBytes(att.size);const actions=node.querySelector(".attachment-actions");
    if(att.url){const open=document.createElement("button");open.className="attachment-open";open.textContent="Open";open.onclick=()=>window.open(att.url,"_blank");actions.appendChild(open);}
    if(att.type==="code"){const analyze=document.createElement("button");analyze.className="attachment-open";analyze.textContent="Analyze";analyze.onclick=()=>{inputEl.value=`Analyze ${att.name||"this file"} for bugs, structure, and improvements.`;autoResize();inputEl.focus();};actions.appendChild(analyze);}
    node.querySelector(".remove").addEventListener("click",()=>removeAttachment(att.path));attachmentsEl.appendChild(node);}
}

async function uploadFiles(fileList) {
  const files = Array.from(fileList);
  if (!files.length) return;

  const fd = new FormData();
  for (const f of files) fd.append("files", f);

  try {
    const res = await fetch(`${API}/upload`, { method: "POST", body: fd });
    const data = await res.json();
    if (!data.ok) {
      alert(`Upload failed: ${data.error || "unknown"}`);
      return;
    }
    for (const f of data.files) addAttachmentPill(f);
  } catch (e) {
    alert(`Upload error: ${e}`);
  }
}

attachBtn.addEventListener("click", () => fileInput.click());
fileInput.addEventListener("change", () => {
  uploadFiles(fileInput.files);
  fileInput.value = "";
});

// drag and drop
let dragCounter = 0;
window.addEventListener("dragenter", (e) => {
  if (e.dataTransfer && [...e.dataTransfer.types].includes("Files")) {
    dragCounter++;
    dropOverlay.classList.remove("hidden");
  }
});
window.addEventListener("dragleave", () => {
  dragCounter--;
  if (dragCounter <= 0) {
    dragCounter = 0;
    dropOverlay.classList.add("hidden");
  }
});
window.addEventListener("dragover", (e) => e.preventDefault());
window.addEventListener("drop", (e) => {
  e.preventDefault();
  dragCounter = 0;
  dropOverlay.classList.add("hidden");
  if (e.dataTransfer && e.dataTransfer.files.length) {
    uploadFiles(e.dataTransfer.files);
  }
});

// paste image
inputEl.addEventListener("paste", (e) => {
  const items = e.clipboardData && e.clipboardData.items;
  if (!items) return;
  const files = [];
  for (const it of items) {
    if (it.kind === "file") {
      const f = it.getAsFile();
      if (f) files.push(f);
    }
  }
  if (files.length) {
    e.preventDefault();
    uploadFiles(files);
  }
});

/* ============================================================
   backup / restore / export
   ============================================================ */

$("btn-backup").addEventListener("click", () => {
  const fmt = prompt("Backup format: 'json' or 'zip'", "json");
  if (!fmt || !["json", "zip"].includes(fmt)) return;
  window.location.href = `${API}/backup/export?format=${fmt}`;
});

$("btn-restore").addEventListener("click", () => {
  const inp = document.createElement("input");
  inp.type = "file";
  inp.accept = ".json,.zip";
  inp.addEventListener("change", async () => {
    const f = inp.files[0];
    if (!f) return;
    const ok = confirm("Restore this backup? This REPLACES all current chats and files.");
    if (!ok) return;
    const fd = new FormData();
    fd.append("file", f);
    try {
      const res = await fetch(`${API}/backup/import`, { method: "POST", body: fd });
      const data = await res.json();
      if (!data.ok) {
        alert(`Restore failed: ${data.error || "unknown"}`);
        return;
      }
      alert(`Restored ${data.chats_restored} chats, ${data.files_restored} files.`);
      await loadChats();
      await loadHistory();
    } catch (e) {
      alert(`Restore error: ${e}`);
    }
  });
  inp.click();
});

$("btn-export-chat").addEventListener("click", () => {
  const fmt = prompt("Export this chat as 'json' or 'markdown'", "markdown");
  if (!fmt || !["json", "markdown"].includes(fmt)) return;
  window.location.href = `${API}/chats/${encodeURIComponent(currentChatId)}/export?format=${fmt}`;
});

/* ============================================================
   misc ui
   ============================================================ */

function autoResize() {
  inputEl.style.height = "auto";
  inputEl.style.height = Math.min(inputEl.scrollHeight, 200) + "px";
}

function hint(msg) {
  const hintEl = $("composer-hint");
  if (msg) {
    hintEl.textContent = msg;
    hintEl.style.color = "var(--accent)";
  } else {
    hintEl.textContent = "Enter to send · Shift+Enter for newline · Ctrl+K to focus";
    hintEl.style.color = "";
  }
}

function toggleSidebar() {
  appEl.classList.toggle("sidebar-closed");
}

async function checkHealth() {
  try {
    const res = await fetch(`${API}/health`);
    const data = await res.json();
    if (!data.ollama) {
      statusDot.classList.add("offline");
      statusText.textContent = "offline";
    } else if (!data.model_available) {
      statusDot.classList.add("offline");
      statusText.textContent = "no model";
    } else {
      statusDot.classList.remove("offline");
    }
  } catch {
    statusDot.classList.add("offline");
    statusText.textContent = "offline";
  }
}

/* ============================================================
   events
   ============================================================ */

inputEl.addEventListener("input", autoResize);
inputEl.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) {
    e.preventDefault();
    sendMessage();
  }
  if (e.key === "Escape" && editIndexPending !== null) {
    editIndexPending = null;
    inputEl.value = "";
    autoResize();
    hint("");
  }
});

messagesEl.addEventListener("scroll", updateScrollBtn);
scrollBottomBtn.addEventListener("click", () => scrollToBottom(true));

sendBtn.addEventListener("click", sendMessage);
stopBtn.addEventListener("click", stopStreaming);
$("btn-new-chat").addEventListener("click", newChat);
$("btn-toggle-sidebar").addEventListener("click", toggleSidebar);

$("btn-rename-chat").addEventListener("click", () => {
  const li = chatListEl.querySelector(".chat-item.active");
  if (!li) return;
  startRenameInline(li, { id: li.dataset.id, title: chatTitleEl.textContent });
});

$("btn-delete-chat").addEventListener("click", () => {
  const li = chatListEl.querySelector(".chat-item.active");
  if (!li) return;
  deleteChatConfirm({ id: li.dataset.id, title: chatTitleEl.textContent });
});

document.addEventListener("keydown", (e) => {
  const mod = e.ctrlKey || e.metaKey;
  if (mod && e.key.toLowerCase() === "k") {
    e.preventDefault();
    inputEl.focus();
  }
  if (mod && e.key === "/") {
    e.preventDefault();
    toggleSidebar();
  }
  if (e.key === "Escape") {
    if (busy) stopStreaming();
    else if (document.activeElement === inputEl && !inputEl.value) inputEl.blur();
  }
});
 /* mode is selected once per new chat via the glass cards */

const pillNew = document.getElementById("btn-pill-new");
if (pillNew) pillNew.addEventListener("click", newChat);

const pillChat = document.getElementById("btn-pill-chat");
if (pillChat) {
  pillChat.addEventListener("click", () => {
    inputEl.focus();
  });
}
async function autoDetectWeatherLocation() {
  try {
    const stateRes = await fetch("/api/weather/location");
    const state = await stateRes.json();
    if (!state.ok || state.mode !== "default") return;
    if (localStorage.getItem("craxxus_weather_location_attempted") === "1") return;
    if (!navigator.geolocation) {
      localStorage.setItem("craxxus_weather_location_attempted", "1");
      return;
    }
    localStorage.setItem("craxxus_weather_location_attempted", "1");
    navigator.geolocation.getCurrentPosition(async (pos) => {
      try {
        await fetch("/api/weather/location/auto", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ latitude: pos.coords.latitude, longitude: pos.coords.longitude }),
        });
        await loadWeatherChip();
      } catch {}
    }, () => {}, { enableHighAccuracy: false, timeout: 8000, maximumAge: 15 * 60 * 1000 });
  } catch {}
}

async function loadWeatherChip() {
  const chip = document.getElementById("weather-chip");
  if (!chip) return;
  try {
    const r = await fetch("/api/weather");
    const data = await r.json();
    if (!data.ok) return;
    const cur = data.current || {};
    const iconEl = chip.querySelector(".weather-chip-icon");
    const tempEl = chip.querySelector(".weather-chip-temp");
    const locEl = chip.querySelector(".weather-chip-location");
    const code = Number(cur.weather_code);
    iconEl.textContent = code >= 95 ? "⛈️" : code >= 80 ? "🌦️" : code >= 51 ? "🌧️" : code >= 45 ? "🌫️" : code >= 3 ? "☁️" : "☀️";
    tempEl.textContent = cur.temperature_c != null ? `${Math.round(cur.temperature_c)}°` : "—°";
    locEl.textContent = data.location?.name || "Weather";
    chip.title = `${cur.condition || "Weather"} · feels like ${cur.feels_like_c ?? "—"}°C`;
  } catch {}
}

/* ============================================================
   boot
   ============================================================ */

(async () => {
  autoResize();
  await checkHealth();
  await autoDetectWeatherLocation();
  await loadWeatherChip();
  await loadModes();
  await loadChats();
  await loadHistory();
  inputEl.focus();
  renderModeState();
  setInterval(checkHealth, 15000);
  setInterval(loadWeatherChip, 15 * 60 * 1000);
})();
const workspaceClose = document.getElementById("workspace-close");
workspaceClose?.addEventListener("click", () => { const m=document.getElementById("workspace-modal"); m?.classList.add("hidden"); m?.setAttribute("aria-hidden","true"); });
document.querySelector(".modal-backdrop")?.addEventListener("click", () => workspaceClose?.click());
