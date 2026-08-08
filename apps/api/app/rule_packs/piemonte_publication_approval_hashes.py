from __future__ import annotations

import hashlib
from typing import TYPE_CHECKING

from afos_api.rule_packs.canonical import canonicalize_semantic_projection

if TYPE_CHECKING:
    from afos_api.rule_packs.piemonte_publication_approval_models import FinalReviewPacketV0


def final_review_packet_record_sha256(**values: object) -> str:
    payload = {key: value for key, value in values.items() if key != "packet_sha256"}
    envelope = {
        "hash_contract": "afos.sha256/v0",
        "artifact_type": "final-review-packet",
        "schema_version": str(values["schema_version"]),
        "payload": payload,
    }
    return hashlib.sha256(canonicalize_semantic_projection(envelope)).hexdigest()


def final_review_packet_sha256(packet: FinalReviewPacketV0) -> str:
    return final_review_packet_record_sha256(
        **packet.model_dump(mode="python", exclude={"packet_sha256"})
    )
