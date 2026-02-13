/**
 * Wagtail Translation Toggle
 * 
 * Adds flag toggle buttons next to translatable fields.
 * 
 * For Brand/Technology pages:
 *   - name: 🇬🇧 EN ↔ 📝 Original
 *   - slug: 🇬🇧 EN ↔ 📝 Original
 * 
 * For description:
 *   - 🇺🇦 UK ↔ 🇬🇧 EN (and other configured languages)
 * 
 * Translations stored in hidden 'translations' JSONField.
 */

(function () {
    'use strict';

    const FLAGS = {
        'en': '🇬🇧',
        'uk': '🇺🇦',
        'de': '🇩🇪',
        'fr': '🇫🇷',
        'original': '📝'
    };

    let availableLanguages = ['uk', 'en'];
    let translationsData = {};

    // Load from API
    async function loadLanguages() {
        try {
            const resp = await fetch('/api/languages/');
            if (resp.ok) {
                const data = await resp.json();
                if (data.languages?.length > 0) {
                    availableLanguages = data.languages;
                }
            }
        } catch (e) {
            console.log('[i18n] Using defaults:', availableLanguages);
        }
    }

    function isBrandOrTechPage() {
        const path = window.location.pathname;
        return path.includes('/brand/') || path.includes('/technology/');
    }

    function getTranslationsField() {
        return document.querySelector('textarea[name="translations"], input[name="translations"]');
    }

    function loadTranslations() {
        const field = getTranslationsField();
        if (field?.value) {
            try {
                translationsData = JSON.parse(field.value) || {};
            } catch (e) {
                translationsData = {};
            }
        }
    }

    function saveTranslations() {
        const field = getTranslationsField();
        if (field) {
            // Clean empty
            const clean = {};
            for (const [lang, data] of Object.entries(translationsData)) {
                const nonEmpty = {};
                for (const [k, v] of Object.entries(data || {})) {
                    if (v && v.toString().trim()) nonEmpty[k] = v;
                }
                if (Object.keys(nonEmpty).length) clean[lang] = nonEmpty;
            }
            field.value = JSON.stringify(clean);
        }
    }

    function createToggleButton(fieldName, langs, currentLang) {
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'i18n-toggle';
        btn.dataset.field = fieldName;
        btn.dataset.lang = currentLang;
        btn.dataset.langs = JSON.stringify(langs);
        btn.innerHTML = FLAGS[currentLang] || '🌐';
        btn.title = `Current: ${currentLang.toUpperCase()}`;

        Object.assign(btn.style, {
            display: 'inline-flex',
            alignItems: 'center',
            justifyContent: 'center',
            width: '36px',
            height: '36px',
            padding: '0',
            border: '1px solid #ccc',
            borderRadius: '4px',
            background: '#fff',
            cursor: 'pointer',
            fontSize: '18px',
            marginLeft: '8px',
            flexShrink: '0'
        });

        btn.addEventListener('mouseenter', () => btn.style.background = '#f0f0f0');
        btn.addEventListener('mouseleave', () => btn.style.background = '#fff');

        return btn;
    }

    function addToggleToTextField(fieldName, langs) {
        const input = document.querySelector(`input[name="${fieldName}"]`);
        if (!input || input.dataset.i18nInit) return;

        input.dataset.i18nInit = 'true';
        input.dataset.primaryValue = input.value || '';

        const wrapper = input.closest('.w-field__input') || input.parentNode;
        wrapper.style.display = 'flex';
        wrapper.style.alignItems = 'center';

        const btn = createToggleButton(fieldName, langs, langs[0]);

        btn.addEventListener('click', (e) => {
            e.preventDefault();
            const current = btn.dataset.lang;
            const langList = JSON.parse(btn.dataset.langs);
            const idx = langList.indexOf(current);
            const next = langList[(idx + 1) % langList.length];

            // Save current
            if (current === langList[0]) {
                input.dataset.primaryValue = input.value;
            } else {
                translationsData[current] = translationsData[current] || {};
                translationsData[current][fieldName] = input.value;
                saveTranslations();
            }

            // Switch
            btn.dataset.lang = next;
            btn.innerHTML = FLAGS[next] || '🌐';
            btn.title = `Current: ${next.toUpperCase()}`;

            // Load new
            if (next === langList[0]) {
                input.value = input.dataset.primaryValue || '';
                input.style.background = '';
            } else {
                input.value = translationsData[next]?.[fieldName] || '';
                input.style.background = '#fffef5';
            }
        });

        // Has translation indicator
        loadTranslations();
        const hasOther = langs.slice(1).some(l => translationsData[l]?.[fieldName]);
        btn.style.opacity = hasOther ? '1' : '0.5';

        wrapper.appendChild(btn);
    }

    function addToggleToRichText(fieldName, langs) {
        // Find the Draftail wrapper
        const fieldWrapper = document.querySelector(`[data-field="${fieldName}"]`) ||
            document.querySelector(`.w-field[data-field-name="${fieldName}"]`);
        if (!fieldWrapper || fieldWrapper.dataset.i18nInit) return;

        fieldWrapper.dataset.i18nInit = 'true';

        // Find label row to add button there
        const label = fieldWrapper.querySelector('.w-field__label');
        if (!label) return;

        label.style.display = 'flex';
        label.style.alignItems = 'center';
        label.style.justifyContent = 'space-between';

        const btn = createToggleButton(fieldName, langs, langs[0]);
        btn.style.marginLeft = 'auto';

        // Get the hidden textarea that stores value
        const hiddenTextarea = fieldWrapper.querySelector(`textarea[name="${fieldName}"]`);

        btn.addEventListener('click', (e) => {
            e.preventDefault();
            const current = btn.dataset.lang;
            const langList = JSON.parse(btn.dataset.langs);
            const idx = langList.indexOf(current);
            const next = langList[(idx + 1) % langList.length];

            if (hiddenTextarea) {
                // Save current
                if (current === langList[0]) {
                    hiddenTextarea.dataset.primaryValue = hiddenTextarea.value;
                } else {
                    translationsData[current] = translationsData[current] || {};
                    translationsData[current][fieldName] = hiddenTextarea.value;
                    saveTranslations();
                }

                // Switch
                btn.dataset.lang = next;
                btn.innerHTML = FLAGS[next] || '🌐';
                btn.title = `Current: ${next.toUpperCase()}`;

                // Load new - for Draftail need to trigger React update
                if (next === langList[0]) {
                    // Restore primary - this is tricky with Draftail
                    // For now just show a message
                    alert(`Switch to ${next.toUpperCase()} - save first then edit in that language`);
                } else {
                    alert(`Switch to ${next.toUpperCase()} - save first then edit translation`);
                }
            }
        });

        loadTranslations();
        const hasOther = langs.slice(1).some(l => translationsData[l]?.[fieldName]);
        btn.style.opacity = hasOther ? '1' : '0.5';

        label.appendChild(btn);
    }

    function init() {
        loadLanguages().then(() => {
            loadTranslations();

            if (isBrandOrTechPage()) {
                // Name and slug: EN ↔ Original
                addToggleToTextField('name', ['en', 'original']);
                addToggleToTextField('slug', ['en', 'original']);
            }

            // Description: Primary language ↔ others
            // For now just UK ↔ EN
            addToggleToRichText('description', availableLanguages);
        });
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', init);
    } else {
        init();
    }

    // Save on form submit
    document.addEventListener('submit', (e) => {
        if (e.target.matches('form')) {
            saveTranslations();
        }
    });

})();
