"""Static demo page + embeddable widget assets (no build step)."""

from __future__ import annotations

WIDGET_JS = r"""
(function () {
  if (window.GraphetChat && window.GraphetChat._booted) return;

  function cfgFromScript() {
    var s = document.currentScript;
    var base = (s && s.getAttribute("data-base")) || "";
    if (!base) {
      try {
        var u = new URL(s && s.src ? s.src : window.location.href);
        base = u.origin;
      } catch (e) {
        base = window.location.origin;
      }
    }
    return {
      base: base.replace(/\/$/, ""),
      title: (s && s.getAttribute("data-title")) || "Chat with us",
      placeholder: (s && s.getAttribute("data-placeholder")) || "Ask about hours, pricing…",
      primary: (s && s.getAttribute("data-color")) || "#6d28d9",
    };
  }

  var CFG = cfgFromScript();
  var sessionId = null;
  try {
    sessionId = localStorage.getItem("graphet_chat_session") || null;
  } catch (e) {}

  /* Typing indicator styles (injected once) */
  if (!document.getElementById("graphet-chat-typing-css")) {
    var style = document.createElement("style");
    style.id = "graphet-chat-typing-css";
    style.textContent =
      "@keyframes graphet-chat-bounce{" +
      "0%,80%,100%{transform:translateY(0);opacity:.35}" +
      "40%{transform:translateY(-4px);opacity:1}}" +
      ".graphet-typing-row{display:flex;justify-content:flex-start;margin:0 0 10px}" +
      ".graphet-typing-bubble{" +
      "display:inline-flex;align-items:center;gap:5px;" +
      "background:#fff;border:1px solid #e4e4e7;border-radius:10px;" +
      "padding:10px 12px;min-height:18px}" +
      ".graphet-typing-bubble span{" +
      "width:6px;height:6px;border-radius:50%;background:#71717a;" +
      "display:inline-block;animation:graphet-chat-bounce 1.2s infinite ease-in-out}" +
      ".graphet-typing-bubble span:nth-child(2){animation-delay:.15s}" +
      ".graphet-typing-bubble span:nth-child(3){animation-delay:.3s}";
    document.head.appendChild(style);
  }

  function el(tag, attrs, kids) {
    var n = document.createElement(tag);
    if (attrs) {
      Object.keys(attrs).forEach(function (k) {
        if (k === "style" && typeof attrs[k] === "object") {
          Object.assign(n.style, attrs[k]);
        } else if (k === "text") {
          n.textContent = attrs[k];
        } else if (k.slice(0, 2) === "on") {
          n.addEventListener(k.slice(2).toLowerCase(), attrs[k]);
        } else {
          n.setAttribute(k, attrs[k]);
        }
      });
    }
    (kids || []).forEach(function (c) {
      if (c) n.appendChild(typeof c === "string" ? document.createTextNode(c) : c);
    });
    return n;
  }

  var root = el("div", { id: "graphet-chat-root" });
  var panel = el("div", {
    id: "graphet-chat-panel",
    style: {
      display: "none",
      position: "fixed",
      right: "20px",
      bottom: "84px",
      width: "min(360px, calc(100vw - 24px))",
      height: "min(480px, calc(100vh - 120px))",
      background: "#fff",
      border: "1px solid #e4e4e7",
      borderRadius: "12px",
      boxShadow: "0 12px 40px rgba(0,0,0,.18)",
      zIndex: "99999",
      display: "none",
      flexDirection: "column",
      overflow: "hidden",
      fontFamily: "Inter, ui-sans-serif, system-ui, sans-serif",
    },
  });
  var header = el("div", {
    style: {
      background: CFG.primary,
      color: "#fff",
      padding: "12px 14px",
      fontWeight: "600",
      fontSize: "14px",
    },
    text: CFG.title,
  });
  var log = el("div", {
    id: "graphet-chat-log",
    style: {
      flex: "1",
      overflowY: "auto",
      padding: "12px",
      background: "#fafafa",
      fontSize: "14px",
      lineHeight: "1.45",
    },
  });
  var form = el("form", {
    style: {
      display: "flex",
      gap: "8px",
      padding: "10px",
      borderTop: "1px solid #e4e4e7",
      background: "#fff",
    },
  });
  var input = el("input", {
    type: "text",
    placeholder: CFG.placeholder,
    autocomplete: "off",
    style: {
      flex: "1",
      border: "1px solid #e4e4e7",
      borderRadius: "8px",
      padding: "8px 10px",
      fontSize: "14px",
    },
  });
  var send = el("button", {
    type: "submit",
    text: "Send",
    style: {
      background: CFG.primary,
      color: "#fff",
      border: "none",
      borderRadius: "8px",
      padding: "8px 12px",
      fontWeight: "600",
      cursor: "pointer",
    },
  });
  form.appendChild(input);
  form.appendChild(send);
  panel.appendChild(header);
  panel.appendChild(log);
  panel.appendChild(form);

  var bubble = el("button", {
    type: "button",
    id: "graphet-chat-bubble",
    text: "Chat",
    style: {
      position: "fixed",
      right: "20px",
      bottom: "20px",
      zIndex: "99999",
      background: CFG.primary,
      color: "#fff",
      border: "none",
      borderRadius: "999px",
      padding: "14px 18px",
      fontWeight: "700",
      fontSize: "14px",
      cursor: "pointer",
      boxShadow: "0 6px 20px rgba(109,40,217,.4)",
      fontFamily: "Inter, ui-sans-serif, system-ui, sans-serif",
    },
  });

  var open = false;
  bubble.addEventListener("click", function () {
    open = !open;
    panel.style.display = open ? "flex" : "none";
    if (open) input.focus();
  });

  function addMsg(role, text) {
    var row = el("div", {
      style: {
        margin: "0 0 10px",
        display: "flex",
        justifyContent: role === "user" ? "flex-end" : "flex-start",
      },
    });
    var bubbleMsg = el("div", {
      style: {
        maxWidth: "85%",
        padding: "8px 11px",
        borderRadius: "10px",
        background: role === "user" ? CFG.primary : "#fff",
        color: role === "user" ? "#fff" : "#18181b",
        border: role === "user" ? "none" : "1px solid #e4e4e7",
        whiteSpace: "pre-wrap",
        wordBreak: "break-word",
      },
      text: text,
    });
    row.appendChild(bubbleMsg);
    log.appendChild(row);
    log.scrollTop = log.scrollHeight;
  }

  var typingRow = null;

  function showTyping() {
    hideTyping();
    typingRow = el("div", {
      class: "graphet-typing-row",
      "aria-label": "Assistant is typing",
      role: "status",
    });
    var bubble = el("div", { class: "graphet-typing-bubble" });
    bubble.appendChild(el("span", {}));
    bubble.appendChild(el("span", {}));
    bubble.appendChild(el("span", {}));
    typingRow.appendChild(bubble);
    log.appendChild(typingRow);
    log.scrollTop = log.scrollHeight;
  }

  function hideTyping() {
    if (typingRow && typingRow.parentNode) {
      typingRow.parentNode.removeChild(typingRow);
    }
    typingRow = null;
  }

  form.addEventListener("submit", function (ev) {
    ev.preventDefault();
    var msg = (input.value || "").trim();
    if (!msg) return;
    input.value = "";
    addMsg("user", msg);
    send.disabled = true;
    input.disabled = true;
    showTyping();
    fetch(CFG.base + "/v1/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message: msg, session_id: sessionId }),
    })
      .then(function (r) {
        return r.json().then(function (j) {
          if (!r.ok) throw new Error(j.error || r.statusText);
          return j;
        });
      })
      .then(function (j) {
        hideTyping();
        sessionId = j.session_id || sessionId;
        try {
          if (sessionId) localStorage.setItem("graphet_chat_session", sessionId);
        } catch (e) {}
        addMsg("assistant", j.reply || "(no reply)");
      })
      .catch(function (err) {
        hideTyping();
        addMsg("assistant", "Sorry — chat is unavailable (" + (err.message || err) + ").");
      })
      .finally(function () {
        hideTyping();
        send.disabled = false;
        input.disabled = false;
        input.focus();
      });
  });

  root.appendChild(panel);
  root.appendChild(bubble);
  document.body.appendChild(root);

  window.GraphetChat = { _booted: true, config: CFG };
})();
"""


