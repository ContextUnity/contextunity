"""
Custom AI Translator for wagtail-localize using OpenAI/Claude.

Usage in settings.py:
    WAGTAIL_LOCALIZE_MACHINE_TRANSLATOR = {
        "CLASS": "src.core.translators.OpenAITranslator",
        "OPTIONS": {
            "API_KEY": env("OPENAI_API_KEY", default=""),
            "MODEL": "gpt-4o",
        },
    }
"""

from wagtail_localize.machine_translators.base import BaseMachineTranslator
from django.conf import settings
import httpx


class OpenAITranslator(BaseMachineTranslator):
    """Machine translator using OpenAI GPT models."""
    
    display_name = "OpenAI GPT"
    
    def translate(self, source_locale, target_locale, strings):
        """
        Translate strings from source to target locale using OpenAI.
        
        Args:
            source_locale: The source locale (e.g., Locale with language_code='uk')
            target_locale: The target locale (e.g., Locale with language_code='en')
            strings: List of StringValue objects to translate
        
        Returns:
            Dict mapping StringValue -> translated string
        """
        api_key = self.options.get("API_KEY", "")
        model = self.options.get("MODEL", "gpt-4o-mini")
        
        if not api_key:
            raise ValueError("OPENAI_API_KEY not configured")
        
        # Language names for the prompt
        source_lang = self._get_language_name(source_locale.language_code)
        target_lang = self._get_language_name(target_locale.language_code)
        
        translations = {}
        
        for string_value in strings:
            text = string_value.render_text()
            
            if not text.strip():
                translations[string_value] = ""
                continue
            
            # Translate using OpenAI
            translated = self._translate_text(
                api_key, model, text, source_lang, target_lang
            )
            translations[string_value] = translated
        
        return translations
    
    def _translate_text(self, api_key, model, text, source_lang, target_lang):
        """Call OpenAI API to translate text."""
        prompt = f"""Translate the following text from {source_lang} to {target_lang}.
Keep the same formatting (HTML tags, markdown, etc.) if present.
Only output the translation, nothing else.

Text to translate:
{text}"""

        response = httpx.post(
            "https://api.openai.com/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": model,
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0.3,
            },
            timeout=30.0,
        )
        
        response.raise_for_status()
        data = response.json()
        return data["choices"][0]["message"]["content"].strip()
    
    def _get_language_name(self, code):
        """Convert language code to full name."""
        names = {
            "uk": "Ukrainian",
            "en": "English", 
            "de": "German",
            "fr": "French",
            "es": "Spanish",
            "pl": "Polish",
            "it": "Italian",
        }
        return names.get(code, code)


class ClaudeTranslator(BaseMachineTranslator):
    """Machine translator using Anthropic Claude."""
    
    display_name = "Claude AI"
    
    def translate(self, source_locale, target_locale, strings):
        api_key = self.options.get("API_KEY", "")
        model = self.options.get("MODEL", "claude-3-5-sonnet-20241022")
        
        if not api_key:
            raise ValueError("ANTHROPIC_API_KEY not configured")
        
        source_lang = self._get_language_name(source_locale.language_code)
        target_lang = self._get_language_name(target_locale.language_code)
        
        translations = {}
        
        for string_value in strings:
            text = string_value.render_text()
            
            if not text.strip():
                translations[string_value] = ""
                continue
            
            translated = self._translate_text(
                api_key, model, text, source_lang, target_lang
            )
            translations[string_value] = translated
        
        return translations
    
    def _translate_text(self, api_key, model, text, source_lang, target_lang):
        prompt = f"""Translate the following text from {source_lang} to {target_lang}.
Keep the same formatting if present. Only output the translation.

{text}"""

        response = httpx.post(
            "https://api.anthropic.com/v1/messages",
            headers={
                "x-api-key": api_key,
                "anthropic-version": "2023-06-01",
                "Content-Type": "application/json",
            },
            json={
                "model": model,
                "max_tokens": 4096,
                "messages": [{"role": "user", "content": prompt}],
            },
            timeout=30.0,
        )
        
        response.raise_for_status()
        data = response.json()
        return data["content"][0]["text"].strip()
    
    def _get_language_name(self, code):
        names = {
            "uk": "Ukrainian", "en": "English", "de": "German",
            "fr": "French", "es": "Spanish", "pl": "Polish",
        }
        return names.get(code, code)
