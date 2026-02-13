"""Tests for PIIMasker — text and DataFrame masking."""

import pytest

from contextshield.masking.config import EntityRule, MaskingConfig
from contextshield.masking.masker import PIIMasker
from contextshield.masking.store import MappingStore


@pytest.fixture
def store():
    return MappingStore(session_id="masker-test", db_path=":memory:")


@pytest.fixture
def text_config():
    """Config with regex patterns for text masking."""
    return MaskingConfig(
        text_entity_rules=[
            EntityRule(
                entity_type="doctor",
                prefix="DOC",
                pattern=r"[А-ЯІЇЄҐ][а-яіїєґ']+\s+[А-ЯІЇЄҐ]\.[А-ЯІЇЄҐ]\.",
            ),
            EntityRule(
                entity_type="patient_code",
                prefix="PAT",
                pattern=r"\b\d{10}\b",
            ),
        ],
    )


@pytest.fixture
def masker(store, text_config):
    return PIIMasker(store=store, config=text_config)


class TestTextMasking:
    """Mask PII in free text."""

    def test_mask_doctor_name(self, masker):
        text = "Лікар Іванов О.П. провів огляд"
        masked = masker.mask_text(text)
        assert "Іванов О.П." not in masked
        assert "DOC_" in masked

    def test_mask_patient_code(self, masker):
        text = "Пацієнт 1234567890 поступив"
        masked = masker.mask_text(text)
        assert "1234567890" not in masked
        assert "PAT_" in masked

    def test_mask_multiple_entities(self, masker):
        text = "Лікар Іванов О.П. та лікар Петренко І.М. оглянули пацієнта 1234567890"
        masked = masker.mask_text(text)
        assert "Іванов О.П." not in masked
        assert "Петренко І.М." not in masked
        assert "1234567890" not in masked
        assert masked.count("DOC_") == 2
        assert masked.count("PAT_") == 1

    def test_consistent_masking(self, masker):
        text = "Іванов О.П. оглянув. Потім Іванов О.П. виписав"
        masked = masker.mask_text(text)
        # Same name → same token
        tokens = [w for w in masked.split() if w.startswith("DOC_")]
        assert len(tokens) == 2
        assert tokens[0] == tokens[1]

    def test_no_pii_unchanged(self, masker):
        text = "Загальний звіт за квартал"
        masked = masker.mask_text(text)
        assert masked == text

    def test_empty_text(self, masker):
        assert masker.mask_text("") == ""
        assert masker.mask_text(None) is None


class TestSingleValueMasking:
    """Mask individual values."""

    def test_mask_value(self, masker):
        token = masker.mask_value("Іванов О.П.", "doctor", "DOC")
        assert token.startswith("DOC_")


class TestDataFrameMasking:
    """Mask PII in pandas DataFrames."""

    @pytest.fixture
    def df_config(self):
        return MaskingConfig(
            column_rules={
                "Лікар": EntityRule(entity_type="doctor", prefix="DOC"),
                "Код пацієнта": EntityRule(entity_type="patient", prefix="PAT"),
            },
            drop_columns=["РНОКПП"],
            transform_columns={"Вік": "age_bucket"},
        )

    def test_mask_dataframe(self, store, df_config):
        pd = pytest.importorskip("pandas")
        df = pd.DataFrame({
            "Лікар": ["Іванов О.П.", "Петренко І.М."],
            "Код пацієнта": ["123", "456"],
            "РНОКПП": ["1111111111", "2222222222"],
            "Вік": [23, 45],
            "Діагноз": ["Гастрит", "Фарингіт"],
        })

        masker = PIIMasker(store=store, config=df_config)
        masked = masker.mask_dataframe(df)

        # Column rules applied
        assert "Іванов О.П." not in masked["Лікар"].values
        assert all(v.startswith("DOC_") for v in masked["Лікар"])
        assert all(v.startswith("PAT_") for v in masked["Код пацієнта"])

        # Drop columns
        assert "РНОКПП" not in masked.columns

        # Transform columns
        assert masked["Вік"].iloc[0] == "20-29"
        assert masked["Вік"].iloc[1] == "40-49"

        # Non-PII unchanged
        assert "Гастрит" in masked["Діагноз"].values

    def test_original_unchanged(self, store, df_config):
        pd = pytest.importorskip("pandas")
        df = pd.DataFrame({"Лікар": ["Іванов О.П."]})
        masker = PIIMasker(store=store, config=df_config)
        masker.mask_dataframe(df)
        assert df["Лікар"].iloc[0] == "Іванов О.П."  # Original not modified


class TestDictMasking:
    """Mask PII values in dicts."""

    def test_mask_dict(self, store):
        config = MaskingConfig(
            column_rules={
                "name": EntityRule(entity_type="doctor", prefix="DOC"),
            },
        )
        masker = PIIMasker(store=store, config=config)
        result = masker.mask_dict({"name": "Іванов О.П.", "score": 42})
        assert result["name"].startswith("DOC_")
        assert result["score"] == 42
