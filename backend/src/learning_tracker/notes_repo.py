"""Notes live as Markdown files in a git repo inside the data folder.

Every write is committed, so any change the agent makes can be inspected or reverted
with ordinary git. Uses dulwich (pure-Python git), so the app needs no git binary.
"""

import re
import threading
from pathlib import Path

from dulwich import porcelain
from dulwich.refs import Ref
from dulwich.repo import Repo

AUTHOR = b"Learning Tracker Agent <agent@learning-tracker.local>"
_lock = threading.Lock()


def slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug or "untitled"


class NotesRepo:
    def __init__(self, root: Path) -> None:
        self.root = root

    def ensure(self) -> Repo:
        self.root.mkdir(parents=True, exist_ok=True)
        if (self.root / ".git").exists():
            return Repo(str(self.root))
        repo = porcelain.init(str(self.root))
        repo.refs.set_symbolic_ref(Ref(b"HEAD"), Ref(b"refs/heads/main"))
        (self.root / "README.md").write_text(
            "# Learning notes\n\nOne folder per goal, one per module, one Markdown sheet per topic.\n"
            "Written by the Learning Tracker agent; every change is a commit.\n"
        )
        porcelain.add(repo, [str(self.root / "README.md")])
        porcelain.commit(repo, b"notes: initialise repository", author=AUTHOR, committer=AUTHOR, sign=False)
        return repo

    def resolve(self, rel_path: str) -> Path:
        root = self.root.resolve()
        target = (root / rel_path).resolve()
        if root not in target.parents:
            raise ValueError(f"path escapes the notes repo: {rel_path}")
        return target

    def write(self, rel_path: str, content: str, message: str) -> str:
        """Write a file and commit it. Returns the commit sha (an unchanged file returns HEAD)."""
        return self.write_many({rel_path: content}, message)

    def write_many(self, files: dict[str, str], message: str) -> str:
        """Write several text files in one commit. Returns the commit sha (no change returns HEAD)."""
        targets = {self.resolve(rel): content for rel, content in files.items()}
        with _lock:
            repo = self.ensure()
            for target, content in targets.items():
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(content if content.endswith("\n") else content + "\n")
            porcelain.add(repo, [str(t) for t in targets])
            staged = porcelain.status(repo).staged
            if not any(staged.values()):
                return repo.head().decode()
            sha = porcelain.commit(repo, message.encode(), author=AUTHOR, committer=AUTHOR, sign=False)
            return sha.decode()

    def read(self, rel_path: str) -> str:
        return self.resolve(rel_path).read_text()

    def history(self, rel_path: str, limit: int = 20) -> list[dict[str, str | int]]:
        """Commits that touched a file, newest first."""
        with _lock:
            repo = self.ensure()
            walker = repo.get_walker(paths=[rel_path.encode()], max_entries=limit)
            return [
                {
                    "commit": entry.commit.id.decode()[:10],
                    "message": entry.commit.message.decode().strip(),
                    "time": entry.commit.commit_time,
                }
                for entry in walker
            ]
