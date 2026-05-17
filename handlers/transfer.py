from aiogram import Router
from aiogram.filters import Command
from aiogram.types import Message

from storage.db import group_session, ensure_user, log_tx, find_by_username

router = Router()


@router.message(Command("transfer"))
async def cmd_transfer(msg: Message) -> None:
    parts = (msg.text or "").split()
    if len(parts) != 3:
        await msg.answer("❌ Использование: <code>/transfer @username сумма</code>")
        return

    target_raw = parts[1].lstrip("@")

    try:
        amount = int(parts[2])
    except ValueError:
        await msg.answer("❌ Сумма должна быть целым числом.")
        return

    if amount <= 0:
        await msg.answer("❌ Сумма должна быть больше нуля.")
        return

    chat_id     = msg.chat.id
    sender_id   = msg.from_user.id
    sender_name = msg.from_user.username or msg.from_user.first_name

    error      = None
    result_msg = None

    try:
        async with group_session(chat_id) as data:
            s = data["settings"]

            if amount < s["transfer_min"]:
                raise ValueError(f"min:{s['transfer_min']}")
            if s["transfer_max"] and amount > s["transfer_max"]:
                raise ValueError(f"max:{s['transfer_max']}")

            ensure_user(data, sender_id, sender_name)
            sender_uid = str(sender_id)
            sender     = data["users"][sender_uid]

            if sender.get("banned"):
                raise ValueError("sender_banned")

            t_uid, target = find_by_username(data, target_raw)
            if t_uid is None:
                raise LookupError("user_not_found")
            if t_uid == sender_uid:
                raise ValueError("self_transfer")
            if target.get("banned"):
                raise ValueError("target_banned")
            if sender["balance"] < amount:
                raise ValueError("insufficient_funds")

            fee_pct  = s.get("transfer_fee_percent", 0)
            fee      = round(amount * fee_pct / 100) if fee_pct else 0
            received = amount - fee

            sender["balance"]              -= amount
            target["balance"]              += received
            sender["stats"]["total_spent"] += amount
            target["stats"]["total_received"] += received

            log_tx(data, sender_id, int(t_uid), amount, "transfer")
            if fee:
                log_tx(data, int(t_uid), None, fee, "fee")

            emoji      = s["currency_emoji"]
            result_msg = (
                f"✅ <b>Перевод выполнен</b>\n\n"
                f"@{sender_name} → @{target['username']}\n"
                f"Сумма: <b>{amount} {emoji}</b>"
            )
            if fee:
                result_msg += f"\nКомиссия: {fee} {emoji}  |  Получено: {received} {emoji}"

    except LookupError as e:
        error = (
            "❌ Экономика не инициализирована. Напиши /start"
            if "group_not_found" in str(e)
            else f"❌ @{target_raw} не найден в экономике группы.\nОн должен сначала написать /start"
        )
    except ValueError as e:
        err = str(e)
        error = {
            "self_transfer":     "❌ Нельзя переводить самому себе.",
            "insufficient_funds":"❌ Недостаточно средств.",
            "sender_banned":     "❌ Ты заблокирован в экономике группы.",
            "target_banned":     "❌ Этот пользователь заблокирован.",
        }.get(err) or (
            f"❌ Минимальная сумма перевода: {err[4:]}" if err.startswith("min:") else
            f"❌ Максимальная сумма перевода: {err[4:]}" if err.startswith("max:") else
            "❌ Неизвестная ошибка."
        )

    await msg.answer(error if error else result_msg)
