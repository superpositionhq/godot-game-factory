"""A task play's `after` (docs/task-probes.md 1.1): the plays it names are played on the same side first, a failed one
too, and it starts on the saved data they left; every other play starts clean, so one that ran in between has them
played again; a task with no `after` plays in the order it always did; and a name that is no task play of the task,
the play itself, a cycle, or two plays of which the second would clear the first's saves, is refused."""

import json
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from helpers import FakeProject, measuring, probe, side, task_with

from task_check import godot, judges, seeds, tasks

MEASURE = {"probe": "player", "field": "y", "agg": "max"}


def play(name, seconds, after=None):
    found = {"name": name, "seconds": seconds, "inputs": [{"t": 1.0, "key": "<Keyboard>/e", "press": True}]}
    return {**found, "after": after} if after is not None else found


def reading(name, of):
    return probe(name=name, play=of, measure=MEASURE)


class PlayOrder(unittest.TestCase):
    def played(self, task, project):
        s = side("reference", project, task)
        for _, c in tasks.checks(task):
            s.value(c)
        return [(p["seconds"], p["keep_saves"]) for p in project.plays]

    def test_a_play_runs_after_the_plays_it_names_on_what_they_saved(self):
        task = task_with(reading("reads", play("reads", 20, ["writes"])), reading("writes", play("writes", 10)))
        self.assertEqual(self.played(task, FakeProject(measuring(0))), [(10, False), (20, True)])

    def test_with_no_after_the_plays_keep_their_order_and_start_clean(self):
        task = task_with(reading("reads", play("reads", 20)), reading("writes", play("writes", 10)))
        self.assertEqual(self.played(task, FakeProject(measuring(0))), [(20, False), (10, False)])
        self.assertEqual(tasks.task_plays(task)["reads"]["after"], [])

    def test_a_chain_is_played_in_order(self):
        task = task_with(reading("ends", play("ends", 30, ["reads"])), reading("reads", play("reads", 20, ["writes"])),
                         reading("writes", play("writes", 10)))
        self.assertEqual(tasks.chain(task, "ends"), ["writes", "reads"])
        self.assertEqual(self.played(task, FakeProject(measuring(0))), [(10, False), (20, True), (30, True)])

    def test_a_play_in_between_cleared_the_saves_so_they_are_written_again(self):
        task = task_with(reading("writes", play("writes", 10)), reading("other", play("other", 15)),
                         reading("reads", play("reads", 20, ["writes"])))
        project = FakeProject(measuring(0))
        self.assertEqual(self.played(task, project), [(10, False), (15, False), (10, False), (20, True)])
        s = side("reference", FakeProject(measuring(0)), task)
        first = s.probe_play(tasks.checks(task)[0][1]["play"])
        s.probe_play(tasks.checks(task)[1][1]["play"])
        s.probe_play(tasks.checks(task)[2][1]["play"])
        self.assertIs(s.probe_play(tasks.checks(task)[0][1]["play"]), first, "its checks read its first play")

    def test_a_play_after_a_failed_one_still_runs(self):
        task = task_with(reading("reads", play("reads", 20, ["writes"])), reading("writes", play("writes", 10)))
        crashes, fine = measuring(0, crash=True), measuring(0)
        project = FakeProject(lambda seconds, shots, queries: (crashes if seconds == 10 else fine)(seconds, shots,
                                                                                                    queries))
        s = side("reference", project, task)
        value, _ = s.value(tasks.checks(task)[0][1])
        self.assertEqual([p["seconds"] for p in project.plays], [10, 20])
        self.assertIsNotNone(value, "the dependant read what the failed play left")

    def test_a_judges_play_may_run_after_a_probes(self):
        judge = {"kind": "judge", "name": "looks_saved", "question": "Is the level kept?",
                 "rubric": [{"key": "kept", "criterion": "The level is kept."}],
                 "plays": [play("shown", 20, ["writes"])]}
        task = task_with(judge, reading("writes", play("writes", 10)))
        project = FakeProject(measuring(0))
        side("reference", project, task).judge_plays(judges.judge(tasks.checks(task)[0][1]))
        self.assertEqual([p["seconds"] for p in project.plays], [10, 20])

    def test_a_play_without_after_starts_clean_right_after_one_that_kept_the_saves(self):
        task = task_with(reading("reads", play("reads", 20, ["writes"])), reading("writes", play("writes", 10)),
                         reading("other", play("other", 15)))
        project = FakeProject(measuring(0))
        self.assertEqual(self.played(task, project), [(10, False), (20, True), (15, False)])

    def test_a_reader_starts_on_its_own_chain_alone(self):
        """`reads` names `one`; `two` ran after `one` and left its saves too: they are not `reads`'s to start on."""
        task = task_with(reading("one", play("one", 10)), reading("two", play("two", 12, ["one"])),
                         reading("reads", play("reads", 20, ["one"])))
        s = side("reference", FakeProject(measuring(0)), task)
        for _, c in tasks.checks(task):
            s.value(c)
        self.assertEqual([(p["seconds"], p["keep_saves"]) for p in s.project.plays],
                         [(10, False), (12, True), (10, False), (20, True)])
        self.assertEqual(s.saves, ["play_one", "play_reads"])

    def test_the_saves_a_side_holds_are_tracked_play_by_play(self):
        task = task_with(reading("writes", play("writes", 10)), reading("reads", play("reads", 20, ["writes"])),
                         probe("idle"))
        s = side("reference", FakeProject(measuring(0)), task)
        seen = []
        for _, c in tasks.checks(task):
            s.value(c)
            seen.append(list(s.saves))
        self.assertEqual(seen, [["play_writes"], ["play_writes", "play_reads"], ["look"]])

    def test_a_replay_keeps_its_files_beside_the_first_plays(self):
        task = task_with(reading("writes", play("writes", 10)), reading("other", play("other", 15)),
                         reading("reads", play("reads", 20, ["writes"])))
        with tempfile.TemporaryDirectory() as kept:
            s = side("reference", FakeProject(measuring(0)), task)
            s.evidence = kept
            for _, c in tasks.checks(task):
                s.value(c)
            self.assertEqual(sorted(p.name for p in (Path(kept) / "reference").iterdir()),
                             ["play_other", "play_reads", "play_writes", "play_writes_again"])

    def test_a_play_that_keeps_the_saved_data_says_so_in_its_spec_and_nothing_is_deleted_before_it(self):
        specs, forgot = [], []

        def job(label, argv, cwd, timeout, gpu=False, env=None):
            specs.append(json.loads(Path(str(argv[argv.index("-taskProbe") + 1])).read_text(encoding="utf-8")))
            return types.SimpleNamespace(exit_code=0, timed_out=False, output="", seconds=1.0, waited=0.0)

        with tempfile.TemporaryDirectory() as folder, mock.patch.object(seeds, "forget_saves", forgot.append):
            project = godot.Project(folder, types.SimpleNamespace(job=job, editor="godot"), "start")
            project.play(5, 0, 60)
            project.play(5, 0, 60, keep_saves=True)
        self.assertEqual(["keep_saves" in s for s in specs], [False, True])
        self.assertEqual(len(forgot), 1, "the saved data is deleted before the first play alone")

    def test_what_the_game_prints_while_it_closes_is_read_by_no_check(self):
        """The probe marks the play's end in the game's log before it tells the game it is closing: a `log` probe and
        a `log_absent` check read up to the mark; a crash is still looked for in the whole log."""
        from task_check import check
        log = ("Godot Engine v4.7.2.stable.official\nERROR: during the play\n" + godot.PLAY_END
               + "\nERROR: while closing\nERROR: at exit\n")
        self.assertEqual(godot.during(log), "Godot Engine v4.7.2.stable.official\nERROR: during the play\n")
        self.assertEqual(godot.during("ERROR: the game quit by itself\n"), "ERROR: the game quit by itself\n")
        self.assertEqual(godot.during(""), "")
        counted = probe("errors", measure={"probe": "log", "pattern": "^ERROR"}, expect={"op": "==", "value": 1})
        quiet = {"kind": "log_absent", "name": "no_close_error", "pattern": "while closing|at exit"}
        loud = {"kind": "log_absent", "name": "no_play_error", "pattern": "during the play"}
        task = task_with(counted, quiet, loud)

        def answer(seconds, shots, queries):
            return measuring(0)(seconds, shots, queries)[0], log

        s = side("reference", FakeProject(answer), task)
        rows = {r["name"]: r for r in check.Grade(task, "reference", s, s, {}).run()["checks"]}
        self.assertTrue(rows["errors"]["passed"], rows["errors"]["detail"])
        self.assertTrue(rows["no_close_error"]["passed"], "a line printed while the game closes is not caught")
        self.assertFalse(rows["no_play_error"]["passed"], "one printed during the play still is")
        crashed = side("reference", FakeProject(lambda *a: (measuring(0)(*a)[0], godot.PLAY_END
                                                            + "\nProgram crashed with signal 11\n")), task)
        self.assertTrue(crashed.boot(60)["crashed"], "a crash while closing is still a crash")

    def test_unknown_names_itself_and_cycles_are_refused(self):
        for checks, said in [
                ([reading("reads", play("reads", 20, ["nowhere"]))], "runs after nowhere, which is no task play"),
                ([reading("reads", play("reads", 20, ["look"]))], "runs after look, which is no task play"),
                ([reading("reads", play("reads", 20, ["reads"]))], "names itself in its after"),
                ([reading("one", play("one", 10, ["two"])), reading("two", play("two", 10, ["one"]))], "a cycle")]:
            with self.assertRaises(ValueError) as caught:
                task_with(*checks)
            self.assertIn(said, str(caught.exception))
        with self.assertRaises(ValueError):  # a check carries no after: it is a task play's alone
            task_with({**reading("reads", play("reads", 20)), "after": ["writes"]})

    def test_two_plays_named_together_must_follow_each_other(self):
        loose = [reading("reads", play("reads", 20, ["one", "two"])), reading("one", play("one", 10)),
                 reading("two", play("two", 12))]
        with self.assertRaises(ValueError) as caught:
            task_with(*loose)
        self.assertIn("runs after one and two, but neither runs after the other", str(caught.exception))
        self.assertIn('give two "after": ["one"], or one "after": ["two"]', str(caught.exception))
        loose[2] = reading("two", play("two", 12, ["one"]))
        task = task_with(*loose)
        self.assertEqual(self.played(task, FakeProject(measuring(0))), [(10, False), (12, True), (20, True)])

    def test_two_plays_named_in_either_order_play_in_their_own(self):
        task = task_with(reading("reads", play("reads", 20, ["two", "one"])), reading("one", play("one", 10)),
                         reading("two", play("two", 12, ["one"])))
        self.assertEqual(tasks.chain(task, "reads"), ["one", "two"])
        self.assertEqual(self.played(task, FakeProject(measuring(0))), [(10, False), (12, True), (20, True)])

    def test_a_name_twice_in_one_after_is_refused(self):
        with self.assertRaises(ValueError) as caught:
            task_with(reading("reads", play("reads", 20, ["one", "one"])), reading("one", play("one", 10)))
        self.assertIn("task play reads names one twice in its after", str(caught.exception))

    def test_a_replay_that_goes_otherwise_is_noted_on_the_reader(self):
        from task_check import check
        task = task_with(reading("writes", play("writes", 10)), reading("other", play("other", 15)),
                         reading("reads", play("reads", 20, ["writes"])))
        fine, cut = measuring(0), measuring(0)
        calls = []

        def answer(seconds, shots, queries):
            calls.append(seconds)
            probe, log = (cut if calls.count(10) == 2 and seconds == 10 else fine)(seconds, shots, queries)
            if calls.count(10) == 2 and seconds == 10:
                probe = dict(probe, ended="shutdown")
            return probe, log
        s = side("reference", FakeProject(answer), task)
        rows = {r["name"]: r for r in check.Grade(task, "reference", side("start", FakeProject(measuring(0)), task), s, {}).run()["checks"]}
        self.assertEqual(calls, [10, 15, 10, 20])
        self.assertIn("play_writes, played again for its saved data, did not go as its first play: it ended shutdown "
                      "(first: time)", rows["reads"]["detail"])
        self.assertNotIn("played again", rows["writes"]["detail"])
        same = side("reference", FakeProject(measuring(0)), task)
        graded = check.Grade(task, "reference", side("start", FakeProject(measuring(0)), task), same, {}).run()["checks"]
        self.assertNotIn("played again", {r["name"]: r for r in graded}["reads"]["detail"])
        self.assertIsNone(check.replay_note("play_x", *[s.played["play_other"]] * 2))


if __name__ == "__main__":
    unittest.main()