def demo_page_html(*, title: str = "graphet-ext chat demo") -> str:
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title}</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;600;700&display=swap" rel="stylesheet">
<style>
:root {{ --fg:#09090b; --muted:#71717a; --border:#e4e4e7; --accent:#6d28d9; }}
* {{ box-sizing:border-box }}
body {{
  margin:0; font-family:Inter,ui-sans-serif,system-ui,sans-serif;
  color:var(--fg); background:#fafafa; line-height:1.6;
}}
.wrap {{ max-width:640px; margin:0 auto; padding:48px 20px 120px }}
.eyebrow {{
  display:inline-block; font-size:12px; font-weight:600; color:var(--accent);
  background:#f5f3ff; padding:4px 10px; border-radius:999px; margin-bottom:14px;
}}
h1 {{ font-size:2rem; letter-spacing:-.03em; margin:0 0 10px }}
p {{ color:#3f3f46 }}
code {{
  font-family:ui-monospace,monospace; font-size:.86em;
  background:#f4f4f5; padding:2px 6px; border-radius:4px; color:#4c1d95;
}}
.card {{
  background:#fff; border:1px solid var(--border); border-radius:10px;
  padding:18px 20px; margin-top:24px;
}}
.card h2 {{ font-size:1rem; margin:0 0 8px }}
pre {{
  background:#18181b; color:#e4e4e7; padding:14px 16px; border-radius:8px;
  overflow-x:auto; font-size:.8rem;
}}
</style>
</head>
<body>
<div class="wrap">
  <span class="eyebrow">● chat_kb demo</span>
  <h1>Ask the shop</h1>
  <p>
    This page loads a light floating widget that POSTs to <code>/v1/chat</code>.
    Each turn runs the <strong>chat_kb</strong> graphet graph:
    KnowledgeAgent → grounded reply.
  </p>
  <div class="card">
    <h2>Try asking</h2>
    <ul>
      <li>What are your business hours?</li>
      <li>Do you have labor rates for installs?</li>
      <li>What documents can I request?</li>
    </ul>
    <p style="margin:0;color:var(--muted);font-size:.9rem">
      Point <code>GRAPHET_KB_ROOT</code> / <code>--kb</code> at your packs (default <code>kb/</code>).
    </p>
  </div>
  <div class="card">
    <h2>Embed on any site</h2>
<pre>&lt;script src="http://127.0.0.1:8787/widget.js"
  data-title="Chat with us"
  data-color="#6d28d9"&gt;&lt;/script&gt;</pre>
  </div>
</div>
<script src="/widget.js" data-title="Shop chat" data-color="#6d28d9"></script>
</body>
</html>
"""
