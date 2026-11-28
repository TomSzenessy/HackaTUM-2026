import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from studio import api, pipeline  # noqa: E402

# A tiny program with one of each problem: a circle, a copied method and an untested file.
COPIED = '''
    def total(self, rows):
        result = 0
        for row in rows:
            if row.active and row.amount > 0:
                result += row.amount * row.quantity
            elif row.refunded:
                result -= row.amount
        if result > 1000 and not rows[0].refunded:
            result = result * 0.97
        if result < 0 and len(rows) > 1:
            result = max(result, -rows[0].amount)
        return round(result, 2)
'''

FILES = {
    "README.md": "# Shop\n\nOrders are priced by the order service. Invoices are written by the billing module.\n",
    "shop/__init__.py": "",
    "shop/orders/__init__.py": "",
    "shop/orders/order.py": '''"""An order and its price."""
from shop.billing.invoice import Invoice


class Order:
''' + COPIED + '''
    def bill(self):
        return Invoice(self)
''',
    "shop/billing/__init__.py": "",
    "shop/billing/invoice.py": '''from shop.orders.order import Order


class Invoice:
    def __init__(self, order: Order):
        self.order = order
''' + COPIED,
    "shop/billing/money.py": '''"""Rounding rules for amounts."""


def cents(value):
    return int(round(value * 100))
''',
    "tests/test_money.py": '''from shop.billing.money import cents


def test_cents():
    assert cents(1.5) == 150
''',
}


@pytest.fixture(autouse=True)
def isolated_git(monkeypatch, tmp_path_factory):
    """No test sees the developer's git config (signing, hooks, identity); restored after each test (#74)."""
    empty = tmp_path_factory.getbasetemp() / "empty.gitconfig"
    empty.touch()
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(empty))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    for role in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{role}_NAME", "checkGPT Tester")
        monkeypatch.setenv(f"GIT_{role}_EMAIL", "test@checkgpt.invalid")


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    """Every report, cache and clone of a test goes into its own folder."""
    monkeypatch.setattr(pipeline, "DATA", tmp_path / "data")
    monkeypatch.setattr(pipeline, "REPOS", tmp_path / "repos")
    monkeypatch.setattr(pipeline, "REGISTRY", tmp_path / "cache" / "repos.json")
    monkeypatch.setattr(api, "CACHE", tmp_path / "cache")
    return tmp_path


@pytest.fixture
def shop(tmp_path):
    root = tmp_path / "shop-repo"
    for rel, text in FILES.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    git = ["git", "-C", str(root), "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "-c", "commit.gpgsign=false",
           "-c", "core.hooksPath=/dev/null"]
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    subprocess.run([*git, "add", "-A"], check=True)
    subprocess.run([*git, "commit", "-qm", "first version"], check=True)
    return root
