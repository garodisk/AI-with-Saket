from saket_os.evidence import Record


class PostText(Record):
    """The words that go with a video."""

    title: str
    text: str
