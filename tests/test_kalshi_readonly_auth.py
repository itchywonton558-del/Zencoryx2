import base64
import io
import unittest
from urllib.error import URLError

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from tools.kalshi_readonly_auth import HOST, PATH, NoRedirect, check


class Response(io.BytesIO):
    def __init__(self, body, status=200):
        super().__init__(body)
        self.status = status


class Opener:
    def __init__(self, body=b'{"balance": 100}', status=200):
        self.body, self.status, self.request = body, status, None

    def open(self, request, timeout):
        self.request = request
        assert timeout == 15
        return Response(self.body, self.status)


class AuthTest(unittest.TestCase):
    def setUp(self):
        self.key = Ed25519PrivateKey.generate()
        self.pem = self.key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()

    def test_signed_demo_get_only(self):
        client = Opener()
        self.assertTrue(check('test-id', self.pem, client, now=1234))
        request = client.request
        self.assertEqual(request.full_url, HOST + PATH)
        self.assertEqual(request.get_method(), 'GET')
        self.assertIsNone(request.data)
        headers = dict(request.header_items())
        self.key.public_key().verify(base64.b64decode(headers['Kalshi-access-signature']), f'1234000GET{PATH}'.encode())
        self.assertEqual(headers['Kalshi-access-timestamp'], '1234000')

    def test_fail_closed(self):
        self.assertFalse(check('', self.pem, Opener()))
        self.assertFalse(check('id', 'invalid', Opener()))
        for body, status in [(b'{}', 200), (b'{"balance": true}', 200), (b'not json', 200), (b'{"balance": 1}', 401)]:
            self.assertFalse(check('id', self.pem, Opener(body, status)))
        class Failed:
            def open(self, *args, **kwargs):
                raise URLError('private details must not escape')
        self.assertFalse(check('id', self.pem, Failed()))

    def test_redirects_refused(self):
        self.assertIsNone(NoRedirect().redirect_request(None, None, 302, '', {}, 'https://example.com/'))


if __name__ == '__main__':
    unittest.main()
