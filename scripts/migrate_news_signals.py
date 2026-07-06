"""
Database migration script for news_signals table

Run this script to create the news_signals table in existing database.
"""

import sys
from pathlib import Path

# Add project root to path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

from src.storage import get_db, Base
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def migrate():
    """Create news_signals table"""
    logger.info("Starting database migration for news_signals table...")

    try:
        # Get database instance
        db = get_db()

        # Import NewsSignal model to register it
        from src.storage import NewsSignal

        # Create table using the engine from db instance
        Base.metadata.create_all(db._engine, tables=[NewsSignal.__table__])

        logger.info("✓ news_signals table created successfully")
        logger.info("Migration complete!")

    except Exception as e:
        logger.error(f"Migration failed: {e}")
        raise


if __name__ == "__main__":
    migrate()
