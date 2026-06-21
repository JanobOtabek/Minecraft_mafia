import random
from config import TEAM_GOOD, TEAM_EVIL, ROLES
from database import get_players, update_player, get_player_by_role, kill_player, count_alive

def assign_roles(chat_id: int):
    """Oyinchilarga random rol beradi."""
    players = get_players(chat_id)
    n = len(players)
    random.shuffle(players)

    roles_pool = []

    if n >= 6:
        # 6+ oyinchi: Herobrine, Entity303, Notch, Steve, Alex/Jenny, qolganlar Villager
        roles_pool = ["herobrine", "entity303", "notch", "steve"]
        extra = ["alex", "jenny"]
        random.shuffle(extra)
        roles_pool.append(extra[0])
        # Qolganlarni villager
        roles_pool += ["villager"] * (n - len(roles_pool))
    else:
        # 4-5 oyinchi: Herobrine, Notch, + 1 extra rol, qolganlar Villager
        roles_pool = ["herobrine", "notch"]
        extras = ["alex", "jenny"]
        random.shuffle(extras)
        roles_pool.append(extras[0])
        roles_pool += ["villager"] * (n - len(roles_pool))

    random.shuffle(roles_pool)

    for i, player in enumerate(players):
        update_player(chat_id, player["user_id"], role=roles_pool[i])

def check_win(chat_id: int) -> str | None:
    """
    Returns:
        'evil'    - Qotillar yutdi
        'good'    - Tinch aholi yutdi
        None      - Oyin davom etadi
    """
    players = get_players(chat_id, alive_only=True)
    evil_alive  = [p for p in players if p["role"] in TEAM_EVIL]
    good_alive  = [p for p in players if p["role"] in TEAM_GOOD]

    if not evil_alive:
        return "good"

    # Qotillar soni >= tinch aholi soni => Qotillar yutdi
    if len(evil_alive) >= len(good_alive):
        return "evil"

    return None

def build_player_list(chat_id: int, alive_only: bool = True) -> str:
    players = get_players(chat_id, alive_only=alive_only)
    if not players:
        return "Hech kim yo'q"
    lines = []
    for i, p in enumerate(players, 1):
        name = p["first_name"] or p["username"]
        lines.append(f"{i}. {name}")
    return "\n".join(lines)

def get_role_label(role: str) -> str:
    return ROLES.get(role, role)

def player_name(player: dict) -> str:
    return player.get("first_name") or player.get("username") or "Noma'lum"
