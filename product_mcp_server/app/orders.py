"""Which branch, or which combination of branches, can fill a list of products.

Pure logic over plain data (no DB, no HTTP), so every case is easy to test.

    stock:     {branch_code: {sku: quantity}}
    requested: {sku: quantity}

The plan prefers, in order:
  1. single branches that can fill the whole list on their own;
  2. otherwise, the smallest set of branches whose combined stock fills it
     (ties: the set with the most spare units), split per product;
  3. otherwise (not enough stock even in all branches together), everything
     available, plus the shortage per product.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from itertools import combinations


@dataclass
class Allocation:
    branch: str
    sku: str
    quantity: int


@dataclass
class OrderPlan:
    fulfillable: bool
    single_branches: list[str] = field(default_factory=list)
    split: list[Allocation] = field(default_factory=list)
    shortages: dict[str, int] = field(default_factory=dict)  # sku -> units missing


def _covers(branches: tuple[str, ...], stock: dict[str, dict[str, int]], requested: dict[str, int]) -> bool:
    return all(sum(stock[b].get(sku, 0) for b in branches) >= qty for sku, qty in requested.items())


def _spare(branches: tuple[str, ...], stock: dict[str, dict[str, int]], requested: dict[str, int]) -> int:
    return sum(sum(stock[b].get(sku, 0) for b in branches) - qty for sku, qty in requested.items())


def _allocate(branches, stock, requested) -> list[Allocation]:
    """Take each product from the branches holding the most of it first (fewer pickups)."""
    allocations = []
    for sku, qty in requested.items():
        remaining = qty
        for branch in sorted(branches, key=lambda b: (-stock[b].get(sku, 0), b)):
            take = min(remaining, stock[branch].get(sku, 0))
            if take > 0:
                allocations.append(Allocation(branch, sku, take))
                remaining -= take
            if remaining == 0:
                break
    return allocations


def plan_order(requested: dict[str, int], stock: dict[str, dict[str, int]]) -> OrderPlan:
    branches = sorted(stock)
    singles = [b for b in branches if _covers((b,), stock, requested)]
    if singles:
        return OrderPlan(fulfillable=True, single_branches=singles)

    # Few branches (3 today), so trying every combination by size is cheap and exact.
    for size in range(2, len(branches) + 1):
        fitting = [c for c in combinations(branches, size) if _covers(c, stock, requested)]
        if fitting:
            # max() keeps the first of equals, and combinations() come in branch-code order.
            best = max(fitting, key=lambda c: _spare(c, stock, requested))
            return OrderPlan(fulfillable=True, split=_allocate(best, stock, requested))

    shortages = {
        sku: qty - sum(stock[b].get(sku, 0) for b in branches)
        for sku, qty in requested.items()
        if sum(stock[b].get(sku, 0) for b in branches) < qty
    }
    return OrderPlan(fulfillable=False, split=_allocate(branches, stock, requested), shortages=shortages)
