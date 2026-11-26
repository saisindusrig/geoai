"""Disabled synthetic identity dependency draft. No production module imports.

Identity verification is MOCKED; actual get_current_user/get_owned_project,
scenario checks and proposal/revision permissions must remain real.
"""
from hashlib import sha256
from types import MappingProxyType

REVIEW_ONLY = True


def make_synthetic_identity_dependency(token_to_user, header_factory, http_exception):
    """Future bindings: fastapi.Header and fastapi.HTTPException, injected ONLY
    after an independently reviewed composition is available. The unmodified
    production get_current_user_id is the ONLY proposed dependency override key.
    Not a JWT/Firebase verifier and never installed in the normal application.
    """
    if REVIEW_ONLY:
        raise RuntimeError("SYNTHETIC_IDENTITY_PROPOSAL_DISABLED")
    if not isinstance(token_to_user, dict) or len(token_to_user) != 2:
        raise ValueError("TWO_PREPROVISIONED_SYNTHETIC_ACTORS_REQUIRED")
    bindings = {}
    ids = set()
    for token, user_id in token_to_user.items():
        if (not isinstance(token, str) or len(token) != 64
                or any(c not in "0123456789abcdef" for c in token)
                or type(user_id) is not int or not 0 < user_id <= 2147483647):
            raise ValueError("INVALID_SYNTHETIC_BINDING")
        ids.add(user_id)
        bindings[sha256(token.encode("ascii")).digest()] = user_id
    if len(ids) != 2:
        raise ValueError("DISTINCT_SYNTHETIC_USERS_REQUIRED")
    admitted = MappingProxyType(bindings)

    def synthetic_actor(authorization: str | None = header_factory(default=None)):
        if not authorization or not authorization.startswith("Bearer "):
            raise http_exception(401, "Synthetic identity required")
        token = authorization[7:]
        if len(token) != 64 or any(c not in "0123456789abcdef" for c in token):
            raise http_exception(401, "Synthetic identity rejected")
        user_id = admitted.get(sha256(token.encode("ascii")).digest())
        if user_id is None:
            raise http_exception(401, "Synthetic identity rejected")
        return user_id

    return synthetic_actor


if __name__ == "__main__":
    raise SystemExit("REVIEW_ONLY_NOT_AN_EXECUTION_ENTRYPOINT")
