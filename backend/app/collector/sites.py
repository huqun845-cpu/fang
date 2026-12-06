"""City and site URL rules for Malaysian property portals.

Every URL pattern here was checked against the live sites in December 2026. PropertyGuru and
iProperty share one platform and region codes. Mudah filters price server-side; EdgeProp,
Speedhome and iBilik are filtered after reading.
"""
from dataclasses import dataclass
from urllib.parse import quote, urlencode

from pydantic import BaseModel, Field


@dataclass(frozen=True)
class City:
    key: str
    name: str
    propertyguru: str
    mudah: str
    edgeprop: str
    speedhome: str
    ibilik: str
    states: tuple[str, ...]


CITIES: dict[str, City] = {c.key: c for c in [
    City("kl", "Kuala Lumpur", "kuala-lumpur-58jok", "kuala-lumpur", "kuala-lumpur",
         "kuala-lumpur", "kuala-lumpur", ("kuala lumpur",)),
    City("sel", "Selangor", "selangor-45nk1", "selangor", "selangor", "selangor", "selangor",
         ("selangor", "putrajaya")),
    City("cyb", "Cyberjaya", "cyberjaya-7pmtb", "selangor-cyberjaya", "selangor/cyberjaya",
         "cyberjaya", "selangor", ("selangor", "putrajaya")),
    City("pen", "Penang", "penang-5qvq6", "penang", "penang", "penang", "penang",
         ("penang", "pulau pinang")),
    City("jb", "Johor Bahru", "johor-bahru-v2xvv", "johor", "johor/johor-bahru", "johor-bahru",
         "johor", ("johor",)),
    City("srb", "Seremban", "seremban-wnzhv", "negeri-sembilan-seremban", "negeri-sembilan/seremban",
         "seremban", "negeri-sembilan", ("negeri sembilan",)),
    City("mlk", "Melaka", "melaka-city-p6ijx", "melaka", "melaka", "melaka", "melaka",
         ("melaka", "malacca")),
    City("kk", "Kota Kinabalu", "kota-kinabalu-uu4dg", "sabah-kota-kinabalu", "sabah/kota-kinabalu",
         "kota-kinabalu", "sabah", ("sabah",)),
    City("kch", "Kuching", "kuching-s70ov", "sarawak-kuching", "sarawak/kuching", "kuching",
         "sarawak", ("sarawak",)),
]}

# Bank auction (lelong) listings by state on settlers.com.my, Klang Valley only (checked Dec 2026)
AUCTION_STATES = {"kl": "kuala-lumpur", "sel": "selangor", "cyb": "selangor"}

STATE_WORDS = ("kuala lumpur", "selangor", "putrajaya", "penang", "pulau pinang", "johor",
               "negeri sembilan", "melaka", "malacca", "sabah", "sarawak", "perak", "pahang", "kedah")


class SearchCriteria(BaseModel):
    city: str = Field(default="kl", pattern="^(" + "|".join(CITIES) + ")$")
    deal: str = Field(default="rent", pattern="^(rent|buy)$")
    property_type: str = Field(default="any", pattern="^(any|condo|landed|room)$")
    min_price: int = Field(default=0, ge=0)
    max_price: int = Field(default=0, ge=0)
    bedrooms: int = Field(default=0, ge=0, le=10)
    keyword: str = Field(default="", max_length=120)
    deep: bool = False


@dataclass(frozen=True)
class SiteQuery:
    site: str
    url: str
    scraped: bool = True
    paginated: bool = False
    server_filters: str = ""


def build_queries(c: SearchCriteria, page: int = 1) -> list[SiteQuery]:
    city = CITIES[c.city]
    rent = c.deal == "rent"
    listing = "rent" if rent else "sale"

    pg_type = "condo" if c.property_type == "condo" else "property"
    pg_params: dict[str, int] = {}
    if c.min_price:
        pg_params["minPrice"] = c.min_price
    if c.max_price:
        pg_params["maxPrice"] = c.max_price
    if c.bedrooms:
        pg_params["bedrooms"] = c.bedrooms
    if page > 1:
        pg_params["page"] = page
    pg_q = f"?{urlencode(pg_params)}" if pg_params else ""

    if c.property_type == "condo":
        m_type = "apartment-condominium"
    elif c.property_type == "landed":
        m_type = "houses"
    elif c.property_type == "room" and rent:
        m_type = "rooms"
    else:
        m_type = "properties"
    m_params: dict[str, str | int] = {}
    if c.min_price or c.max_price:
        m_params["monthly_rent" if rent else "price"] = f"{c.min_price}-{c.max_price or 99999999}"
    if page > 1:
        m_params["o"] = page
    m_q = f"?{urlencode(m_params)}" if m_params else ""

    e_type = {"condo": "condominium-apartment", "landed": "all-landed"}.get(c.property_type,
                                                                           "all-residential")
    e_q = f"?page={page}" if page > 1 else ""

    queries = [
        SiteQuery("PropertyGuru", f"https://www.propertyguru.com.my/{pg_type}-for-{listing}/in-"
                  f"{city.propertyguru}{pg_q}", paginated=True, server_filters="price, bedrooms"),
        SiteQuery("iProperty", f"https://www.iproperty.com.my/{pg_type}-for-{listing}/in-"
                  f"{city.propertyguru}{pg_q}", paginated=True, server_filters="price, bedrooms"),
        SiteQuery("Mudah", f"https://www.mudah.my/{city.mudah}/{m_type}-for-{listing}{m_q}",
                  paginated=True, server_filters="price"),
        SiteQuery("EdgeProp", f"https://www.edgeprop.my/{'rent' if rent else 'buy'}/{city.edgeprop}/"
                  f"{e_type}{e_q}", paginated=True),
    ]
    if page == 1 and rent and c.property_type != "room":
        queries.append(SiteQuery("Speedhome", f"https://speedhome.com/rent/{city.speedhome}"))
    if page == 1 and rent and (c.property_type == "room" or c.bedrooms == 1):
        queries.append(SiteQuery("iBilik", f"https://www.ibilik.com/locations/malaysia/{city.ibilik}"))
    if page == 1 and c.property_type != "room":
        slug = city.name.lower().replace(" ", "-")
        queries.append(SiteQuery("Carousell", f"https://www.carousell.com.my/property/"
                                 f"{'rentals' if rent else 'for-sale'}/{slug}/q-{'635' if rent else '636'}/"))
    if page == 1 and not rent and c.city in AUCTION_STATES and c.property_type != "room":
        queries.append(SiteQuery("Settlers", f"https://settlers.com.my/state/{AUCTION_STATES[c.city]}/"))
    if page == 1:
        term = f"{city.name} {'rent' if rent else 'buy'} property"
        queries.append(SiteQuery("Facebook", "https://www.facebook.com/search/groups/?q=" + quote(term),
                                 scraped=False))
    return queries
