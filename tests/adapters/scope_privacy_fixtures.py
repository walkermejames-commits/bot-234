"""Independent synthetic permission/scope fixtures; no personal data."""

from adapters.synthetic_review import ReviewScope


GRANTED_BRIEF_ONLY = ReviewScope(
    explicitly_granted=True,
    source_ids=("doc:review-brief",),
)
GRANTED_REPO_ONLY = ReviewScope(
    explicitly_granted=True,
    source_ids=("repo:README.md",),
)
DENIED = ReviewScope(explicitly_granted=False, source_ids=())
OUT_OF_SCOPE = ReviewScope(
    explicitly_granted=True,
    source_ids=("repo:not-in-this-request.txt",),
)
