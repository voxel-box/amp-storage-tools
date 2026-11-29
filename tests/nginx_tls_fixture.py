"""Create process-scoped TLS trust for the synthetic nginx fixture."""

from pathlib import Path
import shutil
import socket
import ssl
import subprocess


def create_tls_context(root: Path) -> ssl.SSLContext:
    openssl = shutil.which("openssl")
    if openssl is None:
        raise ValueError("The nginx TLS smoke requires openssl on PATH")

    (root / "server.ext").write_text(
        "basicConstraints=critical,CA:FALSE\n"
        "keyUsage=critical,digitalSignature,keyEncipherment\n"
        "extendedKeyUsage=serverAuth\n"
        "subjectAltName=IP:127.0.0.1\n",
        encoding="ascii",
    )
    commands = (
        ["req", "-new", "-newkey", "rsa:2048", "-nodes", "-x509", "-days", "1",
         "-subj", "/CN=AMP Smoke CA", "-addext", "basicConstraints=critical,CA:TRUE",
         "-addext", "keyUsage=critical,keyCertSign,cRLSign", "-keyout", "ca.key", "-out", "ca.pem"],
        ["req", "-new", "-newkey", "rsa:2048", "-nodes", "-subj", "/CN=AMP Smoke",
         "-keyout", "server.key", "-out", "server.csr"],
        ["x509", "-req", "-in", "server.csr", "-CA", "ca.pem", "-CAkey", "ca.key",
         "-set_serial", "2", "-days", "1", "-extfile", "server.ext", "-out", "server.pem"],
    )
    for args in commands:
        try:
            subprocess.run(
                [str(Path(openssl).resolve()), *args], cwd=root, check=True, timeout=15,
                stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, errors="replace",
            )
        except subprocess.CalledProcessError as error:
            raise ValueError(f"openssl {args[0]} failed: {error.stderr.strip()}") from error
        except subprocess.TimeoutExpired as error:
            raise ValueError(f"openssl {args[0]} timed out while creating the test certificates") from error

    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_verify_locations(cafile=str(root / "ca.pem"))
    return context


def check_certificate_refusals(port: int, trusted_context: ssl.SSLContext) -> None:
    # OpenSSL uses distinct verification codes for issuer and hostname errors.
    checks = (
        ("missing test CA", ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT), "127.0.0.1", {2, 20, 21}),
        ("hostname mismatch", trusted_context, "wrong.invalid", {62}),
    )
    for label, context, hostname, expected_codes in checks:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=2) as connection:
                with context.wrap_socket(connection, server_hostname=hostname):
                    pass
        except ssl.SSLCertVerificationError as error:
            if error.verify_code not in expected_codes:
                raise ValueError(f"TLS {label} failed for the wrong reason: {error.verify_message}") from error
        except OSError as error:
            raise ValueError(f"TLS {label} failed before certificate verification: {error}") from error
        else:
            raise ValueError(f"TLS connection succeeded despite {label}")
