from uuid import NAMESPACE_URL, uuid5

import psycopg

from . import db
from .models import Citation, Draft, Source, Step

SAMPLES = [
    (
        "Knee Cut Pass",
        "top",
        ["kneecut", "passing", "nogi"],
        [
            ("Win the underhook", "Stay close as you control the far arm."),
            (
                "Slide the knee across",
                "Guide your knee across the near thigh toward the mat.",
            ),
            (
                "Clear the foot",
                "Free your trailing foot before settling in side control.",
            ),
        ],
    ),
    (
        "Backstep Pass",
        "top",
        ["backstep", "passing"],
        [
            ("Find your base", "Post before rotating."),
            ("Change direction", "Turn away from the knee shield."),
            ("Settle", "Rebuild a stable base."),
        ],
    ),
    (
        "Old School Sweep",
        "bottom",
        ["sweep"],
        [
            ("Turn to your side", "Stay close with the underhook."),
            ("Reach for the foot", "Maintain your connection."),
            ("Come up", "Follow the turn and stabilize on top."),
        ],
    ),
]


def seed(database=db.DATABASE):
    db.initialize(database)
    with psycopg.connect(database) as conn:
        for name, role, tags, cues in SAMPLES:
            key = uuid5(NAMESPACE_URL, "matbook:sample:" + name)
            if not conn.execute(
                "INSERT INTO techniques(id,status) VALUES (%s,'ai-generated') ON CONFLICT DO NOTHING",
                (key,),
            ).rowcount:
                continue
            sources = [
                Source(
                    id="a",
                    instructor="Coach A",
                    title="Sample · Half guard",
                    notes=cues[0][1],
                )
            ]
            if "kneecut" in tags:
                sources.append(
                    Source(
                        id="b",
                        instructor="Coach B",
                        title="Sample · Passing",
                        notes="Watch the angle of the hips as the knee clears the thigh.",
                    )
                )
            steps = [
                Step(
                    cue=cue,
                    detail=text,
                    stillId="step",
                    clipId="loop",
                    citations=[
                        Citation(
                            sourceId=src.id, startMs=i * 10000, endMs=i * 10000 + 4000
                        )
                        for src in sources
                    ],
                )
                for i, (cue, text) in enumerate(cues, 1)
            ]
            db.append_revision(
                conn,
                key,
                1,
                Draft(
                    name=name,
                    role=role,
                    position="Half Guard",
                    tags=["halfguard", *tags],
                    steps=steps,
                    sources=sources,
                ),
            )


if __name__ == "__main__":
    seed()
