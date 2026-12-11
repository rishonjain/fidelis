"""Password hashing (scrypt from the standard library) and session tokens."""
import hashlib
import hmac
import os
import secrets


def hash_pw(pw):
    salt = os.urandom(16)
    return salt.hex() + ":" + hashlib.scrypt(pw.encode(), salt=salt, n=2**14, r=8, p=1).hex()


def check_pw(pw, stored):
    salt, h = stored.split(":")
    return hmac.compare_digest(hashlib.scrypt(pw.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=1).hex(), h)


def new_token():
    return secrets.token_urlsafe(32)
