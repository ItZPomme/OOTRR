"""Per-level shop articles of a PC-built mod: a shop place selling an item of a progressive chain shows the step
Link would get. To validate in game.

The game already swaps a merchant's list without code: the Kokiri shop has two merchant types,
`Npc_Kokiri_001_Shop_Child` and `Npc_Kokiri_001_Shop_Child_ShortStock`, the second being an ActorParam whose
`$parent` is the first and which only overrides `ShopRef` (its own `ShopParam` list); its RSDB `ActorInfo.ActorName`
stays the first one's, so it talks with the same scripts; the map shows one or the other by `Presence`. It also has
its own RSDB `Tag` row, which our copies need too (`ModBuilder._write_actor_tags`).
For a place p of a chain with n steps:
- one article per step k (`ZZ_OoTRR_Shop_<p>_<k>`, selling step k), all at the place's position, each present while
  "Link's next step is k" (a BoolExp over the `IsGet` flags, `IsGet.Weapon_*` for the weapon) and the place is
  not sold; the vanilla article stays, present once the place is sold;
- one copy of the merchant per combination of the states of its chain places (a step, or sold), present for that
  combination, whose list and links name the articles present (a merchant linked to an absent article blocks its
  cursor, seen with the native menu); the vanilla merchant stays for "every place sold";
- the shop adds the step itself (the article is the right one), so it is sold once (`NoRespawn`); right after the
  add, `DisplayShop` sets the place's saved flag "sold" (`ModBuilder._shop_sold_flags`), the shop being told by the
  merchant's own `<area>_Shop_Talking` flag (true during the whole purchase) and the place by the item bought
  (`Shop_SelectItemName`, a step of its chain; two places of the same chain in one shop: the first one not sold
  yet). `EventQueryCheckShopSelectItemName` answers the item's kind (2 seeds, 3 arrows, 4 bombs, 5 bottle), not
  its index in the list [game]. A weapon bought gets its small bag there.
Presence is read when the area loads: a step obtained elsewhere shows in the shop the next time Link enters it.
"""

from __future__ import annotations

import itertools
from pathlib import Path

from .formats.byml import read_byml
from .formats.sarc import Sarc
from .shops import NO_RELEASE, SHOP_PARAM_DIR, SHOPKEEPERS, set_article

# the flag each merchant's script passes to DisplayShop, true during a purchase (Npc_*_Shop_*.bfevfl)
TALKING = {
    "KF Shop": "KokiriForest_Shop_Talking", "Market Bazaar": "Market_Hylia_018_Shop_Talking",
    "Market Potion Shop": "Market_Hylia_020_Shop_Talking", "Market Bombchu Shop": "Market_Hylia_021_Shop_Talking",
    "Kak Bazaar": "KakarikoVillage_Hylia_018_Shop_Talking",
    "Kak Potion Shop": "KakarikoVillage_Hylia_020_Shop_Talking",
    "GC Shop": "GoronCity_Shop_Talking", "ZD Shop": "ZoraDomain_Shop_Talking",
}
SOLD_FLAG = "OoTRR.ShopSold.{}"
EXP_PREFIX = "OoTRR_ShopLevel"
ARTICLE = "ZZ_OoTRR_Shop_{:02d}_{}"
MAX_COMBOS = 16  # merchant copies per shop: beyond, the places keep one article (patch fallback)


def _presence(flag: str, negation: bool = False) -> dict:
    return {"FlagName": flag, "IsCheckLazy": False, "IsNegation": negation}


def _all(terms: list[list[tuple]], op: str = "AND") -> list[tuple]:
    out = list(terms[0])
    for t in terms[1:]:
        out += list(t) + [(op,)]
    return out


def owned_flag(step: str, pouch: str) -> str:
    """IsGet flag of a step: a weapon's under its pouch name (the bow item has no IsGet.Item_Range_Bow)."""
    return f"IsGet.{pouch}" if pouch.startswith("Weapon_") else f"IsGet.{step}"


