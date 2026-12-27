// Shared behaviour of the ContextUnity sites. base.html passes the URLs as data attributes.
const SITE = document.currentScript.dataset;

const menuBtn = document.getElementById("mobileMenuBtn");
const navLinks = document.getElementById("navLinks");
if (menuBtn && navLinks) {
  const setMenuOpen = (open) => {
    navLinks.classList.toggle("open", open);
    menuBtn.classList.toggle("is-open", open);
    menuBtn.setAttribute("aria-expanded", open ? "true" : "false");
  };
  menuBtn.addEventListener("click", (e) => {
    e.stopPropagation();
    setMenuOpen(!navLinks.classList.contains("open"));
  });
  navLinks.querySelectorAll("a").forEach((link) => {
    link.addEventListener("click", () => setMenuOpen(false));
  });
  document.addEventListener("click", (e) => {
    if (navLinks.classList.contains("open") && !navLinks.contains(e.target) && !menuBtn.contains(e.target)) {
      setMenuOpen(false);
    }
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && navLinks.classList.contains("open")) {
      setMenuOpen(false);
    }
  });
}

const themeToggle = document.getElementById("themeToggle");
if (themeToggle) {
  const syncThemeBtn = (theme) => {
    themeToggle.setAttribute("aria-pressed", theme === "light" ? "true" : "false");
    themeToggle.title = theme === "light" ? "Switch to dark theme" : "Switch to light theme";
    if (window.__syncHighlightTheme) {
      window.__syncHighlightTheme(theme);
    }
  };
  const getMode = () =>
    window.CuTheme
      ? window.CuTheme.get()
      : (document.documentElement.getAttribute("data-color-scheme") || "dark");
  syncThemeBtn(getMode());
  themeToggle.addEventListener("click", () => {
    const next = window.CuTheme
      ? window.CuTheme.toggle()
      : (getMode() === "light" ? "dark" : "light");
    if (!window.CuTheme) {
      document.documentElement.setAttribute("data-color-scheme", next);
      try {
        localStorage.setItem("cu-theme", next);
      } catch (e) {}
    }
    syncThemeBtn(next);
    if (window.__cuRenderMermaid) window.__cuRenderMermaid(true);
  });
}

document.querySelectorAll("[data-copy-target]").forEach((btn) => {
  btn.addEventListener("click", async () => {
    const el = document.getElementById(btn.dataset.copyTarget);
    if (!el) return;
    const text = el.dataset.rawCmd || el.textContent.replace(/^\$\s*/, "").trim();
    await navigator.clipboard.writeText(text);
    btn.classList.add("copied");
    setTimeout(() => {
      btn.classList.remove("copied");
    }, 1600);
  });
});

document.querySelectorAll("[data-copy-active-panel]").forEach((btn) => {
  btn.addEventListener("click", async () => {
    const box = btn.closest("[data-code-tabs]");
    const codeEl = box && box.querySelector("[data-code-panel].active code");
    if (!codeEl) return;
    await navigator.clipboard.writeText(codeEl.textContent.trim());
    btn.classList.add("copied");
    setTimeout(() => {
      btn.classList.remove("copied");
    }, 1600);
  });
});

// Sync channel switches across hero & bottom install widgets
document.querySelectorAll("[data-channel-name]").forEach((tab) => {
  tab.addEventListener("click", () => {
    const channel = tab.dataset.channelName;
    const cmd = tab.dataset.channelCmd;
    document.querySelectorAll("[data-channel-name]").forEach((t) => {
      const match = t.dataset.channelName === channel;
      t.classList.toggle("active", match);
      t.setAttribute("aria-pressed", match ? "true" : "false");
    });
    document.querySelectorAll("[data-install-cmd]").forEach((codeEl) => {
      codeEl.dataset.rawCmd = cmd;
      codeEl.innerHTML = '<span class="prompt-sign">$</span>' + cmd;
    });
  });
});

