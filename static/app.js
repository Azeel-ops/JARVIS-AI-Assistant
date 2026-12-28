(() => {
  "use strict";

  const STORAGE_KEYS = {
    memories: "jarvis_memories_v1",
    tasks: "jarvis_tasks_v1",
    apiKey: "jarvis_gemini_api_key_v1",
    model: "jarvis_model_v1",
    demoMode: "jarvis_demo_mode_v1",
    ttsEnabled: "jarvis_tts_enabled_v1",
    speechRate: "jarvis_speech_rate_v1",
  };

  // State
  let memories = loadJSON(STORAGE_KEYS.memories, []);
  let tasks = loadJSON(STORAGE_KEYS.tasks, []);
  let chatHistory = [];
  let activeMode = "auto";
  let isBusy = false;
  let isVoiceActive = false;
  let recognition = null;
  let abortController = null;
  let activeSpeakBtn = null;

  // Elements
  const chatLog = document.getElementById("chatLog");
  const chatForm = document.getElementById("chatForm");
  const messageInput = document.getElementById("messageInput");
  const sendBtn = document.getElementById("sendBtn");
  const voiceReplyBtn = document.getElementById("voiceReplyBtn");
  const startVoiceBtn = document.getElementById("startVoiceBtn");
  const stopBtn = document.getElementById("stopBtn");
  const clearChatBtn = document.getElementById("clearChatBtn");
  const statusText = document.getElementById("statusText");
  const statusHint = document.getElementById("statusHint");
  const arcReactor = document.getElementById("arcReactor");
  const engineBadge = document.getElementById("engineBadge");
  const sideDrawer = document.getElementById("sideDrawer");
  const openDrawerBtn = document.getElementById("openDrawerBtn");
  const closeDrawerBtn = document.getElementById("closeDrawerBtn");

  // Memory elements
  const memoryForm = document.getElementById("memoryForm");
  const memoryCategory = document.getElementById("memoryCategory");
  const memoryInfo = document.getElementById("memoryInfo");
  const memorySearch = document.getElementById("memorySearch");
  const memoryList = document.getElementById("memoryList");

  // Task elements
  const taskForm = document.getElementById("taskForm");
  const taskTitle = document.getElementById("taskTitle");
  const taskDesc = document.getElementById("taskDesc");
  const taskDue = document.getElementById("taskDue");
  const taskList = document.getElementById("taskList");

  // Settings elements
  const demoModeToggle = document.getElementById("demoModeToggle");
  const apiKeyInput = document.getElementById("apiKeyInput");
  const saveKeyBtn = document.getElementById("saveKeyBtn");
  const clearKeyBtn = document.getElementById("clearKeyBtn");
  const modelSelect = document.getElementById("modelSelect");
  const ttsToggle = document.getElementById("ttsToggle");
  const speechRate = document.getElementById("speechRate");
  const speechRateVal = document.getElementById("speechRateVal");

  function loadJSON(key, fallback) {
    try {
      const raw = localStorage.getItem(key);
      return raw ? JSON.parse(raw) : fallback;
    } catch {
      return fallback;
    }
  }

  function saveJSON(key, value) {
    try {
      localStorage.setItem(key, JSON.stringify(value));
    } catch {
      // Ignore storage quota errors
    }
  }

  function nextId(list) {
    return list.length ? Math.max(...list.map((x) => Number(x.id) || 0)) + 1 : 1;
  }

  function escapeHTML(str) {
    return String(str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function safeUrl(url) {
    try {
      const parsed = new URL(url);
      if (parsed.protocol === "https:" || parsed.protocol === "http:") {
        return parsed.href;
      }
    } catch {
      // Invalid URL
    }
    return "#";
  }

  function renderMarkdown(text) {
    const codeBlocks = [];
    const links = [];

    let working = String(text).replace(/```([\w-]*)\n?([\s\S]*?)```/g, (_, lang, code) => {
      const idx = codeBlocks.length;
      codeBlocks.push(`<pre><code>${escapeHTML(code.trimEnd())}</code></pre>`);
      return `@@CODEBLOCK_${idx}@@`;
    });

    working = escapeHTML(working);

    // Inline code
    working = working.replace(/`([^`\n]+)`/g, "<code>$1</code>");
    // Links [text](url) — stash behind placeholders so emphasis regex never alters URLs
    working = working.replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g, (_, label, url) => {
      const idx = links.length;
      const decodedUrl = url.replace(/&amp;/g, "&");
      links.push(`<a href="${safeUrl(decodedUrl)}" target="_blank" rel="noopener noreferrer">${label}</a>`);
      return `@@LINK_${idx}@@`;
    });
    // Headings
    working = working.replace(/^###\s+(.*)$/gm, "<h3>$1</h3>");
    working = working.replace(/^##\s+(.*)$/gm, "<h3>$1</h3>");
    // Bold & italic
    working = working.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
    working = working.replace(/_([^_\n]+)_/g, "<em>$1</em>");
    working = working.replace(/\*([^*\n]+)\*/g, "<em>$1</em>");

    // Bullet lists & paragraphs
    const lines = working.split("\n");
    let html = "";
    let inList = false;

    for (const rawLine of lines) {
      const line = rawLine.trim();
      if (!line) {
        if (inList) {
          html += "</ul>";
          inList = false;
        }
        continue;
      }
      if (/^[-*]\s+/.test(line)) {
        if (!inList) {
          html += "<ul>";
          inList = true;
        }
        html += `<li>${line.replace(/^[-*]\s+/, "")}</li>`;
      } else {
        if (inList) {
          html += "</ul>";
          inList = false;
        }
        if (line.startsWith("<h3>") || /^@@CODEBLOCK_\d+@@$/.test(line)) {
          html += line;
        } else {
          html += `<p>${line}</p>`;
        }
      }
    }
    if (inList) html += "</ul>";

    html = html.replace(/@@LINK_(\d+)@@/g, (_, idx) => links[Number(idx)] || "");
    html = html.replace(/@@CODEBLOCK_(\d+)@@/g, (_, idx) => codeBlocks[Number(idx)] || "");
    return html;
  }

  function setStatus(label, state = "idle", hint = "") {
    statusText.textContent = label;
    if (hint) statusHint.textContent = hint;
    arcReactor.classList.remove("listening", "thinking", "speaking");
    if (state !== "idle") {
      arcReactor.classList.add(state);
    }
  }

  function updateEngineBadge() {
    const key = (localStorage.getItem(STORAGE_KEYS.apiKey) || "").trim();
    const demo = demoModeToggle.checked || !key;
    if (demo) {
      engineBadge.textContent = "Demo Mode";
      engineBadge.classList.remove("live");
    } else {
      engineBadge.textContent = `Gemini Live • ${modelSelect.value}`;
      engineBadge.classList.add("live");
    }
  }

  function appendMessage(role, content, options = {}) {
    const { tag = "", tagClass = "", sources = [], isError = false, voiceText = "" } = options;
    const wrapper = document.createElement("article");
    wrapper.className = `msg ${role}${isError ? " error" : ""}`;

    const meta = document.createElement("div");
    meta.className = "msg-meta";
    const sender = document.createElement("span");
    sender.className = "msg-sender";
    sender.textContent = role === "user" ? "YOU" : "J.A.R.V.I.S.";
    meta.appendChild(sender);

    if (tag) {
      const badge = document.createElement("span");
      badge.className = `msg-tag${tagClass ? " " + tagClass : ""}`;
      badge.textContent = tag;
      meta.appendChild(badge);
    }

    if (role === "assistant" && "speechSynthesis" in window) {
      const speakBtn = document.createElement("button");
      speakBtn.type = "button";
      speakBtn.className = "speak-msg-btn";
      speakBtn.textContent = "🔊 Speak";
      speakBtn.title = "Play or stop this reply aloud";
      const textToRead = voiceText || stripForSpeech(content);
      speakBtn.addEventListener("click", () => {
        if (activeSpeakBtn === speakBtn && window.speechSynthesis.speaking) {
          stopSpeaking();
          return;
        }
        speakText(textToRead, { force: true, button: speakBtn });
      });
      meta.appendChild(speakBtn);
    }

    const body = document.createElement("div");
    body.className = "msg-body";
    body.innerHTML = role === "user" ? `<p>${escapeHTML(content)}</p>` : renderMarkdown(content);

    wrapper.appendChild(meta);
    wrapper.appendChild(body);

    if (sources && sources.length) {
      const sBox = document.createElement("div");
      sBox.className = "sources-box";
      const sTitle = document.createElement("div");
      sTitle.className = "sources-title";
      sTitle.textContent = "Live Web Sources:";
      const sLinks = document.createElement("div");
      sLinks.className = "sources-links";

      sources.slice(0, 6).forEach((s) => {
        if (!s.link) return;
        const a = document.createElement("a");
        a.className = "source-pill";
        a.href = safeUrl(s.link);
        a.target = "_blank";
        a.rel = "noopener noreferrer";
        a.textContent = s.title || s.link;
        a.title = s.title || s.link;
        sLinks.appendChild(a);
      });

      if (sLinks.children.length) {
        sBox.appendChild(sTitle);
        sBox.appendChild(sLinks);
        wrapper.appendChild(sBox);
      }
    }

    chatLog.appendChild(wrapper);
    chatLog.scrollTop = chatLog.scrollHeight;
  }

  function renderMemories() {
    const query = memorySearch.value.trim().toLowerCase();
    const filtered = memories.filter(
      (m) =>
        m.category.toLowerCase().includes(query) ||
        m.information.toLowerCase().includes(query)
    );
    memoryList.innerHTML = "";
    if (!filtered.length) {
      memoryList.innerHTML = `<div class="empty-state">No memories saved yet.</div>`;
      return;
    }

    filtered.forEach((m) => {
      const card = document.createElement("div");
      card.className = "card-item";
      const content = document.createElement("div");
      content.innerHTML = `<div class="card-meta">${escapeHTML(m.category)}</div><div>${escapeHTML(m.information)}</div>`;
      const actions = document.createElement("div");
      actions.className = "card-actions";
      const del = document.createElement("button");
      del.className = "mini-btn del";
      del.type = "button";
      del.textContent = "✕";
      del.title = "Delete memory";
      del.onclick = () => {
        memories = memories.filter((x) => x.id !== m.id);
        saveJSON(STORAGE_KEYS.memories, memories);
        renderMemories();
      };
      actions.appendChild(del);
      card.appendChild(content);
      card.appendChild(actions);
      memoryList.appendChild(card);
    });
  }

  function renderTasks() {
    taskList.innerHTML = "";
    if (!tasks.length) {
      taskList.innerHTML = `<div class="empty-state">No tasks yet. Add one above or type /addtask.</div>`;
      return;
    }

    [...tasks].reverse().forEach((t) => {
      const isDone = t.status === "Completed";
      const card = document.createElement("div");
      card.className = `card-item${isDone ? " completed" : ""}`;
      const desc = t.description ? `<div class="card-sub">${escapeHTML(t.description)}</div>` : "";
      const due = t.due_date ? `<div class="card-sub">Due: ${escapeHTML(t.due_date)}</div>` : "";
      const content = document.createElement("div");
      content.innerHTML = `<div class="card-meta">#${t.id} &bull; ${escapeHTML(t.status)}</div><div class="card-title"><strong>${escapeHTML(t.title)}</strong></div>${desc}${due}`;

      const actions = document.createElement("div");
      actions.className = "card-actions";

      if (!isDone) {
        const doneBtn = document.createElement("button");
        doneBtn.className = "mini-btn done";
        doneBtn.type = "button";
        doneBtn.textContent = "✓";
        doneBtn.title = "Mark completed";
        doneBtn.onclick = () => {
          t.status = "Completed";
          saveJSON(STORAGE_KEYS.tasks, tasks);
          renderTasks();
        };
        actions.appendChild(doneBtn);
      }

      const delBtn = document.createElement("button");
      delBtn.className = "mini-btn del";
      delBtn.type = "button";
      delBtn.textContent = "✕";
      delBtn.title = "Delete task";
      delBtn.onclick = () => {
        tasks = tasks.filter((x) => x.id !== t.id);
        saveJSON(STORAGE_KEYS.tasks, tasks);
        renderTasks();
      };
      actions.appendChild(delBtn);

      card.appendChild(content);
      card.appendChild(actions);
      taskList.appendChild(card);
    });
  }

  function applyServerAction(action) {
    if (!action || !action.type) return;
    if (action.type === "add_memory") {
      memories.push({
        id: nextId(memories),
        category: action.category || "General",
        information: action.information || "",
      });
      saveJSON(STORAGE_KEYS.memories, memories);
      renderMemories();
    } else if (action.type === "add_task") {
      tasks.push({
        id: nextId(tasks),
        title: action.title || "Untitled",
        description: action.description || "",
        due_date: action.due_date || "",
        status: "Pending",
      });
      saveJSON(STORAGE_KEYS.tasks, tasks);
      renderTasks();
    } else if (action.type === "complete_task") {
      const target = tasks.find((t) => t.id === action.task_id);
      if (target) {
        target.status = "Completed";
        saveJSON(STORAGE_KEYS.tasks, tasks);
        renderTasks();
      }
    } else if (action.type === "delete_task") {
      tasks = tasks.filter((t) => t.id !== action.task_id);
      saveJSON(STORAGE_KEYS.tasks, tasks);
      renderTasks();
    }
  }

  // Speech synthesis (TTS)
  function stripForSpeech(text) {
    return String(text || "")
      .replace(/```[\s\S]*?```/g, " code snippet omitted. ")
      .replace(/\[([^\]]+)\]\([^)]+\)/g, "$1")
      .replace(/https?:\/\/\S+/g, "")
      .replace(/[*_`#>~]+/g, " ")
      .replace(/\s+/g, " ")
      .trim();
  }

  function pickPreferredVoice() {
    if (!("speechSynthesis" in window)) return null;
    const voices = window.speechSynthesis.getVoices() || [];
    if (!voices.length) return null;
    const preferredNames = ["Google UK English Male", "Google US English", "Microsoft Guy", "Microsoft Mark", "Microsoft Aria", "Microsoft Zira"];
    for (const name of preferredNames) {
      const match = voices.find((v) => v.name.includes(name));
      if (match) return match;
    }
    return voices.find((v) => v.lang && v.lang.toLowerCase().startsWith("en")) || voices[0];
  }

  function syncVoiceReplyUI() {
    const enabled = Boolean(ttsToggle.checked);
    voiceReplyBtn.classList.toggle("active", enabled);
    voiceReplyBtn.setAttribute("aria-pressed", String(enabled));
    voiceReplyBtn.textContent = enabled ? "🔊 Voice Reply: ON" : "🔇 Voice Reply: OFF";
  }

  function setVoiceReplyEnabled(enabled) {
    ttsToggle.checked = Boolean(enabled);
    saveJSON(STORAGE_KEYS.ttsEnabled, Boolean(enabled));
    syncVoiceReplyUI();
    if (!enabled) stopSpeaking();
  }

  function resetSpeakButton() {
    if (activeSpeakBtn) {
      activeSpeakBtn.textContent = "🔊 Speak";
      activeSpeakBtn.classList.remove("speaking");
      activeSpeakBtn = null;
    }
  }

  function stopSpeaking() {
    if ("speechSynthesis" in window) {
      window.speechSynthesis.cancel();
    }
    resetSpeakButton();
    if (isVoiceActive) {
      setStatus("Listening...", "listening", "Speak your next question.");
    }
  }

  function speakText(text, options = {}) {
    const { force = false, button = null } = options;
    if ((!force && !ttsToggle.checked) || !("speechSynthesis" in window) || !text) return;
    stopSpeaking();
    const utterance = new SpeechSynthesisUtterance(text);
    const chosenVoice = pickPreferredVoice();
    if (chosenVoice) utterance.voice = chosenVoice;
    utterance.rate = parseFloat(speechRate.value) || 1.0;
    utterance.pitch = 1.0;
    activeSpeakBtn = button || null;
    if (activeSpeakBtn) {
      activeSpeakBtn.textContent = "⏹ Stop";
      activeSpeakBtn.classList.add("speaking");
    }
    utterance.onstart = () => setStatus("Speaking...", "speaking", "Press STOP or Esc to interrupt.");
    utterance.onend = () => {
      resetSpeakButton();
      if (isVoiceActive) {
        setStatus("Listening...", "listening", "Speak your next question.");
      } else {
        setStatus("Ready", "idle", "Auto Mode: chats personally, or surfs the web for news & stats.");
      }
    };
    utterance.onerror = () => {
      resetSpeakButton();
      setStatus("Ready", "idle");
    };
    window.speechSynthesis.speak(utterance);
  }

  // Speech recognition (STT)
  function initSpeechRecognition() {
    const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SpeechRec) return null;
    const rec = new SpeechRec();
    rec.lang = "en-US";
    rec.interimResults = false;
    rec.continuous = true;

    rec.onresult = (event) => {
      const last = event.results[event.results.length - 1];
      if (!last || !last.isFinal) return;
      const transcript = last[0].transcript.trim();
      if (!transcript) return;
      if (["stop jarvis", "exit", "goodbye"].includes(transcript.toLowerCase())) {
        stopAll();
        appendMessage("assistant", "Voice session stopped. I'm still here whenever you need me.");
        return;
      }
      sendMessage(transcript, true);
    };

    rec.onerror = (event) => {
      if (event.error === "no-speech" || event.error === "aborted") return;
      setStatus("Mic error", "idle", `Speech recognition error: ${event.error}`);
      isVoiceActive = false;
    };

    rec.onend = () => {
      if (isVoiceActive) {
        try {
          rec.start();
        } catch {
          isVoiceActive = false;
          setStatus("Ready", "idle");
        }
      }
    };

    return rec;
  }

  function startVoice() {
    if (!recognition) {
      recognition = initSpeechRecognition();
    }
    if (!recognition) {
      appendMessage(
        "assistant",
        "Your browser doesn't support Speech Recognition. Try **Chrome** or **Edge**, or type your message below.",
        { tag: "Voice" }
      );
      return;
    }
    stopSpeaking();
    // Automatically enable voice replies when starting a live voice session
    setVoiceReplyEnabled(true);
    isVoiceActive = true;
    try {
      recognition.start();
      setStatus("Listening...", "listening", "Say your question aloud (say 'stop jarvis' to end).");
    } catch {
      setStatus("Listening...", "listening");
    }
  }

  function stopAll() {
    isVoiceActive = false;
    if (recognition) {
      try { recognition.stop(); } catch {}
    }
    stopSpeaking();
    if (abortController) {
      abortController.abort();
      abortController = null;
    }
    isBusy = false;
    sendBtn.disabled = false;
    setStatus("Stopped", "idle", "Click START VOICE or send a text message to continue.");
  }

  async function sendMessage(text, fromVoice = false) {
    const trimmed = String(text || "").trim();
    if (!trimmed || isBusy) return;

    isBusy = true;
    sendBtn.disabled = true;
    stopSpeaking();

    appendMessage("user", trimmed, { tag: fromVoice ? "Voice" : activeMode.toUpperCase() });
    setStatus(
      activeMode === "personal"
        ? "Thinking..."
        : activeMode === "code"
        ? "Thinking..."
        : activeMode === "search"
        ? "Surfing the web..."
        : "Analyzing...",
      "thinking",
      activeMode === "personal"
        ? "Continuing personal conversation..."
        : activeMode === "search"
        ? "Searching & reading live web pages..."
        : "Adapting: personal chat vs live web search..."
    );

    const userKey = (localStorage.getItem(STORAGE_KEYS.apiKey) || "").trim();
    abortController = new AbortController();

    try {
      const response = await fetch("/api/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        signal: abortController.signal,
        body: JSON.stringify({
          message: trimmed,
          mode: activeMode,
          history: chatHistory.slice(-10),
          memories,
          tasks,
          api_key: userKey || null,
          model: modelSelect.value,
          demo_mode: demoModeToggle.checked || !userKey,
        }),
      });

      const data = await response.json();
      if (!response.ok) {
        throw new Error(data.detail || "Request failed.");
      }

      applyServerAction(data.action);

      const engineTag =
        data.engine === "gemini"
          ? "Gemini Live"
          : data.engine === "web_agent"
          ? "Live Web"
          : data.engine === "demo"
          ? "Demo"
          : "Local";

      let intentLabel = "";
      let tagClass = "";
      if (data.intent === "personal") {
        intentLabel = "Personal Chat";
        tagClass = "personal";
      } else if (data.intent === "news_stats") {
        intentLabel = data.pages_processed > 0
          ? `News & Stats • ${data.pages_processed} page${data.pages_processed === 1 ? "" : "s"} read`
          : "News & Stats • Web";
        tagClass = "web";
      } else if (data.intent === "factual") {
        intentLabel = "Web Lookup";
        tagClass = "web";
      } else if (data.intent === "code") {
        intentLabel = "Code";
      }

      const tag = intentLabel ? `${engineTag} • ${intentLabel}` : engineTag;

      appendMessage("assistant", data.reply, {
        tag,
        tagClass,
        sources: data.sources,
        voiceText: data.voice_text,
      });

      chatHistory.push({ role: "user", text: trimmed });
      chatHistory.push({ role: "assistant", text: data.reply });
      chatHistory = chatHistory.slice(-20);

      if (ttsToggle.checked) {
        speakText(data.voice_text);
      } else {
        setStatus("Ready", "idle", "Tip: click 'Speak' on any reply or toggle Voice Reply ON.");
      }
    } catch (err) {
      if (err.name === "AbortError") {
        setStatus("Stopped", "idle");
      } else {
        appendMessage("assistant", err.message || "Something went wrong.", { isError: true, tag: "Error" });
        setStatus("Ready", "idle", "Check your API key or try Demo Mode.");
      }
    } finally {
      isBusy = false;
      sendBtn.disabled = false;
      abortController = null;
    }
  }

  // Event listeners
  chatForm.addEventListener("submit", (e) => {
    e.preventDefault();
    const val = messageInput.value;
    messageInput.value = "";
    sendMessage(val, false);
  });

  voiceReplyBtn.addEventListener("click", () => {
    setVoiceReplyEnabled(!ttsToggle.checked);
  });
  startVoiceBtn.addEventListener("click", startVoice);
  stopBtn.addEventListener("click", stopAll);

  clearChatBtn.addEventListener("click", () => {
    chatLog.innerHTML = "";
    chatHistory = [];
    showWelcome();
  });

  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      stopAll();
    }
  });

  document.querySelectorAll(".mode-pill").forEach((pill) => {
    pill.addEventListener("click", () => {
      document.querySelectorAll(".mode-pill").forEach((p) => p.classList.remove("active"));
      pill.classList.add("active");
      activeMode = pill.dataset.mode;
    });
  });

  document.querySelectorAll(".chip").forEach((chip) => {
    chip.addEventListener("click", () => {
      sendMessage(chip.dataset.prompt, false);
    });
  });

  document.querySelectorAll(".tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".tab-btn").forEach((b) => {
        b.classList.remove("active");
        b.setAttribute("aria-selected", "false");
      });
      document.querySelectorAll(".tab-pane").forEach((p) => p.classList.remove("active"));
      btn.classList.add("active");
      btn.setAttribute("aria-selected", "true");
      document.getElementById(`tab-${btn.dataset.tab}`).classList.add("active");
    });
  });

  openDrawerBtn.addEventListener("click", () => sideDrawer.classList.add("open"));
  closeDrawerBtn.addEventListener("click", () => sideDrawer.classList.remove("open"));

  // Memory form
  memoryForm.addEventListener("submit", (e) => {
    e.preventDefault();
    const cat = memoryCategory.value.trim();
    const info = memoryInfo.value.trim();
    if (!cat || !info) return;
    memories.push({ id: nextId(memories), category: cat, information: info });
    saveJSON(STORAGE_KEYS.memories, memories);
    memoryCategory.value = "";
    memoryInfo.value = "";
    renderMemories();
  });
  memorySearch.addEventListener("input", renderMemories);

  // Task form
  taskForm.addEventListener("submit", (e) => {
    e.preventDefault();
    const title = taskTitle.value.trim();
    if (!title) return;
    tasks.push({
      id: nextId(tasks),
      title,
      description: taskDesc.value.trim(),
      due_date: taskDue.value || "",
      status: "Pending",
    });
    saveJSON(STORAGE_KEYS.tasks, tasks);
    taskTitle.value = "";
    taskDesc.value = "";
    taskDue.value = "";
    renderTasks();
  });

  // Settings
  saveKeyBtn.addEventListener("click", () => {
    const key = apiKeyInput.value.trim();
    if (!key) return;
    localStorage.setItem(STORAGE_KEYS.apiKey, key);
    demoModeToggle.checked = false;
    saveJSON(STORAGE_KEYS.demoMode, false);
    apiKeyInput.value = "";
    apiKeyInput.placeholder = "Key saved in this browser";
    updateEngineBadge();
    appendMessage("assistant", "Your **Gemini API key** has been saved privately in this browser. Live Gemini AI mode is now active!", { tag: "Settings" });
  });

  clearKeyBtn.addEventListener("click", () => {
    localStorage.removeItem(STORAGE_KEYS.apiKey);
    demoModeToggle.checked = true;
    saveJSON(STORAGE_KEYS.demoMode, true);
    apiKeyInput.value = "";
    apiKeyInput.placeholder = "Paste AIza... key from Google AI Studio";
    updateEngineBadge();
    appendMessage("assistant", "API key cleared. Switched back to **Demo Mode**.", { tag: "Settings" });
  });

  demoModeToggle.addEventListener("change", () => {
    saveJSON(STORAGE_KEYS.demoMode, demoModeToggle.checked);
    updateEngineBadge();
  });

  modelSelect.addEventListener("change", () => {
    localStorage.setItem(STORAGE_KEYS.model, modelSelect.value);
    updateEngineBadge();
  });

  ttsToggle.addEventListener("change", () => {
    setVoiceReplyEnabled(ttsToggle.checked);
  });

  speechRate.addEventListener("input", () => {
    speechRateVal.textContent = speechRate.value;
    localStorage.setItem(STORAGE_KEYS.speechRate, speechRate.value);
  });

  function showWelcome() {
    appendMessage(
      "assistant",
      "Hello! I am **J.A.R.V.I.S.**, running in **Adaptive Auto Mode**.\n\n" +
      "- **Personal Chat**: chat normally and I'll continue your personal conversation using your memories & history.\n" +
      "- **News & Stats**: ask about news, live scores, stats, weather, or prices and I'll automatically **surf the web** for you.\n" +
      "- **Voice Reply Anytime**: toggle **Voice Reply: ON** at the top, click **Speak** on any reply, or press **START VOICE** for hands-free talk.\n" +
      "- **Full Gemini AI**: add your own free Gemini API key in **Settings** (stored only in your browser).",
      { tag: "System Online • Auto Mode", tagClass: "personal" }
    );
  }

  function init() {
    const savedKey = (localStorage.getItem(STORAGE_KEYS.apiKey) || "").trim();
    if (savedKey) {
      apiKeyInput.placeholder = "Key saved in this browser";
    }
    const savedDemo = loadJSON(STORAGE_KEYS.demoMode, !savedKey);
    demoModeToggle.checked = savedKey ? Boolean(savedDemo) : true;

    const savedModel = localStorage.getItem(STORAGE_KEYS.model);
    if (savedModel) modelSelect.value = savedModel;

    const savedTts = loadJSON(STORAGE_KEYS.ttsEnabled, false);
    ttsToggle.checked = Boolean(savedTts);
    syncVoiceReplyUI();

    if ("speechSynthesis" in window && typeof window.speechSynthesis.onvoiceschanged !== "undefined") {
      window.speechSynthesis.onvoiceschanged = () => pickPreferredVoice();
    }

    const savedRate = localStorage.getItem(STORAGE_KEYS.speechRate);
    if (savedRate) {
      speechRate.value = savedRate;
      speechRateVal.textContent = savedRate;
    }

    renderMemories();
    renderTasks();
    updateEngineBadge();
    showWelcome();
  }

  init();
})();
