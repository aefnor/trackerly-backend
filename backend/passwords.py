import hashlib
from secrets import compare_digest, token_hex


def _derive(password: str, salt: str) -> str:
    return hashlib.scrypt(
        password.encode(), salt=bytes.fromhex(salt), n=32768, r=8, p=3, maxmem=64 * 1024 * 1024,
    ).hex()


def hash_password(password: str) -> str:
    salt = token_hex(16)
    return f"scrypt:{salt}:{_derive(password, salt)}"


def verify_password(password: str, stored: str) -> bool:
    if not stored.startswith("scrypt:"):
        return compare_digest(hashlib.sha256(password.encode()).hexdigest(), stored)
    try:
        _, salt, digest = stored.split(":")
        return compare_digest(_derive(password, salt), digest)
    except ValueError:
        return False
