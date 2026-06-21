"""
Tun fazasi: Herobrine, Notch, Alex, Jenny, Entity303 harakatlari.
state[chat_id] = {
    "herobrine_kill": user_id | None,
    "notch_action":   {"type": "kill"|"check", "target": user_id} | None,
    "alex_heal":      user_id | None,
    "jenny_visit":    user_id | None,
    "entity_kill":    user_id | None,
    "steve_vote":     True | False,  (Steve Notch qaroriga rozi yoki yo'q)
}
"""

night_state: dict[int, dict] = {}

def reset_night(chat_id: int):
    night_state[chat_id] = {
        "herobrine_kill": None,
        "notch_action":   None,
        "alex_heal":      None,
        "jenny_visit":    None,
        "entity_kill":    None,
        "steve_agree":    None,
    }

def get_night(chat_id: int) -> dict:
    if chat_id not in night_state:
        reset_night(chat_id)
    return night_state[chat_id]

def set_night(chat_id: int, **kwargs):
    if chat_id not in night_state:
        reset_night(chat_id)
    night_state[chat_id].update(kwargs)

def resolve_night(chat_id: int, players: list[dict]) -> dict:
    """
    Tun harakatlarini hisoblab chiqadi.
    Returns:
        {
          "killed": [user_id, ...],   # O'ldirilganlar
          "saved":  [user_id, ...],   # Alex qutqarganlar
          "jenny_died": bool,         # Jenny halok bo'ldimi
          "jenny_victim": user_id|None,
          "checked": (user_id, role)|None,  # Notch tekshirgan
        }
    """
    state = get_night(chat_id)
    pid_map = {p["user_id"]: p for p in players}

    killed = set()
    saved  = set()
    result = {
        "killed": [],
        "saved":  [],
        "jenny_died": False,
        "jenny_victim": None,
        "checked": None,
    }

    hb_target   = state.get("herobrine_kill")
    e3_target   = state.get("entity_kill")
    alex_heal   = state.get("alex_heal")
    jenny_visit = state.get("jenny_visit")

    # Notch harakati
    notch_act = state.get("notch_action")
    if notch_act:
        if notch_act["type"] == "check":
            target_id = notch_act["target"]
            if target_id in pid_map:
                result["checked"] = (target_id, pid_map[target_id]["role"])
        elif notch_act["type"] == "kill":
            killed.add(notch_act["target"])

    # Herobrine o'ldirishi
    if hb_target:
        killed.add(hb_target)

    # Entity303 o'ldirishi
    if e3_target:
        killed.add(e3_target)

    # Alex davolashi
    if alex_heal:
        saved.add(alex_heal)

    # Jenny tashrifi: agar Jenny borgan uyga qotil ham kelsa, ikkovlari o'ladi
    jenny_player = next((p for p in players if p["role"] == "jenny" and p["is_alive"]), None)
    if jenny_visit and jenny_player:
        if jenny_visit in killed:
            # Jenny ham o'ladi
            result["jenny_died"] = True
            result["jenny_victim"] = jenny_visit
            if jenny_player["user_id"] in saved:
                pass  # edge case
            else:
                killed.add(jenny_player["user_id"])
        # Agar Notch yoki Herobrine Jenny borgan uyga kelgan bo'lsa
        killers_at_jenny = set()
        if hb_target == jenny_visit:
            killers_at_jenny.add("herobrine")
        if e3_target == jenny_visit:
            killers_at_jenny.add("entity303")
        if notch_act and notch_act.get("type") == "kill" and notch_act.get("target") == jenny_visit:
            killers_at_jenny.add("notch")
        if killers_at_jenny:
            result["jenny_died"] = True
            result["jenny_victim"] = jenny_visit
            killed.add(jenny_player["user_id"])

    # Alex davolaganlari o'lim ro'yxatidan olib tashlanadi
    final_killed = killed - saved

    result["killed"] = list(final_killed)
    result["saved"]  = list(saved & killed)  # faqat xavf ostida bo'lgan va qutqarilganlar

    return result
