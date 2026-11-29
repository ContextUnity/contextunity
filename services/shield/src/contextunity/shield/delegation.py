"""Create and verify serialized delegation chains.

Each block stores permissions, tenant scope, expiry, and a signed payload.
Verification checks stored payload signatures and independently checks exposed
block order, expiry, and narrowing.
Wire format: base64-encoded JSON object containing the blocks.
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
from contextunity.core.parsing import json_loads
from contextunity.core.signing import SignedPayload, VerifierBackend
from contextunity.core.types import is_json_dict, is_object_list

logger = get_contextunit_logger(__name__)


class _SignerBackend(Protocol):
    """Sign canonical block bytes and return their encoded payload and signature."""

    def sign(self, payload: bytes) -> SignedPayload:
        """Sign the canonical JSON bytes of a delegation block.

        Args:
            payload: Canonical JSON bytes to sign.

        Returns:
            Encoded payload, key identifier, and signature.
        """
        ...


@dataclass(frozen=True)
class AttenuationBlock:
    """A single block in the delegation chain.

    Block 0 = AUTHORITY (root, signed by trusted key).
    Block N = ATTENUATION (restricts Block N-1).

    The signer receives canonical JSON containing the index and scope fields.
    Verification validates ``payload_b64`` with the signature and checks the
    exposed scope fields independently.
    """

    index: int
    permissions: tuple[str, ...]
    allowed_tenants: tuple[str, ...]
    exp_unix: float | None
    kid: str  # Who signed this block
    signature: str  # Base64 signature over content
    payload_b64: str = ""  # Base64 payload as produced by sign()

    def to_dict(self) -> dict[str, object]:
        """Encode block fields for JSON serialization.

        Returns:
            Block fields, including the signed payload and signature.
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
        """Parse serialized block fields and validate their basic types.

        Args:
            d: Serialized block fields.

        Returns:
            Parsed block.

        Raises:
            ValueError: If a required field has an invalid type.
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
            Sorted permissions common to every block, or empty for no blocks.
        """
        if not self.chain:
            return ()
        perms = set(self.chain[0].permissions)
        for block in self.chain[1:]:
            perms &= set(block.permissions)
        return tuple(sorted(perms))

    @property
    def effective_tenants(self) -> tuple[str, ...]:
        """Intersect nonempty tenant scopes across the chain.

        Returns:
            Sorted tenant identifiers, or empty when no scope remains.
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
            Earliest block expiry, or ``None`` if every block lacks one.
        """
        exps = [b.exp_unix for b in self.chain if b.exp_unix is not None]
        return min(exps) if exps else None

    def is_expired(self, *, now: float | None = None) -> bool:
        """Check whether the earliest block expiry has passed.

        Args:
            now: Timestamp override; current Unix time is used when omitted.

        Returns:
            ``True`` if an expiry exists and is at or before ``now``.
        """
        exp = self.effective_expiry
        if exp is None:
            return False
        t = time.time() if now is None else now
        return t >= exp

    def serialize(self) -> str:
        """Encode the chain and its identifiers as base64 JSON.

        Returns:
            str: Base64 representation of sorted-key JSON.
        """
        data = {
            "token_id": self.token_id,
            "revocation_id": self.revocation_id,
            "chain": [b.to_dict() for b in self.chain],
        }
        return base64.b64encode(json.dumps(data, sort_keys=True).encode()).decode()

    @classmethod
    def deserialize(cls, raw: str) -> ChainToken:
        """Decode a base64 JSON chain without verifying its signatures.

        Args:
            raw: Serialized chain string.

        Returns:
            Parsed token and blocks.

        Raises:
            ValueError: If required JSON fields have invalid types.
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
    """Creates and validates cryptographic delegation chains.

    Signer mode: can create root blocks and attenuate.
    Verifier mode: can verify chains.

    Args:
        signer: SigningBackend for creating blocks (optional for verification only).
    """

    _signer: _SignerBackend | None

    def __init__(self, signer: _SignerBackend | None = None) -> None:
        """Configure signing for root creation and attenuation.

        Args:
            signer: Optional backend; verification accepts a separate verifier.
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
        """Sign the initial authority block and assign token identities.

        Args:
            token_id: Optional token identity; generated when omitted.
            permissions: Initial permission scope.
            allowed_tenants: Initial tenant scope.
            ttl: Lifetime in seconds from the current time.
            revocation_id: Optional revocation identity; generated when omitted.

        Returns:
            Token containing one signed root block.

        Raises:
            ConfigurationError: If this instance has no signer.
        """
        import secrets

        if self._signer is None:
            raise ConfigurationError("Cannot mint root: no signer configured")

        tid = token_id or f"tok-{secrets.token_urlsafe(16)}"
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
        """Append a signed block without widening the parent authority.

        Args:
            chain_token: Existing delegation chain to narrow.
            permissions: Optional child permission set, validated against the
                final parent block.
            allowed_tenants: Optional child tenant set. An empty parent scope
                can expand only when it has ``admin:all`` authority.
            ttl: Optional lifetime whose expiry is clamped to the parent's.

        Returns:
            A new chain retaining the token and revocation identities.

        Raises:
            ConfigurationError: If no signer is configured.
            SecurityError: If requested permissions or tenants exceed the
                parent block's authority.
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
        """Check expiry, stored signatures, sequence, and exposed block scopes.

        It validates stored payload signatures, verifies that the exposed block
        fields (index, permissions, allowed_tenants, exp_unix) match the
        cryptographically signed payload, and checks attenuation continuity.

        Args:
            chain_token: Delegation chain to verify.
            verifier: Backend that validates each stored signed payload.

        Returns:
            True only when every block passes validation.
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
            payload_bytes = verifier.verify(token_str)
            if payload_bytes is None:
                logger.warning("Block %d signature verification failed", block.index)
                return False

            # Verify exposed block fields match the cryptographically signed payload
            try:
                payload_data_raw: object = json_loads(payload_bytes.decode("utf-8"))
            except ValueError:
                logger.warning("Block %d payload is not valid UTF-8 JSON", block.index)
                return False

            if not is_json_dict(payload_data_raw):
                logger.warning("Block %d payload is not a JSON object", block.index)
                return False

            payload_data: dict[str, object] = dict(payload_data_raw)
            payload_index: object = payload_data.get("index")
            payload_permissions: object = payload_data.get("permissions")
            payload_allowed_tenants: object = payload_data.get("allowed_tenants")
            payload_exp_unix: object = payload_data.get("exp_unix")

            if payload_index != block.index:
                logger.warning(
                    "Block %d index mismatch with signed payload: expected %d, got %s",
                    block.index,
                    block.index,
                    str(payload_index),
                )
                return False

            if not is_object_list(payload_permissions) or not all(isinstance(p, str) for p in payload_permissions):
                logger.warning("Block %d permissions must be list of strings", block.index)
                return False

            parsed_perms: list[str] = [p for p in payload_permissions if isinstance(p, str)]
            if sorted(parsed_perms) != sorted(block.permissions):
                logger.warning(
                    "Block %d permissions mismatch with signed payload: %s vs %s",
                    block.index,
                    str(block.permissions),
                    str(parsed_perms),
                )
                return False

            if not is_object_list(payload_allowed_tenants) or not all(
                isinstance(t, str) for t in payload_allowed_tenants
            ):
                logger.warning("Block %d allowed_tenants must be list of strings", block.index)
                return False

            parsed_tenants: list[str] = [t for t in payload_allowed_tenants if isinstance(t, str)]
            if sorted(parsed_tenants) != sorted(block.allowed_tenants):
                logger.warning(
                    "Block %d allowed_tenants mismatch with signed payload: %s vs %s",
                    block.index,
                    str(block.allowed_tenants),
                    str(parsed_tenants),
                )
                return False

            if block.exp_unix is None:
                if payload_exp_unix is not None:
                    logger.warning("Block %d exp_unix mismatch with signed payload", block.index)
                    return False
            else:
                if (
                    payload_exp_unix is None
                    or not isinstance(payload_exp_unix, (int, float))
                    or abs(float(payload_exp_unix) - float(block.exp_unix)) > 1e-4
                ):
                    logger.warning("Block %d exp_unix mismatch with signed payload", block.index)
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
        """Sign canonical block content and retain the exposed scope fields.

        Args:
            index: Position in the chain.
            permissions: Permission scope for the block.
            allowed_tenants: Tenant scope for the block.
            exp_unix: Optional Unix expiry timestamp.

        Returns:
            Block with signed payload and signature.

        Raises:
            ConfigurationError: If this instance has no signer.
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
        """Serialize sorted scope fields and index to bytes for signing.

        Args:
            index: Position in the chain.
            permissions: Permission scope to sort.
            allowed_tenants: Tenant scope to sort.
            exp_unix: Optional Unix expiry timestamp.

        Returns:
            JSON bytes with stable key and scope ordering.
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
        """Check exposed child scope fields against the preceding block.

        Args:
            parent: Preceding block.
            child: Candidate narrowed block.

        Returns:
            ``True`` when permissions and tenants stay within the parent scope.
            When both blocks set expiry, the child may be at most one second
            later than the parent.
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
        if parent.exp_unix is not None:
            if child.exp_unix is None:
                return False
            if child.exp_unix > parent.exp_unix + 1:  # 1s tolerance
                return False

        return True


__all__ = [
    "DelegationChain",
    "ChainToken",
    "AttenuationBlock",
]
