import asyncio
import uuid
import logging
from aiogram import Bot, Dispatcher, F, Router
from aiogram.types import (
    Message, InlineQuery, InlineQueryResultArticle, 
    InputTextMessageContent, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton
)
from aiogram.filters import Command
from aiogram.filters.callback_data import CallbackData
from aiocryptopay import AioCryptoPay, Networks

import config
import database

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")

bot = Bot(token=config.BOT_TOKEN)
dp = Dispatcher()
router = Router()

crypto_network = Networks.MAINNET if config.NETWORK.lower() == 'mainnet' else Networks.TESTNET
cryptopay = AioCryptoPay(token=config.CRYPTO_TOKEN, network=crypto_network)

# --- Утилиты логгера (Live Channel) ---
async def send_public_log(text: str):
    if config.LOG_CHANNEL_ID:
        try:
            await bot.send_message(config.LOG_CHANNEL_ID, text, parse_mode="HTML")
        except Exception as e:
            logging.error(f"Failed to send log to channel: {e}")

# --- Фабрика коллбеков ---
class DealCB(CallbackData, prefix="deal"):
    action: str
    id: str
    val: int = 0  # Используется для рейтингов (1 - лайк, -1 - дизлайк)

# --- Утилиты форматирования ---
def format_rating(user: dict) -> str:
    total = user['likes'] + user['dislikes']
    if total == 0:
        return "Рейтинг: Нет отзывов"
    percent = int((user['likes'] / total) * 100)
    return f"👍 {percent}% | Сделок: {user['success_deals']}"

async def build_text(deal: dict) -> str:
    status_map = {
        'WAITING': '🟡 Ожидание принятия',
        'PAYMENT': '🟠 Ожидание оплаты',
        'HOLD': '🔵 Средства в холде (Защищено)',
        'VERIFICATION': '🟣 Проверка работы',
        'COMPLETED': '🟢 Успешно завершена',
        'CANCELLED': '⚪️ Отменена',
        'DISPUTE': '🔴 Арбитраж'
    }
    status = status_map.get(deal['status'], deal['status'])
    
    buyer = await database.get_user(deal['buyer_id'])
    
    text = (
        f"🛡 <b>Swift Escrow | Сделка #{deal['id'][:8]}</b>\n\n"
        f"<b>Сумма:</b> {deal['amount']} {deal['asset']}\n"
        f"<b>Описание:</b> {deal['description']}\n"
        f"<b>Статус:</b> {status}\n\n"
        f"👤 <b>Заказчик:</b> <code>{deal['buyer_id']}</code>\n"
        f"└ <i>{format_rating(buyer)}</i>\n"
    )
    if deal.get('seller_id'):
        seller = await database.get_user(deal['seller_id'])
        text += (
            f"👤 <b>Исполнитель:</b> <code>{deal['seller_id']}</code>\n"
            f"└ <i>{format_rating(seller)}</i>\n"
        )
        
    text += f"\n<i>🔒 Работает на базе @CryptoBot API\nСоздатель: @Grobovoy</i>"
    return text

async def build_keyboard(deal: dict) -> InlineKeyboardMarkup:
    kb = []
    status = deal['status']
    d_id = deal['id']

    if status == 'WAITING':
        kb.append([InlineKeyboardButton(text="🤝 Принять сделку", callback_data=DealCB(action="accept", id=d_id).pack())])
        kb.append([InlineKeyboardButton(text="❌ Отменить", callback_data=DealCB(action="cancel", id=d_id).pack())])
    
    elif status == 'PAYMENT':
        kb.append([InlineKeyboardButton(text="💳 Оплатить (Crypto Pay)", url=deal['invoice_url'])])
        kb.append([InlineKeyboardButton(text="🔄 Проверить оплату", callback_data=DealCB(action="check", id=d_id).pack())])
        kb.append([InlineKeyboardButton(text="❌ Отменить", callback_data=DealCB(action="cancel", id=d_id).pack())])
    
    elif status == 'HOLD':
        kb.append([InlineKeyboardButton(text="✅ Работа сдана", callback_data=DealCB(action="done", id=d_id).pack())])
        kb.append([InlineKeyboardButton(text="⚖️ Арбитраж", callback_data=DealCB(action="dispute", id=d_id).pack())])
    
    elif status == 'VERIFICATION':
        kb.append([InlineKeyboardButton(text="🏁 Подтвердить и выплатить", callback_data=DealCB(action="confirm", id=d_id).pack())])
        kb.append([InlineKeyboardButton(text="⚖️ Арбитраж", callback_data=DealCB(action="dispute", id=d_id).pack())])
        
    elif status == 'COMPLETED':
        # Кнопки оценки появляются только если участник еще не голосовал
        rate_row = []
        if deal['buyer_rated'] == 0:
            rate_row.append(InlineKeyboardButton(text="Оценить исп. 👍", callback_data=DealCB(action="rate_seller", id=d_id, val=1).pack()))
            rate_row.append(InlineKeyboardButton(text="👎", callback_data=DealCB(action="rate_seller", id=d_id, val=-1).pack()))
        if deal['seller_rated'] == 0:
            rate_row.append(InlineKeyboardButton(text="Оценить зак. 👍", callback_data=DealCB(action="rate_buyer", id=d_id, val=1).pack()))
            rate_row.append(InlineKeyboardButton(text="👎", callback_data=DealCB(action="rate_buyer", id=d_id, val=-1).pack()))
        if rate_row:
            kb.append(rate_row)

    return InlineKeyboardMarkup(inline_keyboard=kb) if kb else None

