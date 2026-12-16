"""Verifies Ed25519 signing format vs Kalshi docs using a THROWAWAY key."""
import os, sys, unittest, base64
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))
try:
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives.serialization import Encoding, PrivateFormat, NoEncryption
    HAVE = True
except Exception:
    HAVE = False

@unittest.skipUnless(HAVE, "cryptography not installed (CI installs it)")
class TestSigning(unittest.TestCase):
    def test_ed25519_signature_verifies(self):
        k = Ed25519PrivateKey.generate()
        os.environ["KALSHI_PRIVATE_KEY_PEM"] = k.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption()).decode()
        from src.kalshi_client import sign_request
        h = sign_request("test-id", "GET", "/trade-api/v2/portfolio/orders?limit=5")
        msg = f'{h["KALSHI-ACCESS-TIMESTAMP"]}GET/trade-api/v2/portfolio/orders'.encode()
        k.public_key().verify(base64.b64decode(h["KALSHI-ACCESS-SIGNATURE"]), msg)  # raises on failure
        del os.environ["KALSHI_PRIVATE_KEY_PEM"]

if __name__ == "__main__":
    unittest.main()
