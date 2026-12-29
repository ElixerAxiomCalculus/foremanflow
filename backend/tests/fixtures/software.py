"""An invented software company with 30 invented software firms, as the first user test had them."""

from pathlib import Path

PEERS = Path(__file__).with_name("software-peers-synthetic.csv")
FIGURES = {
    "net_sales": 48.0, "materials_cost": 4.1, "employee_cost": 31.2, "net_fixed_assets": 5.8, "power_fuel": 0.53,
    "operating_profit": 5.85, "finance_cost": 0.17, "net_profit": 4.62, "receivables": 10.56, "payables": 3.36,
    "borrowings": 1.74, "operating_cash_flow": 5.18,
}  # fmt: skip


def software_body(**changes: object) -> dict[str, object]:
    figures = [
        {"field_id": k, "value": str(v), "unit": "INR crore", "currency": "INR", "period": "FY2026"}
        for k, v in FIGURES.items()
    ]
    body: dict[str, object] = {
        "name": "OrbiLekh Flight Software Pvt Ltd",
        "stage": "operating",
        "products": ["flight software", "satellite ground control software"],
        "markets": ["aerospace"],
        "attributes": {"top_customer_share": 38.0, "export_share": 35.0, "headcount": 210.0},
        "figures": figures,
        "synthetic": True,
    }
    return body | changes
