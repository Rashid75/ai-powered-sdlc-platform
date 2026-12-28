"""The AI tasks an administrator assigns a model to, and the steps each one covers.

A task is what the administrator sees (one model, one optional fallback); a step is one kind of
model call inside it. A new small AI feature adds a step to an existing task, so it needs no new
setting and no schema change. Usage is recorded per task and step.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class TaskDefinition:
    key: str
    name: str
    description: str
    # step key -> what people see. Empty: nothing in the platform uses the task yet.
    steps: dict[str, str]


TASKS: dict[str, TaskDefinition] = {
    t.key: t
    for t in (
        TaskDefinition(
            "requirement_analysis",
            "Requirement Analysis",
            "Reads requirements, documents and answers, finds what is missing and drafts text "
            "for people to edit.",
            {
                "requirement_analysis": "AI analysis",
                "document_extraction": "Read documents",
                "answer_assist": "Answer help",
                "answer_synthesis": "Final answer",
            },
        ),
        TaskDefinition(
            "requirement_engineering",
            "Requirement Engineering",
            "Writes the specification: user stories, acceptance criteria, rules and NFRs.",
            {"requirement_generation": "Generate specification"},
        ),
        TaskDefinition(
            "quality_checking",
            "Quality Checking",
            "Scores the specification and looks for answers that contradict each other.",
            {"quality_check": "Quality check", "answer_check": "Answer check"},
        ),
        TaskDefinition(
            "existing_system_analysis",
            "Existing System / Code Analysis",
            "Reads the current system and its code. Today this check is part of Requirement "
            "Analysis and uses that model.",
            {},
        ),
        TaskDefinition(
            "test_case_generation",
            "Test Case Generation",
            "Writes test cases from approved requirements.",
            {},
        ),
    )
}