# --- Хэндлеры ---
@router.message(Command("start"))
async def cmd_start(message: Message):
    text = (
        "🛡 <b>Swift Escrow | @SwiftDealBot</b>\n\n"
        "Мы решаем проблему доверия. Проводите безопасные сделки в любом чате Telegram без риска быть обманутым.\n\n"
        "<b>Как это работает (В ЛЮБОМ ЧАТЕ):</b>\n"
        "Введите: <code>@SwiftDealBot [сумма][валюта] [описание]</code>\n"
        "<i>Пример:</i> <code>@SwiftDealBot 100 USDT Код для сайта</code>\n\n"
        "<b>Почему нам доверяют:</b>\n"
        "🔹 <b>Открытый исходный код:</b> Весь код доступен для аудита на <a href='{config.GITHUB_URL}'>GitHub</a>.\n"
        "🔹 <b>Надежность:</b> Все активы хранятся на защищенных кошельках @CryptoBot (Crypto Pay API).\n"
        "🔹 <b>Прозрачность:</b> Фиксированная комиссия 2% при успешной сделке.\n"
        "🔹 <b>Live-Лог:</b> Публичный лог сделок.\n\n"
        "👨‍💻 <i>Создатель: @Grobovoy</i>"
    )
    await message.answer(text, parse_mode="HTML", disable_web_page_preview=True)

@router.message(Command("profile"))
async def cmd_profile(message: Message):
    user = await database.get_user(message.from_user.id)
    text = (
        f"👤 <b>Ваш профиль в Swift Escrow</b>\n\n"
        f"ID: <code>{message.from_user.id}</code>\n"
        f"Участвовал в сделках: <b>{user['total_deals']}</b>\n"
        f"Успешных сделок: <b>{user['success_deals']}</b>\n\n"
        f"👍 Лайков: <b>{user['likes']}</b>\n"
        f"👎 Дизлайков: <b>{user['dislikes']}</b>\n\n"
        f"<i>{format_rating(user)}</i>"
    )
    await message.answer(text, parse_mode="HTML")

@router.inline_query()
async def inline_query_handler(query: InlineQuery):
    parts = query.query.strip().split(' ', 2)
    if len(parts) < 3: return
    
    try:
        amount = float(parts[0])
        if amount <= 0: raise ValueError
    except ValueError: return
    
    asset = parts[1].upper()
    if asset not in config.SUPPORTED_ASSETS: return
        
    description = parts[2]
    deal_id = str(uuid.uuid4())
    
    await database.create_deal(deal_id, query.from_user.id, amount, asset, description)
    
    deal = await database.get_deal(deal_id)
    text = await build_text(deal)
    markup = await build_keyboard(deal)
    
    article = InlineQueryResultArticle(
        id=deal_id,
        title=f"🛡 Создать безопасную сделку: {amount} {asset}",
        description=f"Заморозка средств через Crypto Pay. Комиссия 2%.",
        input_message_content=InputTextMessageContent(message_text=text, parse_mode="HTML", disable_web_page_preview=True),
        reply_markup=markup
    )
    await query.answer([article], cache_time=0)

