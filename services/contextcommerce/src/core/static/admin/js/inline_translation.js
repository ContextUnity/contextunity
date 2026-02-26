/**
 * Django Admin Inline Translation Toggle
 * 
 * --- HOTFIX FOR JAZZMIN DROPDOWNS ---
 * Jazzmin 3.0.2 (AdminLTE + Bootstrap 5.3) does not bundle Popper.js properly.
 * This script injects Popper.js v2 into the DOM dynamically so that header dropdowns work.
 */
if (typeof window.Popper === 'undefined') {
    let script = document.createElement('script');
    script.src = "https://cdnjs.cloudflare.com/ajax/libs/popper.js/2.11.8/umd/popper.min.js";
    script.async = false;
    document.head.appendChild(script);
}

/**
 * 
 * Language-agnostic multi-language support:
 * - Primary language from LanguageSettings (default: Ukrainian)
 * - Translations stored for OTHER languages (en, de, fr, etc.)
 * - Toggle cycles through: Primary → Available translations
 * 
 * Supports two translation structures:
 * 1. Lang-first (preferred): {"en": {"title": "...", "description": "..."}}
 * 2. Field-first (legacy): {"title": {"en": "...", "uk": "..."}}
 * 
 * CKEditor 5 Support:
 * - Django-CKEditor-5 stores instances in `window.editors` object
 * - Access via `window.editors['id_' + fieldName]`
 */

