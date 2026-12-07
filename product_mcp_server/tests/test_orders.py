"""The order planner: single branch, smallest split, shortages."""
from app.orders import Allocation, plan_order

STOCK = {
    "CDMX-01": {"LAP": 2, "MSE": 8, "CAM": 7},
    "GDL-01": {"USB": 20, "MON": 6},
    "MTY-01": {"LAP": 14, "MSE": 12, "MON": 5},
}


def test_single_branches_listed_when_one_can_fill_everything():
    plan = plan_order({"LAP": 2, "MSE": 5}, STOCK)
    assert plan.fulfillable and plan.single_branches == ["CDMX-01", "MTY-01"]
    assert plan.split == [] and plan.shortages == {}


def test_smallest_split_when_no_single_branch_can():
    plan = plan_order({"LAP": 15, "CAM": 1}, STOCK)
    assert plan.fulfillable and plan.single_branches == []
    assert {a.branch for a in plan.split} == {"MTY-01", "CDMX-01"}
    assert sorted((a.branch, a.sku, a.quantity) for a in plan.split) == [
        ("CDMX-01", "CAM", 1), ("CDMX-01", "LAP", 1), ("MTY-01", "LAP", 14),
    ]


def test_split_takes_from_the_biggest_holder_first():
    plan = plan_order({"MON": 7, "USB": 1}, STOCK)
    assert plan.split == [Allocation("GDL-01", "MON", 6), Allocation("MTY-01", "MON", 1), Allocation("GDL-01", "USB", 1)]


def test_split_prefers_two_branches_over_three():
    stock = {"A": {"X": 5}, "B": {"X": 5, "Y": 1}, "C": {"Y": 1}}
    plan = plan_order({"X": 6, "Y": 1}, stock)
    assert {a.branch for a in plan.split} == {"A", "B"}


def test_among_equal_splits_the_one_with_more_spare_units_wins():
    stock = {"A": {"X": 1}, "B": {"X": 3}, "C": {"Y": 1}, "D": {"Y": 9}}
    plan = plan_order({"X": 1, "Y": 1}, stock)
    assert {a.branch for a in plan.split} == {"B", "D"}


def test_shortage_reports_everything_available_and_what_is_missing():
    plan = plan_order({"LAP": 20, "NOPE": 1}, STOCK)
    assert not plan.fulfillable
    assert plan.shortages == {"LAP": 4, "NOPE": 1}
    assert sum(a.quantity for a in plan.split if a.sku == "LAP") == 16


def test_no_branches_at_all():
    plan = plan_order({"LAP": 1}, {})
    assert not plan.fulfillable and plan.shortages == {"LAP": 1} and plan.split == []
