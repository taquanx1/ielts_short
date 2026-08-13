from __future__ import annotations

from .models import GroundedClaim

UNSUPPORTED_PATTERNS = ("guarantee", "guaranteed", "always get band", "band 7 template", "万能模板")


def ground_claims(claims: list[str]) -> list[GroundedClaim]:
    results = []
    for claim in claims:
        lowered = claim.lower()
        unsupported = any(pattern in lowered for pattern in UNSUPPORTED_PATTERNS)
        results.append(GroundedClaim(
            claim=claim,
            status="unsupported" if unsupported else "uncertain",
            action="do_not_teach" if unsupported else "qualify",
            rationale=("Band scores cannot be guaranteed by a template." if unsupported else
                       "The source claim requires comparison with the curated IELTS rubric."),
        ))
    return results

