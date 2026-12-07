"""
UNIVA Hybrid Quorum Consensus (UHQC) — Quantum Shield Module
===========================================================
Standardized Post-Quantum Cryptography (NO homegrown PQ math):
  - Signatures : NIST FIPS 204 ML-DSA-65 via Python `cryptography` >= 49.0 (OpenSSL 3.5+)
  - Key Exch.  : NIST FIPS 203 ML-KEM-768 via Python `cryptography` >= 49.0 (OpenSSL 3.5+)
  - Transport  : HKDF-SHA256 + AES-256-GCM authenticated session envelopes
  - Hybrid Mode: Dual signature binding classical secp256k1 ECDSA + NIST ML-DSA-65
"""

import hashlib
import os
import secrets
from typing import Any, Dict, Optional, Tuple

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import mldsa, mlkem
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

MLDSA_STANDARD = "NIST-FIPS-204-ML-DSA-65"
MLKEM_STANDARD = "NIST-FIPS-203-ML-KEM-768"
HYBRID_SUITE = f"ECDSA-secp256k1 + {MLDSA_STANDARD}"

MLDSA65_PUB_BYTES = 1952
MLDSA65_SIG_BYTES = 3309
MLDSA65_SEED_BYTES = 32

MLKEM768_PUB_BYTES = 1184
MLKEM768_CT_BYTES = 1088
MLKEM768_SEED_BYTES = 64


def domain_separate(domain: str, payload: bytes) -> bytes:
    """Apply canonical domain separation before signing or hashing."""
    return b"UNIVA-UHQC-V1|" + domain.encode("utf-8") + b"|" + hashlib.sha256(payload).digest()


def _hkdf_derive(ikm: bytes, length: int, info: bytes, salt: bytes = b"UNIVA-UHQC-HKDF-V1") -> bytes:
    return HKDF(
        algorithm=hashes.SHA256(),
        length=length,
        salt=salt,
        info=info,
    ).derive(ikm)


