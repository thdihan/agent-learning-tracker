from pathlib import Path

import pytest
from dulwich.repo import Repo

from learning_tracker.notes_repo import NotesRepo, slugify


def test_write_commits_each_change(tmp_path: Path) -> None:
    repo = NotesRepo(tmp_path / "notes")
    sha1 = repo.write("goal/01-basics/intro.md", "# Intro", "notes: Intro")
    sha2 = repo.write("goal/01-basics/intro.md", "# Intro\n\nMore", "notes: Intro")
    assert sha1 != sha2
    assert repo.read("goal/01-basics/intro.md").endswith("More\n")
    assert len(list(Repo(str(tmp_path / "notes")).get_walker())) == 3  # init + 2


def test_unchanged_write_makes_no_commit(tmp_path: Path) -> None:
    repo = NotesRepo(tmp_path / "notes")
    sha1 = repo.write("a.md", "same", "notes: a")
    assert repo.write("a.md", "same", "notes: a") == sha1


def test_refuses_paths_outside_repo(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        NotesRepo(tmp_path / "notes").write("../escape.md", "x", "nope")


def test_slugify() -> None:
    assert slugify("Docker & Kubernetes: Basics!") == "docker-kubernetes-basics"
    assert slugify("!!!") == "untitled"