def next_step_programs(chain: list[list[str]]) -> dict[int, list[tuple]]:
    """{k: BoolExp program "the step Link gets next is k"}. Bags replace each other in the pouch but keep their IsGet
    flag; a weapon (first step) stays: no weapon -> the weapon, whatever bag Link has."""
    own = [owned_flag(s, p) for s, p in chain]
    n = len(chain)
    weapon = chain[0][1].startswith("Weapon_")
    low = 1 if weapon else 0
    has = lambda i: [("Bool", own[i])]
    hasnt = lambda i: [("Bool", own[i]), ("NOT",)]
    out: dict[int, list[tuple]] = {}
    if weapon:
        out[0] = hasnt(0)
    for k in range(low, n):
        if k < n - 1:
            terms = [hasnt(i) for i in range(k, n)] + ([has(k - 1)] if k - 1 >= low else [])
        elif n - 1 == low:
            terms = []
        else:
            terms = [_all([has(n - 2), has(n - 1)], "OR")]
        if weapon:
            terms = [has(0)] + terms
        if not terms:
            raise ValueError(f"chain {chain}: no condition for step {k}")
        out[k] = _all(terms)
    return out


def _shop_param(sarc: Sarc, keeper: str) -> tuple[str, dict]:
    """The keeper's ShopParam file (its ActorParam's ShopRef, following $parent inside the pack) and its list."""
    path = f"Actor/{keeper}.engine__actor__ActorParam.bgyml"
    ref = None
    while ref is None and path in sarc.files:
        param = read_byml(sarc.files[path])
        ref = (param.get("Components") or {}).get("ShopRef")
        parent = param.get("$parent", "")
        path = "Actor/" + parent.split("/")[-1].replace(".gyml", ".bgyml") if parent else ""
    if not ref:
        raise KeyError(f"{keeper}: no ShopRef")
    name = ref.lstrip("?")
    data = read_byml(sarc.files[name])
    while not data.get("GoodsList") and data.get("$parent"):
        parent = data["$parent"].split("/", 1)[-1].replace(".gyml", ".bgyml")
        data = {**read_byml(sarc.files[parent]), **{k: v for k, v in data.items() if k != "$parent"}}
    return name, data


