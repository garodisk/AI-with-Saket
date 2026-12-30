"""Takes back approvals that no longer stand: what was approved rests on something else now."""

from saket_os.errors import CANT_TELL, OwnerError
from saket_os.publishing.posts import State, load_queue, save_queue
from saket_os.publishing.prepare import check_origin, facts_hold, is_open
from saket_os.publishing.turn import alone
from saket_os.workspace import Workspace, reading_once


def out_and_true(workspace: Workspace) -> set[str]:
    """Posts that left for their channel, and that the evidence still supports."""
    posts, looking = load_queue(workspace.store).posts, reading_once(workspace)
    return {post.id for post in posts if not is_open(post) and facts_hold(looking, post)}


def withdraw_outdated(workspace: Workspace) -> int:
    """Gives how many. Sending checks the same again, so a run that stops here does no harm.

    If something couldn't be read, that post keeps its approval, and the error comes at the end.
    """
    if not any(post.approved_code for post in load_queue(workspace.store).posts):
        return 0
    withdrawn, unknown, looking = 0, None, reading_once(workspace)
    with alone(workspace):
        queue = load_queue(workspace.store)
        for post in queue.posts:
            if not (is_open(post) and post.approved_code):
                continue
            try:
                check_origin(looking, post)
            except CANT_TELL as error:
                unknown = error
            except OwnerError as error:
                post.approved_code, post.approved_at = "", None
                post.state, post.problem = State.PREPARED, str(error)
                withdrawn += 1
        if withdrawn:
            save_queue(workspace.store, queue)
    if unknown:
        raise unknown
    return withdrawn
