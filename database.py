import aiosqlite
import os

DB_NAME = '/data/deals.db' if os.path.exists('/data') else 'deals.db'

async def init_db():
    async with aiosqlite.connect(DB_NAME) as db:
        # Таблица сделок
        await db.execute('''
            CREATE TABLE IF NOT EXISTS deals (
                id TEXT PRIMARY KEY,
                inline_message_id TEXT,
                buyer_id INTEGER,
                seller_id INTEGER,
                amount REAL,
                asset TEXT,
                description TEXT,
                status TEXT,
                invoice_id INTEGER,
                invoice_url TEXT,
                buyer_rated INTEGER DEFAULT 0,
                seller_rated INTEGER DEFAULT 0
            )
        ''')
        # Таблица юзеров (для кармы)
        await db.execute('''
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                total_deals INTEGER DEFAULT 0,
                success_deals INTEGER DEFAULT 0,
                likes INTEGER DEFAULT 0,
                dislikes INTEGER DEFAULT 0
            )
        ''')
        await db.commit()

async def ensure_user(user_id: int):
    async with aiosqlite.connect(DB_NAME) as db:
        await db.execute('INSERT OR IGNORE INTO users (user_id) VALUES (?)', (user_id,))
        await db.commit()

async def get_user(user_id: int) -> dict:
    await ensure_user(user_id)
    async with aiosqlite.connect(DB_NAME) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute('SELECT * FROM users WHERE user_id = ?', (user_id,)) as cursor:
            return dict(await cursor.fetchone())

async def increment_user_deals(user_id: int, is_success: bool = False):
    async with aiosqlite.connect(DB_NAME) as db:
        query = 'UPDATE users SET total_deals = total_deals + 1'
        if is_success:
            query += ', success_deals = success_deals + 1'
        query += ' WHERE user_id = ?'
        await db.execute(query, (user_id,))
        await db.commit()

async def add_user_rating(user_id: int, is_like: bool):
    async with aiosqlite.connect(DB_NAME) as db:
        field = 'likes' if is_like else 'dislikes'
        await db.execute(f'UPDATE users SET {field} = {field} + 1 WHERE user_id = ?', (user_id,))
        await db.commit()

async def create_deal(deal_id: str, buyer_id: int, amount: float, asset: str, description: str):
    await ensure_user(buyer_id)
    async with aiosqlite.connect(DB_NAME) as db:
        await db.execute(
            'INSERT INTO deals (id, buyer_id, amount, asset, description, status) VALUES (?, ?, ?, ?, ?, ?)',
            (deal_id, buyer_id, amount, asset, description, 'WAITING')
        )
        await db.commit()

async def get_deal(deal_id: str) -> dict:
    async with aiosqlite.connect(DB_NAME) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute('SELECT * FROM deals WHERE id = ?', (deal_id,)) as cursor:
            row = await cursor.fetchone()
            return dict(row) if row else None

async def update_deal(deal_id: str, **kwargs):
    if not kwargs: return
    set_clause = ', '.join([f"{k} = ?" for k in kwargs.keys()])
    values = list(kwargs.values()) + [deal_id]
    async with aiosqlite.connect(DB_NAME) as db:
        await db.execute(f'UPDATE deals SET {set_clause} WHERE id = ?', values)
        await db.commit()
