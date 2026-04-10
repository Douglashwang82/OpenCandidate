"""Tests for the policy position store."""

import os
import tempfile
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

import pytest

# We patch DB_PATH to use a temp file so tests don't touch the real DB
import opencandidate.memory as memory_module


@pytest.fixture
def tmp_db(tmp_path):
    """Redirect the DB and seed dir to temp locations for isolation."""
    tmp_db_path = tmp_path / "positions" / "test.db"
    tmp_seed_dir = Path(__file__).parent.parent / "positions" / "seed"

    with patch.object(memory_module, "DB_PATH", tmp_db_path), \
         patch.object(memory_module, "SEED_DIR", tmp_seed_dir):
        memory_module.init_db()
        yield tmp_db_path


def test_init_db_creates_file(tmp_db):
    assert tmp_db.exists()


def test_seed_positions_loaded(tmp_db):
    topics = memory_module.list_all_topics()
    assert "housing" in topics
    assert "climate" in topics


def test_get_positions_for_domain_returns_approved(tmp_db):
    positions = memory_module.get_positions_for_domain("housing")
    assert len(positions) >= 1
    assert positions[0].approved is True
    assert positions[0].topic == "housing"


def test_get_positions_for_domain_unknown_returns_empty(tmp_db):
    positions = memory_module.get_positions_for_domain("underwater_basket_weaving")
    assert positions == []


def test_upsert_increments_version(tmp_db):
    # Seed already loaded v1; upsert creates v2
    new_pos = memory_module.upsert_position(
        topic="housing",
        summary="Updated housing stance.",
        detail="More detail here.",
        supporting_values=["equity"],
        approved=True,
    )
    assert new_pos.version == 2
    assert new_pos.position_id == "pos_housing_v2"


def test_old_version_still_retrievable_by_id(tmp_db):
    memory_module.upsert_position(
        topic="housing",
        summary="v2 housing stance.",
        detail="v2 detail.",
        supporting_values=["equity"],
        approved=True,
    )
    v1 = memory_module.get_position_by_id("pos_housing_v1")
    assert v1 is not None
    assert v1.version == 1


def test_get_positions_returns_only_latest_approved(tmp_db):
    # After v2 is added, get_positions_for_domain should return v2
    memory_module.upsert_position(
        topic="housing",
        summary="v2 housing stance.",
        detail="v2 detail.",
        supporting_values=["equity"],
        approved=True,
    )
    positions = memory_module.get_positions_for_domain("housing")
    assert len(positions) == 1
    assert positions[0].version == 2


def test_unapproved_position_not_returned(tmp_db):
    memory_module.upsert_position(
        topic="education",
        summary="Education draft.",
        detail="Not yet approved.",
        supporting_values=["equity"],
        approved=False,
    )
    positions = memory_module.get_positions_for_domain("education")
    assert positions == []