@router.callback_query(DealCB.filter())
async def process_deal_callbacks(query: CallbackQuery, callback_data: DealCB):
    deal_id = callback_data.id
    action = callback_data.action
    deal = await database.get_deal(deal_id)
    
    if not deal:
        return await query.answer("Сделка не найдена", show_alert=True)
        
    user_id = query.from_user.id
    is_buyer = user_id == deal['buyer_id']
    is_seller = user_id == deal.get('seller_id')

    # Обновление UI хелпер
    async def update_ui(d: dict):
        await bot.edit_message_text(
            inline_message_id=query.inline_message_id,
            text=await build_text(d),
            reply_markup=await build_keyboard(d),
            parse_mode="HTML",
            disable_web_page_preview=True
        )

    if action == "accept":
        if deal['status'] != 'WAITING': return await query.answer("Уже принята/отменена.", show_alert=True)
        if is_buyer: return await query.answer("Вы заказчик этой сделки.", show_alert=True)
            
        try:
            invoice = await cryptopay.create_invoice(asset=deal['asset'], amount=deal['amount'], payload=deal_id)
            await database.ensure_user(user_id)
            await database.update_deal(deal_id, seller_id=user_id, status='PAYMENT', inline_message_id=query.inline_message_id, invoice_id=invoice.invoice_id, invoice_url=invoice.bot_invoice_url)
            await database.increment_user_deals(deal['buyer_id'], False)
            await database.increment_user_deals(user_id, False)
            
            deal = await database.get_deal(deal_id)
            await update_ui(deal)
            await query.answer("Вы приняли сделку! Ожидаем оплату заказчика.")
            await send_public_log(f"🤝 <b>Сделка принята</b>\nСумма: {deal['amount']} {deal['asset']}\nID: <code>{deal_id[:8]}</code>")
        except Exception as e:
            logging.error(f"Invoice failed: {e}")
            await query.answer("Ошибка Crypto API.", show_alert=True)

    elif action == "cancel":
        if not is_buyer: return await query.answer("Только заказчик может отменить.", show_alert=True)
        if deal['status'] not in ['WAITING', 'PAYMENT']: return await query.answer("Уже нельзя отменить.", show_alert=True)
            
        if deal['invoice_id']:
            try: await cryptopay.delete_invoice(deal['invoice_id'])
            except: pass

        await database.update_deal(deal_id, status='CANCELLED', inline_message_id=query.inline_message_id)
        deal = await database.get_deal(deal_id)
        await update_ui(deal)
        await query.answer("Сделка отменена.")

    elif action == "check":
        if deal['status'] != 'PAYMENT': return await query.answer("Уже оплачено/отменено.", show_alert=True)
            
        invoices = await cryptopay.get_invoices(invoice_ids=deal['invoice_id'])
        if invoices and invoices[0].status == 'paid':
            await database.update_deal(deal_id, status='HOLD')
            deal = await database.get_deal(deal_id)
            await update_ui(deal)
            await query.answer("Оплата подтверждена. Средства заморожены 🔒")
            await send_public_log(f"🔒 <b>Средства в холде</b>\nСумма: {deal['amount']} {deal['asset']}\nID: <code>{deal_id[:8]}</code>")
        else:
            await query.answer("Счет еще не оплачен.", show_alert=True)

    elif action == "done":
        if not is_seller: return await query.answer("Только исполнитель нажимает это.", show_alert=True)
        if deal['status'] != 'HOLD': return await query.answer("Недопустимый статус.", show_alert=True)
            
        await database.update_deal(deal_id, status='VERIFICATION')
        deal = await database.get_deal(deal_id)
        await update_ui(deal)
        await query.answer("Работа отправлена на проверку.")

    elif action == "confirm":
        if not is_buyer: return await query.answer("Только заказчик подтверждает.", show_alert=True)
        if deal['status'] != 'VERIFICATION': return await query.answer("Недопустимый статус.", show_alert=True)
            
        payout = deal['amount'] * (1 - config.COMMISSION_RATE)
        try:
            await cryptopay.transfer(user_id=deal['seller_id'], asset=deal['asset'], amount=payout, spend_id=deal_id)
            await database.update_deal(deal_id, status='COMPLETED')
            
            # Увеличиваем успешные сделки
            await database.increment_user_deals(deal['buyer_id'], True)
            await database.increment_user_deals(deal['seller_id'], True)
            
            deal = await database.get_deal(deal_id)
            await update_ui(deal)
            await query.answer("Успешно! Деньги переведены исполнителю.")
            await send_public_log(f"✅ <b>Сделка успешно завершена</b>\nВыплачено: {payout} {deal['asset']}\nКомиссия системы: 2%")
        except Exception as e:
            logging.error(f"Transfer error: {e}")
            await query.answer("Ошибка перевода. Исполнитель должен быть зарегистрирован в @CryptoBot.", show_alert=True)

    elif action == "dispute":
        if not (is_buyer or is_seller): return await query.answer("Вы не участник.", show_alert=True)
        await database.update_deal(deal_id, status='DISPUTE')
        deal = await database.get_deal(deal_id)
        await update_ui(deal)
        await query.answer("Спор открыт.")
        await send_public_log(f"🔴 <b>Открыт Арбитраж</b>\nСделка: <code>{deal_id[:8]}</code>")
        
        if config.ADMIN_ID:
            admin_text = (
                f"🚨 <b>АРБИТРАЖ!</b>\nСделка: <code>{deal_id}</code>\n"
                f"Заказчик: <code>{deal['buyer_id']}</code> | Исполнитель: <code>{deal['seller_id']}</code>\n"
                f"Решение:\nВернуть заказчику: <code>/dispute {deal_id} buyer</code>\n"
                f"Отдать исполнителю: <code>/dispute {deal_id} seller</code>"
            )
            await bot.send_message(config.ADMIN_ID, admin_text, parse_mode="HTML")

    # --- ЛОГИКА ОЦЕНОК (Рейтинги) ---
    elif action == "rate_seller":
        if not is_buyer: return await query.answer("Только заказчик оценивает исполнителя.", show_alert=True)
        if deal['buyer_rated'] != 0: return await query.answer("Вы уже поставили оценку.", show_alert=True)
        
        is_like = callback_data.val == 1
        await database.add_user_rating(deal['seller_id'], is_like)
        await database.update_deal(deal_id, buyer_rated=1)
        deal = await database.get_deal(deal_id)
        await update_ui(deal)
        await query.answer("Спасибо! Рейтинг исполнителя обновлен.")

    elif action == "rate_buyer":
        if not is_seller: return await query.answer("Только исполнитель оценивает заказчика.", show_alert=True)
        if deal['seller_rated'] != 0: return await query.answer("Вы уже поставили оценку.", show_alert=True)
        
        is_like = callback_data.val == 1
        await database.add_user_rating(deal['buyer_id'], is_like)
        await database.update_deal(deal_id, seller_rated=1)
        deal = await database.get_deal(deal_id)
        await update_ui(deal)
        await query.answer("Спасибо! Рейтинг заказчика обновлен.")

