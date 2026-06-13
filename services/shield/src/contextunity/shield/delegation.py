"""Delegation chain — cryptographic attenuation trail.
Each attenuation step creates a signed block that is appended to the chain.
Verifiers check ALL blocks to ensure:
1. The root block is signed by a trusted authority
2. Each subsequent block only RESTRICTS (never expands) rights
3. All signatures in the chain are valid
Wire format: base64(JSON array of blocks)
Usage:
    chain = DelegationChain(signer=Ed25519Backend(...))
    root = chain.mint_root(permissions=["admin:*"], tenants=["tenant-id"], ttl=3600)
    delegated = chain.attenuate(root, permissions=["brain:read"], ttl=300)
    result = chain.verify(delegated, verifier=Ed25519Backend(public_key_path=...))
"""

from __future__ import annotations

import base64
import json
import time
from dataclasses import dataclass
from typing import Protocol

from contextunity.core import get_contextunit_logger
from contextunity.core.exceptions import ConfigurationError
from contextunity.core.signing import SignedPayload, VerifierBackend
from contextunity.core.types import is_json_dict, is_object_list

logger = get_contextunit_logger(__name__)


class _SignerBackend(Protocol):
    """Represent and manage Signer Backend logic within the system."""

    def sign(self, payload: bytes) -> SignedPayload:
        """Sign.

        Args:
            payload (bytes): The payload dictionary to process.

        Returns:
            SignedPayload: An instance of SignedPayload.
        """
        ...


@dataclass(frozen=True)
class AttenuationBlock:
    """A single block in the delegation chain.

    Block 0 = AUTHORITY (root, signed by trusted key).
    Block N = ATTENUATION (restricts Block N-1).

    The signature covers the block's content + index,
    ensuring blocks cannot be reordered or removed.

    payload_b64: the base64-encoded content as signed by the backend.
                 Needed for verification (backend signs payload_b64.encode()).
    """

    index: int
    permissions: tuple[str, ...]
    allowed_tenants: tuple[str, ...]
    exp_unix: float | None
    kid: str  # Who signed this block
    signature: str  # Base64 signature over content
    payload_b64: str = ""  # Base64 payload as produced by sign()

    def to_dict(self) -> dict[str, object]:
        """To dict.

        Returns:
            dict[str, object]: A dictionary containing the results.
        """
        return {
            "index": self.index,
            "permissions": list(self.permissions),
            "allowed_tenants": list(self.allowed_tenants),
            "exp_unix": self.exp_unix,
            "kid": self.kid,
            "signature": self.signature,
            "payload_b64": self.payload_b64,
        }

    @classmethod
    def from_dict(cls, d: dict[str, object]) -> AttenuationBlock:
        """From dict.

        Args:
            d (dict[str, object]): The d parameter.

        Returns:
            AttenuationBlock: An instance of AttenuationBlock.
        """
        index_raw = d.get("index")
        if not isinstance(index_raw, int) or isinstance(index_raw, bool):
            raise ValueError("attenuation block index must be int")

        permissions_raw = d.get("permissions")
        allowed_raw = d.get("allowed_tenants")
        if not is_object_list(permissions_raw) or not is_object_list(allowed_raw):
            raise ValueError("attenuation block permissions/allowed_tenants must be lists")

        permissions = tuple(entry for entry in permissions_raw if isinstance(entry, str))
        allowed_tenants = tuple(entry for entry in allowed_raw if isinstance(entry, str))

        exp_raw = d.get("exp_unix")
        exp_unix: float | None = None
        if exp_raw is not None:
            if not isinstance(exp_raw, (int, float)) or isinstance(exp_raw, bool):
                raise ValueError("attenuation block exp_unix must be numeric")
            exp_unix = float(exp_raw)

        kid_raw = d.get("kid")
        signature_raw = d.get("signature")
        if not isinstance(kid_raw, str) or not isinstance(signature_raw, str):
            raise ValueError("attenuation block kid/signature must be str")

        payload_raw = d.get("payload_b64", "")
        payload_b64 = payload_raw if isinstance(payload_raw, str) else ""

        return cls(
            index=index_raw,
            permissions=permissions,
            allowed_tenants=allowed_tenants,
            exp_unix=exp_unix,
            kid=kid_raw,
            signature=signature_raw,
            payload_b64=payload_b64,
        )


