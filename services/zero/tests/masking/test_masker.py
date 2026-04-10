"""Tests for PIIMasker — text and DataFrame masking."""

import pytest
from contextunity.zero.masking.config import EntityRule, MaskingConfig
from contextunity.zero.masking.masker import PIIMasker
from contextunity.zero.masking.store import MappingStore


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
                pattern=r"[A-Z][a-z']+\s+[A-Z]\.[A-Z]\.",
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
        text = "Doctor Smith J.D. performed an examination"
        masked = masker.mask_text(text)
        assert "Smith J.D." not in masked
        assert "DOC_" in masked

    def test_mask_patient_code(self, masker):
        text = "Patient 1234567890 was admitted"
        masked = masker.mask_text(text)
        assert "1234567890" not in masked
        assert "PAT_" in masked

    def test_mask_multiple_entities(self, masker):
        text = "Doctor Smith J.D. and doctor Brown A.K. examined patient 1234567890"
        masked = masker.mask_text(text)
        assert "Smith J.D." not in masked
        assert "Brown A.K." not in masked
        assert "1234567890" not in masked
        assert masked.count("DOC_") == 2
        assert masked.count("PAT_") == 1

    def test_consistent_masking(self, masker):
        text = "Smith J.D. examined. Then Smith J.D. discharged"
        masked = masker.mask_text(text)
        # Same name → same token
        tokens = [w for w in masked.split() if w.startswith("DOC_")]
        assert len(tokens) == 2
        assert tokens[0] == tokens[1]

    def test_no_pii_unchanged(self, masker):
        text = "General quarterly report"
        masked = masker.mask_text(text)
        assert masked == text

    def test_empty_text(self, masker):
        assert masker.mask_text("") == ""
        assert masker.mask_text(None) is None


class TestSingleValueMasking:
    """Mask individual values."""

    def test_mask_value(self, masker):
        token = masker.mask_value("Smith J.D.", "doctor", "DOC")
        assert token.startswith("DOC_")


class TestDataFrameMasking:
    """Mask PII in pandas DataFrames."""

    @pytest.fixture
    def df_config(self):
        return MaskingConfig(
            column_rules={
                "doctor": EntityRule(entity_type="doctor", prefix="DOC"),
                "patient_code": EntityRule(entity_type="patient", prefix="PAT"),
            },
            drop_columns=["tax_id"],
            transform_columns={"age": "age_bucket"},
        )

    def test_mask_dataframe(self, store, df_config):
        pd = pytest.importorskip("pandas")
        df = pd.DataFrame(
            {
                "doctor": ["Smith J.D.", "Brown A.K."],
                "patient_code": ["123", "456"],
                "tax_id": ["1111111111", "2222222222"],
                "age": [23, 45],
                "diagnosis": ["Gastritis", "Pharyngitis"],
            }
        )

        masker = PIIMasker(store=store, config=df_config)
        masked = masker.mask_dataframe(df)

        # Column rules applied
        assert "Smith J.D." not in masked["doctor"].values
        assert all(v.startswith("DOC_") for v in masked["doctor"])
        assert all(v.startswith("PAT_") for v in masked["patient_code"])

        # Drop columns
        assert "tax_id" not in masked.columns

        # Transform columns
        assert masked["age"].iloc[0] == "20-29"
        assert masked["age"].iloc[1] == "40-49"

        # Non-PII unchanged
        assert "Gastritis" in masked["diagnosis"].values

    def test_original_unchanged(self, store, df_config):
        pd = pytest.importorskip("pandas")
        df = pd.DataFrame({"doctor": ["Smith J.D."]})
        masker = PIIMasker(store=store, config=df_config)
        masker.mask_dataframe(df)
        assert df["doctor"].iloc[0] == "Smith J.D."  # Original not modified


class TestDictMasking:
    """Mask PII values in dicts."""

    def test_mask_dict(self, store):
        config = MaskingConfig(
            column_rules={
                "name": EntityRule(entity_type="doctor", prefix="DOC"),
            },
        )
        masker = PIIMasker(store=store, config=config)
        result = masker.mask_dict({"name": "Smith J.D.", "score": 42})
        assert result["name"].startswith("DOC_")
        assert result["score"] == 42
