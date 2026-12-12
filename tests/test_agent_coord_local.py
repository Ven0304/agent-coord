#!/usr/bin/env python3
"""Offline tests for what this copy adds to the original: the ledger, generated files, read-only copies, updating.
Kept apart from test_agent_coord.py so the original's own changes to that file merge cleanly."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
import unittest.mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_agent_coord as original  # noqa: E402
sys.path.insert(0, str(original.ROOT))
import coord  # noqa: E402
import update  # noqa: E402

OK = {"at": "2026-12-12", "answers": True, "writes": True}
# Does what it is told in MOCK_DO, inside the folder it was started in, and reports that folder.
FAKE_MEMBER = r"""
import json, os, subprocess, sys
args, prompt = sys.argv[1:], sys.stdin.read()
do = os.environ.get("MOCK_DO", "")
out = ""
if do == "write":
    open("hello.txt", "w").write("broken")
    open("new.txt", "w").write("x")
elif do == "commit":
    subprocess.run(["git", "-c", "user.name=a", "-c", "user.email=a@a", "commit", "-qam", "sneaky"], check=True)
elif do == "git":
    run = lambda *a: subprocess.run(["git", *a], capture_output=True, text=True).stdout
    out = json.dumps({"log": run("log", "--format=%s", "--all"), "status": run("status", "--porcelain"), "remote": run("remote", "-v"), "branch": run("branch", "--show-current"), "files": sorted(os.listdir("."))})
elif do == "prompt":
    out = prompt
