"""Per-night charges that a listed price may leave out, so an answer can warn about them.

Only rates checked against a primary or operator source are here (December 2026):
- Tourism tax: RM10 per room per night for foreign guests; Malaysian citizens and permanent
  residents are exempt. Airbnb, Agoda and Booking.com collect it at checkout for online bookings
  (Airbnb help article 3362; Customs TTx policy 2/2023).
- Selangor sustainability fee (Fi Kelestarian), from 1 January 2026, per room per night, usually
  paid at the property: RM5 for unrated stays such as Airbnb apartments and 1-3 star hotels, RM7 for
  4-5 star hotels, RM2 for budget hotels and hostels.
- Penang heritage fee: RM2 per room per night (3 star and below), RM3 (4 star and up).
Kuala Lumpur has no city levy of its own. Other states are left out until their rates are checked.
"""
from dataclasses import dataclass

TOURISM_TAX = 10

SELANGOR_WORDS = (
    "selangor", "petaling jaya", "subang", "shah alam", "cyberjaya", "puchong", "ampang jaya",
    "kajang", "bangi", "klang", "seri kembangan", "serdang", "damansara perdana", "kota damansara",
    "ara damansara", "mutiara damansara", "sunway", "usj", "rawang", "selayang", "batu caves",
    "semenyih", "sepang", "dengkil", "balakong",
)
PENANG_WORDS = ("penang", "pulau pinang", "george town", "georgetown", "butterworth", "bayan lepas")


@dataclass(frozen=True)
class Fees:
    state: str              # "selangor", "penang" or "" when no local fee is known to apply
    local_name: str         # Chinese name of the local fee
    local_per_night: int    # 0 when none
    tourism_tax: int = TOURISM_TAX

    def as_dict(self) -> dict:
        return {"tourism_tax_foreigners": self.tourism_tax, "local_fee": self.local_per_night,
                "local_fee_name": self.local_name}


def state_of(text: str) -> str:
    t = text.lower()
    if any(w in t for w in SELANGOR_WORDS):
        return "selangor"
    if any(w in t for w in PENANG_WORDS):
        return "penang"
    return ""


def fees_for(address: str, name: str = "", rated_4_star: bool = False) -> Fees:
    state = state_of(f"{address} {name}")
    if state == "selangor":
        return Fees(state, "雪兰莪可持续费", 7 if rated_4_star else 5)
    if state == "penang":
        return Fees(state, "槟城遗产费", 3 if rated_4_star else 2)
    return Fees("", "", 0)


def fees_sentence(fees: Fees, nights: int = 1) -> str:
    """One line for an answer: what a foreign guest may pay on top, for the whole stay."""
    parts = [f"外国游客另有旅游税 RM{fees.tourism_tax}/晚（平台多在结账时收，马来西亚公民和 PR 免）"]
    if fees.local_per_night:
        parts.append(f"{fees.local_name} RM{fees.local_per_night}/晚（通常入住时付）")
    total = (fees.tourism_tax + fees.local_per_night) * max(nights, 1)
    tail = f"，{nights} 晚最多另加约 RM{total}" if nights > 1 else ""
    return "；".join(parts) + tail + "。"
