"""
Pytest configuration and fixtures for test cleanup.
"""
import pytest


@pytest.fixture(scope="session", autouse=True)
def cleanup_test_outputs():
    """
    Automatically deletes all files created during tests.
    Runs once after all tests have completed.
    """
    yield  # Tests run here

    from src.config import OUTPUT_DIR

    if OUTPUT_DIR.exists():
        # Test date: 1800-01-01 (will never appear in real data)
        test_patterns = [
            "reachable_18000101_*.parquet",  # Test date: 1800-01-01
            "td_graph_18000101.pkl",          # Cached test graphs
        ]

        for pattern in test_patterns:
            for file_path in OUTPUT_DIR.glob(pattern):
                try:
                    file_path.unlink()
                except Exception as e:
                    print(f"Cannot delete {file_path.name}: {e}")
