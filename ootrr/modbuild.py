"""Construction d'un mod LayeredFS : change le contenu de coffres identifiés par leur Hash.

Le mod contient uniquement les fichiers modifiés (cartes + table des tailles).
Les fichiers du jeu d'origine ne sont jamais modifiés.
"""

from __future__ import annotations

import copy
import os
import re
import shutil
import struct
from pathlib import Path
from . import chests as chest_looks, child_ice, cosmetics, music, pot_tint, sounds, title_logo

from .formats.zs import ZsCodec, zstandard  # vérifie la présence de zstandard avec un message clair
from .formats.byml import byml_version, read_byml, write_byml
from .formats.gamedata import flag_hash
from .formats.restbl import Restbl
from .formats.sarc import Sarc
from . import boss_rooms
from . import grottos
from .world import DATA_DIR, FAIRY_GIVEN, KING_ZORA_MOVED_EXP, LETTER_SHOWN_FLAG, SONG_SCENES

TITLE_ID = "0400486024DEC000"
# A bow or slingshot added by a script (EventTriggerAddOrRemovePouchContent: gifts, progressive gifts, ground item
# fixes, starting items) comes alone: Weapon_Range_Bow at 0/0, unusable (seen in Longshot 2026-11-28: a progressive
# Medium Quiver from the Kakariko roof man gave the bow without a quiver). A chest gives the quiver too. Scripts that
# add the weapon add its small container right after (its row fills the ammunition: IsItemStockMaxIfGet).
SMALL_CONTAINERS = {"Item_Range_Bow": "Item_Quiver_Small", "Item_Range_SlingShot": "Item_BulletBag_Small"}
# Key Items tab: the game opens it only if an item of the pouch table's StoneArray is obtained, so medallions alone
# left it on "Unavailable right now" (shuffled rewards, starting medallion). Listing the medallions there too opens it
# without giving anything [game: Longshot v3.2.0, 2026-11-30]. The screen's nine slots do not come from this list.
POUCH_TABLE = "UI/Pouch/PouchTable/PouchTable.game__ui__PouchTable.bgyml"
POUCH_TABLE_MARGIN = 0x1000  # added to the RESTBL entry, as in the build tested in game


def open_key_items_with_medals(table: dict) -> None:
    """Appends the MedalArray entries to StoneArray of the parsed pouch table."""
    table["StoneArray"] = list(table["StoneArray"]) + copy.deepcopy(list(table["MedalArray"]))


def silent_token_death_table(table: dict) -> dict:
    """Keep the token's respawn-field update while allowing silent pickup."""
    cell = table["CellList"]["PickedUp___Data"]
    if cell.get("IsSetRespawnFlagToFalse") is not True:
        raise ValueError("Gold Skulltula token death table no longer clears its respawn flag")
    cell.pop("IsWaitForSignal", None)
    cell["IsEmitDeathEffect"] = True
    return table


def persistent_skulltula_death_table(table: dict) -> dict:
    """Clear the Gold Skulltula's saved respawn flag when its life is depleted."""
    cell = table["CellList"]["LifeDepleted___Data"]
    if cell.get("IsSetGmdRespawnFlagToFalse") is not False:
        raise ValueError("Gold Skulltula death table no longer leaves its respawn flag set")
    cell["IsSetGmdRespawnFlagToFalse"] = True
    return table


# A trap chest works through a small logic group, copied from the trap chests of Ganon's Castle: the module
# Gimmick_TrapTreasureBox_Set and an EventRequestActor above the chest that requests TrapTreasureBoxOpen.
ICE_TRAP_ACTOR = "Obj_TBox_A_04"
ICE_TRAP_LOGIC = "Logic/Module/Gimmick_TrapTreasureBox_Set/Gimmick_TrapTreasureBox_Set_cbc2.logic.module.ain"
ICE_TRAP_CHEST_ID, ICE_TRAP_EVENT_ID = "Obj_TBox_A_04_1d8f", "EventRequestActor_eb07"


# A plain chest keeps its open state in a saved Bool found through the GameData struct IsTreasureBoxOpen: one member per
# chest, keyed by murmur3(decimal actor hash). The six game's trap chests have none (the trap logic keeps its own
# state), so a trap chest turned plain closed again when the area was reloaded [game, 2026-12-21: GPG, Ganon's Castle
# Water Trial; memory diff: the plain chests set a saved Bool, these set none]: each gets a member and a saved Bool.
TREASURE_OPEN_STRUCT = "IsTreasureBoxOpen"
TRAP_OPEN_RESET = 24  # ResetTypeValue of the plain chests' own Bools


def trap_open_flag(chest_hash: int) -> str:
    return f"OoTRR_TrapChestOpen_{int(chest_hash)}"


def _remove_ice_trap(root: dict, chest: dict) -> None:
    """A game's trap chest turned into a plain one: taken out of the trap logic (left in it, the chest of the GPG
    Like Like room could not be opened, Longshot 2026-12-12)."""
    chest_hash = chest["Hash"]
    events = [a for a in root["Actors"]
              if a.get("Dynamic", {}).get("RequestEventName") == "TrapTreasureBoxOpen"
              and any(l["Dst"] == chest_hash for l in a.get("Links", []))]
    gone = {a["Hash"] for a in events}
    root["Actors"][:] = [a for a in root["Actors"] if a.get("Hash") not in gone]
    groups = []
    for group in root.get("AiGroups", []):
        refs = [r for r in group["References"] if r.get("Reference") not in gone | {chest_hash}]
        if len(refs) != len(group["References"]):
            if group.get("Logic") == ICE_TRAP_LOGIC:  # a group of its own (Ganon's Castle): the whole group goes
                continue
            group["References"] = refs
        groups.append(group)
    if "AiGroups" in root:
        root["AiGroups"] = groups
    for key in ("FarDeleteGroups", "SimultaneousGroups"):
        if key in root:
            kept = [[h for h in hashes if h not in gone] for hashes in root[key]]
            root[key] = [hashes for hashes, old in zip(kept, root[key]) if len(hashes) > 1 or len(old) == len(hashes)]


def _add_ice_trap(root: dict, chest: dict) -> None:
    """The logic group of a chest turned into a trap chest, added to its map."""
    from .formats.byml import U32, U64
    mask = 0xFFFFFFFFFFFFFFFF
    event, group = (U64((int(chest["Hash"]) * 0x9E3779B1 + n) & mask) for n in (991, 992))
    if any(a.get("Hash") == event for a in root["Actors"]):
        raise KeyError(f"hash of the ice trap actor already used: {event}")
    position = list(chest["Translate"])
    position[1] = type(position[1])(position[1] + 4.0)
    actor = {"Dynamic": {"RequestEventName": "TrapTreasureBoxOpen"}, "Gyaml": "EventRequestActor", "Hash": event,
             "Links": [{"Dst": U64(chest["Hash"]), "Gyaml": "Reference", "Name": "Reference", "Src": event}],
             "Phive": {"Placement": {"ID": event}}, "SRTHash": U32(int(event) & 0xFFFFFFFF), "Translate": position}
    if "Rotate" in chest:
        actor["Rotate"] = list(chest["Rotate"])
    root["Actors"].append(actor)
    root.setdefault("AiGroups", []).append({"Hash": group, "Logic": ICE_TRAP_LOGIC, "References": [
        {"Id": ICE_TRAP_CHEST_ID, "Path": ICE_TRAP_CHEST_ID, "Reference": U64(chest["Hash"])},
        {"Id": ICE_TRAP_EVENT_ID, "Path": ICE_TRAP_EVENT_ID, "Reference": event}]})
    # as the game's trap chests: the pair is deleted and created together
    for key in ("FarDeleteGroups", "SimultaneousGroups"):
        root.setdefault(key, []).append([U64(chest["Hash"]), event])


def taken_tree(tree: dict, actor: str, drop: str | None, presence: dict) -> dict:
    """The clone (map change) standing in for a shuffled tree once its item is taken: the vanilla actor, with its
    drop and its links (a palm tree holds its fruits)."""
    clone_hash = (tree["Hash"] * 0x9E3779B1 + 7) & 0xFFFFFFFFFFFFFFFF
    clone = {"Hash": clone_hash, "Gyaml": actor, "DropActor": drop, "Presence": presence}
    if tree.get("Links"):
        clone["Links"] = [{**link, "Src": clone_hash} for link in tree["Links"]]
    return clone


class ModBuilder:
    def __init__(self, romfs: Path | str) -> None:
        self.romfs = Path(romfs)
        self.codec = ZsCodec(self.romfs)
        self.grotto_swap: str | None = None  # --test-grotto between two maps, ootrr/grottos.py
        self.grottos: dict[str, str] = {}  # shuffle_grottos: {mouth: room behind it}
        self.boss_rooms: dict[str, str] = {}  # {door dungeon: boss's dungeon}, ootrr/boss_rooms.py
        self.entrance_scripts: dict[str, list] = {}  # entrances.script_changes
        self.restbl_path = next((self.romfs / "System" / "Resource").glob("ResourceSizeTable*.rsizetable.zs"))
        self.restbl = Restbl(zstandard.ZstdDecompressor().decompress(
            self.restbl_path.read_bytes(), max_output_size=1 << 28))

    def find_files_with(self, hashes: set[int]) -> list[Path]:
        """Toutes les cartes qui contiennent au moins un des acteurs demandés (enfant ET adulte)."""
        found = []
        for path in sorted((self.romfs / "Banc").rglob("*.bcett.byml.zs")):
            root = read_byml(self.codec.decompress(path))
            if any(a.get("Hash") in hashes for a in root.get("Actors", []) or []):
                found.append(path)
        return found

    def _silent_pickup_flags(self, root: dict) -> int:
        """The GameData entries of the pickups Link takes without stopping (patch.silent_item), per pickup actor:
        a member of SEEN_STRUCT already True (the game shows its get event only for an actor never picked up) and
        IsGet.<actor>, which the game sets itself on pickup (the pot's flag). Returns the entries added."""
        import copy
        from .formats.byml import U32
        from .formats.gamedata import flag_hash, murmur3_32
        from .ingame_menu import PROGRESS_SAVE

        bools = root["Data"]["Bool"]
        structs = {e["Hash"]: e for e in root["Data"]["Struct"]}
        template = next(e for e in bools if e.get("SaveFileIndex") == PROGRESS_SAVE)
        for actor, flag in sorted(self.silent_pickups.items()):
            member = U32(murmur3_32(actor.encode()))
            for struct, name, value in ((flag_hash("IsGet"), flag, False),
                                        (self.SEEN_STRUCT, f"OoTRR_Seen_{actor}", True)):
                entry = copy.deepcopy(template)
                entry.update({"Hash": U32(flag_hash(name)), "ResetTypeValue": 0, "DefaultValue": value})
                bools.append(entry)
                structs[struct]["DefaultValue"].append({"Hash": member, "Value": U32(flag_hash(name))})
        return 2 * len(self.silent_pickups)

    def _write_gamedata(self, flags: dict[str, object], out_romfs: Path,
                        bool_exps: dict[str, list] | None = None,
                        saved_ints: list[str] | None = None, saved_bools: list[str] | None = None) -> list[str]:
        """Change la valeur de départ (DefaultValue) de drapeaux de sauvegarde, et ajoute
        des expressions booléennes (bool_exps : {nom: programme postfixe}).

        saved_ints: new Int entries saved in progress.sav (default 0). An AI only sees another AI's writes through a
        saved entry (blue_fire_arrows, 2026-11-15: runtime Ints / Bools written by the arrow were never seen)."""
        from .formats.byml import U32, U64
        from .formats.gamedata import encode_bool_exp, enum_value, flag_hash, index

        path = next((self.romfs / "GameData").glob("GameDataList*.byml.zs"))
        raw = self.codec.decompress(path)
        root = read_byml(raw)
        idx = index(root)
        report = []
        for name, value in flags.items():
            if name in (saved_bools or []):  # a new entry: its default is set where it is added, below
                continue
            entry = idx.get(flag_hash(name))
            if entry is None:
                raise KeyError(f"drapeau inconnu dans GameData : {name}")
            section, e = entry
            old = e["DefaultValue"]
            if section == "Bool":
                e["DefaultValue"] = bool(value)
            elif section == "Int":
                e["DefaultValue"] = int(value)
            elif section == "Enum":  # valeur donnée par son nom (ex. « Step06 »)
                e["DefaultValue"] = type(old)(enum_value(e, value))
            elif section in ("String64", "String64Array", "WString16", "WString16Array"):
                limit = 64 if section.startswith("String64") else 16
                if len(value) >= limit:
                    raise ValueError(f"{name}: {value!r} too long for {section}")
                e["DefaultValue"] = str(value)  # arrays: the default of every element
            elif section in ("Float", "FloatArray"):
                e["DefaultValue"] = float(value)
            else:
                raise TypeError(f"{name} : type {section} non géré")
            report.append(f"GameData {name}: {old} -> {e['DefaultValue']}")
        for name, program in (bool_exps or {}).items():
            h = flag_hash(name)
            values = [[U64(x) for x in step] for step in encode_bool_exp(program)]
            if h in idx and name in self.REPLACED_EXPS:  # a game expression rewritten
                next(e for e in root["Data"]["BoolExp"] if e["Hash"] == h)["Values"] = values
                report.append(f"GameData : expression {name} rewritten")
                continue
            if h in idx:
                raise KeyError(f"expression déjà présente dans GameData : {name}")
            root["Data"]["BoolExp"].append({"Hash": U32(h), "ResetTypeValue": 0, "SaveFileIndex": -1,
                                            "Values": values})
            report.append(f"GameData : nouvelle expression {name}")
        if saved_ints or saved_bools or self.silent_pickups:
            import copy
            from .ingame_menu import PROGRESS_SAVE, add_saved_entries
            for section, names in (("Int", saved_ints or []), ("Bool", saved_bools or [])):
                template = next(e for e in root["Data"][section] if e.get("SaveFileIndex") == PROGRESS_SAVE)
                for name in names:
                    if flag_hash(name) in idx:
                        raise KeyError(f"entrée déjà présente dans GameData : {name}")
                    entry = copy.deepcopy(template)
                    entry.update({"Hash": U32(flag_hash(name)), "ResetTypeValue": 0,
                                  "DefaultValue": type(template["DefaultValue"])(
                                      flags.get(name, 0) if section == "Bool" else 0)})
                    root["Data"][section].append(entry)
            if self.trap_open_flags:  # former trap chests: a member of IsTreasureBoxOpen, the Bool reset like theirs
                from .formats.gamedata import murmur3_32
                struct = next(e for e in root["Data"]["Struct"] if e["Hash"] == flag_hash(TREASURE_OPEN_STRUCT))
                bools = {e["Hash"]: e for e in root["Data"]["Bool"]}
                for chest_hash, name in sorted(self.trap_open_flags.items()):
                    bools[flag_hash(name)]["ResetTypeValue"] = TRAP_OPEN_RESET
                    struct["DefaultValue"].append({"Hash": U32(murmur3_32(str(chest_hash).encode())),
                                                   "Value": U32(flag_hash(name))})
                    report.append(f"GameData: {TREASURE_OPEN_STRUCT} member for the former trap chest {chest_hash}")
            added = self._silent_pickup_flags(root) if self.silent_pickups else 0
            report += add_saved_entries(root, PROGRESS_SAVE,
                                        len(saved_ints or []) + len(saved_bools or []) + added)
        new = write_byml(root, byml_version(raw))
        rel = path.relative_to(self.romfs).as_posix()
        self.restbl.resize_like(rel[:-3], len(raw), len(new))
        dest = out_romfs / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(self.codec.compress(path.name, new))
        return report

    def _write_events(self, event_changes: dict[str, dict[str, str]], out_romfs: Path,
                      event_skips: dict[str, list[str]] | None = None,
                      start_items: list[str] | None = None,
                      moat_gate: bool = False,
                      start_warp: tuple[str, str] | None = None,
                      scrub_sales: dict[str, int] | None = None,
                      scrub_progressive: dict[str, list[list[str]]] | None = None,
                      timeline_skips: dict[str, list[str]] | None = None,
                      timeline_fade_in: list[str] | None = None,
                      event_entry_gates: dict[str, dict[str, dict[str, str]]] | None = None) -> list[str]:
        """Modifie des flux d'événements (Event/EventFlow/<flux>.bfevfl.zs).

        event_changes : {flux: {ancien nom: nouveau nom}} (ex. l'objet donné)
        event_skips   : {flux: [scènes]} étapes qui jouent ces scènes, à sauter
        start_items   : objets ajoutés à l'inventaire au début de l'introduction
        timeline_skips: {script: [scenes]} skippable timelines replaced with their "already seen" flag"""
        from .formats.evfl import (add_actions, find_action, insert_flow, replace_event_strings, replace_strings,
                                   set_event_bools, set_event_ints, skip_event_steps)

        report = []
        event_skips = event_skips or {}
        timeline_skips = timeline_skips or {}
        song_scenes = self._song_scene_flows()
        fast_songs = self._fast_song_flows()
        guards = [g for g in self.EVENT_GUARDS]
        if self.ocarina_guard:
            guards.append(None)  # garde de l'Ocarina des fées (OCARINA_GUARD)
        event_entry_gates = event_entry_gates or {}
        event_bools = self.event_bools or {}
        flows = (
            {self.OCARINA_GUARD[0] if g is None else g[0] for g in guards}
            | {self.ERA_FLOW, self.DAMPE_FLOW}
            | set(event_changes)
            | set(self.gift_edits)
            | set(self.gift_progressive)
            | set(self.mw_own_gifts)
            | set(self.mw_keep_entries)
            | set(self.outside_keys)
            | {p for scene in self.gift_progressive for p in self.GIFT_PARENTS.get(scene, ())
               if self._gift_codes(self.gift_progressive[scene])}
            | set(self.event_ints)
            | set(event_bools)
            | set(self.event_strings)
            | ({self.START_FLOW} if self.spawn_branch else set())
            | ({self.SONG_FLOW} if self.song_gives else set())
            | set(song_scenes)
            | set(fast_songs)
            | set(event_skips)
            | set(timeline_skips)
            | set(event_entry_gates)
            | {self.FIELD_ARRIVE_FLOW}
            | set(self.scene_stubs)
            | ({self.ESCAPE_FLOW, self.SMALL_CHEST_FLOW, self.DIN_FAIRY_FLOW} if self.reward_skip else set())
            | ({self.SARIA_SCENE} if self.saria_balloon else set())
            | ({self.COLLAPSE_FLOW} if self.skip_collapse else set())
            | ({self.SCARECROW_FLOW} if self.free_scarecrow else set())
            | ({self.PEDESTAL_FLOW, self.ADULT_ARRIVAL_FLOW} if self.master_sword else set())
            | ({self.PEDESTAL_ADULT_FLOW} if self.master_sword == "required" else set())
            | ({self.SKULLKID_FLOW} if self.short_memory_game else set())
            | ({self.GOSSIP_FLOW} if (self.hints or {}).get("stones") else set())
            | ({self.GANON_FLOW} if (self.hints or {}).get("ganon") else set())
            | ({self.START_FLOW} if start_items or start_warp else set())
            | ({self.MOAT_FLOW} if moat_gate or self._fast_moat_on() else set())
            | ({self.MOAT_SCENE} if self.moat_progressive else set())
            | ({self.SCRUB_FLOW} if scrub_sales else set())
        )
        if self.entrance_scripts.get("returns"):
            flows.add(self.ESCAPE_FLOW)
        flows |= {s["flow"] for s in self.entrance_scripts.get("swallows", ())}
        flows.add(self.ROLLING_FLOW)
        flows.add(self.CHILD_GORON_FLOW)
        if self.given_flags:
            flows.add(self.WINDMILL_FLOW)
            flows |= set(FAIRY_GIVEN)
        if self.ground_chains or self.pot_own or self.pot_generic:
            flows |= set(self.GROUND_FLOWS)
        if self.shop_sold:
            flows.add(self.SHOP_FLOW)
        for flow in sorted(flows):
            mapping = event_changes.get(flow, {})
            path = self.romfs / "Event" / "EventFlow" / f"{flow}.bfevfl.zs"
            if not path.exists():
                raise KeyError(f"flux d'événements introuvable : {flow}")
            raw = self.codec.decompress(path)
            new = raw
            if flow in event_skips:
                new, skip_report = skip_event_steps(new, event_skips[flow])
                if len(skip_report) < len(event_skips[flow]):
                    raise KeyError(f"{flow} : scène à sauter introuvable parmi {event_skips[flow]}")
                report += [f"{flow}: {r}" for r in skip_report]
            if flow in timeline_skips:
                new, tl_report = self._skip_timelines(new, timeline_skips[flow], set(timeline_fade_in or ()))
                report += [f"{flow}: {r}" for r in tl_report]
            count = 0
            if mapping:
                new, count = replace_strings(new, mapping)
                if count == 0:
                    raise KeyError(f"{flow} : aucune des chaînes {list(mapping)} n'est utilisée")
            if flow in self.gift_edits:
                # cadeaux (data/gifts.json) : paramètres texte d'événements précis -> jeton du lieu ou objet placé
                new, gift_report = replace_event_strings(new, self.gift_edits[flow])
                if gift_report:
                    raise KeyError(f"{flow} : cadeau différent du relevé ({'; '.join(gift_report)})")
                report.append(f"{flow}: {len(self.gift_edits[flow])} cadeaux")
            if flow in self.mw_keep_entries:  # Archipelago: a chest's own event reports the chest first
                new, keep_report = self._keep_event_counters(new, self.mw_keep_entries[flow])
                report += [f"{flow}: {r}" for r in keep_report]
            if flow in self.outside_keys:
                new, key_report = self._outside_key_counters(new, self.outside_keys[flow])
                report += [f"{flow}: {r}" for r in key_report]
            if flow == self.SARIA_SCENE and self.saria_balloon:  # first: the later edits of the gift step follow it
                new, saria_report = self._quiet_saria(new)
                report += [f"{flow}: {r}" for r in saria_report]
            if flow in self.mw_own_gifts:  # before the progressive steps, which then follow this one
                new, own_report = self._own_gift_counters(new, self.mw_own_gifts[flow])
                report += [f"{flow}: {r}" for r in own_report]
            if flow in self.gift_progressive:
                new, gift_report = self._progressive_gift(new, self.gift_progressive[flow], name=flow)
                report += [f"{flow}: {r}" for r in gift_report]
            for scene, codes in self._gift_hooks(flow):  # scenes that this script plays: balloon after them
                from .formats.evfl import find_action_events, following_action

                steps = find_action_events(new, "EventSystemActor", "EventTransition", "EventName", scene)
                if not steps:
                    raise KeyError(f"{flow}: no EventTransition to {scene}")
                for step in steps:
                    # a balloon of the game asked for later replaces ours (Din's fountain: "to Hyrule Castle",
                    # the item was never said [game]): ours is asked for in its place
                    own = following_action(new, step, "Npc_Navi", "EventNaviRequestBallonMessage")
                    if own is None:
                        new, r = self._gift_balloon_end(new, step, codes, after=True)
                    else:
                        new, r = self._gift_balloon_end(new, own, codes, instead=True)
                    report += [f"{flow}: {x}" for x in r]
            if flow in self.event_ints:
                # minigame counts (cucco_count, big_poe_count): integer parameters of precise events
                new, int_report = set_event_ints(new, self.event_ints[flow])
                if int_report:
                    raise KeyError(f"{flow}: {'; '.join(int_report)}")
                report += [f"{flow}: event {e} {p} {a} -> {b}" for e, p, a, b in self.event_ints[flow]]
            if flow in event_bools:
                new, bool_report = set_event_bools(new, event_bools[flow])
                if bool_report:
                    raise KeyError(f"{flow}: {'; '.join(bool_report)}")
                report += [f"{flow}: event {e} {p} {a} -> {b}" for e, p, a, b in event_bools[flow]]
            if flow in self.event_strings:
                new, str_report = replace_event_strings(new, self.event_strings[flow])
                if str_report:
                    raise KeyError(f"{flow}: {'; '.join(str_report)}")
                report += [f"{flow}: event {e} {p} {a} -> {b}" for e, p, a, b in self.event_strings[flow]]
            if start_items and flow == self.START_FLOW:
                # action « ajouter à l'inventaire » copiée de la scène où Saria donne l'ocarina (sans animation)
                template = self.codec.decompress(self.romfs / "Event" / "EventFlow" / f"{self.POUCH_TEMPLATE}.bfevfl.zs")
                params = find_action(template, *self.POUCH_ACTION)
                if params is None:
                    raise KeyError(f"{self.POUCH_TEMPLATE} : action {self.POUCH_ACTION} introuvable")
                new, add_report = add_actions(new, self.START_ENTRY, *self.POUCH_ACTION, template, params,
                                              [{"Actor": a} for item in start_items
                                               for a in (item, SMALL_CONTAINERS.get(item)) if a
                                               and not (a != item and a in start_items)])
                report += add_report
            if scrub_sales and flow == self.SCRUB_FLOW:
                new, scrub_report = self._scrub_sales(new, scrub_sales, scrub_progressive)
                report += scrub_report
            if self.ocarina_guard and flow == self.OCARINA_GUARD[0]:
                new, guard_report = self._guard_fairy_ocarina(new)
                report += guard_report
            if flow == self.DIN_FAIRY_FLOW and self.reward_skip:
                new, fairy_report = self._skip_din_appearance(new)
                report += [f"{flow}: {r}" for r in fairy_report]
            if flow == self.SMALL_CHEST_FLOW and self.reward_skip:
                new, chest_report = self._quick_chest(new)
                report += chest_report
            if self.master_sword and flow in (self.PEDESTAL_FLOW, self.PEDESTAL_ADULT_FLOW):
                new, sword_report = self._shuffled_master_sword(new, flow)
                report += sword_report
            if self.master_sword and flow == self.ADULT_ARRIVAL_FLOW:
                new, sword_report = self._guard_arrival_master_sword(new)
                report += sword_report
            if flow == self.ERA_FLOW:
                new, era_report = self._guard_era_sword(new)
                report += era_report
                if self.master_sword:  # before _give_master_sword, which then adds no sword
                    new, era_report = self._guard_era_master_sword(new)
                    report += era_report
                new, era_report = self._give_master_sword(new)
                report += era_report
            if flow in self.scene_stubs:
                new, stub_report = self._stub_scene(new, flow, self.scene_stubs[flow])
                report += [f"{flow}: {r}" for r in stub_report]
            if flow == self.FIELD_ARRIVE_FLOW:
                new, bgm_report = self._field_arrival_bgm(new)
                report += [f"{flow}: {r}" for r in bgm_report]
                if self.saria_balloon:
                    new, saria_report = self._saria_arrival_balloon(new)
                    report += [f"{flow}: {r}" for r in saria_report]
            if flow == self.DEKU_MEETING_FLOW and "Dm_Kokiri_0070" in event_skips.get(flow, ()):
                new, deku_report = self._skip_deku_meeting(new)
                report += [f"{flow}: {r}" for r in deku_report]
            if flow == self.ROLLING_FLOW:
                new, rolling_report = self._rolling_goron_again(new)
                report += rolling_report
            if flow == self.CHILD_GORON_FLOW:
                new, goron_report = self._child_goron_any_bag(new)
                report += goron_report
            if flow == self.ESCAPE_FLOW and "Dm_Kakariko_0025" in timeline_skips.get(flow, ()):
                new, escape_report = self._fire_warp(new)
                report += escape_report
            if flow == self.ESCAPE_FLOW and self.reward_skip:  # before the returns: they go after Navi's words
                new, reward_report = self._skip_reward_scenes(
                    new, {w["arrival"] for w in self.entrance_scripts.get("returns", ())})
                report += reward_report
            if flow == self.ESCAPE_FLOW and self.entrance_scripts.get("returns"):
                new, return_report = self._dungeon_returns(new, self.entrance_scripts["returns"])
                report += return_report
            for swallow in self.entrance_scripts.get("swallows", ()):
                if flow == swallow["flow"]:
                    new, swallow_report = self._script_entrance(new, swallow)
                    report += swallow_report
            if flow == self.DAMPE_FLOW:
                new, dampe_report = self._dampe_edits(new)
                report += dampe_report
            if self.letter_flag and flow == "Get_StoneOfWater":
                new, given_report = self._given_flag(new, flow, *self.LETTER_GIVEN)
                report += given_report
            if self.given_flags and flow == self.WINDMILL_FLOW:
                new, given_report = self._given_flag(new, flow, *self.WINDMILL_GIVEN)
                report += given_report
            if self.given_flags and flow in FAIRY_GIVEN:
                new, given_report = self._given_flag(new, flow, *FAIRY_GIVEN[flow])
                report += given_report
            if self.shop_sold and flow == self.SHOP_FLOW:
                new, shop_report = self._shop_sold_flags(new)
                report += [f"{flow}: {r}" for r in shop_report]
            if (self.ground_chains or self.pot_own or self.pot_generic) and flow in self.GROUND_FLOWS:
                new, ground_report = self._progressive_ground(new, self.GROUND_FLOWS[flow])
                report += [f"{flow}: {r}" for r in ground_report]
            if self.skip_collapse and flow == self.COLLAPSE_FLOW:
                new, collapse_report = self._skip_tower_collapse(new)
                report += collapse_report
            if self.free_scarecrow and flow == self.SCARECROW_FLOW:
                new, scarecrow_report = self._free_scarecrow(new)
                report += scarecrow_report
            if self.short_memory_game and flow == self.SKULLKID_FLOW:
                new, memory_report = self._short_memory_game(new)
                report += memory_report
            if flow == self.GOSSIP_FLOW and (self.hints or {}).get("stones"):
                new, hint_report = self._gossip_hints(new)
                report += hint_report
            if flow == self.GANON_FLOW and (self.hints or {}).get("ganon"):
                new, hint_report = self._ganon_hint(new)
                report += hint_report
            # shuffled potion shop gift (a plain edit, or a progressive one: patch.progressive_gifts moves it)
            if flow == self.BOTTLE_TUTORIAL_FLOW and (flow in self.gift_edits or flow in self.gift_progressive):
                new, tutorial_report = self._skip_bottle_tutorial(new)
                report += tutorial_report
            for guard in self.EVENT_GUARDS:
                if guard[0] == flow:
                    new, guard_report = self._guard_event(new, guard)
                    report += guard_report
            if start_warp and flow == self.START_FLOW:
                # test : la nouvelle partie commence dans une autre zone (BANC, point de départ)
                template = self.codec.decompress(self.romfs / "Event" / "EventFlow" / f"{self.WARP_TEMPLATE}.bfevfl.zs")
                params = find_action(template, *self.WARP_ACTION)
                new, warp_report = add_actions(new, self.START_ENTRY, *self.WARP_ACTION, template, params,
                                               [{"NextBanc": start_warp[0], "NextStartPos": start_warp[1],
                                                 "BootEventName": ""}])
                report += warp_report
            if self.song_gives and flow == self.SONG_FLOW:
                new, song_report = self._song_gives(new)
                report += song_report
            if flow in song_scenes:
                new, scene_report = self._song_scene_get(new, *song_scenes[flow])
                report += [f"{flow}: {r}" for r in scene_report]
            if flow in fast_songs:  # after _given_flag: its flag step leads to the scene step replaced here
                new, fast_report = self._fast_songs(new, fast_songs[flow])
                report += [f"{flow}: {r}" for r in fast_report]
            if self.spawn_branch and flow == self.START_FLOW:
                new, spawn_nodes = self._spawn_nodes(new)
                new, spawn_report = insert_flow(new, self.START_ENTRY, spawn_nodes)
                report += spawn_report + [f"{flow}: {len(self.spawn_branch)} points d'apparition selon {self.spawn_branch_entry}"]
            if moat_gate and flow == self.MOAT_FLOW:
                from .formats.evfl import _flowchart_full

                nodes = self._moat_gate(new)
                gift_at = _flowchart_full(new)["n_events"]  # the ocarina location's add, appended first
                new, moat_report = insert_flow(new, self.MOAT_ENTRY, nodes)
                report += moat_report
                if self.moat_progressive:
                    new, moat_report = self._progressive_gift(
                        new, [[gift_at, "Actor", self.moat_items[0], self.moat_progressive]])
                    report += [f"{flow}: {r}" for r in moat_report]
            if flow == self.MOAT_SCENE and self.moat_progressive:
                new, moat_report = self._progressive_moat_scene(new, moat_gate)
                report += [f"{flow}: {r}" for r in moat_report]
            if flow == self.MOAT_FLOW and self._fast_moat_on():
                new, moat_report = self._fast_moat(new, moat_gate)
                report += [f"{flow}: {r}" for r in moat_report]
            for entry, gate in event_entry_gates.get(flow, {}).items():
                from .formats.evfl import ensure_actor_member, find_query

                query_flow = new
                query = find_query(query_flow, "GameDataActor", "EventQueryIsGameDataBoolExp")
                if query is None:
                    query_flow = self.codec.decompress(
                        self.romfs / "Event" / "EventFlow" / "DoorOfTime.bfevfl.zs")
                    query = find_query(query_flow, "GameDataActor", "EventQueryIsGameDataBoolExp")
                    if query is None:
                        raise KeyError("DoorOfTime: no GameDataActor.EventQueryIsGameDataBoolExp template")
                    new = ensure_actor_member(new, "GameDataActor", "query", "EventQueryIsGameDataBoolExp")
                if "skip_to" in gate:
                    nodes = self._skip_gate_nodes(gate, (query_flow, query))
                else:
                    nodes = [
                        {"actor": "GameDataActor", "query": "EventQueryIsGameDataBoolExp",
                         "template": (query_flow, query), "set": {"GameDataName": gate["condition"]},
                         "cases": {0: 1, 1: "old"}},
                        {"flow": gate.get("flow", ""), "entry": gate["entry"], "next": "old"},
                    ]
                before = int(gate["before"]) if "before" in gate else None
                new, gate_report = insert_flow(new, entry, nodes, before=before)
                report += gate_report
            if flow not in (self.SCRUB_FLOW, self.SHOP_FLOW):  # those two add the bag themselves
                new, bag_report = self._weapon_containers(raw, new)
                report += [f"{flow}: {r}" for r in bag_report]
            rel = path.relative_to(self.romfs).as_posix()
            self.restbl.resize_like(rel[:-3], len(raw), len(new))
            dest = out_romfs / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(self.codec.compress(path.name, new))
            if mapping:
                report.append(f"{flow}: {mapping} ({count} références)")
        return report

    @staticmethod
    def _skip_gate_nodes(gate: dict, template: tuple) -> list[dict]:
        """Queries of a gate with "skip_to": its condition, then "or" if it has one; either true jumps over the
        events up to skip_to (None: the entry ends)."""
        target = None if gate["skip_to"] is None else {"event": int(gate["skip_to"])}
        conditions = [gate["condition"], *([gate["or"]] if "or" in gate else [])]
        return [{"actor": "GameDataActor", "query": "EventQueryIsGameDataBoolExp", "template": template,
                 "set": {"GameDataName": name},
                 "cases": {0: target, 1: index + 1 if index + 1 < len(conditions) else "old"}}
                for index, name in enumerate(conditions)]

    def _write_no_choice_cancel(self, out_romfs: Path) -> list[str]:
        """B no longer answers a choice box, in every script of the game (the mod's copy when it has one). The files
        keep their size, so their RESTBL entries stay valid."""
        from .formats.evfl import disable_choice_cancel

        folder = Path("Event") / "EventFlow"
        names = {p.name for root in (self.romfs, out_romfs) for p in (root / folder).glob("*.bfevfl.zs")}
        values = files = 0
        for name in sorted(names):
            dest = out_romfs / folder / name
            src = dest if dest.exists() else self.romfs / folder / name
            new, count = disable_choice_cancel(self.codec.decompress(src))
            if not count:
                continue
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(self.codec.compress(name, new))
            values += count
            files += 1
        return [f"B ignored on choice boxes: {values} values in {files} scripts"]

    # Safety net for SMALL_CONTAINERS, run on every edited script: a step the mod wrote or changed (new event, or a
    # vanilla one whose parameters now differ) that gives a bow or slingshot (pouch add, or a subflow call such as
    # Dm_SY_GetInEvent:GetInEvent_NotTurn with ActorName = the weapon: plain gifts, songs given as placed, fast
    # songs, the moat) and is not already followed by its container gets "owns the container? no -> add it" right
    # after. The paths that already add the bag (start items, progressive gifts, ground fixes) are left as they are.
    WEAPON_PARAMS = ("Actor", "ActorName", "TakenRewardActor")

    def _weapon_containers(self, raw: bytes, flow: bytes) -> tuple[bytes, list[str]]:
        import re
        from .formats.evfl import _flowchart_full, ensure_actor_member, find_action, find_query, insert_flow
        from .tools.events import event_line

        add_name = ".".join(self.POUCH_ACTION)
        n_raw = _flowchart_full(raw)["n_events"]

        def body(d: bytes, i: int) -> str:  # the step without its successors
            return re.sub(r" (-> \d+|cas=.*)$", "", event_line(d, i)[0].split(": ", 1)[1])

        def gives(line: str, item: str) -> bool:
            if add_name not in line and "SOUS-SÉQUENCE" not in line:
                return False
            if "'Num': '-1'" in line:  # a removal
                return False
            return any(f"'{p}': \"'{item}'\"" in line for p in self.WEAPON_PARAMS)

        n = _flowchart_full(flow)["n_events"]
        todo = []
        for i in range(n):
            line = event_line(flow, i)[0]
            weapon = next((w for w in SMALL_CONTAINERS if gives(line, w)), None)
            if not weapon or (i < n_raw and body(raw, i) == body(flow, i)):
                continue
            container = SMALL_CONTAINERS[weapon]
            nxt = event_line(flow, i)[1]
            follow = event_line(flow, nxt[0])[0] if nxt and nxt[0] < n else ""
            if f"'{container}'" in follow:  # already followed by its container (add or "owns it?")
                continue
            todo.append((i, weapon, container))
        if not todo:
            return flow, []
        folder = self.romfs / "Event" / "EventFlow"
        dampe = self.codec.decompress(folder / f"{self.DAMPE_FLOW}.bfevfl.zs")
        pouch = self.codec.decompress(folder / f"{self.POUCH_TEMPLATE}.bfevfl.zs")
        has = (dampe, find_query(dampe, "PouchSystemActor", "EventQueryIsExistInPouch"))
        add = (pouch, find_action(pouch, *self.POUCH_ACTION))
        if has[1] is None or add[1] is None:
            raise KeyError("templates for the weapon containers not found")
        flow = ensure_actor_member(flow, "PouchSystemActor", "query", "EventQueryIsExistInPouch")
        flow = ensure_actor_member(flow, self.POUCH_ACTION[0], "action", self.POUCH_ACTION[1])
        report = []
        for i, weapon, container in todo:
            nodes = [{"copy_event": i, "next": 1},
                     {"actor": "PouchSystemActor", "query": "EventQueryIsExistInPouch", "template": has,
                      "set": {"Actor": container}, "cases": {0: "after", 1: 2}},
                     {"actor": self.POUCH_ACTION[0], "action": self.POUCH_ACTION[1], "template": add,
                      "set": {"Actor": container}, "next": "after"}]
            flow, _ = insert_flow(flow, None, nodes, before=i)
            report.append(f"step {i} gives {weapon}: {container} added after it")
        return flow, report

    def _write_ainb_edits(self, ainb_edits: dict[str, dict], out_romfs: Path,
                          pack_changes: dict[str, dict[str, dict]] | None = None) -> list[str]:
        """Adds nodes to AI modules inside actor packs (ootrr.ainb_graph).

        ainb_edits : {"fast_walk": {"actors": [...], "file": inner path, "bool_exp": ..., "head_flag": ...,
        "head_actor": ..., "factor": ...}}. The edited file is the same in every listed pack; its own RESTBL entry
        is raised too (see ainb_graph)."""
        from . import ainb_graph
        from .formats.sarc import Sarc

        report = []
        templates = ainb_graph.Templates(self.romfs, self.codec)
        for kind, edit in sorted(ainb_edits.items()):
            if kind == "blue_fire_arrows":
                report += self._write_blue_fire_arrows(edit, out_romfs, templates, pack_changes)
                continue
            if kind == "still_floors":
                report += self._write_still_floors(edit, out_romfs, pack_changes)
                continue
            if kind == "goron_cells":
                report += self._write_goron_cells(edit, out_romfs)
                continue
            if kind == "ganon_boss_key":
                report += self._write_flag_module(edit, out_romfs)
                continue
            if kind == "navi_return":
                report += self._write_navi_module(edit, out_romfs, templates)
                continue
            if kind != "fast_walk":
                raise KeyError(f"unknown AINB edit: {kind}")
            inner, new_inner = edit["file"], None
            for actor in edit["actors"]:
                path = self.romfs / "Pack" / "Actor" / f"{actor}.pack.zs"
                rel = path.relative_to(self.romfs).as_posix()
                dest = out_romfs / rel
                # the pack may already hold a parameter change of this mod (_write_packs, e.g. ice_traps)
                raw = self.codec.decompress(dest if dest.exists() else path)
                sarc = Sarc(raw)
                if new_inner is None:
                    new_inner = ainb_graph.fast_walk(sarc.files[inner], templates, edit["bool_exp"],
                                                     edit["head_flag"], edit["head_actor"], edit["factor"])
                    ainb_graph.inner_size_entry(self.restbl, inner, len(new_inner))
                    report.append(f"{inner}: x{edit['factor']} forward speed while {edit['head_actor']} is worn "
                                  f"({len(sarc.files[inner])} -> {len(new_inner)} bytes)")
                sarc.files[inner] = new_inner
                new = sarc.to_bytes()
                self.restbl.resize_like(rel[:-3], len(raw), len(new) + ainb_graph.INNER_MARGIN)
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(self.codec.compress(path.name, new))
                report.append(f"  pack {actor}")
        return report

    def _write_navi_module(self, edit: dict, out_romfs: Path, templates) -> list[str]:
        """Link's "call Navi" module (ainb_graph.navi_return), in every pack of Link; the packs may already hold
        another edit of this mod (fast_walk)."""
        from . import ainb_graph
        from .formats.sarc import Sarc

        inner, new_inner, report = edit["file"], None, []
        for actor in edit["actors"]:
            path = self.romfs / "Pack" / "Actor" / f"{actor}.pack.zs"
            rel = path.relative_to(self.romfs).as_posix()
            dest = out_romfs / rel
            raw = self.codec.decompress(dest if dest.exists() else path)
            sarc = Sarc(raw)
            if new_inner is None:
                new_inner = ainb_graph.navi_return(sarc.files[inner], templates)
                ainb_graph.inner_size_entry(self.restbl, inner, len(new_inner))
                report.append(f"{inner}: calling Navi asks for the map's event ({len(sarc.files[inner])} -> "
                              f"{len(new_inner)} bytes)")
            sarc.files[inner] = new_inner
            new = sarc.to_bytes()
            self.restbl.resize_like(rel[:-3], len(raw), len(new) + ainb_graph.INNER_MARGIN)
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(self.codec.compress(path.name, new))
            report.append(f"  pack {actor}")
        return report

    # Way back: one event per map, named after the map (asked for by Link's AI), all in one script, a renamed copy of
    # WarpEvent (it has the actors needed and 14 entry points, one unusable: 12 dungeons, outside).
    RETURN_FLOW, RETURN_BASE = "OoTRR_Return", "WarpEvent"
    # WarpEvent's first entry point: an event whose row names it never runs (the Deku Tree, the first map, showed
    # nothing; the same graph on another entry point worked, Longshot 2026-12-08)
    UNUSABLE_ENTRY = "FaroreWind"
    RETURN_ROW = "NaviTips_Gauntlet_00"  # plain FlowchartEvent asked for by Link's AI
    RETURN_FILE = "EventFlowMsg/Enemy_Event"
    RETURN_LABELS = {"entrance": 9111, "start": 9112, "cancel": 9113, "rewards": 9114, "stuck": 9115}
    WELL_QUEST_FLAG = "Step_SubEvent_GetStormSong"
    # {reward location: item} of the seed (patch "rewards"). When set, Navi first asks "Boss Rewards / Stuck?";
    # the in-game menu mod leaves it empty (its seed is drawn in the game): only the way back is asked.
    boss_rewards: dict = {}
    REWARD_ORDER = ("Queen Gohma", "King Dodongo", "Barinade", "Phantom Ganon", "Volvagia", "Morpha", "Bongo Bongo",
                    "Twinrova", "Links Pocket")
    REWARD_PAGE_LINES = 3
    RETURN_TEXTS = {
        "en": {"dungeon": "Are you stuck?\nWhere do you want to go back to?",
               "outside": "Are you stuck?\nDo you want to go back to the start?",
               "entrance": "Dungeon entrance", "start": "Starting point", "cancel": "Cancel",
               "menu": "What do you need?", "rewards": "Boss Rewards", "stuck": "Stuck?"},
        "fr": {"dungeon": "Tu es bloqué ?\nOù veux-tu retourner ?",
               "outside": "Tu es bloqué ?\nVeux-tu retourner au départ ?",
               "entrance": "Entrée du donjon", "start": "Point de départ", "cancel": "Annuler",
               "menu": "De quoi as-tu besoin ?", "rewards": "Récompenses des boss", "stuck": "Bloqué ?"}}

    def _reward_pages(self) -> list[list[tuple[str, str]]]:
        """The (reward location, item) lines of each of Navi's messages, in dungeon order."""
        lines = [(boss, self.boss_rewards[boss]) for boss in self.REWARD_ORDER if boss in self.boss_rewards]
        if len(lines) != len(self.boss_rewards):
            raise KeyError(f"unknown reward locations: {sorted(set(self.boss_rewards) - set(self.REWARD_ORDER))}")
        n = self.REWARD_PAGE_LINES
        return [lines[i:i + n] for i in range(0, len(lines), n)]

    def _return_messages(self, language: str) -> dict[str, bytes]:
        texts = self.RETURN_TEXTS["fr" if language.endswith("fr") else "en"]
        out = {f"{n:04d}": texts[k].encode() for k, n in self.RETURN_LABELS.items()}
        out.update({f"OoTRR_Return_{k}": texts[k].encode() for k in ("dungeon", "outside", "menu")})
        if self.boss_rewards:
            from .mw_log import labeller

            french = language.endswith("fr")
            label = labeller(self.romfs, language if french else "USen")
            for number, page in enumerate(self._reward_pages()):
                text = bytearray()
                for i, (boss, item) in enumerate(page):
                    if boss == "Links Pocket":
                        boss = "Poche de Link" if french else "Link's Pocket"
                    text += self._hint_bytes([(("\n" if i else "") + boss + (" : " if french else ": "), False),
                                              (self.MW_TEXT_FORBIDDEN.sub("", label(item)), True)])
                out[f"OoTRR_Return_reward{number}"] = bytes(text)
        return out

    def _write_navi_return(self, edit: dict, out_romfs: Path,
                           mw_item_actions: bool = False) -> tuple[list[str], dict[str, dict[str, dict]]]:
        """The script and the RSDB rows ({table: rows}) of the way back; with `mw_item_actions`, each entry first
        gives a pending multiworld pouch item (_mw_pouch_actions)."""
        from .formats.evfl import (_dic_names, _flowchart_full, ensure_actor_member, event_params, find_action,
                                   find_action_event, find_query, insert_flow, rename_flow)
        from .tools.events import event_line

        folder = self.romfs / "Event" / "EventFlow"
        raw = self.codec.decompress(folder / f"{self.RETURN_BASE}.bfevfl.zs")
        fc = _flowchart_full(raw)
        entries = [e for e in _dic_names(raw, fc["entry_dic"]) if e]
        flow = rename_flow(raw, self.RETURN_BASE, self.RETURN_FLOW)
        for actor, kind, member in (("SystemTextNPC", "action", "EventTalk"),
                                    ("GameSystemActor", "query", "EventQueryTalkChoice2"),
                                    ("GameSystemActor", "query", "EventQueryTalkChoice3"),
                                    ("GameSystemActor", "action", "EventReserveBancChange"),
                                    ("Player_Event", "query", "EventQueryPlayerIsChild"),
                                    ("Player_Event", "action", "EventTriggerParticipateEvent"),
                                    ("GameDataActor", "query", "EventQueryIsGameDataEnum"),
                                    ("ChallengeSystemActor", "action", "EventExecuteProgressChallengeStep")):
            flow = ensure_actor_member(flow, actor, kind, member)
        talk_src = self.codec.decompress(folder / "GetPouchContent.bfevfl.zs")
        talk = (talk_src, find_action(talk_src, "SystemTextNPC", "EventTalk"))
        # map change of Dampé's exit (a plain one, used the same way there), validated in game
        warp_src = self.codec.decompress(folder / f"{self.DAMPE_FLOW}.bfevfl.zs")
        if "Graveyard_Adult" not in event_line(warp_src, self.DAMPE_WARP)[0]:
            raise KeyError(f"{self.DAMPE_FLOW}: unexpected map change")
        warp = (warp_src, event_params(warp_src, self.DAMPE_WARP))
        query_src = self.codec.decompress(folder / "Dm_SY_BancChangeArrive.bfevfl.zs")
        query = find_query(query_src, "GameDataActor", "EventQueryIsGameDataEnum")
        boss_query = find_query(raw, "GameDataActor", "EventQueryIsGameDataBool")
        quest_src = self.codec.decompress(folder / "Dm_Kakariko_0050.bfevfl.zs")
        reset = find_action_event(quest_src, "ChallengeSystemActor", "EventExecuteProgressChallengeStep",
                                  "ChallengeName", "SubEvent_GetStormSong")
        if query is None or boss_query is None or reset is None or "'step03'" not in event_line(quest_src, reset)[0]:
            raise KeyError("missing vanilla template for the well quest reset")
        quest_reset = (quest_src, event_params(quest_src, reset))

        def go(point) -> dict:
            return {"actor": "GameSystemActor", "action": "EventReserveBancChange", "template": warp,
                    "set": {"NextBanc": point[0], "NextStartPos": point[1]}, "next": None}

        def ask(text: str, *labels: str, after: int = 2) -> dict:
            values = {"MessageId": f"{self.RETURN_FILE}:OoTRR_Return_{text}", "ChoiceNumber": len(labels),
                      "ChoiceDefaultNo": len(labels) - 1, "ChoiceCancelNo": len(labels) - 1}
            values.update({f"ChoiceLabel{i}": self.RETURN_LABELS[k] for i, k in enumerate(labels, 1)})
            return {"actor": "SystemTextNPC", "action": "EventTalk", "template": talk, "set": values, "next": after}

        join = {"actor": "Player_Event", "action": "EventTriggerParticipateEvent", "template": (flow, 0), "next": 1}
        pages = len(self._reward_pages()) if self.boss_rewards else 0
        offset = 2 + pages if pages else 0  # nodes of the first menu, before the way back's question

        def menu() -> list[dict]:
            """Join, then (with the seed's rewards) "Boss Rewards / Stuck? / Cancel" and the reward messages."""
            if not pages:
                return [dict(join)]
            out = [dict(join), ask("menu", "rewards", "stuck", "cancel"),
                   {"actor": "GameSystemActor", "query": "EventQueryTalkChoice3", "template": (flow, 0),
                    "cases": {0: 3, 1: 1 + offset, 2: None}}]
            for k in range(pages):
                out.append({"actor": "SystemTextNPC", "action": "EventTalk", "template": talk,
                            "set": {"MessageId": f"{self.RETURN_FILE}:OoTRR_Return_reward{k}"},
                            "next": 4 + k if k + 1 < pages else None})
            return out
        graphs: list[tuple[list[str], list[dict]]] = []
        for game, pos in edit["dungeons"].items():
            graphs.append(([game], menu() + [
                ask("dungeon", "entrance", "start", "cancel", after=offset + 2),
                {"actor": "GameSystemActor", "query": "EventQueryTalkChoice3", "template": (flow, 0),
                 "cases": {0: offset + 3, 1: offset + 4, 2: None}},
                go((game, pos)),
                {"actor": "Player_Event", "query": "EventQueryPlayerIsChild", "template": (flow, 0),
                 "cases": {0: offset + 5, 1: offset + 6}},
                go(edit["points"]["child"]), go(edit["points"]["adult"])]))
        # one question for both ages: the entry points are scarce (see UNUSABLE_ENTRY)
        outside = [m for maps in edit["outside"].values() for m in maps]
        graphs.append((outside, menu() + [
            ask("outside", "start", "cancel", after=offset + 2),
            {"actor": "GameSystemActor", "query": "EventQueryTalkChoice2", "template": (flow, 0),
             "cases": {0: offset + 3, 1: None}},
            {"actor": "Player_Event", "query": "EventQueryPlayerIsChild", "template": (flow, 0),
             "cases": {0: offset + 4, 1: offset + 5}},
            go(edit["points"]["child"]), go(edit["points"]["adult"])]))
        entries = [e for e in entries if e != self.UNUSABLE_ENTRY]
        if len(graphs) > len(entries):
            raise ValueError(f"{self.RETURN_BASE}: {len(entries)} entry points for {len(graphs)} questions")
        setting, analyzed = {}, {}
        for entry, (maps, nodes) in zip(entries, graphs):
            if self.boss_rooms and maps[0] in edit["dungeons"]:  # before the well: its guard sits in front of the warps
                flow = boss_rooms.navi_return(self, out_romfs, flow, maps[0], nodes, edit["dungeons"])
            self._guard_well_returns(nodes, (query_src, query), (raw, boss_query), quest_reset)
            flow, _ = insert_flow(flow, entry, nodes)
            if mw_item_actions:
                flow, _ = self._mw_pouch_actions(flow, entry)
            for name in maps:
                setting[name] = {"__new": True, "__copy_from": self.RETURN_ROW, "EntryPointName": entry,
                                 "FlowchartFileName": f"Work/Event/EventFlow/{self.RETURN_FLOW}.evfc"}
                analyzed[name] = {"__new": True, "__copy_from": self.RETURN_ROW}
        rel = f"Event/EventFlow/{self.RETURN_FLOW}.bfevfl"
        base = self.restbl.get(f"Event/EventFlow/{self.RETURN_BASE}.bfevfl")
        self.restbl.set(rel, base + max(0, len(flow) - len(raw)))
        dest = out_romfs / (rel + ".zs")
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(self.codec.compress(dest.name, flow))
        return ([f"{rel}: way back asked by Navi, {len(graphs)} questions, {len(setting)} maps"
                 + (", multiworld pouch items first" if mw_item_actions else "")],
                {"EventSetting": setting, "GameAnalyzedEventInfo": analyzed})

    def _guard_well_returns(self, nodes: list[dict], query: tuple, boss_query: tuple, reset: tuple) -> None:
        warps = [i for i, node in enumerate(nodes) if node.get("action") == "EventReserveBancChange"]
        guards = {warp: len(nodes) + 5 * i for i, warp in enumerate(warps)}
        for node in nodes:
            if isinstance(node.get("next"), int) and node["next"] in guards:
                node["next"] = guards[node["next"]]
            if "cases" in node:
                node["cases"] = {value: guards.get(target, target) for value, target in node["cases"].items()}
        for warp in warps:
            start = guards[warp]
            nodes.extend([
                {"actor": "GameDataActor", "query": "EventQueryIsGameDataEnum", "template": query,
                 "set": {"GameDataName": self.WELL_QUEST_FLAG, "Value": "step04"},
                 "cases": {0: start + 2, 1: start + 1}},
                {"actor": "GameDataActor", "query": "EventQueryIsGameDataEnum", "template": query,
                 "set": {"GameDataName": self.WELL_QUEST_FLAG, "Value": "BeforeBossRoom"},
                 "cases": {0: start + 2, 1: warp}},
                {"actor": "GameDataActor", "query": "EventQueryIsGameDataBool", "template": boss_query,
                 "set": {"GameDataName": "BottomOfTheWell_Level_Room_06_Boss_Defeat"},
                 "cases": {0: start + 4, 1: start + 3}},
                {"actor": "ChallengeSystemActor", "action": "EventExecuteProgressChallengeStep",
                 "template": reset, "next": warp},
                {"actor": "ChallengeSystemActor", "action": "EventExecuteProgressChallengeStep",
                 "template": reset, "set": {"StepName": "step05"}, "next": warp},
            ])

    def _mw_pouch_actions(self, flow: bytes, entry: str) -> tuple[bytes, list[str]]:
        """An Archipelago DeathLink death (mw_items.DEATH_REQUEST), then multiworld items given by the game's pouch
        action (ocarinas, strength, bags; mw_items.POUCH_ACTIONS), at
        the start of `entry` of the way back's script (asked for when Navi is called, D-pad right): while a saved
        request Int (mw_items.pouch_request) holds an item's code, the event clears it, adds the item as Saria's scene does
        (Dm_Kokiri_0155: EventTriggerAddOrRemovePouchContent, no get window) and writes the code to POUCH_ACTION_ACK
        for the Longshot bridge; otherwise the usual question. The request first sat in Link's root AI (never
        evaluated after the first frame), then in his walk module, where the event file loaded but the event never
        ran (Longshot, 2026-11-30, as a copy of Dm_MelodyGet_Time and of WarpEvent alike)."""
        from .formats.evfl import ensure_actor_member, find_action, find_query, insert_flow
        from .mw_items import (DEATH_DAMAGE, DEATH_REQUEST, POUCH_ACTION_ACK, POUCH_ACTION_GROUP, POUCH_ACTION_ITEMS,
                               POUCH_ACTION_REQUESTS, POUCH_ACTIONS, pouch_request)

        folder = self.romfs / "Event" / "EventFlow"
        for actor, kind, member in (("GameDataActor", "action", "EventTriggerSetGameDataInt"),
                                    ("GameDataActor", "query", "EventQueryGameDataIntBranch"),
                                    ("PouchSystemActor", "action", self.POUCH_ACTION[1])):
            flow = ensure_actor_member(flow, actor, kind, member)
        pouch_src = self.codec.decompress(folder / "Dm_Kokiri_0155.bfevfl.zs")
        branch_flow = self.codec.decompress(folder / f"{self.INT_BRANCH_TEMPLATE}.bfevfl.zs")
        set_flow = self.codec.decompress(folder / "Dm_LostWood_0040.bfevfl.zs")
        branch = find_query(branch_flow, "GameDataActor", "EventQueryGameDataIntBranch")
        set_int = find_action(set_flow, "GameDataActor", "EventTriggerSetGameDataInt")
        add_item = find_action(pouch_src, *self.POUCH_ACTION)
        if branch is None or set_int is None or add_item is None:
            raise KeyError("missing vanilla template for the multiworld pouch action")
        # one Int branch per request Int (16 cases at most, 0 = nothing asked: the next branch, then the usual
        # question); per item: clear the request, add its actors, write the acknowledgement
        # first, an Archipelago DeathLink death (mw_items.DEATH_REQUEST = 1): clear it, then Link loses DEATH_DAMAGE
        # quarter hearts (Dampé's race's EventTriggerHealLife, negative): a real death, so the game's own game over or
        # a bottled fairy. Validated in game (Longshot, 2026-12-07); an EventTransition to DmF_SY_GameOver (as its
        # entry Start_Delayed does) ran but did nothing
        dampe_src = self.codec.decompress(folder / "MiniGame_DampeRace.bfevfl.zs")
        heal = find_action(dampe_src, "Player_Event", "EventTriggerHealLife")
        if heal is None:
            raise KeyError("missing vanilla template for DeathLink (EventTriggerHealLife)")
        flow = ensure_actor_member(flow, "Player_Event", "action", "EventTriggerHealLife")
        nodes: list[dict] = [{"actor": "GameDataActor", "query": "EventQueryGameDataIntBranch",
                              "template": (branch_flow, branch), "set": {"GameDataName": DEATH_REQUEST},
                              "cases": {0: 3, 1: 1}},
                             {"actor": "GameDataActor", "action": "EventTriggerSetGameDataInt",
                              "template": (set_flow, set_int), "set": {"GameDataName": DEATH_REQUEST, "Value": 0},
                              "next": 2},
                             {"actor": "Player_Event", "action": "EventTriggerHealLife", "template": (dampe_src, heal),
                              "set": {"Value": -DEATH_DAMAGE}, "next": None}]
        groups = [list(enumerate(POUCH_ACTION_ITEMS, 1))[i:i + POUCH_ACTION_GROUP]
                  for i in range(0, len(POUCH_ACTION_ITEMS), POUCH_ACTION_GROUP)]
        branches = []
        for request, group in zip(POUCH_ACTION_REQUESTS, groups):
            branch_node = {"actor": "GameDataActor", "query": "EventQueryGameDataIntBranch",
                           "template": (branch_flow, branch), "set": {"GameDataName": request}, "cases": {}}
            branches.append(branch_node)
            nodes.append(branch_node)
            for code, item in group:
                name, value = pouch_request(code)
                branch_node["cases"][value] = len(nodes)
                steps = [{"actor": "GameDataActor", "action": "EventTriggerSetGameDataInt",
                          "template": (set_flow, set_int), "set": {"GameDataName": name, "Value": 0}}]
                steps += [{"actor": "PouchSystemActor", "action": self.POUCH_ACTION[1],
                           "template": (pouch_src, add_item),
                           "set": {"Actor": actor, "Num": 1, "IsEquipDIrect": 0,
                                   "IsSetMessageTargetActorName": 1, "IsGetEvent": 0}}
                          for actor in POUCH_ACTIONS[item]]
                steps.append({"actor": "GameDataActor", "action": "EventTriggerSetGameDataInt",
                              "template": (set_flow, set_int), "set": {"GameDataName": POUCH_ACTION_ACK, "Value": code}})
                for k, step in enumerate(steps):
                    step["next"] = len(nodes) + 1 if k + 1 < len(steps) else None
                    nodes.append(step)
        for i, branch_node in enumerate(branches):
            branch_node["cases"][0] = nodes.index(branches[i + 1]) if i + 1 < len(branches) else "old"
            branch_node["cases"] = dict(sorted(branch_node["cases"].items()))
        return insert_flow(flow, entry, nodes)

    def _write_still_floors(self, edit: dict[str, list], out_romfs: Path,
                            pack_changes: dict[str, dict[str, dict]] | None = None) -> list[str]:
        """Falling floors that stay up (world.STILL_FLOORS, ainb_graph.still_floor)."""
        from . import ainb_graph
        from .formats.sarc import Sarc

        report = []
        for inner, (selector, support, message, actors) in sorted(edit.items()):
            clash = set(actors) & set(pack_changes or {})
            if clash:
                raise ValueError(f"packs edited twice: {sorted(clash)}")
            new_inner = None
            for actor in actors:
                path = self.romfs / "Pack" / "Actor" / f"{actor}.pack.zs"
                raw = self.codec.decompress(path)
                sarc = Sarc(raw)
                if new_inner is None:
                    new_inner = ainb_graph.still_floor(sarc.files[inner], selector, support, message)
                    ainb_graph.inner_size_entry(self.restbl, inner, len(new_inner))
                sarc.files[inner] = new_inner
                new = sarc.to_bytes()
                rel = path.relative_to(self.romfs).as_posix()
                self.restbl.resize_like(rel[:-3], len(raw), len(new) + ainb_graph.INNER_MARGIN)
                dest = out_romfs / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(self.codec.compress(path.name, new))
            report.append(f"{inner}: the floor no longer falls ({', '.join(actors)})")
        return report

    def _write_flag_module(self, edit: dict, out_romfs: Path) -> list[str]:
        """Logic module that sets a Bool while Link is in its room and an expression is true (ganon_boss_key:
        world.GANON_KEY_MODULE, ainb_graph.set_flag_in_room)."""
        from . import ainb_graph

        rel = f"Logic/{edit['module']}.logic.module.ainb"
        raw = (self.romfs / rel).read_bytes()
        new = ainb_graph.set_flag_in_room(raw, self.romfs, edit["bool_exp"], edit["flag"])
        self.restbl.resize_like(rel, len(raw), len(new) + ainb_graph.INNER_MARGIN)
        dest = out_romfs / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(new)
        return [f"{rel}: {edit['flag']} set by {edit['bool_exp']} ({len(raw)} -> {len(new)} bytes)"]

    def _write_goron_cells(self, edits: dict[str, dict], out_romfs: Path) -> list[str]:
        """Fire Temple cell chests that stay openable after the boss (world.FIRE_TEMPLE_CELL_CHESTS,
        ainb_graph.open_goron_cell)."""
        from . import ainb_graph

        report = []
        for module, edit in sorted(edits.items()):
            rel = f"Logic/{module}.logic.module.ainb"
            raw = (self.romfs / rel).read_bytes()
            new = ainb_graph.open_goron_cell(raw, self.romfs, edit["source"], edit["flag"])
            self.restbl.resize_like(rel, len(raw), len(new) + ainb_graph.INNER_MARGIN)
            dest = out_romfs / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(new)
            report.append(f"{rel}: chest also unlocked once the Fire Temple is completed")
        return report

    def _write_blue_fire_arrows(self, edit: dict, out_romfs: Path, templates,
                                pack_changes: dict[str, dict[str, dict]] | None = None) -> list[str]:
        """Ice Arrows act as Blue Fire (world.BLUE_FIRE_ARROW, ainb_graph.ice_arrow_ai / red_ice_melt).

        NormalArrow gets an AI (new AIInfo + root file, PostSensorAIRef); each red ice pack gets the melt condition,
        aimed at the centre of its own Tgt shape, with a radius of twice its half size (King Zora's ice is 7.5 m
        tall; with the bow drawn the camera ray passed 4 to 8 m from its centre)."""
        from . import ainb_graph
        from .formats.sarc import Sarc, read_sarc

        arrow = edit["arrow"]
        clash = ({arrow["actor"]} | set(edit["red_ice"])) & set(pack_changes or {})
        if clash:
            raise ValueError(f"packs edited twice: {sorted(clash)}")

        def put(sarc, name: str, data: bytes) -> None:
            try:
                known = self.restbl.get(name)
            except KeyError:
                known = 0
            self.restbl.set(name, max(known, len(data) + ainb_graph.INNER_MARGIN))
            if name not in sarc.files:
                sarc.align[name] = 8
            sarc.files[name] = data

        def write(actor: str, sarc, raw: bytes) -> None:
            path = self.romfs / "Pack" / "Actor" / f"{actor}.pack.zs"
            new = sarc.to_bytes()
            rel = path.relative_to(self.romfs).as_posix()
            self.restbl.resize_like(rel[:-3], len(raw), len(new) + ainb_graph.INNER_MARGIN)
            dest = out_romfs / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(self.codec.compress(path.name, new))

        report = []
        base_actor, base_file = arrow["base"]
        base = read_sarc(self.codec.decompress(self.romfs / "Pack" / "Actor" / f"{base_actor}.pack.zs"))
        ai = ainb_graph.ice_arrow_ai(base[base_file], templates, arrow["ai"], edit["timer"], arrow["value"],
                                     arrow["ice_type"], edit.get("debug"))
        raw = self.codec.decompress(self.romfs / "Pack" / "Actor" / f"{arrow['actor']}.pack.zs")
        sarc = Sarc(raw)
        param = f"Actor/{arrow['actor']}.engine__actor__ActorParam.bgyml"
        version = byml_version(sarc.files[param])
        info = f"AI/AIInfo/{arrow['ai'].split('.')[0]}.engine__actor__AIInfo.bgyml"
        put(sarc, f"AI/{arrow['ai']}.ainb", ai)
        put(sarc, info, write_byml({"PostSensorAIRef": f"Work/AI/Root/{arrow['ai']}.ain"}, version))
        tree = read_byml(sarc.files[param])
        tree["Components"]["AIInfoRef"] = "?" + info
        put(sarc, param, write_byml(tree, version))
        write(arrow["actor"], sarc, raw)
        report.append(f"{arrow['actor']}: AI {arrow['ai']} ({len(ai)} bytes), Ice Arrow drawn -> {edit['timer']} held")
        for actor in edit["red_ice"]:
            raw = self.codec.decompress(self.romfs / "Pack" / "Actor" / f"{actor}.pack.zs")
            sarc = Sarc(raw)
            shapes = sorted(k for k in sarc.files if k.startswith("Phive/ShapeParam/") and "__Tgt" in k)
            shape = ([k for k in shapes if f"/{actor}__" in k] or shapes)[0]
            box = read_byml(sarc.files[shape])["AutoCalc"]
            centre = tuple(float(box["Center"][k]) for k in "XYZ")
            radius = 2 * max((float(box["Max"][k]) - float(box["Min"][k])) / 2 for k in "XYZ")
            new_ai = ainb_graph.red_ice_melt(sarc.files[edit["file"]], templates, edit["timer"], centre, radius,
                                               armed=arrow["value"] - ainb_graph.ARMED_FRAMES,
                                               slots=edit["slots"][actor], points=[(p[0], p[2]) for p in edit["points"][actor]],
                                               debug=edit.get("debug"))
            put(sarc, edit["file"], new_ai)
            write(actor, sarc, raw)
            report.append(f"  {actor}: melts on an Ice Arrow shot (centre {tuple(round(v, 2) for v in centre)}, "
                          f"radius {radius:.1f} m)")
        return report

    def _raise_inner_entry(self, name: str, old_size: int, new_size: int) -> None:
        """RESTBL entry of a file inside a pack, kept above its new size (game margin + INNER_MARGIN)."""
        from . import ainb_graph

        if new_size <= old_size and self.restbl.has(name):
            return
        try:
            self.restbl.resize_like(name, old_size, new_size + ainb_graph.INNER_MARGIN)
        except KeyError:
            self.restbl.set(name, new_size + ainb_graph.INNER_MARGIN)

    @classmethod
    def _merge_param(cls, node, changes, where: str, report: list[str]) -> None:
        """Changes values deep inside a parameter tree, in place. A dict change follows the keys (compared as text:
        hash keys are ints, a JSON patch has strings), a list change follows the items in order; every key must
        already exist."""
        if isinstance(changes, dict):
            keys = {str(k): k for k in node}
            items = [(keys[str(k)], v) for k, v in changes.items()]  # KeyError: unknown parameter
        else:
            if len(changes) != len(node):
                raise KeyError(f"{where}: {len(node)} items expected, {len(changes)} given")
            items = list(enumerate(changes))
        for key, value in items:
            if isinstance(value, (dict, list)):
                cls._merge_param(node[key], value, f"{where}.{key}", report)
            else:
                report.append(f"{where}.{key}: {node[key]} -> {value}")
                node[key] = value

    def _write_packs(self, pack_changes: dict[str, dict[str, dict]], out_romfs: Path) -> list[str]:
        """Modifie des paramètres BYML à l'intérieur d'archives d'acteurs (Pack/Actor/<acteur>.pack.zs).

        pack_changes : {acteur: {fichier interne: {clé: valeur ou None pour supprimer}}}
        A value {"__merge": ...} is merged into the current one (_merge_param) instead of replacing it."""
        from .formats.sarc import Sarc

        report = []
        for actor, inner in sorted(pack_changes.items()):
            path = self.romfs / "Pack" / "Actor" / f"{actor}.pack.zs"
            raw = self.codec.decompress(path)
            sarc = Sarc(raw)
            for fname, fields in inner.items():
                fields = dict(fields)
                source = fields.pop("__copy_from", None)  # nouveau fichier : copie d'un fichier de l'archive
                if source is not None and fname not in sarc.files:
                    sarc.files[fname] = sarc.files[source]
                    sarc.align[fname] = sarc.align.get(source, 8)
                if fname not in sarc.files:
                    raise KeyError(f"{actor} : fichier interne introuvable {fname}")
                data = sarc.files[fname]
                tree = read_byml(data)
                for key, value in fields.items():
                    old = tree.get(key)
                    if value is None:
                        tree.pop(key, None)
                    elif isinstance(value, dict) and "__merge" in value:
                        self._merge_param(old, value["__merge"], f"{actor} :: {key}", report)
                        continue
                    else:
                        tree[key] = value
                    report.append(f"{actor} :: {fname.rsplit('/', 1)[-1]} {key}: {old} -> {value}")
                sarc.files[fname] = write_byml(tree, byml_version(data))
                # every file inside a pack has its own RESTBL entry: a bigger file needs a bigger entry
                # (otherwise the game crashes loading it, seen with Saria's NpcSpecialParam 2026-11-28)
                self._raise_inner_entry(fname, len(data), len(sarc.files[fname]))
            new = sarc.to_bytes()
            rel = path.relative_to(self.romfs).as_posix()
            self.restbl.resize_like(rel[:-3], len(raw), len(new))
            dest = out_romfs / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(self.codec.compress(path.name, new))
        return report

    def _write_rsdb(self, rsdb_changes: dict[str, dict[str, dict]], out_romfs: Path) -> list[str]:
        """Modifie des lignes des tables précompilées RSDB/<table>.Product.*.rstbl.byml.zs.

        rsdb_changes : {table: {__RowId: {champ: valeur ou None}}}
        Le champ spécial « __copy_from » remplace d'abord la ligne par une copie d'une autre ligne."""
        report = []
        for table, rows_changes in sorted(rsdb_changes.items()):
            path = next((self.romfs / "RSDB").glob(f"{table}.Product.*.rstbl.byml.zs"))
            raw = self.codec.decompress(path)
            root = read_byml(raw)
            rows = root if isinstance(root, list) else next(iter(root.values()))
            by_id = {r.get("__RowId"): r for r in rows}
            for row_id, fields in rows_changes.items():
                fields = dict(fields)
                is_new = fields.pop("__new", False)
                row = by_id.get(row_id)
                if row is None and is_new:
                    row = {"__RowId": row_id}
                    rows.append(row)
                    by_id[row_id] = row
                    report.append(f"RSDB {table} : nouvelle ligne {row_id}")
                if row is None:
                    raise KeyError(f"{table} : ligne introuvable {row_id}")
                src = fields.pop("__copy_from", None)
                if src is not None:
                    if src not in by_id:
                        raise KeyError(f"{table} : ligne source introuvable {src}")
                    row.clear()
                    row.update({k: v for k, v in by_id[src].items()})
                    row["__RowId"] = row_id
                    report.append(f"RSDB {table} {row_id} : copie de {src}")
                # A pickup's row copied from an assignable item took that item's button slot: the game looks the row
                # up by AssignableItem, and Link could no longer use his own Hammer or Longshot (Longshot, 2026-12-26
                # [game]). An added pouch row is never equipped itself.
                if is_new and table == "PouchActorInfo":
                    row.pop("AssignableItem", None)
                for key, value in fields.items():
                    old = row.get(key)
                    if isinstance(value, dict) and "add" in value:  # relative change of a number
                        value = old + value["add"]
                    if value is None:
                        row.pop(key, None)
                    else:
                        row[key] = value
                    report.append(f"RSDB {table} {row_id} {key}: {old} -> {value}")
            rows.sort(key=lambda r: r.get("__RowId", ""))  # le jeu cherche les lignes par ordre alphabétique
            new = write_byml(root, byml_version(raw))
            rel = path.relative_to(self.romfs).as_posix()
            self.restbl.resize_like(rel[:-3], len(raw), len(new))
            dest = out_romfs / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(self.codec.compress(path.name, new))
        return report

    # skip_cutscenes=safe: big chests open like small ones. The big chest's event (asked for by its AI, and by the key and
    # multiworld chest events) runs the small chest's script instead: a call from its own script to the small one, added
    # by the mod, crashed the game (Longshot, 2026-12-22). The small script never counted a map, compass or boss key
    # (seen in game 2026-11-24), so it gets those steps.
    BIG_CHEST_FLOW, SMALL_CHEST_FLOW = "Dm_SY_Treasurebox", "Dm_SY_TreasureboxSmall"
    # answers of EventQueryTreasureBoxIsDungeonCommonItemInside: 0 map, 1 compass, 2 boss key (3 small key and
    # 4 anything else: counted by the pouch)
    BIG_CHEST_COUNTS = ("EventGetDungeonMap", "EventGetDungeonCompass", "EventGetDungeonBossKey")

    def _quick_chest(self, flow: bytes) -> tuple[bytes, list[str]]:
        from .formats.evfl import (ensure_actor_member, entry_event, find_action, find_query, insert_flow)

        big = self.codec.decompress(self.romfs / "Event" / "EventFlow" / f"{self.BIG_CHEST_FLOW}.bfevfl.zs")
        query = ("TreasureBox_EventStarter", "EventQueryTreasureBoxIsDungeonCommonItemInside")
        ask = find_query(big, *query)
        counts = [find_action(big, "GameSystemActor", action) for action in self.BIG_CHEST_COUNTS]
        if ask is None or None in counts:
            raise KeyError(f"{self.BIG_CHEST_FLOW}: the counting steps are not the expected ones")
        flow = ensure_actor_member(flow, query[0], "query", query[1])
        for action in self.BIG_CHEST_COUNTS:
            flow = ensure_actor_member(flow, "GameSystemActor", "action", action)
        start = entry_event(flow, "Success_")
        nodes = [{"actor": query[0], "query": query[1], "template": (big, ask),
                  "cases": {0: 1, 1: 2, 2: 3, 3: {"event": start}, 4: {"event": start}}}]
        nodes += [{"actor": "GameSystemActor", "action": action, "template": (big, params), "next": {"event": start}}
                  for action, params in zip(self.BIG_CHEST_COUNTS, counts)]
        flow, _ = insert_flow(flow, "QuickChest", nodes, before=start)
        return flow, [f"{self.SMALL_CHEST_FLOW}: counts a map, compass or boss key"]

    def _quick_chest_rows(self) -> dict[str, dict[str, dict]]:
        """The big chest's event becomes the small chest's: its script, entry point, settings and called scripts."""
        row = {self.BIG_CHEST_FLOW: {"__copy_from": self.SMALL_CHEST_FLOW}}
        return {"EventSetting": row, "GameAnalyzedEventInfo": row}

    START_FLOW, START_ENTRY = "OpeningEvent", "Opening_Introduction"
    WARP_TEMPLATE, WARP_ACTION = "DoorOfTime", ("GameSystemActor", "EventReserveBancChange")
    MOAT_FLOW, MOAT_ENTRY = "DoorOfTime", "DoorOfTime_GetOcarinaOfTime"
    STONES = ("Item_Stone_Forest", "Item_Stone_Fire", "Item_Stone_Water")
    MOAT_ITEMS = ("Item_Ocarina_Time", "Item_Melody_TimeSong")
    # le jeu remplace l'ocarina possédée par celle qu'on reçoit : Saria ne donne plus
    # l'Ocarina des fées si Link a déjà l'Ocarina du Temps
    OCARINA_GUARD = ("Dm_Kokiri_0155", "Item_Ocarina_Fairy", "IsGet.Item_Ocarina_Time")
    # désactivée quand l'objet de Saria peut changer (shuffle_ocarinas, menu natif) : il serait perdu
    ocarina_guard = True
    # cadeaux : {flux: [(événement, paramètre, texte d'origine, nouveau texte)]} (World.gift_event_changes ou jetons)
    gift_edits: dict = {}
    # progressive gifts (PC-built mod, patch.progressive_gifts): {flow: [[event, parameter, vanilla text,
    # [[item, pouch name], ...]]]}
    gift_progressive: dict = {}
    title_word: str = title_logo.WORD  # the word added to the title logo
    mw_own_gifts: dict = {}  # Archipelago: {flow: [[gift event, saved Int]]} (multiworld._report_own)
    mw_event_keys: dict = {}  # Archipelago: {own chest event: [key kind, game dungeon]} counted by that event too
    mw_keep_entries: dict = {}  # Archipelago: {flow: [[entry point, saved Int]]} of the chests keeping their event
    mw_keep_copies: dict = {}  # Archipelago: {chest event: [row, flow, entry, saved Int]} copies of a shared event
    outside_keys: dict = {}  # keys.outside_counters: {flow: [[entry point, kind, game dungeon]]}
    # {item sold by the player's Deku Scrubs: saved Int raised per sale} (Archipelago's own items, and the keys of the
    # other players' items, multiworld.slot_patch)
    mw_scrub_counts: dict = {}
    mw_actors: dict = {}  # {key (multiworld.remote_actor): {"owner", "item"}} of the chests, shops and scrubs

    @staticmethod
    def _silent_gift(old: str, steps: list) -> bool:
        """A scene only loads the item actors of its own gift: naming another one crashed the game in the get-item
        display (ocarina at LW Target in Woods; Zora Tunic at Anju as Adult [game]). Such gifts are added silently."""
        return steps[0][0].startswith("Item_Ocarina_") or old not in {s[0] for s in steps}

    def _progressive_gift(self, flow: bytes, entries: list, containers: bool = True,
                          name: str | None = None) -> tuple[bytes, list[str]]:
        """Before each gift step, questions from the last step down: "does Link own step k?" -> a copy of the gift
        step that gives step k+1 (the last step once owned); none -> step 1. The copies go on where the gift
        step went. Pouch question: PouchSystemActor.EventQueryIsExistInPouch (0 = yes), as at Dampe's exit."""
        from .formats.evfl import ensure_actor_member, event_param_slot, find_action, find_query, insert_flow

        add = None  # pouch add action template, loaded for the first weapon gift
        template = self.codec.decompress(self.romfs / "Event" / "EventFlow" / f"{self.DAMPE_FLOW}.bfevfl.zs")
        ask = (template, find_query(template, "PouchSystemActor", "EventQueryIsExistInPouch"))
        if ask[1] is None:
            raise KeyError(f"{self.DAMPE_FLOW}: no EventQueryIsExistInPouch to copy")
        flow = ensure_actor_member(flow, "PouchSystemActor", "query", "EventQueryIsExistInPouch")
        report = []
        codes = self._gift_codes(entries)  # silent gifts of this script: {item: code written to GIFT_BALLOON_INT}
        hooked = name in self.GIFT_PARENTS  # a scene: the script that plays it asks for the balloon (GIFT_PARENTS)
        pending_ends: set[int] = set()  # steps where the script ends after such a gift
        for event, param, old, steps in entries:
            found = event_param_slot(flow, event, param)
            if found is None or found[1] != old:
                raise KeyError(f"gift event {event}: {param} = {found[1] if found else None!r}, expected {old!r}")
            n = len(steps)
            nodes: list[dict] = []
            if self._silent_gift(old, steps):
                # An actor the scene does not load crashed the game in the get-item display (ShowItem lookup
                # returned null, read at +0x270; Longshot v3.2.0, LW Target in Woods ocarina, 2026-12-01 [game]):
                # the scene only loads its own item actors, and naming a bag gave the bag as well
                # [game]. The copies name a rupee, which gives nothing, add the item silently (the pouch action, as Saria's
                # scene does), then Navi says what Link got in a text box (no get window).
                if add is None:
                    tpl = self.codec.decompress(self.romfs / "Event" / "EventFlow" / f"{self.POUCH_TEMPLATE}.bfevfl.zs")
                    add = (tpl, find_action(tpl, *self.POUCH_ACTION))
                    flow = ensure_actor_member(flow, self.POUCH_ACTION[0], "action", self.POUCH_ACTION[1])

                # Navi says what Link got once the script is over. The gift only sets an Int (GIFT_BALLOON_INT, a code
                # of this script's items) and the script's end reads it (phase 2 below):
                # - a scene played by another script (GIFT_PARENTS): that script asks for Navi's balloon after the
                #   scene (a balloon asked for inside a cutscene never showed [game]);
                # - an NPC's or minigame's script: a text box of Navi before the last step (a balloon never showed
                #   there either [game, Skull Mask Deku theater]); right after the gift if it is the last step;
                # - a script whose end cannot be told: the old copy of the gift naming a rupee, then the text box.
                from .formats.evfl import tail_ends

                ends = [] if hooked else tail_ends(flow, event)
                mode = "later" if hooked else "now" if ends == [] else "talk" if ends is None else "later"
                if mode == "later":
                    flow, set_int = self._gift_int_nodes(flow)
                    pending_ends.update(ends)

                def give(item: str, at: int) -> list[dict]:  # silent add, then Navi says what Link got
                    nonlocal flow
                    first = {"actor": self.POUCH_ACTION[0], "action": self.POUCH_ACTION[1], "template": add,
                             "set": {"Actor": item}, "next": at + 1}
                    if item in self.mw_remote:  # another player's item (multiworld): nothing is added, the
                        # location's saved Int tells the bridge; the text says whose item it was (_fast_navi_texts)
                        flow, counter = self._gift_int_nodes(flow)
                        first = dict(counter, set={"GameDataName": self.mw_remote[item]["counter"], "Value": 1},
                                     next=at + 1)
                    if mode in ("now", "talk"):
                        flow, say = self._navi_talk_node(flow, item)
                        return [first, dict(say, next="after")]
                    return [first, dict(set_int, set={"GameDataName": self.GIFT_BALLOON_INT, "Value": codes[item]},
                                        next="after")]
                # The scene's own get display (even naming a rupee: Link holds it up with "worth a single rupee") is
                # skipped: the gift is the silent add and Navi's words. Only the text box fallback keeps the copy.
                copy = mode == "talk"
                size = 4 if copy else 3  # nodes per step: question, [copy,] add, Navi's
                pouch_at = 2 if copy else 1
                for k in range(n):
                    owned = n - 1 - k
                    nodes.append({"actor": "PouchSystemActor", "query": "EventQueryIsExistInPouch", "template": ask,
                                  "set": {"Actor": steps[owned][1]},
                                  "cases": {0: size * k + 1, 1: size * k + size}})
                    if copy:
                        nodes.append({"copy_event": event, "set": {param: self.GIFT_NO_ITEM_DISPLAY},
                                      "next": size * k + 2})
                    nodes += give(steps[min(owned + 1, n - 1)][0], size * k + pouch_at)
                if copy:
                    nodes.append({"copy_event": event, "set": {param: self.GIFT_NO_ITEM_DISPLAY},
                                  "next": size * n + 1})
                nodes += give(steps[0][0], size * n + pouch_at - 1)
                flow, _ = insert_flow(flow, f"ProgressiveGift{event}", nodes, before=event)
                report.append(f"progressive gift, event {event}: {' / '.join(s[0] for s in steps)} (Navi {mode})")
                continue
            first = steps[0][1]
            # a weapon first (bow, slingshot): no weapon, whatever bag Link has -> the weapon, then its small
            # container (SMALL_CONTAINERS), added last so that it sits after the 2n+1 nodes below
            base = 2 if first.startswith("Weapon_") and first != steps[0][0] else 0
            # containers=False: a step that only shows the item (a song scene's window), the bag is added elsewhere
            container = SMALL_CONTAINERS.get(steps[0][0]) if base and containers else None
            if base:
                nodes = [{"actor": "PouchSystemActor", "query": "EventQueryIsExistInPouch", "template": ask,
                          "set": {"Actor": first}, "cases": {0: 2, 1: 1}},
                         {"copy_event": event, "set": {param: steps[0][0]},
                          "next": base + 2 * n + 1 if container else "after"}]
            # node 2k: question "owns step n-1-k?"; node 2k+1: copy giving the step after it
            for k in range(n):
                owned = n - 1 - k
                nodes.append({"actor": "PouchSystemActor", "query": "EventQueryIsExistInPouch", "template": ask,
                              "set": {"Actor": steps[owned][1]},
                              "cases": {0: base + 2 * k + 1, 1: base + 2 * k + 2}})
                nodes.append({"copy_event": event, "set": {param: steps[min(owned + 1, n - 1)][0]},
                              "next": "after"})
            nodes.append({"copy_event": event, "set": {param: steps[0][0]}, "next": "after"})
            if container:
                if add is None:
                    tpl = self.codec.decompress(self.romfs / "Event" / "EventFlow" / f"{self.POUCH_TEMPLATE}.bfevfl.zs")
                    add = (tpl, find_action(tpl, *self.POUCH_ACTION))
                    flow = ensure_actor_member(flow, self.POUCH_ACTION[0], "action", self.POUCH_ACTION[1])
                nodes.append({"actor": self.POUCH_ACTION[0], "action": self.POUCH_ACTION[1], "template": add,
                              "set": {"Actor": container}, "next": "after"})
            flow, _ = insert_flow(flow, f"ProgressiveGift{event}", nodes, before=event)  # entry: names only
            report.append(f"progressive gift, event {event}: {' / '.join(s[0] for s in steps)}")
        for end in sorted(pending_ends):  # phase 2: where the script ends, say what the gifts gave
            flow, r = self._gift_balloon_end(flow, end, codes, talk=True)
            report += r
        return flow, report

    # Int that a silent gift sets to the code of its item, read where the script ends (_progressive_gift)
    # skip_cutscenes=safe: Saria's scene at the bridge (Dm_Kokiri_0155) only runs its gift step, then Navi says what
    # Link got once in Hyrule Field (a balloon asked inside a cutscene never shows [game]). The edits of the gift
    # step (shuffled ocarina, guard, Archipelago counter) apply as to the scene. [files; to validate in game]
    SARIA_SCENE = "Dm_Kokiri_0155"
    SARIA_BALLOON_INT = "OoTRR.SariaGift"  # 1 from the gift to the arrival in the field
    SARIA_KEY = "saria"
    saria_balloon: str | None = None  # the item Saria gives, when her scene is skipped (patch "saria_quiet")

    def _quiet_saria(self, flow: bytes) -> tuple[bytes, list[str]]:
        from .formats.evfl import find_action_event, insert_flow

        step = find_action_event(flow, *self.POUCH_ACTION, "Actor", self.saria_balloon)
        if step is None:  # before the item replacement (event_changes)
            step = find_action_event(flow, *self.POUCH_ACTION, "Actor", self.OCARINA_GUARD[1])
        if step is None:
            raise KeyError(f"{self.SARIA_SCENE}: gift step not found")
        flow, set_int = self._gift_int_nodes(flow)
        flow, _ = insert_flow(flow, "EntryPoint0", [dict(
            set_int, set={"GameDataName": self.SARIA_BALLOON_INT, "Value": 1}, next={"event": step})])
        return flow, [f"EntryPoint0 goes straight to the gift step {step}"]

    def _saria_arrival_balloon(self, flow: bytes) -> tuple[bytes, list[str]]:
        from .formats.evfl import ensure_actor_member, find_query, insert_flow

        flow = ensure_actor_member(flow, "GameDataActor", "query", "EventQueryGameDataIntBranch")
        flow, set_int = self._gift_int_nodes(flow)
        src = self.codec.decompress(self.romfs / "Event" / "EventFlow" / f"{self.INT_BRANCH_TEMPLATE}.bfevfl.zs")
        branch = find_query(src, "GameDataActor", "EventQueryGameDataIntBranch")
        if branch is None:
            raise KeyError(f"{self.INT_BRANCH_TEMPLATE}: no EventQueryGameDataIntBranch to copy")
        flow, navi = self._fast_navi_node(flow, self.SARIA_KEY)
        flow, _ = insert_flow(flow, self.FIELD_ARRIVE_ENTRY, [
            {"actor": "GameDataActor", "query": "EventQueryGameDataIntBranch", "template": (src, branch),
             "set": {"GameDataName": self.SARIA_BALLOON_INT}, "cases": {0: "old", 1: 1}},
            dict(navi, next=2),
            dict(set_int, set={"GameDataName": self.SARIA_BALLOON_INT, "Value": 0}, next="old")])
        return flow, [f"{self.FIELD_ARRIVE_ENTRY}: Navi's balloon of Saria's gift"]

    GIFT_BALLOON_INT = "OoTRR.GiftBalloon"
    # Scenes (demos) played by another script's EventTransition: Navi's balloon asked for inside the scene never showed
    # [game, Lost Woods target], so the script that plays the scene asks for it right after the transition (the scene
    # only sets the Int). {scene: scripts with the EventTransition} (all of the game's, files 2026-12-04)
    GIFT_PARENTS = {
        "Dm_FairyFountain_Courage": ("TriForcePoint",), "Dm_FairyFountain_Din": ("TriForcePoint",),
        "Dm_FairyFountain_Frore": ("TriForcePoint",), "Dm_FairyFountain_Nayru": ("TriForcePoint",),
        "Dm_FairyFountain_Power": ("TriForcePoint",), "Dm_FairyFountain_Wisdom": ("TriForcePoint",),
        "Dm_Gerudo_0025": ("SageOfSpirit",), "Dm_Goron_0030": ("Get_StoneOfFire",),
        "Dm_LostWood_0040": ("SubEvent_HitTargetOfDekuScrub",), "Dm_TimeTemple_0130": ("AllSage",),
    }

    def _gift_codes(self, entries: list) -> dict[str, int]:
        """{item: code} of the silent gifts of a script (the codes GIFT_BALLOON_INT holds)."""
        items = sorted({step[0] for _, _, old, steps in entries if self._silent_gift(old, steps) for step in steps})
        return {item: i for i, item in enumerate(items, 1)}

    def _gift_hooks(self, parent: str) -> list[tuple[str, dict[str, int]]]:
        """[(scene, codes)] of the scenes with silent gifts that `parent` plays."""
        out = []
        for scene, parents in self.GIFT_PARENTS.items():
            if parent in parents and scene in self.gift_progressive:
                codes = self._gift_codes(self.gift_progressive[scene])
                if codes:
                    out.append((scene, codes))
        return out

    def _own_gift_counters(self, flow: bytes, entries: list) -> tuple[bytes, list[str]]:
        """Archipelago: a gift step holding the player's own item first sets its location's saved Int to 1
        (multiworld._report_own), so that the bridge reports the location. Inserted before the step: every path to
        it goes through the new step, and the progressive gift questions inserted afterwards follow it."""
        from .formats.evfl import insert_flow

        report = []
        for event, counter in entries:
            flow, set_int = self._gift_int_nodes(flow)
            flow, _ = insert_flow(flow, f"OwnGift{event}", [dict(set_int, set={"GameDataName": counter, "Value": 1},
                                                                 next="old")], before=event)
            report.append(f"own gift, event {event}: {counter} = 1")
        return flow, report

    def _keep_event_counters(self, flow: bytes, entries: list) -> tuple[bytes, list[str]]:
        """Archipelago: the event of a chest that keeps it (multiworld.KEEP_EVENTS) first sets the chest's saved Int to
        1, at the start of the entry point the chest's EventSetting row names."""
        from .formats.evfl import insert_flow

        report = []
        for entry, counter in entries:
            flow, set_int = self._gift_int_nodes(flow)
            flow, _ = insert_flow(flow, entry, [dict(set_int, set={"GameDataName": counter, "Value": 1}, next="old")])
            report.append(f"chest event {entry}: {counter} = 1 first")
        return flow, report

    def _outside_key_counters(self, flow: bytes, entries: list) -> tuple[bytes, list[str]]:
        """A dungeon key in a chest outside its dungeon's map (keys.OUTSIDE_CHESTS): the chest's event, kept, first
        counts it."""
        from . import keys as keys_mod
        from .formats.evfl import ensure_actor_member, event_params, insert_flow

        actions = self.codec.decompress(
            self.romfs / "Event" / "EventFlow" / f"{keys_mod.ACTION_TEMPLATE_FLOW}.bfevfl.zs")
        report = []
        for entry, kind, game in entries:
            action, counter = keys_mod.ACTION[kind], keys_mod.COUNTER[kind].format(game=game)
            flow = ensure_actor_member(flow, "GameDataActor", "action", action)
            flow, _ = insert_flow(flow, entry, [
                {"actor": "GameDataActor", "action": action, "set": {"GameDataName": counter}, "next": "old",
                 "template": (actions, event_params(actions, keys_mod.ACTION_TEMPLATE_STEP[kind]))}])
            report.append(f"chest event {entry}: counts {counter} first")
        return flow, report

    def _write_keep_copies(self, out_romfs: Path) -> list[str]:
        """Archipelago: a chest event shared by several chests (Mido's house, Dampé's race) gets a copy per chest
        holding the player's own item, named after the chest's event (multiworld.KEEP_EVENTS, RSDB rows from the
        patch): the same script, whose entry point first sets the chest's saved Int to 1."""
        from .formats.evfl import insert_flow, rename_flow

        report = []
        folder = self.romfs / "Event" / "EventFlow"
        for event, (_row, flow_name, entry, counter) in sorted(self.mw_keep_copies.items()):
            src = folder / f"{flow_name}.bfevfl.zs"
            raw = self.codec.decompress(src)
            flow = raw
            if flow_name == self.DAMPE_FLOW:  # the same script as the race's own, edits included
                flow, _ = self._dampe_edits(flow)
            flow = rename_flow(flow, flow_name, event)  # its own name first (the copy must name itself)
            flow, set_int = self._gift_int_nodes(flow)
            new, _ = insert_flow(flow, entry, [dict(set_int, set={"GameDataName": counter, "Value": 1}, next="old")])
            src_rel = src.relative_to(self.romfs).as_posix()[:-3]
            rel = f"Event/EventFlow/{event}.bfevfl"
            self.restbl.set(rel, self.restbl.get(src_rel) + max(0, len(new) - len(raw)))
            dest = out_romfs / (rel + ".zs")
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(self.codec.compress(dest.name, new))
            report.append(f"{event}.bfevfl: copy of {flow_name} ({entry}), {counter} = 1 first")
        return report

    def _gift_int_nodes(self, flow: bytes) -> tuple[bytes, dict]:
        from .formats.evfl import ensure_actor_member, find_action

        flow = ensure_actor_member(flow, "GameDataActor", "action", "EventTriggerSetGameDataInt")
        src = self.codec.decompress(self.romfs / "Event" / "EventFlow" / "Dm_LostWood_0040.bfevfl.zs")
        template = find_action(src, "GameDataActor", "EventTriggerSetGameDataInt")
        if template is None:
            raise KeyError("Dm_LostWood_0040: no EventTriggerSetGameDataInt to copy")
        return flow, {"actor": "GameDataActor", "action": "EventTriggerSetGameDataInt", "template": (src, template)}

    def _navi_talk_node(self, flow: bytes, item: str, key: str | None = None) -> tuple[bytes, dict]:
        """A plain system text box "You got X!" (the text of the item's Navi balloon, from NaviChat). Neither Navi's
        balloon nor Npc_Navi.EventTalk works in an NPC's script: Navi is not one of the event's actors there, the
        action did nothing and the script stopped (the Int stayed set; Skull Mask Deku theater, Longshot, 2026-12-04).
        SystemTextNPC.EventTalk needs no actor (new game questions, gossip stones)."""
        from .formats.evfl import ensure_actor_member, find_action

        src = self.codec.decompress(self.romfs / "Event" / "EventFlow" / "GetPouchContent.bfevfl.zs")
        template = find_action(src, "SystemTextNPC", "EventTalk")
        if template is None:
            raise KeyError("GetPouchContent: no SystemTextNPC.EventTalk to copy")
        label = self._navi_label(self._fast_balloons()[key or self._balloon_key("gift", item)][0])
        return (ensure_actor_member(flow, "SystemTextNPC", "action", "EventTalk"),
                {"actor": "SystemTextNPC", "action": "EventTalk", "template": (src, template),
                 "set": {"MessageId": f"EventFlowMsg/NaviChat:{label}"}})

    def _gift_balloon_end(self, flow: bytes, end: int, codes: dict[str, int],
                          after: bool = False, talk: bool = False,
                          instead: bool = False) -> tuple[bytes, list[str]]:
        """Before the step `end` that closes a script (after it: `after`, the step is copied first): if
        GIFT_BALLOON_INT holds a code, Navi's balloon of its item, and the Int goes back to 0. `instead`: that balloon
        replaces the step `end` (the script goes on after it); without a code `end` runs as before."""
        from .formats.evfl import ensure_actor_member, find_action, find_query, insert_flow

        flow = ensure_actor_member(flow, "GameDataActor", "query", "EventQueryGameDataIntBranch")
        flow, set_int = self._gift_int_nodes(flow)
        src = self.codec.decompress(self.romfs / "Event" / "EventFlow" / f"{self.INT_BRANCH_TEMPLATE}.bfevfl.zs")
        branch = find_query(src, "GameDataActor", "EventQueryGameDataIntBranch")
        if branch is None:
            raise KeyError(f"{self.INT_BRANCH_TEMPLATE}: no EventQueryGameDataIntBranch to copy")
        o = 1  # the first node comes before the question
        back = "after" if after else "old"
        done = "after" if instead else back  # where a balloon of ours goes on
        if after:  # the copy of `end` comes first
            nodes: list[dict] = [{"copy_event": end, "next": 1}]
        else:
            # The gift's Int write goes through the game's write queue and a question asked in the same frame read
            # the old value (Longshot, 2026-12-04: Int left at 2, no text): wait a few frames first.
            flow = ensure_actor_member(flow, "EventSystemActor", "action", "EventWait")
            src_wait = self.codec.decompress(self.romfs / "Event" / "EventFlow" / "Dm_LostWood_0040.bfevfl.zs")
            wait = find_action(src_wait, "EventSystemActor", "EventWait")
            if wait is None:
                raise KeyError("Dm_LostWood_0040: no EventWait to copy")
            nodes = [{"actor": "EventSystemActor", "action": "EventWait", "template": (src_wait, wait),
                      "set": {"Frames": 3}, "next": 1}]
        nodes.append({"actor": "GameDataActor", "query": "EventQueryGameDataIntBranch",
                      "template": (src, branch), "set": {"GameDataName": self.GIFT_BALLOON_INT},
                      "cases": {0: back, **{code: o + 1 + 2 * (code - 1) for code in codes.values()}}})
        nodes[-1]["cases"] = {0: back, **{code: o + 1 + 2 * (code - 1) for code in codes.values()}}
        for item, code in sorted(codes.items(), key=lambda p: p[1]):
            if talk:
                flow, navi = self._navi_talk_node(flow, item)
            else:
                flow, navi = self._fast_navi_node(flow, self._balloon_key("gift", item))
            nodes += [dict(navi, next=o + 2 * code),
                      dict(set_int, set={"GameDataName": self.GIFT_BALLOON_INT, "Value": 0}, next=done)]
        flow, _ = insert_flow(flow, f"GiftBalloon{end}", nodes, before=end)
        where = "after" if after else "instead of" if instead else "before"
        return flow, [f"gift balloons {where} the step {end}: {', '.join(codes)}"]
    event_ints: dict = {}  # {flow: [(event, parameter, vanilla value, new value)]}
    event_bools: dict[str, list[tuple[int, str, bool, bool]]] = {}
    event_strings: dict[str, list[tuple[int, str, str, str]]] = {}
    moat_items = MOAT_ITEMS  # dons directs aux douves (l'objet du lieu de l'Ocarina du Temps peut changer)
    # scènes propres à l'objet d'origine d'un coffre, sautées si l'objet n'a pas été obtenu :
    # (flux, acteur, action, paramètre, valeur, drapeau). Coffre de l'épée Kokiri : son événement
    # (Get_StoneOfForest:GetSword) joue Dm_Kokiri_0063 qui met une épée dans la main de Link, même si le
    # coffre contenait autre chose (le menu natif ne peut pas retirer GetEventName à temps ; l'épée
    # disparaît au rechargement)
    EVENT_GUARDS = [("Get_StoneOfForest", "EventSystemActor", "EventTransition", "EventName", "Dm_Kokiri_0063",
                     "IsGet.Weapon_Sword_Kokiri")]

    TIMELINE_TRANSITION = ("EventSystemActor", "EventTransition", "EventName")
    # templates: "GameDataActor.EventTriggerSetGameDataBool" and "UISystemActor.EventEventFadeIn" (DoorOfTime)
    TIMELINE_TEMPLATE = "DoorOfTime"

    # lasting state of the scenes replaced by _skip_timelines, applied with their flag (as STUB_EFFECTS)
    TIMELINE_EFFECTS = {
        # the Poe Sisters at the start of the Forest Temple: the elevator goes down with them
        "Dm_ForestTemple_0010": [("progress", "SageOfForest"), ("setb", "ForestTemple_Elevator_BeforeDm0010")],
        # Darunia in the Fire Temple: the chain of the second room
        "Dm_FireTemple_0010": [("setb", "FireTemple_Room02_CreateChain")],
        # the royal tomb: the scene is what marks it broken open (the map's logic module reads the first flag)
        "Dm_Graveyard_0010": [("setb", "GraveYard_RoyalFamilyTomb_Breaked"),
                              ("setb", "GraveYard_RoyalFamilyTomb_Open")],
    }

    def _skip_timelines(self, flow: bytes, scenes: list[str], fade_in: set[str]) -> tuple[bytes, list[str]]:
        """Replaces each step that plays one of these skippable timelines (EventTransition) with
        HavePlayedEvent.<scene> = true, then a fade-in for the scenes of `fade_in` (transitions that let the
        timeline fade the screen back in). The rest of the script is unchanged."""
        from .formats.evfl import ensure_actor_member, find_action, find_action_events, insert_flow

        src = self.codec.decompress(self.romfs / "Event" / "EventFlow" / f"{self.TIMELINE_TEMPLATE}.bfevfl.zs")
        setb = (src, find_action(src, "GameDataActor", "EventTriggerSetGameDataBool"))
        fade = (src, find_action(src, "UISystemActor", "EventEventFadeIn"))
        if setb[1] is None or fade[1] is None:
            raise KeyError(f"{self.TIMELINE_TEMPLATE}: template actions not found")
        flow = ensure_actor_member(flow, "GameDataActor", "action", "EventTriggerSetGameDataBool")
        if fade_in & set(scenes):
            flow = ensure_actor_member(flow, "UISystemActor", "action", "EventEventFadeIn")
        report = []
        for scene in scenes:
            steps = find_action_events(flow, *self.TIMELINE_TRANSITION, scene)
            if not steps:
                raise KeyError(f"timeline step not found: {scene}")
            for step in steps:
                flow, nodes = self._scene_effect_nodes(flow, scene, self.TIMELINE_EFFECTS)
                nodes.append({"actor": "GameDataActor", "action": "EventTriggerSetGameDataBool", "template": setb,
                              "set": {"GameDataName": f"HavePlayedEvent.{scene}", "Value": 1}})
                if scene in fade_in:
                    nodes.append({"actor": "UISystemActor", "action": "EventEventFadeIn", "template": fade})
                for k, node in enumerate(nodes):
                    node["next"] = k + 1 if k + 1 < len(nodes) else "after"
                flow, _ = insert_flow(flow, None, nodes, before=step)
                report.append(f"{scene}: step {step} replaced with its flag{' + fade-in' if scene in fade_in else ''}")
        return flow, report

    # The Great Deku Tree's meeting (script Meet_DekuTree, played from Kokiri Forest) plays Dm_Kokiri_0070 (a timeline,
    # replaced by _skip_timelines) then Dm_Kokiri_0075 (a flowchart: the tree talks, then C04 sets the Bool
    # DEKU_MOUTH_FLAG, completes the quest Meet_DekuTree and starts Get_StoneOfForest at GoInside) [files]. Its effects
    # are kept, the scene is not played; the mouth is also open from the new game (World.start_flags).
    # Hyrule Field music after the forest exit (all settings). The exit (Goto_HyruleCastle:KokiriForest_ArriveLostWood)
    # stops the BGM and only the owl at the field entrance starts BGM_HyruleField again (Kaepora_00, step 96), which
    # is not requested when the castle quest is not at Step01 (Zelda skipped, door open) and was lost more than once
    # [game: no music in the field whatever the settings, 2026-12-05]. The exit's arrival entry is used by that exit
    # alone (no map names it), so it starts the field BGM itself (the owl then stops and restarts it: harmless).
    # Scenes whose start entry is replaced with a one-frame wait (World.scene_stubs): Kaepora's introductions of the
    # zones (field, Gerudo Valley, Zora's River, Lake Hylia). They change nothing but the camera, voices and BGM [files];
    # a logic module requests them (area trigger) and the game sets their HavePlayedEvent flag when the event ends, as
    # after watching. Marking them seen at the start is not the same [game, Fire Temple], so they still "play".
    scene_stubs: dict = {}  # {scene: "wait" | "arrival"}
    STUB_WAIT_TEMPLATE = ("Dm_SY_BancChangeArrive", 462)  # GameSystemActor.EventWait, Frames 1
    # state the stubbed scene must still apply: ("setb", GameDataName) / ("progress", ChallengeName), copied from the
    # scene's own steps (their values are kept). The others have none [files].
    STUB_EFFECTS = {
        "Dm_ForestTemple_0000": [("progress", "SageOfForest")],
        "Dm_LonLon_0010": [("setb", "LonLonRanch_IsVisited_Child")],
        "Dm_LakeHrl_0003": [("setb", "Npc_Kaepora_LakeHrl_Appeared_FromValley")],
        "Dm_LakeHrl_0005": [("setb", "Npc_Kaepora_LakeHrl_Appeared_FromValley")],
    }

    def _scene_effect_nodes(self, flow: bytes, scene: str,
                            effects: dict[str, list[tuple[str, str]]]) -> tuple[bytes, list[dict]]:
        """The state steps of `scene` listed in `effects` ("setb" / "progress"), copied from the scene's own script."""
        from .formats.evfl import ensure_actor_member, event_params, find_action_event

        if scene not in effects:
            return flow, []
        own = self.codec.decompress(self.romfs / "Event" / "EventFlow" / f"{scene}.bfevfl.zs")
        nodes = []
        for what, name in effects[scene]:
            if what == "setb":
                actor, action, param = "GameDataActor", "EventTriggerSetGameDataBool", "GameDataName"
            else:
                actor, action, param = "ChallengeSystemActor", "EventExecuteProgressChallengeStep", "ChallengeName"
            step = find_action_event(own, actor, action, param, name)
            if step is None:
                raise KeyError(f"{scene}: step {action} {name} not found")
            flow = ensure_actor_member(flow, actor, "action", action)
            nodes.append({"actor": actor, "action": action, "template": (own, event_params(own, step))})
        return flow, nodes

    def _stub_scene(self, flow: bytes, scene: str, kind: str) -> tuple[bytes, list[str]]:
        """EntryPoint0 of `scene` becomes: [a fade-in, for an arrival scene that starts on the loading fade] then the
        scene's state steps (STUB_EFFECTS) then the end (a one-frame wait when there is nothing else)."""
        from .formats.evfl import ensure_actor_member, event_params, find_action, insert_flow

        folder = self.romfs / "Event" / "EventFlow"
        nodes = []
        if kind == "arrival":
            door = self.codec.decompress(folder / f"{self.TIMELINE_TEMPLATE}.bfevfl.zs")
            flow = ensure_actor_member(flow, "UISystemActor", "action", "EventEventFadeIn")
            nodes.append({"actor": "UISystemActor", "action": "EventEventFadeIn",
                          "template": (door, find_action(door, "UISystemActor", "EventEventFadeIn"))})
        flow, effects = self._scene_effect_nodes(flow, scene, self.STUB_EFFECTS)
        nodes += effects
        if not nodes:
            src = self.codec.decompress(folder / f"{self.STUB_WAIT_TEMPLATE[0]}.bfevfl.zs")
            flow = ensure_actor_member(flow, "GameSystemActor", "action", "EventWait")
            nodes.append({"actor": "GameSystemActor", "action": "EventWait",
                          "template": (src, event_params(src, self.STUB_WAIT_TEMPLATE[1]))})
        for i, node in enumerate(nodes):
            node["next"] = i + 1 if i + 1 < len(nodes) else None
        flow, _ = insert_flow(flow, "EntryPoint0", nodes)
        return flow, [f"EntryPoint0 replaced ({kind}, {len(nodes)} steps)"]

    FIELD_ARRIVE_FLOW = "Dm_SY_BancChangeArrive"
    FIELD_ARRIVE_ENTRY = "Dm_SY_BancChangeArrive_HyruleField"
    FIELD_BGM_TEMPLATE = ("Goto_HyruleCastle", "BgmName", "BGM_HyruleField")

    def _field_arrival_bgm(self, flow: bytes) -> tuple[bytes, list[str]]:
        from .formats.evfl import (ensure_actor_member, entry_event, find_action_event, event_params, insert_flow,
                                   tail_ends)

        src = self.codec.decompress(self.romfs / "Event" / "EventFlow" / f"{self.FIELD_BGM_TEMPLATE[0]}.bfevfl.zs")
        step = find_action_event(src, "SoundSystemActor", "EventTriggerSoundStartSceneBgm", *self.FIELD_BGM_TEMPLATE[1:])
        if step is None:
            raise KeyError(f"{self.FIELD_BGM_TEMPLATE[0]}: field BGM step not found")
        flow = ensure_actor_member(flow, "SoundSystemActor", "action", "EventTriggerSoundStartSceneBgm")
        node = {"actor": "SoundSystemActor", "action": "EventTriggerSoundStartSceneBgm",
                "template": (src, event_params(src, step)), "next": "old"}
        # Again just before the entry's last step: the owl starts it near the end of its scene, and a start at the
        # beginning of the arrival alone stayed silent when the owl is never requested (skip_child_zelda, open
        # forest: multiworld seed 6C2E2ED049) [files; to validate in game]
        tails = tail_ends(flow, entry_event(flow, self.FIELD_ARRIVE_ENTRY))
        if tails and len(tails) == 1:
            flow, _ = insert_flow(flow, None, [dict(node)], before=tails[0])
        flow, _ = insert_flow(flow, self.FIELD_ARRIVE_ENTRY, [dict(node)])
        return flow, [f"{self.FIELD_ARRIVE_ENTRY}: starts {self.FIELD_BGM_TEMPLATE[2]} (start and end)"]

    DEKU_MEETING_FLOW = "Meet_DekuTree"
    DEKU_MEETING_SCENE = "Dm_Kokiri_0075"
    DEKU_MOUTH_FLAG = "KokiriForest_Meet_DekuTree_OpenDekuTreeMouth"

    DEKU_MEETING_ENTRY = "KokiriForest_Meet_DekuTree_MeetDekuTree_01"

    def _skip_deku_meeting(self, flow: bytes) -> tuple[bytes, list[str]]:
        """The meeting's entry now only applies the effects of its scenes (seen flags of Dm_Kokiri_0070 / 0075, the
        mouth Bool, the quest steps) and ends: no player lock, fade, camera or timeline (the trigger zone in front of
        the tree still starts it, but nothing shows)."""
        from .formats.evfl import ensure_actor_member, event_params, find_action_event, insert_flow

        src = self.codec.decompress(self.romfs / "Event" / "EventFlow" / f"{self.DEKU_MEETING_SCENE}.bfevfl.zs")
        setb = find_action_event(src, "GameDataActor", "EventTriggerSetGameDataBool", "GameDataName", self.DEKU_MOUTH_FLAG)
        done = find_action_event(src, "ChallengeSystemActor", "EventExecuteProgressChallengeStep", "ChallengeName",
                                 "Meet_DekuTree")
        goin = find_action_event(src, "ChallengeSystemActor", "EventExecuteProgressChallengeStep", "ChallengeName",
                                 "Get_StoneOfForest")
        if None in (setb, done, goin):
            raise KeyError(f"{self.DEKU_MEETING_SCENE}: effects to copy not found")
        tpl = lambda i: (src, event_params(src, i))
        for actor, action in (("GameDataActor", "EventTriggerSetGameDataBool"),
                              ("ChallengeSystemActor", "EventExecuteProgressChallengeStep")):
            flow = ensure_actor_member(flow, actor, "action", action)
        flag = lambda name, nxt: {"actor": "GameDataActor", "action": "EventTriggerSetGameDataBool",
                                  "template": tpl(setb), "set": {"GameDataName": name}, "next": nxt}
        nodes = [
            flag("HavePlayedEvent.Dm_Kokiri_0070", 1),
            flag(f"HavePlayedEvent.{self.DEKU_MEETING_SCENE}", 2),
            flag(self.DEKU_MOUTH_FLAG, 3),
            {"actor": "ChallengeSystemActor", "action": "EventExecuteProgressChallengeStep", "template": tpl(done),
             "next": 4},
            {"actor": "ChallengeSystemActor", "action": "EventExecuteProgressChallengeStep", "template": tpl(goin),
             "next": None},
        ]
        flow, _ = insert_flow(flow, self.DEKU_MEETING_ENTRY, nodes)
        return flow, [f"{self.DEKU_MEETING_ENTRY}: replaced with the effects of {self.DEKU_MEETING_SCENE}"]

    SCRUB_FLOW = "Enemy_Scrub_Business_Common"
    SCRUB_MSG_PREFIX = "OoTRR_Scrub_"
    # texte des Peste Mojo : la phrase du jeu pour le quart de cœur, dans la langue du fichier,
    # dont le nom en couleur est remplacé par le nom de l'objet (dans la même langue)
    SCRUB_TEMPLATE = "Enemy_Scrub_Business_Heart_01"
    SCRUB_TEXT = ("I've got ", " for you! It's ", " rupees", ". Wanna buy it?")  # secours si le modèle manque

    def _write_messages(self, scrub_items: list[str], out_romfs: Path,
                        pouch_texts: dict[str, bytes] | None = None, way_back: bool = False,
                        navi_texts: dict[str, bytes] | None = None) -> list[str]:
        """Messages des Peste Mojo : un message par objet vendu, dans chaque langue, avec le nom
        de l'objet tel que le jeu l'écrit (ActorMsg/PouchContent.msbt) et le prix (SimpleShop_Price).
        pouch_texts: item texts added to ActorMsg/PouchContent.msbt in every language ({label: text}; the
        multiworld chest actors, `_mw_texts`); navi_texts: same for EventFlowMsg/NaviChat.msbt (`_navi_texts`)."""
        from .formats.msbt import add_messages, read_labels, read_texts, replace_texts, tag
        from .formats.sarc import Sarc

        price = tag(2, 12, bytes.fromhex("100053696d706c6553686f705f5072696365ffff"))
        on, off = tag(0, 3, b"\x00\x00"), tag(0, 3, b"\xff\xff")
        report = []
        words = self.SCRUB_TEXT
        for path in sorted((self.romfs / "Mals").glob("*.sarc.zs")):
            raw = self.codec.decompress(path)
            sarc = Sarc(raw)
            names = sarc.files["ActorMsg/PouchContent.msbt"]
            labels, texts = read_labels(names), read_texts(names)
            event = sarc.files["EventFlowMsg/Enemy_Event.msbt"]
            ev_labels, ev_texts = read_labels(event), read_texts(event)
            template = ev_texts[ev_labels[self.SCRUB_TEMPLATE]] if self.SCRUB_TEMPLATE in ev_labels else None
            new = {}
            for item in scrub_items:
                # nom écrit par le jeu depuis Shop_SelectItemName (posé avant la vente) : un jeton du menu
                # natif y prend le nom de l'objet placé (texte <jeton>_Name redirigé)
                name = self.SHOP_ITEM_NAME_TAG
                start = template.find(on) if template else -1
                end = template.find(off, start + len(on)) if start >= 0 else -1
                if start >= 0 and end > start:
                    # le premier passage en couleur est le nom de l'objet vendu
                    new[f"{self.SCRUB_MSG_PREFIX}{item}"] = template[:start + len(on)] + name + template[end:]
                    continue
                new[f"{self.SCRUB_MSG_PREFIX}{item}"] = (
                    tag(3, 0, b"\x0f\x00\x00") + words[0].encode() + on + name + off + words[1].encode()
                    + on + price + words[2].encode() + off + b"." + tag(5, 0) + words[3].lstrip(".").encode())
            if way_back:
                new.update(self._return_messages(path.name.split(".")[0]))
            if self.skulltula_rewards:
                for key, edits in self._skulltula_texts(path.name.split(".")[0], sarc.files).items():
                    sarc.files[key] = replace_texts(sarc.files[key], edits)
            if self.theater_prizes:
                sarc.files[self.THEATER_FILE] = replace_texts(sarc.files[self.THEATER_FILE], self._theater_text(
                    path.name.split(".")[0], sarc.files[self.THEATER_FILE]))
            if self.hints:
                stones, ganon = self._hint_texts(path.name.split(".")[0], sarc.files[self.GOSSIP_FILE])
                new.update(ganon)
                if stones:
                    sarc.files[self.GOSSIP_FILE] = replace_texts(sarc.files[self.GOSSIP_FILE], stones)
            key = "EventFlowMsg/Enemy_Event.msbt"
            sarc.files[key] = add_messages(sarc.files[key], new)
            if pouch_texts:
                sarc.files["ActorMsg/PouchContent.msbt"] = add_messages(names, pouch_texts)
            if navi_texts:
                sarc.files["EventFlowMsg/NaviChat.msbt"] = add_messages(sarc.files["EventFlowMsg/NaviChat.msbt"],
                                                                        navi_texts)
            data = sarc.to_bytes()
            rel = path.relative_to(self.romfs).as_posix()
            self.restbl.resize_like(rel[:-3], len(raw), len(data))
            dest = out_romfs / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(self.codec.compress(path.name, data))
            report.append(f"{rel}: {len(new)} scrub messages, {len(pouch_texts or {})} item texts")
        return report
    # balise des boutiques : nom de l'objet contenu dans la donnée GameData Shop_SelectItemName
    SHOP_ITEM_NAME_TAG = bytes.fromhex("0e020003001700130053686f705f53656c6563744974656d4e616d65ffff")
    SCRUB_TALK = "Enemy_Scrub_Business_DekuStickPouch_01"  # script « sac de bâtons » commun aux Peste Mojo mélangées
    # Peste Mojo du quart de cœur de la plaine : son script (entrée « Secret ») vend le quart de cœur
    # directement, sans comparer l'article ; (objet, prix) vendu à la place, ou None
    scrub_secret: tuple[str, int] | None = None
    # messages de vente supplémentaires (objets que le module natif peut substituer à un jeton)
    scrub_message_items: list[str] = []
    # article reconnu -> objet vendu (menu natif : l'article de la Peste Mojo doit être un vrai objet,
    # EventScrubBusinessWriteGameDataBancItemName ignore un nom inconnu ; il sert de marque)
    scrub_sold: dict[str, str] = {}

    def _scrub_sales(self, flow: bytes, sales: dict[str, int],
                     progressive: dict[str, list[list[str]]] | None = None) -> tuple[bytes, list[str]]:
        """Peste Mojo : avant les comparaisons d'origine, une question par objet vendu
        (« l'objet à vendre est-il X ? » ; 0 = oui) qui mène à la vente unique de X à son prix."""
        from .formats.evfl import _flowchart_full, _q, _string_at, _header, EVENT_SIZE, find_query, insert_flow
        if progressive and any(item in progressive for item in sales):
            from .formats.evfl import ensure_actor_member
            flow = ensure_actor_member(flow, "PouchSystemActor", "query", "EventQueryIsExistInPouch")
        weapons = set(sales) | {step[0] for chain in (progressive or {}).values() for step in chain}
        if self.scrub_secret:
            weapons.add(self.scrub_secret[0])
        if weapons & set(SMALL_CONTAINERS) or self.mw_scrub_counts:  # _scrub_container_nodes
            from .formats.evfl import ensure_actor_member
            from .keys import ACTION
            flow = ensure_actor_member(flow, "GameDataActor", "query", "EventQueryIsGameDataBool")
            flow = ensure_actor_member(flow, self.POUCH_ACTION[0], "action", self.POUCH_ACTION[1])
            flow = ensure_actor_member(flow, "GameDataActor", "action", ACTION["small"])
        import struct as _st
        if self.scrub_price_entries:  # question « entier GameData » (prix choisi en jeu)
            from .formats.evfl import ensure_actor_member
            flow = ensure_actor_member(flow, "GameDataActor", "query", "EventQueryGameDataIntBranch")

        reloc, _ = _header(flow)
        fc = _flowchart_full(flow)
        compare = sale = None
        for i in range(fc["n_events"]):
            o = fc["events"] + i * EVENT_SIZE
            p = _q(flow, o + 0x10)
            if not p:
                continue
            text = flow[p:p + 0x400]
            if flow[o + 8] == 1 and compare is None and b"" in text:
                pass
        # repères : la question « TempItemName == Obj_Heart_Piece » et l'appel de vente du sac de bâtons
        from .formats.evfl import string_refs
        refs = string_refs(flow)
        def owner(slot):
            best = None
            for i in range(fc["n_events"]):
                p = _q(flow, fc["events"] + i * EVENT_SIZE + 0x10)
                if p and p <= slot and (best is None or p > best[1]):
                    best = (i, p)
            return best[0] if best else None
        for slot in refs.get("Obj_Heart_Piece", []):
            i = owner(slot)
            if i is not None and flow[fc["events"] + i * EVENT_SIZE + 8] == 1:
                compare = i
                break
        for slot in refs.get("Item_StickBag_Medium", []):
            i = owner(slot)
            if i is not None and flow[fc["events"] + i * EVENT_SIZE + 8] == 4:
                sale = i
                break
        ask = (flow, _q(flow, fc["events"] + compare * EVENT_SIZE + 0x10)) if compare is not None else None
        if compare is None or sale is None:
            raise KeyError("repères introuvables dans le script des Peste Mojo")
        from .tools.events import trace
        # étape « Shop_SelectItemName = objet » (nom écrit dans le message de vente)
        set_name = [int(line.split(":", 1)[0]) for line in trace(flow, "SimpleShopRoot_Enemy_Scrub_Business_Pouch")
                    if "EventTriggerSetGameDataString64" in line and "'Shop_SelectItemName'" in line]
        if not set_name:
            raise KeyError("pose de Shop_SelectItemName introuvable dans le script des Peste Mojo")
        set_name = set_name[0]
        report: list[str] = []
        if self.scrub_secret:
            # vente directe du quart de cœur dans l'entrée « Secret » : remplacée par celle de l'objet
            item, price = self.scrub_secret
            direct = [int(line.split(":", 1)[0]) for line in trace(flow, "Secret")
                      if "SimpleShopSub_Scrub_Business_OneTime" in line and "'Obj_Heart_Piece'" in line]
            if len(direct) != 1:
                raise KeyError(f"vente du quart de cœur (entrée Secret) : {len(direct)} candidates")
            secret_nodes = [{"copy_event": set_name, "next": 1, "set": {"Value": item}}]
            secret_nodes += self._scrub_sale_nodes(flow, direct[0], item, int(price), base=1, count=item)
            flow, secret_report = insert_flow(flow, None, secret_nodes, before=direct[0])
            report += secret_report
            fc = _flowchart_full(flow)
            ask = (flow, _q(flow, fc["events"] + compare * EVENT_SIZE + 0x10))
        items = sorted(sales)
        blocks = []
        for item in items:
            sold = self.scrub_sold.get(item, item)
            chain = progressive.get(item) if progressive and item not in self.scrub_sold else None
            if chain:
                block = self._progressive_scrub_block(flow, ask, sale, set_name, item, int(sales[item]), chain)
            else:
                block = [{"actor": "GameDataActor", "query": "EventQueryIsGameDataString64", "template": ask,
                          "set": {"Value": item}, "cases": {}},
                         {"copy_event": set_name, "next": 2, "set": {"Value": sold}}]
                block += self._scrub_sale_nodes(flow, sale, sold, int(sales[item]), base=2, count=item)
            blocks.append(block)
        nodes = []
        for k, block in enumerate(blocks):
            start = len(nodes)
            nxt = start + len(block) if k + 1 < len(blocks) else None
            for node in block:
                node = dict(node)
                if "cases" in node and not node["cases"]:  # question « objet = X ? »
                    node["cases"] = {0: start + 1, 1: nxt if nxt is not None else "old"}
                elif "cases" in node:
                    node["cases"] = {v: start + t for v, t in node["cases"].items()}
                elif node.get("next") is not None:
                    node["next"] = start + node["next"]
                nodes.append(node)
        flow, sale_report = insert_flow(flow, None, nodes, before=compare)
        return flow, report + sale_report

    def _progressive_scrub_block(self, flow: bytes, item_query: tuple[bytes, int], sale: int, set_name: int,
                                 item: str, price: int, steps: list[list[str]]) -> list[dict]:
        from .formats.evfl import find_query

        actor, query = "PouchSystemActor", "EventQueryIsExistInPouch"
        template = self.codec.decompress(self.romfs / "Event" / "EventFlow" / f"{self.DAMPE_FLOW}.bfevfl.zs")
        pouch_query = find_query(template, actor, query)
        if pouch_query is None:
            raise KeyError(f"{self.DAMPE_FLOW}: no {query} to copy")
        block = [{"actor": "GameDataActor", "query": "EventQueryIsGameDataString64", "template": item_query,
                  "set": {"Value": item}, "cases": {}}]
        has_weapon = steps[0][1].startswith("Weapon_") and steps[0][1] != steps[0][0]
        weapon_query = None
        if has_weapon:
            weapon_query = len(block)
            block.append({"actor": actor, "query": query, "template": (template, pouch_query),
                          "set": {"Actor": steps[0][1]}, "cases": {}})

        checks = []
        for owned in range(len(steps) - 1, -1, -1):
            checks.append(len(block))
            block.append({"actor": actor, "query": query, "template": (template, pouch_query),
                          "set": {"Actor": steps[owned][1]}, "cases": {}})

        outcomes = {}
        for step, (name, _pouch) in enumerate(steps):
            outcomes[step] = len(block)
            block.append({"copy_event": set_name, "next": len(block) + 1, "set": {"Value": name}})
            sale_start = len(block)
            block += self._scrub_sale_nodes(flow, sale, name, price, base=sale_start, count=item)

        for position, owned in enumerate(range(len(steps) - 1, -1, -1)):
            next_check = checks[position + 1] if position + 1 < len(checks) else outcomes[0]
            block[checks[position]]["cases"] = {
                0: outcomes[min(owned + 1, len(steps) - 1)],
                1: next_check,
            }
        if weapon_query is not None:
            block[weapon_query]["cases"] = {0: checks[0], 1: outcomes[0]}
        return block

    # prix des Peste Mojo choisi en jeu : {jeton: entier GameData (prix / 5)} (menu natif) ; sans lui,
    # prix fixe
    scrub_price_entries: dict[str, tuple[str, str]] | None = None  # {jeton: (dizaines, unités) de prix / 5}
    PRICE_LEVELS = 20  # 0 à 95 rubis par pas de 5
    INT_BRANCH_TEMPLATE = "Minigame_CatchCucco"  # EventQueryGameDataIntBranch avec un nom fixe

    def _scrub_sale_nodes(self, flow: bytes, sale: int, sold: str, price: int, base: int,
                          count: str | None = None) -> list[dict]:
        """Vente unique de `sold` (étapes relatives : la première a l'indice `base`). Prix choisi en jeu :
        valeur = prix / 5 (0 à 19), lue en deux questions (dizaines, unités : une question ne gère que 16
        cas), puis une vente par prix (5 x valeur)."""
        message = f"EventFlowMsg/Enemy_Event:{self.SCRUB_MSG_PREFIX}{sold}"
        entry = (self.scrub_price_entries or {}).get(sold)
        if not entry:
            nodes = [{"copy_event": sale, "next": None, "set": {"ActorName": sold, "Price": price, "SellerMessageId": message}}]
            return nodes + self._scrub_container_nodes(nodes, sold, base, count)
        from .formats.evfl import find_query
        template = self.codec.decompress(self.romfs / "Event" / "EventFlow" / f"{self.INT_BRANCH_TEMPLATE}.bfevfl.zs")
        branch = (template, find_query(template, "GameDataActor", "EventQueryGameDataIntBranch"))
        tens_entry, units_entry = entry
        groups = (self.PRICE_LEVELS - 1) // self.BRANCH_BASE + 1
        first_sale = base + 1 + groups
        nodes = [{"actor": "GameDataActor", "query": "EventQueryGameDataIntBranch", "template": branch,
                  "set": {"GameDataName": tens_entry}, "cases": {t: base + 1 + t for t in range(groups)}}]
        for t in range(groups):
            cases = {u: first_sale + t * self.BRANCH_BASE + u for u in range(self.BRANCH_BASE)
                     if t * self.BRANCH_BASE + u < self.PRICE_LEVELS}
            nodes.append({"actor": "GameDataActor", "query": "EventQueryGameDataIntBranch", "template": branch,
                          "set": {"GameDataName": units_entry}, "cases": cases})
        for v in range(self.PRICE_LEVELS):
            nodes.append({"copy_event": sale, "next": None,
                          "set": {"ActorName": sold, "Price": 5 * v, "SellerMessageId": message}})
        return nodes + self._scrub_container_nodes(nodes, sold, base, count)

    # A bow or slingshot sold by a scrub: the sale (Dm_SY_GetInEvent:GetInEvent_NotTurn_2DShop) adds the weapon
    # alone, as the other scripts (SMALL_CONTAINERS); seen in game 2026-11-29 (Lost Woods scrub, bow, no quiver).
    # After the sale: ScrubBusiness_BuySuccess (true on a purchase, false on "no" or too few rupees, set by
    # SimpleShopSub_Scrub_Business_OneTime) -> add the small container.
    SCRUB_BOUGHT_FLAG = "ScrubBusiness_BuySuccess"

    def _scrub_container_nodes(self, nodes: list[dict], sold: str, base: int, count: str | None = None) -> list[dict]:
        """Nodes after the sale nodes of `nodes` (their "next" set here), on a purchase: + 1 to the Int counting the
        sales of the scrubs' item `count` (Archipelago, `mw_scrub_counts`), then the weapon's small container."""
        from .formats.evfl import event_params, find_action, find_query
        from .keys import ACTION, ACTION_TEMPLATE_FLOW, ACTION_TEMPLATE_STEP

        container = SMALL_CONTAINERS.get(sold)
        counter = self.mw_scrub_counts.get(count) if count else None
        if not container and not counter:
            return []
        folder = self.romfs / "Event" / "EventFlow"
        door = self.codec.decompress(folder / "DoorOfTime.bfevfl.zs")
        pouch = self.codec.decompress(folder / f"{self.POUCH_TEMPLATE}.bfevfl.zs")
        check = base + len(nodes)
        for node in nodes:
            if "copy_event" in node:
                node["next"] = check
        out = [{"actor": "GameDataActor", "query": "EventQueryIsGameDataBool",
                "template": (door, find_query(door, "GameDataActor", "EventQueryIsGameDataBool")),
                "set": {"GameDataName": self.SCRUB_BOUGHT_FLAG}, "cases": {0: check + 1}}]
        if counter:
            actions = self.codec.decompress(folder / f"{ACTION_TEMPLATE_FLOW}.bfevfl.zs")
            out.append({"actor": "GameDataActor", "action": ACTION["small"],
                        "template": (actions, event_params(actions, ACTION_TEMPLATE_STEP["small"])),
                        "set": {"GameDataName": counter}, "next": check + 2 if container else None})
        if container:
            out.append({"actor": self.POUCH_ACTION[0], "action": self.POUCH_ACTION[1],
                        "template": (pouch, find_action(pouch, *self.POUCH_ACTION)), "set": {"Actor": container},
                        "next": None})
        return out

    def _guard_fairy_ocarina(self, flow: bytes) -> tuple[bytes, list[str]]:
        from .formats.evfl import ensure_actor_member, find_action_event, find_query, insert_flow

        _, item, flag = self.OCARINA_GUARD
        idx = find_action_event(flow, *self.POUCH_ACTION, "Actor", item)
        gd, query = "GameDataActor", "EventQueryIsGameDataBool"
        flow = ensure_actor_member(flow, gd, "query", query)
        template = self.codec.decompress(self.romfs / "Event" / "EventFlow" / "DoorOfTime.bfevfl.zs")
        ask = (template, find_query(template, gd, query))
        if idx is None or ask[1] is None:
            raise KeyError("don de l'Ocarina des fées introuvable")
        # la question doit exister dans ce fichier : sinon, pas de garde (rapport)
        try:
            return insert_flow(flow, None, [{"actor": gd, "query": query, "template": ask, "set": {"GameDataName": flag},
                                             "cases": {0: "after", 1: "old"}}], before=idx)  # 0 = oui (déjà l'Ocarina du Temps) : pas de don
        except KeyError as exc:
            return flow, [f"garde de l'ocarina impossible : {exc}"]

    # chants : Dm_SY_Ocarina donne chaque chant par sa propre action (choisie selon la mélodie de la scène).
    # song_gives = {chant d'origine: objet ou jeton donné à la place}. Seule l'action de don change : le nom
    # de la Berceuse sert aussi à tester si Link la connaît (EventQueryCheckIsGet).
    SONG_FLOW = "Dm_SY_Ocarina"
    song_gives: dict[str, str] | None = None
    # song locations holding an item of a progressive chain (patch.progressive_songs): {vanilla song: steps}; the
    # gift in Dm_SY_Ocarina and the scene's window get the questions of the progressive gifts (_progressive_gift)
    song_progressive: dict[str, list] = {}
    # each song scene also calls GetPouchContent:GetPouchContentByActorName with its own song, which really adds
    # it (Malon gave Epona's Song on top of the seed's song). The PC mod turns that call into
    # DisplayGetByActorName (same get window, no gift) naming the seed's item. The native menu blocks that
    # add in the module instead, so it leaves the scenes alone (song_scene_display = False).
    SONG_SCENES = SONG_SCENES  # world.SONG_SCENES
    SCENE_GET = ("GetPouchContent", "GetPouchContentByActorName", "DisplayGetByActorName")
    song_scene_display = True

    def _song_scene_flows(self) -> dict[str, tuple[str, str]]:
        """{scene flow: (vanilla song, item given instead)} for the scenes whose song changes."""
        if not self.song_gives or not self.song_scene_display:
            return {}
        return {self.SONG_SCENES[song]: (song, item) for song, item in self.song_gives.items()
                if song in self.SONG_SCENES}

    def _song_scene_get(self, flow: bytes, song: str, item: str) -> tuple[bytes, list[str]]:
        from .formats.evfl import find_subflow_events, retarget_subflows

        src, entry, display = self.SCENE_GET
        found = find_subflow_events(flow, src, entry, "ActorName", song)
        if not found:
            raise KeyError(f"{src}:{entry} of {song} not found")
        flow = retarget_subflows(flow, [(i, display, {"ActorName": item}) for i in found])
        report = [f"{song}: {len(found)} scene gift(s) -> {display} {item}"]
        steps = self.song_progressive.get(song)
        if steps:  # the window names the step Link gets (the bag of a weapon is added by Dm_SY_Ocarina)
            flow, r = self._progressive_gift(flow, [[i, "ActorName", item, steps] for i in found], containers=False)
            report += r
        return flow, report

    def _song_gives(self, flow: bytes) -> tuple[bytes, list[str]]:
        from .formats.evfl import _flowchart_full, find_action_event, insert_flow

        report = []
        found = {}
        for song in self.song_gives:
            idx = find_action_event(flow, *self.POUCH_ACTION, "Actor", song)
            if idx is None:
                raise KeyError(f"{self.SONG_FLOW} : don de {song} introuvable")
            found[song] = idx
        progressive = []
        for song, idx in found.items():  # copie de l'action avec l'autre objet, l'originale est sautée
            copy_at = _flowchart_full(flow)["n_events"]  # insert_flow appends the copy
            flow, r = insert_flow(flow, None, [{"copy_event": idx, "set": {"Actor": self.song_gives[song]},
                                                "next": "after"}], before=idx)
            report += r
            if self.song_progressive.get(song):
                progressive.append([copy_at, "Actor", self.song_gives[song], self.song_progressive[song]])
        if progressive:
            flow, r = self._progressive_gift(flow, progressive)
            report += r
        return flow, report

    # fast_songs (PC-built mod): the parent script's step that plays a song scene (EventTransition Dm_MelodyGet_*) is
    # replaced with: a fade-in (as _skip_timelines: when FadeInTypeEventEnd != 2), the seed's item added to the pouch,
    # then HavePlayedEvent.<scene> and the scene's own flags that the rest of the game reads. No lesson, no text.
    # {vanilla song: (parent script, scene, Bool flags set to true, Sheik leaves)}. Not here: Requiem (Desert Colossus
    # map actor EventRequestActor), Song of Time (moat scene, also gives the Ocarina of Time), Lullaby (not asked for).
    # Sun's Song: the step replaced plays the introduction at the tombstone; the lesson scenes after it are not reached
    # (FAST_SONGS_END), and the flag of the lesson that tracks the location (world.SONG_SCENES) is set here. The scenes' AllSage light-arrow branches (MelodyOfShine / MelodyOfSpirit) are left to the
    # Temple of Time trigger. Not copied: Bolero's IsGet.Item_Melody_FireBolero (the add sets the given item's flag),
    # the windmill's IsHighSpeed (After_GetStormSong clears it again), SageOfWater:Dm_MelodyGet_WaterAfter (Navi's
    # talk), AllSage_MeetSheikCount + 1 (picks the lines of the Sheik scenes skipped here).
    # Found in game (Longshot, 2026-11-28, Saria and Sheik in Sacred Forest Meadow):
    # - The flags come last: the maps read HavePlayedEvent.<scene> live to delete the actor that requested this event
    #   and to change the NPC's schedule; set first, the event lost its requester and froze.
    # - The gift is a bare pouch add (POUCH_ACTION, as at the start and at the moat): Saria's Piece of Heart arrived.
    #   Every gift with a get window froze Link in these area-requested events: Dm_SY_GetInEvent:
    #   GetInEvent_NotTurn_NotNpc (Skull Kid's, item held up), GetPouchContent:GetPouchContentByActorName (the song
    #   scenes' own) and GetPouchContent's steps inline: probe flags put the freeze inside GetPouchContent:OpenGetWindow,
    #   with or without the fade-out before it, with GetPouchContent in the event's RSDB SubFlowList and SystemTextNPC
    #   declared. Cause unknown.
    # - A call to another script (AllSage:MeetSheik_And_Gone) crashed the game at Sheik's (FATAL: indirect call to an
    #   address with no function, as the pickup script's GetPouchContent call, see GAME_KNOWLEDGE): its two steps are
    #   written here instead (AllSage_AwakeSage_Fire_Or_Forest -> AllSage_MeetSheik_And_Gone).
    FAST_SONGS = {
        "Item_Melody_SariaSong": ("SacredForestMeadow", "Dm_MelodyGet_Saria", (), False),
        "Item_Melody_SunSong": ("GimmickFlow_RoyalFamilyTomb", "Dm_MelodyGet_Sun",
                                ("HavePlayedEvent.Dm_MelodyGet_Sun_03",), False),
        "Item_Melody_ForestMinuet": ("SageOfForest", "Dm_MelodyGet_Forest", (), True),
        "Item_Melody_FireBolero": ("SageOfFire", "Dm_MelodyGet_Fire", (), True),
        "Item_Melody_WaterSerenade": ("SageOfWater", "Dm_MelodyGet_Water", (), True),
        "Item_Melody_ShadowNocturne": ("Dm_SY_BancChangeArrive", "Dm_MelodyGet_Shadow", (), False),
        "Item_Melody_LightPrelude": ("AllSage", "Dm_MelodyGet_Shine", ("Market_Adult_GetLightPrelude",), False),
        "Item_Melody_StormSong": ("Npc_Hylia_009_Adult", "Dm_MelodyGet_Storm",
                                  ("Npc_Hylia_009_Adult_IsStormSongPlayed",
                                   "KakarikoVillage_Npc_Hylia_009_OcarinaStormSong_PlayedFront"), False),
        "Item_Melody_EponaSong": ("SubEvent_GetEponaSong", "Dm_MelodyGet_Epona", ("Forbid_MelodyGet_Epona",), False),
    }
    FAST_SONGS_END = {"Item_Melody_SunSong": 4}  # script event to go on with (the autosave) instead of the next one
    FAST_SHEIK_GONE = ("AllSage_AwakeSage_Fire_Or_Forest", "AllSage_MeetSheik_And_Gone")

    fast_songs: dict[str, str] = {}  # {vanilla song: item given at its location} (patch "fast_songs")

    # Requiem of Spirit: no script plays its scene. A map actor of Desert Colossus (EventRequestActor, module
    # DesertColossus_Common_665d: while Link is in Area_3baa and the scene has not played; the module sets the
    # SageOfSpirit quest to Step05 when the event ends) requests the timeline Dm_MelodyGet_Spilit itself. With
    # fast_songs it requests the mod's event instead (world.REQUIEM_REQUESTS), built as the way back (_write_navi_return):
    # new EventSetting / GameAnalyzedEventInfo rows copied from FAST_REQUIEM_ROW, on the first entry point of a renamed
    # copy of FAST_REQUIEM_TEMPLATE, which gives the item, then sets the scene's flag and Sheik's departure.
    # **[game]** (Longshot, 2026-11-29): works, Requiem received, Link free. On the way (probe flags): the map actor
    # requests a new row fine (the way back's own Colossus row asked its question there). Not run at all: a copy of
    # Market_Child_Field_ChildToAdult (entry named after the script); the scene's own (timeline) row turned into a
    # flowchart event (event began, Link held, nothing ran); this copy on entry FaroreWind with the row's SubFlowList
    # emptied. Run: entry Stop, row kept as its template (SubFlowList NaviEventCommon). Which of the two mattered is
    # not known: keep both.
    FAST_REQUIEM = ("Item_Melody_SpiritRequiem", "Dm_MelodyGet_Spilit", "OoTRR_FastRequiem")
    FAST_REQUIEM_TEMPLATE = "WarpEvent"  # script, as the way back (RETURN_BASE)
    FAST_REQUIEM_ENTRY = "Stop"  # the entry point the way back uses outside (asked in Desert Colossus, works)
    FAST_REQUIEM_ROW = "NaviTips_Gauntlet_00"  # RSDB rows copied, as the way back (RETURN_ROW)

    def _fast_requiem(self, out_romfs: Path) -> tuple[dict[str, dict[str, dict]], list[str]]:
        from .formats.evfl import ensure_actor_member, find_action, find_query, insert_flow, rename_flow

        song, scene, event = self.FAST_REQUIEM
        item = (self.fast_songs or {}).get(song)
        if not item:
            return {}, []
        folder = self.romfs / "Event" / "EventFlow"
        load = lambda n: self.codec.decompress(folder / f"{n}.bfevfl.zs")
        raw, door, pouch = load(self.FAST_REQUIEM_TEMPLATE), load(self.TIMELINE_TEMPLATE), load(self.POUCH_TEMPLATE)
        gd = "GameDataActor"
        from .formats.evfl import _dic_names, _flowchart_full
        entry = self.FAST_REQUIEM_ENTRY
        if entry not in _dic_names(raw, _flowchart_full(raw)["entry_dic"]):
            raise KeyError(f"{self.FAST_REQUIEM_TEMPLATE}: no entry {entry}")
        flow = rename_flow(raw, self.FAST_REQUIEM_TEMPLATE, event)
        flow = ensure_actor_member(flow, self.POUCH_ACTION[0], "action", self.POUCH_ACTION[1])
        setb = (door, find_action(door, gd, "EventTriggerSetGameDataBool"))
        ask = (door, find_query(door, gd, "EventQueryIsGameDataBool"))
        # Link joins first, as in the area-requested events that work (Saria's): without it the HUD went away but
        # nothing ran and Link could walk out [game, 2026-11-29]
        meadow = load("SacredForestMeadow")
        flow = ensure_actor_member(flow, "Player_Event", "action", "EventTriggerParticipateEvent")
        flow, navi = self._fast_navi_node(flow, song)
        nodes = [{"actor": "Player_Event", "action": "EventTriggerParticipateEvent",
                  "template": (meadow, find_action(meadow, "Player_Event", "EventTriggerParticipateEvent")), "next": 1},
                 {"actor": self.POUCH_ACTION[0], "action": self.POUCH_ACTION[1],
                  "template": (pouch, find_action(pouch, *self.POUCH_ACTION)), "set": {"Actor": item}, "next": 2},
                 dict(navi, next=3),
                 {"actor": gd, "action": "EventTriggerSetGameDataBool", "template": setb,
                  "set": {"GameDataName": f"HavePlayedEvent.{scene}", "Value": 1}, "next": 4},
                 {"actor": gd, "query": "EventQueryIsGameDataBool", "template": ask,
                  "set": {"GameDataName": self.FAST_SHEIK_GONE[0]}, "cases": {0: 5, 1: None}},
                 {"actor": gd, "action": "EventTriggerSetGameDataBool", "template": setb,
                  "set": {"GameDataName": self.FAST_SHEIK_GONE[1], "Value": 1}, "next": None}]
        new, _ = insert_flow(flow, entry, nodes)
        src_rel = f"Event/EventFlow/{self.FAST_REQUIEM_TEMPLATE}.bfevfl"
        rel = f"Event/EventFlow/{event}.bfevfl"
        self.restbl.set(rel, self.restbl.get(src_rel) + max(0, len(new) - len(raw)))
        dest = out_romfs / (rel + ".zs")
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(self.codec.compress(dest.name, new))
        rows = {"EventSetting": {event: {"__new": True, "__copy_from": self.FAST_REQUIEM_ROW, "EntryPointName": entry,
                                         "FlowchartFileName": f"Work/Event/EventFlow/{event}.evfc"}},
                "GameAnalyzedEventInfo": {event: {"__new": True, "__copy_from": self.FAST_REQUIEM_ROW}}}
        return rows, [f"{event}.bfevfl: Requiem's location gives {item} (copy of {self.FAST_REQUIEM_TEMPLATE})"]

    # Navi says what the fast gift gave (no get window works in these events): one balloon per check, asked for by
    # Npc_Navi.EventNaviRequestBallonMessage {Index} (template FAST_NAVI_TEMPLATE) right after the gift. The balloons
    # are built as the multiworld ones (_write_navi_balloons), numbered from the bottom of the free numbers
    # (mw_navi.NUMBERS, whose multiworld balloons start from the top). Text in English, as the multiworld's.
    FAST_NAVI_TEMPLATE = ("DisplayShop", "Npc_Navi", "EventNaviRequestBallonMessage")
    FAST_MOAT_KEY = "moat"

    def _balloon_key(self, prefix: str, item: str) -> str:
        """Key of the fast balloon that says what Link got from a gift ("gift") or a shuffled object ("pot"). Another
        player's item (multiworld, `mw_remote`): one balloon per owner and item ("You found Bob's Hookshot!"), whatever
        the location: with shuffled pots, hundreds of locations may hold the others' items, more than the free
        balloon numbers."""
        spec = self.mw_remote.get(item)
        if spec is not None:
            return f"mw:{spec['owner']}\t{spec['item']}"
        return f"{prefix}:{item}"

    def _fast_balloons(self) -> dict[str, tuple[int, tuple[str, ...]]]:
        """{song or FAST_MOAT_KEY: (balloon number, items named)} for every fast gift of this mod."""
        from .mw_navi import NUMBERS
        fast = self.fast_songs or {}
        keys = [s for s in sorted(fast) if s in self.FAST_SONGS or s == self.FAST_REQUIEM[0]]
        gifts = {s: (fast[s],) for s in keys}
        if self._fast_moat_on():
            gifts[self.FAST_MOAT_KEY] = tuple(self.moat_items)
        if self.saria_balloon:
            gifts[self.SARIA_KEY] = (self.saria_balloon,)
        for entries in self.gift_progressive.values():  # scene gifts given silently (_progressive_gift)
            for _, _, old, steps in entries:
                if self._silent_gift(old, steps):
                    for step in steps:
                        gifts.setdefault(self._balloon_key("gift", step[0]), (step[0],))
        for item in self._pot_steps():
            gifts.setdefault(self._balloon_key("pot", item), (item,))  # Navi names what Link takes from a shuffled object
        gifts.update(boss_rooms.balloons(self, self.boss_rooms))  # a boss met behind another door: no scene
        if self.reward_skip:
            gifts.update({f"boss:{boss}": (self.boss_rewards[boss],) for boss in self.REWARD_SCENES})
        numbers = list(reversed(NUMBERS))
        return {key: (numbers[i], items) for i, (key, items) in enumerate(sorted(gifts.items()))}

    def _pot_chain(self, item: str) -> list:
        """Steps [(item, pouch name)] of a pickup tracked one by one that gives `item` (a progressive chain's last
        step: the step Link gets next, by his level)."""
        return next((c for c in self.ground_chains if c[-1][0] == item), [[item, item]])

    def _pot_steps(self) -> list[str]:
        """Every item Link can get from a shuffled object (a progressive chain: each of its steps)."""
        steps: set[str] = set(self.pot_generic.values())
        for pickup, (item, _) in self.pot_own.items():
            if pickup in self.mw_pickups:  # another player's item: its own balloon (_fast_navi_texts)
                steps.add(self.mw_pickups[pickup])
                continue
            steps.update(step[0] for step in self._pot_chain(item))
        return sorted(steps)

    def _fast_navi_node(self, flow: bytes, key: str) -> tuple[bytes, dict]:
        from .formats.evfl import ensure_actor_member, find_action
        src_flow, actor, action = self.FAST_NAVI_TEMPLATE
        src = self.codec.decompress(self.romfs / "Event" / "EventFlow" / f"{src_flow}.bfevfl.zs")
        template = find_action(src, actor, action)
        if template is None:
            raise KeyError(f"{src_flow}: no {actor}.{action}")
        flow = ensure_actor_member(flow, actor, "action", action)
        return flow, {"actor": actor, "action": action, "template": (src, template),
                      "set": {"Index": self._fast_balloons()[key][0]}}

    def _fast_navi_texts(self) -> dict[str, bytes]:
        from .formats.msbt import tag
        from .mw_log import labeller
        from .mw_navi import LINE
        label, on, off = labeller(self.romfs), tag(0, 3, b"\x00\x00"), tag(0, 3, b"\xff\xff")
        out = {}
        for number, items in self._fast_balloons().values():
            if len(items) == 1 and items[0] in self.mw_remote:  # another player's item (multiworld)
                spec = self.mw_remote[items[0]]
                owner = self.MW_TEXT_FORBIDDEN.sub("", spec["owner"]).strip() or "another player"
                name = self.MW_TEXT_FORBIDDEN.sub("", label(spec["item"])) or "an item"
                plain = f"You found {owner}'s {name}!"
                body = f"{owner}'s ".encode() + on + name.encode() + off
                gap = b" " if len(plain) <= LINE else b"\n"
                out[self._navi_label(number)] = b"You found" + gap + body + b"!"
                continue
            names = [self.MW_TEXT_FORBIDDEN.sub("", label(i)) or "an item" for i in items]
            plain = "You got " + " and ".join(names) + "!"
            body = b" and ".join(on + n.encode() + off for n in names)
            gap = b" " if len(plain) <= LINE else b"\n"
            out[self._navi_label(number)] = b"You got" + gap + body + b"!"
        return out

    def _fast_song_flows(self) -> dict[str, list[tuple[str, str]]]:
        """{parent script: [(vanilla song, item)]} for the fast_songs this mod handles."""
        out: dict[str, list[tuple[str, str]]] = {}
        for song, item in sorted((self.fast_songs or {}).items()):
            if song in self.FAST_SONGS:
                out.setdefault(self.FAST_SONGS[song][0], []).append((song, item))
        return out

    def _fast_songs(self, flow: bytes, songs: list[tuple[str, str]]) -> tuple[bytes, list[str]]:
        from .formats.evfl import (_flowchart_full, ensure_actor_member, find_action, find_action_events, find_query,
                                   insert_flow)
        from .tools.events import event_line

        folder = self.romfs / "Event" / "EventFlow"
        load = lambda n: self.codec.decompress(folder / f"{n}.bfevfl.zs")
        door, pouch = load(self.TIMELINE_TEMPLATE), load(self.POUCH_TEMPLATE)
        gd = "GameDataActor"
        templates = {"set": (door, find_action(door, gd, "EventTriggerSetGameDataBool")),
                     "ask": (door, find_query(door, gd, "EventQueryIsGameDataBool")),
                     "fade": (door, find_action(door, "UISystemActor", "EventEventFadeIn")),
                     "gift": (pouch, find_action(pouch, *self.POUCH_ACTION))}
        if None in [t[1] for t in templates.values()]:
            raise KeyError("fast_songs: template steps not found")
        report = []
        for song, item in songs:
            _, scene, flags, gone = self.FAST_SONGS[song]
            steps = find_action_events(flow, *self.TIMELINE_TRANSITION, scene)
            if not steps:
                raise KeyError(f"fast_songs: step of {scene} not found")
            flow = ensure_actor_member(flow, gd, "action", "EventTriggerSetGameDataBool")
            flow = ensure_actor_member(flow, self.POUCH_ACTION[0], "action", self.POUCH_ACTION[1])
            if gone:
                flow = ensure_actor_member(flow, gd, "query", "EventQueryIsGameDataBool")
            for step in steps:
                fade = "'FadeInTypeEventEnd': '2'" not in event_line(flow, step)[0]
                if fade:
                    flow = ensure_actor_member(flow, "UISystemActor", "action", "EventEventFadeIn")
                nodes = []
                if fade:
                    nodes.append({"actor": "UISystemActor", "action": "EventEventFadeIn", "template": templates["fade"]})
                gift_at = _flowchart_full(flow)["n_events"] + len(nodes)  # insert_flow appends the nodes in order
                nodes.append({"actor": self.POUCH_ACTION[0], "action": self.POUCH_ACTION[1],
                              "template": templates["gift"], "set": {"Actor": item}})
                flow, navi = self._fast_navi_node(flow, song)
                nodes.append(navi)
                nodes += [{"actor": gd, "action": "EventTriggerSetGameDataBool", "template": templates["set"],
                           "set": {"GameDataName": f, "Value": 1}} for f in (f"HavePlayedEvent.{scene}",) + tuple(flags)]
                for k, node in enumerate(nodes):
                    node["next"] = k + 1
                if gone:
                    at = len(nodes)
                    nodes += [{"actor": gd, "query": "EventQueryIsGameDataBool", "template": templates["ask"],
                               "set": {"GameDataName": self.FAST_SHEIK_GONE[0]}, "cases": {0: at + 1, 1: "after"}},
                              {"actor": gd, "action": "EventTriggerSetGameDataBool", "template": templates["set"],
                               "set": {"GameDataName": self.FAST_SHEIK_GONE[1], "Value": 1}}]
                nodes[-1]["next"] = {"event": self.FAST_SONGS_END[song]} if song in self.FAST_SONGS_END else "after"
                flow, _ = insert_flow(flow, f"FastSong_{scene}", nodes, before=step)
                report.append(f"{scene}: step {step} -> {item} given directly"
                              f"{' (+ fade-in)' if fade else ''}")
                chain = self.song_progressive.get(song)
                if chain:
                    flow, r = self._progressive_gift(flow, [[gift_at, "Actor", item, chain]])
                    report += r
        return flow, report

    # menu natif : point d'apparition choisi en jeu ; l'introduction lit deux entiers GameData
    # `spawn_branch_entry` = (dizaines, unités) de k (0 = rien, k = téléportation vers spawn_branch[k - 1]).
    # Une question EventQueryGameDataIntBranch ne gère que 16 cas : avec 34, la valeur 22 a mené au cas 15
    # (constaté en jeu) ; deux questions de 10 cas au plus.
    spawn_branch: list[tuple[str, str]] | None = None
    spawn_branch_entry = ("OoTRR.SpawnTens", "OoTRR.SpawnUnits")
    BRANCH_BASE = 10

    def _spawn_nodes(self, flow: bytes) -> tuple[bytes, list[dict]]:
        from .formats.evfl import ensure_actor_member, find_action, find_query

        flow = ensure_actor_member(flow, "GameDataActor", "query", "EventQueryGameDataIntBranch")
        flow = ensure_actor_member(flow, *self.WARP_ACTION[:1], "action", self.WARP_ACTION[1])
        branch_src = self.codec.decompress(self.romfs / "Event" / "EventFlow" / f"{self.INT_BRANCH_TEMPLATE}.bfevfl.zs")
        warp_src = self.codec.decompress(self.romfs / "Event" / "EventFlow" / f"{self.WARP_TEMPLATE}.bfevfl.zs")
        branch = (branch_src, find_query(branch_src, "GameDataActor", "EventQueryGameDataIntBranch"))
        warp = (warp_src, find_action(warp_src, *self.WARP_ACTION))
        if branch[1] is None or warp[1] is None:
            raise KeyError("modèles introuvables pour le point d'apparition")
        tens_entry, units_entry = self.spawn_branch_entry
        base = self.BRANCH_BASE
        n = len(self.spawn_branch)
        groups = n // base + 1  # dizaines 0 .. n // base
        if groups > 16:
            raise ValueError("trop de points d'apparition pour deux questions")
        # nœud 0 : dizaines -> nœud 1 + t ; nœuds 1..groups : unités -> téléportations
        nodes = [{"actor": "GameDataActor", "query": "EventQueryGameDataIntBranch", "template": branch,
                  "set": {"GameDataName": tens_entry}, "cases": {t: 1 + t for t in range(groups)}}]
        warp_index = {}
        first_warp = 1 + groups
        for k in range(1, n + 1):
            warp_index[k] = first_warp + k - 1
        for t in range(groups):
            cases = {}
            for u in range(base):
                k = t * base + u
                if k == 0:
                    cases[u] = "old"
                elif k <= n:
                    cases[u] = warp_index[k]
            nodes.append({"actor": "GameDataActor", "query": "EventQueryGameDataIntBranch", "template": branch,
                          "set": {"GameDataName": units_entry}, "cases": cases})
        for banc, pos in self.spawn_branch:
            nodes.append({"actor": self.WARP_ACTION[0], "action": self.WARP_ACTION[1], "template": warp,
                          "set": {"NextBanc": banc, "NextStartPos": pos, "BootEventName": ""}, "next": "old"})
        return flow, nodes

    # changement d'époque : la sous-séquence équipe l'épée Kokiri même si Link ne l'a pas (épée mélangée,
    # pas encore trouvée) ; sans l'épée en poche, l'arme de l'autre époque reste vide
    ERA_FLOW = "ReplaceEquipmentForEraChange"

    def _guard_era_sword(self, flow: bytes) -> tuple[bytes, list[str]]:
        from .formats.evfl import find_action_event, find_query, insert_flow

        idx = find_action_event(flow, "GameDataActor", "EventTriggerSetGameDataString64", "Value", "Weapon_Sword_Kokiri")
        ask = (flow, find_query(flow, "PouchSystemActor", "EventQueryIsExistInPouch"))
        if idx is None or ask[1] is None:
            raise KeyError(f"{self.ERA_FLOW} : étape de l'épée Kokiri introuvable")
        new, report = insert_flow(flow, None, [{"actor": "PouchSystemActor", "query": "EventQueryIsExistInPouch",
                                                # « set » n'écrit que des textes : Num (entier, 1) reste celui du
                                                # modèle ; 0 = oui (épée en poche) -> l'étape qui l'équipe
                                                "template": ask, "set": {"Actor": "Weapon_Sword_Kokiri"},
                                                "cases": {0: "old", 1: "after"}}], before=idx)
        return new, report + [f"{self.ERA_FLOW}: épée Kokiri équipée seulement si possédée"]

    # First change to adulthood: the Door of Time script (its step that adds the Master Sword) may be skipped; the sword
    # was equipped but not in the pouch, and lost as soon as Link changed swords (save read 2026-11-24:
    # IsGet.Weapon_Sword_Master false as adult). Given here when Link, child, has none. The adult's map flag
    # (world.ADULT_MAP_FLAG) and the one that lets night come (world.NIGHT_FLAG, at every change of age) are set here
    # too, for the saves made before they were start flags. world.ADULT_TIME_FREEZE_FLAG is cleared at every change of
    # age, for the saves where Sheik's scene already set it.
    def _give_master_sword(self, flow: bytes) -> tuple[bytes, list[str]]:
        from .formats.evfl import ensure_actor_member, find_action, find_query, insert_flow

        template = self.codec.decompress(self.romfs / "Event" / "EventFlow" / f"{self.POUCH_TEMPLATE}.bfevfl.zs")
        flow = ensure_actor_member(flow, self.POUCH_ACTION[0], "action", self.POUCH_ACTION[1])
        ask = (flow, find_query(flow, "PouchSystemActor", "EventQueryIsExistInPouch"))
        src = self.codec.decompress(self.romfs / "Event" / "EventFlow" / f"{self.TIMELINE_TEMPLATE}.bfevfl.zs")
        flow = ensure_actor_member(flow, "GameDataActor", "action", "EventTriggerSetGameDataBool")
        from .world import ADULT_MAP_FLAG, ADULT_TIME_FREEZE_FLAG, NIGHT_FLAG
        set_bool = (src, find_action(src, "GameDataActor", "EventTriggerSetGameDataBool"))
        nodes = [{"actor": "GameDataActor", "action": "EventTriggerSetGameDataBool", "template": set_bool,
                  "set": {"GameDataName": NIGHT_FLAG, "Value": 1}, "next": 5},
                 {"actor": "Player_Event", "query": "EventQueryPlayerIsChild", "template": (flow, 0),
                  "cases": {0: 2, 1: "old"}},
                 {"actor": "GameDataActor", "action": "EventTriggerSetGameDataBool", "template": set_bool,
                  "set": {"GameDataName": ADULT_MAP_FLAG, "Value": 1}, "next": 3},
                 {"actor": "PouchSystemActor", "query": "EventQueryIsExistInPouch", "template": ask,
                  "set": {"Actor": "Weapon_Sword_Master"}, "cases": {0: "old", 1: 4}},
                 {"actor": self.POUCH_ACTION[0], "action": self.POUCH_ACTION[1],
                  "template": (template, find_action(template, *self.POUCH_ACTION)),
                  "set": {"Actor": "Weapon_Sword_Master"}, "next": "old"},
                 {"actor": "GameDataActor", "action": "EventTriggerSetGameDataBool", "template": set_bool,
                  "set": {"GameDataName": ADULT_TIME_FREEZE_FLAG, "Value": 0}, "next": 1}]
        if self.master_sword:  # shuffle_master_sword: never added (node 4 left unreached)
            nodes[3]["cases"] = {0: "old", 1: "old"}
        new, report = insert_flow(flow, self.ERA_FLOW, nodes)
        given = "not given (shuffled)" if self.master_sword else "given on the way to adulthood"
        return new, report + [f"{self.ERA_FLOW}: Master Sword {given}"]

    # shuffle_master_sword. The Temple of Time's pedestal runs DoorOfTime:DoorOfTime_Draw the first time (its step
    # through the Sage's Chamber adds and equips the sword) and Market_Child_Field_ChildToAdult after that.
    master_sword = None  # patch "master_sword": None, "required" or "swordless"
    PEDESTAL_FLOW = "DoorOfTime"
    PEDESTAL_ADULT_FLOW = "Market_Child_Field_ChildToAdult"
    ADULT_ARRIVAL_FLOW = "Dm_TimeTemple_0085"

    def _master_sword_query(self) -> tuple[bytes, int]:
        from .formats.evfl import find_query

        era = self.codec.decompress(self.romfs / "Event" / "EventFlow" / f"{self.ERA_FLOW}.bfevfl.zs")
        params = find_query(era, "PouchSystemActor", "EventQueryIsExistInPouch")
        if params is None:
            raise KeyError(f"{self.ERA_FLOW}: no PouchSystemActor.EventQueryIsExistInPouch")
        return era, params

    def _shuffled_master_sword(self, flow: bytes, name: str) -> tuple[bytes, list[str]]:
        from .formats.evfl import ensure_actor_member, find_action_event, insert_flow

        ask = self._master_sword_query()
        flow = ensure_actor_member(flow, "PouchSystemActor", "query", "EventQueryIsExistInPouch")
        query = {"actor": "PouchSystemActor", "query": "EventQueryIsExistInPouch", "template": ask,
                 "set": {"Actor": "Weapon_Sword_Master"}}
        report = []
        if name == self.PEDESTAL_FLOW:  # the first pull no longer adds the sword
            idx = find_action_event(flow, *self.POUCH_ACTION, "Actor", "Weapon_Sword_Master")
            if idx is None:
                raise KeyError(f"{name}: the step that adds the Master Sword was not found")
            flow, report = insert_flow(flow, None, [{**query, "cases": {0: "after", 1: "after"}}], before=idx)
            report.append(f"{name}: Master Sword not given by the pedestal (shuffled)")
        if self.master_sword == "required":  # no sword, no pull: the event ends at once
            entry = "DoorOfTime_Draw" if name == self.PEDESTAL_FLOW else name
            flow, gate_report = insert_flow(flow, entry, [{**query, "cases": {0: "old", 1: None}}])
            report += gate_report + [f"{entry}: only with the Master Sword"]
        return flow, report

    def _guard_arrival_master_sword(self, flow: bytes) -> tuple[bytes, list[str]]:
        """The scene of Link's arrival as an adult makes a Master Sword in his hands, outside the pouch (and it
        stays there): only if Link has it."""
        from .formats.evfl import ensure_actor_member, find_action_event, insert_flow

        flow = ensure_actor_member(flow, "PouchSystemActor", "query", "EventQueryIsExistInPouch")
        idx = find_action_event(flow, "Player_Event", "EventTriggerPlayerRequestCreateDynamicEquipmentNoRelationPouch",
                                "EquipmentActorName", "Weapon_Sword_Master")
        if idx is None:
            raise KeyError(f"{self.ADULT_ARRIVAL_FLOW}: the step that creates the Master Sword was not found")
        new, report = insert_flow(flow, None, [{"actor": "PouchSystemActor", "query": "EventQueryIsExistInPouch",
                                                "template": self._master_sword_query(),
                                                "set": {"Actor": "Weapon_Sword_Master"},
                                                # not owned: also skips the wait for the sword's creation
                                                "cases": {0: "old", 1: None}}], before=idx)
        return new, report + [f"{self.ADULT_ARRIVAL_FLOW}: Master Sword held only if owned"]

    def _guard_era_master_sword(self, flow: bytes) -> tuple[bytes, list[str]]:
        """The first change to adulthood equips the Master Sword: only if Link has it."""
        from .formats.evfl import find_action_event, insert_flow

        idx = find_action_event(flow, "GameDataActor", "EventTriggerSetGameDataString64", "Value",
                                "Weapon_Sword_Master")
        if idx is None:
            raise KeyError(f"{self.ERA_FLOW}: the step that equips the Master Sword was not found")
        new, report = insert_flow(flow, None, [{"actor": "PouchSystemActor", "query": "EventQueryIsExistInPouch",
                                                "template": self._master_sword_query(),
                                                "set": {"Actor": "Weapon_Sword_Master"},
                                                "cases": {0: "old", 1: "after"}}], before=idx)
        return new, report + [f"{self.ERA_FLOW}: Master Sword equipped only if owned"]

    # The adult rolling Goron (Goron Tunic check): he rolls while the quest SageOfFire is at StopDaruniaJr and gives the
    # tunic once stopped with a bomb (SageOfFire: Step01_..._BombHit, then Step02_DaruniaJr_FirstTalk, whose gift is
    # step 177). The Fire Temple moves the quest on to Complete, where the Goron stands still and is no longer the
    # check's giver (reported in game, 2026-12-08). Nothing sets the quest back: the flags and the step written directly
    # change nothing, the progress action only moves forward and the rollback action (as the minigames use) left the
    # step at Complete. Calling the other script froze the game (Longshot, 2026-12-08: remote subflow
    # SageOfFire:Step02_DaruniaJr_FirstTalk from his script; see also the pouch notes at FAST_SONGS). So, while the
    # check is not done (BombHit false), his talk script for the completed quest marks it done and gives the check's
    # item with a bare pouch add and the item's "You got" text, then goes on with his usual lines. No rolling, no bomb. [game]
    ROLLING_FLOW = "Npc_Goron_DaruniaJr_Adult"
    ROLLING_ENTRY = "SageOfFire_IsCompleted_Exp_Talk"
    ROLLING_BOMB = "SageOfFire_Step01_DaruniaJr_BombHit"
    ROLLING_GIFT = ("SageOfFire", 177, "ActorName", "Armor_Adult_Goron")  # the scene's gift step, parameter, vanilla item

    def _rolling_goron_again(self, flow: bytes) -> tuple[bytes, list[str]]:
        from .formats.evfl import ensure_actor_member, find_action, find_query, insert_flow

        scene, event, param, item = self.ROLLING_GIFT
        item = next((new for e, p, _old, new in self.gift_edits.get(scene, ()) if (e, p) == (event, param)), item)
        # a progressive gift (PC-built mod): the pouch name of its first step; a chain given by this talk would
        # always give that first step (the Goron's check holds a single item in practice)
        item = next((steps[0][1] for e, p, _old, steps in self.gift_progressive.get(scene, ())
                     if (e, p) == (event, param) and steps), item)
        gd = "GameDataActor"
        ask = (flow, find_query(flow, gd, "EventQueryIsGameDataBool"))
        setb = (flow, find_action(flow, gd, "EventTriggerSetGameDataBool"))
        template = self.codec.decompress(self.romfs / "Event" / "EventFlow" / f"{self.POUCH_TEMPLATE}.bfevfl.zs")
        flow = ensure_actor_member(flow, self.POUCH_ACTION[0], "action", self.POUCH_ACTION[1])
        nodes = [{"actor": gd, "query": "EventQueryIsGameDataBool", "template": ask,
                  "set": {"GameDataName": self.ROLLING_BOMB}, "cases": {0: "old", 1: 1}},
                 {"actor": gd, "action": "EventTriggerSetGameDataBool", "template": setb,
                  "set": {"GameDataName": self.ROLLING_BOMB, "Value": 1}, "next": 2}]
        for gift, counter in self.mw_own_gifts.get(scene, ()):  # Archipelago: the bridge reports the location
            if gift == event:
                flow, set_int = self._gift_int_nodes(flow)
                nodes.append(dict(set_int, set={"GameDataName": counter, "Value": 1}, next=len(nodes) + 1))
        nodes.append({"actor": self.POUCH_ACTION[0], "action": self.POUCH_ACTION[1],
                      "template": (template, find_action(template, *self.POUCH_ACTION)),
                      "set": {"Actor": item}, "next": "old"})
        try:
            flow, say = self._navi_talk_node(flow, item)
            nodes[-1]["next"] = len(nodes)
            nodes.append(dict(say, next="old"))
        except KeyError:  # an item without a "You got" text: given without one
            pass
        flow, _ = insert_flow(flow, self.ROLLING_ENTRY, nodes)
        return flow, [f"{self.ROLLING_FLOW}: talking to the Goron of the completed quest gives his check ({item}) "
                      "while it is not done"]

    # The child rolling Goron (Bomb Bag check): once stopped, his script gives his item only to Link with the Medium
    # Bomb Bag (and IsGet of the Small one: event 76, then 73) or the Small one (75, then 72). Anyone else, e.g. with
    # the Large Bomb Bag, gets a line (event 12) and nothing, at every talk (reported in game, 2026-12-12). In a seed
    # the bags come in any order: the three answers that led there lead to the first gift branch instead. Both
    # branches give the placed item, and the script's own "already given" flag still stops a second gift.
    CHILD_GORON_FLOW = "Npc_Goron_006_Child"
    CHILD_GORON_NOTHING, CHILD_GORON_GIFT = 12, 75

    def _child_goron_any_bag(self, flow: bytes) -> tuple[bytes, list[str]]:
        from .formats.evfl import redirect_event

        flow, count = redirect_event(flow, self.CHILD_GORON_NOTHING, self.CHILD_GORON_GIFT)
        if count != 3:  # the three bomb bag questions
            raise KeyError(f"{self.CHILD_GORON_FLOW}: unexpected bomb bag questions ({count} links)")
        return flow, [f"{self.CHILD_GORON_FLOW}: gives his item whatever the bomb bag"]

    # Blue warp after Volvagia: the script goes to Kakariko (scene Dm_Kakariko_0025), then to the Chamber of Sages. With
    # the scene skipped, Link stayed stuck in Kakariko without the reward (2026-11-24). As for the other temples, the
    # warp goes straight to the Chamber of Sages (copy of the script's own map change, step 73).
    ESCAPE_FLOW = "Dm_SY_BancChange_EscapeDungeon"
    FIRE_KAKARIKO, FIRE_SAGES = 69, 73

    def _fire_warp(self, flow: bytes) -> tuple[bytes, list[str]]:
        from .formats.evfl import find_action, insert_flow
        from .tools.events import event_line

        if "FireTemple_SageOfFire_Kakariko" not in event_line(flow, self.FIRE_KAKARIKO)[0] or \
                "FireTemple_SageOfFire_SageRoom" not in event_line(flow, self.FIRE_SAGES)[0]:
            raise KeyError(f"{self.ESCAPE_FLOW}: unexpected Fire Temple warp steps")
        src = self.codec.decompress(self.romfs / "Event" / "EventFlow" / f"{self.TIMELINE_TEMPLATE}.bfevfl.zs")
        setb = (src, find_action(src, "GameDataActor", "EventTriggerSetGameDataBool"))
        new, report = insert_flow(flow, None, [
            {"actor": "GameDataActor", "action": "EventTriggerSetGameDataBool", "template": setb,
             "set": {"GameDataName": "HavePlayedEvent.Dm_Kakariko_0025", "Value": 1}, "next": 1},
            {"copy_event": self.FIRE_SAGES, "next": None}], before=self.FIRE_KAKARIKO)
        return new, report + [f"{self.ESCAPE_FLOW}: Volvagia's warp goes straight to the Chamber of Sages"]

    # Dungeon entrance shuffle: destinations written in scripts (entrances.script_changes). The map change step of the
    # Deku Tree's blue warp is the model: its destination is written in it.
    MAP_CHANGE_STEP, AGE_STEP = 23, 40

    def _map_change(self, values: list[str]) -> dict:
        from .formats.evfl import event_params

        src = self.codec.decompress(self.romfs / "Event" / "EventFlow" / f"{self.ESCAPE_FLOW}.bfevfl.zs")
        return {"actor": "GameSystemActor", "action": "EventReserveBancChange", "next": None,
                "template": (src, event_params(src, self.MAP_CHANGE_STEP)),
                "set": dict(zip(("NextBanc", "NextStartPos", "BootEventName"), values))}

    # skip_cutscenes=safe: nothing is shown after a boss. {boss: (scene that gives its reward, entry booted in the
    # dungeon's area afterwards, where Navi names it)}
    REWARD_SCENES = {
        "Queen Gohma": ("Dm_Kokiri_0130", "Warp_Kokiri"),
        "King Dodongo": ("Dm_DeathMtTrail_0025", "Get_StoneOfFire_Complete"),
        "Barinade": ("Dm_ZoraFountain_0030", "Get_StoneOfWater_Clear"),
        "Phantom Ganon": ("Dm_Awake_Forest_Get", "ForestTemple_SageOfForest_EscapeFromTempleOutSide"),
        "Volvagia": ("Dm_Awake_Fire_Get", "SageOfFire_Arrive_FireBolero"),
        "Morpha": ("Dm_Awake_Water_Get", "SageOfWater_Arrive_WaterSerenade"),
        "Bongo Bongo": ("Dm_Awake_Shadow_Get", "ShadowTemple_Warp_Graveyard"),
        "Twinrova": ("Dm_Awake_Spirit_Get", "SpiritTemple_Level_Room_34_Escape"),
    }
    # the other scenes of the way out: no effect of their own [files]. Jabu's belly scenes stay (one changes the map)
    EXIT_SCENES = frozenset((
        "Dm_Deku_0010", "Dm_Kokiri_0080", "Dm_Kokiri_0090", "Dm_Kokiri_0095", "Dm_Kokiri_0140", "Dm_Kokiri_0158",
        "Dm_Kokiri_0160", "Dm_Kokiri_0162", "Dm_DodongoCave_0030", "Dm_DeathMtTrail_0020", "Dm_DeathMtTrail_0027",
        "Dm_ZoraFountain_0020", "Dm_ForestTemple_0020", "Dm_FireTemple_0030", "Dm_Kakariko_0025",
        "Dm_DeathMtCrater_0010", "Dm_WaterTemple_0040", "Dm_LakeHrl_0020", "Dm_ShadowTemple_0020",
        "Dm_Graveyard_0030", "Dm_SpiritTemple_0040", "Dm_DesertColossus_0040", "Dm_Awake_Forest", "Dm_Awake_Fire",
        "Dm_Awake_Water", "Dm_Awake_Shadow", "Dm_Awake_Spirit"))
    # the one state these reward scenes set themselves [files]
    REWARD_FLAGS = {"Dm_Awake_Forest_Get": "AllSage_AwakeSage_Fire_Or_Forest",
                    "Dm_Awake_Fire_Get": "AllSage_AwakeSage_Fire_Or_Forest"}
    reward_skip = False  # skip_cutscenes=safe (patch "reward_skip")
    BALLOON_WAIT = 90  # frames: time to read Navi before the map changes
    # frames after the fade-in of a dungeon's arrival: its scenes held the script until the area was up. Without them,
    # the map change to the entrance used never happened (softlock, seen in game)
    ARRIVE_WAIT = 60

    def _reward_arrivals(self) -> dict[str, str]:
        """{event: balloon key} of the moved dungeons: the map change to the entrance used plays this event, where
        Navi names the reward (a balloon asked for before a map change is lost, seen in game)."""
        if not self.reward_skip:
            return {}
        moved = {w["arrival"] for w in self.entrance_scripts.get("returns", ())}
        return {self._reward_arrival(arrival): f"boss:{boss}"
                for boss, (_, arrival) in self.REWARD_SCENES.items() if arrival in moved}

    @staticmethod
    def _reward_arrival(arrival: str) -> str:
        return f"OoTRR_RewardArrive_{arrival}"

    def _skip_reward_scenes(self, flow: bytes, moved: set[str] = frozenset()) -> tuple[bytes, list[str]]:
        """No scene after a boss: the reward goes into the pouch without a show, and Navi names it once Link is in the
        dungeon's area."""
        from .formats.evfl import (_flowchart_full, append_flow, ensure_actor_member, entry_event, event_params,
                                   find_action, insert_flow)
        from .tools.events import event_line

        folder = self.romfs / "Event" / "EventFlow"
        load = lambda n: self.codec.decompress(folder / f"{n}.bfevfl.zs")
        setter, pouch = load(self.TIMELINE_TEMPLATE), load(self.POUCH_TEMPLATE)
        set_bool = ("GameDataActor", "EventTriggerSetGameDataBool")
        flow = ensure_actor_member(flow, set_bool[0], "action", set_bool[1])
        flow = ensure_actor_member(flow, self.POUCH_ACTION[0], "action", self.POUCH_ACTION[1])

        def flag(name: str) -> dict:
            return {"actor": set_bool[0], "action": set_bool[1], "template": (setter, find_action(setter, *set_bool)),
                    "set": {"GameDataName": name, "Value": 1}}

        flow = ensure_actor_member(flow, "UISystemActor", "action", "EventEventFadeIn")
        flow = ensure_actor_member(flow, "GameSystemActor", "action", "EventWait")
        door = load(self.TIMELINE_TEMPLATE)
        wait_src = load(self.STUB_WAIT_TEMPLATE[0])

        def fade_in() -> dict:
            return {"actor": "UISystemActor", "action": "EventEventFadeIn",
                    "template": (door, find_action(door, "UISystemActor", "EventEventFadeIn"))}

        def wait(frames: int) -> dict:
            return {"actor": "GameSystemActor", "action": "EventWait", "set": {"Frames": frames},
                    "template": (wait_src, event_params(wait_src, self.STUB_WAIT_TEMPLATE[1]))}

        # every arrival first brings the screen back and waits, before anything else it does
        for _, arrival in self.REWARD_SCENES.values():
            first = event_line(flow, entry_event(flow, arrival))[1][0]  # after the participation
            # "old" is `first` itself; "after" would skip it (and, a question, jump anywhere)
            nodes = [dict(fade_in(), next=1), dict(wait(self.ARRIVE_WAIT), next="old")]
            flow, _ = insert_flow(flow, None, nodes, before=first)

        rewards = {scene: boss for boss, (scene, _) in self.REWARD_SCENES.items()}
        # a boss met behind another door (boss shuffle) goes in front of its first scene: that one stays
        keep = {step for _, guest in boss_rooms.moved_doors(self.boss_rooms)
                if "exit" in boss_rooms.data()["rooms"].get(guest, {})
                for step in boss_rooms.befores(boss_rooms.data()["rooms"][guest]["exit"])}
        report = []
        for step in range(_flowchart_full(flow)["n_events"]):
            match = re.search(r"EventTransition .*'EventName': \"'(Dm_\w+)'\"", event_line(flow, step)[0])
            if not match or step in keep or match[1] not in (self.EXIT_SCENES | set(rewards)):
                continue
            scene = match[1]
            nodes = []
            if scene in rewards:
                nodes.append({"actor": self.POUCH_ACTION[0], "action": self.POUCH_ACTION[1],
                              "template": (pouch, find_action(pouch, *self.POUCH_ACTION)),
                              "set": {"Actor": self.boss_rewards[rewards[scene]]}})
            if scene in self.REWARD_FLAGS:
                nodes.append(flag(self.REWARD_FLAGS[scene]))
            nodes.append(flag(f"HavePlayedEvent.{scene}"))
            for i, node in enumerate(nodes):
                node["next"] = i + 1 if i + 1 < len(nodes) else "after"
            flow, _ = insert_flow(flow, None, nodes, before=step)
            report.append(f"{self.ESCAPE_FLOW}: {scene} (step {step}) not played")
        for boss, (_, arrival) in self.REWARD_SCENES.items():
            if arrival in moved:  # named where Link ends up (_reward_arrivals)
                continue
            ends = self._ends(flow, arrival)
            flow, navi = self._fast_navi_node(flow, f"boss:{boss}")
            nodes = [fade_in(), wait(self.BALLOON_WAIT), navi]
            for i, node in enumerate(nodes):
                node["next"] = i + 1 if i + 1 < len(nodes) else None
            flow, _ = append_flow(flow, arrival, ends, nodes)
            report.append(f"{self.ESCAPE_FLOW}: {arrival} ends with Navi naming {self.boss_rewards[boss]}")
        return flow, report

    def _ends(self, flow: bytes, entry: str) -> list[int]:
        """The steps that end the script, from the entry point `entry`."""
        from .formats.evfl import entry_event
        from .tools.events import event_line

        ends, seen, todo = [], set(), [entry_event(flow, entry)]
        while todo:
            step = todo.pop()
            if step in seen:
                continue
            seen.add(step)
            line, after = event_line(flow, step)
            if " FORK " in line:
                after = after[-1:]  # the branches end at the join
            elif " SI " in line:
                if len(after) < 2:  # the answer without a case ends the script
                    ends.append(step)
            elif after == [0xFFFF]:
                ends.append(step)
            todo += [n for n in after if n != 0xFFFF]
        return ends

    def _dungeon_returns(self, flow: bytes, returns: list[dict]) -> tuple[bytes, list[str]]:
        """A moved dungeon's blue warp ends outside the entrance used. The first clear still arrives in the dungeon's
        own area, whose script records the reward, and goes on from there; the repeats go straight to the entrance."""
        from .formats.evfl import (append_flow, event_params, find_action, insert_flow)
        from .tools.events import event_line

        report: list[str] = []
        for warp in returns:
            def tail(offset: int, boot: str | None = None) -> list[dict]:
                child, adult = (warp[age] if boot is None else [*warp[age][:2], boot] for age in ("child", "adult"))
                if child == adult:
                    return [self._map_change(child)]
                ask = {"actor": "Player_Event", "query": "EventQueryPlayerIsChild",
                       "template": (flow, event_params(flow, self.AGE_STEP)), "cases": {0: offset + 1, 1: offset + 2}}
                return [ask, self._map_change(child), self._map_change(adult)]

            for step in warp["repeats"]:
                if "EventReserveBancChange" not in event_line(flow, step)[0]:
                    raise KeyError(f"{self.ESCAPE_FLOW}: step {step} is not a map change")
                flow, _ = insert_flow(flow, None, tail(0), before=step)
            ends = self._ends(flow, warp["arrival"])
            boot = self._reward_arrival(warp["arrival"]) if self.reward_skip else None
            flow, _ = append_flow(flow, warp["arrival"], ends, tail(0, boot))
            report.append(f"{self.ESCAPE_FLOW}: {warp['arrival']} goes on to {warp['child'][0]} {warp['child'][1]}")
        return flow, report

    def _script_entrance(self, flow: bytes, swallow: dict) -> tuple[bytes, list[str]]:
        from .formats.evfl import ensure_actor_member, insert_flow
        from .tools.events import event_line

        if "EventReserveBancChange" not in event_line(flow, swallow["event"])[0]:
            raise KeyError(f"{swallow['flow']}: step {swallow['event']} is not a map change")
        flow = ensure_actor_member(flow, "GameSystemActor", "action", "EventReserveBancChange")
        flow, _ = insert_flow(flow, None, [self._map_change(swallow["to"])], before=swallow["event"])
        return flow, [f"{swallow['flow']}: leads to {swallow['to'][0]}"]

    # "Already given?" checks that test "does Link have the vanilla item?" (world.GIVEN_MODULES, PC-built mod): the
    # questions read a saved flag of our own, set when the check is given. (flag, step that gives, questions).
    # Dampé: the flag is set with the chest state OpenedHookShot; windmill: before the song's scene (Dm_MelodyGet_Storm).
    given_flags = False
    # World.JABU_QUEST_EXPS: the flag read by King Zora is set when the letter scene moves the quest on
    REPLACED_EXPS = (KING_ZORA_MOVED_EXP,)
    letter_flag = False
    LETTER_GIVEN = (LETTER_SHOWN_FLAG, (20, "Step07"), {})
    WINDMILL_FLOW = "Npc_Hylia_009_Adult"
    DAMPE_GIVEN = ("OoTRR.DampeHookshot", (125, "OpenedHookShot"),
                   {39: "Item_Hookshot", 74: "Item_Hookshot", 75: "Item_Longshot", 165: "Item_Hookshot",
                    167: "Item_Longshot", 422: "Item_Hookshot", 423: "Item_Hookshot", 424: "Item_Hookshot"})
    WINDMILL_GIVEN = ("OoTRR.Given.Windmill.Storms", (55, "Dm_MelodyGet_Storm"),
                      {4: "IsGet.Item_Melody_StormSong", 17: "IsGet.Item_Melody_StormSong",
                       51: "IsGet.Item_Melody_StormSong", 54: "IsGet.Item_Melody_StormSong"})

    # skip_cutscenes=safe: Din's fountain (DMT) plays the fairy's appearance after the payment with no skip calls (the
    # other fountains accept a skip around it). The call of GreatFairy_Appear is replaced by the steps that leave the
    # scene as it does: those the script itself runs after a skipped appearance (C10-1: fairy, camera, Link, Navi,
    # effects, sound, wind), plus the warp of the fairy's locator (C07). {step: what its line must hold}
    DIN_FAIRY_FLOW = "Dm_FairyFountain_Din"
    DIN_APPEARANCE_CALL = "(ce fichier):GreatFairy_Appear "
    DIN_APPEARED_STEPS = {
        309: "Dm_Locator.EventWarpToTargetActor", 481: "EventSetAdvancedDoF", 480: "EventCamera.EventMoveToTarget",
        483: "Dm_Npc_GreatFairy_002.EventWarpToTargetActor", 482: "Dm_Npc_GreatFairy_002.EventPlayAS",
        491: "EventWait", 475: "EventPlayerPlayASForFlowchart", 476: "EventTriggerPlayerLookAtObject",
        477: "Dm_Locator.EventPlayAS", 478: "EventNaviMoveAroundToPlayer", 479: "EventNaviLookAtObject",
        484: "Courage_Splash", 485: "Courage_Bubble", 486: "Courage_Wind", 487: "Courage_Impact", 490: "EventWait",
        494: "EventSoundReleaseDucking", 493: "EventTriggerStartInGameBgm", 492: "BGM_GreatFairyFountain",
        546: "Event_SetChangeWindSpeed",
    }

    def _skip_din_appearance(self, flow: bytes) -> tuple[bytes, list[str]]:
        from .formats.evfl import _flowchart_full, insert_flow
        from .tools.events import event_line

        calls = [i for i in range(_flowchart_full(flow)["n_events"])
                 if self.DIN_APPEARANCE_CALL in event_line(flow, i)[0]]
        if len(calls) != 1:
            raise KeyError(f"{self.DIN_FAIRY_FLOW}: {len(calls)} calls of GreatFairy_Appear")
        for step, text in self.DIN_APPEARED_STEPS.items():
            if text not in event_line(flow, step)[0]:
                raise KeyError(f"{self.DIN_FAIRY_FLOW}: step {step} is not {text}")
        steps = list(self.DIN_APPEARED_STEPS)
        nodes = [{"copy_event": step, "next": k + 1 if k + 1 < len(steps) else "after"}
                 for k, step in enumerate(steps)]
        # inserted before the call, its last step going on after it: the call is no longer reached
        flow, _ = insert_flow(flow, None, nodes, before=calls[0])
        return flow, [f"step {calls[0]}: the fairy's appearance replaced with {len(steps)} setup steps"]

    def _given_flag(self, flow: bytes, name: str, flag: str, gives: tuple[int, str],
                    questions: dict[int, str]) -> tuple[bytes, list[str]]:
        from .formats.evfl import ensure_actor_member, find_action, find_query, insert_flow
        from .tools.events import event_line

        gd, query, action = "GameDataActor", "EventQueryIsGameDataBool", "EventTriggerSetGameDataBool"
        folder = self.romfs / "Event" / "EventFlow"
        door = self.codec.decompress(folder / "DoorOfTime.bfevfl.zs")
        src = self.codec.decompress(folder / f"{self.TIMELINE_TEMPLATE}.bfevfl.zs")
        ask, setb = (door, find_query(door, gd, query)), (src, find_action(src, gd, action))
        flow = ensure_actor_member(ensure_actor_member(flow, gd, "query", query), gd, "action", action)
        for event, item in sorted(questions.items()):
            line = event_line(flow, event)[0]
            found = re.search(r"cas=\[(.*)\]$", line)
            if item not in line or not found:
                raise KeyError(f"{name}: event {event} is not a question about {item}")
            cases = {int(v): {"event": int(t)} for v, t in re.findall(r"\((\d+), (\d+)\)", found.group(1))}
            flow, _ = insert_flow(flow, None, [{"actor": gd, "query": query, "template": ask,
                                                "set": {"GameDataName": flag}, "cases": cases}], before=event)
        node = {"actor": gd, "action": action, "template": setb, "set": {"GameDataName": flag, "Value": 1},
                "next": "old"}
        if isinstance(gives[0], str):  # an entry point: the flag is set when it starts (Great Fairies)
            flow, _ = insert_flow(flow, gives[0], [node])
            return flow, [f"{name}: {len(questions)} questions read {flag} (set at the start of {gives[0]})"]
        if gives[1] not in event_line(flow, gives[0])[0]:
            raise KeyError(f"{name}: event {gives[0]} does not name {gives[1]}")
        flow, _ = insert_flow(flow, None, [node], before=gives[0])
        return flow, [f"{name}: {len(questions)} questions read {flag} (set before event {gives[0]})"]

    # Ground items of the progressive chains (patch.ground_chains): they give the chain's last step.
    # 1. Before the get window, the pickup script waits a few frames, then asks "is the item taken
    #    (UI_MessageTargetActorName) the last step of a chain?", then reads the pouch from the top step down: the
    #    next step is named in the window and added instead of the item itself (AddOwnToPouch skipped). The pouch is
    #    read before the add: the pouch queries do not see an item added in the same event (GAME_KNOWLEDGE,
    #    "Common pouch add GetPouchContent"), which made the old check below act one pickup late [game].
    #    EventTriggerSetOwnNameToMessage is a command of the item's own event AI (AI/PouchContentUtuwa.event.root.ainb:
    #    OneShotSetNonStructGameDataString64 UI_MessageTargetActorName = QueryGenericGetActorName.ActorName): it is
    #    written at the AI's next update, so a question right after it still read the previous name [game]. Hence
    #    the wait (WAIT_FRAMES copies of the flow's own 1-frame EventWait).
    # 2. After the pouch add, the old check: last step owned without the step before -> the last step is removed and
    #    the missing step added (a fallback, it acts at the next pickup).
    # (flow: (get window after the name is set, "add to the pouch", the step after it))
    ground_chains: list = []
    GROUND_FLOWS = {"Dm_SY_Get": (11, 7, 183), "Dm_SY_Get_WithoutPlayer": (4, 0, 10)}
    REMOVE_TEMPLATE = ("Goto_HyruleCastle", "Item_WeirdEgg")  # AddOrRemovePouchContent, Num -1
    STRING_TEMPLATE = "Enemy_Scrub_Business_Common"  # EventQueryIsGameDataString64, EventTriggerSetGameDataString64
    STRING_QUERY = 162
    PICKUP_NAME = "UI_MessageTargetActorName"
    SET_FOR_WINDOW = "EventTriggerSetForGetWindow"
    WINDOW_TEMPLATE = ("SubEvent_AllBossBattle", 83)
    WAIT_FRAMES = 3

    # Gold Skulltula drops of the progressive chains (patch.progressive_drops): drop tables added to the Skulltula's
    # pack (a marker per chain and a table per step) and a brain AI that writes Drop__DropTableOverWrite = the table
    # of the step Link gets next (ainb_graph.progressive_drop_ai), so the item on the ground, in Link's hands and in
    # the window is that step. The pickup script still corrects a last step (see GROUND_FLOWS). To validate in game.
    drop_chains: list = []
    DROP_ACTOR = "Enemy_Skulltula_Gold"
    DROP_AI = ("AI/Enemy_Skulltula_Gold.brain.root.ainb", 11)  # file, Enter group of the root
    DROP_PARAM = "Component/DropParam/Enemy_Skulltula_Gold.game__component__DropParam.bgyml"
    DROP_TEMPLATE = ("Drop/DropSubTable/DropTable_Token_Gold.game__drop__DropSubTable.bgyml",
                     "Drop/DropTable/DropTable_Token_Gold.game__drop__DropTable.bgyml")

    def _write_progressive_drops(self, out_romfs: Path) -> list[str]:
        from . import ainb_graph
        from .formats.byml import byml_version, read_byml, write_byml
        from .formats.sarc import Sarc

        templates = ainb_graph.Templates(self.romfs, self.codec)
        path = self.romfs / "Pack" / "Actor" / f"{self.DROP_ACTOR}.pack.zs"
        rel = path.relative_to(self.romfs).as_posix()
        dest = out_romfs / rel
        raw = self.codec.decompress(dest if dest.exists() else path)
        sarc = Sarc(raw)
        sub_src, table_src = (sarc.files[f] for f in self.DROP_TEMPLATE)
        files: dict[str, bytes] = {}
        param = read_byml(sarc.files[self.DROP_PARAM])

        def table(name: str, pickup: str) -> None:
            sub = read_byml(sub_src)
            sub["Items"][0]["DropActorName"] = f"Work/Actor/{pickup}.engine__actor__ActorParam.gyml"
            sub_path = f"Drop/DropSubTable/{name}.game__drop__DropSubTable.bgyml"
            files[sub_path] = write_byml(sub, byml_version(sub_src))
            table_path = f"Drop/DropTable/{name}.game__drop__DropTable.bgyml"
            files[table_path] = write_byml({"DropTableName": name, "SubTableList": [
                "Work/" + sub_path.removesuffix(".bgyml") + ".gyml"]}, byml_version(table_src))
            param["DropTableResourceList"].append("Work/" + table_path.removesuffix(".bgyml") + ".gyml")

        for drop in self.drop_chains:
            table(drop["marker"], drop["steps"][-1][0])
            for pickup, _, name in drop["steps"]:
                table(name, pickup)
        files[self.DROP_PARAM] = write_byml(param, byml_version(sarc.files[self.DROP_PARAM]))
        inner, enter = self.DROP_AI
        files[inner] = ainb_graph.progressive_drop_ai(sarc.files[inner], templates, self.drop_chains, enter)
        for name, data in files.items():
            sarc.files[name] = data
            sarc.align.setdefault(name, 8)
            known = self.restbl.get(name) if self.restbl.has(name) else 0
            self.restbl.set(name, max(known, len(data) + ainb_graph.INNER_MARGIN))
        new = sarc.to_bytes()
        self.restbl.resize_like(rel[:-3], len(raw), len(new) + ainb_graph.INNER_MARGIN)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(self.codec.compress(path.name, new))
        names = ", ".join("/".join(s[0] for s in d["steps"]) for d in self.drop_chains)
        return [f"{self.DROP_ACTOR}: progressive drops by table ({names})"]

    # a small key given by a pickup tracked one by one (Archipelago: reported): the chest script's key action, which
    # counts it in the dungeon of the current map (Dm_SY_Treasurebox event 24)
    KEY_TEMPLATE, KEY_ACTION = "Dm_SY_Treasurebox", ("GameSystemActor", "EventGetDungeonSmallKey")

    def _ground_pre_add(self, flow: bytes, window: int, after: int, templates: dict) -> tuple[bytes, int]:
        """Step 1 of the ground chains (see GROUND_FLOWS). Returns the flow and the step of the pots' own questions
        (past the waits), where the entry shortcut of the shuffled objects jumps to."""
        from . import keys
        from .formats.evfl import _flowchart_full, ensure_actor_member, find_action, insert_flow

        pq = ("PouchSystemActor", "EventQueryIsExistInPouch")
        sq, sa = ("GameDataActor", "EventQueryIsGameDataString64"), ("GameDataActor", "EventTriggerSetGameDataString64")
        for actor, kind, member in ((pq[0], "query", pq[1]), (sq[0], "query", sq[1]), (sa[0], "action", sa[1]),
                                    (self.POUCH_ACTION[0], "action", self.POUCH_ACTION[1]),
                                    (self.POUCH_ACTION[0], "action", self.SET_FOR_WINDOW)):
            flow = ensure_actor_member(flow, actor, kind, member)
        blocks = []  # per chain: questions (step, yes, no), targets ("q", k) / ("fix", s) / "old"
        for chain in self.ground_chains:
            n, weapon = len(chain), chain[0][1].startswith("Weapon_")
            questions: list = []
            if weapon:  # the weapon first (a quiver owned without the bow: the bow), then the bags from the top
                questions.append((chain[0], ("q", 1), ("fix", 0)))
            lowest = 1 if weapon else 0
            questions.append((chain[-1], "old", ("q", len(questions) + 1) if n - 2 >= lowest else ("fix", lowest)))
            for i in range(n - 2, lowest - 1, -1):
                yes = "old" if i + 1 == n - 1 else ("fix", i + 1)
                no = ("q", len(questions) + 1) if i > lowest else ("fix", lowest)
                questions.append((chain[i], yes, no))
            blocks.append((chain, questions))
        nodes: list[dict] = [{"actor": "EventSystemActor", "action": "EventWait", "template": templates["wait"],
                              "next": k + 1} for k in range(self.WAIT_FRAMES)]
        # pots tracked one by one: a pickup named after itself (patch.OWN_PICKUP) sets its pot's saved flag, then
        # gives its item the way the chain fixes do (name, window, add by name), skipping the pickup's own add
        flow = ensure_actor_member(flow, "GameDataActor", "action", "EventTriggerSetGameDataBool")
        flow = ensure_actor_member(flow, "PouchContentGuestPerformer", "action", "EventTriggerRequestDeath")
        # A pot of a progressive chain gives the step Link gets next: the highest step he owns + 1 (the first one if
        # none), by the pouch name like the chain questions; the "give" blocks (one per item, a step each) follow the
        # pots' own nodes
        pots = []  # (pickup, flag, steps [(item, pouch name)])
        for pickup, (item, flag) in sorted(self.pot_own.items()):
            if pickup in self.mw_pickups:  # another player's item: one step, its key (remote give block below)
                key = self.mw_pickups[pickup]
                pots.append((pickup, flag, [[key, key]]))
                continue
            pots.append((pickup, flag, self._pot_chain(item)))
        def say(flow: bytes, item: str) -> tuple[bytes, dict]:
            # "You got X!" / "You found Bob's X!". Dm_SY_Get_WithoutPlayer has no Navi among its actors (a balloon
            # asked for there does nothing, as in NPC scripts), so it shows the same text in a system text box
            # (_navi_talk_node) [files; that path not seen in game yet]
            key = self._balloon_key("pot", item)
            if window == self.GROUND_FLOWS["Dm_SY_Get"][0]:
                return self._fast_navi_node(flow, key)
            return self._navi_talk_node(flow, item, key)

        remote = any(steps[0][0] in self.mw_remote for _, _, steps in pots)
        if remote:
            flow, set_int = self._gift_int_nodes(flow)

        small_key = keys.GAME_ITEM[keys.SMALL]
        if any(steps[0][0] == small_key for _, _, steps in pots):
            # the game's key pickup: counted in the dungeon of the current map (patch.ground_item), as the chests do
            flow = ensure_actor_member(flow, self.KEY_ACTION[0], "action", self.KEY_ACTION[1])
            box = self.codec.decompress(self.romfs / "Event" / "EventFlow" / f"{self.KEY_TEMPLATE}.bfevfl.zs")
            templates["key"] = (box, find_action(box, *self.KEY_ACTION))

        def offsets(steps: list) -> list[int]:  # start of each step in a "give" block, then its end
            if steps[0][0] in self.mw_remote:
                return [0, 3]
            out = [0]
            for s, (step, _) in enumerate(steps):
                # a weapon (bow, slingshot): its small bag too (SMALL_CONTAINERS)
                out.append(out[-1] + 4 + (1 if s == 0 and step in SMALL_CONTAINERS else 0))
            return out

        def size(steps: list) -> int:  # nodes of a "give" block
            return offsets(steps)[-1]

        pots_end = len(nodes) + sum(2 + (len(c) if len(c) > 1 else 0) for _, _, c in pots)
        at = pots_end
        give_at: dict[str, int] = {}
        for _, _, steps in pots:
            if steps[-1][0] not in give_at:
                give_at[steps[-1][0]] = at
                at += size(steps)
        tail = at  # past the pots: the chains' blocks, or the pickup's own add when there are none
        for pickup, flag, steps in pots:
            at, n = len(nodes), len(steps)
            give = give_at[steps[-1][0]]
            following = at + 2 + (n if n > 1 else 0)  # the query, the flag, then n questions
            nodes += [{"actor": sq[0], "query": sq[1], "template": templates["string"],
                       "set": {"GameDataName": self.PICKUP_NAME, "Value": pickup},
                       "cases": {0: at + 1, 1: following if following < pots_end else (tail if blocks else "old")}},
                      {"actor": "GameDataActor", "action": "EventTriggerSetGameDataBool", "template": templates["set"],
                       "set": {"GameDataName": flag, "Value": 1}, "next": at + 2 if n > 1 else give}]
            if n > 1:  # owns step i: gets step i + 1 (the last step again if it owns it), else a lower step is asked
                for i in range(n - 1, -1, -1):
                    nodes.append({"actor": pq[0], "query": pq[1], "template": templates["has"],
                                  "set": {"Actor": steps[i][1]},
                                  "cases": {0: give + offsets(steps)[min(i + 1, n - 1)],
                                            1: len(nodes) + 1 if i > 0 else give}})
        for _, _, steps in pots:
            if len(nodes) == give_at[steps[-1][0]] and steps[0][0] in self.mw_remote:
                # another player's item: nothing is added; the location's saved Int tells the bridge (multiworld),
                # Navi says whose item it was ("You found Bob's Hookshot!") and the pickup goes away
                key = steps[0][0]
                at = len(nodes)
                flow, navi = say(flow, key)
                nodes += [dict(set_int, set={"GameDataName": self.mw_remote[key]["counter"], "Value": 1},
                               next=at + 1),
                          dict(navi, next=at + 2),
                          {"actor": "PouchContentGuestPerformer", "action": "EventTriggerRequestDeath",
                           "template": templates["death"], "next": None}]
                continue
            if len(nodes) == give_at[steps[-1][0]]:
                for s, (step, _) in enumerate(steps):
                    at = len(nodes)
                    # No get window (Link's get animation was cancelled and froze him for half a second): the item
                    # is added silently, Navi says what Link got, and the pickup goes away (the entry shortcut of
                    # _pickup_shortcut skips Link's get animation)
                    flow, navi = say(flow, step)
                    if step == small_key:
                        add = [{"actor": self.KEY_ACTION[0], "action": self.KEY_ACTION[1], "template": templates["key"]}]
                    else:
                        add = [{"actor": self.POUCH_ACTION[0], "action": self.POUCH_ACTION[1],
                                "template": templates["add"], "set": {"Actor": thing}}
                               for thing in [step] + ([SMALL_CONTAINERS[step]] if s == 0 and step in SMALL_CONTAINERS
                                                      else [])]
                    nodes.append({"actor": sa[0], "action": sa[1], "template": templates["set_string"],
                                  "set": {"GameDataName": self.PICKUP_NAME, "Value": step}, "next": at + 1})
                    for node in add:
                        nodes.append(dict(node, next=len(nodes) + 1))
                    nodes += [dict(navi, next=len(nodes) + 1),
                              {"actor": "PouchContentGuestPerformer", "action": "EventTriggerRequestDeath",
                               "template": templates["death"], "next": None}]
        for number, (chain, questions) in enumerate(blocks):
            start = len(nodes)
            fixes = sorted({t[1] for _, yes, no in questions for t in (yes, no)
                            if isinstance(t, tuple) and t[0] == "fix"})
            container = SMALL_CONTAINERS.get(chain[0][0])
            # a weapon (bow, slingshot) dropped by a Skulltula: a pickup of its small bag with the weapon's look
            # (patch.WEAPON_DROPS; a bow pickup froze Link in the get animation [game]): the fix gives both
            weapon = chain[0][1].startswith("Weapon_")
            head = 2 if weapon else 1
            fix_at, at = {}, start + head + len(questions)
            for s in fixes:
                fix_at[s] = at
                at += 4 + (1 if s == 0 and container else 0)
            nxt = "old" if number == len(blocks) - 1 else at

            def target(t, start=start, fix_at=fix_at, head=head):
                if t == "old":
                    return "old"
                return start + head + t[1] if t[0] == "q" else fix_at[t[1]]

            if weapon:  # its drop: the small bag with the weapon's look (patch.WEAPON_DROPS)
                nodes.append({"actor": sq[0], "query": sq[1], "template": templates["string"],
                              "set": {"GameDataName": self.PICKUP_NAME, "Value": container},
                              "cases": {0: fix_at[0], 1: start + 1}})
            nodes.append({"actor": sq[0], "query": sq[1], "template": templates["string"],
                          "set": {"GameDataName": self.PICKUP_NAME, "Value": chain[-1][0]},
                          "cases": {0: start + head, 1: nxt}})
            for step, yes, no in questions:
                nodes.append({"actor": pq[0], "query": pq[1], "template": templates["has"], "set": {"Actor": step[1]},
                              "cases": {0: target(yes), 1: target(no)}})
            for s in fixes:
                at = fix_at[s]
                extra = s == 0 and container
                # the steps of GetPouchContent (name, window set-up, window, add), then past the item's own add.
                # Calling GetPouchContent:GetPouchContentByActorName from here crashed the game (evfl
                # "pActor != NULL"); a bare add + window gave the Hookshot but froze Link with the bow [game]
                nodes += [{"actor": sa[0], "action": sa[1], "template": templates["set_string"],
                           "set": {"GameDataName": self.PICKUP_NAME, "Value": chain[s][0]}, "next": at + 1},
                          {"actor": self.POUCH_ACTION[0], "action": self.SET_FOR_WINDOW, "template": templates["window"],
                           "set": {"Actor": chain[s][0]}, "next": at + 2},
                          {"copy_event": window, "next": at + 3},
                          {"actor": self.POUCH_ACTION[0], "action": self.POUCH_ACTION[1], "template": templates["add"],
                           "set": {"Actor": chain[s][0]}, "next": at + 4 if extra else {"event": after}}]
                if extra:  # see SMALL_CONTAINERS
                    nodes.append({"actor": self.POUCH_ACTION[0], "action": self.POUCH_ACTION[1],
                                  "template": templates["add"], "set": {"Actor": container},
                                  "next": {"event": after}})
        pots_entry = _flowchart_full(flow)["n_events"] + self.WAIT_FRAMES  # past the waits (the nodes are appended)
        new, _ = insert_flow(flow, None, nodes, before=window)
        return new, pots_entry

    def _pickup_shortcut(self, flow: bytes, templates: dict, window_add: int, pots_entry: int) -> bytes:
        """At the start of Dm_SY_Get: the item of a shuffled object goes straight to the simple pickup path
        (PouchAddItem, event 9), so Link does not play the get animation. The pickup's name is read first, after a few
        frames; a pickup tracked one by one then goes to the pots' questions (past their own waits), the others add their
        item at once. The event ends right after the pickup is removed (its length is how long Link is held)."""
        from .formats.evfl import ensure_actor_member, insert_flow

        own, generic = sorted(self.pot_own), sorted(self.pot_generic)
        names = own + generic
        if not names:
            return flow
        sq = ("GameDataActor", "EventQueryIsGameDataString64")
        flow = ensure_actor_member(flow, sq[0], "query", sq[1])
        waits = self.WAIT_FRAMES
        nodes: list[dict] = [{"copy_event": 9, "next": 1}]
        nodes += [{"actor": "EventSystemActor", "action": "EventWait", "template": templates["wait"],
                   "next": k + 2} for k in range(waits)]
        first = len(nodes)
        tail = first + len(names)  # the pots' generic pickups: add its item (the pickup's own), say it, go away
        for i, pickup in enumerate(names):
            if pickup in self.pot_generic:
                yes = tail + 3 * generic.index(pickup)
            else:
                yes = {"event": pots_entry}
            nodes.append({"actor": sq[0], "query": sq[1], "template": templates["string"],
                          "set": {"GameDataName": self.PICKUP_NAME, "Value": pickup},
                          "cases": {0: yes, 1: first + i + 1 if i + 1 < len(names) else "old"}})
        for pickup in generic:
            at = len(nodes)
            flow, navi = self._fast_navi_node(flow, f"pot:{self.pot_generic[pickup]}")
            nodes += [{"copy_event": window_add, "next": at + 1}, dict(navi, next=at + 2),
                      {"actor": "PouchContentGuestPerformer", "action": "EventTriggerRequestDeath",
                       "template": templates["death"], "next": None}]
        flow, _ = insert_flow(flow, "Dm_SY_Get", nodes)
        return flow

    def _progressive_ground(self, flow: bytes, steps: tuple[int, int, int]) -> tuple[bytes, list[str]]:
        from .formats.evfl import (ensure_actor_member, event_params, find_action, find_action_event, find_query,
                                   insert_flow)
        from .tools.events import event_line

        window, add_own, before = steps
        if "EventTriggerAddOwnToPouch" not in event_line(flow, add_own)[0] or \
                event_line(flow, add_own)[1] != [before] or "OpenGetWindow" not in event_line(flow, window)[0]:
            raise KeyError("pickup script: unexpected steps")
        folder = self.romfs / "Event" / "EventFlow"
        load = lambda n: self.codec.decompress(folder / f"{n}.bfevfl.zs")
        dampe, door, timeline, pouch, egg = (load(n) for n in (self.DAMPE_FLOW, "DoorOfTime", self.TIMELINE_TEMPLATE,
                                                              self.POUCH_TEMPLATE, self.REMOVE_TEMPLATE[0]))
        pq, gq = ("PouchSystemActor", "EventQueryIsExistInPouch"), ("GameDataActor", "EventQueryIsGameDataBool")
        ga = ("GameDataActor", "EventTriggerSetGameDataBool")
        for actor, kind, member in ((pq[0], "query", pq[1]), (gq[0], "query", gq[1]), (ga[0], "action", ga[1]),
                                    (self.POUCH_ACTION[0], "action", self.POUCH_ACTION[1])):
            flow = ensure_actor_member(flow, actor, kind, member)
        remove_at = find_action_event(egg, *self.POUCH_ACTION, "Actor", self.REMOVE_TEMPLATE[1])
        templates = {"has": (dampe, find_query(dampe, *pq)), "flag": (door, find_query(door, *gq)),
                     "set": (timeline, find_action(timeline, *ga)), "add": (pouch, find_action(pouch, *self.POUCH_ACTION)),
                     "remove": (egg, event_params(egg, remove_at))}
        strings = load(self.STRING_TEMPLATE)
        # a query whose GameDataName is written in the step (the first one of the file reads an argument)
        line = event_line(strings, self.STRING_QUERY)[0]
        if "EventQueryIsGameDataString64" not in line or "'Scrub_Business_TempItemName_00'" not in line:
            raise KeyError(f"{self.STRING_TEMPLATE}: unexpected step {self.STRING_QUERY}")
        templates["string"] = (strings, event_params(strings, self.STRING_QUERY))
        templates["set_string"] = (strings, find_action(strings, "GameDataActor", "EventTriggerSetGameDataString64"))
        get = load("Dm_SY_Get")  # EventSystemActor.EventWait, Frames 1
        templates["wait"] = (get, find_action(get, "EventSystemActor", "EventWait"))
        templates["death"] = (get, find_action(get, "PouchContentGuestPerformer", "EventTriggerRequestDeath"))
        boss = load(self.WINDOW_TEMPLATE[0])  # SetForGetWindow with a written Actor (GetPouchContent's reads an argument)
        line = event_line(boss, self.WINDOW_TEMPLATE[1])[0]
        if self.SET_FOR_WINDOW not in line or "'Item_Arrow_Light'" not in line:
            raise KeyError(f"{self.WINDOW_TEMPLATE[0]}: unexpected step {self.WINDOW_TEMPLATE[1]}")
        templates["window"] = (boss, event_params(boss, self.WINDOW_TEMPLATE[1]))
        flow, pots_entry = self._ground_pre_add(flow, window, before, templates)
        if window == 11:
            flow = self._pickup_shortcut(flow, templates, add_own, pots_entry)
        nodes: list[dict] = []

        def owned(step: list[str], yes, no) -> dict:
            # a weapon (bow, slingshot) stays in the pouch after its upgrades; the others are replaced by them
            if step[1].startswith("Weapon_"):
                return {"actor": pq[0], "query": pq[1], "template": templates["has"], "set": {"Actor": step[1]},
                        "cases": {0: yes, 1: no}}
            return {"actor": gq[0], "query": gq[1], "template": templates["flag"],
                    "set": {"GameDataName": f"IsGet.{step[0]}"}, "cases": {0: yes, 1: no}}

        for number, chain in enumerate(self.ground_chains):
            start, n, last = len(nodes), len(chain), chain[-1]
            container = SMALL_CONTAINERS.get(chain[0][0])
            # layout: question "last step?", n-1 questions, n-1 fixes of 3 actions, the weapon's container
            fixes = start + n
            extra = fixes + 3 * (n - 1)
            after = "old" if number == len(self.ground_chains) - 1 else extra + (1 if container else 0)
            nodes.append({"actor": pq[0], "query": pq[1], "template": templates["has"], "set": {"Actor": last[1]},
                          "cases": {0: start + 1, 1: after}})
            for i, step in enumerate(chain[:-1]):
                yes = start + 2 + i if i + 1 < n - 1 else after
                nodes.append(owned(step, yes, fixes + 3 * i))
            for i, step in enumerate(chain[:-1]):
                at = fixes + 3 * i
                nodes += [{"actor": self.POUCH_ACTION[0], "action": self.POUCH_ACTION[1],
                           "template": templates["remove"], "set": {"Actor": last[0]}, "next": at + 1},
                          {"actor": ga[0], "action": ga[1], "template": templates["set"],
                           "set": {"GameDataName": f"IsGet.{last[0]}", "Value": 0}, "next": at + 2},
                          {"actor": self.POUCH_ACTION[0], "action": self.POUCH_ACTION[1],
                           "template": templates["add"], "set": {"Actor": step[0]},
                           "next": extra if container and i == 0 else after}]
            if container:  # see SMALL_CONTAINERS
                nodes.append({"actor": self.POUCH_ACTION[0], "action": self.POUCH_ACTION[1],
                              "template": templates["add"], "set": {"Actor": container}, "next": after})
        if not nodes:
            return flow, ["pot pickups: " + ", ".join(sorted(self.pot_own))]
        new, _ = insert_flow(flow, None, nodes, before=before)
        return new, ["progressive ground items: " + ", ".join("/".join(s[0] for s in c) for c in self.ground_chains)
                     + ("; pots: " + ", ".join(sorted(self.pot_own)) if self.pot_own else "")]

    # Per-level shop articles of a PC-built mod (shop_levels): the article is the step Link gets, the shop adds it.
    # In DisplayShop, right after every add (EventTriggerGetItemAtShop 16 / 156 / 461, EventTriggerShopItemPutInPouch
    # 144 / 250; bottles aside): a weapon bought gets its small bag, and the place bought gets its saved flag "sold"
    # (the shop by its merchant's <area>_Shop_Talking flag, true during the purchase; the place by the item bought,
    # Shop_SelectItemName, a step of its chain; two places of one chain in a shop: the first one not sold yet).
    # EventQueryCheckShopSelectItemName answers the item's kind (2 seeds, 3 arrows, 4 bombs, 5 bottle), not its index
    # in the list: a check on it never matched, the place stayed for sale [game].
    # Before (first try, [game]): the article sold the last step and the script gave the right one instead of the
    # shop's add: the article could then be bought forever (that add also marks it sold); taking the last step
    # back after the add kept its capacity (ExpansionAvility: 50 arrows, 1000 rupees) and lost the smaller bag.
    shop_sold: list = []  # [{"talking", "steps", "flag"}]
    SHOP_FLOW = "DisplayShop"
    # {step after the add: the add steps leading to it}: 430 joins 461 and 16 (through Dm_SY_Get:CheckHeart_Shop, 462)
    SHOP_AFTER_ADD = {430: (461, 462), 277: (156,), 248: (144,), 254: (250,)}

    def _shop_sold_flags(self, flow: bytes) -> tuple[bytes, list[str]]:
        from .formats.evfl import (_flowchart_full, ensure_actor_member, event_params, find_action, find_query,
                                   insert_flow)
        from .tools.events import event_line

        n_events = _flowchart_full(flow)["n_events"]
        for after, adds in self.SHOP_AFTER_ADD.items():
            preds = sorted(i for i in range(n_events) if after in event_line(flow, i)[1])
            if preds != sorted(adds):
                raise KeyError(f"{self.SHOP_FLOW}: unexpected purchase steps before {after} ({preds})")
        folder = self.romfs / "Event" / "EventFlow"
        load = lambda n: self.codec.decompress(folder / f"{n}.bfevfl.zs")
        door, timeline, pouch, strings = (load(n) for n in (
            "DoorOfTime", self.TIMELINE_TEMPLATE, self.POUCH_TEMPLATE, self.STRING_TEMPLATE))
        gq, ga = ("GameDataActor", "EventQueryIsGameDataBool"), ("GameDataActor", "EventTriggerSetGameDataBool")
        sq = ("GameDataActor", "EventQueryIsGameDataString64")
        for actor, kind, member in ((gq[0], "query", gq[1]), (ga[0], "action", ga[1]), (sq[0], "query", sq[1]),
                                    (self.POUCH_ACTION[0], "action", self.POUCH_ACTION[1])):
            flow = ensure_actor_member(flow, actor, kind, member)
        if "'Scrub_Business_TempItemName_00'" not in event_line(strings, self.STRING_QUERY)[0]:
            raise KeyError(f"{self.STRING_TEMPLATE}: unexpected step {self.STRING_QUERY}")
        t = {"flag": (door, find_query(door, *gq)), "set": (timeline, find_action(timeline, *ga)),
             "add": (pouch, find_action(pouch, *self.POUCH_ACTION)),
             "string": (strings, event_params(strings, self.STRING_QUERY))}

        def nodes_for() -> list[dict]:
            nodes: list[dict] = []
            # a weapon bought: its small bag (the shop only adds the weapon)
            for weapon, bag in SMALL_CONTAINERS.items():
                at = len(nodes)
                nodes += [{"actor": sq[0], "query": sq[1], "template": t["string"],
                           "set": {"GameDataName": "Shop_SelectItemName", "Value": weapon},
                           "cases": {0: at + 1, 1: at + 2}},
                          {"actor": self.POUCH_ACTION[0], "action": self.POUCH_ACTION[1], "template": t["add"],
                           "set": {"Actor": bag}, "next": at + 2}]
            for number, place in enumerate(self.shop_sold):
                # this shop? the item bought one of the chain's steps? the place not sold yet? -> sold, done
                at, m = len(nodes), len(place["steps"])
                nxt = "old" if number == len(self.shop_sold) - 1 else at + m + 3
                nodes.append({"actor": gq[0], "query": gq[1], "template": t["flag"],
                              "set": {"GameDataName": place["talking"]}, "cases": {0: at + 1, 1: nxt}})
                for j, step in enumerate(place["steps"]):
                    nodes.append({"actor": sq[0], "query": sq[1], "template": t["string"],
                                  "set": {"GameDataName": "Shop_SelectItemName", "Value": step},
                                  "cases": {0: at + m + 1, 1: at + j + 2 if j + 1 < m else nxt}})
                nodes += [{"actor": gq[0], "query": gq[1], "template": t["flag"],
                           "set": {"GameDataName": place["flag"]}, "cases": {0: nxt, 1: at + m + 2}},
                          {"actor": ga[0], "action": ga[1], "template": t["set"],
                           "set": {"GameDataName": place["flag"], "Value": 1}, "next": "old"}]
            return nodes

        for before in self.SHOP_AFTER_ADD:
            flow, _ = insert_flow(flow, None, nodes_for(), before=before)
        return flow, [f"shop places marked sold after a purchase: {len(self.shop_sold)}"]

    # merchant copies of the per-level shops (shop_levels): [{"name", "keeper", "file", "list"}]
    merchant_variants: list = []
    extra_saved_bools: list = []
    trap_open_flags: dict = {}  # {former trap chest hash: its saved Bool} (_remove_ice_trap callers, _write_gamedata)
    silent_pickups: dict = {}  # {pickup actor: IsGet flag}: rupees of shuffled objects, taken without stopping
    SEEN_STRUCT = 0x41F3E410   # GameData struct (name unknown) of "picked up once", one Bool per actor [game]
    pot_own: dict = {}  # {pickup actor: (item, saved flag)}: pots tracked one by one (patch.pot_own_pickups)
    # multiworld, another player's item in a gift or on the ground (multiworld.slot_patch "mw_remote"):
    # {key (multiworld.remote_actor): {"owner", "item", "counter", "kind"}}, and {pickup actor: key}
    mw_remote: dict = {}
    mw_pickups: dict = {}
    pot_generic: dict = {}  # {pickup actor: item}: the other pots' pickups, shared by the pots holding the item
    extra_bool_exps: dict = {}

    def _write_merchant_variants(self, out_romfs: Path) -> dict[str, dict[str, dict]]:
        """A copy of the merchant's pack (as built, its own list edited) with an ActorParam whose $parent is the
        merchant's and whose ShopRef is its own list, like Npc_Kokiri_001_Shop_Child_ShortStock; RSDB rows copied
        from the merchant (ActorName stays the merchant's: same talk scripts)."""
        from . import ainb_graph
        from .formats.sarc import Sarc

        rsdb: dict[str, dict[str, dict]] = {"ActorInfo": {}, "GameActorInfo": {}}
        for v in self.merchant_variants:
            keeper, name = v["keeper"], v["name"]
            src = self.romfs / "Pack" / "Actor" / f"{keeper}.pack.zs"
            built = out_romfs / "Pack" / "Actor" / f"{keeper}.pack.zs"
            raw = self.codec.decompress(built if built.exists() else src)
            margin = self.restbl.get(f"Pack/Actor/{keeper}.pack") - len(self.codec.decompress(src))
            sarc = Sarc(raw)
            version = byml_version(sarc.files[v["file"]])
            shop_file = f"Component/ShopParam/{name}.game__component__ShopParam.bgyml"
            files = {f"Actor/{name}.engine__actor__ActorParam.bgyml": write_byml(
                         {"$parent": f"Work/Actor/{keeper}.engine__actor__ActorParam.gyml",
                          "Components": {"ShopRef": "?" + shop_file}}, version),
                     shop_file: write_byml(v["list"], version)}
            for inner, data in files.items():
                sarc.files[inner] = data
                sarc.align.setdefault(inner, 8)
                known = self.restbl.get(inner) if self.restbl.has(inner) else 0
                self.restbl.set(inner, max(known, len(data) + ainb_graph.INNER_MARGIN))
            data = sarc.to_bytes()
            rel = f"Pack/Actor/{name}.pack"
            self.restbl.set(rel, len(data) + max(margin, 0x1000))
            dest = out_romfs / (rel + ".zs")
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(self.codec.compress(dest.name, data))
            rsdb["ActorInfo"][name] = {"__new": True, "__copy_from": keeper}
            rsdb["GameActorInfo"][name] = {"__new": True, "__copy_from": keeper}
        return rsdb

    # an actor with this tag is not preloaded when the object dropping it loads, only created when it drops (the game's
    # own chest items have it). The preload pool holds 38 different drops; past it, later drops never came out, a Gold
    # Skulltula's token included [game]
    NO_PRELOAD_TAG = "skipDropPreLoad"

    def _write_actor_tags(self, copies: dict[str, str], out_romfs: Path,
                          no_preload: tuple[str, ...] = ()) -> list[str]:
        """Tags of new actors, copied from other ones ({new: source}) in the RSDB Tag table. A merchant copy
        without its keeper's `NpcThroughGround` fell through the floor when Link talked to it (Zora shop)."""
        from .formats.tagtable import copy_actor_tags

        path = next((self.romfs / "RSDB").glob("Tag.Product.*.rstbl.byml.zs"))
        raw = self.codec.decompress(path)
        root = read_byml(raw)
        copy_actor_tags(root, copies, self.NO_PRELOAD_TAG, no_preload)
        new = write_byml(root, byml_version(raw))
        rel = path.relative_to(self.romfs).as_posix()
        self.restbl.resize_like(rel[:-3], len(raw), len(new))
        dest = out_romfs / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(self.codec.compress(path.name, new))
        return [f"RSDB Tag: tags of {len(copies)} new actors copied, {len(no_preload)} drops not preloaded"]

    # course de Dampé : la sortie de la salle d'arrivée demande le Grappin, qui est dans le coffre de la course
    # (mélangé : on peut l'ouvrir sans recevoir le Grappin). Après ce coffre (état OpenedHookShot), parler à
    # Dampé ne fait que conseiller le Grappin (SuggestExit, étape 260) ; sans Grappin ni Super Grappin, il
    # ramène Link dehors : copie du changement de zone de la chute (étape 70 : Graveyard_Adult, point 4)
    DAMPE_FLOW = "MiniGame_DampeRace"
    DAMPE_SUGGEST_EXIT, DAMPE_WARP, DAMPE_RETRY = 260, 70, 264

    def _dampe_edits(self, flow: bytes) -> tuple[bytes, list[str]]:
        """Every change made to Dampé's race script: the "Hookshot given" flag (given_flags), then the exit without
        the Hookshot. Also applied to the Archipelago copies of its chest event (`_write_keep_copies`): a copy made
        from the vanilla file never set OoTRR.DampeHookshot, so the race stayed at its first prize (no Heart Piece)."""
        report: list[str] = []
        if self.given_flags:
            flow, report = self._given_flag(flow, self.DAMPE_FLOW, *self.DAMPE_GIVEN)
        flow, exit_report = self._dampe_exit(flow)
        report += exit_report
        if self.dampe_single_race:
            flow, single_report = self._dampe_single_race(flow)
            report += single_report
        return flow, report

    # Both chests in one race (setting dampe_single_race). They stand at the same place and the race's module
    # (UnderTheGrave_Prefab_6971) shows the one Minigame_DampeRace_TreasureBoxState names, so once the Hookshot chest
    # is opened the state moves to the Heart Piece chest, which takes its place. Step 76 is the end of the chest's
    # script (also reached for the other chests), step 216 the game's own "set AppearHeartPiece".
    dampe_single_race = False  # setting dampe_single_race
    DAMPE_CHEST_END, DAMPE_SHOW_HEART = 76, 216

    def _dampe_single_race(self, flow: bytes) -> tuple[bytes, list[str]]:
        from .formats.evfl import ensure_actor_member, find_query, insert_flow
        from .tools.events import event_line

        if "AppearHeartPiece" not in event_line(flow, self.DAMPE_SHOW_HEART)[0]:
            raise KeyError(f"{self.DAMPE_FLOW}: unexpected Heart Piece chest step")
        gd = "GameDataActor"
        flow = ensure_actor_member(flow, gd, "query", "EventQueryIsGameDataEnum")
        state = (flow, find_query(flow, gd, "EventQueryIsGameDataEnum"))
        flag = (flow, find_query(flow, gd, "EventQueryIsGameDataBool"))
        new, report = insert_flow(flow, None, [
            {"actor": gd, "query": "EventQueryIsGameDataEnum", "template": state,
             "set": {"GameDataName": "Minigame_DampeRace_TreasureBoxState", "Value": "OpenedHookShot"},
             "cases": {0: 1, 1: "old"}},
            {"actor": gd, "query": "EventQueryIsGameDataBool", "template": flag,
             "set": {"GameDataName": "UnderTheGrave_DampeRace_HeartGeted"}, "cases": {0: "old", 1: 2}},
            {"copy_event": self.DAMPE_SHOW_HEART, "next": "old"}], before=self.DAMPE_CHEST_END)
        return new, report + [f"{self.DAMPE_FLOW}: the Heart Piece chest follows the Hookshot chest"]

    def _dampe_exit(self, flow: bytes) -> tuple[bytes, list[str]]:
        from .formats.evfl import find_query, insert_flow
        from .tools.events import event_line

        if "MiniGame_DampeRace_End" not in event_line(flow, 68)[0] or                 "Graveyard_Adult" not in event_line(flow, 70)[0] or "SuggestExit" not in event_line(flow, 260)[0] or                 "RetryCheck" not in event_line(flow, 264)[0]:
            raise KeyError(f"{self.DAMPE_FLOW} : étapes de la sortie inattendues")
        ask = (flow, find_query(flow, "PouchSystemActor", "EventQueryIsExistInPouch"))
        # with a Hookshot, the game's "race again?" question (step 264) instead of the advice to use it: talking to
        # him could no longer send Link back to the start (reported 2026-12-17)
        retry = {"event": self.DAMPE_RETRY}
        nodes = [{"actor": "PouchSystemActor", "query": "EventQueryIsExistInPouch", "template": ask,
                  "set": {"Actor": "Item_Longshot"}, "cases": {0: retry, 1: 1}},
                 {"actor": "PouchSystemActor", "query": "EventQueryIsExistInPouch", "template": ask,
                  "set": {"Actor": "Item_Hookshot"}, "cases": {0: retry, 1: 2}},
                 # copie autonome du changement de zone de la chute (Graveyard_Adult, point 4), puis fin du script.
                 # Un saut direct à l'étape 71 (soin -> changement de zone -> fin de course, dans une branche
                 # parallèle d'un autre point d'entrée) faisait planter le moteur de scripts (constaté en jeu)
                 {"copy_event": self.DAMPE_WARP, "next": None}]
        new, report = insert_flow(flow, None, nodes, before=self.DAMPE_SUGGEST_EXIT)
        return new, report + [f"{self.DAMPE_FLOW}: sortie sans Grappin après le coffre de la course"]

    # Market potion shop (child): after giving the bottle, the keeper starts the bug-catch tutorial (challenge
    # Market_Item_Bottle_TutorialEvent, step "Playing", a minigame with a no-escape area) and the door's AI
    # (Obj_Door_ShopMedicine_9089 module) only opens from inside once Market_Item_Bottle_TutorialEvent_Cleared is
    # set, which only catching the bug in a bottle does. With the gift shuffled, Link may have no bottle: softlock.
    # Fix: at the step that starts the challenge, without an empty bottle (PouchSystemActor.EventQueryIsAnyBottleEmpty,
    # as the Deku Scrubs), set the Cleared flag instead (copy of the step that sets ..._Started) and end there, so the
    # minigame does not start and the door opens; with one, the vanilla minigame.
    # The bug (Animal_Insect "Item_Bottle_TutorialEvent", logic module Market_Child_Prefab_f039: present while
    # ..._Started and not ..._Insect_Delete) can be bottled any time, but the shopkeeper only reacts (scene
    # Item_Bottle_TutorialEvent_Animal_Insect_GetEvent: Red Potion, Insect_Delete) while the challenge is Playing:
    # caught later, nothing happened (reported in game 2026-11-29). So a later talk (entry
    # Item_Bottle_TutorialEvent_Talk, ..._Started true) with the bug still there and an empty bottle starts the
    # minigame (copy of the Playing step) before his line [files].
    BOTTLE_TUTORIAL_FLOW = "Npc_Hylia_020_Shop_Child"
    BOTTLE_TUTORIAL_FLAG = "Market_Item_Bottle_TutorialEvent_"
    BOTTLE_TUTORIAL_TALK = "Item_Bottle_TutorialEvent_Talk"
    BOTTLE_EMPTY_QUERY = ("PouchSystemActor", "EventQueryIsAnyBottleEmpty", "Enemy_Scrub_Business_Common")
    BOTTLE_SHOP_TALK = "Talk"  # his shop talk, used once the tutorial is cleared
    BOTTLE_LATER_LINE = "Talk_115"  # "If you're looking for the bug... use the empty bottle"

    def _skip_bottle_tutorial(self, flow: bytes) -> tuple[bytes, list[str]]:
        from .formats.evfl import ensure_actor_member, find_action_event, find_query, insert_flow
        from .tools.events import event_line, trace

        flag = self.BOTTLE_TUTORIAL_FLAG
        started = find_action_event(flow, "GameDataActor", "EventTriggerSetGameDataBool", "GameDataName", flag + "Started")
        playing = find_action_event(flow, "ChallengeSystemActor", "EventExecuteProgressChallengeStep", "StepName", "Playing")
        # the later talk: "..._Started?" of the talk entry, its "yes" case
        asked = [int(line.split(":", 1)[0]) for line in trace(flow, self.BOTTLE_TUTORIAL_TALK)
                 if "EventQueryIsGameDataBool" in line and f"'{flag}Started'" in line]
        if started is None or playing is None or len(asked) != 1:
            raise KeyError(f"{self.BOTTLE_TUTORIAL_FLOW}: bottle tutorial steps not found")
        cases = dict(re.findall(r"\((\d+), (\d+)\)", event_line(flow, asked[0])[0].split("cas=", 1)[1]))
        later = int(cases["0"])
        actor, query, source = self.BOTTLE_EMPTY_QUERY
        src = self.codec.decompress(self.romfs / "Event" / "EventFlow" / f"{source}.bfevfl.zs")
        door = self.codec.decompress(self.romfs / "Event" / "EventFlow" / "DoorOfTime.bfevfl.zs")
        empty = (src, find_query(src, actor, query) or 0)
        bool_q = (door, find_query(door, "GameDataActor", "EventQueryIsGameDataBool"))
        flow = ensure_actor_member(flow, actor, "query", query)
        flow = ensure_actor_member(flow, "GameDataActor", "query", "EventQueryIsGameDataBool")
        new, report = insert_flow(flow, None, [
            {"actor": actor, "query": query, "template": empty, "cases": {0: "old", 1: 1}},
            {"copy_event": started, "set": {"GameDataName": flag + "Cleared"}, "next": "after"}], before=playing)
        new, more = insert_flow(new, None, [
            {"actor": "GameDataActor", "query": "EventQueryIsGameDataBool", "template": bool_q,
             "set": {"GameDataName": flag + "Insect_Delete"}, "cases": {0: "old", 1: 1}},
            {"actor": actor, "query": query, "template": empty, "cases": {0: 2, 1: "old"}},
            {"copy_event": playing, "next": "old"}], before=later)
        # Once ..._Cleared is set (no bottle at the first talk), he talks through his shop entry (Talk) and the
        # bug only scares him: his scene needs ..._Cleared false (BoolExp Market_Item_Bottle_TutorialEvent_
        # Before_Clear) [game 2026-11-29: caught later, he panicked]. So his shop talk, with the tutorial started,
        # the bug still there and an empty bottle: ..._Cleared false again, the minigame, his "use the bottle" line.
        line = find_action_event(new, "Npc_EventStarter", "EventTalk", "MessageId",
                                 f"EventFlowMsg/{self.BOTTLE_TUTORIAL_FLOW}:{self.BOTTLE_LATER_LINE}")
        if line is None:
            raise KeyError(f"{self.BOTTLE_TUTORIAL_FLOW}: line {self.BOTTLE_LATER_LINE} not found")
        new, shop = insert_flow(new, self.BOTTLE_SHOP_TALK, [
            {"actor": "GameDataActor", "query": "EventQueryIsGameDataBool", "template": bool_q,
             "set": {"GameDataName": flag + "Started"}, "cases": {0: 1, 1: "old"}},
            {"actor": "GameDataActor", "query": "EventQueryIsGameDataBool", "template": bool_q,
             "set": {"GameDataName": flag + "Insect_Delete"}, "cases": {0: "old", 1: 2}},
            {"actor": actor, "query": query, "template": empty, "cases": {0: 3, 1: "old"}},
            {"copy_event": started, "set": {"GameDataName": flag + "Cleared", "Value": 0}, "next": 4},
            {"copy_event": playing, "next": 5},
            {"copy_event": line, "next": None}])
        return new, report + more + shop + [f"{self.BOTTLE_TUTORIAL_FLOW}: bug-catch tutorial only with an empty "
                                            "bottle (door opens without one; a later talk with one starts it)"]

    # Tower collapse: after Ganondorf (InsideGanonCastle_Dungeon_BossDie_1) the script reserves the change to the map
    # CrumblingGanonCastle; the escape (its own quest, EscapeFromCrumblingGanonCastle) ends at a door to Ganon's arena
    # whose values are the ones below. The flag is the one its way out sets (Dm_SY_BancChangeGo, look of the arena
    # before the fight). Nothing in the arena reads the escape quest or the other flags of the tower.
    COLLAPSE_FLOW = "Defeat_Ganon"
    COLLAPSE_BANC = "CrumblingGanonCastle"
    COLLAPSE_WARP = {"NextBanc": "FinalBattleField", "NextStartPos": "FinalBattleField_Entrance",
                     "BootEventName": "InsideGanonCaslte_Dungeon_Escape",
                     "EventStarterName": "FinalBattleField_Entrance"}
    COLLAPSE_FLAG = "FinalBattleField_ChangeENVForBeforeBattle"
    skip_collapse = False  # setting skip_tower_collapse

    def _skip_tower_collapse(self, flow: bytes) -> tuple[bytes, list[str]]:
        """After Ganondorf, straight to Ganon's arena (the step that changes the map, replaced with a copy)."""
        from .formats.evfl import find_action_event, insert_flow

        warp = find_action_event(flow, *self.WARP_ACTION, "NextBanc", self.COLLAPSE_BANC)
        # any step that sets a Bool to true, copied for the flag
        set_true = find_action_event(flow, "GameDataActor", "EventTriggerSetGameDataBool", "GameDataName",
                                     "InsideGanonCastele_Dungeon_Ganondorf_Die")
        if warp is None or set_true is None:
            raise KeyError(f"{self.COLLAPSE_FLOW}: steps after Ganondorf not found")
        new, report = insert_flow(flow, None, [
            {"copy_event": set_true, "set": {"GameDataName": self.COLLAPSE_FLAG}, "next": 1},
            {"copy_event": warp, "set": dict(self.COLLAPSE_WARP), "next": "after"}], before=warp)
        return new, report + [f"{self.COLLAPSE_FLOW}: tower collapse skipped (straight to Ganon's arena)"]

    # Free Scarecrow (setting free_scarecrow). Taking out the ocarina runs Dm_SY_Ocarina:EntryPoint0 (free play). After
    # the Scarecrow's Song, PlayAuto asks GameSystemActor.EventQueryCheckContactAreaCanCallPierre (0 = Link in no
    # AreaCanCallPierre, 1 to 16 = which spot) and AppearPierreEventTransition (asks it again) plays that spot's
    # AppearPierre_* event, which sets Appear_SCARECROW_* (Pierre present, the call areas gone). The same question is
    # asked at the start of EntryPoint0, before the ocarina is raised: in a call area, straight to that spot's
    # appearance event (without repeating the contact-area query).
    SCARECROW_FLOW = "Dm_SY_Ocarina"
    SCARECROW_ENTRY = "EntryPoint0"
    SCARECROW_TRANSITION = "AppearPierreEventTransition"
    SCARECROW_QUERY = ("GameSystemActor", "EventQueryCheckContactAreaCanCallPierre")
    SCARECROW_SPOTS = 16
    free_scarecrow = False  # setting free_scarecrow
    ignore_b_on_choices = False  # setting ignore_b_on_choices

    def _free_scarecrow(self, flow: bytes) -> tuple[bytes, list[str]]:
        """Pierre appears as soon as the ocarina is out in one of his call areas (no Scarecrow's Song)."""
        from .formats.evfl import entry_event, insert_flow, switch_cases

        transition = entry_event(flow, self.SCARECROW_TRANSITION)
        transitions = switch_cases(flow, transition)
        # Use the first query's result directly; the generic transition asks for the contact area again.
        cases = {0: "old", **{spot: {"event": transitions[spot]}
                              for spot in range(1, self.SCARECROW_SPOTS + 1)}}
        new, report = insert_flow(flow, self.SCARECROW_ENTRY, [
            {"actor": self.SCARECROW_QUERY[0], "query": self.SCARECROW_QUERY[1], "cases": cases}])
        return new, report + [f"{self.SCARECROW_FLOW}: Pierre appears when the ocarina is taken out (free_scarecrow)"]

    # Short Ocarina Memory Game (setting short_memory_game). The Lost Woods Skull Kids' game has three phases, kept in
    # Minigame_SkullKidSession_CurrentGradeSoundNumForSession (less than 6 / 6 / 8 once the phase before was won; the
    # query answers 0 = less, 1 = equal, 2 = greater). After a won phase the script asks the grade (steps 8 and 9) and
    # pays: phase 1 a Blue Rupee (step 201, then CloseRupeeDisplay), phase 2 a Red Rupee (202), phase 3 (step 161, Navi
    # looks, then step 35 asks Minigame_SkullKidSession_IsGetHeartPiece) the Piece of Heart (203, the gift of
    # "LW Ocarina Memory Game") or a Blue Rupee once it was given. With the setting, whatever led to the phase-1
    # Blue Rupee goes to step 161: the first phase pays what the third one does [files, 2026-12-01].
    SKULLKID_FLOW = "Npc_SkullKid_Child_02"
    SKULLKID_PHASE1_REWARD, SKULLKID_FINAL_REWARD = 201, 161
    short_memory_game = False  # setting short_memory_game

    def _short_memory_game(self, flow: bytes) -> tuple[bytes, list[str]]:
        from .formats.evfl import redirect_event
        from .tools.events import event_line

        if "Obj_Rupee_Blue" not in event_line(flow, self.SKULLKID_PHASE1_REWARD)[0] or                 "Npc_Navi.EventNaviLookAtObject" not in event_line(flow, self.SKULLKID_FINAL_REWARD)[0]:
            raise KeyError(f"{self.SKULLKID_FLOW}: reward steps not as expected")
        new, count = redirect_event(flow, self.SKULLKID_PHASE1_REWARD, self.SKULLKID_FINAL_REWARD)
        if count != 1:
            raise KeyError(f"{self.SKULLKID_FLOW}: {count} links to the phase 1 reward, expected 1")
        return new, [f"{self.SKULLKID_FLOW}: first phase pays the final reward (short_memory_game)"]

    # hints (setting `hints`, ootrr.hints): {"stones": {stone instance name: hint}, "ganon": hint or None}
    hints: dict | None = None
    # gossip stones: the script's Talk entry, with the Mask of Truth, plays InitTalk:InitTalk_GossipStone, then
    # EventTalkWithInstanceNameLabel (the stone's own message, named after its instance) [files, 2026-11-29]
    GOSSIP_FLOW = "GossipStone"
    GOSSIP_ENTRY = "Talk"
    GOSSIP_INIT = ("InitTalk", "InitTalk_GossipStone")
    GOSSIP_LABEL_TALK = ("Npc_EventStarter", "EventTalkWithInstanceNameLabel", "MstxtName", "GossipStone")
    GOSSIP_FILE = "EventFlowMsg/GossipStone.msbt"
    # Ganondorf: Defeat_Ganon:InsideGanonCastle_Dungeon_BossAppear_1 plays his scene (EventTransition
    # Dm_InsideGanonCastle_BossIn), then sets up the fight: the hint is said between the two
    GANON_FLOW = "Defeat_Ganon"
    GANON_SCENE = ("EventSystemActor", "EventTransition", "EventName", "Dm_InsideGanonCastle_BossIn")
    GANON_LABEL = "OoTRR_Hint_Ganon"
    GANON_FILE = "EventFlowMsg/Enemy_Event"  # message file of the mod's own talks (the way back), any map
    HINT_HIGHLIGHT = 0x0000  # colour of the item, the area and the player (as "morning" in the stones' clock texts)

    def _gossip_hints(self, flow: bytes) -> tuple[bytes, list[str]]:
        """Every gossip stone says its own message, Mask of Truth or not."""
        from .formats.evfl import find_action_event, insert_flow

        talk = find_action_event(flow, *self.GOSSIP_LABEL_TALK)
        if talk is None:
            raise KeyError(f"{self.GOSSIP_FLOW}: the stone's own message step was not found")
        new, report = insert_flow(flow, self.GOSSIP_ENTRY, [
            {"flow": self.GOSSIP_INIT[0], "entry": self.GOSSIP_INIT[1], "next": 1},
            {"copy_event": talk, "next": None}])
        return new, report + [f"{self.GOSSIP_FLOW}: stones say their hint without the Mask of Truth"]

    def _ganon_hint(self, flow: bytes) -> tuple[bytes, list[str]]:
        """Ganondorf's line (a system text) after his scene, before the fight."""
        from .formats.evfl import EVENT_SIZE, _flowchart_full, ensure_actor_member, find_action, find_action_event, \
            insert_flow

        scene = find_action_event(flow, *self.GANON_SCENE)
        if scene is None:
            raise KeyError(f"{self.GANON_FLOW}: Ganondorf's scene step was not found")
        fc = _flowchart_full(flow)
        after = struct.unpack_from("<H", flow, fc["events"] + scene * EVENT_SIZE + 0x0A)[0]
        flow = ensure_actor_member(flow, "SystemTextNPC", "action", "EventTalk")
        talk_src = self.codec.decompress(self.romfs / "Event" / "EventFlow" / "GetPouchContent.bfevfl.zs")
        talk = (talk_src, find_action(talk_src, "SystemTextNPC", "EventTalk"))
        new, report = insert_flow(flow, None, [
            {"actor": "SystemTextNPC", "action": "EventTalk", "template": talk,
             "set": {"MessageId": f"{self.GANON_FILE}:{self.GANON_LABEL}"}, "next": {"event": after}}], before=after)
        return new, report + [f"{self.GANON_FLOW}: Ganondorf names the Light Arrows' area"]

    @staticmethod
    def _text_prefix(raw: bytes) -> bytes:
        """The tags at the start of a message (speaker style, colour, size)."""
        i = 0
        while i < len(raw) and raw[i] == 0x0E:
            i += 7 + struct.unpack_from("<H", raw, i + 5)[0]
        return raw[:i]

    def _hint_bytes(self, pieces: list[tuple[str, bool]], prefix: bytes = b"") -> bytes:
        from .formats.msbt import tag

        colours = [prefix[i + 7:i + 9] for i in range(len(prefix)) if prefix[i:i + 5] == tag(0, 3)[:5]
                   and prefix[i + 5:i + 7] == b"\x02\x00"]
        back = tag(0, 3, colours[-1] if colours else b"\xff\xff")
        on = tag(0, 3, struct.pack("<H", self.HINT_HIGHLIGHT))
        out = bytearray(prefix)
        for text, high in pieces:
            out += (on + text.encode() + back) if high else text.encode()
        return bytes(out)

    # the Forest Stage's sign (Lost Woods) names the two mask prizes on a second page: {location: item, or the key of
    # another player's item (mw_remote)}
    theater_prizes: dict[str, str] = {}
    THEATER_FILE = "EventFlowMsg/SignboardWood.msbt"
    THEATER_LABEL = "LostWood_001"
    THEATER_MASKS = {"LW Deku Theater Skull Mask": ("Skull Mask", "Masque de mort"),
                     "LW Deku Theater Mask of Truth": ("Mask of Truth", "Masque de vérité")}

    def _theater_text(self, language: str, sign: bytes) -> dict[str, bytes]:
        from .formats.msbt import read_labels, read_texts, tag
        from .mw_log import labeller

        french = language.endswith("fr")
        label = labeller(self.romfs, language if french else "USen")
        lines = []
        for location, names in self.THEATER_MASKS.items():
            item = self.theater_prizes.get(location)
            if item is None:
                continue
            spec = self.mw_remote.get(item)
            owner = ""
            if spec is not None:
                item = spec["item"]
                owner = self.MW_TEXT_FORBIDDEN.sub("", spec["owner"]).strip()
            name = self.MW_TEXT_FORBIDDEN.sub("", label(item)) or "???"
            if owner:
                name = f"{name} ({owner})"
            lines.append(f"{names[french]}{' :' if french else ':'} {name}")
        text = read_texts(sign)[read_labels(sign)[self.THEATER_LABEL]]
        return {self.THEATER_LABEL: text + tag(0, 4) + "\n".join(lines).encode()}

    def _hint_texts(self, language: str, gossip: bytes) -> tuple[dict[str, bytes], dict[str, bytes]]:
        """({gossip stone label: text}, {Enemy_Event label: Ganondorf's text}) in one language: French texts and
        item names in the French files, English elsewhere."""
        from .formats.msbt import read_labels, read_texts
        from .hints import segments, wrap
        from .mw_log import labeller

        french = language.endswith("fr")
        label = labeller(self.romfs, language if french else "USen")
        labels, texts = read_labels(gossip), read_texts(gossip)
        stones = {}
        for stone, hint in sorted((self.hints or {}).get("stones", {}).items()):
            if stone not in labels:
                raise KeyError(f"{self.GOSSIP_FILE}: no message {stone}")
            name = "" if hint.get("foolish") else self.MW_TEXT_FORBIDDEN.sub("", label(hint["item"]))
            pieces = wrap(segments(self._clean_hint(hint), name, french))
            stones[stone] = self._hint_bytes(pieces, self._text_prefix(texts[labels[stone]]))
        ganon = {}
        hint = (self.hints or {}).get("ganon")
        if hint:
            name = self.MW_TEXT_FORBIDDEN.sub("", label(hint["item"]))
            ganon[self.GANON_LABEL] = self._hint_bytes(wrap(segments(self._clean_hint(hint), name, french,
                                                                     ganon=True)))
        return stones, ganon

    # House of Skulltula (patch.skulltula_rewards, {count: placed item, or {"item", "owner"} for another player's
    # item in a multiworld seed}): the father's "next goal" line of each
    # count (script GatheringTokenGold, entry NextGoal) gets a page naming the reward [files, 2026-11-29]
    skulltula_rewards: dict = {}
    SKULLTULA_FILE = "EventFlowMsg/Npc_SkullDad.msbt"
    SKULLTULA_GOALS = {"10": "Talk_28", "20": "Talk_23", "30": "Talk_24", "40": "Talk_25", "50": "Talk_26",
                       "100": "Talk_27"}
    # The cursed sons (Npc_SkullChild_00N, one line "Yeaaarrgh! I'm cursed!", Talk_00) each name their own reward,
    # as in OoT. Son N stands where Npc_Hylia_0(30-N) appears once freed, and GatheringTokenGold:Reward10..50 free
    # Npc_Hylia_029..025: son 5 = 10 tokens ... son 1 = 50 [files, positions in KakarikoVillage_*_Static]
    SKULLTULA_SONS = {"10": "EventFlowMsg/Npc_SkullChild_005.msbt", "20": "EventFlowMsg/Npc_SkullChild_004.msbt",
                      "30": "EventFlowMsg/Npc_SkullChild_003.msbt", "40": "EventFlowMsg/Npc_SkullChild_002.msbt",
                      "50": "EventFlowMsg/Npc_SkullChild_001.msbt"}
    SKULLTULA_SON_LINE = "Talk_00"

    def _skulltula_texts(self, language: str, files: dict[str, bytes]) -> dict[str, dict[str, bytes]]:
        """{msbt file: {label: text}} in one language: the father's next-goal line, then a page "Reward: <item>";
        each cursed son's line, then a page "<count> tokens: <item>" (French in the French files, English
        elsewhere, as the hints)."""
        from .formats.msbt import read_labels, read_texts, tag
        from .mw_log import labeller

        french = language.endswith("fr")
        label = labeller(self.romfs, language if french else "USen")
        msbt = files[self.SKULLTULA_FILE]
        labels, texts = read_labels(msbt), read_texts(msbt)
        out: dict[str, dict[str, bytes]] = {self.SKULLTULA_FILE: {}}
        for count, item in sorted(self.skulltula_rewards.items()):
            name = self.SKULLTULA_GOALS[count]
            if name not in labels:
                raise KeyError(f"{self.SKULLTULA_FILE}: no message {name}")
            if isinstance(item, dict):  # another player's item (multiworld): its owner's name too
                item_name = self.MW_TEXT_FORBIDDEN.sub("", label(item["item"]))
                owner = self.MW_TEXT_FORBIDDEN.sub("", item["owner"]).strip() or (
                    "un autre joueur" if french else "another player")
                item_name = f"{item_name} de {owner}" if french else f"{owner}'s {item_name}"
            else:
                item_name = self.MW_TEXT_FORBIDDEN.sub("", label(item))
            words = "Récompense : " if french else "Reward: "
            pieces = [(words, False), (item_name, True), (".", False)]
            raw = texts[labels[name]]
            out[self.SKULLTULA_FILE][name] = raw + tag(0, 4) + self._hint_bytes(pieces, self._text_prefix(raw))
            son = self.SKULLTULA_SONS.get(count)
            if son:
                son_labels, son_texts = read_labels(files[son]), read_texts(files[son])
                if self.SKULLTULA_SON_LINE not in son_labels:
                    raise KeyError(f"{son}: no message {self.SKULLTULA_SON_LINE}")
                raw = son_texts[son_labels[self.SKULLTULA_SON_LINE]]
                words = f"Pour {count} crânes d'or : " if french else f"For {count} tokens: "
                pieces = [(words, False), (item_name, True), (".", False)]
                out[son] = {self.SKULLTULA_SON_LINE: raw + tag(0, 4)
                            + self._hint_bytes(pieces, self._text_prefix(raw))}
        return out

    def _clean_hint(self, hint: dict) -> dict:
        """A player's name without the characters a message cannot hold (as the multiworld chest texts)."""
        if not hint.get("player"):
            return hint
        return {**hint, "player": self.MW_TEXT_FORBIDDEN.sub("", hint["player"]).strip() or "another player"}

    def _guard_event(self, flow: bytes, guard: tuple) -> tuple[bytes, list[str]]:
        """Saute un événement (EVENT_GUARDS) tant que le drapeau est faux (0 = oui : l'événement se joue)."""
        from .formats.evfl import ensure_actor_member, find_action_event, find_query, insert_flow

        name, actor, action, param, value, flag = guard
        idx = find_action_event(flow, actor, action, param, value)
        gd, query = "GameDataActor", "EventQueryIsGameDataBool"
        flow = ensure_actor_member(flow, gd, "query", query)
        template = self.codec.decompress(self.romfs / "Event" / "EventFlow" / "DoorOfTime.bfevfl.zs")
        ask = (template, find_query(template, gd, query))
        if idx is None or ask[1] is None:
            raise KeyError(f"{name} : événement {action} {param}={value} introuvable")
        new, report = insert_flow(flow, None, [{"actor": gd, "query": query, "template": ask, "set": {"GameDataName": flag},
                                               "cases": {0: "old", 1: "after"}}], before=idx)
        return new, report + [f"{name}: {value} seulement si {flag}"]

    # fast_songs at the moat: the step of DoorOfTime_GetOcarinaOfTime that plays Dm_MelodyGet_Time (the ocarina and
    # the Song of Time) becomes: Link joins, the two items (moat_items; already given by _moat_gate with the door
    # open), the scene's flags, and with the door closed the quest step Step05 of Dm_MelodyGet_Time_After (copy of
    # step 4: the door then opens with the Song of Time). Not kept: Dm_MelodyGet_Time_After's warp of Link to the end
    # of Zelda's escape, camera, Navi and music.
    FAST_MOAT_SCENE, FAST_MOAT_STEP05 = "Dm_MelodyGet_Time", 4
    FAST_MOAT_FLAGS = ("HavePlayedEvent.Dm_MelodyGet_Time", "MelodyGet_Time_EndConversationWithZelda")

    # the moat's scene, and the steps of the progressive chain whose item is at the Ocarina of Time's location
    # (patch.progressive_moat), else []
    MOAT_SCENE = "Dm_MelodyGet_Time"
    moat_progressive: list = []

    def _progressive_moat_scene(self, flow: bytes, door_open: bool) -> tuple[bytes, list[str]]:
        """The scene adds the item when it starts, and shows its get window much later. With the door open the moat
        has already given it (_moat_gate): the scene's add is skipped, or Link would get two steps. Otherwise the add
        gives the next step. The window names the best step Link has, the one just given."""
        from .formats.evfl import (ensure_actor_member, find_action_event, find_query, find_subflow_events,
                                   insert_flow)

        item = self.moat_items[0]
        add = find_action_event(flow, *self.POUCH_ACTION, "Actor", item)
        shown = find_subflow_events(flow, "GetPouchContent", "DisplayGetByActorName", "ActorName", item)
        if add is None or len(shown) != 1:
            raise KeyError(f"{self.MOAT_SCENE}: gift of {item} not found")
        template = self.codec.decompress(self.romfs / "Event" / "EventFlow" / f"{self.DAMPE_FLOW}.bfevfl.zs")
        ask = (template, find_query(template, "PouchSystemActor", "EventQueryIsExistInPouch"))
        flow = ensure_actor_member(flow, "PouchSystemActor", "query", "EventQueryIsExistInPouch")

        def owns(pouch_name: str, yes, no) -> dict:
            return {"actor": "PouchSystemActor", "query": "EventQueryIsExistInPouch", "template": ask,
                    "set": {"Actor": pouch_name}, "cases": {0: yes, 1: no}}

        report = []
        if door_open:  # Link owns at least the first step: past the add. The other answer never happens; a question
            # keeps one real case, as the game's own scripts
            step, pouch_name = self.moat_progressive[0]
            flow, _ = insert_flow(flow, "ProgressiveMoatAdd", [
                owns(pouch_name, "after", 1), {"copy_event": add, "set": {"Actor": step}, "next": "after"}], before=add)
            report.append(f"{item}: already given at the moat, the scene's add skipped")
        else:
            flow, report = self._progressive_gift(flow, [[add, "Actor", item, self.moat_progressive]])
        nodes: list[dict] = []
        for k, (step, pouch_name) in enumerate(reversed(self.moat_progressive[1:])):
            nodes.append(owns(pouch_name, 2 * k + 1, 2 * k + 2))
            nodes.append({"copy_event": shown[0], "set": {"ActorName": step}, "next": "after"})
        nodes.append({"copy_event": shown[0], "set": {"ActorName": self.moat_progressive[0][0]}, "next": "after"})
        flow, _ = insert_flow(flow, "ProgressiveMoatShow", nodes, before=shown[0])
        return flow, report

    def _fast_moat_on(self) -> bool:
        return "Item_Melody_TimeSong" in (self.fast_songs or {})

    def _fast_moat(self, flow: bytes, door_open: bool) -> tuple[bytes, list[str]]:
        from .formats.evfl import ensure_actor_member, find_action, find_action_events, insert_flow
        from .tools.events import event_line

        folder = self.romfs / "Event" / "EventFlow"
        load = lambda n: self.codec.decompress(folder / f"{n}.bfevfl.zs")
        door, pouch, meadow = load(self.TIMELINE_TEMPLATE), load(self.POUCH_TEMPLATE), load("SacredForestMeadow")
        steps = find_action_events(flow, *self.TIMELINE_TRANSITION, self.FAST_MOAT_SCENE)
        if len(steps) != 1:
            raise KeyError(f"{self.MOAT_FLOW}: {len(steps)} steps play {self.FAST_MOAT_SCENE}")
        if "'Step05'" not in event_line(flow, self.FAST_MOAT_STEP05)[0]:
            raise KeyError(f"{self.MOAT_FLOW}: step {self.FAST_MOAT_STEP05} is not the quest's Step05")
        gd = "GameDataActor"
        for actor, action in (("Player_Event", "EventTriggerParticipateEvent"), self.POUCH_ACTION,
                              (gd, "EventTriggerSetGameDataBool")):
            flow = ensure_actor_member(flow, actor, "action", action)
        nodes = [{"actor": "Player_Event", "action": "EventTriggerParticipateEvent",
                  "template": (meadow, find_action(meadow, "Player_Event", "EventTriggerParticipateEvent"))}]
        if not door_open:
            nodes += [{"actor": self.POUCH_ACTION[0], "action": self.POUCH_ACTION[1],
                       "template": (pouch, find_action(pouch, *self.POUCH_ACTION)), "set": {"Actor": item}}
                      for item in self.moat_items]
        flow, navi = self._fast_navi_node(flow, self.FAST_MOAT_KEY)
        from .formats.evfl import _flowchart_full
        gift_at = _flowchart_full(flow)["n_events"] + 1  # the ocarina location's add, after Link joins
        nodes.append(navi)
        nodes += [{"actor": gd, "action": "EventTriggerSetGameDataBool",
                   "template": (door, find_action(door, gd, "EventTriggerSetGameDataBool")),
                   "set": {"GameDataName": f, "Value": 1}} for f in self.FAST_MOAT_FLAGS]
        if not door_open:
            nodes.append({"copy_event": self.FAST_MOAT_STEP05})
        for k, node in enumerate(nodes):
            node["next"] = k + 1 if k + 1 < len(nodes) else "after"
        flow, _ = insert_flow(flow, "FastMoat", nodes, before=steps[0])
        if self.moat_progressive and not door_open:
            flow, _ = self._progressive_gift(flow, [[gift_at, "Actor", self.moat_items[0], self.moat_progressive]])
        return flow, [f"{self.FAST_MOAT_SCENE}: step {steps[0]} -> {' + '.join(self.moat_items)} given directly"]

    def _moat_gate(self, flow: bytes) -> list[dict]:
        """Douves : avec les 3 pierres, l'Ocarina du Temps et le Chant du Temps sont donnés
        directement (sans dépendre de la scène de Zelda), puis la scène habituelle se joue."""
        from .formats.evfl import find_action, find_query

        gd, query = "GameDataActor", "EventQueryIsGameDataBool"
        ask = (flow, find_query(flow, gd, query))
        template = self.codec.decompress(self.romfs / "Event" / "EventFlow" / f"{self.POUCH_TEMPLATE}.bfevfl.zs")
        give = (template, find_action(template, *self.POUCH_ACTION))
        if ask[1] is None or give[1] is None:
            raise KeyError("modèles introuvables pour l'Ocarina du Temps (DoorOfTime)")
        # l'ocarina n'est visible qu'avec les 3 pierres (condition de présence) : pas de question ici
        items = list(self.moat_items)
        return [{"actor": self.POUCH_ACTION[0], "action": self.POUCH_ACTION[1], "template": give,
                 "set": {"Actor": item}, "next": i + 1 if i + 1 < len(items) else "old"}
                for i, item in enumerate(items)]

    def _write_logic(self, patches: dict[str, dict[str, str]], out_romfs: Path) -> list[str]:
        """Remplace des chaînes de même longueur dans des modules de logique AINB (Logic/*.ainb)."""
        report = []
        for module, mapping in sorted(patches.items()):
            rel = f"Logic/{module}.logic.module.ainb"
            data = bytearray((self.romfs / rel).read_bytes())
            pool = int.from_bytes(data[0x24:0x28], "little")
            for old, new in mapping.items():
                if len(old) != len(new):
                    raise ValueError(f"{module} : {old!r} et {new!r} doivent avoir la même longueur")
                needle = b"\0" + old.encode() + b"\0"
                at = data.find(needle, pool - 1)
                if at < 0:
                    raise KeyError(f"{module} : chaîne {old!r} introuvable")
                data[at + 1:at + 1 + len(old)] = new.encode()
                report.append(f"{rel}: {old} -> {new}")
            dest = out_romfs / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(bytes(data))
        return report

    def _write_logic_graph_edits(self, edits: dict[str, dict], out_romfs: Path) -> list[str]:
        """Replace an AINB logic node while preserving its index and graph connections ({module: edit, or a list of
        edits for several nodes of one module})."""
        import copy
        import ainb

        report = []
        for module, edit in sorted(edits.items()):
            rel = f"Logic/{module}.logic.module.ainb"
            script = ainb.AINB.from_binary((self.romfs / rel).read_bytes())
            done = []
            for edit in (edit if isinstance(edit, list) else [edit]):  # one node, or several
                index = edit["node"]
                if not 0 <= index < len(script.nodes):
                    raise IndexError(f"{module}: node {index} is outside the module")
                target = script.nodes[index]
                if target.name != edit["expected"]:
                    raise KeyError(f"{module}: node {index} is {target.name}, expected {edit['expected']}")
                target_inputs = {p.name: p.default_value for p in (target.params.string_inputs or [])}
                if any(target_inputs.get(name) != value for name, value in edit["expected_inputs"].items()):
                    raise ValueError(f"{module}: node {index} inputs changed: {target_inputs}")

                template_rel = f"Logic/{edit['template_module']}.logic.module.ainb"
                template_script = ainb.AINB.from_binary((self.romfs / template_rel).read_bytes())
                template_index = edit["template_node"]
                if not 0 <= template_index < len(template_script.nodes):
                    raise IndexError(f"{edit['template_module']}: node {template_index} is outside the module")
                template = template_script.nodes[template_index]
                if template.name != edit["template_node_name"]:
                    raise KeyError(f"{edit['template_module']}: node {template_index} is {template.name}, "
                                   f"expected {edit['template_node_name']}")
                output_index = next((i for i, p in enumerate(template.params.bool_outputs or [])
                                     if p.name == edit["output"]), None)
                if output_index is None:
                    raise KeyError(f"{edit['template_module']}: {template.name} has no {edit['output']} output")
                for consumer in edit["consumers"]:
                    consumer_index = consumer["node"]
                    if not 0 <= consumer_index < len(script.nodes):
                        raise IndexError(f"{module}: consumer node {consumer_index} is outside the module")
                    consumer_node = script.nodes[consumer_index]
                    if consumer_node.name != consumer["expected"]:
                        raise KeyError(f"{module}: consumer node {consumer_index} is {consumer_node.name}, "
                                       f"expected {consumer['expected']}")
                    input_plug = next((p for p in (consumer_node.params.bool_inputs or [])
                                       if p.name == consumer["input"]), None)
                    if input_plug is None:
                        raise KeyError(f"{module}: node {consumer_index} has no {consumer['input']} input")
                    sources = input_plug.source if isinstance(input_plug.source, list) else [input_plug.source]
                    # an input with several sources may read two outputs of the node (IsEqual and IsBefore)
                    matches = [source for source in sources if source.src_node_index == index
                               and source.src_output_index == consumer["source_output"]]
                    if len(matches) != 1:
                        raise ValueError(f"{module}: node {consumer_index} {consumer['input']} does not use "
                                         f"node {index} output {consumer['source_output']}")
                    matches[0].src_output_index = output_index
                replacement = copy.deepcopy(template)
                replacement.index = target.index
                replacement.guid = target.guid
                condition = next((p for p in (replacement.params.string_inputs or [])
                                  if p.name == "GameDataNameBoolExp"), None)
                if condition is None:
                    raise KeyError(f"{edit['template_module']}: {template.name} has no GameDataNameBoolExp input")
                condition.default_value = edit["expression"]
                script.nodes[index] = replacement
                for change in edit.get("string_inputs", []):
                    node = script.nodes[change["node"]]
                    if node.name != change["expected"]:
                        raise KeyError(f"{module}: node {change['node']} is {node.name}, expected {change['expected']}")
                    plug = next((p for p in (node.params.string_inputs or []) if p.name == change["input"]), None)
                    if plug is None or plug.default_value != change["old"]:
                        raise ValueError(f"{module}: node {change['node']} {change['input']} = "
                                         f"{getattr(plug, 'default_value', None)}, expected {change['old']}")
                    plug.default_value = change["new"]
                done.append(f"node {index} {target.name} -> {template.name} ({edit['expression']})")
            dest = out_romfs / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(script.to_binary())
            report.append(f"{rel}: {'; '.join(done)}")
        return report

    # NPC AI schedules (Component/AIScheduleParam/<actor>, loose files read by path): {actor: {old ConditionFlag:
    # new}} (World.schedule_flags). Each ConditionalSchedule entry is a mode the NPC takes while its flag holds.
    schedule_flags: dict[str, dict[str, str]] = {}
    SCHEDULE_DIR = "Component/AIScheduleParam"

    def _write_king_zora_schedule(self, out_romfs: Path) -> list[str]:
        """Two of King Zora's schedules take him aside: Step07's of the Sapphire quest (and the later steps, which
        inherit it) and his own, used outside the quest's steps. Until Ruto's Letter was shown (only possible with a
        moved Barinade), a last conditional entry of each keeps him in place: the same without the action. Last, because
        a later entry wins over an earlier one, and on KING_ZORA_MOVED_EXP, which follows the letter."""
        def stay_put(raw: bytes) -> bytes:
            data = read_byml(raw)
            stay = copy.deepcopy(data["DefaultSchedule"])
            for action in stay["ActionSchedule"]:
                del action["ActionType"]
                action["Setting"].update(ArrivalAS="Act_Sad_Wait", WaitArrivalAS="Act_Sad_Wait")
            stay.update(ConditionFlag=KING_ZORA_MOVED_EXP, IsReverseCondition=True)
            data["ConditionalSchedule"].append(stay)
            return write_byml(data, byml_version(raw))

        suffix = "Npc_Zora_KingZora_child.game__component__AIScheduleParam.bgyml"
        rel = f"{self.SCHEDULE_DIR}/{suffix}"
        raw = (self.romfs / rel).read_bytes()
        out = stay_put(raw)
        self.restbl.resize_like(rel, len(raw), len(out))
        dest = out_romfs / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(out)

        pack = self.romfs / "Pack" / "AIScheduleParam.pack.zs"
        raw = self.codec.decompress(pack)
        sarc = Sarc(raw)
        inner = f"{self.SCHEDULE_DIR}/Get_StoneOfWater_Step07_{suffix}"
        before = len(sarc.files[inner])
        sarc.files[inner] = stay_put(sarc.files[inner])
        self._raise_inner_entry(inner, before, len(sarc.files[inner]))
        new = sarc.to_bytes()
        self.restbl.resize_like("Pack/AIScheduleParam.pack", len(raw), len(new))
        dest = out_romfs / "Pack" / pack.name
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(self.codec.compress(pack.name, new))
        return [f"{rel}, {inner}: stays in place until {LETTER_SHOWN_FLAG}"]

    def _write_schedule_flags(self, out_romfs: Path) -> list[str]:
        report = []
        for actor, changes in sorted(self.schedule_flags.items()):
            rel = f"{self.SCHEDULE_DIR}/{actor}.game__component__AIScheduleParam.bgyml"
            raw = (self.romfs / rel).read_bytes()
            data = read_byml(raw)
            done = 0
            for entry in data.get("ConditionalSchedule", []):
                new = changes.get(entry.get("ConditionFlag"))
                if new:
                    entry["ConditionFlag"] = new
                    done += 1
            if done != len(changes):
                raise KeyError(f"{rel}: {done} of {sorted(changes)} found")
            out = write_byml(data, byml_version(raw))
            self.restbl.resize_like(rel, len(raw), len(out))
            dest = out_romfs / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(out)
            report.append(f"{rel}: {changes}")
        return report

    def _write_logic_ints(self, patches: dict[str, list], out_romfs: Path) -> list[str]:
        """Changes integer inputs (default values) of logic module nodes: {module: [(node, input, old, new)]}.

        The ainb library re-serialises a module with a few bytes in another order, so it only locates the value:
        the 4 bytes that change in its output are patched in the original file, which keeps everything else."""
        import ainb

        report = []
        for module, edits in sorted(patches.items()):
            rel = f"Logic/{module}.logic.module.ainb"
            raw = (self.romfs / rel).read_bytes()
            data = bytearray(raw)
            for node, name, old, new in edits:
                script = ainb.AINB.from_binary(raw)
                plug = next((p for p in script.nodes[node].params.int_inputs or [] if p.name == name), None)
                if plug is None or plug.default_value != old:
                    raise KeyError(f"{module}: node {node} {name} = {getattr(plug, 'default_value', None)}, "
                                   f"expected {old}")
                before = script.to_binary()
                plug.default_value = new
                after = script.to_binary()
                changed = [i for i in range(len(before)) if before[i] != after[i]] if len(before) == len(after) else []
                if not changed or changed[-1] - changed[0] > 3:
                    raise ValueError(f"{module}: node {node} {name}: value not located")
                at = changed[0] - changed[0] % 4
                if int.from_bytes(raw[at:at + 4], "little", signed=True) != old:
                    raise ValueError(f"{module}: node {node} {name}: value {old} not at 0x{at:x} in the original")
                data[at:at + 4] = new.to_bytes(4, "little", signed=True)
                report.append(f"{rel}: node {node} {name} {old} -> {new}")
            dest = out_romfs / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(bytes(data))
        return report
    POUCH_TEMPLATE = "Dm_Kokiri_0155"
    # ActorName that gives nothing and needs no actor in the scene (Dm_LostWood_0040 uses it when the wallet is full)
    GIFT_NO_ITEM_DISPLAY = "TBox_Rupee_Green"
    POUCH_ACTION = ("PouchSystemActor", "EventTriggerAddOrRemovePouchContent")
    PICKUP_BASE = "Obj_Heart_Container"
    # The Heart Container (and Piece) clears LiftableRef, so the Hookshot / Boomerang cannot bring it: a custom
    # pickup dropped high up by a Gold Skulltula stayed out of reach (reported in game 2026-11-29). Rupees, hearts and
    # tokens keep a LiftableParam with a "Shootable_Hook" position [files]: the pickups made from PICKUP_BASE get the
    # rupee's (and its Obj_Item_Base parent, copied into the pack).
    PICKUP_LIFTABLE_SOURCE = "Obj_Rupee_Red"
    PICKUP_LIFTABLE_FILES = ("Component/LiftableParam/Obj_Item_Rupee_Green.game__component__LiftableParam.bgyml",
                             "Component/LiftableParam/Obj_Item_Base.game__component__LiftableParam.bgyml")
    # The liftable param was not enough (game 2026-11-29: the Hookshot went through the item): the Heart Container's
    # physics (Phive/ControllerSetParam/Heart) has no target sensor (CColSensorNamePathAry empty), the rupee's has one
    # ("Tgt": Item_Pouch_Tgt + SensorHitGetObject), which the Hookshot hits. The pickups take the rupee's physics.
    PICKUP_PHYSICS = "Component/Physics/Rupee.engine__component__PhysicsParam.bgyml"
    # The fall of a dropped item is not in its physics but in its GameParameterTable: the Heart Container's has only a
    # price, the rupee's inherits Obj_Item_Base's DropBoundParam (initial speed and bounce curves). The pickups take
    # the rupee's table, so a broken pot's item drops and bounces as a rupee [files]
    PICKUP_PARAMS = "GameParameter/GameParameterTable/Obj_Rupee_Red.engine__actor__GameParameterTable.bgyml"
    SHOP_ONCE = "?Component/ActorGameDataSetting/NoRespawn.game__component__ActorGameDataSetting.bgyml"
    pickup_models = True  # l'objet ramassable prend le modèle 3D de l'objet donné
    SONG_MODEL = "Item_Ocarina_Fairy"  # look of a song on the ground or in a shop
    pickup_prices: dict[str, int] = {}  # shop articles of a PC-built mod: {actor: price} (PouchActorInfo.BuyingPrice)
    pickup_pouch = True  # ... et ses paramètres d'inventaire (traitement spécial de l'ocarina, etc.)
    # jetons « SELF » : fichiers ajoutés à chaque archive de jeton (modèles des objets possibles, sous
    # leur chemin d'origine) ; le module natif redirige le modèle du jeton vers celui de l'objet placé
    token_model_files: dict[str, bytes] | None = None
    colours: dict = {}  # cosmetic colours (cosmetics.parse)
    music = "vanilla"  # cosmetic music (music.MODES); the draw follows music_seed
    music_seed: int | str = ""
    music_choices: dict = {}  # music.check_choices
    music_folder: Path | None = None  # where the custom songs are, see music.custom_dir
    sound_seed: int | str = ""
    sound_choices: dict = {}  # sounds.check_choices
    sound_folder: Path | None = None  # where the custom sounds are, see sounds.custom_dir
    _ap_model = None  # ap_model.ApModel, built the first time another game's item needs it

    def _has_actor(self, actor: str) -> bool:
        return (self.romfs / "Pack" / "Actor" / f"{actor}.pack.zs").exists()

    _ootrr_items: set[str] | None = None

    def _look(self, item: str) -> str:
        """Actor whose model shows `item`: itself, or the Archipelago logo for another game's item (named by its
        Archipelago name, ap_slot: neither an actor of the game nor an OoTRR item). OoTRR's dungeon keys
        (`OoTRR_SmallKey_*` / `OoTRR_BossKey_*`, keys.py) have no actor of their own: the game's key items' look
        (on the ground they showed the pickup base's heart container, Longshot 2026-12-07)."""
        from . import ap_logic, ap_model, keys
        for kind, prefix in keys.ITEM_PREFIX.items():
            if item.startswith(prefix):
                return keys.GAME_ITEM[kind]
        if self._ootrr_items is None:
            self._ootrr_items = set(ap_logic.load_table().actors.values())
        return item if item in self._ootrr_items or self._has_actor(item) else ap_model.ACTOR

    def _ap_model_pack(self) -> dict[str, bytes]:
        from . import ap_model
        if self._ap_model is None:
            self._ap_model = ap_model.build(self.romfs, self.codec)
        return self._ap_model.pack

    def _write_ap_model(self, out_romfs: Path) -> list[str]:
        """Model and textures of the Archipelago logo (ap_model), when an item used it. RESTBL: the donor's entry,
        plus the size the model gained and 4 KB (the textures keep their size)."""
        if self._ap_model is None:
            return []
        for rel, data in self._ap_model.files.items():
            donor, donor_size = self._ap_model.donor_sizes[rel]
            grown = len(data) - donor_size
            self.restbl.set(rel, self.restbl.get(donor) + (grown + 0x1000 if grown > 0 else 0))
            dest = out_romfs / (rel + ".zs")
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(self.codec.compress(dest.name, data))
        return [f"Archipelago model: {', '.join(sorted(self._ap_model.files))}"]

    def _use_item_model(self, sarc, param_path: str, name: str, item: str, pouch_params: bool = True,
                        rupee: bool = False, model_item: str | None = None) -> bool:
        """Remplace le modèle et l'animation du réceptacle par ceux de l'objet donné.

        Les fichiers de l'objet sont copiés sous le nom du nouvel acteur (un même
        chemin doit avoir le même contenu dans toutes les archives du jeu).
        Rien n'est changé si l'objet n'a pas son propre modèle (chants : rubis).
        model_item: the model and animation of another item (the pouch parameters stay those of `item`)."""
        from . import ap_model
        from .formats.sarc import read_sarc

        packs = {}
        for actor in {item, model_item or item}:
            if actor == ap_model.ACTOR:  # another game's item: the Archipelago logo (ap_model)
                packs[actor] = self._ap_model_pack()
                continue
            item_pack = self.romfs / "Pack" / "Actor" / f"{actor}.pack.zs"
            if not item_pack.exists():
                return False
            packs[actor] = read_sarc(self.codec.decompress(item_pack))

        def component(key: str, actor: str) -> str | None:
            # suit la chaîne $parent dans l'archive de l'objet
            files = packs[actor]
            path = f"Actor/{actor}.engine__actor__ActorParam.bgyml"
            while path in files:
                param = read_byml(files[path])
                ref = param.get("Components", {}).get(key)
                if ref:
                    return ref.lstrip("?")
                parent = param.get("$parent", "")
                path = "Actor/" + parent.split("/")[-1].replace(".gyml", ".bgyml") if parent else ""
            return None

        param = read_byml(sarc.files[param_path])
        files = packs[item]
        pouch = component("PouchContentRef", item)
        if self.pickup_pouch and pouch_params and pouch and pouch in files:
            # paramètres d'inventaire de l'objet (et non ceux du réceptacle) : son traitement
            # spécial (SpecialDeal, ex. l'ocarina) et sa catégorie. Fichiers copiés sous leur
            # chemin d'origine, avec leurs parents présents dans l'archive de l'objet.
            p = pouch
            while p and p in files:
                sarc.files[p] = files[p]
                sarc.align[p] = 8
                parent = read_byml(files[p]).get("$parent", "")
                p = "Component/PouchContentParam/" + parent.split("/")[-1].replace(".gyml", ".bgyml") if parent else ""
            param["Components"]["PouchContentRef"] = "?" + pouch
            sarc.files[param_path] = write_byml(param, byml_version(sarc.files[param_path]))
        model_item = model_item or item
        files = packs[model_item]
        model, anim = component("ModelInfoRef", model_item), component("AnimationRef", model_item)
        if not model or model not in files:
            return False
        if read_byml(files[model]).get("ModelProjectName") == "Obj_Rupee" and not rupee:
            return False  # a rupee model only for a real rupee (rupee: multiworld chests), not for songs
        for key, src, folder, kind in (("ModelInfoRef", model, "ModelInfo", "engine__component__ModelInfo"),
                                       ("AnimationRef", anim, "AnimationParam", "engine__component__AnimationParam")):
            if not src or src not in files:
                # pas d'animation propre (ex. Ocarina du Temps) : pas celle du réceptacle non plus
                param["Components"][key] = ""
                continue
            dest = f"Component/{folder}/{name}.{kind}.bgyml"
            sarc.files[dest] = files[src]
            sarc.align[dest] = 8
            param["Components"][key] = "?" + dest
        # sans les étincelles rouges du réceptacle (effet ELink « Obj_Heart_Container »)
        param["Components"]["ELinkRef"] = ""
        sarc.files[param_path] = write_byml(param, byml_version(sarc.files[param_path]))
        return True

    def _write_key_flows(self, key_events: dict[str, tuple[str, str]], out_romfs: Path,
                         mw_events: dict[str, str] | None = None) -> list[str]:
        """Scripts of the chest events that give a key outside its dungeon (keys.py): copies of the boss key
        chest script (ForestTemple_Gimmick) where Navi's line after the opening sequence becomes
        "DungeonInfo.<game>.SmallKeyNum + 1" or "DungeonInfo.<game>.IsGetBossKey = true". The RSDB rows
        (EventSetting, GameAnalyzedEventInfo) come with the patch's rsdb_changes.
        mw_events: multiworld chests holding another player's item ({event: saved Int}): same copy, the line
        becomes "<Int> + 1" (multiworld.slot_patch); the script is named after the event."""
        from . import keys as keys_mod
        from .formats.evfl import ensure_actor_member, event_params, insert_flow, rename_flow

        specs = [(keys_mod.flow_name(kind, game), [(kind, keys_mod.COUNTER[kind].format(game=game))],
                  f"chest event {event}") for event, (kind, game) in sorted(key_events.items())]
        for event, counter in sorted((mw_events or {}).items()):
            steps = [(keys_mod.SMALL, counter)]
            key = self.mw_event_keys.get(event)  # Archipelago: the player's own key of another dungeon, counted too
            if key:
                steps.append((key[0], keys_mod.COUNTER[key[0]].format(game=key[1])))
            specs.append((event, steps, f"multiworld chest event, {' then '.join(c for _, c in steps)}"))

        folder = self.romfs / "Event" / "EventFlow"
        src = folder / f"{keys_mod.TEMPLATE_FLOW}.bfevfl.zs"
        raw = self.codec.decompress(src)
        actions = self.codec.decompress(folder / f"{keys_mod.ACTION_TEMPLATE_FLOW}.bfevfl.zs")
        src_rel = src.relative_to(self.romfs).as_posix()[:-3]
        report = []
        for flow_name, counts, what in specs:
            # its own name first (rename_flow reads the untouched header layout)
            flow = rename_flow(raw, keys_mod.TEMPLATE_FLOW, flow_name)
            nodes = []
            for n, (kind, counter) in enumerate(counts):
                action = keys_mod.ACTION[kind]
                flow = ensure_actor_member(flow, "GameDataActor", "action", action)
                nodes.append({"actor": "GameDataActor", "action": action,
                              "template": (actions, event_params(actions, keys_mod.ACTION_TEMPLATE_STEP[kind])),
                              "set": {"GameDataName": counter}, "next": n + 1 if n + 1 < len(counts) else None})
            new, steps = insert_flow(flow, None, nodes, before=keys_mod.TEMPLATE_STEP)
            # the copy names itself (file and flowchart names, the only two references): with the template's name
            # the chest never opened (Longshot, 2026-11-17: template event fine, copy refused)
            name = f"{flow_name}.bfevfl"
            rel = f"Event/EventFlow/{name}"
            self.restbl.set(rel, self.restbl.get(src_rel) + max(0, len(new) - len(raw)))
            dest = out_romfs / (rel + ".zs")
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(self.codec.compress(dest.name, new))
            report.append(f"{name}: {what} ({'; '.join(steps)})")
        return report

    MW_TEXT_FORBIDDEN = re.compile("[\x00-\x1f\x7f]")  # control characters (0x0e starts a text tag)

    def _mw_texts(self, mw_actors: dict[str, dict[str, str]]) -> dict[str, bytes]:
        """Get texts of the multiworld chest actors: "You found Pomme's Hookshot!" and the caption under it,
        English in every language for now; the item's name as the game writes it in English (mw_log)."""
        from .mw_log import labeller
        label = labeller(self.romfs)
        out: dict[str, bytes] = {}
        for actor, spec in sorted(mw_actors.items()):
            if "key" in spec:  # a dungeon key outside its dungeon (keys.key_actor)
                out.update(self._key_texts(actor, *spec["key"]))
                continue
            owner = self.MW_TEXT_FORBIDDEN.sub("", spec["owner"]).strip() or "another player"
            item = self.MW_TEXT_FORBIDDEN.sub("", label(spec["item"]))
            out[f"{actor}_Name"] = f"{owner}'s {item}".encode()
            out[f"{actor}_GetMessage"] = f"You found {owner}'s {item}!".encode()
            out[f"{actor}_GetCaption"] = f"It is on its way to {owner}'s game.".encode()
            for label_ in ("Caption", "ShopCaption"):  # a shop's description of the article
                out[f"{actor}_{label_}"] = f"It will be sent to {owner}'s game.".encode()
        return out

    def _key_texts(self, actor: str, kind: str, game: str) -> dict[str, bytes]:
        from . import keys as keys_mod
        dungeon = next(d for d in keys_mod.load(DATA_DIR).values() if d.game == game).name
        what = "Small Key" if kind == keys_mod.SMALL else "Boss Key"
        door = "a locked door" if kind == keys_mod.SMALL else "the boss door"
        texts = {"Name": f"{dungeon} {what}", "GetMessage": f"You got the {dungeon} {what}!",
                 "GetCaption": f"It opens {door} of the {dungeon}."}
        texts["Caption"] = texts["ShopCaption"] = texts["GetCaption"]
        return {f"{actor}_{label}": text.encode() for label, text in texts.items()}

    NAVI_PACK = "Pack/NaviBallonMess.pack"
    NAVI_PARAM = "Game/NaviBalloonMessageParam/{}.game__navi__NaviBalloonMessageParam"
    NAVI_BASE = "Return000"  # "You OK?" after a fall: asked for, ignores the interval between two balloons
    NAVI_LONG = 1835921017  # flag_hash("Long"), value of DisplayTime / DestructionTime

    @staticmethod
    def _navi_label(number: str) -> str:
        return f"OoTRR_Navi_{int(number):03d}"

    def _navi_texts(self, balloons: dict[str, list[str]]) -> dict[str, bytes]:
        """{NaviChat label: text} of the multiworld balloons, English in every language (as `_mw_texts`)."""
        from .formats.msbt import tag
        from .mw_log import labeller
        from .mw_navi import text
        label, on, off = labeller(self.romfs), tag(0, 3, b"\x00\x00"), tag(0, 3, b"\xff\xff")
        return {self._navi_label(n): text(sender, label(item) if item else "", on, off)
                for n, (sender, item) in balloons.items()}

    def _write_navi_balloons(self, balloons: dict[str, list[str]], out_romfs: Path) -> list[str]:
        """Navi's multiworld balloons (mw_navi): parameters copied from NAVI_BASE and their line in the balloon table."""
        from .formats.byml import U32
        from .formats.gamedata import flag_hash
        from .formats.sarc import Sarc
        from .mw_navi import raw_value

        path = self.romfs / f"{self.NAVI_PACK}.zs"
        raw = self.codec.decompress(path)
        sarc = Sarc(raw)
        base = self.NAVI_PARAM.format(self.NAVI_BASE) + ".bgyml"
        template = sarc.files[base]
        table_path, = (self.romfs / "GameParameter" / "NaviMgrGlobalParam").glob("*.bgyml")
        table_raw = table_path.read_bytes()
        table = read_byml(table_raw)
        for n in balloons:
            param = read_byml(template)
            param.update(Name=f"OoTRR {n}", LabelList=[{"Label": self._navi_label(n), "Proportion": 1}],
                         DisplayTime=U32(self.NAVI_LONG), DestructionTime=U32(self.NAVI_LONG),
                         IsNotRequestInCombat=False, IsDisplayDuringAttention=True, IsSetReadFlagIfNoRequest=False)
            data = write_byml(param, byml_version(template))
            name = self.NAVI_PARAM.format(f"OoTRR{int(n):03d}")
            sarc.files[f"{name}.bgyml"], sarc.align[f"{name}.bgyml"] = data, sarc.align[base]
            self.restbl.set(f"{name}.bgyml", self.restbl.get(base) + max(0, len(data) - len(template)) + 0x200)
            key = flag_hash(raw_value(int(n)))
            if table["BalloonMessageParamList"].get(key) != "":
                raise KeyError(f"Navi balloon {n} is not free")
            table["BalloonMessageParamList"][key] = f"Work/{name}.gyml"
        for rel, old, new in ((f"{self.NAVI_PACK}.zs", raw, sarc.to_bytes()),
                              (table_path.relative_to(self.romfs).as_posix(), table_raw,
                               write_byml(table, byml_version(table_raw)))):
            self.restbl.resize_like(rel.removesuffix(".zs"), len(old), len(new))
            dest = out_romfs / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(self.codec.compress(dest.name, new) if rel.endswith(".zs") else new)
        return [f"{self.NAVI_PACK}: {len(balloons)} Navi balloons (multiworld, fast_songs)"]

    def _write_mw_actors(self, mw_actors: dict[str, dict[str, str]], out_romfs: Path) -> dict[str, dict[str, dict]]:
        """Actors dropped by the multiworld chests: copies of the placeholder key (multiworld.REMOTE_PLACEHOLDER,
        "NotPushToPouch": nothing goes to the pouch), one per chest so that each one has its own texts (the get
        window reads `<actor>_GetMessage` / `_GetCaption`; GAME_KNOWLEDGE: a missing text blocks the game).
        Each copy also takes the model and animation of the owner's item (`_use_item_model`, as the ground items;
        unchanged when the item has no model of its own, e.g. rupees; the Archipelago logo for another game's item,
        `_look`). Writes the archives, returns the RSDB rows."""
        from .formats.sarc import Sarc
        from .multiworld import REMOTE_PLACEHOLDER as base

        raw = self.codec.decompress(self.romfs / "Pack" / "Actor" / f"{base}.pack.zs")
        margin = self.restbl.get(f"Pack/Actor/{base}.pack") - len(raw)
        rsdb: dict[str, dict[str, dict]] = {"ActorInfo": {}, "GameActorInfo": {}, "PouchActorInfo": {}}
        models: dict[str, str] = {}
        for name in sorted(mw_actors):
            sarc = Sarc(raw)
            old_param = f"Actor/{base}.engine__actor__ActorParam.bgyml"
            new_param = f"Actor/{name}.engine__actor__ActorParam.bgyml"
            sarc.files[new_param] = sarc.files.pop(old_param)
            sarc.align[new_param] = sarc.align.pop(old_param)
            actor = self._use_owner_model(sarc, new_param, name, mw_actors[name]["item"])
            if actor:
                models[name] = actor
            data = sarc.to_bytes()
            rel = f"Pack/Actor/{name}.pack"
            self.restbl.set(rel, len(data) + margin)
            dest = out_romfs / (rel + ".zs")
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(self.codec.compress(dest.name, data))
            rsdb["ActorInfo"][name] = {"__new": True, "__copy_from": base, "ActorName": name}
            rsdb["GameActorInfo"][name] = {"__new": True, "__copy_from": base}
            rsdb["PouchActorInfo"][name] = {"__new": True, "__copy_from": base}
        self.mw_models = models
        return rsdb

    def _use_owner_model(self, sarc, param_path: str, name: str, item: str) -> str | None:
        """The model of another player's `item` on actor `name`; returns the actor it came from (None: unchanged)."""
        from .mw_log import _ALIASES, _RELATED
        item = _ALIASES.get(item, item)
        candidates = [item] + [item.replace(a, b, 1) for a, b in _RELATED if item.startswith(a)]
        if not any(self._has_actor(a) for a in candidates):
            candidates = [self._look(item)]  # another game's item: the Archipelago logo; a dungeon key: a key
        return next((a for a in candidates
                     if self._use_item_model(sarc, param_path, name, a, pouch_params=False, rupee=True)), None)

    TBOX_AI = "AI/Obj_TBox_A_06.root.ainb"
    TBOX_HOLDER = "Component/ActorHolderParam/Obj_TBox_A_06.game__component__ActorHolderParam.bgyml"

    TBOX_A06_FILES = ("AI/AIInfo/Obj_TBox_A_06.engine__actor__AIInfo.bgyml",
                      "Component/DropParam/Obj_TBox_A_06.game__component__DropParam.bgyml",
                      "Component/Blackboard/BlackboardParamTable/"
                      "Drop_TreasureBox_A_06.engine__component__BlackboardParamTable.bgyml")

    def _write_conditional_chests(self, chests: dict[str, tuple[str, object]],
                                  out_romfs: Path) -> dict[str, dict[str, dict]]:
        """Conditional chests that are not a vanilla A_06 (patch.progressive_chest_gyaml), {name: (chest's own type,
        PROGRESSIVE_CHEST marker)}:
        - 3-step chains: a copy of the Obj_TBox_A_06 pack (or its _NoBake one) per chain, with its own AI
          (ainb_graph.three_step_chest), AIInfo and holder list (+ SubContent2). The new inner files have new names,
          so the vanilla chests keep theirs.
        - big chests (patch.BIG_CHESTS): a copy of the chest's own pack (model, physics, animations, placement) with
          the A_06 AI, holder list, drop parameters and blackboard table; its ActorParam inherits the big chest's and
          takes the A_06 AI / holder / drop references. For 3 steps, the chain's AI as above.
        Writes the archives, returns the RSDB rows (copies of the base chest's)."""
        from . import ainb_graph
        from .formats.sarc import Sarc
        from .patch import BIG_CHESTS

        a06 = Sarc(self.codec.decompress(self.romfs / "Pack" / "Actor" / "Obj_TBox_A_06.pack.zs")).files
        a06_param = read_byml(a06["Actor/Obj_TBox_A_06.engine__actor__ActorParam.bgyml"])
        rsdb: dict[str, dict[str, dict]] = {"ActorInfo": {}, "GameActorInfo": {}}
        for name, (old, steps) in sorted(chests.items()):
            big = old in BIG_CHESTS
            nobake = name.endswith("_NoBake")
            stem = name.removesuffix("_NoBake")
            base = old if big else ("Obj_TBox_A_06_NoBake" if nobake else "Obj_TBox_A_06")
            raw = self.codec.decompress(self.romfs / "Pack" / "Actor" / f"{base}.pack.zs")
            margin = self.restbl.get(f"Pack/Actor/{base}.pack") - len(raw)
            sarc = Sarc(raw)
            version = byml_version(a06[self.TBOX_HOLDER])

            def put(inner: str, data: bytes) -> None:
                try:
                    known = self.restbl.get(inner)
                except KeyError:
                    known = 0
                self.restbl.set(inner, max(known, len(data) + ainb_graph.INNER_MARGIN))
                sarc.align.setdefault(inner, 8)
                sarc.files[inner] = data

            if steps is True:  # 2 steps: the A_06 files as they are (same path, same bytes)
                for inner in (self.TBOX_AI, self.TBOX_HOLDER):
                    sarc.align.setdefault(inner, 8)
                    sarc.files[inner] = a06[inner]
                info, holder = self.TBOX_A06_FILES[0], self.TBOX_HOLDER
            else:
                info = f"AI/AIInfo/{stem}.engine__actor__AIInfo.bgyml"
                holder = f"Component/ActorHolderParam/{stem}.game__component__ActorHolderParam.bgyml"
                put(f"AI/{stem}.root.ainb", ainb_graph.three_step_chest(a06[self.TBOX_AI], f"{stem}.root", steps))
                put(info, write_byml({"RootAIRef": f"Work/AI/Root/{stem}.root.ain"}, version))
                holders = read_byml(a06[self.TBOX_HOLDER])
                holders["ActorHoldSettings"][ainb_graph.TBOX_THIRD_HOLDER] = dict(
                    holders["ActorHoldSettings"]["SubContent"])
                put(holder, write_byml(holders, version))
            components = {"AIInfoRef": "?" + info, "ActorHolderRef": "?" + holder}
            if big:
                for inner in self.TBOX_A06_FILES:
                    sarc.align.setdefault(inner, 8)
                    sarc.files.setdefault(inner, a06[inner])
                components = {**a06_param["Components"], **components}
                put(f"Actor/{name}.engine__actor__ActorParam.bgyml", write_byml(
                    {"$parent": f"Work/Actor/{old}.engine__actor__ActorParam.gyml", "Components": components},
                    version))
            else:
                put(f"Actor/{stem}.engine__actor__ActorParam.bgyml", write_byml(
                    {"$parent": "Work/Actor/Obj_TBox_A_06.engine__actor__ActorParam.gyml", "Components": components},
                    version))
                if nobake:  # the _NoBake model on top of the chain's chest
                    param = read_byml(sarc.files[f"Actor/{base}.engine__actor__ActorParam.bgyml"])
                    param["$parent"] = f"Work/Actor/{stem}.engine__actor__ActorParam.gyml"
                    put(f"Actor/{name}.engine__actor__ActorParam.bgyml", write_byml(param, version))
            data = sarc.to_bytes()
            rel = f"Pack/Actor/{name}.pack"
            self.restbl.set(rel, len(data) + margin)
            dest = out_romfs / (rel + ".zs")
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(self.codec.compress(dest.name, data))
            rsdb["ActorInfo"][name] = {"__new": True, "__copy_from": base}
            rsdb["GameActorInfo"][name] = {"__new": True, "__copy_from": base}
        return rsdb

    _gd_index: dict | None = None

    def _game_flags(self) -> dict:
        """{hash: (type, entry)} of the game's GameData flags (formats.gamedata.index), read once."""
        if self._gd_index is None:
            from .formats.gamedata import index
            path = next((self.romfs / "GameData").glob("GameDataList*.byml.zs"))
            self._gd_index = index(read_byml(self.codec.decompress(path)))
        return self._gd_index

    def _write_chest_skins(self, skins: dict[str, tuple[str, str, str]],
                           out_romfs: Path) -> dict[str, dict[str, dict]]:
        """Painted chests (chests.py), {name: (chest actor, its RSDB row, look)}: a copy of the chest's pack (the one
        built above for a conditional chest) with an ActorParam that inherits it and names the look's ModelInfo; per
        look, the painted model, textures and animations. Returns the RSDB rows."""
        from .formats.sarc import Sarc, read_sarc

        def put(rel: str, data: bytes, size: int) -> None:
            dest = out_romfs / (rel + ".zs")
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(self.codec.compress(dest.name, data))
            self.restbl.set(rel, size)

        def game(rel: str) -> bytes:
            return self.codec.decompress(self.romfs / (rel + ".zs"))

        for look in sorted({look for _, _, look in skins.values()}):
            source = chest_looks.model_file(look, True)
            donor = game(source)
            model = chest_looks.build_model(donor, look)
            put(chest_looks.model_file(look), model, self.restbl.get(source) + len(model) - len(donor))
            anim = chest_looks.anim_file(look, True)
            put(chest_looks.anim_file(look), game(anim), self.restbl.get(anim))
            for kind in chest_looks.TEXTURE_KINDS:
                source = f"Tex/{chest_looks.texture_name(look, kind, True)}.bntx"
                put(f"Tex/{chest_looks.texture_name(look, kind)}.bntx",
                    chest_looks.build_texture(game(source), look, kind, self.colours), self.restbl.get(source))

        rsdb: dict[str, dict[str, dict]] = {"ActorInfo": {}, "GameActorInfo": {}}
        for name, (chest, row, look) in sorted(skins.items()):
            built = out_romfs / "Pack" / "Actor" / f"{chest}.pack.zs"
            raw = self.codec.decompress(built if built.exists() else
                                        self.romfs / "Pack" / "Actor" / f"{chest}.pack.zs")
            margin = self.restbl.get(f"Pack/Actor/{chest}.pack") - len(raw)
            sarc = Sarc(raw)
            fmdb = chest_looks.model_name(look)
            vanilla = read_sarc(game(f"Pack/Actor/{fmdb}.pack"))
            old_info = f"Component/ModelInfo/{fmdb}.engine__component__ModelInfo.bgyml"
            version = byml_version(vanilla[old_info])
            info = read_byml(vanilla[old_info])
            info["ModelProjectName"] = chest_looks.project(look)
            info.pop("ModelVariationAnims", None)  # the big chest's: they would bring the game's textures back
            info_path = f"Component/ModelInfo/{name}.engine__component__ModelInfo.bgyml"
            param = {"$parent": f"Work/Actor/{chest}.engine__actor__ActorParam.gyml",
                     "Components": {"ModelInfoRef": "?" + info_path}}
            for inner, data in ((info_path, write_byml(info, version)),
                                (f"Actor/{name}.engine__actor__ActorParam.bgyml", write_byml(param, version))):
                self.restbl.set(inner, len(data) + 0x100)
                sarc.align.setdefault(inner, 8)
                sarc.files[inner] = data
            data = sarc.to_bytes()
            put(f"Pack/Actor/{name}.pack", data, len(data) + margin)
            rsdb["ActorInfo"][name] = {"__new": True, "__copy_from": row}
            rsdb["GameActorInfo"][name] = {"__new": True, "__copy_from": row}
        return rsdb

    @staticmethod
    def _model_info_ref(sarc, param: dict) -> str:
        """The ModelInfo of an actor, its own or inherited ($parent: Obj_Tree_A_02 has Obj_Tree_A_01's)."""
        while "ModelInfoRef" not in param.get("Components", {}):
            parent = param["$parent"].replace("Work/", "").replace(".gyml", ".bgyml")
            param = read_byml(sarc.files[parent])
        return param["Components"]["ModelInfoRef"].lstrip("?")

    def _write_tinted_pots(self, variants: list[tuple[str, bool, bool]],
                           out_romfs: Path) -> dict[str, dict[str, dict]]:
        """Copies of the pots (pot_tint), (pot, tint, respawn) each. Per copy, a pack whose ActorParam is its own;
        respawn: the pot comes back whenever the area is loaded (AlwaysRespawn, like the game's *_Respawn pots);
        tint: its ModelInfo is its own too (the model project is its own, `pot_tint.tinted_project`) and its model points to a solid
        yellow albedo texture (the textures are written once, the same RESTBL size as the originals). Returns the
        RSDB rows (copies of the pot's)."""
        from .formats.sarc import Sarc

        rsdb: dict[str, dict[str, dict]] = {"ActorInfo": {}, "GameActorInfo": {}}
        textures: set[tuple[str, bool | str, str]] = set()  # (vanilla albedo, tint, object)
        models: set[tuple[str, bool | str]] = set()
        anim_copied: set[str] = set()
        death_files: dict[str, bytes] | None = None
        drop_files: dict[str, bytes] | None = None
        for pot, tint, respawn in variants:
            name = pot_tint.variant_actor(pot, tint, respawn)
            raw = self.codec.decompress(self.romfs / "Pack" / "Actor" / f"{pot}.pack.zs")
            margin = self.restbl.get(f"Pack/Actor/{pot}.pack") - len(raw)
            sarc = Sarc(raw)
            old_param = f"Actor/{pot}.engine__actor__ActorParam.bgyml"
            new_param = f"Actor/{name}.engine__actor__ActorParam.bgyml"
            sarc.files[new_param] = sarc.files.pop(old_param)
            sarc.align[new_param] = sarc.align.pop(old_param)
            version = byml_version(sarc.files[new_param])
            param = read_byml(sarc.files[new_param])
            if respawn:
                param["Components"]["ActorGameDataSetting"] = pot_tint.RESPAWN_SETTING
                param["Components"]["DeathRef"] = pot_tint.RESPAWN_DEATH
                if death_files is None:  # the pack of the game's own respawning pot carries these death params
                    src = Sarc(self.codec.decompress(
                        self.romfs / "Pack" / "Actor" / f"{pot_tint.RESPAWN_PACK}.pack.zs"))
                    death_files = {f: d for f, d in src.files.items() if f.startswith("Component/DeathParam/")}
                for path, data in death_files.items():
                    sarc.files[path] = data
                    sarc.align.setdefault(path, 8)
            if pot_tint.NO_DROP_ACTOR.match(pot):
                if drop_files is None:
                    src = Sarc(self.codec.decompress(
                        self.romfs / "Pack" / "Actor" / f"{pot_tint.DROP_DONOR}.pack.zs"))
                    drop_files = {f: d for f, d in src.files.items()
                                  if f.startswith(("Component/DropParam/", "Component/Blackboard/", "Drop/"))
                                  and any(k in f for k in ("None", "Default", "Blackboard"))}
                param["Components"]["DropRef"] = pot_tint.DROP_REF
                for path, data in drop_files.items():
                    sarc.files.setdefault(path, data)
                    sarc.align.setdefault(path, 8)
            if tint:
                project, model_name, albedo = pot_tint.model_info(pot)
                old_model = self._model_info_ref(sarc, param)
                info = read_byml(sarc.files[old_model])
                info["ModelProjectName"] = pot_tint.tinted_project(project, tint)
                new_model = f"Component/ModelInfo/{name}.engine__component__ModelInfo.bgyml"
                sarc.files[new_model] = write_byml(info, version)
                sarc.align[new_model] = sarc.align.get(old_model, 8)
                param["Components"]["ModelInfoRef"] = "?" + new_model
                self.restbl.set(new_model, max(self.restbl.get(old_model) if self.restbl.has(old_model) else 0,
                                               len(sarc.files[new_model]) + 0x100))
            sarc.files[new_param] = write_byml(param, version)
            data = sarc.to_bytes()
            rel = f"Pack/Actor/{name}.pack"
            self.restbl.set(rel, len(data) + margin + (0x1000 if respawn else 0))
            dest = out_romfs / (rel + ".zs")
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(self.codec.compress(dest.name, data))
            rsdb["ActorInfo"][name] = {"__new": True, "__copy_from": pot}
            rsdb["GameActorInfo"][name] = {"__new": True, "__copy_from": pot}
            if respawn:  # like the game's own *_Respawn pots: more instance heap (168 to 224 bytes), no IsRespawn
                rsdb["ActorInfo"][name]["InstanceHeapSize"] = {"add": 224}
                rsdb["GameActorInfo"][name]["IsRespawn"] = None
            if not tint or (pot, tint) in models:
                continue
            models.add((pot, tint))
            src = self.romfs / "Model" / f"{project}.{model_name}.bfres.zs"
            model = pot_tint.tint_model(self.codec.decompress(src), pot, tint)
            new_project = pot_tint.tinted_project(project, tint)
            dest = out_romfs / "Model" / f"{new_project}.{model_name}.bfres.zs"
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(self.codec.compress(dest.name, model))
            self.restbl.set(pot_tint.model_file(new_project, model_name), self.restbl.get(
                pot_tint.model_file(project, model_name)))
            textures.update((a, tint, pot_tint.object_of(pot)) for a in pot_tint.albedos(pot))
            anim = self.romfs / "Model" / f"{project}.anim.bfres.zs"  # the project's shared animations
            if anim.exists() and new_project not in anim_copied:
                anim_copied.add(new_project)
                dest = out_romfs / "Model" / f"{new_project}.anim.bfres.zs"
                dest.write_bytes(anim.read_bytes())
                self.restbl.set(f"Model/{new_project}.anim.bfres", self.restbl.get(f"Model/{project}.anim.bfres"))
        for tex, tint, obj in sorted(textures, key=str):
            src = self.romfs / "Tex" / f"{tex}.bntx.zs"
            new_tex = pot_tint.tinted_texture(tex, tint)
            dest = out_romfs / "Tex" / f"{new_tex}.bntx.zs"
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(self.codec.compress(dest.name, pot_tint.tint_bntx(self.codec.decompress(src),
                                                                         pot_tint.colour(tint, self.colours, obj))))
            self.restbl.set(f"Tex/{new_tex}.bntx", self.restbl.get(f"Tex/{tex}.bntx"))
        return rsdb

    def _write_pickups(self, pickups: dict[str, str], out_romfs: Path) -> dict[str, dict[str, dict]]:
        """Crée des objets ramassables sur mesure : copie du réceptacle de cœur qui donne un autre objet.

        pickups : {nouveau nom d'acteur: objet donné (ex. Item_Hookshot)}
        L'objet peut s'écrire « OBJET@ACTEUR » pour copier un autre acteur que le
        réceptacle (ex. un article de boutique Shop_Weapon_Shield_Deku). OBJET = « SELF » : l'objet
        donné porte le nom de l'acteur lui-même (jeton remplacé au ramassage par le module natif),
        paramètres d'inventaire copiés de ACTEUR.
        Écrit les archives et retourne les lignes RSDB à ajouter (fusionnées avec rsdb_changes)."""
        from .formats.sarc import Sarc
        from .patch import TOKEN_BASE

        bases: dict[str, tuple[bytes, int]] = {}
        liftable: dict[str, bytes] | None = None
        rsdb: dict[str, dict[str, dict]] = {"ActorInfo": {}, "GameActorInfo": {}, "PouchActorInfo": {}}
        for name, spec in sorted(pickups.items()):
            item, _, base = spec.partition("@")
            item, _, model_item = item.partition("%")  # ITEM%MODEL: another item's look (patch.WEAPON_DROPS)
            own = item == "OWN"  # OWN%ITEM: ITEM's look and pouch row, but the pickup is named after itself, so the
            if own:              # pickup script can tell this pickup (patch.pot_own_pickups); OWN%ITEM%MODEL:
                item, _, model_item = model_item.partition("%")  # MODEL's look (patch.remote_pickup)
                if model_item:  # another game's item: the Archipelago logo; an OoTRR dungeon key: a key (_look)
                    model_item = self._look(model_item)
            base = base or self.PICKUP_BASE
            pouch_from = item
            if item == "SELF":
                item, pouch_from = name, base
            if base not in bases:
                raw = self.codec.decompress(self.romfs / "Pack" / "Actor" / f"{base}.pack.zs")
                bases[base] = (raw, self.restbl.get(f"Pack/Actor/{base}.pack") - len(raw))
            base_raw, margin = bases[base]
            sarc = Sarc(base_raw)
            old_param = f"Actor/{base}.engine__actor__ActorParam.bgyml"
            new_param = f"Actor/{name}.engine__actor__ActorParam.bgyml"
            sarc.files[new_param] = sarc.files.pop(old_param)
            sarc.align[new_param] = sarc.align.pop(old_param)
            remote = self.mw_actors.get(item)  # a shop article selling another player's item (multiworld)
            if remote:
                from .multiworld import REMOTE_PLACEHOLDER
                pouch_from = REMOTE_PLACEHOLDER  # the key's own row does not exist yet (_write_mw_actors)
                self._use_owner_model(sarc, new_param, name, remote["item"])
            elif pouch_from != item:  # jeton SELF : modèle propre (copie de celui du cœur), redirigé en jeu
                self._use_item_model(sarc, new_param, name, base, pouch_params=False)
                for path, data in (self.token_model_files or {}).items():
                    sarc.files[path] = data
                    sarc.align[path] = 8
            elif self.pickup_models:
                # a song has no model of its own (its pack shows a rupee): the Fairy Ocarina's; a rupee sold in a
                # shop is a real rupee: its own model (not the base article's)
                if (model_item or item).startswith("Item_Melody_"):
                    model_item = self.SONG_MODEL
                self._use_item_model(sarc, new_param, name, item, pouch_params=not base.startswith("Shop_"),
                                     rupee=(model_item or item).startswith("TBox_Rupee_"),
                                     model_item=model_item or None)
            if base == TOKEN_BASE:
                # a Gold Skulltula's drop: taken on contact as the token (its PouchContentParam has DefaultAutoGet;
                # the item's or placeholder's did not: a button was needed, and Navi stayed silent [game, Longshot
                # v4.0.0, 2026-12-07; with it, HC GS 2 taken on contact and named its owner]). Written under the
                # pickup's own name: a shared path must keep the same content in every archive
                param = read_byml(sarc.files[new_param])
                ref = param["Components"].get("PouchContentRef", "").lstrip("?")
                if ref in sarc.files:
                    pouch = read_byml(sarc.files[ref])
                    pouch["DefaultAutoGet"] = True
                    own_ref = f"Component/PouchContentParam/{name}.game__component__PouchContentParam.bgyml"
                    sarc.files[own_ref] = write_byml(pouch, byml_version(sarc.files[ref]))
                    sarc.align[own_ref] = sarc.align.get(ref, 8)
                    param["Components"]["PouchContentRef"] = "?" + own_ref
                    sarc.files[new_param] = write_byml(param, byml_version(sarc.files[new_param]))
            if base == self.PICKUP_BASE:  # hookshottable, as a rupee (PICKUP_LIFTABLE_FILES)
                if liftable is None:
                    src = Sarc(self.codec.decompress(
                        self.romfs / "Pack" / "Actor" / f"{self.PICKUP_LIFTABLE_SOURCE}.pack.zs"))
                    liftable = {f: src.files[f] for f in self.PICKUP_LIFTABLE_FILES}
                    liftable.update({f: d for f, d in src.files.items()
                                     if f.startswith(("Phive/", "GameParameter/")) or f == self.PICKUP_PHYSICS})
                for path, data in liftable.items():
                    sarc.files[path] = data
                    sarc.align.setdefault(path, 8)
                param = read_byml(sarc.files[new_param])
                param["Components"]["LiftableRef"] = "?" + self.PICKUP_LIFTABLE_FILES[0]
                param["Components"]["PhysicsRef"] = "?" + self.PICKUP_PHYSICS
                param["Components"]["GameParameterTableRef"] = "?" + self.PICKUP_PARAMS
                sarc.files[new_param] = write_byml(param, byml_version(sarc.files[new_param]))
            if base.startswith("Shop_"):
                # article de boutique : vendu une seule fois (le bouclier Mojo d'origine réapparaît toujours)
                param = read_byml(sarc.files[new_param])
                param["Components"]["ActorGameDataSetting"] = self.SHOP_ONCE
                sarc.files[new_param] = write_byml(param, byml_version(sarc.files[new_param]))
            data = sarc.to_bytes()
            rel = f"Pack/Actor/{name}.pack"
            self.restbl.set(rel, len(data) + margin)
            dest = out_romfs / (rel + ".zs")
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(self.codec.compress(dest.name, data))
            rsdb["ActorInfo"][name] = {"__new": True, "__copy_from": base, "ActorName": name if own else item}
            rsdb["GameActorInfo"][name] = {"__new": True, "__copy_from": base}
            rsdb["PouchActorInfo"][name] = {"__new": True, "__copy_from": pouch_from}
            if name in self.pickup_prices:  # shop article of a PC-built mod: the shop reads this row's price
                rsdb["PouchActorInfo"][name]["BuyingPrice"] = self.pickup_prices[name]
        return rsdb

    def _write_pouch_table(self, out_romfs: Path) -> list[str]:
        """See open_key_items_with_medals. The file is not compressed in the RomFS."""
        raw = (self.romfs / POUCH_TABLE).read_bytes()
        root = read_byml(raw)
        open_key_items_with_medals(root)
        new = write_byml(root, byml_version(raw))
        self.restbl.resize_like(POUCH_TABLE, len(raw), len(new) + POUCH_TABLE_MARGIN)
        dest = out_romfs / POUCH_TABLE
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(new)
        return ["pouch table: the Key Items tab also opens with medallions"]

    def _write_silent_token(self, out_romfs: Path) -> list[str]:
        """Skip the token get animation while retaining its native no-respawn field."""
        from .patch import TOKEN_BASE

        table_rel = ("System/CombinationDataTableData/"
                     "Item_Token_Gold_game__death__DeathReasonProcedures.pp__CombinationDataTableData.bgyml")
        raw_table = (self.romfs / table_rel).read_bytes()
        table = silent_token_death_table(read_byml(raw_table))
        new_table = write_byml(table, byml_version(raw_table))
        self.restbl.resize_like(table_rel, len(raw_table), len(new_table))
        table_dest = out_romfs / table_rel
        table_dest.parent.mkdir(parents=True, exist_ok=True)
        table_dest.write_bytes(new_table)

        rel = f"Pack/Actor/{TOKEN_BASE}.pack"
        dest = out_romfs / (rel + ".zs")
        raw = self.codec.decompress(dest if dest.exists() else self.romfs / (rel + ".zs"))
        sarc = Sarc(raw)
        pouch_path = f"Component/PouchContentParam/{TOKEN_BASE}.game__component__PouchContentParam.bgyml"
        pouch = read_byml(sarc.files[pouch_path])
        pouch["PlayGetEventManyTimes"] = False
        sarc.files[pouch_path] = write_byml(pouch, byml_version(sarc.files[pouch_path]))
        data = sarc.to_bytes()
        self.restbl.set(rel, self.restbl.get(rel) + max(len(data) - len(raw), 0) + 0x8000)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(self.codec.compress(dest.name, data))
        return [f"{TOKEN_BASE}: silent pickup"]

    def _write_persistent_skulltula_death(self, out_romfs: Path) -> list[str]:
        """Persist a Gold Skulltula's defeat independently of the token get event."""
        table_rel = ("System/CombinationDataTableData/"
                     "Enemy_Skulltula_Gold_game__death__DeathReasonProcedures.pp__CombinationDataTableData.bgyml")
        raw = (self.romfs / table_rel).read_bytes()
        table = persistent_skulltula_death_table(read_byml(raw))
        new = write_byml(table, byml_version(raw))
        self.restbl.resize_like(table_rel, len(raw), len(new))
        dest = out_romfs / table_rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(new)
        return ["Enemy_Skulltula_Gold: persist defeat on death"]

    collision_removals: dict = {}  # {static compound file: [actor hash]} (World.collision_removals)

    def _write_collision(self, removals: dict[str, list[int]], out_romfs: Path) -> list[str]:
        """Takes baked map collision away (formats/bphsc.remove_actors). Same size: no RESTBL change."""
        from .formats import bphsc

        report = []
        for rel, actors in sorted(removals.items()):
            path = self.romfs / (rel + ".zs")
            new = bphsc.remove_actors(self.codec.decompress(path), [int(a) for a in actors])
            dest = out_romfs / (rel + ".zs")
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(self.codec.compress(path.name, new))
            report.append(f"{rel}: baked collision of {len(actors)} actors removed")
        return report

    def _write_child_ice_walk(self, out_romfs: Path) -> list[str]:
        """Child Link walks on ice floors (child_ice): the game gives him no ice animation."""
        path = self.romfs / child_ice.CHILD_ANIM_GRAPH
        dest = out_romfs / child_ice.CHILD_ANIM_GRAPH
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(self.codec.compress(path.name, child_ice.replace_ice_clips(self.codec.decompress(path))))
        return [f"{child_ice.CHILD_ANIM_GRAPH}: the child walks on ice with his usual animations"]

    def build(self, changes: dict[int, dict], out_romfs: Path | str,
              start_flags: dict[str, object] | None = None,
              event_changes: dict[str, dict[str, str]] | None = None,
              pack_changes: dict[str, dict[str, dict]] | None = None,
              rsdb_changes: dict[str, dict[str, dict]] | None = None,
              pickups: dict[str, str] | None = None,
              event_skips: dict[str, list[str]] | None = None,
              start_items: list[str] | None = None,
              moat_gate: bool = False,
              logic_patches: dict[str, dict[str, str]] | None = None,
              logic_ints: dict[str, list] | None = None,
              bool_exps: dict[str, list] | None = None,
              start_warp: tuple[str, str] | None = None,
              scrub_sales: dict[str, int] | None = None,
              scrub_progressive: dict[str, list[list[str]]] | None = None,
              timeline_skips: dict[str, list[str]] | None = None,
              timeline_fade_in: list[str] | None = None,
              ainb_edits: dict[str, dict] | None = None,
              key_events: dict[str, tuple[str, str]] | None = None,
              mw_events: dict[str, str] | None = None,
              mw_actors: dict[str, dict[str, str]] | None = None,
              mw_navi: dict | None = None,
              logic_graph_edits: dict[str, dict] | None = None,
              event_entry_gates: dict[str, dict[str, dict[str, str]]] | None = None,
              mw_item_actions: bool = False) -> list[str]:
        """changes : {hash: {"Drop__DropActor": "...", "GetEventName": ... ou None pour supprimer}}
        start_flags : {nom de drapeau: valeur au début d'une nouvelle partie}
        event_changes : {flux d'événements: {ancien objet: nouvel objet}}"""
        out_romfs = Path(out_romfs)
        self.trap_open_flags = {}
        self.short_scenes = bool(timeline_skips)  # skip_cutscenes=safe (boss_rooms: a fight starts without its scene)
        self.boss_skips = event_skips  # steps of the exit script a replaced boss scene must not bring back
        from .patch import pot_own_pickups
        # rupees of shuffled objects (patch.pickup_flag): no pickup script, their flag is set by the game
        self.silent_pickups = {c["Drop__DropActor"]: c["__pot"]["flag"] for c in changes.values()
                               if "__pot" in c and c["__pot"].get("flag") == f"IsGet.{c.get('Drop__DropActor')}"
                               and c["Drop__DropActor"] in (pickups or {})}
        self.pot_own = {a: v for a, v in pot_own_pickups(pickups or {}).items() if a not in self.silent_pickups}
        report = self._write_collision(self.collision_removals, out_romfs)
        applied: set[int] = set()
        conditional_chests: dict[str, tuple[str, object]] = {}  # {new chest actor: (chest's own type, marker)}
        pot_variants: set[tuple[str, bool | str, bool]] = set()  # (pot actor, tint, respawning) copies (pot_tint)
        chest_skins: dict[str, tuple[str, str, str]] = {}  # {painted chest actor: (its chest, RSDB row, look)}
        unpainted = chest_looks.missing_library()
        for path in self.find_files_with(set(changes)):
            raw = self.codec.decompress(path)
            root = read_byml(raw)
            # acteurs retirés de la carte (ex. PNJ qui bloque un passage)
            removed = [a for a in root["Actors"] if changes.get(a.get("Hash"), {}).get("__delete")]
            if removed:
                gone = {a["Hash"] for a in removed}
                root["Actors"] = [a for a in root["Actors"] if a["Hash"] not in gone]
                # plus aucune référence vers eux : liens, logique de groupe (AiGroups), listes de groupes
                for a in root["Actors"]:
                    if "Links" in a:
                        a["Links"] = [l for l in a["Links"] if l.get("Dst") not in gone]
                if "AiGroups" in root:
                    dropped = [g for g in root["AiGroups"]
                               if any(r.get("Reference") in gone for r in g.get("References", []))]
                    root["AiGroups"] = [g for g in root["AiGroups"] if g not in dropped]
                    report += [f"{path.name}: logique de groupe retirée {g.get('Logic')}" for g in dropped]
                for key in ("FarDeleteGroups", "SimultaneousGroups"):
                    if key in root:
                        root[key] = [[h for h in grp if h not in gone] for grp in root[key]]
                        root[key] = [grp for grp in root[key] if grp]
                for a in removed:
                    applied.add(a["Hash"])
                    report.append(f"{path.parent.name}/{path.name}: {a['Hash']} {a.get('Gyaml')} retiré")
            added = []
            traps, untrapped = [], []
            for actor in root["Actors"]:
                change = changes.get(actor.get("Hash"))
                if not change:
                    continue
                for clone in change.get("__clone", []):
                    # nouvel acteur : copie de celui-ci (après modification), décalée et renommée
                    added.append((actor, clone))
                dyn = actor.setdefault("Dynamic", {})
                was_trap = actor.get("Gyaml") == ICE_TRAP_ACTOR
                vanilla_drop = dyn.get("Drop__DropActor")
                # setting chest_appearance: first the chest of the look's size, so the keys below (a progressive
                # chest is built on it) apply to it
                look = change.get(chest_looks.LOOK)
                original_type = actor.get("Gyaml", "")
                kept = actor.get("Hash") in chest_looks.KEPT  # its actor stays: only the model changes
                if look and chest_looks.is_chest(original_type):
                    actor["Gyaml"] = original_type if kept else chest_looks.resized(original_type, look)
                else:
                    look = None
                for key, value in change.items():
                    if key == chest_looks.LOOK:
                        continue
                    if key == "__clone":
                        continue
                    if key == "__pot":  # a shuffled pot becomes its yellow and / or respawning copy (pot_tint)
                        old = actor.get("Gyaml", "")
                        if not pot_tint.BREAKABLE_ACTOR.match(old):
                            raise ValueError(f"{actor['Hash']}: {old} is not a breakable that can be "
                                             "copied")
                        tint, respawn = value.get("tint") or False, bool(value.get("respawn"))
                        if value.get("look") and pot_tint.can_tint(old):  # setting breakable_appearance
                            tint = value["look"]
                        elif pot_tint.can_tint(old) and self.colours.get(
                                pot_tint.colour_part(pot_tint.object_of(old), pot_tint.JUNK_LOOK)):
                            tint = pot_tint.JUNK_LOOK
                        flag = value.get("flag")  # respawns holding its item until this flag says it was taken
                        if flag and self._game_flags().get(flag_hash(flag)) is None \
                                and flag not in {f for _, f in self.pot_own.values()} \
                                and flag not in self.silent_pickups.values():
                            flag = None
                        pot_variants.add((old, tint, respawn))
                        actor["Gyaml"] = pot_tint.variant_actor(old, tint, respawn)
                        if flag and (pot_tint.KEPT_ACTOR.match(old) or vanilla_drop == pot_tint.BUG_DROP):
                            # a tree (and what hides bugs) comes back: the vanilla one stands there once the item is taken
                            actor["Presence"] = pot_tint.presence(flag, True)
                            added.append((actor, taken_tree(actor, old, vanilla_drop, pot_tint.presence(flag, False))))
                        elif flag:
                            # gone for good once the item is taken. Not lazy: a flag only read when the area loads let
                            # the broken object come back as the item was picked up. A grass tuft's drawing is its own
                            # actor (Reference link) and goes with it, or it would stay under Link
                            gone = pot_tint.presence(flag, True)
                            actor["Presence"] = gone
                            linked = {l.get("Dst") for l in actor.get("Links", [])}
                            for drawing in root["Actors"]:
                                if drawing.get("Hash") in linked and drawing.get("Gyaml") == pot_tint.GRASS_DRAWING:
                                    drawing["Presence"] = dict(gone)
                        report.append(f"{path.parent.name}/{path.name}: {actor['Hash']} Gyaml: {old} -> "
                                      f"{actor['Gyaml']} (unchecked tint / respawn{' until ' + flag if flag else ''})")
                        continue
                    if key == "__links":  # the actor's links replaced (a shop article without its boards)
                        actor["Links"] = [dict(l) for l in value]
                        report.append(f"{path.parent.name}/{path.name}: {actor['Hash']} {len(value)} links")
                        continue
                    if key == "__add_links":  # liens ajoutés (ex. marchand -> copie d'un article)
                        actor.setdefault("Links", []).extend(dict(l) for l in value)
                        report.append(f"{path.parent.name}/{path.name}: {actor['Hash']} {len(value)} liens ajoutés")
                        continue
                    if key == "Presence" and value is None:  # condition d'apparition retirée
                        actor.pop("Presence", None)
                        report.append(f"{path.parent.name}/{path.name}: {actor['Hash']} Presence retirée")
                        continue
                    if key in ("Presence", "Rotate", "Translate"):  # champs de l'acteur lui-même
                        actor[key] = type(actor.get(key, value))(value) if key != "Presence" else dict(value)
                        report.append(f"{path.parent.name}/{path.name}: {actor['Hash']} {key}: {value}")
                        continue
                    if key == "__ice_trap":  # patch.ICE_TRAP_CHEST: the chest becomes a trap chest (_add_ice_trap)
                        report.append(f"{path.parent.name}/{path.name}: {actor['Hash']} Gyaml: {actor.get('Gyaml')} -> "
                                      f"{ICE_TRAP_ACTOR} (ice trap)")
                        actor["Gyaml"] = ICE_TRAP_ACTOR
                        for field in ("Drop__DropActor", "Drop__DropActor_Substitute", "Drop__CheckActor",
                                      "GetEventName"):
                            dyn.pop(field, None)
                        traps.append(actor)
                        continue
                    if key == "__progressive_chest":  # progressive item: conditional chest (patch.progressive_chest)
                        from .patch import progressive_chest_gyaml
                        old = actor.get("Gyaml", "")
                        actor["Gyaml"] = progressive_chest_gyaml(value, old)
                        if not actor["Gyaml"].startswith("Obj_TBox_A_06"):  # 3 steps / big chest: written below
                            conditional_chests[actor["Gyaml"]] = (old, value)
                        if old != actor["Gyaml"]:
                            report.append(f"{path.parent.name}/{path.name}: {actor['Hash']} Gyaml: {old} -> "
                                          f"{actor['Gyaml']} (progressive item)")
                        continue
                    if key == "Gyaml":  # type d'acteur (ex. remplacer un cœur par un coffre)
                        old = actor.get("Gyaml")
                        actor["Gyaml"] = value
                        report.append(f"{path.parent.name}/{path.name}: {actor['Hash']} Gyaml: {old} -> {value}")
                        continue
                    old = dyn.get(key)
                    if value is None:
                        dyn.pop(key, None)
                    else:
                        dyn[key] = value
                    report.append(f"{path.parent.name}/{path.name}: {actor['Hash']} {key}: {old} -> {value}")
                if look:
                    from .patch import progressive_chest_gyaml
                    base = original_type if kept else chest_looks.resized(original_type, look)
                    # a vanilla conditional chest (bombs) stays conditional at its new size
                    if original_type.startswith("Obj_TBox_A_06") and actor["Gyaml"] == base != original_type:
                        actor["Gyaml"] = progressive_chest_gyaml(True, base)
                        if not actor["Gyaml"].startswith("Obj_TBox_A_06"):
                            conditional_chests[actor["Gyaml"]] = (base, True)
                    chest = actor["Gyaml"]
                    skin = chest_looks.skin_for(chest, look, self.colours, kept)
                    if skin and not unpainted and chest != ICE_TRAP_ACTOR:
                        name = chest_looks.skinned_actor(chest, skin)
                        row = chest  # the RSDB row copied; a conditional copy's is its base chest's
                        if chest.startswith("Obj_OoTRR_"):
                            size = chest_looks.size_of(chest)
                            row = "Obj_TBox_A_06" if size == 1 else f"Obj_TBox_A_0{size}"
                            row += "_NoBake" if chest.endswith("_NoBake") else ""
                        chest_skins[name] = (chest, row, skin)
                        actor["Gyaml"] = name
                    if actor["Gyaml"] != original_type:
                        report.append(f"{path.parent.name}/{path.name}: {actor['Hash']} Gyaml: {original_type} -> "
                                      f"{actor['Gyaml']} (chest look: {look})")
                if was_trap and actor.get("Gyaml") != ICE_TRAP_ACTOR:
                    untrapped.append(actor)
                applied.add(actor["Hash"])
            for actor in untrapped:
                _remove_ice_trap(root, actor)
                self.trap_open_flags[int(actor["Hash"])] = trap_open_flag(actor["Hash"])
            for actor in traps:
                _add_ice_trap(root, actor)
            for source, clone in added:
                import copy
                from .formats.byml import U32, U64
                new_actor = copy.deepcopy(source)
                new_actor["Hash"] = U64(clone["Hash"])
                new_actor["SRTHash"] = U32(clone["Hash"] & 0xFFFFFFFF)
                if "Phive" in new_actor:
                    new_actor["Phive"] = {"Placement": {"ID": U64(clone["Hash"])}}
                new_actor["Gyaml"] = clone.get("Gyaml", source["Gyaml"])
                new_actor.pop("Links", None)
                if "Links" in clone:  # liens propres à la copie (ex. marchand -> articles de la variante)
                    # built from the original map: without the links to the actors removed above (a merchant
                    # copy linked to a removed quantity board crashed the game when Link talked to it)
                    gone = {a["Hash"] for a in removed}
                    new_actor["Links"] = [{**l, "Dst": U64(l["Dst"]), "Src": U64(l["Src"])}
                                          for l in clone["Links"] if l.get("Dst") not in gone]
                if "Translate" in clone:
                    new_actor["Translate"] = [float(v) for v in clone["Translate"]]
                else:
                    off = clone.get("Offset", [0.0, 0.0, 0.0])
                    new_actor["Translate"] = [type(v)(v + o) for v, o in zip(source["Translate"], off)]
                if "DropActor" in clone:  # the copy drops what the original map's actor did (None: its default table)
                    dyn_copy = new_actor.setdefault("Dynamic", {})
                    if clone["DropActor"] is None:
                        dyn_copy.pop("Drop__DropActor", None)
                    else:
                        dyn_copy["Drop__DropActor"] = clone["DropActor"]
                for key in ("Rotate", "Presence", "Dynamic"):
                    if key in clone:
                        new_actor[key] = list(clone[key]) if key == "Rotate" else dict(clone[key])
                if any(a.get("Hash") == new_actor["Hash"] for a in root["Actors"]):
                    raise KeyError(f"hash déjà utilisé dans {path.name} : {clone['Hash']}")
                root["Actors"].append(new_actor)
                for group in clone.get("AiGroups", []):  # logic groups of the copy (a guard and its anchor), as the original's
                    hashes = [U64(r["Reference"]) for r in group["References"]]
                    root.setdefault("AiGroups", []).append({
                        "Hash": U64(group["Hash"]), "Logic": group["Logic"],
                        "References": [{**r, "Reference": U64(r["Reference"])} for r in group["References"]]})
                    for key in ("FarDeleteGroups", "SimultaneousGroups"):
                        root.setdefault(key, []).append(list(hashes))
                report.append(f"{path.parent.name}/{path.name}: nouvel acteur {new_actor['Hash']} {new_actor['Gyaml']}")
            new = write_byml(root, byml_version(raw))
            rel = path.relative_to(self.romfs).as_posix()
            self.restbl.resize_like(rel[:-3], len(raw), len(new))
            dest = out_romfs / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(self.codec.compress(path.name, new))

        missing = set(changes) - applied
        if missing:
            raise KeyError(f"acteurs introuvables : {sorted(missing)}")
        self.mw_actors = mw_actors or {}  # _write_pickups: the shop articles selling one
        saved_ints = [e["timer"] for e in (ainb_edits or {}).values() if "timer" in e]
        for e in (ainb_edits or {}).values():
            saved_ints += list((e.get("debug") or {}).values())
            for names in (e.get("slots") or {}).values():
                saved_ints += names
        if mw_events:  # multiworld: one saved Int per remote chest, and the received items counter
            saved_ints += sorted(mw_events.values())
        saved_ints += sorted(spec["counter"] for spec in self.mw_remote.values())  # remote gifts and ground items
        saved_ints += sorted({c for entries in self.mw_own_gifts.values() for _, c in entries})  # own gifts
        saved_ints += [self.SARIA_BALLOON_INT] if self.saria_balloon else []
        saved_ints += sorted(self.mw_scrub_counts.values())  # sales of the scrubs' items (multiworld)
        saved_ints += sorted({c for entries in self.mw_keep_entries.values() for _, c in entries}
                             | {spec[3] for spec in self.mw_keep_copies.values()})  # chests keeping their event
        if mw_events or self.mw_remote or mw_item_actions:
            from .multiworld import RECEIVED_COUNTER
            saved_ints.append(RECEIVED_COUNTER)
        if mw_item_actions:
            from .mw_items import DEATH_REQUEST, POUCH_ACTION_ACK, POUCH_ACTION_REQUESTS
            saved_ints += [*POUCH_ACTION_REQUESTS, POUCH_ACTION_ACK, DEATH_REQUEST]
        if mw_navi:
            saved_ints.append(mw_navi["mark"])
        if any(self._silent_gift(old, steps) for entries in self.gift_progressive.values()
               for _, _, old, steps in entries):
            saved_ints.append(self.GIFT_BALLOON_INT)  # the silent gifts' balloons (_progressive_gift)
        saved_ints = list(dict.fromkeys(saved_ints))
        saved_bools = []
        if self.given_flags:
            from .world import DAMPE_FLAG, GIVEN_MODULES, WINDMILL_FLAG
            saved_bools = [DAMPE_FLAG, WINDMILL_FLAG] + [flag for flag, _, _ in FAIRY_GIVEN.values()]
            logic_patches = {**(logic_patches or {}), **GIVEN_MODULES}
        saved_bools = saved_bools + list(self.extra_saved_bools) + [f for _, f in self.pot_own.values()] \
            + boss_rooms.flags(self.boss_rooms) + sorted(self.trap_open_flags.values())
        self.letter_flag = KING_ZORA_MOVED_EXP in (bool_exps or {})
        if self.letter_flag:
            saved_bools = saved_bools + [LETTER_SHOWN_FLAG]
        if self.extra_bool_exps:
            bool_exps = {**(bool_exps or {}), **self.extra_bool_exps}
        if self.boss_rooms:
            bool_exps = {**(bool_exps or {}), **boss_rooms.bool_exps(self.boss_rooms)}
            logic_patches = {**(logic_patches or {}), **boss_rooms.logic_patches(self.boss_rooms)}
        if start_flags or bool_exps or saved_ints or saved_bools or self.silent_pickups:
            report += self._write_gamedata(start_flags or {}, out_romfs, bool_exps, saved_ints, saved_bools)
        if True:  # ERA_FLOW (épée Kokiri au changement d'époque) est toujours modifié
            report += self._write_events(event_changes or {}, out_romfs, event_skips, start_items, moat_gate,
                                         start_warp, scrub_sales, scrub_progressive, timeline_skips,
                                         timeline_fade_in, event_entry_gates)
        if logic_patches:
            report += self._write_logic(logic_patches, out_romfs)
        if self.schedule_flags:
            report += self._write_schedule_flags(out_romfs)
        if self.letter_flag:
            report += self._write_king_zora_schedule(out_romfs)
        if logic_graph_edits:
            edited_modules = set(logic_patches or {}) | set(logic_ints or {})
            duplicates = set(logic_graph_edits) & edited_modules
            if duplicates:
                raise ValueError(f"modules edited twice: {sorted(duplicates)}")
            report += self._write_logic_graph_edits(logic_graph_edits, out_romfs)
        if logic_ints:
            if set(logic_ints) & set(logic_patches or {}):
                raise ValueError(f"modules edited twice: {sorted(set(logic_ints) & set(logic_patches))}")
            report += self._write_logic_ints(logic_ints, out_romfs)
        navi = (ainb_edits or {}).get("navi_return")
        navi_texts = self._navi_texts(mw_navi["balloons"]) if mw_navi else None
        fast_balloons = {str(n): [] for n, _ in self._fast_balloons().values()}
        if fast_balloons:
            if mw_navi and set(fast_balloons) & {str(n) for n in mw_navi["balloons"]}:
                raise ValueError("fast_songs and multiworld balloons share numbers")
            navi_texts = {**(navi_texts or {}), **self._fast_navi_texts()}
        if scrub_sales or mw_actors or navi or navi_texts or self.hints or self.skulltula_rewards \
                or self.theater_prizes:
            progressive_items = {step[0] for chain in (scrub_progressive or {}).values() for step in chain}
            items = sorted(set(scrub_sales or {}) | progressive_items | set(self.scrub_message_items)) \
                if scrub_sales else []
            report += self._write_messages(items, out_romfs,
                                           self._mw_texts(mw_actors) if mw_actors else None, bool(navi),
                                           navi_texts)
        if mw_navi or fast_balloons:
            report += self._write_navi_balloons({**(mw_navi or {}).get("balloons", {}), **fast_balloons}, out_romfs)
        if key_events or mw_events:
            report += self._write_key_flows(key_events or {}, out_romfs, mw_events)
        if self.mw_keep_copies:
            report += self._write_keep_copies(out_romfs)
        if pack_changes:
            report += self._write_packs(pack_changes, out_romfs)
        if ainb_edits:
            report += self._write_ainb_edits(ainb_edits, out_romfs, pack_changes)
        if self.drop_chains:
            report += self._write_progressive_drops(out_romfs)
        rsdb_all: dict[str, dict[str, dict]] = {t: dict(rows) for t, rows in (rsdb_changes or {}).items()}
        if navi:
            navi_report, rows_by_table = self._write_navi_return(navi, out_romfs, mw_item_actions)
            report += navi_report
            for table, rows in rows_by_table.items():
                rsdb_all.setdefault(table, {}).update(rows)
        elif mw_item_actions:
            raise ValueError("mw_item_actions needs the way back (navi_return): its event gives the items")
        if pickups:
            for table, rows in self._write_pickups(pickups, out_romfs).items():
                rsdb_all.setdefault(table, {}).update(rows)
            report.append(f"{len(pickups)} objets ramassables créés : {pickups}")
        if self.merchant_variants:
            for table, rows in self._write_merchant_variants(out_romfs).items():
                rsdb_all.setdefault(table, {}).update(rows)
            report.append(f"shop merchant copies: {len(self.merchant_variants)}")
        tag_copies = {v["name"]: v["keeper"] for v in self.merchant_variants}
        if pot_variants:
            variants = sorted(pot_variants, key=str)
            for table, rows in self._write_tinted_pots(variants, out_romfs).items():
                rsdb_all.setdefault(table, {}).update(rows)
            names = {pot_tint.variant_actor(*v): v[0] for v in variants}
            tag_copies.update(names)
            report.append(f"pot copies: {', '.join(sorted(names))}")
        tag_copies.update({name: row for name, (_, row, _) in chest_skins.items()})
        no_preload = tuple(sorted(name for name, spec in (pickups or {}).items()
                                  if not spec.partition("@")[2].startswith("Shop_")))
        if tag_copies or no_preload:  # one write: the Tag table is read from the game's RomFS each time
            report += self._write_actor_tags(tag_copies, out_romfs, no_preload)
        if conditional_chests:
            for table, rows in self._write_conditional_chests(conditional_chests, out_romfs).items():
                rsdb_all.setdefault(table, {}).update(rows)
            report.append(f"conditional chest copies: {', '.join(sorted(conditional_chests))}")
        if chest_skins:  # after the conditional chests: a painted chest is a child of the actor it paints
            for table, rows in self._write_chest_skins(chest_skins, out_romfs).items():
                rsdb_all.setdefault(table, {}).update(rows)
            report.append(f"painted chests: {', '.join(sorted(chest_skins))}")
        if unpainted and any(chest_looks.LOOK in c for c in changes.values()):
            report.append(f"chest colours skipped: {unpainted} is missing (only the chest sizes change)")
        if mw_actors:
            for table, rows in self._write_mw_actors(mw_actors, out_romfs).items():
                rsdb_all.setdefault(table, {}).update(rows)
            report.append(f"{len(mw_actors)} multiworld chest items created, {len(self.mw_models)} with their item's "
                          f"model")
        requiem_rows, requiem_report = self._fast_requiem(out_romfs)
        report += requiem_report
        for table, rows in requiem_rows.items():
            rsdb_all.setdefault(table, {}).update(rows)
        report += self._write_ap_model(out_romfs)
        report += self._write_child_ice_walk(out_romfs)
        report += cosmetics.write(self.romfs, out_romfs, self.codec, self.restbl, self.colours)
        report += title_logo.write(self.romfs, out_romfs, self.codec, self.title_word)
        report += music.write(self.romfs, out_romfs, self.codec, self.music, self.music_seed, self.music_choices,
                              self.music_folder)
        report += sounds.write(self.romfs, out_romfs, self.codec, self.sound_seed, self.sound_choices, self.sound_folder)
        for table, rows in boss_rooms.table_rows(self.boss_rooms).items():
            rsdb_all.setdefault(table, {}).update(rows)
        for table, rows in boss_rooms.arrival_rows(self._reward_arrivals()).items():
            rsdb_all.setdefault(table, {}).update(rows)
        for name, key in self._reward_arrivals().items():
            boss_rooms.write_arrival(self, out_romfs, name, key)
        if self.reward_skip:
            for table, rows in self._quick_chest_rows().items():
                rsdb_all.setdefault(table, {}).update(rows)
        if self.grotto_swap or self.grottos:
            for table, rows in grottos.table_rows(self.romfs, self.grotto_swap or self.grottos).items():
                rsdb_all.setdefault(table, {}).update(rows)
        if rsdb_all:
            report += self._write_rsdb(rsdb_all, out_romfs)
        report += self._write_pouch_table(out_romfs)
        report += self._write_persistent_skulltula_death(out_romfs)
        report += self._write_silent_token(out_romfs)
        if self.ignore_b_on_choices:  # last: every script is written by now
            report += self._write_no_choice_cancel(out_romfs)
        if self.boss_rooms:  # after every map and script edit: it edits what the mod already holds
            report += boss_rooms.write(self, self.boss_rooms, out_romfs)
        if self.grotto_swap or self.grottos:
            report += grottos.write(self, self.grotto_swap or self.grottos, out_romfs)

        rel = self.restbl_path.relative_to(self.romfs)
        dest = out_romfs / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(zstandard.ZstdCompressor(level=16).compress(self.restbl.to_bytes()))
        return report


def emulator_root() -> Path:
    r"""Dossier de données de l'émulateur : $OOTRR_EMU_DIR, sinon %APPDATA%\fritchii (Fritchii récent)
    s'il existe, sinon %APPDATA%\eden (Eden et anciennes versions de Fritchii)."""
    if os.environ.get("OOTRR_EMU_DIR"):
        return Path(os.environ["OOTRR_EMU_DIR"])
    appdata = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    for name in ("fritchii", "eden"):
        if (appdata / name / "load").is_dir():
            return appdata / name
    return appdata / "eden"


def install(mod_dir: Path, eden_root: Path, name: str) -> Path:
    """Copie le mod dans le dossier de mods de l'émulateur (load/<TitleID>/<nom>)."""
    target = eden_root / "load" / TITLE_ID / name
    try:
        if target.exists():
            shutil.rmtree(target)
        shutil.copytree(mod_dir, target)
    except PermissionError:
        raise SystemExit(f"Error: files of the {name} mod are locked. Close the emulator (or the game) and run the command again.")
    return target
