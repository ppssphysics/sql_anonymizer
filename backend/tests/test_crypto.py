import pytest
from cryptography.fernet import Fernet

from app.crypto import Cipher, CryptoError, validate_keys


def test_round_trip_and_ciphertext_hides_plaintext():
    c = Cipher(Fernet.generate_key().decode())
    token = c.encrypt_text("SELECT CustomerName FROM dbo.Customers")
    assert b"Customers" not in token
    assert c.decrypt_text(token) == "SELECT CustomerName FROM dbo.Customers"
    assert c.encrypt_text("x") != c.encrypt_text("x")  # random IV


def test_wrong_key_fails_cleanly():
    token = Cipher(Fernet.generate_key().decode()).encrypt(b"secret mapping")
    with pytest.raises(CryptoError) as exc:
        Cipher(Fernet.generate_key().decode()).decrypt(token)
    assert "secret" not in str(exc.value)


def test_tampered_data_is_rejected():
    c = Cipher(Fernet.generate_key().decode())
    token = bytearray(c.encrypt(b"data"))
    token[-5] ^= 1
    with pytest.raises(CryptoError):
        c.decrypt(bytes(token))


def test_key_rotation():
    old, new = Fernet.generate_key().decode(), Fernet.generate_key().decode()
    stored = Cipher(old).encrypt(b"stored before rotation")
    rotated = Cipher(f"{new},{old}")
    assert rotated.decrypt(stored) == b"stored before rotation"  # old data still readable
    fresh = rotated.encrypt(b"after")
    assert Cipher(new).decrypt(fresh) == b"after"  # new data uses the first key
    with pytest.raises(CryptoError):
        Cipher(old).decrypt(fresh)


@pytest.mark.parametrize("bad", ["", " , ", "short", "x" * 44])
def test_invalid_keys_are_rejected_without_echoing_them(bad):
    with pytest.raises(CryptoError) as exc:
        validate_keys(bad)
    if bad.strip(", "):
        assert bad not in str(exc.value)
