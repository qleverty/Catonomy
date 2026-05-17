from aiogram import Router
from aiogram.filters import Command
from aiogram.types import Message

from storage.db import group_session, ensure_user, log_tx, find_by_username, is_privileged

router = Router()


def _parse(text: str) -> tuple[str | None, int | None]:
    """Extract (@username, amount) from command text, or (None, None) on bad input."""
    parts = text.split()
    if len(parts) != 3:
        return None, None
    try:
        return parts[1].lstrip("@"), int(parts[2])
    except ValueError:
        return None, None


@router.message(Command("mint"))
async def cmd_mint(msg: Message) -> None:
    """
    /mint @username amount
    Privileged: create money from thin air and give to a user.
    """
    target_raw, amount = _parse(msg.text or "")
    if not target_raw or amount is None:
        await msg.answer("❌ Использование: <code>/mint @username сумма</code>")
        return
    if amount <= 0:
        await msg.answer("❌ Сумма должна быть больше нуля.")
        return

    chat_id     = msg.chat.id
    issuer_id   = msg.from_user.id
    issuer_name = msg.from_user.username or msg.from_user.first_name

    error      = None
    result_msg = None

    try:
        async with group_session(chat_id) as data:
            if not is_privileged(data, issuer_id):
                raise PermissionError()

            ensure_user(data, issuer_id, issuer_name)

            t_uid, target = find_by_username(data, target_raw)
            if t_uid is None:
                raise LookupError("user_not_found")

            target["balance"]              += amount
            target["stats"]["total_received"] += amount
            log_tx(data, None, int(t_uid), amount, "mint")

            emoji      = data["settings"]["currency_emoji"]
            result_msg = (
                f"✅ <b>Начислено</b>\n\n"
                f"@{target['username']} получает <b>{amount} {emoji}</b>\n"
                f"Новый баланс: {target['balance']} {emoji}"
            )

    except LookupError as e:
        error = (
            "❌ Экономика не инициализирована."
            if "group_not_found" in str(e)
            else f"❌ @{target_raw} не найден. Пусть напишет /start"
        )
    except PermissionError:
        error = "❌ Только владелец или администратор может использовать /mint"

    await msg.answer(error if error else result_msg)


@router.message(Command("take"))
async def cmd_take(msg: Message) -> None:
    """
    /take @username amount
    Privileged: remove money from a user (fine, plot mechanic, tax, etc.)
    """
    target_raw, amount = _parse(msg.text or "")
    if not target_raw or amount is None:
        await msg.answer("❌ Использование: <code>/take @username сумма</code>")
        return
    if amount <= 0:
        await msg.answer("❌ Сумма должна быть больше нуля.")
        return

    chat_id     = msg.chat.id
    issuer_id   = msg.from_user.id
    issuer_name = msg.from_user.username or msg.from_user.first_name

    error      = None
    result_msg = None

    try:
        async with group_session(chat_id) as data:
            if not is_privileged(data, issuer_id):
                raise PermissionError()

            ensure_user(data, issuer_id, issuer_name)

            t_uid, target = find_by_username(data, target_raw)
            if t_uid is None:
                raise LookupError("user_not_found")
            if target["balance"] < amount:
                raise ValueError("insufficient_funds")

            target["balance"]           -= amount
            target["stats"]["total_spent"] += amount
            log_tx(data, int(t_uid), None, amount, "take")

            emoji      = data["settings"]["currency_emoji"]
            result_msg = (
                f"✅ <b>Изъято</b>\n\n"
                f"У @{target['username']} изъято <b>{amount} {emoji}</b>\n"
                f"Новый баланс: {target['balance']} {emoji}"
            )

    except LookupError as e:
        error = (
            "❌ Экономика не инициализирована."
            if "group_not_found" in str(e)
            else f"❌ @{target_raw} не найден."
        )
    except PermissionError:
        error = "❌ Только владелец или администратор может использовать /take"
    except ValueError:
        error = "❌ У пользователя недостаточно средств."

    await msg.answer(error if error else result_msg)
