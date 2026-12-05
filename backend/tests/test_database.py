from pathlib import Path

from app.database import check_database, initialize_database


def test_database_initializes_outside_source_tree(tmp_path: Path) -> None:
    data_dir = tmp_path / "user-data"

    database_path = initialize_database(data_dir)

    assert database_path == data_dir / "jarvis.db"
    assert database_path.is_file()
    assert check_database(database_path)
