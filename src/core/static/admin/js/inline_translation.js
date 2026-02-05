/**
 * Django Admin Inline Translation Toggle
 * 
 * Dynamic multi-language support:
 * - Languages loaded from API (LanguageSettings)
 * - Supports N languages simultaneously
 * - Brand pages: EN canonical ↔ Original
 * - Other pages: EN ↔ any configured language
 */

(function () {
    'use strict';

    const translationsData = window.TRANSLATIONS_DATA || {};
    const translatableFields = window.TRANSLATABLE_FIELDS || [];

    const FLAGS = {
        'en': '🇬🇧', 'uk': '🇺🇦', 'de': '🇩🇪', 'fr': '🇫🇷',
        'es': '🇪🇸', 'pl': '🇵🇱', 'it': '🇮🇹', 'pt': '🇵🇹',
        'ja': '🇯🇵', 'zh': '🇨🇳', 'ko': '🇰🇷', 'ar': '🇸🇦',
        'original': '📝'
    };

    const PLACEHOLDERS = {
        'en': 'English (canonical)',
        'uk': 'Введіть український переклад...',
        'de': 'Deutsche Übersetzung eingeben...',
        'fr': 'Entrez la traduction française...',
        'es': 'Ingrese la traducción al español...',
        'pl': 'Wprowadź polskie tłumaczenie...',
        'original': 'Enter original (non-English) name...'
    };

    // Languages (will be populated from API or window)
    let availableLanguages = window.AVAILABLE_LANGUAGES || ['en', 'uk'];

    function isBrandPage() {
        return window.location.pathname.includes('/brand/');
    }

    function getNextLanguage(currentLang) {
        if (isBrandPage()) {
            return currentLang === 'en' ? 'original' : 'en';
        }

        const idx = availableLanguages.indexOf(currentLang);
        if (idx === -1 || idx === availableLanguages.length - 1) {
            return availableLanguages[0];
        }
        return availableLanguages[idx + 1];
    }

    function initTranslationToggles() {
        translatableFields.forEach(fieldName => {
            const input = document.getElementById('id_' + fieldName);
            if (!input) return;

            // Wrap input in flex container if needed
            if (!input.parentNode.classList.contains('flex-container')) {
                const wrapper = document.createElement('div');
                wrapper.className = 'flex-container';
                input.parentNode.insertBefore(wrapper, input);
                wrapper.appendChild(input);
            }

            const wrapper = input.parentNode;

            // Skip if already has toggle
            if (wrapper.querySelector('.translation-toggle')) return;

            // Create toggle button
            const btn = document.createElement('button');
            btn.type = 'button';
            btn.className = 'translation-toggle';
            btn.dataset.field = fieldName;
            btn.dataset.lang = 'en';
            btn.innerHTML = FLAGS['en'];
            btn.title = 'English (canonical)';

            // Store original EN value
            input.dataset.enValue = input.value;

            // Check translations
            updateButtonOpacity(btn, fieldName, translationsData);

            btn.addEventListener('click', function (e) {
                e.preventDefault();
                toggleTranslation(this, input);
            });

            wrapper.appendChild(btn);
        });
    }

    function updateButtonOpacity(btn, fieldName, translations) {
        let hasAnyTranslation = false;

        if (isBrandPage()) {
            hasAnyTranslation = translations?.original?.[fieldName] ? true : false;
        } else {
            for (const lang of availableLanguages) {
                if (lang !== 'en' && translations?.[lang]?.[fieldName]) {
                    hasAnyTranslation = true;
                    break;
                }
            }
        }

        btn.style.opacity = hasAnyTranslation ? '1' : '0.5';
    }

    function toggleTranslation(btn, input) {
        const fieldName = btn.dataset.field;
        const currentLang = btn.dataset.lang;
        const nextLang = getNextLanguage(currentLang);

        // Save current value before switching
        if (currentLang === 'en') {
            input.dataset.enValue = input.value;
        } else {
            translationsData[currentLang] = translationsData[currentLang] || {};
            translationsData[currentLang][fieldName] = input.value;
        }

        // Load next language value
        let nextValue = '';
        if (nextLang === 'en') {
            nextValue = input.dataset.enValue || '';
        } else {
            const langData = translationsData[nextLang] || {};
            nextValue = langData[fieldName] || '';
        }

        input.value = nextValue;
        input.placeholder = PLACEHOLDERS[nextLang] || `Enter ${nextLang} translation...`;
        btn.innerHTML = FLAGS[nextLang] || nextLang.toUpperCase();
        btn.title = nextLang === 'en' ? 'English (canonical)' : nextLang;
        btn.dataset.lang = nextLang;

        if (nextLang === 'en') {
            input.classList.remove('translation-active');
        } else {
            input.classList.add('translation-active');
        }

        updateTranslationsField();
        updateButtonOpacity(btn, fieldName, translationsData);
    }

    function updateTranslationsField() {
        const translationsInput = document.getElementById('id_translations');
        if (!translationsInput) return;

        const toSave = {};

        for (const [lang, data] of Object.entries(translationsData)) {
            if (lang === 'en') continue;

            const filtered = {};
            for (const [k, v] of Object.entries(data)) {
                if (v && v.toString().trim() && k !== 'lang') {
                    filtered[k] = v;
                }
            }

            if (Object.keys(filtered).length > 0) {
                if (lang === 'original') {
                    filtered.lang = 'uk';
                }
                toSave[lang] = filtered;
            }
        }

        translationsInput.value = JSON.stringify(toSave);
    }

    // Save before form submit
    document.addEventListener('submit', function (e) {
        if (e.target.tagName === 'FORM') {
            translatableFields.forEach(fieldName => {
                const btn = document.querySelector(`.translation-toggle[data-field="${fieldName}"]`);
                const input = document.getElementById('id_' + fieldName);

                if (btn && input && btn.dataset.lang !== 'en') {
                    translationsData[btn.dataset.lang] = translationsData[btn.dataset.lang] || {};
                    translationsData[btn.dataset.lang][fieldName] = input.value;
                    input.value = input.dataset.enValue || '';
                }
            });
            updateTranslationsField();
        }
    });

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', initTranslationToggles);
    } else {
        initTranslationToggles();
    }
})();