@dataclass(frozen=True)
class ChainToken:
    """A token backed by a delegation chain.

    Contains the full chain of attenuation blocks.
    Effective permissions = intersection of ALL blocks.
    """

    token_id: str
    chain: tuple[AttenuationBlock, ...]
    revocation_id: str | None = None

    @property
    def effective_permissions(self) -> tuple[str, ...]:
        """Compute effective permissions (intersection of all blocks).

        Returns:
            tuple[str, ...]: An instance of tuple[str, ...].
        """
        if not self.chain:
            return ()
        perms = set(self.chain[0].permissions)
        for block in self.chain[1:]:
            perms &= set(block.permissions)
        return tuple(sorted(perms))

    @property
    def effective_tenants(self) -> tuple[str, ...]:
        """Compute effective tenants (intersection; empty grants no tenant access unless admin:all).

        Returns:
            tuple[str, ...]: An instance of tuple[str, ...].
        """
        if not self.chain:
            return ()
        tenants = set(self.chain[0].allowed_tenants) if self.chain[0].allowed_tenants else None
        for block in self.chain[1:]:
            if block.allowed_tenants:
                if tenants is None:
                    tenants = set(block.allowed_tenants)
                else:
                    tenants &= set(block.allowed_tenants)
        return tuple(sorted(tenants)) if tenants else ()

    @property
    def effective_expiry(self) -> float | None:
        """Compute effective expiry (earliest across all blocks).

        Returns:
            float | None: An instance of float | None.
        """
        exps = [b.exp_unix for b in self.chain if b.exp_unix is not None]
        return min(exps) if exps else None

    def is_expired(self, *, now: float | None = None) -> bool:
        """Check if the expired condition is satisfied.

        Returns:
            bool: True if the operation was successful, False otherwise.
        """
        exp = self.effective_expiry
        if exp is None:
            return False
        t = time.time() if now is None else now
        return t >= exp

    def serialize(self) -> str:
        """Serialize chain to wire format.

        Returns:
            str: The resulting string value.
        """
        data = {
            "token_id": self.token_id,
            "revocation_id": self.revocation_id,
            "chain": [b.to_dict() for b in self.chain],
        }
        return base64.b64encode(json.dumps(data, sort_keys=True).encode()).decode()

    @classmethod
    def deserialize(cls, raw: str) -> ChainToken:
        """Deserialize chain from wire format.

        Args:
            raw (str): The raw parameter.

        Returns:
            ChainToken: An instance of ChainToken.
        """
        from contextunity.core.parsing import json_loads

        data_raw = json_loads(base64.b64decode(raw).decode())
        if not is_json_dict(data_raw):
            raise ValueError("delegation chain payload must be a JSON object")
        token_id_raw = data_raw.get("token_id")
        if not isinstance(token_id_raw, str):
            raise ValueError("delegation chain token_id must be str")
        revocation_raw = data_raw.get("revocation_id")
        revocation_id = revocation_raw if isinstance(revocation_raw, str) else None
        chain_raw = data_raw.get("chain")
        if not is_object_list(chain_raw):
            raise ValueError("delegation chain must be a list")
        blocks: list[AttenuationBlock] = []
        for entry in chain_raw:
            if is_json_dict(entry):
                blocks.append(AttenuationBlock.from_dict(dict(entry)))
        return cls(
            token_id=token_id_raw,
            revocation_id=revocation_id,
            chain=tuple(blocks),
        )


