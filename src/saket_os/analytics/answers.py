from saket_os.evidence import Record


class Proposal(Record):
    """One thing to try. The owner decides."""

    where: str
    change: str
    keep_the_same: str
    measure: str
    posts: int
    reason: str
