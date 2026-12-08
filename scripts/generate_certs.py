"""Generate self-signed TLS certificates for LAN HTTPS deployment."""

from __future__ import annotations

import datetime
import ipaddress
import socket
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID


def _detect_lan_ips() -> list[ipaddress.IPv4Address]:
    ips: set[ipaddress.IPv4Address] = {ipaddress.IPv4Address("127.0.0.1")}
    try:
        hostname = socket.gethostname()
        for info in socket.getaddrinfo(hostname, None, socket.AF_INET):
            ips.add(ipaddress.IPv4Address(info[4][0]))
    except OSError:
        pass
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("8.8.8.8", 80))
            ips.add(ipaddress.IPv4Address(sock.getsockname()[0]))
    except OSError:
        pass
    return sorted(ips)


def generate_self_signed_cert(output_dir: Path) -> tuple[Path, Path]:
    """Generate cert.pem and key.pem covering localhost and detected LAN IPs."""
    output_dir.mkdir(parents=True, exist_ok=True)
    cert_path = output_dir / "cert.pem"
    key_path = output_dir / "key.pem"

    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    subject = issuer = x509.Name(
        [
            x509.NameAttribute(NameOID.COUNTRY_NAME, "US"),
            x509.NameAttribute(NameOID.ORGANIZATION_NAME, "IntraSocial LAN"),
            x509.NameAttribute(NameOID.COMMON_NAME, "IntraSocial Local Server"),
        ]
    )

    san_entries: list[x509.GeneralName] = [
        x509.DNSName("localhost"),
        x509.DNSName(socket.gethostname()),
    ]
    for ip_addr in _detect_lan_ips():
        san_entries.append(x509.IPAddress(ip_addr))

    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(private_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(minutes=5))
        .not_valid_after(now + datetime.timedelta(days=365))
        .add_extension(x509.SubjectAlternativeName(san_entries), critical=False)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .sign(private_key, hashes.SHA256())
    )

    key_path.write_bytes(
        private_key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.TraditionalOpenSSL,
            encryption_algorithm=serialization.NoEncryption(),
        )
    )
    cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    return cert_path, key_path


if __name__ == "__main__":
    base_dir = Path(__file__).resolve().parent.parent
    cert_file, key_file = generate_self_signed_cert(base_dir / "certs")
    print(f"Generated TLS certificate: {cert_file}")
    print(f"Generated TLS private key: {key_file}")
    print(f"Detected SAN IPs: {[str(ip) for ip in _detect_lan_ips()]}")
