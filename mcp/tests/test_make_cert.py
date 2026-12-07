import os
import shutil
import socket
import ssl
import subprocess
import threading

import pytest

ROOT = os.path.join(os.path.dirname(__file__), "..", "..")


def test_device_certificate_passes_strict_verification(tmp_path):
    """Python 3.13 verifies strictly (VERIFY_X509_STRICT): the device
    certificate needs key identifiers, or the MCP server can't connect."""
    if not shutil.which("openssl"):
        pytest.skip("openssl not found")
    out = tmp_path / "cert"
    env = dict(os.environ, AI_KVM_CA_DIR=str(tmp_path / "ca"))
    subprocess.run(["bash", os.path.join(ROOT, "scripts", "make-cert.sh"), "--out", str(out),
                    "device.local", "127.0.0.1"], env=env, check=True, capture_output=True)

    server_ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server_ctx.load_cert_chain(out / "cert.pem", out / "key.pem")
    listener = socket.create_server(("127.0.0.1", 0))

    def serve():
        conn, _ = listener.accept()
        try:
            server_ctx.wrap_socket(conn, server_side=True).close()
        except (OSError, ssl.SSLError):
            pass

    threading.Thread(target=serve, daemon=True).start()
    client_ctx = ssl.create_default_context(cafile=str(tmp_path / "ca" / "ca.pem"))
    client_ctx.verify_flags |= ssl.VERIFY_X509_STRICT
    port = listener.getsockname()[1]
    with client_ctx.wrap_socket(socket.create_connection(("127.0.0.1", port)),
                                server_hostname="device.local") as s:
        assert s.version()
