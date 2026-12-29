import hashlib
import hmac
import ipaddress

from argon2 import PasswordHasher
from argon2.exceptions import Argon2Error, InvalidHashError

from core.config import SECRET_KEY

_hasher = PasswordHasher()
# Checked when an email is unknown, so a wrong email takes as long as a wrong password.
_DUMMY_HASH = _hasher.hash("no such user")


def network_of(address: str) -> str:
    """One value per network. IPv6 is cut to its /64, because devices change the rest."""
    try:
        ip = ipaddress.ip_address(address.split("%")[0])
    except ValueError:
        return address
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    if ip.is_loopback:
        return "loopback"
    if isinstance(ip, ipaddress.IPv6Address):
        return str(ipaddress.ip_network((ip, 64), strict=False))
    return str(ip)


def keyed_hash(purpose: str, value: str) -> str:
    """The database stores this, never the address or device details themselves."""
    return hmac.new(SECRET_KEY, f"{purpose}|{value}".encode(), hashlib.sha256).hexdigest()


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def check_password(password: str, stored: str | None) -> bool:
    try:
        return _hasher.verify(stored or _DUMMY_HASH, password) and stored is not None
    except (Argon2Error, InvalidHashError):
        return False
