from aiogram import Router
from aiogram.filters import Command
from aiogram.types import Message

from config import TOP_LIMIT, HISTORY_LIMIT
from storage.db import group_session, group_exists, ensure_user, find_by_username

router = Router()

_TX_LABELS = {
    "transfer": "перевод",
    "mint":     "начисление",
    "earn":     "заработок",
    "take":     "изъятие",
    "fee":      "комиссия",
}


@router.message(Command("start"))
async def cmd_start(msg: Message) -> None:
    chat_id  = msg.chat.id
    user_id  = msg.from_user.id
    username = msg.from_user.username or msg.from_user.first_name

    is_new_group = not await group_exists(chat_id)

    async with group_session(chat_id, create_if_missing=True, owner_id=user_id) as data:
        ensure_user(data, user_id, username)
        emoji    = data["settings"]["currency_emoji"]
        currency = data["settings"]["currency_name"]

    commands = (
        "\n\n<b>Команды:</b>\n"
        "/balance — твой баланс\n"
        "/transfer @юз сумма — перевод\n"
        "/top — богатейшие игроки\n"
        "/history — история транзакций"
    )

    if is_new_group:
        text = (
            f"🐾 <b>Добро пожаловать в Catonomy!</b>\n\n"
            f"Экономика группы инициализирована.\n"
            f"Валюта: {emoji} {currency}\n"
            f"Ты первый — значит, ты <b>владелец</b> казны."
            + commands
        )
    else:
        text = (
            f"🐾 <b>Catonomy</b>\n\n"
            f"Ты зарегистрирован в экономике группы.\n"
            f"Валюта: {emoji} {currency}."
            + commands
        )

    await msg.answer(text)


@router.message(Command("balance"))
async def cmd_balance(msg: Message) -> None:
    chat_id  = msg.chat.id
    user_id  = msg.from_user.id
    username = msg.from_user.username or msg.from_user.first_name

    # Optional: /balance @someone
    parts       = (msg.text or "").split()
    target_name = parts[1].lstrip("@") if len(parts) == 2 else None

    try:
        async with group_session(chat_id) as data:
            ensure_user(data, user_id, username)

            if target_name:
                t_uid, t_user = find_by_username(data, target_name)
                if t_uid is None:
                    raise LookupError("user_not_found")
                display = t_user["username"]
                balance = t_user["balance"]
                stats   = t_user["stats"]
            else:
                uid     = str(user_id)
                u       = data["users"][uid]
                display = u["username"]
                balance = u["balance"]
                stats   = u["stats"]

            emoji    = data["settings"]["currency_emoji"]
            currency = data["settings"]["currency_name"]

    except LookupError as e:
        if "group_not_found" in str(e):
            await msg.answer("❌ Экономика не инициализирована. Напиши /start")
        else:
            await msg.answer(f"❌ @{target_name} не найден в экономике группы.")
        return

    text = (
        f"💼 <b>@{display}</b>\n\n"
        f"Баланс: <b>{balance} {emoji}</b>\n\n"
        f"Заработано:  {stats['total_earned']} {emoji}\n"
        f"Потрачено:   {stats['total_spent']} {emoji}\n"
        f"Получено:    {stats['total_received']} {emoji}"
    )
    await msg.answer(text)


@router.message(Command("top"))
async def cmd_top(msg: Message) -> None:
    chat_id = msg.chat.id

    try:
        async with group_session(chat_id) as data:
            users    = dict(data["users"])
            emoji    = data["settings"]["currency_emoji"]
            currency = data["settings"]["currency_name"]
    except LookupError:
        await msg.answer("❌ Экономика не инициализирована. Напиши /start")
        return

    ranked = sorted(users.items(), key=lambda x: x[1]["balance"], reverse=True)[:TOP_LIMIT]

    if not ranked:
        await msg.answer("Пока никого нет в списке.")
        return

    medals = {0: "🥇", 1: "🥈", 2: "🥉"}
    lines = []
    for i, (uid, u) in enumerate(ranked):
        prefix = medals.get(i, f"{i + 1}.")
        lines.append(f"{prefix} @{u['username']} — {u['balance']} {emoji}")

    await msg.answer(f"🏆 <b>Богатейшие игроки</b>\n\n" + "\n".join(lines))


@router.message(Command("history"))
async def cmd_history(msg: Message) -> None:
    chat_id = msg.chat.id
    user_id = msg.from_user.id
    uid_str = str(user_id)

    try:
        async with group_session(chat_id) as data:
            all_txs = list(data["transactions"])
            users   = dict(data["users"])
            emoji   = data["settings"]["currency_emoji"]
    except LookupError:
        await msg.answer("❌ Экономика не инициализирована. Напиши /start")
        return

    my_txs = [
        tx for tx in all_txs
        if str(tx.get("from")) == uid_str or str(tx.get("to")) == uid_str
    ]
    my_txs = my_txs[-HISTORY_LIMIT:][::-1]  # последние N, сначала новые

    if not my_txs:
        await msg.answer("У тебя пока нет транзакций.")
        return

    def _name(uid) -> str:
        if uid is None:
            return "система"
        return users.get(str(uid), {}).get("username", f"#{uid}")

    lines = []
    for tx in my_txs:
        label  = _TX_LABELS.get(tx["type"], tx["type"])
        amount = tx["amount"]
        if str(tx.get("from")) == uid_str:
            lines.append(f"➡️ <b>−{amount} {emoji}</b> → @{_name(tx.get('to'))} <i>({label})</i>")
        else:
            lines.append(f"⬅️ <b>+{amount} {emoji}</b> ← @{_name(tx.get('from'))} <i>({label})</i>")

    await msg.answer("📜 <b>История транзакций</b>\n\n" + "\n".join(lines))