document.querySelectorAll("[data-gate-tab]").forEach((tab) => {
  tab.addEventListener("click", () => {
    const target = tab.dataset.gateTab;
    document.querySelectorAll("[data-gate-tab]").forEach((t) => {
      const active = t === tab;
      t.classList.toggle("active", active);
      t.setAttribute("aria-selected", active ? "true" : "false");
    });
    document.querySelectorAll("[data-gate-panel]").forEach((p) => {
      p.classList.toggle("active", p.dataset.gatePanel === target);
    });
  });
});

document.querySelectorAll("[data-code-tabs]").forEach((box) => {
  const tabs = box.querySelectorAll("[data-code-tab]");
  const panels = box.querySelectorAll("[data-code-panel]");
  tabs.forEach((tab) => {
    tab.addEventListener("click", () => {
      const target = tab.dataset.codeTab;
      tabs.forEach((t) => {
        const active = t === tab;
        t.classList.toggle("active", active);
        t.setAttribute("aria-selected", active ? "true" : "false");
      });
      panels.forEach((p) => {
        p.classList.toggle("active", p.dataset.codePanel === target);
      });
    });
  });
});

const docsNavToggle = document.getElementById("docsNavToggle");
const docsSidebarBody = document.getElementById("docsSidebarBody");
if (docsNavToggle && docsSidebarBody) {
  docsNavToggle.addEventListener("click", () => {
    const open = docsSidebarBody.classList.toggle("is-open");
    docsNavToggle.classList.toggle("is-open", open);
    docsNavToggle.setAttribute("aria-expanded", open ? "true" : "false");
  });
}

const filterInput = document.getElementById("sidebarFilter");
if (filterInput) {
  filterInput.addEventListener("input", () => {
    const q = filterInput.value.trim().toLowerCase();
    document.querySelectorAll(".sidebar-group").forEach((group) => {
      let visibleCount = 0;
      group.querySelectorAll(".sidebar-list > li").forEach((li) => {
        const topLink = li.querySelector(":scope > a");
        const label = topLink ? topLink.textContent : li.textContent;
        const match = label.toLowerCase().includes(q);
        li.style.display = match ? "" : "none";
        if (match) visibleCount += 1;
      });
      group.style.display = (!q || visibleCount > 0) ? "" : "none";
    });
  });
}

function wrapProseTables() {
  document.querySelectorAll(".prose table").forEach((table) => {
    if (table.parentElement && table.parentElement.classList.contains("table-scroll")) return;
    const wrapper = document.createElement("div");
    wrapper.className = "table-scroll";
    table.parentNode.insertBefore(wrapper, table);
    wrapper.appendChild(table);
  });
}
function enhanceProseCodeBlocks() {
  document.querySelectorAll(".prose pre").forEach((pre) => {
    if (pre.querySelector(".prose-copy-btn")) return;
    const code = pre.querySelector("code");
    if (!code) return;
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "prose-copy-btn";
    btn.textContent = "Copy";
    btn.setAttribute("aria-label", "Copy code block");
    btn.addEventListener("click", async () => {
      await navigator.clipboard.writeText(code.textContent || "");
      btn.textContent = "Copied";
      btn.classList.add("copied");
      setTimeout(() => {
        btn.textContent = "Copy";
        btn.classList.remove("copied");
      }, 1500);
    });
    pre.appendChild(btn);
  });
}
const MERMAID_SRC = "https://cdn.jsdelivr.net/npm/mermaid@11.4.1/dist/mermaid.esm.min.mjs";
let mermaidModule = null;
const currentMermaidTheme = () =>
  document.documentElement.getAttribute("data-theme") === "light" ? "default" : "dark";
