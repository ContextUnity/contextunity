"""Tests for the Persona Engine."""

import pytest
from contextunity.zero.persona import (
    BUILTIN_TEMPLATES,
    Persona,
    PersonaEngine,
    PersonaTemplate,
)


class TestPersonaTemplate:
    """Test PersonaTemplate dataclass."""

    def test_builtin_templates_exist(self):
        """Verify builtin templates are defined."""
        assert "neutral" in BUILTIN_TEMPLATES
        assert "professional" in BUILTIN_TEMPLATES
        assert "creative" in BUILTIN_TEMPLATES
        assert "medical_ua" in BUILTIN_TEMPLATES

    def test_medical_ua_is_ukrainian(self):
        """Verify medical_ua template uses Ukrainian."""
        tmpl = BUILTIN_TEMPLATES["medical_ua"]
        assert tmpl.language == "uk"
        assert "українською" in tmpl.system_prompt

    def test_template_immutable(self):
        """PersonaTemplate is frozen — no mutation."""
        tmpl = PersonaTemplate(name="test", system_prompt="hello")
        with pytest.raises(AttributeError):
            tmpl.name = "changed"  # type: ignore[misc]


class TestPersona:
    """Test active Persona instances."""

    def test_inject_into_prompt(self):
        """Verify prompt injection prepends system prompt."""
        tmpl = PersonaTemplate(name="test", system_prompt="Be helpful.")
        persona = Persona(template=tmpl)

        result = persona.inject_into_prompt("What is 2+2?")
        assert result.startswith("Be helpful.")
        assert "What is 2+2?" in result

    def test_inject_no_system_prompt(self):
        """If no system prompt, return user prompt unchanged."""
        tmpl = PersonaTemplate(name="empty", system_prompt="")
        persona = Persona(template=tmpl)

        result = persona.inject_into_prompt("Hello")
        assert result == "Hello"

    def test_custom_traits_override(self):
        """Custom traits override template traits."""
        tmpl = PersonaTemplate(name="test", traits={"tone": "formal", "lang": "en"})
        persona = Persona(template=tmpl, custom_traits={"tone": "casual"})

        assert persona.get_trait("tone") == "casual"  # overridden
        assert persona.get_trait("lang") == "en"  # from template
        assert persona.get_trait("missing", "default") == "default"


class TestPersonaEngine:
    """Test PersonaEngine template management."""

    def test_list_templates(self):
        """Engine starts with builtin templates."""
        engine = PersonaEngine()
        names = engine.list_templates()

        assert "neutral" in names
        assert "professional" in names

    def test_register_custom_template(self):
        """Custom templates can be registered."""
        engine = PersonaEngine()
        custom = PersonaTemplate(
            name="custom",
            display_name="Custom",
            system_prompt="I am custom.",
        )
        engine.register_template(custom)

        assert "custom" in engine.list_templates()
        assert engine.get_template("custom") is custom

    def test_create_persona(self):
        """Create active persona from template."""
        engine = PersonaEngine()
        persona = engine.create_persona("professional", session_id="sess1")

        assert persona.name == "professional"
        assert persona.session_id == "sess1"

    def test_create_persona_unknown_raises(self):
        """Creating persona from unknown template raises KeyError."""
        engine = PersonaEngine()
        with pytest.raises(KeyError, match="not_real"):
            engine.create_persona("not_real")

    def test_active_persona_tracking(self):
        """Engine tracks active personas by session."""
        engine = PersonaEngine()
        engine.create_persona("neutral", session_id="s1")

        assert engine.get_active_persona("s1") is not None
        assert engine.get_active_persona("s2") is None

    def test_deactivate_persona(self):
        """Deactivating persona removes it from tracking."""
        engine = PersonaEngine()
        engine.create_persona("neutral", session_id="s1")
        engine.deactivate_persona("s1")

        assert engine.get_active_persona("s1") is None

    def test_switch_persona(self):
        """Switch replaces active persona."""
        engine = PersonaEngine()
        engine.create_persona("neutral", session_id="s1")
        new = engine.switch_persona("s1", "professional")

        assert new.name == "professional"
        active = engine.get_active_persona("s1")
        assert active is not None
        assert active.name == "professional"
