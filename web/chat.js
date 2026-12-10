/*
  chat.js: the "Ask the data" page, a chat with the shop's own data.
  Written with AI assistance, then reviewed and tested by the author.

  The assistant is NOT a language model. The server (src/chat_assistant.py) reads the question,
  picks an intent by keyword matching and answers from the database. This page only shows the
  conversation. Every reply says where its numbers came from, so a user can check them.
  As everywhere in this front end, text goes onto the page with textContent only.
*/
import { el, clear, api, state, icon, uid } from "./core.js";
import { itemChip } from "./ui.js";

const history = [];                       // the conversation survives switching pages
let lastItem = null;                      // so "what goes with it?" knows what "it" is

function replyTable(t) {                  // a small table inside an answer bubble
  const wrap = el("div", "", "table-wrap chat-table"), tbl = el("table"), head = el("tr");
  t.columns.forEach((c, i) => head.appendChild(el("th", c, i ? "num" : "")));
  const thead = el("thead"); thead.appendChild(head); tbl.appendChild(thead);
  const body = el("tbody");
  t.rows.forEach((r) => { const tr = el("tr"); r.forEach((v, i) => tr.appendChild(el("td", typeof v === "number" ? v.toLocaleString("en-GB") : String(v), i ? "num" : ""))); body.appendChild(tr); });
  tbl.appendChild(body); wrap.appendChild(tbl); return wrap;
}

export async function chat(box) {
  const shell = el("div", "", "chat reveal");
  const log = el("div", "", "chat-log");
  log.setAttribute("role", "log"); log.setAttribute("aria-live", "polite");
  const form = el("form", "", "chat-form"), input = el("input"), send = el("button", "", "btn primary");
  input.type = "text"; input.placeholder = "Ask about items, pairs, months, baskets, members..."; input.maxLength = 300; input.autocomplete = "off";
  input.setAttribute("aria-label", "Your question");
  send.type = "submit"; send.appendChild(icon("send", 17)); send.appendChild(el("span", "Ask"));
  form.appendChild(input); form.appendChild(send);
  shell.appendChild(log); shell.appendChild(form); box.appendChild(shell);

  function bubble(who, text) {
    const row = el("div", "", "msg " + who), body = el("div", "", "bubble");
    if (who === "bot") { const av = el("div", "", "avatar"); av.appendChild(icon("sparkle", 16)); row.appendChild(av); }
    body.appendChild(el("p", text)); row.appendChild(body); log.appendChild(row);
    return body;
  }
  function scrollDown() { log.scrollTop = log.scrollHeight; }

  function drawReply(reply, animate) {
    const body = bubble("bot", reply.answer);
    if (reply.table) body.appendChild(replyTable(reply.table));
    if (reply.source) { const s = el("div", "", "source"); s.appendChild(icon("box", 13)); s.appendChild(el("span", "Source: " + reply.source)); body.appendChild(s); }
    if (reply.suggestions && reply.suggestions.length) {
      const chips = el("div", "", "suggest");
      reply.suggestions.forEach((q) => { const c = el("button", q, "chip"); c.type = "button"; c.onclick = () => ask(q); chips.appendChild(c); });
      body.appendChild(chips);
    }
    if (reply.item) { const open = el("div", "", "open-item"); open.appendChild(el("span", "Open in Explore: ")); open.appendChild(itemChip(reply.item)); body.appendChild(open); }
    if (animate) body.parentNode.classList.add("pop-in");
  }

  async function ask(question) {
    question = question.trim();
    if (!question) return;
    input.value = ""; bubble("user", question); history.push({ who: "user", text: question });
    const typing = bubble("bot", ""); typing.classList.add("typing"); typing.firstChild.remove();
    for (let i = 0; i < 3; i++) typing.appendChild(el("span", "", "dot"));
    scrollDown();
    try {
      const reply = await api("/api/chat", { q: question, last_item: lastItem || "" });
      typing.parentNode.remove(); drawReply(reply, true); history.push({ who: "bot", reply });
      if (reply.item) lastItem = reply.item;
    } catch (e) {
      typing.parentNode.remove();
      const err = { answer: "Sorry, that did not work: " + e.message, suggestions: [] }; drawReply(err, true); history.push({ who: "bot", reply: err });
    }
    scrollDown(); input.focus();
  }
  form.onsubmit = (e) => { e.preventDefault(); ask(input.value); };

  if (history.length === 0) {                              // first visit: greet and offer examples
    try {
      const hello = await api("/api/chat", { q: "help" });
      history.push({ who: "bot", reply: hello });
    } catch (e) { history.push({ who: "bot", reply: { answer: "The assistant is not available: " + e.message, suggestions: [] } }); }
  }
  history.forEach((m) => { if (m.who === "user") bubble("user", m.text); else drawReply(m.reply, false); });
  scrollDown(); input.focus();
}