async function renderMermaid(forceRerender) {
  // Zola emits ```mermaid fences as <pre><code data-lang="mermaid"> with highlight spans;
  // textContent recovers the original diagram source.
  document.querySelectorAll('.prose pre > code[data-lang="mermaid"]').forEach((code) => {
    const box = document.createElement("div");
    box.className = "mermaid";
    box.dataset.source = code.textContent;
    box.textContent = code.textContent;
    code.parentElement.replaceWith(box);
  });
  const boxes = document.querySelectorAll(".prose .mermaid");
  if (!boxes.length) return;
  if (forceRerender) {
    boxes.forEach((box) => {
      box.removeAttribute("data-processed");
      box.textContent = box.dataset.source || box.textContent;
    });
  }
  try {
    if (!mermaidModule) {
      mermaidModule = (await import(MERMAID_SRC)).default;
    }
    mermaidModule.initialize({ startOnLoad: false, securityLevel: "strict", theme: currentMermaidTheme() });
    await mermaidModule.run({ querySelector: ".prose .mermaid:not([data-processed])" });
  } catch (err) {
    console.warn("Mermaid rendering failed", err);
  }
}
window.__cuRenderMermaid = renderMermaid;

renderMermaid(false);
wrapProseTables();
enhanceProseCodeBlocks();

(function () {
  const sidebar = document.querySelector(".docs-sidebar");
  const mainArticle = document.querySelector(".docs-main");
  if (!sidebar || !mainArticle || !window.history || !window.DOMParser) return;

  const syncSidebarActive = (pathname) => {
    const norm = pathname.endsWith("/") ? pathname : pathname + "/";
    sidebar.querySelectorAll("a[href]").forEach((a) => {
      let hrefPath;
      try {
        hrefPath = new URL(a.href, window.location.origin).pathname;
      } catch (e) {
        return;
      }
      const normHref = hrefPath.endsWith("/") ? hrefPath : hrefPath + "/";
      const isMatch = normHref === norm;
      a.classList.toggle("active", isMatch);
      if (a.parentElement && a.parentElement.classList.contains("sidebar-item")) {
        a.parentElement.classList.toggle("is-active", isMatch);
      }
    });
  };

  const swapDocsPage = async (urlStr, push) => {
    try {
      const target = new URL(urlStr, window.location.origin);
      const res = await fetch(target.href, { credentials: "same-origin" });
      if (!res.ok) throw new Error("HTTP " + res.status);
      const html = await res.text();
      const parsed = new DOMParser().parseFromString(html, "text/html");
      const nextMain = parsed.querySelector(".docs-main");
      if (!nextMain) {
        window.location.href = target.href;
        return;
      }
      mainArticle.innerHTML = nextMain.innerHTML;
      const shell = document.querySelector(".docs-shell");
      const curToc = shell ? shell.querySelector(".docs-toc") : null;
      const nextToc = parsed.querySelector(".docs-toc");
      if (curToc && nextToc) {
        curToc.replaceWith(nextToc);
      } else if (curToc && !nextToc) {
        curToc.remove();
      } else if (!curToc && nextToc && shell) {
        shell.appendChild(nextToc);
      }
      document.title = parsed.title || document.title;
      if (push) {
        history.pushState({ docsSwap: true }, "", target.href);
      }
      syncSidebarActive(target.pathname);
      renderMermaid(false);
      wrapProseTables();
      enhanceProseCodeBlocks();
      if (docsSidebarBody && docsSidebarBody.classList.contains("is-open")) {
        docsSidebarBody.classList.remove("is-open");
        if (docsNavToggle) {
          docsNavToggle.classList.remove("is-open");
          docsNavToggle.setAttribute("aria-expanded", "false");
        }
      }
      if (target.hash) {
        const anchor = document.getElementById(decodeURIComponent(target.hash.slice(1)));
        if (anchor) {
          anchor.scrollIntoView({ behavior: "auto" });
          return;
        }
      }
      window.scrollTo(0, 0);
    } catch (err) {
      window.location.href = urlStr;
    }
  };

  document.addEventListener("click", (e) => {
    if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    const link = e.target.closest("a[href]");
    if (!link || link.target === "_blank" || link.hasAttribute("download")) return;
    let url;
    try {
      url = new URL(link.href, window.location.origin);
    } catch (err) {
      return;
    }
    if (url.origin !== window.location.origin) return;
    if (!url.pathname.startsWith("/docs/")) return;
    if (url.pathname === window.location.pathname && url.hash) return;
    e.preventDefault();
    swapDocsPage(url.href, true);
  });

  window.addEventListener("popstate", () => {
    if (window.location.pathname.startsWith("/docs/")) {
      swapDocsPage(window.location.href, false);
    }
  });
  window.__cuSwapDocsPage = swapDocsPage;
})();