resume = args[args.index("--resume") + 1] if "--resume" in args else ""
print(json.dumps({"result": f"{os.getcwd()}|{out}", "session_id": resume or "s1", "usage": {"input_tokens": 100, "output_tokens": 5}}))
"""
FAKE_CODEX = r"""
import sys
args = sys.argv[1:]
sandbox = next(a for a in args if a.startswith("sandbox_mode=")).split("=")[1].strip('"')
print(f"sandbox: {sandbox}\nreasoning effort: high\nsession id: c1\n--------\ntokens used\n1,234", file=sys.stderr)
open(args[args.index("-o") + 1], "w").write(f"in {sandbox}")
"""


def link_folder(link: Path, target: Path) -> None:
    if os.name == "nt":
        subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], check=True, capture_output=True)
    else:
        link.symlink_to(target, target_is_directory=True)


def git(folder: Path, *args: str) -> str:
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=folder, check=True, capture_output=True, text=True).stdout


class LocalTests(unittest.TestCase):
    run_coord = original.CliIntegrationTests.run_coord
    write_config = original.CliIntegrationTests.write_config

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve()
        self.cfg = self.root / "cfg" / "config.json"
        self.repo = self.root / "proj"
        self.repo.mkdir()
        original.init_git_repo(self.repo)
        (self.root / "temp").mkdir()
        self.env = {k: str(self.root / "temp") for k in ("TMPDIR", "TEMP", "TMP")}
        member = original.write_exec(self.root / "member.py", FAKE_MEMBER)
        codex = original.write_exec(self.root / "codex.py", FAKE_CODEX)
        self.write_config({
            "members": {
                "m": {"kind": "claude", "cmd": [sys.executable, member], "short": "M"},
                "c": {"kind": "codex", "cmd": [sys.executable, codex], "short": "C"},
            },
            "tested": {"m": OK, "c": OK}, "scenes": {},
        })

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def go(self, scene: str, task: str, *args: str, do: str = "", folder: Path | None = None) -> subprocess.CompletedProcess[str]:
        return self.run_coord("run", scene, str(folder or self.repo), task, *args, extra_env={**self.env, "MOCK_DO": do})

    def leftovers(self) -> list[str]:
        return [p.name for p in (self.root / "temp").iterdir() if p.name.startswith(coord.COPY_PREFIX)]

    # ---- the copy

    def test_a_member_that_only_looks_cannot_change_the_project(self) -> None:
        before = git(self.repo, "rev-parse", "HEAD")
        wrote = self.go("ask", "hi", "--to", "m", do="write")
        self.assertEqual(wrote.returncode, 0, wrote.stderr)
        self.assertIn("动的是临时副本", wrote.stderr)
        self.assertEqual((self.repo / "hello.txt").read_text(), "hello\n")
        self.assertFalse((self.repo / "new.txt").exists())
        (self.repo / "hello.txt").write_text("mine\n")
        committed = self.go("ask", "hi", "--to", "m", do="commit")
        self.assertEqual(committed.returncode, 0, committed.stderr)
        self.assertEqual(git(self.repo, "rev-parse", "HEAD"), before)
        self.assertEqual((self.repo / "hello.txt").read_text(), "mine\n")
        self.assertEqual(self.leftovers(), [])

    def test_the_copy_is_the_project_as_it_is_now_with_history_and_no_remote(self) -> None:
        git(self.repo, "branch", "other")
        git(self.repo, "remote", "add", "origin", "https://user:secret-token@example.com/x.git")
        (self.repo / ".gitignore").write_text(".env\n")
        (self.repo / ".env").write_text("KEY=1")
        git(self.repo, "add", ".gitignore")
        (self.repo / "hello.txt").write_text("changed\n")
        (self.repo / "中文 new.txt").write_text("n")
        status = git(self.repo, "-c", "core.quotePath=false", "status", "--porcelain")
        seen = json.loads(self.go("ask", "hi", "--to", "m", do="git").stdout.split("|", 1)[1].split("\n[接下来]")[0])
        self.assertIn("init", seen["log"])
        self.assertEqual(sorted(line[:2] for line in seen["status"].splitlines()), sorted(line[:2] for line in status.splitlines()))
        self.assertEqual(seen["remote"], "")
        self.assertEqual(seen["branch"], git(self.repo, "branch", "--show-current"))
        self.assertIn("中文 new.txt", seen["files"])
        self.assertNotIn(".env", seen["files"])

    def test_paths_in_the_task_and_the_answer_are_translated(self) -> None:
        out = self.go("ask", f"看 {self.repo}的代码，别看 {self.repo}-old", "--to", "m", do="prompt")
        self.assertEqual(out.returncode, 0, out.stderr)
        answer = out.stdout.split("\n[接下来]")[0]
        self.assertNotIn(coord.COPY_PREFIX, answer)  # what it said about the copy is said about the project
        self.assertIn(f"{self.repo}-old", answer)
        self.assertEqual(coord.swap_path("/a/b/c.py /a/bc /a/b。", "/a/b", "/t/b"), "/t/b/c.py /a/bc /t/b。")

    def test_a_follow_up_finds_the_copy_where_it_was_and_up_to_date(self) -> None:
        self.assertEqual(self.go("review", "hi", "--to", "m").returncode, 0)
        state = json.loads((self.cfg.parent / "state.json").read_text(encoding="utf-8"))
        place = state["copies"]["m:s1"]
        self.assertFalse(os.path.exists(place))
        with unittest.mock.patch.dict(os.environ, self.env), unittest.mock.patch.object(tempfile, "tempdir", None):
            (self.repo / "hello.txt").write_text("round two\n")
            root, _, copy, _ = coord.make_copy(str(self.repo), place)
            try:
                self.assertEqual(root, place)
                self.assertEqual(Path(copy, "hello.txt").read_text(), "round two\n")
            finally:
                coord.remove_tree(root)
            # Only a place this script itself would have made is ever used again (it is deleted afterwards).
            other, _, _, _ = coord.make_copy(str(self.repo), str(self.root / "precious"))
            coord.remove_tree(other)
            self.assertFalse((self.root / "precious").exists())

    def test_subfolders_plain_folders_worktrees_and_size_limit(self) -> None:
        sub = self.repo / "pkg"
        sub.mkdir()
        (sub / "a.py").write_text("x")
        self.assertIn(f"{sub}|", self.go("ask", "hi", "--to", "m", folder=sub).stdout)
        plain = self.root / "plain"
        (plain / "node_modules").mkdir(parents=True)
        (plain / "a.txt").write_text("x")
        self.assertIn(f"{plain}|", self.go("ask", "hi", "--to", "m", folder=plain).stdout)
        tree = self.root / "wt"
        git(self.repo, "worktree", "add", "-q", "-b", "side", str(tree))
        seen = self.go("ask", "hi", "--to", "m", do="git", folder=tree)
        self.assertIn('"branch": "side', seen.stdout)
        self.assertIn("init", seen.stdout)
        with unittest.mock.patch.object(coord, "MAX_COPY_FILES", 0), self.assertRaises(coord.Fail) as caught:
            coord.make_copy(str(plain))
        self.assertIn("--in-place", str(caught.exception))

    def test_git_hook_variables_do_not_lead_back_to_the_project(self) -> None:
        before = git(self.repo, "rev-parse", "HEAD")
        self.env.update(GIT_DIR=str(self.repo / ".git"), GIT_WORK_TREE=str(self.repo), GIT_INDEX_FILE=str(self.repo / ".git" / "index"))
        (self.repo / "hello.txt").write_text("mine\n")
        out = self.go("ask", "hi", "--to", "m", do="commit")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(git(self.repo, "rev-parse", "HEAD"), before)

    def test_a_members_env_file_does_not_bring_them_back(self) -> None:
        env_file = self.root / "member.env"
        env_file.write_text(f"GIT_DIR={self.repo / '.git'}\nKEEP=1\n", encoding="utf-8")
        env = coord.environment({"kind": "claude", "cmd": ["x"], "env_file": str(env_file)})
        self.assertNotIn("GIT_DIR", env)
        self.assertEqual(env["KEEP"], "1")

    def test_ignored_files_stay_behind_even_when_the_folder_holds_nothing_else(self) -> None:
        (self.repo / ".gitignore").write_text("*.env\nprivate/\n")
        for name in ("config", "private"):
            (self.repo / name).mkdir()
            (self.repo / name / "local.env").write_text("KEY=1")
        _, files, by_git = coord._files_to_copy(str(self.repo / "config"))
        self.assertTrue(by_git)
        self.assertNotIn("config/local.env", files)
        self.assertEqual(coord._files_to_copy(str(self.repo / "private"))[1], ["local.env"])  # named by the user itself
        (self.repo / ".git" / "HEAD").write_text("broken")
        with self.assertRaises(coord.Fail):
            coord._files_to_copy(str(self.repo / "config"))

    def test_a_tracked_folder_swapped_for_a_link_is_not_followed(self) -> None:
        (self.repo / "data").mkdir()
        (self.repo / "data" / "a.json").write_text("project")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-qm", "data")
        (self.repo / "data" / "a.json").unlink()
        (self.repo / "data").rmdir()
        outside = self.root / "outside"
        outside.mkdir()
        (outside / "a.json").write_text("SECRET")
        link_folder(self.repo / "data", outside)
        root, _, copy, note = coord.make_copy(str(self.repo))
        try:
            self.assertFalse(os.path.exists(os.path.join(copy, "data", "a.json")))
            self.assertIn("data/a.json", note)
        finally:
            coord.remove_tree(root)

    def test_a_temp_file_still_in_use_does_not_cost_the_answer(self) -> None:
        with unittest.mock.patch.object(os, "remove", side_effect=PermissionError("in use")):
            coord.drop_file(str(self.repo / "hello.txt"))
        coord.drop_file(None)

    def test_links_and_pointers_back_to_a_repository_are_not_copied(self) -> None:
        plain, outside = self.root / "plain", self.root / "outside"
        (plain / "nested").mkdir(parents=True)
        outside.mkdir()
        (outside / "secret.txt").write_text("s")
        (plain / "nested" / ".git").write_text(f"gitdir: {self.repo / '.git'}")
        (plain / "nested" / "a.txt").write_text("a")
        link_folder(plain / "linked", outside)
        _, files, by_git = coord._files_to_copy(str(plain))
        self.assertEqual([f.replace(os.sep, "/") for f in files], ["nested/a.txt"])
        self.assertFalse(by_git)
        self.assertTrue(coord.remove_tree(str(plain)))
        self.assertTrue((outside / "secret.txt").exists())

    def test_a_project_reached_through_a_link_and_chinese_neighbours(self) -> None:
        link = self.root / "entry"
        link_folder(link, self.repo)
        out = self.go("ask", f"看 {link / 'hello.txt'}", "--to", "m", "--me", "none", do="prompt", folder=link)
        self.assertNotIn(str(link), out.stdout.split("\n[接下来]")[0])
        for name in ("项目", "项目备份"):
            (self.root / name).mkdir()
        here = str(self.root / "项目")
        self.assertEqual(coord.swap_path(f"{here}的代码和{here}备份", here, "X"), f"X的代码和{here}备份")
        if os.name == "nt":
            self.assertEqual(coord.swap_path(here.replace("\\", "/", 2) + "\\a", here, "X"), "X\\a")

    def test_two_follow_ups_at_once_do_not_share_a_copy(self) -> None:
        temp = self.root / "temp"
        with unittest.mock.patch.object(tempfile, "tempdir", str(temp)):
            busy = temp.resolve() / f"{coord.COPY_PREFIX}abcd1234"
            busy.mkdir()
            with self.assertRaises(coord.Fail) as caught:
                coord.make_copy(str(self.repo), str(busy))
        self.assertIn("另一次追问", str(caught.exception))
        self.assertTrue(busy.exists())

    def test_codex_is_read_only_unless_it_is_given_work(self) -> None:
        self.assertIn("in read-only", self.go("ask", "hi", "--to", "c").stdout)
        work = self.go("work", "hi", "--to", "c")
        self.assertIn("in workspace-write", work.stdout)
        self.assertEqual(work.returncode, 0, work.stderr)

    # ---- generated files

    def test_generated_files_are_named_not_attached(self) -> None:
        (self.repo / "web").mkdir()
        (self.repo / "web" / "package-lock.json").write_text('{"LOCKED": 1}\n')
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-qm", "lock")
        (self.repo / "web" / "package-lock.json").write_text('{"LOCKED": 2}\n')
        (self.repo / "hello.txt").write_text("real change\n")
        (self.repo / "yarn.lock").write_text("NEWLOCK\n")
        (self.repo / "lockfile.md").write_text("handwritten\n")
        out = self.go("review", "审", "--to", "c")
        self.assertIn("web/package-lock.json、yarn.lock", out.stderr)
        text, _ = coord.collect_diff(str(self.repo), "审", None)
        self.assertIn("real change", text)
        self.assertIn("handwritten", text)
        self.assertIn("web/package-lock.json、yarn.lock", text)
        self.assertNotIn("LOCKED", text)
        self.assertNotIn("NEWLOCK", text)
        everything, _ = coord.collect_diff(str(self.repo), "审", "HEAD", True)
        self.assertIn("LOCKED", everything)
        self.assertIn("NEWLOCK", everything)

    def test_when_only_generated_files_changed_they_are_attached(self) -> None:
        (self.repo / "yarn.lock").write_text("ONLYLOCK\n")
        text, _ = coord.collect_diff(str(self.repo), "审", None)
        self.assertIn("ONLYLOCK", text)
        (self.repo / "yarn.lock").write_text("BIGLOCK\n" * 40000)
        _, path = coord.collect_diff(str(self.repo), "审", None)
        assert path is not None
        self.assertGreater(os.path.getsize(path), 300000)
        os.remove(path)

    # ---- ledger and temp files

    def test_ledger_has_numbers_and_no_content_and_is_capped(self) -> None:
        self.go("ask", "TOPSECRET", "--to", "m", do="prompt")
        self.go("ask", "hi", "--to", "c")
        path = self.cfg.parent / "runs.jsonl"
        self.assertNotIn("TOPSECRET", path.read_text(encoding="utf-8"))
        runs = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
        self.assertEqual([(r["member"], r["tokens"], r["result"]) for r in runs], [("m", 105, "ok"), ("c", 1234, "ok")])
        shown = self.run_coord("stats")
        self.assertIn("m / ask：1 次", shown.stdout)
        self.assertIn("1,234", shown.stdout)
        self.assertEqual(self.run_coord("stats", "--days", "x").returncode, 1)

        path.write_bytes(b"not json\n\xff\xfe\n" + (json.dumps(runs[0]) + "\n").encode() * 1200)
        self.go("ask", "hi", "--to", "m")
        self.assertEqual(len(path.read_text(encoding="utf-8").splitlines()), coord.MAX_RUNS_KEPT)
        self.run_coord("reset")
        self.assertFalse(path.exists())

    def test_a_ledger_that_cannot_be_read_is_left_alone(self) -> None:
        with unittest.mock.patch.dict(os.environ, {"AGENT_COORD_CONFIG": str(self.cfg)}):
            (self.cfg.parent / "runs.jsonl").write_text('{"at": "1"}\n' * 5)
            with unittest.mock.patch.object(coord, "read_runs", side_effect=PermissionError("busy")):
                coord.note_run("ask", "m", "", "", 1, 1, "ok")
            self.assertEqual(len(coord.read_runs()), 5)

    def test_a_failed_call_still_counts_what_it_spent(self) -> None:
        failing = original.write_exec(self.root / "failing.py", "import sys\nprint('tokens used\\n5,000\\nquota', file=sys.stderr)\nsys.exit(1)\n")
        self.write_config({"members": {"c": {"kind": "codex", "cmd": [sys.executable, failing], "short": "C"}}, "tested": {"c": OK}, "scenes": {}})
        self.assertEqual(self.go("ask", "hi", "--to", "c").returncode, 2)
        shown = self.run_coord("stats").stdout
        self.assertIn("失败 1 次", shown)
        self.assertIn("合计 5,000 token", shown)

    def test_only_old_files_of_our_own_are_cleaned_up(self) -> None:
        temp = self.root / "temp"
        old, young = time.time() - 8 * 86400, time.time() - 86400 / 2
        for name, at in (("coord-ask.abcd1234.log", old), ("coord-plan.abcd1234.log", young), ("coord-notes.txt", old), ("other.abcd1234.log", old)):
            (temp / name).write_text("x")
            os.utime(temp / name, (at, at))
        crashed = temp / f"{coord.COPY_PREFIX}dead"
        crashed.mkdir()
        (crashed / coord.COPY_MARK).write_text("x")
        not_ours = temp / f"{coord.COPY_PREFIX}backup"
        not_ours.mkdir()
        (not_ours / "precious.txt").write_text("x")
        for folder in (crashed, not_ours):
            os.utime(folder, (old, old))
        self.go("ask", "hi", "--to", "c")
        left = {p.name for p in temp.iterdir()}
        self.assertNotIn("coord-ask.abcd1234.log", left)
        self.assertNotIn(crashed.name, left)
        self.assertLessEqual({"coord-plan.abcd1234.log", "coord-notes.txt", "other.abcd1234.log", not_ours.name}, left)

    # ---- updating

    def test_merge_keeps_both_sides_and_stops_on_a_clash(self) -> None:
        base = {"a": b"1\n2\n3\n4\n5\n", "gone": b"x", "same": b"s"}
        theirs = {"a": b"1\n2\n3\n4\nFIVE\n", "added": b"new", "same": b"s"}
        merged, clash = update.merge({"a": b"ONE\n2\n3\n4\n5\n", "gone": b"x", "same": b"mine", "own": b"o"}, base, theirs)
        self.assertEqual(clash, [])
        self.assertEqual(merged, {"a": b"ONE\n2\n3\n4\nFIVE\n", "added": b"new", "same": b"mine", "own": b"o"})
        merged, clash = update.merge({"a": b"1\n2\n3\n4\nMINE\n"}, base, theirs)
        self.assertIn("a", clash)
        self.assertTrue(update.MARKER_RE.search(merged["a"].decode()))

    def test_deploy_replaces_backs_up_and_puts_back_on_failure(self) -> None:
        one, two, backups = self.root / "one", self.root / "two", self.root / "backups"
        for folder in (one, two):
            (folder / "sub").mkdir(parents=True)
            (folder / "SKILL.md").write_text("old")
            (folder / "sub" / "stale.md").write_text("stale")
        update.deploy({"SKILL.md": b"new"}, [one, two], backups)
        self.assertEqual(update.local_tree(one), {"SKILL.md": b"new"})
        self.assertFalse((one / "sub").exists())
        self.assertEqual(len(list(backups.rglob("stale.md"))), 2)

        real = update.replace_folder

        def fails_on_two(files: update.Tree, target: Path) -> None:
            if target == two and files["SKILL.md"] == b"newer":
                raise OSError("locked")
            real(files, target)

        with unittest.mock.patch.object(update, "replace_folder", fails_on_two), self.assertRaises(update.Stop):
            update.deploy({"SKILL.md": b"newer"}, [one, two], backups)
        self.assertEqual((one / "SKILL.md").read_text(), "new")

        (backups / "family-photos").mkdir()
        for number in range(5):
            update.deploy({"SKILL.md": b"%d" % number}, [one], backups)
        kept = [p.name for p in backups.iterdir()]
        self.assertIn("family-photos", kept)
        self.assertEqual(len(kept), update.BACKUPS_KEPT + 1)
        with self.assertRaises(update.Stop):  # backups inside what is being replaced
            update.deploy({"SKILL.md": b"x"}, [one], one / "backup")

    def test_deploy_survives_a_change_of_case_and_refuses_links(self) -> None:
        place, outside = self.root / "place", self.root / "outside"
        (place / "references").mkdir(parents=True)
        (place / "references" / "extend.md").write_text("same")
        update.replace_folder({"references/Extend.md": b"same"}, place)
        self.assertEqual((place / "references" / "Extend.md").read_text(), "same")
        update.replace_folder({"References/Extend.md": b"same"}, place)
        self.assertEqual((place / "References" / "Extend.md").read_text(), "same")
        outside.mkdir()
        (outside / "precious.md").write_text("keep")
        link_folder(place / "linked", outside)
        with self.assertRaises(update.Stop):
            update.deploy({"SKILL.md": b"x"}, [place], self.root / "backups")
        self.assertTrue((outside / "precious.md").exists())

    def test_a_copy_edited_on_its_own_is_not_overwritten_silently(self) -> None:
        one, two, backups = self.root / "one", self.root / "two", self.root / "set" / "backup"
        for folder in (one, two):
            folder.mkdir()
            (folder / "SKILL.md").write_text("old")
        update.deploy({"SKILL.md": b"v1"}, [one, two], backups)
        record = backups.parent / "installed.json"
        new = {"SKILL.md": b"v2"}

        def edited(known: Path = record) -> list[Path]:
            return update.edited_since({t: update.digest(update.local_tree(t)) for t in (one, two)}, new, {}, known)

        self.assertEqual(edited(), [])
        self.assertEqual(edited(self.root / "no-record.json"), [one, two])  # never installed from here: not known
        (two / "SKILL.md").write_text("edited there")
        self.assertEqual(edited(), [two])
        held = {one: update.digest(update.local_tree(one))}
        with unittest.mock.patch.object(update, "settings_folder", lambda: backups.parent):
            with self.assertRaises(update.Stop) as caught:
                update.install(new, [one, two], held, False)
            self.assertEqual(caught.exception.code, 3)
            self.assertEqual((one / "SKILL.md").read_text(), "v1")
            # The place the files came from has moved on since they were taken.
            (one / "SKILL.md").write_text("newer work")
            with self.assertRaises(update.Stop):
                update.install(new, [one], held, False)
            # Edited while the tests were running: not even --overwrite covers that.
            with unittest.mock.patch.object(update, "verify", lambda _: (one / "SKILL.md").write_text("typed meanwhile")), self.assertRaises(update.Stop):
                update.install(new, [one], held, True)
            self.assertEqual((one / "SKILL.md").read_text(), "typed meanwhile")

    def test_everything_is_put_back_when_the_record_cannot_be_written(self) -> None:
        one, backups = self.root / "one", self.root / "set" / "backup"
        one.mkdir()
        (one / "SKILL.md").write_text("old")
        (backups.parent / "installed.json").mkdir(parents=True)  # a folder in its place
        with self.assertRaises(update.Stop):
            update.deploy({"SKILL.md": b"new"}, [one], backups)
        self.assertEqual((one / "SKILL.md").read_text(), "old")

    def test_replacing_a_source_folder_leaves_its_repository_alone(self) -> None:
        (self.repo / ".git" / "refs" / "empty" / "deep").mkdir(parents=True)
        (self.repo / "gone").mkdir()
        (self.repo / "gone" / "x.md").write_text("x")
        update.replace_folder({"hello.txt": b"new"}, self.repo)
        self.assertTrue((self.repo / ".git" / "refs" / "empty" / "deep").is_dir())
        self.assertFalse((self.repo / "gone").exists())
        place, outside = self.root / "place", self.root / "outside"
        (outside / "empty").mkdir(parents=True)
        place.mkdir()
        link_folder(place / "__pycache__", outside)
        with self.assertRaises(update.Stop):
            update.replace_folder({"a": b"a"}, place)
        self.assertTrue((outside / "empty").is_dir())

    def test_one_update_at_a_time(self) -> None:
        with unittest.mock.patch.object(update, "settings_folder", lambda: self.root / "set"):
            with update.only_one(), self.assertRaises(update.Stop):
                with update.only_one():
                    pass
            with update.only_one():
                pass

    def test_rename_covers_the_original_and_spares_its_address(self) -> None:
        self.assertEqual(update.renamed_path("agent-cast/cast.py"), "coord.py")
        self.assertEqual(update.renamed_path("tests/test_agent_cast.py"), "tests/test_agent_coord.py")
        self.assertIsNone(update.renamed_path("other-skill/SKILL.md"))
        self.assertIsNone(update.renamed_path("agent-cast/update.py"))
        address = b"https://github.com/KKKKhazix/khazix-skills/tree/main/agent-cast"
        self.assertEqual(update.renamed_text("agent-cast/README.md", address + b" agent-cast `cast.py`"), address + b" agent-coord `coord.py`")


if __name__ == "__main__":
    unittest.main()
