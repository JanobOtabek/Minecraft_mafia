"""
Ovoz berish fazasi.
votes[chat_id] = { voter_id: target_id, ... }
"""

votes: dict[int, dict] = {}

def reset_votes(chat_id: int):
    votes[chat_id] = {}

def cast_vote(chat_id: int, voter_id: int, target_id: int):
    if chat_id not in votes:
        votes[chat_id] = {}
    votes[chat_id][voter_id] = target_id

def get_votes(chat_id: int) -> dict:
    return votes.get(chat_id, {})

def tally_votes(chat_id: int) -> tuple[int | None, bool]:
    """
    Returns:
        (target_id, is_unanimous_loser)
        target_id = None => janjal (tie)
    """
    v = get_votes(chat_id)
    if not v:
        return None, False

    count: dict[int, int] = {}
    for target in v.values():
        count[target] = count.get(target, 0) + 1

    max_votes = max(count.values())
    winners = [uid for uid, cnt in count.items() if cnt == max_votes]

    if len(winners) > 1:
        return None, False  # Janjal

    return winners[0], True
