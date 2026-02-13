"""Tests for contextctl CLI."""

from contextshield.cli import main


class TestKeyGen:
    """contextctl keygen command."""

    def test_keygen(self, tmp_path, capsys):
        main(["keygen", "--out", str(tmp_path), "--kid", "test-key"])
        captured = capsys.readouterr()
        assert "test-key" in captured.out

        # Check files created
        assert (tmp_path / "test-key.private.pem").exists()
        assert (tmp_path / "test-key.public.pem").exists()

    def test_keygen_permissions(self, tmp_path):
        main(["keygen", "--out", str(tmp_path), "--kid", "perm-test"])
        private_key = tmp_path / "perm-test.private.pem"
        # Private key should be 600
        assert oct(private_key.stat().st_mode)[-3:] == "600"

    def test_keygen_auto_kid(self, tmp_path, capsys):
        main(["keygen", "--out", str(tmp_path)])
        captured = capsys.readouterr()
        assert "key-" in captured.out


class TestRotate:
    """contextctl rotate command."""

    def test_rotate_creates_new_keypair(self, tmp_path, capsys):
        main(
            [
                "rotate",
                "--out",
                str(tmp_path),
                "--old-kid",
                "key-old",
                "--new-kid",
                "key-new",
            ]
        )
        captured = capsys.readouterr()
        assert "key-new" in captured.out
        assert "rotation plan" in captured.out.lower()
        assert (tmp_path / "key-new.private.pem").exists()