class QuantumShield:
    """Standardized Post-Quantum Shield (FIPS 204 ML-DSA-65 + FIPS 203 ML-KEM-768 + ECDSA Hybrid)."""

    @staticmethod
    def get_algorithm_inventory() -> Dict[str, Any]:
        import cryptography
        return {
            "cryptography_version": getattr(cryptography, "__version__", "unknown"),
            "signature_standard": MLDSA_STANDARD,
            "kem_standard": MLKEM_STANDARD,
            "hybrid_mode": HYBRID_SUITE,
            "transport_aead": "HKDF-SHA256 + AES-256-GCM",
            "mldsa65_public_key_bytes": MLDSA65_PUB_BYTES,
            "mldsa65_signature_bytes": MLDSA65_SIG_BYTES,
            "mlkem768_public_key_bytes": MLKEM768_PUB_BYTES,
            "mlkem768_ciphertext_bytes": MLKEM768_CT_BYTES,
            "custom_crypto_used": False,
        }

    @staticmethod
    def generate_mldsa65_keypair(seed32: Optional[bytes] = None) -> Dict[str, str]:
        if seed32 is not None:
            if len(seed32) != MLDSA65_SEED_BYTES:
                raise ValueError(f"ML-DSA-65 seed must be {MLDSA65_SEED_BYTES} bytes")
            sk = mldsa.MLDSA65PrivateKey.from_seed_bytes(seed32)
        else:
            sk = mldsa.MLDSA65PrivateKey.generate()
        pk_raw = sk.public_key().public_bytes_raw()
        sk_raw = sk.private_bytes_raw()
        return {
            "algorithm": MLDSA_STANDARD,
            "public_key": pk_raw.hex(),
            "private_seed": sk_raw.hex(),
        }

    @staticmethod
    def generate_mlkem768_keypair(seed64: Optional[bytes] = None) -> Dict[str, str]:
        if seed64 is not None:
            if len(seed64) != MLKEM768_SEED_BYTES:
                raise ValueError(f"ML-KEM-768 seed must be {MLKEM768_SEED_BYTES} bytes")
            sk = mlkem.MLKEM768PrivateKey.from_seed_bytes(seed64)
        else:
            sk = mlkem.MLKEM768PrivateKey.generate()
        pk_raw = sk.public_key().public_bytes_raw()
        sk_raw = sk.private_bytes_raw()
        return {
            "algorithm": MLKEM_STANDARD,
            "public_key": pk_raw.hex(),
            "private_seed": sk_raw.hex(),
        }

    @classmethod
    def generate_pq_identity(cls, master_secret_hex: Optional[str] = None) -> Dict[str, Any]:
        """Generate or deterministically derive standardized ML-DSA-65 + ML-KEM-768 identity."""
        if master_secret_hex:
            ikm = bytes.fromhex(master_secret_hex)
            dsa_seed = _hkdf_derive(ikm, MLDSA65_SEED_BYTES, b"UNIVA-UHQC-MLDSA65")
            kem_seed = _hkdf_derive(ikm, MLKEM768_SEED_BYTES, b"UNIVA-UHQC-MLKEM768")
        else:
            dsa_seed = None
            kem_seed = None
        dsa_kp = cls.generate_mldsa65_keypair(dsa_seed)
        kem_kp = cls.generate_mlkem768_keypair(kem_seed)
        return {
            "mldsa65_public_key": dsa_kp["public_key"],
            "mldsa65_private_seed": dsa_kp["private_seed"],
            "mlkem768_public_key": kem_kp["public_key"],
            "mlkem768_private_seed": kem_kp["private_seed"],
        }

    @staticmethod
    def sign_mldsa65(private_seed_hex: str, domain: str, message: bytes) -> str:
        seed = bytes.fromhex(private_seed_hex)
        sk = mldsa.MLDSA65PrivateKey.from_seed_bytes(seed)
        framed = domain_separate(domain, message)
        return sk.sign(framed).hex()

    @staticmethod
    def verify_mldsa65(public_key_hex: str, domain: str, message: bytes, signature_hex: str) -> bool:
        try:
            pub = bytes.fromhex(public_key_hex)
            sig = bytes.fromhex(signature_hex)
            if len(pub) != MLDSA65_PUB_BYTES or len(sig) != MLDSA65_SIG_BYTES:
                return False
            pk = mldsa.MLDSA65PublicKey.from_public_bytes(pub)
            framed = domain_separate(domain, message)
            pk.verify(sig, framed)
            return True
        except Exception:
            return False

    @classmethod
    def sign_hybrid(
        cls,
        ecdsa_wallet: Any,
        mldsa65_seed_hex: str,
        domain: str,
        canonical_message: str,
    ) -> Dict[str, str]:
        """Produce dual hybrid signature (ECDSA secp256k1 + NIST FIPS 204 ML-DSA-65)."""
        msg_bytes = canonical_message.encode("utf-8")
        framed_str = domain_separate(domain, msg_bytes).hex()
        ecdsa_sig = ecdsa_wallet.sign(framed_str)
        pq_sig = cls.sign_mldsa65(mldsa65_seed_hex, domain, msg_bytes)
        return {
            "ecdsa_sig": ecdsa_sig,
            "mldsa65_sig": pq_sig,
        }

    @classmethod
    def verify_hybrid(
        cls,
        ecdsa_pubkey_hex: str,
        mldsa65_pubkey_hex: str,
        domain: str,
        canonical_message: str,
        ecdsa_sig_hex: str,
        mldsa65_sig_hex: str,
    ) -> bool:
        """Strictly require BOTH classical ECDSA and NIST ML-DSA-65 signatures to verify."""
        from core.wallet import UnivaWallet
        msg_bytes = canonical_message.encode("utf-8")
        framed_str = domain_separate(domain, msg_bytes).hex()
        if not UnivaWallet.verify_signature(ecdsa_pubkey_hex, framed_str, ecdsa_sig_hex):
            return False
        if not cls.verify_mldsa65(mldsa65_pubkey_hex, domain, msg_bytes, mldsa65_sig_hex):
            return False
        return True

    @staticmethod
    def kem_encapsulate_session(peer_mlkem768_pub_hex: str, context: bytes = b"UNIVA-P2P-MLKEM768") -> Tuple[str, bytes]:
        """Encapsulate a quantum-safe 256-bit shared key to a peer's ML-KEM-768 public key."""
        pub_bytes = bytes.fromhex(peer_mlkem768_pub_hex)
        if len(pub_bytes) != MLKEM768_PUB_BYTES:
            raise ValueError(f"Invalid ML-KEM-768 public key length: {len(pub_bytes)}")
        pk = mlkem.MLKEM768PublicKey.from_public_bytes(pub_bytes)
        shared_secret, ciphertext = pk.encapsulate()
        session_key = _hkdf_derive(shared_secret, 32, context)
        return ciphertext.hex(), session_key

    @staticmethod
    def kem_decapsulate_session(mlkem768_seed_hex: str, ciphertext_hex: str, context: bytes = b"UNIVA-P2P-MLKEM768") -> bytes:
        seed = bytes.fromhex(mlkem768_seed_hex)
        ct = bytes.fromhex(ciphertext_hex)
        if len(ct) != MLKEM768_CT_BYTES:
            raise ValueError(f"Invalid ML-KEM-768 ciphertext length: {len(ct)}")
        sk = mlkem.MLKEM768PrivateKey.from_seed_bytes(seed)
        shared_secret = sk.decapsulate(ct)
        return _hkdf_derive(shared_secret, 32, context)

    @staticmethod
    def encrypt_p2p_envelope(session_key_32b: bytes, plaintext: bytes, aad: bytes = b"UNIVA-UHQC-P2P") -> Dict[str, str]:
        nonce = secrets.token_bytes(12)
        aead = AESGCM(session_key_32b)
        ct = aead.encrypt(nonce, plaintext, aad)
        return {"nonce": nonce.hex(), "ciphertext": ct.hex()}

    @staticmethod
    def decrypt_p2p_envelope(session_key_32b: bytes, nonce_hex: str, ciphertext_hex: str, aad: bytes = b"UNIVA-UHQC-P2P") -> bytes:
        nonce = bytes.fromhex(nonce_hex)
        ct = bytes.fromhex(ciphertext_hex)
        aead = AESGCM(session_key_32b)
        return aead.decrypt(nonce, ct, aad)
