"""Takes back approvals that no longer stand: what was approved rests on something else now."""

from saket_os.errors import OwnerError
from saket_os.publishing.posts import State, alone, load_queue, save_queue
from saket_os.publishing.prepare import check_origin, facts_hold, is_open
from saket_os.workspace import Workspace


def out_and_true(workspace: Workspace) -> set[str]:
    """Posts that left for their channel, and that the evidence still supports."""
    posts = load_queue(workspace.store).posts
    return {post.id for post in posts if not is_open(post) and facts_hold(workspace, post)}


def withdraw_outdated(workspace: Workspace) -> int:
    """Gives how many. Sending checks the same again, so a run that stops here does no harm."""
    if not any(post.approved_code for post in load_queue(workspace.store).posts):
        return 0
    withdrawn = 0
    with alone(workspace.local):
        queue = load_queue(workspace.store)
        for post in queue.posts:
            if not (is_open(post) and post.approved_code):
                continue
            try:
                check_origin(workspace, post)
            except OwnerError as error:
                post.approved_code, post.approved_at = "", None
                post.state, post.problem = State.PREPARED, str(error)
                withdrawn += 1
        if withdrawn:
            save_queue(workspace.store, queue)
    return withdrawn
