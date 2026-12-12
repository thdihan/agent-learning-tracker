"""Notes live as Markdown files in a git repo inside the data folder.

Every write is committed, so any change the agent makes can be inspected or reverted
with ordinary git. Uses dulwich (pure-Python git), so the app needs no git binary.
"""

import re
import threading
from pathlib import Path

from dulwich import porcelain
from dulwich.diff_tree import tree_changes
from dulwich.objects import Blob, Commit, Tree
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

    def head(self) -> str:
        with _lock:
            return self.ensure().head().decode()

    @staticmethod
    def _get[T](repo: Repo, sha: bytes, kind: type[T]) -> T:
        obj = repo[sha]
        if not isinstance(obj, kind):
            raise ValueError(f"{sha.decode()} is not a {kind.__name__.lower()}")
        return obj

    def changed_files(self, sha: str) -> dict[str, bytes | None]:
        """Files a commit changed, each with its content before the commit (None: the commit added it)."""
        with _lock:
            repo = self.ensure()
            commit = self._get(repo, sha.encode(), Commit)
            parent_tree = self._get(repo, commit.parents[0], Commit).tree if commit.parents else None
            out: dict[str, bytes | None] = {}
            for change in tree_changes(repo.object_store, parent_tree, commit.tree):
                old, new = change.old, change.new
                path = ((new.path if new else None) or (old.path if old else None) or b"").decode()
                out[path] = self._get(repo, old.sha, Blob).data if old and old.sha else None
            return out

    def content_at(self, sha: str, rel_path: str) -> bytes | None:
        with _lock:
            repo = self.ensure()
            tree = self._get(repo, self._get(repo, sha.encode(), Commit).tree, Tree)
            try:
                _, blob_sha = tree.lookup_path(repo.object_store.__getitem__, rel_path.encode())
            except KeyError:
                return None
            return self._get(repo, blob_sha, Blob).data

    def revert(self, sha: str, message: str) -> str:
        """Put every file a commit changed back the way it was before it, as a new commit.

        Refuses when a file was changed again after that commit, so later work is never lost.
        """
        before = self.changed_files(sha)
        for rel in before:
            path = self.resolve(rel)
            now = path.read_bytes() if path.exists() else None
            if now != self.content_at(sha, rel):
                raise ValueError(f"{rel} changed after that edit")
        with _lock:
            repo = self.ensure()
            removed: list[str] = []
            for rel, old in before.items():
                path = self.resolve(rel)
                if old is None:
                    path.unlink(missing_ok=True)
                    removed.append(rel)
                else:
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(old)
            kept = [str(self.resolve(rel)) for rel, old in before.items() if old is not None]
            if kept:
                porcelain.add(repo, kept)
            if removed:
                index = repo.open_index()
                for rel in removed:
                    del index[rel.encode()]
                index.write()
            return porcelain.commit(repo, message.encode(), author=AUTHOR, committer=AUTHOR, sign=False).decode()

    def remove_tree(self, rel_dir: str, message: str) -> str | None:
        """Delete a folder's files and commit. They stay in git history. Returns the sha, or None
        when there was nothing to remove."""
        root = self.resolve(rel_dir)
        with _lock:
            repo = self.ensure()
            if not root.is_dir():
                return None
            files = [p for p in root.rglob("*") if p.is_file()]
            index = repo.open_index()
            for path in files:
                key = path.relative_to(self.root.resolve()).as_posix().encode()
                if key in index:
                    del index[key]
                path.unlink()
            index.write()
            for folder in sorted((p for p in root.rglob("*") if p.is_dir()), key=lambda p: len(p.parts), reverse=True):
                folder.rmdir()
            root.rmdir()
            if not files:
                return None
            return porcelain.commit(repo, message.encode(), author=AUTHOR, committer=AUTHOR, sign=False).decode()


class CurrentNotesRepo(NotesRepo):
    """The notes repo of the current account's data space, looked up on every use."""

    def __init__(self) -> None:
        pass

    @property
    def root(self) -> Path:  # type: ignore[override]
        from .config import get_settings

        return get_settings().notes_dir

    @root.setter
    def root(self, _value: Path) -> None:
        raise AttributeError("CurrentNotesRepo follows the current account; it has no fixed root.")
