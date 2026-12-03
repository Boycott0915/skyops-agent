import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from skyops.core.config import Settings
from skyops.security.oidc import OIDCVerifier

pytestmark = pytest.mark.integration


def test_oidc_verifier_fetches_jwks_over_real_http() -> None:
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    private_pem = private.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode()
    jwk = jwt.algorithms.RSAAlgorithm.to_jwk(private.public_key(), as_dict=True)
    jwk.update({"kid": "jwks-test", "use": "sig", "alg": "RS256"})

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):  # type: ignore[no-untyped-def]
            body = json.dumps({"keys": [jwk]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):  # type: ignore[no-untyped-def]
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        settings = Settings(
            _env_file=None,
            oidc_required=True,
            oidc_issuer="https://issuer.test",
            oidc_audience="skyops-api",
            oidc_jwks_url=f"http://127.0.0.1:{server.server_port}/certs",
        )
        now = int(time.time())
        token = jwt.encode(
            {
                "sub": "jwks-user",
                "iat": now,
                "exp": now + 300,
                "iss": "https://issuer.test",
                "aud": "skyops-api",
            },
            private_pem,
            algorithm="RS256",
            headers={"kid": "jwks-test"},
        )
        principal = OIDCVerifier(settings).verify(token)
        assert principal.subject == "jwks-user"
    finally:
        server.shutdown()
        thread.join(timeout=5)
