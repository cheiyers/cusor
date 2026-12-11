from app.security import JWTError, create_access_token, jwt_decode, jwt_encode
from app.config import settings


def test_token_roundtrip():
    token = create_access_token("admin", "master_data")
    payload = jwt_decode(token, settings.secret_key)
    assert payload["sub"] == "admin"
    assert payload["role"] == "master_data"


def test_token_rejects_tampering():
    token = jwt_encode({"sub": "admin", "role": "master_data", "exp": 4102444800}, settings.secret_key)
    bad = token[:-2] + ("A" if token[-2] != "A" else "B") + token[-1]
    try:
        jwt_decode(bad, settings.secret_key)
        assert False, "tampered token should fail"
    except JWTError:
        pass
