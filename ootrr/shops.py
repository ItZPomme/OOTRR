"""Boutiques : listes d'articles des marchands (ShopParam) et marchand des Missiles.

Chaque marchand porte dans son archive (Pack/Actor/Npc_*_Shop*.pack.zs) un ou plusieurs fichiers
`Component/ShopParam/…` dont `GoodsList` liste ses 8 articles dans l'ordre de `ShopItemIndex` :
`Actor` (article affiché), `Release` (condition d'apparition : « Coming Soon » tant que la donnée
GameData est fausse, ou « épuisé » avec IsCheckSoldOutGameData), `StockNum` (-1 = illimité).
Un article absent de la liste n'est pas affiché : un jeton doit y prendre la place de l'article.
"""

from __future__ import annotations

from pathlib import Path

from .formats.byml import read_byml
from .formats.sarc import Sarc

# archive du marchand -> boutique (les deux variantes d'un même marchand partagent la liste)
SHOPKEEPERS = {
    "Npc_Kokiri_001_Shop_Child": "KF Shop",
    "Npc_Kokiri_001_Shop_Child_ShortStock": "KF Shop",  # avant l'Arbre Mojo
    "Npc_Kokiri_001_Shop_Adult": "KF Shop",
    "Npc_Hylia_018_Shop_Child": "Market Bazaar",
    "Npc_Hylia_018_Shop_Adult": "Kak Bazaar",
    "Npc_Hylia_020_Shop_Child": "Market Potion Shop",
    "Npc_Hylia_020_Shop_Adult": "Kak Potion Shop",
    "Npc_Hylia_021_Shop_Child": "Market Bombchu Shop",
    "Npc_Goron_011_Shop_Child": "GC Shop",
    "Npc_Goron_011_Shop_Adult": "GC Shop",
    "Npc_Zora_011_Shop_Child": "ZD Shop",
    "Npc_Zora_011_Shop_Adult": "ZD Shop",
}
SHOP_PARAM_DIR = "Component/ShopParam/"
NO_RELEASE = {"IsCheckReleaseGameData": False, "ReleaseGameData": ""}
# le marchand des Missiles n'apparaît qu'après la pierre du feu (Get_StoneOfFire_IsCompleted_Exp) :
# présence retirée (Market_Child_Static)
BOMBCHU_KEEPER = "Npc_Hylia_021_Shop_Child"


def actor_path(actor: str) -> str:
    return f"Work/Actor/{actor}.engine__actor__ActorParam.gyml"


SOLD_PRICE_OFFSET = 99999  # added to the price of an article once its place is sold: nobody can pay it


def set_article(good: dict, article: str, sold_flag: str | None = None) -> None:
    """Puts a shuffled article in a GoodsList entry. The vanilla entry may carry a price offset (Zora fish -20,
    Goron bombs -10, Hylian Shield -20 once the castle gate is open); added to a 10-rupee price it gave a negative
    price, so the shop paid Link. The offsets belong to the vanilla article: drop them.
    sold_flag: the saved flag the shop script sets after a purchase here (`shop_levels.SOLD_FLAG`). An item Link owns
    is "sold out" by the shop's own check, but a rupee, a heart or ammunition never is (StockNum 1 did not stop them
    [game]): once the flag is set, a conditional offset (as the Hylian Shield's) makes the price unpayable."""
    good["Actor"] = actor_path(article)
    if "PriceOffset" in good:
        good["PriceOffset"] = 0
    if "ConditionalPriceOffsetList" in good or sold_flag:
        good["ConditionalPriceOffsetList"] = (
            [{"GameDataFlag": sold_flag, "PriceOffset": SOLD_PRICE_OFFSET}] if sold_flag else [])


MAX_RANK = 4  # articles mélangeables par boutique (réglage shuffle_shops : off, 1 à 4)
SHOP_FLAG = "OoTRR.Shop{}"  # vrai si shuffle_shops >= N : le jeton de rang N remplace l'article
SHOP_COUNT_FLAG = "OoTRR.ShopCount{}"  # vrai si shuffle_shops == N (1 à 4) : marchand de cette variante


def shop_flags() -> list[str]:
    return [SHOP_FLAG.format(k) for k in range(1, MAX_RANK + 1)]


def variant_name(name: str, count: int) -> str:
    """Component/ShopParam/X.game__…bgyml -> X_C<count> (liste quand <count> articles sont mélangés)."""
    head, dot, tail = name.partition(".")
    return f"{head}_C{count}{dot}{tail}"


