"""Run two small synthetic consumers: python -m experiments.reservations.demo."""

import json

from . import Reservations


def inspection_desk() -> dict[str, bool]:
    """Two staff queue to inspect the same equipment."""
    slots = Reservations()
    equipment = "scope-bench"
    first = slots.claim(equipment, "Ada", "service/17")
    repeat = slots.claim(equipment, "Ada", "service/17")
    second_blocked = not slots.claim(equipment, "Lin", "service/18")
    foreign_release_blocked = not slots.release(equipment, "Lin", "service/17")
    first_canceled = slots.release(equipment, "Ada", "service/17")
    second_assigned = slots.claim(equipment, "Lin", "service/18")
    return {
        "first_assigned": first,
        "same_order_is_idempotent": repeat,
        "second_blocked_until_release": second_blocked,
        "foreign_release_blocked": foreign_release_blocked,
        "cancellation_passes_target_to_next_worker": (
            first_canceled and second_assigned and slots.owner(equipment).worker == "Lin"
        ),
    }


def orbit_board() -> dict[str, bool]:
    """A tabletop piece re-enters the same gate on a later move."""
    traffic = Reservations()
    gate = "north-orbit-gate"
    earlier = traffic.claim(gate, "blue-token", "move/11")
    canceled = traffic.release(gate, "blue-token", "move/11")
    later = traffic.claim(gate, "blue-token", "move/12")
    delayed_release_blocked = not traffic.release(gate, "blue-token", "move/11")
    still_active = traffic.owner(gate)
    current_move_exits = traffic.release(gate, "blue-token", "move/12")
    return {
        "same_piece_readmitted_on_new_move": earlier and canceled and later,
        "outdated_move_cannot_release_new_one": (
            delayed_release_blocked and still_active is not None and still_active.order == "move/12"
        ),
        "current_move_releases_the_gate": current_move_exits and traffic.owner(gate) is None,
    }


if __name__ == "__main__":
    cases = {"inspection_desk": inspection_desk(), "orbit_board": orbit_board()}
    print(json.dumps(cases, indent=2))
    raise SystemExit(0 if all(all(case.values()) for case in cases.values()) else 1)