# Админка арбитража
@router.message(Command("dispute"))
async def cmd_dispute(message: Message):
    if message.from_user.id != config.ADMIN_ID: return
    parts = message.text.split()
    if len(parts) != 3: return await message.answer("Формат: /dispute [id] [buyer|seller]")
        
    deal_id, winner = parts[1], parts[2]
    deal = await database.get_deal(deal_id)
    if not deal or deal['status'] != 'DISPUTE': return await message.answer("Сделка не найдена/не в арбитраже.")
        
    try:
        if winner == "seller":
            payout = deal['amount'] * (1 - config.COMMISSION_RATE)
            await cryptopay.transfer(user_id=deal['seller_id'], asset=deal['asset'], amount=payout, spend_id=f"disp_{deal_id}")
            await database.update_deal(deal_id, status='COMPLETED')
            await message.answer("Решено в пользу исполнителя.")
        elif winner == "buyer":
            await cryptopay.transfer(user_id=deal['buyer_id'], asset=deal['asset'], amount=deal['amount'], spend_id=f"disp_{deal_id}")
            await database.update_deal(deal_id, status='CANCELLED')
            await message.answer("Решено в пользу заказчика. Возврат.")
        else:
            return await message.answer("Опечатка: buyer или seller.")
            
        deal = await database.get_deal(deal_id)
        if deal['inline_message_id']:
            await bot.edit_message_text(
                inline_message_id=deal['inline_message_id'], text=await build_text(deal),
                reply_markup=await build_keyboard(deal), parse_mode="HTML"
            )
        await send_public_log(f"⚖️ <b>Арбитраж завершен</b>\nID: <code>{deal_id[:8]}</code>\nПобедитель: {winner}")
    except Exception as e:
        await message.answer(f"Ошибка перевода: {e}")

async def main():
    await database.init_db()
    dp.include_router(router)
    logging.info("Starting bot...")
    try: await dp.start_polling(bot)
    finally: await bot.session.close()

if __name__ == "__main__":
    asyncio.run(main())
