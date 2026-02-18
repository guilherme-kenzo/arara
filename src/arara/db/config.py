from tortoise import Tortoise

TORTOISE_ORM = {
    "connections": {
        "default": "sqlite://./data/arara.db",
    },
    "apps": {
        "models": {
            "models": ["arara.db.models", "aerich.models"],
            "default_connection": "default",
        },
    },
}


def get_tortoise_config(db_url: str | None = None) -> dict:
    """Return Tortoise ORM config, optionally overriding the database URL."""
    config = TORTOISE_ORM.copy()
    if db_url:
        config = {**config, "connections": {"default": db_url}}
    return config


async def init_db(db_url: str | None = None) -> None:
    config = get_tortoise_config(db_url)
    await Tortoise.init(config=config)
    await Tortoise.generate_schemas()

    # Enable WAL mode for concurrent access (web + bot + celery)
    from tortoise import connections
    conn = connections.get("default")
    await conn.execute_query("PRAGMA journal_mode=WAL")


async def close_db() -> None:
    await Tortoise.close_connections()