def shopkeeper_changes(romfs: Path, codec, slots: dict[str, dict[int, tuple[str, int]]]) -> dict[str, dict[str, dict]]:
    """pack_changes pour ModBuilder : listes des marchands, tous les articles débloqués (plus de
    « Coming Soon » ni d'article épuisé). La liste d'origine garde les articles d'origine ; une variante
    X_C<n> par nombre n d'articles mélangés (1 à 4) met les jetons de rang <= n (`slots` :
    {boutique: {index: (jeton, rang)}}). Le module natif choisit la variante selon les réglages."""
    changes: dict[str, dict[str, dict]] = {}
    for keeper, shop in SHOPKEEPERS.items():
        sarc = Sarc(codec.decompress(romfs / "Pack" / "Actor" / f"{keeper}.pack.zs"))
        for name, data in sarc.files.items():
            if not name.startswith(SHOP_PARAM_DIR):
                continue
            goods = read_byml(data).get("GoodsList")
            if not goods:
                continue  # hérite de la liste d'un autre fichier
            if len(goods) != 8:
                raise ValueError(f"{keeper} {name} : {len(goods)} articles")
            for count in range(0, MAX_RANK + 1):
                new = []
                for i, g in enumerate(goods):
                    g = dict(g)
                    # condition levée seulement là où elle existe : un « Release » ajouté à un article
                    # qui n'en avait pas fait planter la lecture de la liste (boutique Goron, constaté :
                    # appel nul dans la lecture de GoodsList, champ Release, chargement sans fin)
                    if "Release" in g:
                        g["Release"] = dict(NO_RELEASE)
                    token, rank = slots.get(shop, {}).get(i, (None, 0))
                    if token and rank <= count:
                        g["Actor"] = actor_path(token)
                    new.append(g)
                fields = {"GoodsList": new}
                if count:
                    fields["__copy_from"] = name
                changes.setdefault(keeper, {})[variant_name(name, count) if count else name] = fields
    return changes


def presence(flag: str, negation: bool) -> dict:
    return {"FlagName": flag, "IsCheckLazy": False, "IsNegation": negation}


KF_GATE = "Meet_DekuTree_IsAfter_Step02_Exp"


def kokiri_gate_changes(romfs: Path, codec) -> tuple[dict[int, dict], set[int]]:
    """Boutique Kokiri : deux jeux d'articles (et de marchands) selon l'Arbre Mojo. Tout étant débloqué,
    le jeu « avant » est retiré et le jeu « après » toujours présent. Renvoie (changements, retirés)."""
    changes: dict[int, dict] = {}
    removed: set[int] = set()
    for path in sorted((romfs / "Banc" / "KokiriForest").glob("*.bcett.byml.zs")):
        for a in read_byml(codec.decompress(path)).get("Actors", []):
            p = a.get("Presence") or {}
            g = a["Gyaml"]
            if p.get("FlagName") != KF_GATE or not (g.startswith("Shop_") or g.startswith("Npc_Kokiri_001_Shop")):
                continue
            if p.get("IsNegation"):
                changes[a["Hash"]] = {"__delete": True}
                removed.add(a["Hash"])
            else:
                changes[a["Hash"]] = {"Presence": None}
    return changes, removed


def dual_actor_changes(romfs: Path, codec, tokens: dict[int, tuple[str, int]]) -> dict[int, dict]:
    """Articles mélangeables : l'article d'origine reste, présent tant que OoTRR.Shop<rang> est faux ;
    une copie (jeton) à la même place, présente quand il est vrai. Les étiquettes de quantité liées à
    l'article (lien Reference -> Shop_Board_*) suivent l'article d'origine.
    Le marchand désigne ses articles par des liens (ForSale, Reference) et ne supporte pas un lien vers
    un acteur absent (curseur bloqué, constaté) : une copie du marchand par nombre n d'articles
    mélangés (1 à 4), présente si OoTRR.ShopCount<n>, reliée aux jetons de rang <= n et aux articles
    d'origine sinon ; le marchand d'origine n'est présent qu'avec 0 (OoTRR.Shop1 faux).
    tokens : {hash d'article: (jeton, rang)}. Renvoie les changements d'acteurs (à fusionner)."""
    changes: dict[int, dict] = {}
    for path in sorted((romfs / "Banc").rglob("*Static.bcett.byml.zs")):
        actors = read_byml(codec.decompress(path)).get("Actors", [])
        item_clones: dict[int, tuple[int, int]] = {}  # article -> (copie jeton, rang)
        for a in actors:
            if a["Hash"] not in tokens:
                continue
            token, rank = tokens[a["Hash"]]
            flag = SHOP_FLAG.format(rank)
            clone_hash = (a["Hash"] * 0x9E3779B1 + rank) & 0xFFFFFFFFFFFFFFFF
            changes[a["Hash"]] = {"Presence": presence(flag, True),
                                  "__clone": [{"Hash": clone_hash, "Gyaml": token, "Presence": presence(flag, False)}]}
            item_clones[a["Hash"]] = (clone_hash, rank)
            for link in a.get("Links", []):
                if link.get("Name") == "Reference":
                    changes[link["Dst"]] = {"Presence": presence(flag, True)}
        # marchands : une copie par nombre d'articles mélangés
        for npc in actors:
            links = npc.get("Links", [])
            if not any(l["Dst"] in item_clones for l in links):
                continue
            clones = []
            for count in range(1, MAX_RANK + 1):
                clone_hash = (npc["Hash"] * 0x9E3779B1 + 100 + count) & 0xFFFFFFFFFFFFFFFF
                new_links = []
                for l in links:
                    l = dict(l)
                    target = item_clones.get(l["Dst"])
                    if target and target[1] <= count:
                        l["Dst"] = type(l["Dst"])(target[0])
                    l["Src"] = type(l["Src"])(clone_hash)
                    new_links.append(l)
                clones.append({"Hash": clone_hash, "Links": new_links,
                               "Presence": presence(SHOP_COUNT_FLAG.format(count), False)})
            changes[npc["Hash"]] = {"Presence": presence(SHOP_FLAG.format(1), True), "__clone": clones}
    return changes


