"""TUI configuration redaction contracts."""

from contextunity.cli.tui.config import _dynamic_fragment, _mask_secret_value


def test_security_value_uses_constant_non_reversible_redaction() -> None:
    secret = "prefix-and-suffix-must-never-reach-the-tui"

    rendered = _mask_secret_value(secret)

    assert rendered == "[redacted]"
    assert secret[:2] not in rendered
    assert secret[-6:] not in rendered
    assert _mask_secret_value("") == "[redacted]"


def test_dynamic_config_fragment_is_bounded_redacted_and_markup_literal() -> None:
    rendered = _dynamic_fragment("[bold]token=super-secret[/bold] " + "x" * 300)

    assert "super-secret" not in rendered
    assert r"\[bold]" in rendered
    assert len(rendered) <= 250
