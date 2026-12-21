from dataclasses import dataclass, field


@dataclass
class LineItem:
    name: str
    unit_price: float
    quantity: int


@dataclass
class Order:
    items: list = field(default_factory=list)

    def add_item(self, name, unit_price, quantity):
        self.items.append(LineItem(name, unit_price, quantity))

    def subtotal(self) -> float:
        return sum(item.unit_price * item.quantity for item in self.items)