(function () {
    'use strict';

    const translationsData = window.TRANSLATIONS_DATA || {};
    const translatableFields = window.TRANSLATABLE_FIELDS || [];

    // Languages from backend
    let availableLanguages = window.AVAILABLE_LANGUAGES || ['uk', 'en'];
    // First language is primary (from settings)
    let primaryLanguage = availableLanguages[0] || 'uk';

    const FLAGS = {
        'uk': '🇺🇦', 'en': '🇬🇧', 'de': '🇩🇪', 'fr': '🇫🇷',
        'es': '🇪🇸', 'pl': '🇵🇱', 'it': '🇮🇹', 'pt': '🇵🇹',
        'ja': '🇯🇵', 'zh': '🇨🇳', 'ko': '🇰🇷', 'ar': '🇸🇦',
        'nl': '🇳🇱', 'cs': '🇨🇿', 'sk': '🇸🇰', 'hu': '🇭🇺',
        'ro': '🇷🇴', 'bg': '🇧🇬', 'el': '🇬🇷', 'sv': '🇸🇪',
        'da': '🇩🇰', 'fi': '🇫🇮', 'no': '🇳🇴'
    };

    const LANGUAGE_NAMES = {
        'uk': 'Українська',
        'en': 'English',
        'de': 'Deutsch',
        'fr': 'Français',
        'es': 'Español',
        'pl': 'Polski',
        'it': 'Italiano',
        'pt': 'Português',
        'nl': 'Nederlands',
        'cs': 'Čeština',
        'sk': 'Slovenčina',
        'hu': 'Magyar',
        'ro': 'Română',
        'bg': 'Български',
        'el': 'Ελληνικά',
        'sv': 'Svenska',
        'da': 'Dansk',
        'fi': 'Suomi',
        'no': 'Norsk'
    };

    // Store for translation buffers per field
    const fieldBuffers = {};

    function getPlaceholder(lang) {
        const name = LANGUAGE_NAMES[lang] || lang;
        if (lang === primaryLanguage) {
            return `${name} (основна мова)`;
        }
        return `Введіть переклад: ${name}...`;
    }

    function getNextLanguage(currentLang) {
        const idx = availableLanguages.indexOf(currentLang);
        if (idx === -1 || idx === availableLanguages.length - 1) {
            return availableLanguages[0];
        }
        return availableLanguages[idx + 1];
    }

    /**
     * Get translation value from translationsData, supporting both structures
     */
    function getTranslation(fieldName, lang) {
        if (lang === primaryLanguage) {
            return '';
        }

        // Try lang-first: {"en": {"title": "..."}}
        if (translationsData[lang] && translationsData[lang][fieldName] !== undefined) {
            return translationsData[lang][fieldName];
        }

        // Try field-first: {"title": {"en": "..."}}
        if (translationsData[fieldName] && typeof translationsData[fieldName] === 'object'
            && translationsData[fieldName][lang] !== undefined) {
            return translationsData[fieldName][lang];
        }

        return '';
    }

    /**
     * Set translation value (saves in lang-first format)
     */
    function setTranslation(fieldName, lang, value) {
        if (lang === primaryLanguage) {
            return;
        }

        if (!translationsData[lang]) {
            translationsData[lang] = {};
        }
        translationsData[lang][fieldName] = value;
    }

    /**
     * Get CKEditor 5 instance for a field
     * Django-CKEditor-5 stores instances in window.editors
     */
    function getCKEditor(fieldId) {
        // Django-CKEditor-5 stores editors in window.editors
        if (window.editors && window.editors[fieldId]) {
            return window.editors[fieldId];
        }

        // Alternative: check the editable element
        const editable = document.querySelector(`#${fieldId} + .ck-editor .ck-editor__editable`);
        if (editable && editable.ckeditorInstance) {
            return editable.ckeditorInstance;
        }

        return null;
    }

    /**
     * Check if field has CKEditor
     */
    function hasCKEditor(fieldId) {
        return getCKEditor(fieldId) !== null;
    }

    /**
     * Get field value (supports regular inputs and CKEditor)
     */
    function getFieldValue(input) {
        const fieldId = input.id;
        const ckeditor = getCKEditor(fieldId);

        if (ckeditor) {
            try {
                return ckeditor.getData();
            } catch (e) {
                console.warn('CKEditor getData failed:', e);
                return input.value || '';
            }
        }
        return input.value || '';
    }

    /**
     * Set field value (supports regular inputs and CKEditor)
     */
    function setFieldValue(input, value) {
        const fieldId = input.id;
        const ckeditor = getCKEditor(fieldId);

        if (ckeditor) {
            try {
                ckeditor.setData(value || '');
            } catch (e) {
                console.warn('CKEditor setData failed:', e);
                input.value = value || '';
            }
        } else {
            input.value = value || '';
        }
    }

    function initTranslationToggles() {
        translatableFields.forEach(fieldName => {
            const fieldId = 'id_' + fieldName;
            const input = document.getElementById(fieldId);
            if (!input) return;

            const isCKEditor = hasCKEditor(fieldId);

            // Find appropriate container for the button
            let container;
            if (isCKEditor) {
                // For CKEditor - find the label or form row
                container = input.closest('.form-row') || input.closest('.field-' + fieldName);
                if (!container) {
                    container = input.parentNode;
                }
            } else {
                // Regular input - wrap in flex container
                if (!input.parentNode.classList.contains('flex-container')) {
                    const wrapper = document.createElement('div');
                    wrapper.className = 'flex-container';
                    wrapper.style.cssText = 'display: flex; align-items: center; gap: 8px;';
                    input.parentNode.insertBefore(wrapper, input);
                    wrapper.appendChild(input);
                }
                container = input.parentNode;
            }

            // Skip if already has toggle
            if (container.querySelector('.translation-toggle[data-field="' + fieldName + '"]')) return;

            // Initialize field buffer with primary value
            fieldBuffers[fieldName] = {
                primary: getFieldValue(input),
                translations: {}
            };

            // Pre-load translations from data
            for (const lang of availableLanguages) {
                if (lang !== primaryLanguage) {
                    const translation = getTranslation(fieldName, lang);
                    if (translation) {
                        fieldBuffers[fieldName].translations[lang] = translation;
                    }
                }
            }

            // Create toggle button
            const btn = document.createElement('button');
            btn.type = 'button';
            btn.className = 'translation-toggle';
            btn.dataset.field = fieldName;
            btn.dataset.lang = primaryLanguage;
            btn.innerHTML = FLAGS[primaryLanguage] || '🌐';
            btn.title = `${LANGUAGE_NAMES[primaryLanguage] || primaryLanguage} (основна мова)`;
            btn.style.cssText = `
                display: inline-flex;
                align-items: center;
                justify-content: center;
                width: 32px;
                height: 32px;
                padding: 0;
                margin-left: 8px;
                border: 1px solid #d1d5db;
                border-radius: 6px;
                background: #f9fafb;
                cursor: pointer;
                font-size: 18px;
                line-height: 1;
                transition: all 0.15s ease;
                flex-shrink: 0;
            `;

            btn.addEventListener('mouseenter', () => {
                btn.style.background = '#f3f4f6';
                btn.style.borderColor = '#9ca3af';
                btn.style.transform = 'scale(1.05)';
            });
            btn.addEventListener('mouseleave', () => {
                if (!btn.classList.contains('translation-active')) {
                    btn.style.background = '#f9fafb';
                    btn.style.borderColor = '#d1d5db';
                }
                btn.style.transform = 'scale(1)';
            });

            updateButtonOpacity(btn, fieldName);

            btn.addEventListener('click', function (e) {
                e.preventDefault();
                e.stopPropagation();
                toggleTranslation(this, input);
            });

            // Position button appropriately
            if (isCKEditor) {
                // For CKEditor, add to label row
                const label = container.querySelector('label');
                if (label) {
                    label.style.display = 'inline-flex';
                    label.style.alignItems = 'center';
                    label.style.gap = '8px';
                    label.appendChild(btn);
                } else {
                    container.insertBefore(btn, container.firstChild);
                }
            } else {
                container.appendChild(btn);
            }
        });
    }

    function updateButtonOpacity(btn, fieldName) {
        let hasAnyTranslation = false;

        for (const lang of availableLanguages) {
            if (lang !== primaryLanguage) {
                const translation = getTranslation(fieldName, lang);
                const buffered = fieldBuffers[fieldName]?.translations[lang];
                if ((translation && translation.trim()) || (buffered && buffered.trim())) {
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
        const currentValue = getFieldValue(input);

        if (currentLang === primaryLanguage) {
            fieldBuffers[fieldName].primary = currentValue;
        } else {
            fieldBuffers[fieldName].translations[currentLang] = currentValue;
            setTranslation(fieldName, currentLang, currentValue);
        }

        // Load next language value
        let nextValue = '';
        if (nextLang === primaryLanguage) {
            nextValue = fieldBuffers[fieldName].primary || '';
        } else {
            nextValue = fieldBuffers[fieldName].translations[nextLang] || getTranslation(fieldName, nextLang) || '';
        }

        setFieldValue(input, nextValue);

        // Update placeholder for regular inputs
        if (input.type !== 'hidden' && input.placeholder !== undefined) {
            input.placeholder = getPlaceholder(nextLang);
        }

        btn.innerHTML = FLAGS[nextLang] || nextLang.toUpperCase();
        btn.title = nextLang === primaryLanguage
            ? `${LANGUAGE_NAMES[nextLang] || nextLang} (основна мова)`
            : LANGUAGE_NAMES[nextLang] || nextLang;
        btn.dataset.lang = nextLang;

        // Visual feedback
        if (nextLang === primaryLanguage) {
            input.classList.remove('translation-active');
            btn.classList.remove('translation-active');
            btn.style.background = '#f9fafb';
            btn.style.borderColor = '#d1d5db';
            btn.style.boxShadow = 'none';
        } else {
            input.classList.add('translation-active');
            btn.classList.add('translation-active');
            btn.style.background = '#fef3c7';
            btn.style.borderColor = '#f59e0b';
            btn.style.boxShadow = '0 0 0 2px rgba(245, 158, 11, 0.2)';
        }

        updateTranslationsField();
        updateButtonOpacity(btn, fieldName);
    }

    function updateTranslationsField() {
        const translationsInput = document.getElementById('id_translations');
        if (!translationsInput) return;

        const toSave = {};

        // Merge from translationsData
        for (const [key, data] of Object.entries(translationsData)) {
            if (key === primaryLanguage) continue;
            // Skip field-first entries (those are legacy reads)
            if (translatableFields.includes(key)) continue;

            if (typeof data === 'object') {
                const filtered = {};
                for (const [k, v] of Object.entries(data)) {
                    if (v && v.toString().trim() && k !== 'lang') {
                        filtered[k] = v;
                    }
                }
                if (Object.keys(filtered).length > 0) {
                    toSave[key] = filtered;
                }
            }
        }

        // Also merge from field buffers
        for (const [fieldName, buffer] of Object.entries(fieldBuffers)) {
            for (const [lang, value] of Object.entries(buffer.translations || {})) {
                if (lang !== primaryLanguage && value && value.trim()) {
                    if (!toSave[lang]) toSave[lang] = {};
                    toSave[lang][fieldName] = value;
                }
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

                if (btn && input) {
                    const currentLang = btn.dataset.lang;
                    const currentValue = getFieldValue(input);

                    // Save current state
                    if (currentLang === primaryLanguage) {
                        fieldBuffers[fieldName].primary = currentValue;
                    } else {
                        fieldBuffers[fieldName].translations[currentLang] = currentValue;
                        setTranslation(fieldName, currentLang, currentValue);
                        // Restore primary value to main field before submit
                        setFieldValue(input, fieldBuffers[fieldName].primary || '');
                    }
                }
            });
            updateTranslationsField();
        }
    }, true);

    // Initialize on DOM ready
    function init() {
        // Wait a bit for CKEditor to initialize
        setTimeout(initTranslationToggles, 500);
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', init);
    } else {
        init();
    }

    // Re-initialize after dynamic content loads
    document.body.addEventListener('htmx:afterSwap', function () {
        setTimeout(initTranslationToggles, 300);
    });

    // MutationObserver to catch dynamically added CKEditor instances
    const observer = new MutationObserver(function (mutations) {
        let shouldReinit = false;
        mutations.forEach(function (mutation) {
            if (mutation.addedNodes.length) {
                mutation.addedNodes.forEach(node => {
                    if (node.nodeType === 1) {
                        if (node.classList &&
                            (node.classList.contains('ck-editor') ||
                                node.classList.contains('ck'))) {
                            shouldReinit = true;
                        }
                        if (node.querySelector && node.querySelector('.ck-editor')) {
                            shouldReinit = true;
                        }
                    }
                });
            }
        });
        if (shouldReinit) {
            setTimeout(initTranslationToggles, 300);
        }
    });

    observer.observe(document.body, { childList: true, subtree: true });
})();