class DelegationChain:
    _signer: _SignerBackend | None
    """Creates and validates cryptographic delegation chains.

    Signer mode: can create root blocks and attenuate.
    Verifier mode: can verify chains.

    Args:
        signer: SigningBackend for creating blocks (optional for verification only).
    """

    def __init__(self, signer: _SignerBackend | None = None) -> None:
        """Initialize a new instance of DelegationChain.

        Args:
            signer (_SignerBackend | None): The signer parameter.
        """
        self._signer = signer

    def mint_root(
        self,
        *,
        token_id: str | None = None,
        permissions: list[str],
        allowed_tenants: list[str] | None = None,
        ttl: float = 3600,
        revocation_id: str | None = None,
    ) -> ChainToken:
        """Create a root chain token (AUTHORITY block).

        Returns:
            ChainToken: An instance of ChainToken.

        Raises:
            ConfigurationError: If configuration parameters are invalid.
        """
        import secrets

        if self._signer is None:
            raise ConfigurationError("Cannot mint root: no signer configured")

        tid = token_id or secrets.token_urlsafe(16)
        rev_id = revocation_id or f"rev-{secrets.token_urlsafe(12)}"
        exp = time.time() + ttl

        block = self._sign_block(
            index=0,
            permissions=tuple(permissions),
            allowed_tenants=tuple(allowed_tenants or ()),
            exp_unix=exp,
        )

        return ChainToken(
            token_id=tid,
            chain=(block,),
            revocation_id=rev_id,
        )

    def attenuate(
        self,
        chain_token: ChainToken,
        *,
        permissions: list[str] | None = None,
        allowed_tenants: list[str] | None = None,
        ttl: float | None = None,
    ) -> ChainToken:
        """Add an attenuation block to the chain.

        Args:
            chain_token (ChainToken): The chain token parameter.

        Returns:
            ChainToken: An instance of ChainToken.

        Raises:
            ConfigurationError: If configuration parameters are invalid.
        """
        if self._signer is None:
            raise ConfigurationError("Cannot attenuate: no signer configured")

        last = chain_token.chain[-1]

        new_perms = last.permissions
        if permissions is not None:
            from contextunity.core.permissions.validation import validate_attenuation_permissions

            new_perms = validate_attenuation_permissions(
                parent_permissions=last.permissions, requested_permissions=tuple(permissions)
            )

        # Clamp tenants: child must stay within parent scope. An empty parent
        # tenant list grants nothing — only an explicit admin:all capability
        # lets a child adopt tenants (matches core TokenBuilder semantics).
        new_tenants = last.allowed_tenants
        if allowed_tenants is not None:
            from contextunity.core.permissions.constants import Permissions
            from contextunity.core.permissions.inheritance import expand_permissions
            from contextunity.core.permissions.validation import validate_attenuation_tenants

            parent_is_admin = Permissions.ADMIN_ALL in expand_permissions(list(last.permissions))
            new_tenants = validate_attenuation_tenants(
                last.allowed_tenants,
                tuple(allowed_tenants),
                parent_is_admin=parent_is_admin,
            )

        # Clamp TTL (minimum)
        new_exp = last.exp_unix
        if ttl is not None:
            proposed = time.time() + ttl
            if new_exp is not None:
                new_exp = min(new_exp, proposed)
            else:
                new_exp = proposed

        block = self._sign_block(
            index=len(chain_token.chain),
            permissions=new_perms,
            allowed_tenants=new_tenants,
            exp_unix=new_exp,
        )

        return ChainToken(
            token_id=chain_token.token_id,
            chain=chain_token.chain + (block,),
            revocation_id=chain_token.revocation_id,
        )

    def verify(
        self,
        chain_token: ChainToken,
        *,
        verifier: VerifierBackend,
    ) -> bool:
        """Verify all blocks in the delegation chain.

        Args:
            chain_token (ChainToken): The chain token parameter.

        Returns:
            bool: True if the operation was successful, False otherwise.
        """
        if not chain_token.chain:
            return False

        if chain_token.is_expired():
            logger.warning("Chain token expired: %s", chain_token.token_id)
            return False

        prev: AttenuationBlock | None = None
        for block in chain_token.chain:
            # Check index continuity
            expected_idx = 0 if prev is None else prev.index + 1
            if block.index != expected_idx:
                logger.warning(
                    "Block index mismatch: expected %d, got %d",
                    expected_idx,
                    block.index,
                )
                return False

            # Verify signature using stored payload_b64
            # The backend signed payload_b64.encode() and returned sig_b64.
            # To verify, reconstruct kid.payload_b64.sig_b64 format.
            token_str = f"{block.kid}.{block.payload_b64}.{block.signature}"
            if verifier.verify(token_str) is None:
                logger.warning("Block %d signature verification failed", block.index)
                return False

            # Check attenuation (block N must not expand block N-1)
            if prev is not None:
                if not self._is_attenuated(prev, block):
                    logger.warning(
                        "Block %d expands permissions beyond block %d",
                        block.index,
                        prev.index,
                    )
                    return False

            prev = block

        return True

    def _sign_block(
        self,
        *,
        index: int,
        permissions: tuple[str, ...],
        allowed_tenants: tuple[str, ...],
        exp_unix: float | None,
    ) -> AttenuationBlock:
        """Create and sign an attenuation block.

        Returns:
            AttenuationBlock: An instance of AttenuationBlock.

        Raises:
            ConfigurationError: If configuration parameters are invalid.
        """
        signer = self._signer
        if signer is None:
            raise ConfigurationError("Cannot sign block: no signer configured")

        content_json = self._block_content_json(
            index=index,
            permissions=permissions,
            allowed_tenants=allowed_tenants,
            exp_unix=exp_unix,
        )
        signed = signer.sign(content_json)
        return AttenuationBlock(
            index=index,
            permissions=permissions,
            allowed_tenants=allowed_tenants,
            exp_unix=exp_unix,
            kid=signed.kid,
            signature=signed.signature,
            payload_b64=signed.payload,
        )

    @staticmethod
    def _block_content_json(
        *,
        index: int,
        permissions: tuple[str, ...],
        allowed_tenants: tuple[str, ...],
        exp_unix: float | None,
    ) -> bytes:
        """Canonical content bytes for signing (raw JSON).

        Returns:
            bytes: An instance of bytes.
        """
        data = {
            "index": index,
            "permissions": sorted(permissions),
            "allowed_tenants": sorted(allowed_tenants),
            "exp_unix": exp_unix,
        }
        return json.dumps(data, sort_keys=True).encode()

    @staticmethod
    def _is_attenuated(parent: AttenuationBlock, child: AttenuationBlock) -> bool:
        """Check that child only restricts (never expands) parent.

        Args:
            parent (AttenuationBlock): The parent parameter.
            child (AttenuationBlock): The child parameter.

        Returns:
            bool: True if the operation was successful, False otherwise.
        """
        # Permissions: child must be subset of parent
        if not set(child.permissions).issubset(set(parent.permissions)):
            return False

        # Tenants: child must be a subset of parent. An empty parent tenant
        # list grants nothing — only an explicit admin:all capability lets a
        # child introduce tenants (matches core TokenBuilder semantics).
        if not set(child.allowed_tenants).issubset(set(parent.allowed_tenants)):
            from contextunity.core.permissions.constants import Permissions
            from contextunity.core.permissions.inheritance import expand_permissions

            if Permissions.ADMIN_ALL not in expand_permissions(list(parent.permissions)):
                return False

        # TTL: child must not exceed parent
        if parent.exp_unix is not None and child.exp_unix is not None:
            if child.exp_unix > parent.exp_unix + 1:  # 1s tolerance
                return False

        return True


__all__ = [
    "DelegationChain",
    "ChainToken",
    "AttenuationBlock",
]
