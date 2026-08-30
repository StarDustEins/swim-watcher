"""FSM unit tests: the sink rule's camera-approach veto.

Run: PYTHONPATH=. uv run python tests/test_fsm.py
"""

from app.ai.fsm import TrackFSM


def feed(fsm: TrackFSM, boxes: list[list[float]], dt: float = 0.1, t0: float = 100.0) -> str:
    state = "normal"
    for i, b in enumerate(boxes):
        state = fsm.update(t0 + i * dt, b, [])
    return state


def test_true_sink_is_drowning():
    fsm = TrackFSM(1)
    # constant-size box drifting straight down 8 units/frame for 4.5s
    boxes = [[400, 300 + i * 8, 560, 460 + i * 8] for i in range(45)]
    assert feed(fsm, boxes) == "drowning"
    print("ok: constant-size downward drift -> drowning")


def test_sink_with_area_growth_is_not_drowning():
    fsm = TrackFSM(1)
    # same downward drift but the box grows ~60% over the window: a swimmer
    # approaching the camera, not submerging
    boxes = [[400 - i * 2, 300 + i * 8, 560 + i * 2, 460 + i * 8] for i in range(45)]
    state = feed(fsm, boxes)
    assert state != "drowning", f"approaching-camera motion must not read as drowning, got {state}"
    print("ok: downward drift with growing box -> vetoed (not drowning)")


if __name__ == "__main__":
    test_true_sink_is_drowning()
    test_sink_with_area_growth_is_not_drowning()
    print("all fsm tests passed")
