/**
 * FindTrack AI — GitHub Pages documentation site behaviour.
 * 1. Dark/light theme with localStorage persistence + system preference.
 * 2. Mobile navigation toggle.
 * 3. Scroll-spy highlight of the active section in the nav.
 * Static only — no PHP/MySQL dependency, works on GitHub Pages.
 */
(function () {
    "use strict";

    /* ------------------------------ theme ------------------------------ */
    var root = document.documentElement;
    var toggle = document.getElementById("themeToggle");
    var STORAGE_KEY = "findtrack-docs-theme";

    function applyTheme(theme) {
        root.setAttribute("data-theme", theme);
        if (toggle) toggle.textContent = theme === "dark" ? "☀️" : "🌙";
    }

    var stored = null;
    try { stored = localStorage.getItem(STORAGE_KEY); } catch (e) { /* private mode */ }
    var prefersDark = window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches;
    applyTheme(stored || (prefersDark ? "dark" : "light"));

    if (toggle) {
        toggle.addEventListener("click", function () {
            var next = root.getAttribute("data-theme") === "dark" ? "light" : "dark";
            applyTheme(next);
            try { localStorage.setItem(STORAGE_KEY, next); } catch (e) { /* ignore */ }
        });
    }

    /* --------------------------- mobile nav ---------------------------- */
    var navToggle = document.getElementById("navToggle");
    var navMenu = document.getElementById("navMenu");
    if (navToggle && navMenu) {
        navToggle.addEventListener("click", function () {
            var open = navMenu.classList.toggle("open");
            navToggle.setAttribute("aria-expanded", open ? "true" : "false");
        });
        // close the menu after tapping a link (mobile)
        navMenu.addEventListener("click", function (event) {
            if (event.target.tagName === "A") {
                navMenu.classList.remove("open");
                navToggle.setAttribute("aria-expanded", "false");
            }
        });
    }

    /* ----------------------------- scroll spy --------------------------- */
    var sections = Array.prototype.slice.call(document.querySelectorAll("section[id]"));
    var links = Array.prototype.slice.call(document.querySelectorAll(".nav__menu a"));

    function onScroll() {
        var current = null;
        for (var i = 0; i < sections.length; i++) {
            var rect = sections[i].getBoundingClientRect();
            if (rect.top <= 140 && rect.bottom > 140) {
                current = sections[i].id;
                break;
            }
        }
        links.forEach(function (link) {
            var isActive = current && link.getAttribute("href") === "#" + current;
            link.style.color = isActive ? "var(--brand)" : "";
            link.style.background = isActive ? "var(--bg-alt)" : "";
        });
    }

    window.addEventListener("scroll", onScroll, { passive: true });
    window.addEventListener("resize", onScroll);
    onScroll();
})();
