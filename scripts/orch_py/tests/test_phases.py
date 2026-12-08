"""The phase table's queries: a phase's row, a handoff's sections by its
name, the handoff a phase consumes and that handoff's writer, the phase after
it and the phases from it, the handoffs a phase has due and those a step back
makes stale."""
from __future__ import annotations

from orch.phases import (handoff_sections, handoffs_due, handoffs_written_from, phase_handoff,
                         phase_next, phase_row, phase_writer, phases_from)


def test_a_held_phase_s_row_names_its_handoff_its_writer_and_the_sections_it_requires():
    row = phase_row("implement")

    assert (row.phase, row.handoff, row.writer, row.sections) == (
        "implement", "02-spec.md", "spec", ("Spec issue",))


def test_a_phase_the_table_does_not_hold_has_no_row():
    assert phase_row("plan") is None


def test_a_consumed_handoff_s_sections_are_its_row_s_and_a_name_no_row_consumes_has_none():
    assert handoff_sections("01-plan.md") == (
        "Decisions", "Rejected alternatives", "Constraints", "Open assumptions")
    assert handoff_sections("02-spec.md") == ("Spec issue",)
    assert handoff_sections("03-implement.md") == (
        "PR", "Spec issue", "Base SHA", "Deviations", "Verification")
    assert handoff_sections("nope.md") is None
    assert handoff_sections("") is None


def test_a_phase_s_handoff_is_the_one_it_consumes_and_done_or_an_unknown_phase_has_none():
    assert phase_handoff("review") == "03-implement.md"
    assert phase_handoff("done") is None
    assert phase_handoff("plan") is None


def test_a_phase_s_writer_is_the_phase_that_wrote_its_handoff_and_done_or_an_unknown_has_none():
    assert phase_writer("spec") == "plan"
    assert phase_writer("done") is None
    assert phase_writer("plan") is None


def test_the_phase_after_a_phase_is_the_next_row_and_the_last_or_an_unknown_phase_has_none():
    assert phase_next("spec") == "implement"
    assert phase_next("review") == "done"
    assert phase_next("done") is None
    assert phase_next("plan") is None


def test_the_phases_from_a_phase_are_it_and_every_later_one_and_an_unknown_phase_has_none():
    assert phases_from("implement") == ["implement", "review", "done"]
    assert phases_from("done") == ["done"]
    assert phases_from("plan") is None


def test_the_handoffs_due_at_a_phase_are_those_of_every_row_up_to_it():
    assert handoffs_due("spec") == ["01-plan.md"]
    assert handoffs_due("review") == ["01-plan.md", "02-spec.md", "03-implement.md"]
    assert handoffs_due("plan") == []


def test_the_handoffs_a_step_back_makes_stale_are_those_its_phase_or_a_later_one_wrote():
    assert handoffs_written_from("plan") == ["01-plan.md", "02-spec.md", "03-implement.md"]
    assert handoffs_written_from("spec") == ["02-spec.md", "03-implement.md"]
    assert handoffs_written_from("implement") == ["03-implement.md"]
    assert handoffs_written_from("review") == []
    assert handoffs_written_from("done") == []