def gated_board_hashes(romfs: Path, codec) -> list[int]:
    """Panneaux « épuisé » posés devant les articles tant qu'une condition n'est pas remplie (boutique
    Kokiri avant l'Arbre Mojo) : retirés, les articles étant débloqués. Les panneaux sans condition
    (marché) servent à marquer un article épuisé et restent."""
    out = []
    for path in sorted((romfs / "Banc").rglob("*.bcett.byml.zs")):
        if "Kokiri" not in path.name:
            continue
        for a in read_byml(codec.decompress(path)).get("Actors", []):
            if a["Gyaml"] == "Shop_Board_SoldOut" and a.get("Presence"):
                out.append(a["Hash"])
    return out


def bombchu_keeper_hashes(romfs: Path, codec) -> list[int]:
    data = read_byml(codec.decompress(romfs / "Banc" / "Market" / "Market_Child_Static.bcett.byml.zs"))
    return [a["Hash"] for a in data["Actors"] if a["Gyaml"] == BOMBCHU_KEEPER]


# ---------------------------------------------------------------- PC-built mod (no in-game menu)
# The seed is known when the mod is built: each shuffled shop item becomes its own article (a copy of
# PC_TOKEN_BASE selling the placed item, ModBuilder._write_pickups "ITEM@Shop_..."), the map actor takes that
# type (the merchant's ForSale / Reference links keep pointing at it) and the merchant's list names it.
PC_TOKEN_BASE = "Shop_Weapon_Shield_Deku"  # always shown, sold one at a time (as the native menu's tokens)
PC_TOKEN_PREFIX = "ZZ_OoTRR_Shop_"


def same_item_prices(places: list[tuple]) -> list[int]:
    """[(shop, what is sold, price)] -> the price of each place: the places of one shop that sell the same thing share
    the lowest of their prices. After a purchase the script is only told the item's name, not its place, so it marks
    the first unsold place of that item: with different prices, a cheap one could be bought again and again in place of
    the dear ones (seen in game with red rupees). The lowest, so that no place asks for a bigger wallet than the logic
    counted on."""
    lowest: dict[tuple, int] = {}
    for shop, sold, price in places:
        lowest[shop, sold] = min(price, lowest.get((shop, sold), price))
    return [lowest[shop, sold] for shop, sold, _ in places]


def pc_shopkeeper_changes(romfs: Path, codec, slots: dict[str, dict[int, str]],
                          sold_flags: dict[str, str] | None = None) -> dict[str, dict[str, dict]]:
    """pack_changes for the merchants of a PC-built mod: every item unlocked (no "Coming Soon" nor sold-out
    condition, as shopkeeper_changes), and the shuffled slots name their article. slots: {shop: {index: article}};
    sold_flags: {article: the saved flag set once it is bought}."""
    changes: dict[str, dict[str, dict]] = {}
    for keeper, shop in SHOPKEEPERS.items():
        sarc = Sarc(codec.decompress(romfs / "Pack" / "Actor" / f"{keeper}.pack.zs"))
        for name, data in sarc.files.items():
            if not name.startswith(SHOP_PARAM_DIR):
                continue
            goods = read_byml(data).get("GoodsList")
            if not goods:
                continue  # inherits another file's list
            if len(goods) != 8:
                raise ValueError(f"{keeper} {name}: {len(goods)} items")
            new = []
            for i, g in enumerate(goods):
                g = dict(g)
                if "Release" in g:  # only where it exists (see shopkeeper_changes)
                    g["Release"] = dict(NO_RELEASE)
                if i in slots.get(shop, {}):
                    set_article(g, slots[shop][i], (sold_flags or {}).get(slots[shop][i]))
                new.append(g)
            changes.setdefault(keeper, {})[name] = {"GoodsList": new}
    return changes


def pc_item_changes(romfs: Path, codec, articles: dict[int, str]) -> dict[int, dict]:
    """Map changes for the shuffled shop items of a PC-built mod: {item hash: article}. The item actor becomes
    the article; the quantity boards it points at (Reference links, e.g. "x10") are removed with the links."""
    changes: dict[int, dict] = {}
    for path in sorted((romfs / "Banc").rglob("*Static.bcett.byml.zs")):
        for a in read_byml(codec.decompress(path)).get("Actors", []):
            if a["Hash"] not in articles:
                continue
            links = a.get("Links", [])
            boards = [l["Dst"] for l in links if l.get("Name") == "Reference"]
            change: dict = {"Gyaml": articles[a["Hash"]]}
            if boards:
                change["__links"] = [dict(l) for l in links if l.get("Name") != "Reference"]
                for b in boards:
                    changes[b] = {"__delete": True}
            changes[a["Hash"]] = change
    return changes
