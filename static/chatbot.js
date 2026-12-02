(() => {
    const STORAGE_KEY = "ciphers_chat_state_v1";
    const API_URL = "/api/chatbot/";

    const root = document.getElementById("ciphersChatRoot");
    if (!root) return;

    const launcher = document.getElementById("ciphersChatLauncher");
    const win = document.getElementById("ciphersChatWindow");
    const minBtn = document.getElementById("ciphersChatMinimize");
    const closeBtn = document.getElementById("ciphersChatClose");
    const messagesEl = document.getElementById("ciphersChatMessages");
    const suggestionsEl = document.getElementById("ciphersChatSuggestions");
    const errorEl = document.getElementById("ciphersChatError");
    const form = document.getElementById("ciphersChatForm");
    const input = document.getElementById("ciphersChatInput");
    const sendBtn = document.getElementById("ciphersChatSend");
    const subtitleEl = document.getElementById("ciphersChatSubtitle");

    const defaultSuggestions = [
        "Visiting Hours",
        "Ticket Prices",
        "Upcoming Events",
        "How to Book",
        "My Bookings",
        "Cancellation Policy",
    ];

    let state = loadState();

    function getCookie(name) {
        const value = `; ${document.cookie}`;
        const parts = value.split(`; ${name}=`);
        if (parts.length === 2) return decodeURIComponent(parts.pop().split(";").shift());
        return "";
    }

    function getCsrfToken() {
        const meta = document.querySelector('meta[name="csrf-token"]');
        if (meta && meta.getAttribute("content")) {
            return meta.getAttribute("content");
        }
        return getCookie("csrftoken");
    }

    function loadState() {
        try {
            const raw = sessionStorage.getItem(STORAGE_KEY);
            if (raw) {
                const parsed = JSON.parse(raw);
                if (parsed && Array.isArray(parsed.messages)) {
                    return parsed;
                }
            }
        } catch (err) {
            // Ignore storage access errors
        }
        return {
            open: false,
            minimized: false,
            sessionId: null,
            modeLabel: "Museum Guide & Ticketing",
            messages: [
                {
                    role: "bot",
                    text: "Welcome to Ciphers Museum! Ask me about visiting hours, ticket prices, exhibitions, events, booking steps, or your booking status.",
                    links: [
                        { label: "Book Tickets", url: "/book/" },
                        { label: "Museum Timing", url: "/time/" },
                    ],
                },
            ],
            suggestions: defaultSuggestions,
        };
    }

    function saveState() {
        try {
            sessionStorage.setItem(STORAGE_KEY, JSON.stringify(state));
        } catch (err) {
            // Ignore quota errors
        }
    }

    function showError(msg) {
        if (!msg) {
            errorEl.style.display = "none";
            errorEl.textContent = "";
            return;
        }
        errorEl.textContent = msg;
        errorEl.style.display = "block";
    }

    function scrollToBottom() {
        messagesEl.scrollTop = messagesEl.scrollHeight;
    }

    function renderMessages() {
        messagesEl.innerHTML = "";
        state.messages.forEach((item) => {
            const bubble = document.createElement("div");
            bubble.className = `ciphers-msg ${item.role === "user" ? "ciphers-msg-user" : "ciphers-msg-bot"}`;
            bubble.textContent = item.text;

            if (Array.isArray(item.links) && item.links.length) {
                const linksWrap = document.createElement("div");
                linksWrap.className = "ciphers-msg-links";
                item.links.forEach((lnk) => {
                    if (lnk && typeof lnk.url === "string" && lnk.url.startsWith("/")) {
                        const a = document.createElement("a");
                        a.className = "ciphers-msg-link";
                        a.href = lnk.url;
                        a.textContent = lnk.label || lnk.url;
                        linksWrap.appendChild(a);
                    }
                });
                if (linksWrap.children.length) {
                    bubble.appendChild(linksWrap);
                }
            }
            messagesEl.appendChild(bubble);
        });
        scrollToBottom();
    }

    function renderSuggestions(list) {
        suggestionsEl.innerHTML = "";
        const items = Array.isArray(list) && list.length ? list : defaultSuggestions;
        items.forEach((label) => {
            const btn = document.createElement("button");
            btn.type = "button";
            btn.className = "ciphers-chip";
            btn.textContent = label;
            btn.addEventListener("click", () => {
                sendMessage(label);
            });
            suggestionsEl.appendChild(btn);
        });
    }

    function syncWindowState() {
        win.classList.toggle("is-hidden", !state.open);
        win.classList.toggle("is-minimized", Boolean(state.minimized));
        launcher.setAttribute("aria-expanded", String(Boolean(state.open)));
        minBtn.setAttribute("aria-label", state.minimized ? "Restore chat" : "Minimize chat");
        minBtn.textContent = state.minimized ? "+" : "−";
        subtitleEl.textContent = state.modeLabel || "Museum Guide & Ticketing";
    }

    function appendTypingIndicator() {
        const el = document.createElement("div");
        el.className = "ciphers-typing";
        el.id = "ciphersTypingIndicator";
        el.setAttribute("aria-label", "Assistant is typing");
        el.innerHTML = "<span></span><span></span><span></span>";
        messagesEl.appendChild(el);
        scrollToBottom();
    }

    function removeTypingIndicator() {
        const el = document.getElementById("ciphersTypingIndicator");
        if (el) el.remove();
    }

    async function sendMessage(rawText) {
        const text = (rawText || "").trim();
        if (!text) {
            showError("Please enter a message before sending.");
            return;
        }
        if (text.length > 500) {
            showError("Message is too long (maximum 500 characters).");
            return;
        }

        showError("");
        if (!state.open || state.minimized) {
            state.open = true;
            state.minimized = false;
            syncWindowState();
        }

        state.messages.push({ role: "user", text });
        renderMessages();
        saveState();

        input.value = "";
        input.disabled = true;
        sendBtn.disabled = true;
        appendTypingIndicator();

        try {
            const response = await fetch(API_URL, {
                method: "POST",
                credentials: "same-origin",
                headers: {
                    "Content-Type": "application/json",
                    "X-CSRFToken": getCsrfToken(),
                },
                body: JSON.stringify({
                    message: text,
                    session_id: state.sessionId,
                }),
            });

            const data = await response.json().catch(() => ({}));
            removeTypingIndicator();

            if (!response.ok) {
                const errMsg = data.error || "Unable to reach the assistant. Please try again.";
                showError(errMsg);
                return;
            }

            if (data.session_id) {
                state.sessionId = data.session_id;
            }
            if (data.mode === "dialogflow") {
                state.modeLabel = "Powered by Dialogflow ES";
            } else if (data.mode === "local_mock") {
                state.modeLabel = "Local Dev Assistant";
            }

            state.messages.push({
                role: "bot",
                text: data.reply || "I'm here to help with Ciphers Museum!",
                links: data.links || [],
            });
            state.suggestions = data.suggestions || defaultSuggestions;

            syncWindowState();
            renderMessages();
            renderSuggestions(state.suggestions);
            saveState();
        } catch (err) {
            removeTypingIndicator();
            showError("Network error while contacting the chatbot. Please check your connection.");
        } finally {
            input.disabled = false;
            sendBtn.disabled = false;
            input.focus();
        }
    }

    launcher.addEventListener("click", () => {
        state.open = !state.open;
        if (state.open) state.minimized = false;
        syncWindowState();
        saveState();
        if (state.open) {
            scrollToBottom();
            input.focus();
        }
    });

    minBtn.addEventListener("click", () => {
        state.minimized = !state.minimized;
        syncWindowState();
        saveState();
    });

    closeBtn.addEventListener("click", () => {
        state.open = false;
        state.minimized = false;
        syncWindowState();
        saveState();
    });

    form.addEventListener("submit", (e) => {
        e.preventDefault();
        sendMessage(input.value);
    });

    renderMessages();
    renderSuggestions(state.suggestions);
    syncWindowState();
})();
