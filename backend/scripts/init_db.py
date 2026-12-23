"""Create the MongoDB indexes. Run from backend/ with: python -m scripts.init_db"""

from app.core.config import get_settings
from app.db.mongo import create_client, ensure_indexes


def main() -> None:
    settings = get_settings()
    with create_client(settings) as client:
        ensure_indexes(client[settings.mongodb_db_name])
    print(f"Indexes are ready in database '{settings.mongodb_db_name}'.")


if __name__ == "__main__":
    main()