(function () {
  const openBtn = document.getElementById("searchOpenBtn");
  const modal = document.getElementById("searchModal");
  const input = document.getElementById("searchInput");
  const resultsEl = document.getElementById("searchResults");
  if (!openBtn || !modal || !input || !resultsEl) return;

  let idx = null;
  let docsMap = null;
  let loadingPromise = null;

  const loadScript = (src) =>
    new Promise((resolve, reject) => {
      const s = document.createElement("script");
      s.src = src;
      s.onload = resolve;
      s.onerror = reject;
      document.head.appendChild(s);
    });

  const ensureIndex = () => {
    if (idx) return Promise.resolve();
    if (!loadingPromise) {
      loadingPromise = Promise.all([
        loadScript(SITE.searchLib),
        loadScript(SITE.searchIndex),
      ]).then(() => {
        if (window.elasticlunr && window.searchIndex) {
          idx = window.elasticlunr.Index.load(window.searchIndex);
          docsMap = window.searchIndex.documentStore.docs || {};
        }
      });
    }
    return loadingPromise;
  };

  const closeModal = () => {
    modal.hidden = true;
    document.body.style.overflow = "";
  };

  const openModal = async () => {
    modal.hidden = false;
    document.body.style.overflow = "hidden";
    input.focus();
    input.select();
    resultsEl.innerHTML = '<div class="search-empty">Loading index…</div>';
    try {
      await ensureIndex();
      renderResults(input.value);
    } catch (err) {
      resultsEl.innerHTML = '<div class="search-empty">Search index unavailable.</div>';
    }
  };

  const renderResults = (query) => {
    const q = query.trim();
    if (!q) {
      resultsEl.innerHTML = `<div class="search-empty">${SITE.searchHint}</div>`;
      return;
    }
    if (!idx || !docsMap) return;
    const hits = idx.search(q, { expand: true }).slice(0, 12);
    if (!hits.length) {
      resultsEl.innerHTML = '<div class="search-empty">No matching pages found.</div>';
      return;
    }
    resultsEl.innerHTML = "";
    hits.forEach((hit) => {
      const doc = docsMap[hit.ref];
      if (!doc) return;
      const a = document.createElement("a");
      a.className = "search-hit";
      a.href = hit.ref;
      const title = document.createElement("strong");
      title.textContent = doc.title || hit.ref;
      const pathSpan = document.createElement("span");
      pathSpan.textContent = new URL(hit.ref, window.location.origin).pathname;
      a.appendChild(title);
      a.appendChild(pathSpan);
      a.addEventListener("click", (e) => {
        closeModal();
        if (window.__cuSwapDocsPage && pathSpan.textContent.startsWith("/docs/") && document.querySelector(".docs-main")) {
          e.preventDefault();
          window.__cuSwapDocsPage(a.href, true);
        }
      });
      resultsEl.appendChild(a);
    });
  };

  openBtn.addEventListener("click", openModal);
  modal.addEventListener("click", (e) => {
    if (e.target === modal || e.target.hasAttribute("data-search-close")) closeModal();
  });
  input.addEventListener("input", () => renderResults(input.value));
  document.addEventListener("keydown", (e) => {
    const tag = document.activeElement ? document.activeElement.tagName : "";
    const isTyping = tag === "INPUT" || tag === "TEXTAREA" || (document.activeElement && document.activeElement.isContentEditable);
    if (e.key === "/" && !isTyping && !e.metaKey && !e.ctrlKey && !e.altKey) {
      e.preventDefault();
      openModal();
    } else if (e.key === "Escape" && !modal.hidden) {
      closeModal();
    }
  });
})();