def plan(romfs: Path, codec, places: list[dict], slots: dict[str, dict[int, str]],
         sold_flags: dict[str, str] | None = None) -> dict:
    """places: [{"place": n, "location", "shop", "slot", "hashes", "chain": [[step, pouch]], "price"}];
    slots: the PC shop articles of the other shuffled places ({shop: {index: article}}).
    Returns {"pickups": {article: spec}, "prices", "bool_exps", "saved_bools", "changes": {hash: map change},
    "variants": [{"name", "keeper", "file", "list"}], "sold": [{"talking", "slot", "flag"}]}."""
    from .shops import PC_TOKEN_BASE

    out: dict = {"pickups": {}, "prices": {}, "bool_exps": {}, "saved_bools": [], "changes": {}, "variants": [],
                 "sold": []}
    state_exps: dict[int, dict[object, str]] = {}  # place -> {step k or "sold": BoolExp or flag name}
    by_hash: dict[int, dict] = {}
    for p in places:
        n, sold = p["place"], SOLD_FLAG.format(p["place"])
        out["saved_bools"].append(sold)
        out["sold"].append({"talking": TALKING[p["shop"]], "steps": [st for st, _ in p["chain"]], "flag": sold})
        states: dict[object, str] = {"sold": sold}
        for k, program in next_step_programs(p["chain"]).items():
            article = ARTICLE.format(n, k)
            out["pickups"][article] = f"{p['chain'][k][0]}@{PC_TOKEN_BASE}"
            out["prices"][article] = p["price"]
            next_name = f"{EXP_PREFIX}{n}_Next{k}"
            show = f"{EXP_PREFIX}{n}_Show{k}"
            out["bool_exps"][next_name] = program
            out["bool_exps"][show] = [("Exp", next_name), ("Bool", sold), ("NOT",), ("AND",)]
            states[k] = show
        state_exps[n] = states
        for h in p["hashes"]:
            by_hash[int(h)] = p
    # map changes: articles next to the vanilla one, merchant copies
    for path in sorted((romfs / "Banc").rglob("*Static.bcett.byml.zs")):
        actors = read_byml(codec.decompress(path)).get("Actors", [])
        here = {a["Hash"]: a for a in actors if a["Hash"] in by_hash}
        if not here:
            continue
        clone_of: dict[tuple[int, int], int] = {}
        for h, a in here.items():
            p = by_hash[h]
            links = [dict(l) for l in a.get("Links", []) if l.get("Name") != "Reference"]
            clones = []
            for k, show in state_exps[p["place"]].items():
                if k == "sold":
                    continue
                ch = (h * 0x9E3779B1 + 200 + k) & 0xFFFFFFFFFFFFFFFF
                clone_of[(h, k)] = ch
                clones.append({"Hash": ch, "Gyaml": ARTICLE.format(p["place"], k), "Presence": _presence(show),
                               "Links": [dict(l, Src=type(l["Src"])(ch)) for l in links]})
            out["changes"][h] = {"Presence": _presence(state_exps[p["place"]]["sold"]), "__clone": clones}
        for npc in actors:
            keeper = npc["Gyaml"]
            if keeper not in SHOPKEEPERS:
                continue
            mine = sorted({l["Dst"] for l in npc.get("Links", []) if l["Dst"] in here})
            if not mine:
                continue
            options = [[k for k in state_exps[by_hash[h]["place"]]] for h in mine]
            combos = [c for c in itertools.product(*options) if any(v != "sold" for v in c)]
            if len(combos) + 1 > MAX_COMBOS:
                raise ValueError(f"{keeper}: {len(combos) + 1} merchant combinations")
            all_sold = _all([[("Bool", state_exps[by_hash[h]["place"]]["sold"])] for h in mine])
            vanilla_exp = f"{EXP_PREFIX}M{npc['Hash']}_Sold"
            out["bool_exps"][vanilla_exp] = all_sold
            clones = []
            for c_index, combo in enumerate(combos):
                exp = f"{EXP_PREFIX}M{npc['Hash']}_{c_index}"
                terms = []
                for h, v in zip(mine, combo):
                    s = state_exps[by_hash[h]["place"]][v]
                    terms.append([("Bool", s)] if v == "sold" else [("Exp", s)])
                out["bool_exps"][exp] = _all(terms)
                variant = f"{keeper}_OoTRR{len(out['variants'])}"
                goods = {by_hash[h]["slot"]: ARTICLE.format(by_hash[h]["place"], v)
                         for h, v in zip(mine, combo) if v != "sold"}
                out["variants"].append({"name": variant, "keeper": keeper, "goods": goods,
                                        "shop": SHOPKEEPERS[keeper]})
                ch = (npc["Hash"] * 0x9E3779B1 + 300 + c_index) & 0xFFFFFFFFFFFFFFFF
                new_links = []
                for l in npc.get("Links", []):
                    l = dict(l, Src=type(l["Src"])(ch))  # the map's integer types (U64)
                    if l["Dst"] in here:
                        v = combo[mine.index(l["Dst"])]
                        if v != "sold":
                            l["Dst"] = type(l["Dst"])(clone_of[(l["Dst"], v)])
                    new_links.append(l)
                clones.append({"Hash": ch, "Gyaml": variant, "Presence": _presence(exp), "Links": new_links})
            out["changes"][npc["Hash"]] = {"Presence": _presence(vanilla_exp), "__clone": clones}
    # the lists of the merchant copies: the keeper's list (Release lifted, the other shuffled places' articles) with
    # the articles of the combination
    packs: dict[str, Sarc] = {}
    for v in out["variants"]:
        keeper = v["keeper"]
        if keeper not in packs:
            packs[keeper] = Sarc(codec.decompress(romfs / "Pack" / "Actor" / f"{keeper}.pack.zs"))
        name, data = _shop_param(packs[keeper], keeper)
        goods = []
        for i, g in enumerate(data["GoodsList"]):
            g = dict(g)
            if "Release" in g:
                g["Release"] = dict(NO_RELEASE)
            article = v["goods"].get(i)
            if article:  # a step of a chain: its place is sold by flag (OoTRR.ShopSold), not by stock
                set_article(g, article)
            elif slots.get(v["shop"], {}).get(i):
                set_article(g, slots[v["shop"]][i], (sold_flags or {}).get(slots[v["shop"]][i]))
            goods.append(g)
        v["file"] = name
        v["list"] = {**{k: val for k, val in data.items() if k != "$parent"}, "GoodsList": goods}
    return out
