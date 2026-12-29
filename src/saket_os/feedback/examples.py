"""Drafts the owner liked, as examples of tone and build for the next ones."""

from itertools import islice

from saket_os.drafts.book import fingerprint, load_book
from saket_os.errors import OwnerError
from saket_os.feedback import Said, Verdict, load_feedback
from saket_os.research.ledger import batch_material
from saket_os.store import Store

MOST_EXAMPLES = 3
LONGEST_EXAMPLE = 3000


def liked_texts(store: Store) -> list[str]:
    """The newest drafts they liked, as they were then.

    A later "disliked" takes one out, and so does a correction of a fact in it.
    """
    last: dict[tuple[str, str, int], Said] = {}
    for said in load_feedback(store).said:
        if said.verdict is not Verdict.CHANGE:
            key = (said.batch, said.piece, said.version)
            last.pop(key, None)
            last[key] = said
    liked = [said for said in last.values() if said.verdict is Verdict.LIKED and said.file]
    found = (store.read(said.file) for said in reversed(liked) if _still_true(store, said))
    texts = (text.decode()[:LONGEST_EXAMPLE] for text in found if text)
    return list(islice(texts, MOST_EXAMPLES))


def _still_true(store: Store, said: Said) -> bool:
    book = load_book(store, said.batch)
    versions = {v.number: v for d in book.drafts if d.id == said.piece for v in d.versions}
    if said.version not in versions:
        return False
    try:
        claims = batch_material(store, book.edition or book.batch).claims
    except OwnerError:  # its sources are gone, so nobody can tell
        return False
    now = {name: fingerprint(claim) for name, claim in claims.items()}
    return all(now.get(name) == seen for name, seen in versions[said.version].claims.items())
