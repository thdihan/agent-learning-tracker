import sqlite3

from alembic import command

from learning_tracker.config import get_settings
from learning_tracker.migrate import alembic_config


def test_upgrade_from_first_release_keeps_linked_rows() -> None:
    """Batch migrations rebuild tables that others reference; that must work with real data."""
    cfg = alembic_config()
    command.downgrade(cfg, "0001")
    db = sqlite3.connect(get_settings().db_path)
    db.execute("PRAGMA foreign_keys=ON")
    db.executescript(
        """
        INSERT INTO goal(title, slug, description, status, version, archived, created_at)
            VALUES ('g', 'g', '', 'active', 1, 0, '2026-01-01');
        INSERT INTO module(goal_id, title, slug, position, guide_md, milestone) VALUES (1, 'm', 'm', 0, '', '');
        INSERT INTO topic(module_id, title, slug, position, est_hours, description, prerequisite_ids, source_refs,
            removed) VALUES (1, 't', 't', 0, 1, '', '[]', '[]', 0);
        INSERT INTO topic(module_id, parent_id, title, slug, position, est_hours, description, prerequisite_ids,
            source_refs, removed) VALUES (1, 1, 'sub', 't--sub', 0, 1, '', '[]', '[]', 0);
        INSERT INTO logentry(goal_id, day, raw_text, created_at) VALUES (1, '2026-01-03', 'x', '2026-01-03');
        INSERT INTO masteryevent(topic_id, log_id, level, confidence, evidence, created_at)
            VALUES (1, 1, 'INTRODUCED', 1, 'x', '2026-03-04 10:00:00');
        INSERT INTO dailyplan(goal_id, day, hours, window, mode, level, summary, created_at)
            VALUES (1, '2026-01-02', 2, '', 'MIXED', '', '', '2026-01-02');
        INSERT INTO planblock(plan_id, position, minutes, mode, deliverable, status)
            VALUES (1, 0, 60, 'LEARN', 'x', 'todo');
        """
    )
    db.commit()
    db.close()

    command.upgrade(cfg, "head")

    db = sqlite3.connect(get_settings().db_path)
    assert db.execute("SELECT day FROM masteryevent").fetchall() == [("2026-01-03",)]  # the log's day
    assert db.execute("SELECT title, status FROM planblock").fetchall() == [("", "todo")]
    assert db.execute("PRAGMA foreign_key_check").fetchall() == []
    # A topic with subtopics became a section; its subtopic stays an atomic topic.
    assert db.execute("SELECT title, kind FROM topic ORDER BY id").fetchall() == [("t", "section"), ("sub", "topic")]
