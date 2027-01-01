"""Chargement et validation des données du monde (objets, régions, lieux)."""

from __future__ import annotations

import json
import os
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import bosses as bosses_mod
from . import entrances as entrances_mod
from . import grottos as grottos_mod
from . import keys as keys_mod
from . import precompleted as precompleted_mod
from .rules import Rule, RuleCompiler, RuleError
from .settings import COUNT_LIMITS

DATA_DIR = Path(__file__).parent / "data"

LOCATION_KINDS = ("general", "song", "reward")

# nom de donjon dans la logique -> nom utilisé par le jeu (dossiers Banc, drapeaux DungeonInfo.*)
GAME_DUNGEONS = {
    "Deku Tree": "InsideTheDekuTree",
    "Dodongos Cavern": "DodongoCavern",
    "Jabu Jabus Belly": "InsideJabuJabuBelly",
    "Forest Temple": "ForestTemple",
    "Fire Temple": "FireTemple",
    "Water Temple": "WaterTemple",
    "Shadow Temple": "ShadowTemple",
    "Spirit Temple": "SpiritTemple",
    "Bottom of the Well": "BottomOfTheWell",
    "Ice Cavern": "IceCavern",
    "Gerudo Proving Grounds": "GerudoTrainingGround",
}
JUNK_REPLACEMENT = "TBox_Rupee_Green"
# Ice trap (setting ice_traps): not a pouch item but the trap chest actor itself (Obj_TBox_A_04), so it only goes in the
# vanilla trap chests and the chests of data/ice_traps.json. Turned off, the vanilla traps become ICE_TRAP_OFF in the
# pool. The levels above "normal" also turn green and blue rupees of the pool into traps, up to that share of the most
# traps possible: every green and blue rupee, as far as there are chests for them.
ICE_TRAP = "Ice_Trap"
# Items a chest only gives when Link already has the bag (patch.bomb_chest)
BOMB_ITEM_PREFIX = ("Item_BombBundle", "Item_BombchuBundle")
ICE_TRAP_OFF = "TBox_Rupee_Blue"
ICE_TRAP_EXTRA = ("TBox_Rupee_Green", "TBox_Rupee_Blue")
ICE_TRAP_LEVELS = {"chilly": 0.25, "frozen": 0.5, "blizzard": 0.75, "ice_age": 1.0}  # share of the most traps
# Large Magic Jar (Shadow Temple chest): given anywhere, it gave the magic meter to a Link without magic (reported by
# players 2026-12-07; PouchActorInfo only has MPRecover 120). It joins the pool as junk instead (native kMagicJar).
MAGIC_JAR = "Tbox_MagicJar_Large"
# breakables (PC-built mod only): setting -> data file; kind -> setting that shuffles it
BREAKABLE_FILES = {"shuffle_pots": "pots.json", "shuffle_crates": "crates.json", "shuffle_grass": "grass.json",
                   "shuffle_rocks": "rocks.json", "shuffle_pillars": "pillars.json",
                   "shuffle_boulders": "boulders.json", "shuffle_beehives": "beehives.json",
                   "shuffle_palm_fruits": "palm_fruits.json", "shuffle_trees": "trees.json",
                   "shuffle_ice": "ice_pillars.json"}
BREAKABLE_SETTINGS = {"pot": "shuffle_pots", "crate": "shuffle_crates", "grass": "shuffle_grass",
                      "rock": "shuffle_rocks", "pillar": "shuffle_pillars",
                      "boulder": "shuffle_boulders", "hive": "shuffle_beehives", "palm": "shuffle_palm_fruits",
                      "tree": "shuffle_trees", "ice": "shuffle_ice"}
# GameActorInfo hides these models with the Lens of Truth; their map collision is separate.
GLASS_TRUTH_DISAPPEAR_ACTORS = (
    "Obj_CrumblingGanonCastle_CrackWall_A_01",
    "Obj_DesertColossus_CrackWall_A_01",
    "Obj_DodongoCave_CrackWall_A_01",
    "Obj_DodongoCave_CrackWall_A_02",
    "Obj_FireTemple_CrackWall_A_01",
    "Obj_GerudoTrainingGround_CrackWall_A_01",
    "Obj_ShadowTemple_CrackWall_A_01",
    "Obj_ShadowTemple_CrackWall_A_02",
    "Obj_ShadowTemple_CrackWall_A_03",
    "Obj_SpiritTemple_CrackWall_A_01",
    "Obj_SpiritTemple_CrackWall_A_02",
    "Obj_WaterTemple_CrackWall_A_01",
    "WallCrack",
)
# réglage skip_child_zelda : ces lieux donnent leur objet dès la nouvelle partie
SKIP_CHILD_ZELDA = ("HC Zeldas Letter", "Song from Impa")
# scène de Rauru sautée : la récompense de la poche de Link est donnée au départ
LINKS_POCKET = "Links Pocket"
SKIP_RAURU_FLAGS = ("HavePlayedEvent.Dm_TimeTemple_0040",)  # 1re fois l'épée tirée -> salle des sages
# scènes qui donnent chaque récompense de boss (l'objet y est nommé en clair) ; .110 = version de la mise à jour
REWARD_EVENTS = {
    "Queen Gohma": ["Dm_Kokiri_0130"],
    "King Dodongo": ["Dm_DeathMtTrail_0025"],
    "Barinade": ["Dm_ZoraFountain_0030", "Dm_InsideJabu_Jabu_0030", "Dm_InsideJabu_Jabu_0030.110"],
    "Phantom Ganon": ["Dm_Awake_Forest_Get", "Dm_Awake_Forest_Get.110"],
    "Volvagia": ["Dm_Awake_Fire_Get", "Dm_Awake_Fire_Get.110"],
    "Morpha": ["Dm_Awake_Water_Get", "Dm_Awake_Water_Get.110"],
    "Bongo Bongo": ["Dm_Awake_Shadow_Get", "Dm_Awake_Shadow_Get.110"],
    "Twinrova": ["Dm_Awake_Spirit_Get", "Dm_Awake_Spirit_Get.110"],
}
# réglage open_door_of_time : la quête « DoorOfTime » démarre à l'étape Step06 (porte ouverte),
# donc Zelda et Impa ne sont plus là : leurs objets sont donnés au départ. L'Ocarina du Temps
# reste dans les douves (module modifié pour l'étape Step06), ramassable avec les 3 pierres.
OPEN_DOOR_START = SKIP_CHILD_ZELDA
# Set by the guard's ShowItem_ZeldaLetter entry (Npc_Hylia_Soldier_003) when the letter is shown [files]; skip_child_zelda
# starts with the letter, so the gate starts open as if it had been shown.
KAKARIKO_GATE_FLAG = "Npc_Hylia_Soldier_003_GateOpen"
DOOR_OF_TIME_STEP = ("Enum", 931730378, "Step06")  # état de la quête (enum GameData sans nom connu)
# Rencontrer Zelda (Goto_HyruleCastle:Goto_HyruleCastle_MeetZelda) fait passer la quête Goto_HyruleCastle à
# Complete et DoorOfTime à Step01 ; c'est ce qui lance le cycle jour / nuit. Avec skip_child_zelda (ou la
# porte ouverte), ces états sont posés au départ. Enum de Goto_HyruleCastle : hash relevé dans l'expression
# Goto_HyruleCastle_IsCompleted_Exp.
MEET_ZELDA_QUEST = ("Enum", 3683238313, "Complete")
# départ adulte : drapeau de l'époque (vrai = enfance), épée donnée (elle sert à redevenir enfant)
ADULT_FLAG = "Sequence_IsChildhood"
# gerudo_fortress = fast: when a carpenter is freed, SageOfSpirit_RescueCarpenter:StepCheck_Clear reads this rescue
# counter (Check_NumOfCarpenterHelped adds 1 first; _02 counts down from 4) and at 4 starts
# Meet_FourCarpenter_ClearEvent (scene Dm_Gerudo_0025, the membership card); starting at 3 = one carpenter is enough
CARPENTER_COUNTERS = {"GerudoFortress_Meet_FourCarpenter_NumOfCarpenterHelped": 3,
                      "GerudoFortress_Meet_FourCarpenter_NumOfCarpenterHelped_02": 1}
# skip_trials: saved state of Ganon's Castle once the six trials are done. The trial scenes (script Defeat_Ganon,
# InsideGanonCastle_Dungeon_BarrierRemove_*) set the trial's flag, take 1 off the count (default 6) and at 0 set
# IsAllBarrierClear (Logic InsideGanonCastle_Level_Room_01_Prefab_75af deletes the barrier actor while it is true)
# and play Dm_InsideGanonCastle_0090. The last two flags belong to the scenes that show the barriers (Rauru's
# explanation, the tower seen from the first door)
TRIALS = ("Forest", "Water", "Shadow", "Fire", "Light", "Spirit")
TRIAL_FLAGS: dict[str, bool | int] = {
    **{f"InsideGanonCastle_Dungeon_BarrierRemove_{t}": True for t in TRIALS},
    "InsideGanonCastle_Dungeon_Barrier_Count": 0,
    "InsideGanonCastle_IsAllBarrierClear": True,
    "HavePlayedEvent.Dm_InsideGanonCastle_0090": True,
    "InsideGanonCastle_Dungeon_SeeBarrierGuide": True,
    "HavePlayedEvent.GanonCastle_Dungeon_SeeTowerBarrier": True,
}
# the rainbow bridge scene moves the quest to Step02 (go to the castle), the only Step02 of the script: Step04 =
# barriers down, go up the tower (Step03, the six areas to cleanse, is set by the scene that shows the barrier)
TRIAL_QUEST_STEP = {"Defeat_Ganon": {"Step02": "Step04"}}
ADULT_START_ITEMS = ("Weapon_Sword_Master",)
# setting shuffle_master_sword: the sword is a pouch item like any other, only ever placed in a chest
MASTER_SWORD = "Weapon_Sword_Master"
# held up out of a chest, the weapon actor covers Link's face: it has no get-demo offset, unlike the sword items
# (Item_Sword_Kokiri: 0.2 up, Item_Sword_Biggoron: 0.4)
MASTER_SWORD_PARAM = "Component/PouchContentParam/Weapon_Sword_Master.game__component__PouchContentParam.bgyml"
MASTER_SWORD_DEMO_OFFSET = {"X": 0.0, "Y": 0.2, "Z": 0.0}
# it also has no held pose (the blade points at the camera): it takes the Kokiri Sword item's (tilted, tip down to the
# left; same bones). The AI commands of Item_Common only play in the get window, not on the sword Link wields
MASTER_SWORD_ACTOR_PARAM = "Actor/Weapon_Sword_Master.engine__actor__ActorParam.bgyml"
MASTER_SWORD_ANIMATION = "Component/AnimationParam/Weapon_Sword_Master.engine__component__AnimationParam.bgyml"
MASTER_SWORD_ANIMATIONS = [{"ModelProjectName": "Item_Common_Animation"},
                           {"ModelProjectName": "Weapon_Sword_Kokiri_Animation"}]
# start_with_consumables : premier sac plein (10 bâtons, 20 noix). L'ajout à l'inventaire crée l'objet mais
# laisse son stock à 0 (constaté en jeu) : le stock est l'entier PouchData.<objet>.StockNum
START_CONSUMABLES = (("Item_DekuStick", 10), ("Item_DekuNut", 20))
# ... après le petit sac de chaque objet : sans lui le maximum est 0 et le stock reste à 0 (constaté)
START_CONSUMABLE_BAGS = ("Item_StickBag_Small", "Item_NutBag_Small")
MEET_ZELDA_DOOR_STEP = ("Enum", 931730378, "Step01")
# l'Ocarina du Temps n'apparaît dans les douves qu'à l'étape Step04 de la quête : Step06 avec la porte ouverte
# ... et seulement quand Link a les 3 pierres : nouvelle expression booléenne + condition de présence
HAS_ALL_STONES_EXP = "OoTRR_HasAllStones_Exp"
BOOL_EXPS = {HAS_ALL_STONES_EXP: [("Bool", "IsGet.Item_Stone_Forest"), ("Bool", "IsGet.Item_Stone_Fire"), ("AND",),
                                  ("Bool", "IsGet.Item_Stone_Water"), ("AND",)]}
PRELUDE_MEDALLION_EXP = "OoTRR_HasForestMedallion_Exp"
PRELUDE_EXPS = {PRELUDE_MEDALLION_EXP: [("Bool", "IsGet.Item_Medal_Forest")]}
PRELUDE_MODULES = {
    "Market_Adult_Prefab_edc2": {"SageOfForest_IsCompleted_Exp": PRELUDE_MEDALLION_EXP}
}
# Saria in Sacred Forest Meadow: her actor (module _3265) and her song's event area (module _bbc3) are created by
# DoorOfTime_IsAfter_Step01_Exp. With the quest at Step01 from the start (skip_child_zelda), both stayed absent [game,
# 2026-11-28, also with the game's own files: Link standing in the event area, nothing]; the quest is at Step01 in the
# save and in memory, so that expression is false at Step01 (operator 12 is likely "strictly after"). The logic gives
# her song to a child with Zelda's Letter: the modules read this expression instead (same length), letter owned OR the
# game's own condition.
SARIA_MEADOW_EXP = "OoTRR_HasZeldaLetterSaria_Exp"
SARIA_MEADOW_EXPS = {SARIA_MEADOW_EXP: [("Bool", "IsGet.Item_ZeldaLetter"), ("Exp", "DoorOfTime_IsAfter_Step01_Exp"),
                                        ("OR",)]}
SARIA_MEADOW_MODULES = {m: {"DoorOfTime_IsAfter_Step01_Exp": SARIA_MEADOW_EXP}
                        for m in ("SacredForestMeadow_Child_Prefab_3265", "SacredForestMeadow_Child_Prefab_bbc3")}
LIGHT_ARROW_MEDALLIONS_EXP = "OoTRR_HasShadowSpiritMedallions_Exp"
NOCTURNE_MEDALLIONS_EXP = "OoTRR_CanGetNocturne_Exp"
CRATER_SHEIK_EXP = "OoTRR_CanGetFireBolero_Exp"
DARUNIA_JOY_DONE_EXP = "OoTRR_DaruniaJoyDone_Exp"
RUNTIME_EVENT_EXPS = {
    **PRELUDE_EXPS,
    LIGHT_ARROW_MEDALLIONS_EXP: [
        ("Bool", "IsGet.Item_Medal_Shadow"),
        ("Bool", "IsGet.Item_Medal_Spirit"),
        ("AND",),
        ("Bool", "HavePlayedEvent.Dm_TimeTemple_0130"),
        ("NOT",),
        ("AND",),
    ],
    NOCTURNE_MEDALLIONS_EXP: [
        ("Bool", "IsGet.Item_Medal_Forest"),
        ("Bool", "IsGet.Item_Medal_Fire"),
        ("AND",),
        ("Bool", "IsGet.Item_Medal_Water"),
        ("AND",),
        ("Bool", "Sequence_IsChildhood"),
        ("NOT",),
        ("AND",),
        # no HavePlayedEvent.Dm_Kakariko_0040 (the burning village): that scene only plays once the three sage quests
        # are complete (SageOfShadow_BurningEventShouldPlayed: SageOfForest/Fire/Water_IsCompleted_Exp), so medallions
        # found elsewhere never brought Sheik [game, 2026-11-29]. The logic asks for the same medallions.
        ("Bool", "HavePlayedEvent.Dm_MelodyGet_Shadow"),
        ("NOT",),
        ("AND",),
    ],
    CRATER_SHEIK_EXP: [
        ("Bool", "Sequence_IsChildhood"),
        ("NOT",),
        ("Bool", "HavePlayedEvent.Dm_MelodyGet_Fire"),
        ("NOT",),
        ("AND",),
    ],
    DARUNIA_JOY_DONE_EXP: [("Bool", "HavePlayedEvent.Dm_Goron_0030")],
}
LIGHT_ARROW_LOGIC_GRAPH_EDITS = {
    "Market_Adult_Prefab_c668": {
        "node": 2,
        "expected": "HoldChallengeCurrentStepCheckOrder",
        "expected_inputs": {
            "ChallengeName": "Work/Challenge/AllSage.game__challenge__Challenge.gyml",
            "ChallengeStepName": "Step02",
        },
        "template_module": "Market_Adult_Prefab_edc2",
        "template_node": 3,
        "template_node_name": "HoldGameDataGetBoolExpSimple",
        "expression": LIGHT_ARROW_MEDALLIONS_EXP,
        "output": "Bool",
        "consumers": [{"node": 4, "expected": "OperateAND", "input": "BoolMulti",
                       "source_output": 2}],
    }
}
# fast_songs: the Desert Colossus actors that request Requiem's scene (child and adult maps) request the mod's event
# instead (ModBuilder.FAST_REQUIEM)
REQUIEM_REQUESTS = (5908239113959309063, 6553787065434503832)
REQUIEM_FAST_EVENT = "OoTRR_FastRequiem"
KAKARIKO_NOCTURNE_ENTRY = "KakarikoVillage_MelodyGet_Shadow"
# Nocturne of Shadow: the entrances of Kakariko (FieldAndDungeonEntranceEventRequestActor, in Hyrule Field, Death
# Mountain Trail and the Graveyard, child and adult maps) play AddEventName instead of their arrival event while
# AddEventFlag is true: KakarikoVillage_Arrive (the burning village, then a map change whose boot event is Nocturne's
# entry) while SageOfShadow_BurningEventShouldPlayed (adult AND SageOfForest/Fire/Water_IsCompleted_Exp AND NOT
# Dm_Kakariko_0030), i.e. only once the three temples are finished. They now play Nocturne's entry itself while the
# player owns the three medallions (NOCTURNE_MEDALLIONS_EXP): the burning village no longer plays. Tried first [game,
# 2026-11-29]: calling the entry as a sub-flow of the arrival event froze Link (even a bare pouch add), and a copy of
# the game's map change (step 324) inside the arrival stayed reserved, Link frozen without his position.
KAKARIKO_ENTRANCES = (16566774110649795047, 1945315880155119726,  # Hyrule Field adult / child
                      1632227756266432214, 10989174152306720554,  # Death Mountain Trail adult / child
                      14053432579658385329, 1143018541481239924, 10276125012873389869)  # Graveyard
KAKARIKO_NOCTURNE_ARRIVAL = {"AddEventFlag": NOCTURNE_MEDALLIONS_EXP, "AddEventName": KAKARIKO_NOCTURNE_ENTRY}
# Sheik in the crater: the game's own trigger (module DeathMountainCrater_Adult_Prefab_e63c) creates the area
# Area_c294 while Dm_MelodyGet_Fire has not played AND the SageOfFire quest is before EnterTemple; Link walking in
# requests SageOfFire_MelodyGetFire (EventRequestActor_0220) as a standalone event, then the end of the event sets the
# quest to EnterTemple. The step check becomes OoTRR_CanGetFireBolero_Exp (adult, scene not played: the Fire Temple or
# the rolling Goron's quest step no longer matter) and the step set after the scene points to a step that does not
# exist, so the quest stays at StopDaruniaJr (rolling Goron, ROLLING_GORON_*). Calling the scene from the arrival
# flows instead (2026-11-26) froze the game or never played it: the arrival flows already run an event.
CRATER_SHEIK_LOGIC_GRAPH_EDITS = {
    "DeathMountainCrater_Adult_Prefab_e63c": {
        "node": 6,
        "expected": "HoldChallengeCurrentStepCheckOrder",
        "expected_inputs": {
            "ChallengeName": "Work/Challenge/SageOfFire.game__challenge__Challenge.gyml",
            "ChallengeStepName": "EnterTemple",
        },
        "template_module": "Market_Adult_Prefab_edc2",
        "template_node": 3,
        "template_node_name": "HoldGameDataGetBoolExpSimple",
        "expression": CRATER_SHEIK_EXP,
        "output": "Bool",
        "consumers": [{"node": 4, "expected": "OperateAND", "input": "BoolMulti",
                       "source_output": 1}],  # IsBefore
        "string_inputs": [{"node": 5, "expected": "TriggerChallengeSetStep", "input": "StepName",
                           "old": "EnterTemple", "new": "EnterTemp__"}],
    }
}
# Moat ocarina (module HyruleField_Child_Prefab_91f9): created while the DoorOfTime quest equals Step04, set by
# Zelda's escape (DoorOfTime_Escape), which needs Step03 (Goron and Zora quests completed) after Step02 (Zelda's send-off).
# With skip_child_zelda the quest stays at Step01: no ocarina even with the three stones [game, 2026-11-29]. The step
# check becomes "owns the three stones and the Song of Time scene has not played" (fast_songs sets that flag when it
# gives the items; the module deletes the ocarina once taken anyway). Replaces OPEN_DOOR_OCARINA (Step04 -> Step06).
MOAT_OCARINA_EXP = "OoTRR_MoatOcarina_Exp"
MOAT_OCARINA_EXPS = {MOAT_OCARINA_EXP: [("Bool", "IsGet.Item_Stone_Forest"), ("Bool", "IsGet.Item_Stone_Fire"), ("AND",),
                                        ("Bool", "IsGet.Item_Stone_Water"), ("AND",),
                                        ("Bool", "HavePlayedEvent.Dm_MelodyGet_Time"), ("NOT",), ("AND",)]}
MOAT_OCARINA_LOGIC_GRAPH_EDITS = {
    "HyruleField_Child_Prefab_91f9": {
        "node": 0,
        "expected": "HoldChallengeCurrentStepCheckOrder",
        "expected_inputs": {"ChallengeName": "Work/Challenge/DoorOfTime.game__challenge__Challenge.gyml",
                            "ChallengeStepName": "Step04"},
        "template_module": "Market_Adult_Prefab_edc2",
        "template_node": 3,
        "template_node_name": "HoldGameDataGetBoolExpSimple",
        "expression": MOAT_OCARINA_EXP,
        "output": "Bool",
        "consumers": [{"node": 2, "expected": "ActorLogicOcarinaTime", "input": "Logic_Create",
                       "source_output": 2}],  # IsEqual
    }
}
# Gerudo Membership Card: in the game, being a member is the SageOfSpirit quest past Step01 (the card scene
# Dm_Gerudo_0025, after the 4 carpenters, moves it to Step02); the card item itself did nothing, while the logic asks
# for it (reported in game 2026-11-29). The guards' alarm (ActorLogicNpcSecurityGuard.EnableSecurityGuard) is on
# while the quest is at Step01 or before, and their capture scene (SageOfSpirit:GerudoFortress_GotoPrison_Alert,
# events 174 and 230) asks "member?": these read "owns the card" instead (IsGet.Item_Token_Gerudo), so the guards
# let a card holder pass, as do the gate guard (Npc_Gerudo_006: desert gate) and the training ground guard
# (Npc_Gerudo_004), who can only be reached without being caught; HBA's start area too. The carpenter rescue (the
# card's location) keeps reading the quest (CarpenterSet modules, thieves, the card giver), so the check stays
# possible with the card in hand. The gate guard's first talk also moves the quest to Step02 (event 4): with the
# card and no rescue that would skip Step01 (no thieves, no check), so it is skipped (vanilla: already Step02) [files].
GERUDO_CARD_EXP, GERUDO_NO_CARD_EXP = "OoTRR_HasGerudoCard_Exp", "OoTRR_NoGerudoCard_Exp"
GERUDO_CARD_EXPS = {GERUDO_CARD_EXP: [("Bool", "IsGet.Item_Token_Gerudo")],
                    GERUDO_NO_CARD_EXP: [("Bool", "IsGet.Item_Token_Gerudo"), ("NOT",)]}
_SPIRIT_STEP01 = {"ChallengeName": "Work/Challenge/SageOfSpirit.game__challenge__Challenge.gyml",
                  "ChallengeStepName": "Step01"}
_STEP_OUTPUTS = {"IsAfter": 0, "IsBefore": 1, "IsEqual": 2}  # outputs of HoldChallengeCurrentStepCheckOrder


def _gerudo_card_edit(node: int, consumers: list[tuple[int, str, str, str]]) -> dict:
    """The Step01 check at `node` becomes "owns the card" (IsAfter consumers) / "does not" (IsBefore, IsEqual)."""
    after = all(out == "IsAfter" for *_, out in consumers)
    if not after and any(out == "IsAfter" for *_, out in consumers):
        raise ValueError("a Step01 check read both ways")
    return {"node": node, "expected": "HoldChallengeCurrentStepCheckOrder", "expected_inputs": _SPIRIT_STEP01,
            "template_module": "Market_Adult_Prefab_edc2", "template_node": 3,
            "template_node_name": "HoldGameDataGetBoolExpSimple",
            "expression": GERUDO_CARD_EXP if after else GERUDO_NO_CARD_EXP, "output": "Bool",
            "consumers": [{"node": n, "expected": name, "input": plug, "source_output": _STEP_OUTPUTS[out]}
                          for n, name, plug, out in consumers]}


GERUDO_CARD_LOGIC_GRAPH_EDITS = {
    "GerudoFortress_Common_178b": _gerudo_card_edit(1, [(2, "OperateOR", "BoolMulti", "IsAfter")]),
    "GerudoFortress_Common_1d80": _gerudo_card_edit(1, [(2, "OperateOR", "BoolMulti", "IsAfter")]),
    "GerudoFortress_Level_Exterior_01_a401": _gerudo_card_edit(4, [(5, "OperateOR", "BoolMulti", "IsEqual"),
                                                                   (5, "OperateOR", "BoolMulti", "IsBefore")]),
    "GerudoFortress_Level_Room_02_5d06": _gerudo_card_edit(3, [(4, "OperateOR", "BoolMulti", "IsAfter")]),
    "GerudoFortress_Level_Room_05_ee1c": _gerudo_card_edit(2, [(3, "OperateOR", "BoolMulti", "IsAfter")]),
    "GerudoFortress_Level_Room_06_ade9": _gerudo_card_edit(3, [(4, "OperateOR", "BoolMulti", "IsAfter")]),
    "MiniGame_HorsebackArchery_8380": [
        _gerudo_card_edit(1, [(2, "OperateOR", "BoolMulti", "IsEqual"), (2, "OperateOR", "BoolMulti", "IsBefore")]),
        _gerudo_card_edit(4, [(3, "ActorLogicAreaActor", "Logic_Create", "IsAfter")])],
}
# reverse_wasteland trick: coming back from the Haunted Wasteland, Link arrives (GerudoFortress_FromHountedWasteland)
# outside the desert gate, which only opens from the fortress side (Npc_Gerudo_006's talk sets Gerudo_phantomdesert_gate),
# so he was stuck there [files]. A copy of the gate guard stands on his side: it is the same actor type, hence the same
# scripts. Seen without the card she runs the capture scene (GerudoFortress_GotoPrison: the cell with the hookshot,
# otherwise the Gerudo Valley, GerudoFortress_RunFromFortress); with the card, her talk opens the gate. Her links are the
# gate guard's, minus her own patrol anchor (inside the gate) and the "surprise" guard: only the two destination
# anchors (cell and valley return) that the capture scene warps to.
# Quest SageOfSpirit = GameData Enum hash 421043869 (SageOfSpirit_IsAfter_Step01_Exp tests it against Step01). Step01 is
# set by the carpenter boss (Npc_Hylia_012_Adult, event 56) when he stops Link in the valley in front of the fortress; the
# rescue (thieves, cells, the card) needs it. Coming from the wasteland (reverse_wasteland) Link never meets him: he had
# to go back to the valley and return (reported in game 2026-12-20), so the quest always starts at Step01.
SPIRIT_QUEST_STEP = ("Enum", 421043869, "Step01")
# His stop (EventRequestActor GerudoValley_StopInFrontOfGerudoFortress, GerudoValley_Adult_Static) went on playing with the
# quest at Step01 from the start (reported in game 2026-12-20): hidden, like the Kokiri interruptions.
VALLEY_CARPENTER_STOP = 12473022511612516171
GERUDO_GATE_GUARD = 6405189521526170752
GERUDO_GATE_ANCHOR = 3061511385951032466  # her patrol anchor (AnchorAction1), in her logic group
GERUDO_WASTELAND_GUARD = 0x00BAD05B0000001
GERUDO_WASTELAND_ANCHOR = 0x00BAD05B0000002
GERUDO_WASTELAND_GROUP = 0x00BAD05B0000003
GERUDO_WASTELAND_GUARD_AT = [-32.4, 105.0, -101.4]  # next to the arrival point (-31.3, 104.9, -105.1), gate at x = -28.3
GERUDO_WASTELAND_ANCHOR_AT = [-30.7, 104.8, -100.3]  # same offset from her as the original anchor from the original
GERUDO_WASTELAND_GUARD_YAW = 2.85  # towards the arrival point (the first build, yaw 0, faced the wall [game])
# The guard's behaviour (alarm, discovery, patrol) comes from her logic group (GerudoFortress_Common_1d80: her and her
# anchor), not from the actor alone: the first copy, outside any group, stood still and ignored sword hits [game].
GERUDO_WASTELAND_GROUP_LOGIC = "Logic/Module/GerudoFortress_Common/GerudoFortress_Common_1d80.logic.module.ain"
GERUDO_WASTELAND_GUARD_LINKS = (17771348752828806997, 5915960154939125016)  # the shared destination anchors
GERUDO_CAPTURE_FLOW = "SageOfSpirit"
GERUDO_CAPTURE_STRINGS = [(e, "GameDataName", "SageOfSpirit_IsAfter_Step01_Exp", GERUDO_CARD_EXP) for e in (174, 230)]
GERUDO_GATE_STEP = ("Npc_Gerudo_006", "#4")
# Their AI schedules (Component/AIScheduleParam/Npc_Gerudo_*): the guards' "member" mode (friendly, talkable) is a
# ConditionalSchedule entry read while SageOfSpirit_IsAfter_Step01_Exp holds; without it they keep their default
# "watch for intruders" schedule even with the alarm off (seen in game 2026-11-29: the training ground guard, Npc_Gerudo_004,
# could not be talked to). The carpenter boss (Npc_Hylia_012_Adult) keeps the quest (rescue).
# Npc_Gerudo_004 (training ground guard): her entry is IsReverseCondition, i.e. the non-member mode without a
# talk event; with the card she uses her default schedule (talk) or schedule 0 once her own talk moved
# SubEvent_GetIceArrow past Ready (Link paid). Pointing it at an always-false expression made it apply all the time
# [game 2026-11-29: she would not talk]. BoolExp code 12 + 2 is "Enum strictly after" (SageOfSpirit_IsAfter_Step01_Exp
# = past Step01), code 1 + 2 is equality.
GERUDO_CARD_SCHEDULES = {actor: {"SageOfSpirit_IsAfter_Step01_Exp": GERUDO_CARD_EXP} for actor in (
    "Npc_Gerudo_003_Adult", "Npc_Gerudo_004", "Npc_Gerudo_006", "Npc_Gerudo_007", "Npc_Gerudo_009", "Npc_Gerudo_010",
    "Npc_Gerudo_011", "Npc_Gerudo_012", "Npc_Gerudo_013", "Npc_Gerudo_014", "Npc_Gerudo_015", "Npc_Gerudo_016",
    "Npc_Gerudo_017", "Npc_Gerudo_018")}
# Darunia's Joy: Saria's Song in front of Darunia always runs Get_StoneOfFire:Get_StoneOfFire_PlayOcarina (RSDB
# EventSetting Meet_Darunia_PlayOcarina; he hears the ocarina once Dm_Goron_0020 has played). After the dance
# (Dm_Goron_0025), event 16 plays the reward scene Dm_Goron_0030 only while Get_StoneOfFire_IsAfter_SariaMelodyPlay_Exp
# is false; clearing Dodongo's Cavern first moves the quest past that step, so Darunia only talked and the check was
# lost [files]. Event 16 reads "scene already played" instead: same result in the vanilla order (validated in game
# 2026-11-27).
DARUNIA_JOY_FLOW = "Get_StoneOfFire"
DARUNIA_JOY_STRINGS = [(16, "GameDataName", "Get_StoneOfFire_IsAfter_SariaMelodyPlay_Exp", DARUNIA_JOY_DONE_EXP)]
# Beds: LinkSleepInBed only offers "sleep until morning / until night" once child Zelda has been met
# (HavePlayedEvent.HyruleCastle_Goto_HyruleCastle_MeetZelda); before that, SleepBeforeMeetZelda, without a choice
# (reported in game 2026-11-27, Lon Lon Ranch bed) [files]. Tested in EntryPoint0 (Link's bed, event 13) and
# CommonBed (other beds, events 85 and 131). The tests read a flag that is true from the start of every game instead.
BED_FLOW = "LinkSleepInBed"
BED_STRINGS = [(e, "GameDataName", "HavePlayedEvent.HyruleCastle_Goto_HyruleCastle_MeetZelda",
                "UI_IsFinishChallengeMenuOpenEvent") for e in (13, 85, 131)]
# Great Fairies: at the Triforce mark (TriForcePoint, after Zelda's Lullaby), only Din's fountain goes straight to the
# fairy; the five others first test IsGet.Item_DinFire (event 3) and Navi only talks without it. With the reward of
# Din's fountain shuffled, their checks asked for Din's Fire, which the logic does not (reported by players 2026-11-30)
# [files]. The test reads a flag that is true from the start of every game instead.
GREAT_FAIRY_FLOW = "TriForcePoint"
# cheap_great_fairies: the fountains' prices are the Ints GreatFairy_Price1..6 (shown in the messages: Din 25, Power 50,
# Frore 100, Wisdom 200, Nayru 300, Courage 500) and literals in the scripts: the rupee test (EventQueryHasRuppe
# Value) and the payment (the Pay sub-flow's Value) of each fountain. {flow: (test event, payment event, vanilla price)}
CHEAP_FAIRY_PRICE = 25
FAIRY_PRICE_FLAGS = tuple(f"GreatFairy_Price{i}" for i in range(1, 7))
FAIRY_PRICE_EVENTS = {"Dm_FairyFountain_Power": (6, 16, 50), "Dm_FairyFountain_Frore": (9, 13, 100),
                      "Dm_FairyFountain_Wisdom": (9, 14, 200), "Dm_FairyFountain_Nayru": (9, 13, 300),
                      "Dm_FairyFountain_Courage": (9, 13, 500)}
GREAT_FAIRY_STRINGS = [(3, "GameDataName", "IsGet.Item_DinFire", "UI_IsFinishChallengeMenuOpenEvent")]
# Horseback archery: the Gerudo (Minigame_HorsebackArchery:Ready_Npc_Gerudo_008_Talk) only offers the game once
# Get_Epona_IsCompleted_Exp holds (Ingo's race won), events 135 and 142; otherwise "you need a horse" (Talk_72 / 76).
# Epona is owned from the start (EPONA_OWNED_FLAGS) and the logic only asks for Epona's Song as adult, so both tests
# read an expression that is true in every game (reported by players 2026-12-07) [files].
HBA_FLOW = "Minigame_HorsebackArchery"
EPONA_OWNED_EXP = "OoTRR_EponaOwned_Exp"
EPONA_OWNED_EXPS = {EPONA_OWNED_EXP: [("Bool", "UI_IsFinishChallengeMenuOpenEvent")]}  # CHALLENGE_MENU_FLAG
HBA_STRINGS = [(e, "GameDataName", "Get_Epona_IsCompleted_Exp", EPONA_OWNED_EXP) for e in (135, 142)]
# The end of Dm_Goron_0030 (C11, event 164) sets Get_StoneOfFire to DodongoCavernOpne: skipped (to event 47, the
# camera reset after the progress UI) when the quest is already past it, so a late Darunia's Joy cannot rewind it.
DARUNIA_JOY_STEP_GATES = {
    "Dm_Goron_0030": {
        "C11": {"condition": "Get_StoneOfFire_IsAfter_DodongoCavernOpne_Exp", "before": "164", "skip_to": "47"},
    },
}
# A first win of Zora's diving game sets Get_StoneOfWater back to Step05 (event 28 of StoneOfWater_ClearDivingGame).
# Ruto's letter can be shown before the Silver Scale dive with shuffled items, so King Zora came back in front of his
# door (reported 2026-12-17): the step is left alone once he has moved, read as his own AI does. "or": also left alone
# once the quest is completed, which can happen without the letter (Barinade behind another entrance, pre-completed
# Jabu-Jabu). "skip_to" None: the entry ends there.
KING_ZORA_STEP_GATES = {
    "Get_StoneOfWater": {
        "StoneOfWater_ClearDivingGame": {"condition": "Get_StoneOfWater_IsAfter_Step06_Exp",
                                         "or": "Get_StoneOfWater_IsCompleted_Exp", "before": "28", "skip_to": None},
    },
}
# Dungeon entrance shuffle: Barinade can be beaten without Ruto's letter or the fish, which completes the Sapphire
# quest. Its readers follow what Link did instead [files]: King Zora moves once the letter was shown to him
# (KING_ZORA_MOVED_EXP is rewritten, ModBuilder.REPLACED_EXPS), and Jabu-Jabu's fish target stays until he was fed.
KING_ZORA_MOVED_EXP = "Get_StoneOfWater_IsAfter_Step06_Exp"
LETTER_SHOWN_FLAG = "OoTRR.ShowedRutoLetter"  # set by the letter scene (ModBuilder.LETTER_GIVEN)
JABU_FED_EXP = "OoTRR_JabuFed_Exp"
JABU_QUEST_EXPS = {KING_ZORA_MOVED_EXP: [("Bool", LETTER_SHOWN_FLAG)], JABU_FED_EXP: [("Bool", "GaveFishToJabJab")]}
# showing the letter after Barinade must not take the completed quest back to Step07
LETTER_AFTER_JABU_GATE = {"condition": "Get_StoneOfWater_IsCompleted_Exp", "before": "20", "skip_to": None}
JABU_FISH_LOGIC_GRAPH_EDITS = {
    "ZoraFountain_Child_Prefab_41c4": {
        "node": 7,
        "expected": "HoldChallengeCurrentStepCheckOrder",
        "expected_inputs": {
            "ChallengeName": "Work/Challenge/Get_StoneOfWater.game__challenge__Challenge.gyml",
            "ChallengeStepName": "Step08",
        },
        "template_module": "Market_Adult_Prefab_edc2",
        "template_node": 3,
        "template_node_name": "HoldGameDataGetBoolExpSimple",
        "expression": JABU_FED_EXP,
        "output": "Bool",
        "consumers": [{"node": 14, "expected": "ActorLogicAttentionActor", "input": "Logic_Delete",
                       "source_output": 0}],
    }
}
# Adult Mido says nothing (asked for). HaveTalked_..._Event24 is set from the start, so both scripts take their short
# "already met" path, and the talking steps of that path are skipped ("#N": step N of the script) [files]:
MIDO_MET_FLAG = "HaveTalked_Special.SageOfForest_ForestTemple_SageOfForest_StopInFrontOfForestTemple_Event24"
MIDO_QUIET_STEPS = {
    # walking up to him: no talk camera, no conversation, no autosave; he still blocks the way
    "Npc_Kokiri_Mido_Adult": ("#37", "#84", "#85", "#23", "#16"),
    # Saria's Song played to him: straight to the song, without his two conversations
    "SageOfForest": ("#44", "#47"),
}
# skip_cutscenes=safe: temple scenes the game does not let the player skip, replaced like the skippable ones (asked for;
# their lasting state is kept, ModBuilder.TIMELINE_EFFECTS): {parent script: scenes}, and those needing a fade-in. Here
# and not in data/cutscenes.json, which tools.cutscenes regenerates.
TEMPLE_SCENES = {"ForestTemple_OpenDoor_Room01To02": ("Dm_ForestTemple_0010",),  # the Poe Sisters
                 "SageOfForest": ("Dm_LostWood_0015", "Dm_LostWood_0025"),  # Mido after Saria's Song (0021 is skippable)
                 "GimmickFlow_RoyalFamilyTomb": ("Dm_Graveyard_0010",),  # the royal tomb blown open
                 "SageOfFire": ("Dm_FireTemple_0010",),  # Darunia
                 "SageOfWater": ("Dm_WaterTemple_0015",)}  # Ruto
TEMPLE_FADE_IN = ("Dm_FireTemple_0010", "Dm_WaterTemple_0015")
# Setting planted_beans: the 11 soft soils read as planted from the new game. The members of the GameData struct
# IsPlantedMagicBean_SmallFarm (one per soil) point to these unnamed Bools.
PLANTED_BEAN_FLAGS = tuple(f"#{h}" for h in (
    1352759134, 1445964662, 706500814, 1592410278, 659258941, 1628352828,
    4073634450, 1589607563, 3042626269, 2956424759, 3887824687))
OCARINA_OF_TIME_ACTOR = 2802436684568022035  # Obj_Ocarina_Time_A_01, douves (HyruleField_Child_Static)
# La scène de Zelda dans les douves ne se déclenche pas avec la porte ouverte, et un ocarina
# ramassé au sol n'est pas jouable (seuls les « dons » des scènes et des coffres le sont).
# -> l'ocarina des douves est retiré et remplacé par un coffre au bord, près du pont-levis :
# il contient l'Ocarina du Temps et joue à l'ouverture le script des douves (qui donne aussi
# le Chant du Temps). Le coffre est une copie d'un coffre de la même carte.
MOAT_CHEST_SOURCE = 5755485285664292988  # Obj_TBox_A_01_NoBake de HyruleField_Child_Static
MOAT_CHEST = 0x007A7253_0000_0002        # nouvel acteur (hash libre dans la carte)
MOAT_LAND_POS = [-2.5, 150.4, 55.5]      # sol, sortie du pont-levis, à côté du point d'arrivée StartPos_DoorOfTime (-0.08, 150.4, 54.2)
MOAT_CHEST_EVENT = "HyruleField_DoorOfTime_GetOcarinaOfTime"
# The child drawbridge is raised by this flag; actors and their logic module (HyruleField_Child_Prefab_0ce5) stay
# vanilla: deleting them left an invisible wall.
CHILD_BRIDGE_FLAG = "IsHyruleFieldBridgeClose"
# Invisible player wall on the raised bridge (module HyruleField_Child_Prefab_32f7); it blocked the lowered bridge too
# **[game, 2026-11-26, checkwatch]**.
CHILD_BRIDGE_AIR_WALL = 7944026494706613406
CHILD_BRIDGE_FLOW = "DoorOfTime"
CHILD_BRIDGE_CLOSE_EVENT = 30
# skip_cutscenes=safe : scènes de Kaepora Gaebora mises de côté par le tri automatique (elles posent
# des drapeaux) mais sans objet, et la découverte de la forêt à la sortie de la maison (Dm_Kokiri_0045 : caméra, nom du lieu ;
# écartée par le tri car elle replace Link devant sa porte)
EXTRA_SKIPPED = ("Dm_HrlField_0080",
                 "Dm_LakeHrl_0003", "Dm_LakeHrl_0005", "Dm_LakeHrl_0010", "Dm_Kokiri_0045")
# The owl at the field entrance (Goto_HyruleCastle:Goto_HyruleCastle_Kaepora_00) is no longer prevented: it is the only
# thing that starts BGM_HyruleField after the forest exit (scene BGM, step 96), moves Goto_HyruleCastle to Step02 and
# sets HyruleField_ArriveEntrance / UI_IsFinishChallengeMenuOpenEvent. Module HyruleField_Child_Prefab_de5f requests it
# when Link enters the entrance area while Dm_HrlField_0010 is unseen and the quest is at Step01 [files]. Marking
# 0005 / 0010 as seen at the start left the field silent (reported in game 2026-11-27). Its three timelines are replaced
# with their flag instead (timeline_skips), so it runs at once without any cutscene.
# skip_cutscenes=safe: Kaepora's introductions of the zones and the first-arrival pan of Lake Hylia. Played by logic
# modules (area triggers) and, for two of them, by a parent script's transition that lets the timeline fade the screen
# back in. No state of their own (no flag, item or quest action) [files]. Their start entry is replaced with a
# one-frame wait (ModBuilder._stub_scene), their flag is set by the game when the event ends.
ZONE_INTRO_SCENES = ("Dm_HrlField_0030", "Dm_HrlField_0040", "Dm_HrlField_0050", "Dm_GerudoValley_0000",
                     "Dm_ZoraRiver_0000", "Dm_ZoraRiver_0005", "Dm_LakeHrl_0000")
# First-arrival demos of areas and dungeons: the map actor of the way in starts the scene (InitEventName, while its
# HavePlayedEvent flag is false) or a logic module requests it; it opens with the loading fade, shows the camera and
# the place-name card, and Navi's balloon [files]. Their only state is listed in ModBuilder.STUB_EFFECTS.
ARRIVAL_SCENES = ("Goto_FireTemple", "Goto_GerudoTrainingGround", "Goto_IceCave", "Goto_KakarikoWells",
                  "Goto_SacredForest", "Goto_ShadowTemple", "Goto_SpiritTemple", "Goto_WaterTemple", "Goto_ZoraRiver",
                  "Dm_TimeTemple_0000", "Dm_DodongoCave_0000", "Dm_ForestTemple_0000", "Dm_LonLon_0010",
                  "Dm_LakeHrl_0003", "Dm_LakeHrl_0005")
# the parents whose transition to these scenes has FadeInTypeEventEnd 0: replaced like a skippable timeline (flag + fade-in)
ZONE_INTRO_PARENTS = {"Get_StoneOfWater": ["Dm_ZoraRiver_0000"], "Dm_SY_BancChangeArrive": ["Dm_LakeHrl_0000"]}
FIELD_OWL_SCENES = ("Goto_HyruleCastle", ("Dm_HrlField_0000", "Dm_HrlField_0005", "Dm_HrlField_0010"))
# Cycle jour / nuit de la plaine : en quittant la forêt (Goto_HyruleCastle:KokiriForest_ArriveLostWood, étape
# 182), le jeu pose HyruleField_ChangeENV = vrai ; la plaine enfant prend alors la palette
# MainField_Bluesky_First (WorldParam HyruleField_Child, ConditionEnvTimePalette), qui force la lumière du
# soleil (IsForceMainLight, soleil fixe). Seule la scène du hibou à l'entrée de la plaine
# (Goto_HyruleCastle_Kaepora_00, étape 181) le remet à faux. Elle n'est demandée (module
# HyruleField_Child_Prefab_de5f) que si Dm_HrlField_0010 n'est pas vue et la quête Goto_HyruleCastle est à
# Step01 : avec ses scènes marquées vues (EXTRA_SKIPPED) ou Zelda passée (quête Complete), la lumière restait
# figée. L'étape qui pose le drapeau est sautée (la palette « First » n'est qu'un éclairage de première arrivée).
FIELD_FIRST_PALETTE_STEP = ("Goto_HyruleCastle", "#182")
# Hyrule Field music: the same forest exit (KokiriForest_ArriveLostWood) stops the in-game BGM at step 89
# (EventTriggerStopInGameBgm, CommandLife 0); only the owl at the field entrance starts it again
# (Goto_HyruleCastle_Kaepora_00, step 96: EventTriggerSoundStartSceneBgm BGM_HyruleField). Without the owl the field
# stayed silent (reported in game 2026-11-27). The stop is skipped (all settings: the owl stops and restarts the BGM
# itself, step 95).
FIELD_BGM_STOP_STEP = ("Goto_HyruleCastle", "#89")
# The real cause of the silent field (reported again in a multiworld, 2026-12-07: silent at all times, even after
# reloading): BGMGeneralParam_Default.SequenceRangeDisableBgm turns the field BGM off from
# HavePlayedEvent.Dm_Kokiri_0155 (Saria at the bridge) until HavePlayedEvent.Dm_HrlField_0000 (the owl's first
# timeline) [files]. Its other range (Dm_HrlField_0060, Zelda's escape, until HyruleField_DoorOfTime_GetOcarinaOfTime)
# is the vanilla silence before the Ocarina of Time. When the owl is never requested, 0000 is never set and no event
# BGM start can override the range. Set at the start: only Navi balloon conditions and two camera anchors name it, the
# owl is requested on Dm_HrlField_0010 [files].
FIELD_BGM_RANGE_END = "HavePlayedEvent.Dm_HrlField_0000"
# Lake Hylia owl (flight to the field), reported missing in game 2026-11-27. Logic module
# HyruleField_LakeHylia_Child_Prefab_32f1 creates it while (lake visited OR Npc_Kaepora_LakeHrl_Appeared_FromValley OR
# HavePlayedEvent.Dm_HrlField_0050) AND Goto_HyruleCastle_IsCompleted_Exp AND NOT HavePlayedEvent.Dm_TimeTemple_0086
# [files]. The castle quest is only Complete after child Zelda (never with a closed forest + skipped Zelda / open door,
# see MALON_HOME_QUEST), so the quest test is replaced (same length) with an expression that is always true
# (CHALLENGE_MENU_FLAG is set at the start of every game). The actor's own presence is "Dm_TimeTemple_0086 not played"
# (Kaepora at the Temple of Time, SageOfSpirit, skipped by timeline_skips but its flag still set) and is removed; the
# module's own 0086 test is kept (vanilla: the owl leaves after that late scene).
LAKE_OWL = 8515476870752834170
LAKE_OWL_EXP = "OoTRR_LakeHylia_Owl_Present_Exp00"
LAKE_OWL_EXPS = {LAKE_OWL_EXP: [("Bool", "UI_IsFinishChallengeMenuOpenEvent")]}
LAKE_OWL_MODULE = {"HyruleField_LakeHylia_Child_Prefab_32f1": {"Goto_HyruleCastle_IsCompleted_Exp": LAKE_OWL_EXP}}
# Le temps ne s'écoule qu'après l'arrivée à l'entrée de la plaine : 0x345c020 (« heure figée ? », appelé par
# l'avance de l'heure 0x3cdf70) répond « libre » si la quête Meet_DekuTree est à Ready, ou si
# HyruleField_ArriveEntrance est vrai et HrlField_HasEnteredFirstTime_Adult faux ; sinon l'heure ne bouge plus et
# les demandes d'heure (Chant du Soleil) sont effacées sans être appliquées (trace native en jeu, 2026-11-12 :
# 6 h 00 pendant toute la partie, demandes 0 h et 20 h ignorées). HyruleField_ArriveEntrance n'est posé que par la
# scène du hibou (Goto_HyruleCastle_Kaepora_00, étape 132), jamais jouée avec les scènes passées ou Zelda passée.
TIME_FLOW_FLAG = "HyruleField_ArriveEntrance"
# The same check (0x345c020) freezes the clock again while HrlField_HasEnteredFirstTime_Adult is true. Sheik's scene at
# the first awakening as an adult (Dm_TimeTemple_0055, entry Ready, step 183) sets it; the only step that clears it is
# the arrival in the adult field through the Market gate (Dm_SY_BancChangeArrive_HyruleField_02, step 424, used only by
# Market_Adult_Static) [files]. With warp songs or a return to child, Link may never take that gate, and time would
# stay frozen in every area. The step that sets it is skipped (all settings); modbuild also clears the flag at every
# change of age, for the saves where it is already true. No other script, map or logic module reads it.
ADULT_TIME_FREEZE_FLAG = "HrlField_HasEnteredFirstTime_Adult"
ADULT_TIME_FREEZE_STEP = ("Dm_TimeTemple_0055", "#183")
# Night: the same time advance (0x3cdf70) holds the clock at 15:00 (54000 s, 0x3420da0) while the scene of Impa leading
# child Link out of the castle has not been played. That scene is reached from Zelda's courtyard (DoorOfTime, event 1,
# which does not test the flag): never with Zelda skipped or an adult start, so night only came with the Sun's Song.
# Other readers: the owl at Zora's River (also wants Saria's Song scene) and lines of two Market characters.
NIGHT_FLAG = "HavePlayedEvent.Dm_HrlField_0020"
# Onglet des quêtes du menu (tapisserie, ChallengeMenu : pierres et médaillons) : « ??? / Unavailable right now »
# tant que UI_IsFinishChallengeMenuOpenEvent est faux (lu par 0x3385f50 pour l'onglet et l'écran) ; posé lui aussi
# par la scène du hibou (Goto_HyruleCastle_Kaepora_00, étape 70), jamais jouée chez nous (constaté en jeu)
CHALLENGE_MENU_FLAG = "UI_IsFinishChallengeMenuOpenEvent"
# D-pad guide under the hearts (PaGuideCross_00 in PlayerStatus_00): the HUD (0xa77ff0) hides it until action guide 14
# "Navi" has been opened, i.e. Navi's "Talk to Navi" tutorial at the Deku Tree (InsideTheDekuTree_Arrive). Opened
# guides are the Bools of GameData struct 0x57f52eb8 (member = guide name); "Navi" -> entry 2078637232 (name
# unknown). Set from the start so the D-pad shows from the beginning of the seed.
# "a token was already picked up" (not IsGet.Item_Token_Gold: the Bool the actor struct 0x41F3E410 gives
# Item_Token_Gold, no known name) [files, game 2026-12-22]
TOKEN_SEEN_FLAG = "#3645371615"
NAVI_GUIDE_FLAG = "#2078637232"
# La scène de Saria au pont (Dm_Kokiri_0155) n'est plus passée : Saria donne son objet au pont (l'Ocarina
# des fées, ou l'objet de la seed avec shuffle_ocarinas), comme dans le jeu d'origine.
SARIA_GIFT = "LW Gift from Saria"
OCARINA_OF_TIME_LOCATION = "HF Ocarina of Time Item"
SONG_OF_TIME_LOCATION = "Song from Ocarina of Time"  # aussi donné directement aux douves (moat_items)
# each song's scene (Dm_MelodyGet_*): HavePlayedEvent.<scene> once it played (or its fast_songs stand-in ran)
SONG_SCENES = {
    "Item_Melody_ZeldaLullaby": "Dm_MelodyGet_Zelda", "Item_Melody_EponaSong": "Dm_MelodyGet_Epona",
    "Item_Melody_SariaSong": "Dm_MelodyGet_Saria", "Item_Melody_SunSong": "Dm_MelodyGet_Sun_03",
    "Item_Melody_TimeSong": "Dm_MelodyGet_Time", "Item_Melody_StormSong": "Dm_MelodyGet_Storm",
    "Item_Melody_ForestMinuet": "Dm_MelodyGet_Forest", "Item_Melody_FireBolero": "Dm_MelodyGet_Fire",
    "Item_Melody_WaterSerenade": "Dm_MelodyGet_Water", "Item_Melody_SpiritRequiem": "Dm_MelodyGet_Spilit",
    "Item_Melody_ShadowNocturne": "Dm_MelodyGet_Shadow", "Item_Melody_LightPrelude": "Dm_MelodyGet_Shine",
}
# jamais de bombes à ces deux lieux (sans sac, un coffre de bombes donne le sac de bombes, constaté en jeu ;
# le même risque n'a pas pu être écarté pour une scène) ; même règle dans generator.cpp (CanPlace)
# Bombchus too: same bag (RSDB PouchActorInfo Item_Bombchu: SmallBagActor Item_BombBag_Small) [files]
OCARINA_FORBIDDEN_PREFIX = ("Item_BombBundle", "Item_BombchuBundle")
# Adult Link has no map at all (minimap, map menu: "Unavailable right now") until the scene on the way out of the Temple
# of Time has been seen: main 0x582cf0 (is the map shown?) reads HavePlayedEvent.Dm_TimeTemple_0065 when Link is an
# adult. Nothing plays it in most seeds (reported in game 2026-11-24: maps only in child dungeons). The flag only
# gates that scene and the fog outside the temple (Market_Adult_Prefab_50e3).
ADULT_MAP_FLAG = "HavePlayedEvent.Dm_TimeTemple_0065"
# skip_cutscenes=safe: a freed captive Goron of the Fire Temple says one line, then his leaving scene is skipped
# (cutscenes.json event_skips): the actor goes once that line has set his Delete flag. {flag number: map actor}
FIRE_TEMPLE_GORONS = {1: 15078276601645269158, 2: 15811960517408920451, 3: 16308204814314151802,
                      4: 14145775382200751338, 5: 7258907813583462787, 7: 4764260411133247706,
                      8: 6795605425605323186, 9: 18183220964241281790, 10: 53371340867292587}
# A completed Fire Temple deletes the captive Gorons, and each cell chest is only unlocked by its Goron's Delete flag:
# the chest modules also accept the completion (ainb_graph.open_goron_cell), so that a chest is never lost.
# {chest module: (the same Goron's own module, flag number)}
FIRE_TEMPLE_CELL_CHESTS = {
    f"FireTemple_Level_Room_{chest}": (f"FireTemple_Level_Room_{goron}", k) for k, chest, goron in (
        (1, "20_Prefab_7421", "20_Prefab_4850"), (2, "04_Prefab_d826", "04_Prefab_c7fa"),
        (3, "22_Prefab_e0c9", "22_Prefab_f820"), (4, "10_Prefab_b3bc", "10_Prefab_1fcc"),
        (5, "02_Prefab_3004", "02_Prefab_f1d5"), (7, "23_Prefab_efdf", "23_Prefab_612a"),
        (8, "05_Prefab_5b8f", "05_Prefab_812f"), (9, "11_Prefab_c20f", "11_Prefab_6c9c"),
        (10, "17_Prefab_a4ce", "17_Prefab_68e8"))}
# Way back (softlocks): calling Navi (D-pad right) asks "dungeon entrance / starting point / cancel"
# (ModBuilder._write_navi_return). {map: start position at the entrance}, checked in the maps (StartPos actors).
NAVI_MODULE = "AI/_LocalModule_ff99ea2070f1.module.ainb"  # Link's AI, command Summon (call Navi)
DUNGEON_ENTRANCES = {
    "InsideTheDekuTree": "Entrance", "DodongoCavern": "DodongoCavern_MountainTrailSide",
    "InsideJabuJabuBelly": "InsideJabuJabuBelly_FromZoraFountain", "ForestTemple": "ForestTemple",
    "FireTemple": "FireTemple", "WaterTemple": "WaterTemple_FromLakeHylia", "ShadowTemple": "Entrance",
    "SpiritTemple": "SpiritTemple_Entrance", "BottomOfTheWell": "Well_KakarikoSide",
    "IceCavern": "IceCavern_FromZoraFountain", "GerudoTrainingGround": "GerudoTrainingGround_FromGerudoFortress",
    "InsideGanonCastle": "Entrance"}
OUTSIDE_MAPS = {
    "child": ("DeathMountainCrater_Child", "DeathMountainTrail_Child", "DesertColossus_Child", "GerudoValley_Child",
              "GoronCity_Child", "Graveyard_Child", "HountedWasteland_Child", "HyruleCastle", "HyruleField_Child",
              "KakarikoVillage_Child", "KokiriForest_Child", "LostWood_Child", "Market_Child",
              "SacredForestMeadow_Child", "ZoraDomain_Child", "ZoraFountain_Child", "ZoraRiver_Child"),
    "adult": ("DeathMountainCrater_Adult", "DeathMountainTrail_Adult", "DesertColossus_Adult", "GanonCastle",
              "GerudoFortress_Adult", "GerudoValley_Adult", "GoronCity_Adult", "Graveyard_Adult",
              "HountedWasteland_Adult", "HyruleField_Adult", "KakarikoVillage_Adult",
              "KakarikoVillage_Adult_Alternative", "KokiriForest_Adult", "LostWood_Adult", "Market_Adult",
              "SacredForestMeadow_Adult", "ZoraDomain_Adult", "ZoraDomain_Adult_Alternative", "ZoraFountain_Adult",
              "ZoraRiver_Adult")}
RETURN_POINTS = {"child": ("KokiriForest_Child", "ReturnFromDreamWorld"),  # in front of Link's house
                 "adult": ("Market_Adult", "LightPrelude")}  # Temple of Time
# Adult Goron City: the rolling Goron (Goron Tunic) is only created once the scene SageOfFire_CityIn has played
# (GoronCity_Adult_Prefab_118a: SageOfFire_GenerateDaruniaJr; a placement area at some of the entrances), and only
# rolls while the quest SageOfFire is at StopDaruniaJr, which the crater's own steps (MeetSheik, EnterTemple) jump
# over (reported in game, 2026-11-24: nothing until Link comes from the Lost Woods, blocked when coming from the
# crater). The scene's result from the start, and those two steps renamed to steps that do not exist.
# The Fire Temple itself still moves the quest on. Not validated in game.
ROLLING_GORON_FLAGS = {"SageOfFire_GenerateDaruniaJr": True, "HavePlayedEvent.SageOfFire_CityIn": True,
                       "#4004018924": "StopDaruniaJr"}
ROLLING_GORON_MODULES = {"DeathMountainCrater_Adult_Prefab_a0e2": {"MeetSheik": "MeetShe__"}}
# (EnterTemple, module _e63c: CRATER_SHEIK_LOGIC_GRAPH_EDITS)
# Checks whose giver tests "Link has this item" instead of "already given": a saved flag of our own instead, set by
# the giver's script (ModBuilder.GIVEN_FLAGS). Same length as the replaced name in the logic modules.
DAMPE_FLAG = "OoTRR.DampeHookshot"
WINDMILL_FLAG = "OoTRR.Given.Windmill.Storms"
# Great Fairies: every fountain tells "reward already taken" (-> free magic refill) from "Link has the vanilla reward"
# (IsGet.<item>, event 4; Din's: event 21), so owning that item from another check hid this fountain's check, and a
# shuffled reward left the fountain repeatable [files]. The question reads a saved flag of our own instead, set when the
# reward demo (the entry named like the flow) starts. {flow: (flag, entry, {question event: vanilla reward})}
FAIRY_GIVEN = {
    "Dm_FairyFountain_Power": ("OoTRR.Given.Fairy.Power", ("Dm_FairyFountain_Power", None), {4: "Item_FairyBless_MP"}),
    "Dm_FairyFountain_Courage": ("OoTRR.Given.Fairy.Courage", ("Dm_FairyFountain_Courage", None),
                                 {4: "Item_FairyBless_DefenseDouble"}),
    "Dm_FairyFountain_Wisdom": ("OoTRR.Given.Fairy.Wisdom", ("Dm_FairyFountain_Wisdom", None),
                                {4: "Item_FairyBless_MPDouble"}),
    "Dm_FairyFountain_Frore": ("OoTRR.Given.Fairy.Frore", ("Dm_FairyFountain_Frore", None), {4: "Item_FaroreWind"}),
    "Dm_FairyFountain_Nayru": ("OoTRR.Given.Fairy.Nayru", ("Dm_FairyFountain_Nayru", None), {4: "Item_NayruLove"}),
    "Dm_FairyFountain_Din": ("OoTRR.Given.Fairy.Din", ("Dm_FairyFountain_Din", None), {21: "Item_DinFire"}),
}
GIVEN_MODULES = {"UnderTheGrave_Prefab_0a7f": {"IsGet.Item_Hookshot": DAMPE_FLAG},
                 "UnderTheGrave_Prefab_6971": {"IsGet.Item_Hookshot": DAMPE_FLAG}}
# (windmill: only the script of the man; the modules KakarikoVillage_Adult_Common_7d34 / 3a6a read IsGet for playing
# the Song of Storms there, which must stay "Link has the song")
# shuffle_ocarinas : scènes qui donnent les ocarinas (action d'inventaire + affichage nommant l'objet)
OCARINA_EVENTS = {SARIA_GIFT: ("Dm_Kokiri_0155", "Item_Ocarina_Fairy"),
                  OCARINA_OF_TIME_LOCATION: ("Dm_MelodyGet_Time", "Item_Ocarina_Time")}
# lieux dont la première découverte est faite par la scène d'arrivée (RSDB Location,
# IsShowLocationUIFirstTimeInDemo = vrai) ; relevé dans la version 2.0.0
LOCATIONS_SHOWN_IN_DEMO = (
    "BottomOfTheWell", "DeathMountainCrater", "DeathMountainTrail", "DesertColossus", "DodongoCavern",
    "DreamWorld", "FireTemple", "ForestTemple", "GanonCastle", "GerudoFortress", "GerudoTrainingGround",
    "GerudoValley", "GoronCity", "Graveyard", "HyruleCastle", "HyruleField", "IceCavern", "IngoRanch",
    "InsideJabuJabuBelly", "InsideTheDekuTree", "KakarikoVillage", "KokiriForest", "LakeHylia",
    "LonLonRanch", "Market", "SacredForestMeadow", "ShadowTemple", "SpiritTemple", "TimeTemple",
    "WaterTemple", "ZoraDomain", "ZoraFountain", "ZoraRiver",
)
# Locations that show their name (and map) the first time Link enters them: the 33 above plus 3 without the
# demo field. skip_cutscenes=safe marks all of them as visited from the start (IsVisitLocation.<name>), so no
# name card is shown on a first visit, dungeons and temples included.
DEKU_MOUTH_FLAG = "KokiriForest_Meet_DekuTree_OpenDekuTreeMouth"  # read by the tree's AI (OpendMouth_Child)
# Navi's balloons of the Lost Woods (area triggers in the logic modules LostWood_Child_Prefab_b943: scrub stage,
# type248, and LostWood_Adult_Prefab_b5e7: Skull Kid area, type141) play while their HavePlayedNaviBalloonMessage
# flag is false [files]; set from the start with skip_cutscenes=safe so Navi stays quiet there.
LOCATIONS_NEVER_ANNOUNCED = LOCATIONS_SHOWN_IN_DEMO + ("HountedWasteland", "InsideGanonCastle", "LostWood")
# skip_cutscenes=safe : drapeaux « déjà fait » pour des interruptions sans objet
SKIP_FLAGS = (
    # the first Great Fairy ever met, at Din's fountain (DMT), gets an introduction that cannot be skipped
    # (Dm_FairyFountain_Din FirstTime, C01-C03, when this Bool is false); the fairy then appears as at a later visit
    "GreatFairy_MeetFirst",
    # forêt Kokiri déjà découverte : pas de carte « Forêt Kokiri » à la sortie de la maison (sa scène
    # Dm_Kokiri_0045 est passée, le jeu montrerait la carte à la première entrée)
    "IsVisitLocation.KokiriForest",
    # porte de la maison de Link ouverte dès le départ : sinon elle joue Dm_Kokiri_0045 en s'ouvrant
    # (OpenEventName de l'acteur, sans tenir compte du drapeau « déjà vue ») ; la scène pose ce drapeau
    "KokiriForest_LinkHouseDoor_Open",
    # la Kokiri sur le toit de la boutique qui appelle Link au premier passage
    "KokiriForest_Kokiri_011_StopInFrontOfShop_00",
    "HaveTalked_Special.Npc_Kokiri_011_Child_BefoerStopInFrontOfShop_Talk_Event111",
    # la Kokiri de la boutique qui fait essayer le bouclier
    "Npc_Kokiri_010_Child_Teach",
    "HaveTalked_Special.Npc_Kokiri_010_Child_FocusOnAttentionRock_ShieldDeku_Event94",
    # Saria stopping Link outside his house, see SARIA_HOUSE_STOP_SEEN
    "HavePlayedEvent.Dm_Kokiri_0060",
)
# Saria waiting outside Link's house: module KokiriForest_Child_Level_Npc_Kokiri_Saria_Child_a766 requests
# Npc_Kokiri_Saria_Child:KokiriForest_StopInFrontOfLinkHouse (she talks to Link, then scene Dm_Kokiri_0060, then an
# autosave) until Dm_Kokiri_0060 is seen; it sets nothing else. Other readers [files]: Saria's AI schedule (from then on
# her usual places), module KokiriForest_Child_Level_All_02_5b4e (her warp standby), a line of Npc_Kokiri_005_Child.
# Listed as "logic_played" in cutscenes.json, so never marked seen by the automatic sort. Validated in game (2026-11-27).
SARIA_HOUSE_STOP_SEEN = "HavePlayedEvent.Dm_Kokiri_0060"
# Saria in Sacred Forest Meadow inherits the village Saria's NpcSpecialParam (Npc_Kokiri_Saria_Child), whose
# OffScreenWarpList warps her off screen to (-18.86, 110.05, 1.06) while Npc_Kokiri_Saria_Child_WarpStandby is true and
# Npc_Kokiri_Saria_Child_WarpDone is false (the spot of the village Saria holding the ocarina). WarpStandby is set by
# KokiriForest_Child_Level_All_02_5b4e once Dm_Kokiri_0060 is seen and Link leaves the area near his house; the village
# Saria then warps and sets WarpDone. With Goto_HyruleCastle Complete from the start (Zelda skipped / door open + open
# forest) the village Saria is deleted before warping, WarpDone stays false and the meadow Saria warps instead, into the
# maze cliffs (reported save: WarpStandby 1, WarpDone 0). Validated in game 2026-11-28. Her own file now
# skips that parent (same values otherwise), so she never warps; in vanilla WarpDone is always set before she exists.
SARIA_MEADOW_ACTOR = "Npc_Kokiri_Saria_Child_SacredForestMeadow"
SARIA_MEADOW_SPECIAL_PARAM = ("GameParameter/NpcSpecialParam/"
                              "Npc_Kokiri_Saria_Child_SacredForestMeadow.game__npc__NpcSpecialParam.bgyml")
SARIA_MEADOW_NO_WARP = {
    "$parent": "Work/GameParameter/NpcSpecialParam/Npc_Kokiri_WC_Common.game__npc__NpcSpecialParam.gyml",
    # the other fields of Npc_Kokiri_Saria_Child.game__npc__NpcSpecialParam
    "EnableClothParallel": True, "EnableClothParallelEventOnly": True,
    "SongOfTheStormIndoorMsg": {"WaitForRequestShowBalloonTime": 300},
}
# Départ de la forêt sans scènes de Saria (Dm_Kokiri_0045 vue : ses zones de déclenchement sont supprimées par le
# module de Saria, Dm_Kokiri_0050 ne suit plus), comme avec skip_cutscenes=safe
KOKIRI_START_SEEN = {
    "HavePlayedEvent.Dm_Kokiri_0045": True,
    "IsVisitLocation.KokiriForest": True,
    "KokiriForest_LinkHouseDoor_Open": True,
    SARIA_HOUSE_STOP_SEEN: True,  # Saria no longer stops Link outside his house (asked 2026-11-27)
}
# Les demandes d'événement qui font arrêter Link par ces Kokiri sont rendues absentes (condition de
# présence : scène d'introduction pas encore vue, donc toujours faux une fois la partie commencée)
# Talon devant le château (HyruleCastle_Static) : comme Impa, il disparaît une fois Zelda rencontrée
# (DoorOfTime >= Step01), donc avec « Zelda enfant passée » ou la porte ouverte il n'est plus là
TALON_CASTLE = 5439531180495276262
TALON_GONE = {"FlagName": "DoorOfTime_IsAfter_Step01_Exp", "IsCheckLazy": False, "IsNegation": True}
# Zelda skipped / door open with the forest not open: Goto_HyruleCastle cannot be Complete (Mido leaves his post, Saria
# leaves the village: every Kokiri, Mido, Saria and Zelda read Goto_HyruleCastle_IsCompleted_Exp), so it starts at
# Step04, the step after waking Talon (validated in game 2026-11-27). Everything that places Malon and Talon reads
# Goto_HyruleCastle_IsAfter_Step03_02_Exp: courtyard Malon (presence negated), ranch Malon and Talon (presence), Malon's
# AI schedule (singing at the ranch, asleep at night; sitting on her castle chair otherwise), Talon's house door
# (LonLonRanch_Child_NoTerrain_Prefab_3f29 / _72fc), Ingo; the ranch and market dialogues read it too. Only marking the
# actors present (2026-11-26) put Malon at the ranch in her castle pose with Talon's door shut (seen in game 2026-11-27).
# Other Step04 readers [files]: HyruleCastle_Prefab_941f requests the Zelda meeting (EventRequestActor below) while the
# quest IS Step04 (removed with Zelda skipped), the owl module (gone after Step01), the shop Kokiri (already removed),
# Entry_LonLonRanch (Step04 -> IsArrived_LonLonRanch_AfterMalonAppear, set anyway).
MALON_HOME_QUEST = ("Enum", 3683238313, "Step04")
# The Deku Tree's blue warp (Dm_SY_BancChange_EscapeDungeon:Warp_Kokiri, event 21, the file's only step citing
# Goto_HyruleCastle) moves the castle quest to Step01 (IsIgnoreCompletedChallenge: only a Complete quest is left
# alone), which takes a Step04 start back: Malon in the castle courtyard again, absent from the ranch (reported in
# game 2026-11-29, door open, forest closed). The native menu blocks any step going back (hook on 0x2cf54a0); the PC
# mod skips that step when the quest starts at Step04 [files].
MALON_HOME_STEP_BACK = ("Dm_SY_BancChange_EscapeDungeon", "Goto_HyruleCastle")
# The castle quest's own script moves it back too: entering the Market runs Goto_HyruleCastle_EntryMarket (event 22,
# Step02_01; seen in a save 2026-11-29: Step04 start, quest at Step02_01, Malon in the courtyard again), and the
# field owl (event 1, Step02), Goto_HyruleCastle_AfterMalonAppear (event 18, Step03) and Navi's step start (event 38,
# Step03_02) would do the same. With the Step04 start all four are skipped; the forward steps (Complete) stay.
MALON_HOME_STEPS_BACK = ("Goto_HyruleCastle", ("#1", "#18", "#22", "#38"))
CASTLE_MEET_ZELDA_REQUEST = 9854201107877740182  # HyruleCastle_Goto_HyruleCastle_MeetZelda (HyruleCastle_Static)
# Remake reminder: leaving Dodongo's Cavern / Jabu-Jabu runs SubEvent_GetEponaSong:GetEponaSong_StepCheck
# (Dm_SY_BancChange_EscapeDungeon). While this flag is false (Link has not entered the ranch since Malon went home) and
# the Goron Ruby quest is complete, it sets IsMalonAppear_HyruleCastleSecondTime (no Zora's Sapphire yet) or
# IsMalonAppear_Market: a second Malon + Talon pair stands by the wagon in front of the castle (or in the market) until
# Link talks to them or first enters the ranch. Seen in game with the forest closed and the door open (2026-11-27, the
# flag turned true in the save after Dodongo's Cavern). Its only readers are that check, Entry_LonLonRanch and module
# HyruleField_Common_5e73 (which set it) [files]: true from the start = no reminder, Malon and Talon stay at the ranch.
MALON_REMINDER_OFF_FLAG = "IsArrived_LonLonRanch_AfterMalonAppear"
# Epona owned from the start, as if Ingo's race were won (the logic only asks for Epona's Song as adult). Epona's
# Song (Dm_SY_Ocarina_EponaSong:EponaSong) calls the horse with EventCreateAndCallOwnedHorse when
# EventQueryHasOwnedHorse is true (adult, scene where riding is allowed); otherwise it only calls the ranch Epona over
# inside the fence. The race registers her with Animal_Epona_Adult.EventCopyAndRegisterOwnedHorse
# (Get_Epona:Sub_Get_Epona_EscapeRanch_*_Warp), which fills the OwnedHorseList struct (one horse): actor name, name,
# familiarity (Epona's HorseParam: InitFamiliarity 1.0), saddle, mane, body colours and stats; Epona's look and stats
# come from her own actor. The Get_Epona quest itself is left alone: its first steps are child Malon's
# (GuideToLonLonRanch, ReadyForGetEponaSong) [files]. These three members are enough: validated in game (2026-11-28).
EPONA_OWNED_FLAGS = {"OwnedHorseList.ActorName": "Animal_Epona_Adult", "OwnedHorseList.Name": "Epona",
                     "OwnedHorseList.Familiarity": 1.0}
# Air wall around the Hookshot switch of the Water Temple gate (Lake Hylia, HyruleField_Adult_Dynamic): present
# until SageOfWater is after Step03 (Water Serenade), it makes the switch an invalid Hookshot target. The logic only
# asks for the Hookshot, Iron Boots and Zora Tunic, so it is made absent in every seed. It stays in the map with a
# presence that is always false (CHALLENGE_MENU_FLAG is set at the start of every game): deleting it from the map
# left the switch an invalid target even after the Serenade (2026-11-22, Longshot).
LAKE_SWITCH_AIR_WALL = 2935529029587700987
# Air wall (FldObj_AirWall_Hookshot) in front of the vines of the tall tree on the Lake Hylia island, above the Water
# Temple (same map): present until WaterTemple_Room07_00, so the Longshot cannot grab the vines and reach the Gold
# Skulltula (HF GS 2) before that room of the Water Temple. The logic only asks for the Longshot, which can be found
# anywhere: always absent, like LAKE_SWITCH_AIR_WALL.
LAKE_TREE_AIR_WALL = 9829790505452123995
# Air walls across the foot of the entrance of Zora's River (FldObj_AirWall_Player_GenerateNavMesh, one row per age,
# same map cell): they leave only the gap the rocks fill, so a swimmer can be stuck in the water (reported in game).
# Always absent, and their collision, baked in the static compound, is taken away. The logic still asks for
# explosives to pass the rocks as a child.
ZORA_RIVER_AIR_WALLS = {
    "Phive/StaticCompoundBody/ZoraRiver/ZoraRiver_Child_X3_Z4.Nin_Ounce_NVN2.bphsc": (
        8855423962460166888, 4942866467657729468, 2863011381430310501, 1671256346243721333,
        12374977777450469396, 15623121253783701078, 14519305071033520687),
    "Phive/StaticCompoundBody/ZoraRiver/ZoraRiver_Adult_X3_Z4.Nin_Ounce_NVN2.bphsc": (
        7850395794748438732, 7982339630050931435, 13781426553798151043, 4565321854739336115,
        14077907143773739344, 9371429508151251838, 11266001672277786960),
}
# Shadow Temple falling floor on the way to the Hover Boots (Obj_ShadowTemple_FallingFloor_A_01, room 26,
# ShadowTemple_Static): its AI drops it PreFallTime seconds (instance parameter, 1 s) after the player stands on it,
# which cuts the way back without the Hover Boots. With a huge delay it only does its first small drop and stays
# walkable (validated in game, 2026-11-22, Longshot).
SHADOW_FALLING_FLOOR = 1947304115190709465
SHADOW_FALLING_FLOOR_DELAY = 100000.0
# Deku Tree, Slingshot room (room 2): the floor is two actors (Obj_InsideTheDekuTree_FallingFloor_A_01 / _A_02) that
# fall when Link stands on one of them and tell each other to fall; only A_01 has a PreFallTime. Without the Slingshot
# the fallen floor leaves no way out (the ladder is shot down). Their AIs no longer see Link
# (ainb_graph.still_floor, validated in game 2026-11-24, Longshot): {AI file: (selector that waits for Link, its query, "fall" message query, packs)}.
STILL_FLOORS = {
    "AI/Obj_FallFloor_A_01.root.ainb": (2, 33, 14, ["Obj_InsideTheDekuTree_FallingFloor_A_01",
                                                    "Obj_ShadowTemple_FallingFloor_A_01"]),
    "AI/Obj_InsideTheDekuTree_FallingFloor_A_02.root.ainb": (6, 37, 8, ["Obj_InsideTheDekuTree_FallingFloor_A_02"]),
}
KOKIRI_INTERRUPTIONS = (
    15690126774393333419,  # KokiriForest_Kokiri_011_StopInFrontOfShop_00 (toit de la boutique)
    18383848770792576395,  # SubEvent_Kokiri_011_FocusOnNPC
    362318883433329390,    # Npc_Kokiri_010_FocusOnAttentionRock_ShieldDeku (essai du bouclier)
    9786449099218098875,   # FocusOnAttentionRock_ShieldDeku_Short
)
NEVER_AFTER_INTRO = {"FlagName": "HavePlayedEvent.Dm_Kokiri_0030", "IsCheckLazy": False, "IsNegation": True}
# … et « déjà obtenu » pour les consommables ramassés (pas d'animation la première fois)
CONSUMABLES = (
    "Obj_Rupee_Green", "Obj_Rupee_Blue", "Obj_Rupee_Red", "Obj_Rupee_Purple", "Obj_Rupee_Gold",
    "Obj_Heart", "Obj_MagicJar_Small", "Obj_MagicJar_Large", "Obj_DekuSeed",
    "Obj_ArrowBundle_Small", "Obj_ArrowBundle_Medium", "Obj_ArrowBundle_Large",
    "Item_BombBundle_Small", "Item_DekuStickBundle_Small", "Item_BombchuBundle_Small",
    "Item_BombchuBundle_Medium", "Item_BombchuBundle_Large", "TBox_DekuNutBundle", "TBox_DekuSeedBundle",
)

# Pont arc-en-ciel : le module GanonCastle_Level_Field_00_Prefab_14ba déclenche la scène du pont
# (GanonCastle_Adult_Field_Rainbow) selon deux expressions de la quête « Defeat_Ganon ». Elles sont
# remplacées (noms de même longueur) par des expressions qui décrivent la condition choisie.
# La scène se déclenche si « Ready » ET NON « Step01 » (elle fait passer la quête à Step01) et le pont
# existe une fois la scène vue : seule « Ready » est remplacée (remplacer les deux empêchait la scène,
# constaté en jeu avec le menu natif, 2026-11-10).
BRIDGE_EXP = {"Defeat_Ganon_IsAfter_Ready_Exp": "OoTRR_Bridge_Condition_Exp_A00"}
BRIDGE_MODULE = {"GanonCastle_Level_Field_00_Prefab_14ba": dict(BRIDGE_EXP)}

# Anju's cuccos (cucco_count). Module MiniGame_CatchCucco_c69b counts the 7 cuccos inside the pen
# (OperateBoolCount, node 9) and compares 7 with that count (OperateCompareInt, node 17, Int_A): Equal sets
# Npc_Hylia_049_Child_Cucco06_IsInTheCage (= "all in the pen", checked by the script before the reward),
# A_Bigger clears it. The script Minigame_CatchCucco computes the remaining count with the same 7 (event 30:
# HowManyCuccos = 7, then minus InFenceCount; event 17 compares it with 7) [files].
CUCCO_MODULE = "MiniGame_CatchCucco_c69b"
CUCCO_COMPARE_NODE = 17
CUCCO_FLOW = "Minigame_CatchCucco"
CUCCO_FLOW_EVENTS = (30, 17)  # "Value" = 7
CUCCOS_VANILLA = 7
# Big Poes (big_poe_count). The Ghost Shop (Npc_Hylia_048_BottleShop) adds 100 points per Big Poe sold
# (GhostShop_CouponNum); before a sale, the script compares the points with 400: equal -> the sale that reaches
# 500 gives the bottle (event 319, GetInEvent_Poeshop). So the remake's bottle needs 5 Big Poes, not 10 as in
# the original game; 1000 points give a Gold Rupee (compare with 900, left as is). The 7 compares with 400 are
# the sale paths (242, 243, 244) and the texts that depend on it (246, 248, 250, 252) [files].
POE_FLOW = "Npc_Hylia_048_BottleShop"
POE_FLOW_EVENTS = (242, 243, 244, 246, 248, 250, 252)  # "Value" = 400
POE_POINTS = 100
BIG_POES_VANILLA = 5
# Happy Mask Shop quest (complete_mask_quest). GameData Enum without a known name (hash found in
# SubEvent_MaskSalesman_IsCompleted_Exp), values NotReady, Ready, UntilRentMaskOfKeaton, Step01_Hint, Step01,
# Step02, UntilRentMaskOfSkull ... Step08, Complete. The shop (Npc_Hylia_023_Shop_Child, ShopParam GoodsList)
# shows each mask while its BoolExp HappyMaskShop_HasMask_<mask> is true: quest after Step01 (Skull), Step03
# (Spooky), Step05 (Bunny), Step07 (Zora, Goron, Gerudo, Truth), mask not owned and not the one being lent;
# Keaton needs Npc_Hylia_Soldier_003_GateOpen (Kakariko gate) instead. At Complete the shopkeeper's talk goes
# to TalkWithoutMask_Complete (no payment asked) and the buyers' scripts (SubEvent_MaskSalesman: guard, Skull
# Kid, Running Man) only react at their own steps [files].
MASK_QUEST = ("Enum", 3925934864, "Complete")
# Easy fishing (easy_fishing) [files]. The pond's keeper pays his prize from the size of the kept fish: GiveReward
# compares MiniGame_Fishing_KeepFishSize with 40 (event 218) and 50 (213), then with 60 (219, adult only), so a
# child needs 50 cm and an adult 60 cm. At 1 cm any bass pays. The sinking lure and the loach are not changed.
FISHING_FLOW = "MiniGame_Fishing"
FISHING_SIZE_EVENTS = ((218, 40), (213, 50), (219, 60))
FISHING_MIN_SIZE = 1
# The pond's bass (Animal_Fish_Bass, placed only in the pond) reads FishParam.SituationParams, one block per
# situation, named by murmur3: sinking lure, dawn or dusk, default, rain. Every block gets the game's most eager
# interest values (those of the sinking lure), a short fight and long tired phases; the default block also keeps the
# lure in its mouth longer and lets the line forgive mistakes longer. Unit and effect of each value are read from
# its name. Validated in game as child and adult (2026-12-12).
FISHING_FISH_ACTOR = "Animal_Fish_Bass"
FISHING_FISH_PARAM = "Component/FishParam/Animal_Fish_Bass.game__component__FishParam.bgyml"
FISHING_SITUATIONS = {"SinkingLure": 391818, "DawnOrDusk": 829044528, "Default": 1222345317, "Rainy": 2410586543}
FISHING_INTEREST = {"InitInterestLevelSmall": 95.0, "InitInterestLevelBig": 95.0, "InitInterestLevelRandOfs": 4.0,
                    "InterestPointChgSpdSmall": 40.0, "InterestPointChgSpdBig": 30.0, "MouseOpenDist": 1.5}
FISHING_STAMINA = {"FirstStaminaTimeSmall": 60.0, "FirstStaminaTimeBig": 60.0,
                   "FirstOutOfStaminaFrameSmall": 600.0, "FirstOutOfStaminaFrameBig": 600.0,
                   "OutOfStaminaTimeIncrementSmall": 120.0, "OutOfStaminaTimeIncrementBig": 120.0,
                   "OutOfStaminaTimeMax": 600.0, "StaminaTimeMin": 60.0,
                   "StaminaTimeReductionSmall": 120.0, "StaminaTimeReductionBig": 120.0}
FISHING_AFTER_BITE = {"BiteLureFrame": 300.0, "BiteLureFrameBig": 300.0}
FISHING_MISS = {"MissFinishTimeNormal": 600.0, "MissFinishTimeSuccessDirStick": 600.0,
                "MissFinishTimeNegativeDirSitck": 10.0, "MissFinishTimeNotMoving": 10.0,  # "Sitck": the game's
                "MissFinishTimeOnlyMovingReel": 10.0}


def fishing_fish_changes() -> dict[str, Any]:
    """FishParam changes of easy_fishing, merged into the file ("__merge", ModBuilder._write_packs)."""
    situations = {}
    for name, key in FISHING_SITUATIONS.items():
        block = {"ParamInterest": [dict(FISHING_INTEREST)], "ParamBattleStamina": [dict(FISHING_STAMINA)]}
        if name == "Default":
            block["ParamInterestAfterBite"] = [dict(FISHING_AFTER_BITE)]
            block["ParamBattleMissFinishTime"] = [dict(FISHING_MISS)]
        situations[str(key)] = block
    return {"DesiredBattleCountBig": 1, "SituationParams": {"__merge": situations}}


# Fast Bunny Hood (fast_bunny_hood), validated in game (Longshot, 2026-11-14). Link's walk module
# (Player.action.walk.module, shared by Player_Child / Player_Adult / Player_Base) multiplies his forward speed
# while the hood is worn. "Worn" = an unnamed saved PlayerStatus Bool (member key 3947362076, flag hash
# 3262939387: 0 without, 1 with the hood, seen in progress.sav) AND PlayerStatus.EquipHeadArmor ==
# Armor_Child_Mask_Bunny (that String64 keeps the last mask after it is taken off). The Bool has no known name, so
# a new BoolExp names it for the AI query. The hood's own AI only runs for a moment when it is created.
BUNNY_WORN_EXP = "OoTRR_HoodWorn_Exp"
BUNNY_WORN_FLAG = "#3262939387"
BUNNY_HOOD = "Armor_Child_Mask_Bunny"
BUNNY_HEAD_FLAG = "PlayerStatus.EquipHeadArmor"
BUNNY_SPEED = 1.5  # Majora's Mask: the Bunny Hood makes Link about 1.5 times faster
PLAYER_PACKS = ("Player_Child", "Player_Adult", "Player_Base")
# The game never freezes the child (Player_Child's ConditionParam turns IsEnableFrozen off; its six trap chests are all
# in adult places): with ice_traps on, it is turned back on, so that a trap freezes him too (and so do ice attacks).
CHILD_CONDITION_PARAM = "Component/ConditionParam/Player_Child.game__component__ConditionParam.bgyml"
PLAYER_WALK_MODULE = "AI/Player.action.walk.module.ainb"
# Ice Arrows act as Blue Fire (blue_fire_arrows), validated in game (Longshot, 2026-11-15; GAME_KNOWLEDGE, "Ice
# Arrows melt red ice by aiming"). No hit reaches red ice, so two AIs share a saved Int: NormalArrow (no AI in the
# game; its new AI runs while nocked and 2 frames after the shot) adds to it when an Ice Arrow is shot, and red
# ice (7 packs sharing AI/Obj_RedIce_A_01.root.ainb) counts it down and melts while it is > 0 and the camera aims
# at it. King Zora thaws with his ice (Obj_RedIce_A_02; vanilla scene and Zora Tunic).
BLUE_FIRE_TIMER = "OoTRR.IceArrowShot"
# Every placed red ice of the game (Translate in the Banc files, 2026-12-06): each one remembers that it was aimed at
# while the bow was drawn in its own saved Int (OoTRR.IceAim_<pack>_<n>), see ainb_graph.red_ice_melt.
RED_ICE_POINTS = {
    "Obj_RedIce_A_01": [(-6.971, 99.75, 39.194), (-2.047, 99.717, 65.799), (3.38, 113.65, -80.393),
                        (5.247, 99.715, 25.31), (28.835, 107.163, -52.146)],
    "Obj_RedIce_A_02": [(65.175, 117.5, 12.759)],
    "Obj_RedIce_A_04": [(-46.672, 109.094, 24.901), (-5.368, 100.027, -14.198), (24.157, 103.949, -12.687),
                        (61.052, 99.495, -20.935), (78.956, 102.137, -38.571)],
    "Obj_RedIce_A_06": [(27.238, 111.771, -77.788), (79.848, 103.022, -1.719)],
    "Obj_RedIce_A_07": [(24.65, 111.771, -76.208)],
    "Obj_RedIce_A_08": [(27.45, 111.771, -74.731)],
    "Obj_RedIce_A_09": [(-28.185, 103.887, -40.771)],
}
BLUE_FIRE_ARROW = {"actor": "NormalArrow", "base": ("Obj_BrokenIcePillar_A_01", "AI/Obj_BrokenIcePillar_A_01.root.ainb"),
                   "ai": "OoTRR_IceArrow.root", "value": 60, "ice_type": 2}
RED_ICE_PACKS = tuple(f"Obj_RedIce_A_0{i}" for i in (1, 2, 4, 6, 7, 8, 9))
RED_ICE_AI = "AI/Obj_RedIce_A_01.root.ainb"
STONE_FLAGS = [f"IsGet.Item_Stone_{x}" for x in ("Forest", "Fire", "Water")]
MEDAL_FLAGS = [f"IsGet.Item_Medal_{x}" for x in ("Forest", "Fire", "Water", "Spirit", "Shadow", "Light")]
MAX_LIFE = "PlayerStatus.MaxLife"  # en quarts de cœur (12 = 3 cœurs)


def _at_least(flags: list[str], n: int, prefix: str) -> dict[str, list[tuple]]:
    """Expressions « au moins n drapeaux parmi flags » (seuil en sous-expressions nommées).

    E(i, k) = au moins k drapeaux parmi flags[i:] = (flags[i] ET E(i+1, k-1)) OU E(i+1, k)."""
    exps: dict[str, list[tuple]] = {}

    def name(i: int, k: int) -> str:
        return f"{prefix}_{i}_{k}"

    def build(i: int, k: int) -> list[tuple]:
        rest = len(flags) - i
        if k == 1 and rest == 1:
            return [("Bool", flags[i])]
        if k == rest:  # tous les restants
            prog = [("Bool", flags[i])]
            for f in flags[i + 1:]:
                prog += [("Bool", f), ("AND",)]
            return prog
        take = [("Bool", flags[i])] + ([("Exp", name(i + 1, k - 1))] + [("AND",)] if k > 1 else [])
        return take + [("Exp", name(i + 1, k)), ("OR",)]

    for i in range(len(flags) - 1, -1, -1):
        for k in range(1, len(flags) - i + 1):
            exps[name(i, k)] = build(i, k)
    return {name(0, n): exps[name(0, n)], **exps}


# ganon_boss_key: the door of Ganondorf's room reads DungeonInfo.InsideGanonCastle.IsGetBossKey (AI
# BossDoorChainLock.root, QueryDungeonIsGetBossKey). Nodes added to a logic module of the castle's main room set it
# when Link is in that room and the condition's expression is true (ainb_graph.set_flag_in_room). The tower is only
# reached through the main room.
GANON_KEY_DUNGEON = "Ganons Castle"
GANON_KEY_HELPER = "ganon_boss_key_condition"  # helpers.json: the condition in the logic
GANON_KEY_EXP = "OoTRR_GanonBossKey_Exp"
GANON_KEY_MODULE = "InsideGanonCastle_Level_Room_01_Prefab_4ab0"


def still_floors() -> dict[str, list]:
    """STILL_FLOORS as an AINB edit of every mod (JSON lists)."""
    return {file: [list(v) if isinstance(v, list) else v for v in spec] for file, spec in STILL_FLOORS.items()}


def ganon_key_exps(mode: str, count: int) -> dict[str, list[tuple]]:
    """Boolean expressions of the ganon_boss_key condition (GANON_KEY_EXP), at most 26 elements each."""
    if mode not in COUNT_LIMITS:
        return {}
    if count <= 0:
        return {GANON_KEY_EXP: [("Bool", STONE_FLAGS[0]), ("Bool", STONE_FLAGS[0]), ("NOT",), ("OR",)]}
    exps: dict[str, list[tuple]] = {}
    if mode == "hearts":
        # max life in quarters (always whole hearts): one of 4*count .. 80, in expressions of 8 values (2 elements each + the ORs)
        terms = [("IntEq", MAX_LIFE, v) for v in range(4 * count, 81, 4)]
        groups = [terms[i:i + 8] for i in range(0, len(terms), 8)]
        for i, group in enumerate(groups):
            exps[f"OoTRR_GanonKey_Hearts_{i}"] = group[:1] + [x for t in group[1:] for x in (t, ("OR",))]
        names = list(exps)
        exps[GANON_KEY_EXP] = [("Exp", names[0])] + [x for n in names[1:] for x in (("Exp", n), ("OR",))]
        return exps
    flags = {"stones": STONE_FLAGS, "medallions": MEDAL_FLAGS, "dungeons": STONE_FLAGS + MEDAL_FLAGS}[mode]
    exps.update(_at_least(flags, min(count, len(flags)), "OoTRR_GanonKey"))
    return {**exps, GANON_KEY_EXP: [("Exp", next(iter(exps)))]}


def bridge_exps(mode: str, count: int) -> dict[str, list[tuple]]:
    """Expressions booléennes de la condition du pont (les deux noms de BRIDGE_EXP valent la condition)."""
    if mode == "vanilla":
        return {}
    exps: dict[str, list[tuple]] = {}
    if mode == "open" or count <= 0:
        cond = [("Bool", "IsGet.Item_Stone_Forest"), ("Bool", "IsGet.Item_Stone_Forest"), ("NOT",), ("OR",)]
    elif mode == "hearts":
        # au moins count cœurs : MaxLife (quarts) vaut l'une des valeurs de 4*count à 80
        values = list(range(4 * count, 81))
        cond = [("IntEq", MAX_LIFE, values[0])]
        for v in values[1:]:
            cond += [("IntEq", MAX_LIFE, v), ("OR",)]
    else:
        flags = {"stones": STONE_FLAGS, "medallions": MEDAL_FLAGS, "dungeons": STONE_FLAGS + MEDAL_FLAGS}[mode]
        sub = _at_least(flags, min(count, len(flags)), "OoTRR_Bridge")
        exps.update(sub)
        cond = [("Exp", next(iter(sub)))]
    for name in BRIDGE_EXP.values():
        exps[name] = list(cond)
    return exps
# réglage free_time_travel : l'épée de légende renvoie enfant sans attendre le Temple de la Forêt
# (condition remplacée par une expression toujours vraie une fois la porte ouverte, même longueur)
FREE_TIME_TRAVEL = {"Market_Adult_Prefab_89da": {"SageOfForest_IsCompleted_Exp": "DoorOfTime_IsAfter_Ready_Exp"}}
# Peste Mojo vendeuses mélangées : prix unique (les quarts de cœur coûtent 100 dans le jeu, plus que la
# bourse d'enfant) ; le script commun vend l'objet une fois (SimpleShopSub_Scrub_Business_OneTime)
SCRUB_PRICE = 40
GERUDO_CARD_LOCATION = "GF Gerudo Membership Card"  # setting gerudo_card
SCRUB_SECRET_LOCATION = "HF Deku Scrub Heart Piece"  # script à part : vente directe (entrée « Secret »)
# réglage open_forest : PNJ « bloqueurs » retirés de KokiriForest_Child_Static
OPEN_FOREST_REMOVALS = {
    "exit": [6882168009719929077],  # Npc_Kokiri_007_Child, devant la sortie vers le pont
    # Mido devant le chemin de l'Arbre Mojo, et la scène où il parle après la pierre (elle le cherche)
    "deku": [15309024097747311596, 13618365260078545106],
}


class DataError(ValueError):
    """Erreur dans les fichiers de données."""



def shop_count(settings) -> int:
    """Nombre d'articles mélangés par boutique (réglage shuffle_shops : off, 1 à 4)."""
    value = settings.get("shuffle_shops", "off")
    return 0 if value == "off" else int(value)


SHOP_AFFORDABLE = 10
SHOP_MAX_PRICE = 99  # sans bourse dans la logique : jamais plus que la bourse d'enfant


def shop_price(settings, seed: int, location_index: int, vanilla_price: int, setting: str = "shop_prices") -> int:
    """Price of a shuffled shop item or Deku Scrub (same computation as the native module, ShopPrice);
    `setting` is shop_prices or scrub_prices, `location_index` the rank in World.locations (= native kLocations)."""
    mode = settings.get(setting, "vanilla")
    if mode == "affordable":
        return SHOP_AFFORDABLE
    if mode == "random":
        h = (seed * 0x9E3779B97F4A7C15 + (location_index + 1) * 0xBF58476D1CE4E5B9) & 0xFFFFFFFFFFFFFFFF
        h ^= h >> 31
        h = (h * 0x94D049BB133111EB) & 0xFFFFFFFFFFFFFFFF
        h ^= h >> 29
        return (h % 20) * 5
    return min(vanilla_price, SHOP_MAX_PRICE)

@dataclass
class Item:
    """Un objet réel du jeu (nom d'acteur) et la capacité logique qu'il donne."""
    name: str
    logic: str | None
    level: int | None

    @property
    def progression(self) -> bool:
        return self.logic is not None


@dataclass
class Location:
    name: str
    region: str
    kind: str
    rule: Rule
    rule_src: str
    vanilla: str
    dungeon: str | None
    hashes: list[int] = field(default_factory=list)
    shuffle: bool = False
    event: str | None = None  # "keep" | "drop" | None
    dungeon_item: str | None = None  # "map" | "compass" | None
    conditional: bool = False  # coffre A_06 à contenu conditionnel
    trap: bool = False  # vanilla ice trap chest (Obj_TBox_A_04); a plain chest when it gets another item
    trap_ok: bool = False  # may hold an ice trap: a vanilla trap chest or a chest of data/ice_traps.json
    fixed_actor: bool = False  # a minigame's own chest actor: never turned into a conditional chest (can_place)
    pickup: str | None = None  # "freestanding" | "boss": hearts; "item": ground gift; "key": vanilla ground-key check
    actor: str | None = None  # pickup "item" : type de l'acteur posé au sol (ex. Obj_Arrow_Fire)
    no_progression: bool = False  # emplacement incertain : jamais d'objet nécessaire pour finir
    scrub: bool = False  # Peste Mojo vendeuse : hashes = l'acteur Enemy_Scrub_Business (enfant / adulte)
    skulltula: bool = False  # Skulltula d'or : hashes = l'acteur Enemy_Skulltula_Gold, l'objet remplace le jeton
    pot: bool = False  # pot, crate, grass or rock (data/pots.json...): hashes = its actor, the item replaces its drop
    breakable: str = "pot"  # which one: a key of BREAKABLE_SETTINGS
    shop: int = 0  # article de boutique : rang (mélangé si rang <= shuffle_shops), hashes = l'acteur Shop_*
    shop_actor: str | None = None  # article d'origine (Shop_*)
    price: int = 0  # prix d'origine de l'article
    ocarina: bool = False  # ocarina donné par une scène (Saria, douves) : mélangé avec shuffle_ocarinas
    gift: bool = False  # cadeau donné par une scène ou un PNJ (data/gifts.json) : mélangé avec shuffle_gifts
    trade: bool = False  # end of the adult trade sequence (Biggoron): no progression without adult_trade_sequence
    key_dungeon: str | None = None  # dungeon with keys (data/keys.json) the location belongs to, if keys are on
    key_spot: bool = False  # small_keys=own_dungeon: chest of a small key room that may hold a small key
    key_room: int | None = None  # room of the chest in the dungeon map (DefaultDungeonRoomIndex), if known
    grotto_area: str | None = None  # shuffle_grottos: region of the mouth leading to its room (hints)

    @property
    def is_chest(self) -> bool:
        return bool(self.hashes) and not self.pickup and not self.scrub and not self.skulltula and not self.pot and not self.shop


@dataclass
class Event:
    name: str
    region: str
    rule: Rule
    rule_src: str


@dataclass
class Exit:
    source: str
    target: str
    rule: Rule
    rule_src: str


@dataclass
class Region:
    name: str
    dungeon: str | None
    exits: list[Exit] = field(default_factory=list)
    locations: list[Location] = field(default_factory=list)
    events: list[Event] = field(default_factory=list)


def _read_json(path: Path) -> Any:
    try:
        with path.open(encoding="utf-8") as fh:
            return json.load(fh)
    except json.JSONDecodeError as exc:
        raise DataError(f"{path.name} : JSON invalide ligne {exc.lineno} ({exc.msg})") from None


class World:
    """Le graphe du jeu, compilé pour un jeu de réglages donné."""

    ROOT = "Root"
    GOAL_EVENT = "Triforce"

    def __init__(self, settings: dict, data_dir: Path | str = DATA_DIR) -> None:
        self.settings = settings
        data_dir = Path(data_dir)
        # pre-completed dungeons (precompleted_dungeons, resolved by the seed, ootrr/precompleted.py)
        self.precompleted: list[str] = precompleted_mod.chosen(settings)

        self._trap_chests = set(_read_json(data_dir / "ice_traps.json")["chests"])  # Location.trap_ok
        items_raw = _read_json(data_dir / "items.json")
        helpers_raw = _read_json(data_dir / "helpers.json")["helpers"]
        regions_raw: dict[str, dict] = {}
        extra_locations: dict[str, dict] = {}
        paths = sorted((data_dir / "world").glob("*.json"))
        for setting, filename in BREAKABLE_FILES.items():
            if settings.get(setting, "off") not in ("off", False) and (data_dir / filename).exists():
                paths.append(data_dir / filename)  # PC-built mod only: not exported to the native module
        for path in paths:
            content = _read_json(path)
            for name, body in content.get("regions", {}).items():
                if name in regions_raw:
                    raise DataError(f"{path.name} : région « {name} » définie deux fois")
                regions_raw[name] = body
            for name, body in content.get("locations", {}).items():
                if name.startswith("_"):
                    continue  # commentaire
                if name in extra_locations:
                    raise DataError(f"{path.name} : lieu « {name} » défini deux fois")
                extra_locations[name] = body

        # dungeon keys: key_dungeons is empty when both key settings are vanilla. Vanilla keys are not items: each
        # one is an event, collected in its vanilla place (keys_mod.vanilla_events)
        self._all_key_dungeons = keys_mod.load(data_dir)
        self.ganon_key = settings.get("ganon_boss_key", "boss_keys")
        self._vanilla_small = keys_mod.mode(settings, keys_mod.SMALL) == "vanilla"
        self._vanilla_boss_dungeons = {name: kd for name, kd in self._all_key_dungeons.items()
                                       if kd.boss_key and self.boss_mode(kd) == "vanilla"}
        self.key_dungeons: dict[str, keys_mod.KeyDungeon] = (
            keys_mod.load(data_dir) if keys_mod.active(settings) or self.ganon_key not in ("boss_keys", "vanilla")
            else {})
        self.key_rooms: dict[str, int] = keys_mod.load_rooms(data_dir) if self.key_dungeons else {}
        # small keys owned from the start (keys.json start_keys), given whatever the key settings
        self.start_keys: dict[str, int] = keys_mod.start_keys(data_dir)
        # chain-locked doors unlocked from the start (keys.json unlocked_doors), whatever the key settings
        self.door_flags: dict[str, bool] = keys_mod.door_flags(data_dir)
        self._key_region = {r: kd for kd in self.key_dungeons.values() for r in kd.regions}
        self._key_game = {kd.game: kd for kd in self.key_dungeons.values()}
        self._key_events: set[str] = set()  # events added by data/keys.json (no key requirement)
        self._add_key_data(regions_raw, extra_locations)
        if not self.key_dungeons:
            for kd in self._all_key_dungeons.values():
                self._add_events(regions_raw, kd.events)
        if self._vanilla_small:
            self._add_events(regions_raw, keys_mod.vanilla_events(self._all_key_dungeons, (keys_mod.SMALL,)))
        self._add_events(regions_raw, keys_mod.vanilla_events(self._vanilla_boss_dungeons, (keys_mod.BOSS,)))

        # pre-completed dungeons: their boss-clear events hold from the start, in Root, when the world change they
        # stand for is applied (data/precompleted.json "events")
        for dungeon in self.precompleted:
            for ename in precompleted_mod.data()[dungeon].get("events", []):
                for body in regions_raw.values():
                    if ename in body.get("events", {}):
                        body["events"] = {k: v for k, v in body["events"].items() if k != ename}
                regions_raw[self.ROOT] = dict(regions_raw[self.ROOT])
                regions_raw[self.ROOT]["events"] = {**regions_raw[self.ROOT].get("events", {}), ename: "True"}

        self.gift_edits: dict[str, list[tuple[str, int, str, str]]] = {
            name: [tuple(e) for e in edits]
            for name, edits in _read_json(data_dir / "gifts.json")["gifts"].items()}

        # --- capacités logiques et objets réels
        self.logic_items: dict[str, dict] = items_raw["logic"]
        self.items: dict[str, Item] = {}
        for name, body in items_raw["actors"].items():
            logic = body.get("logic")
            if logic is not None and logic not in self.logic_items:
                raise DataError(f"items.json : {name} donne « {logic} », absent de la section logic")
            if logic in ("Heart_Piece", "Heart_Container") and "hearts" not in (settings.get("bridge"), self.ganon_key):
                logic = None  # hearts only count in the logic with a "hearts" condition
            if body.get("trade") and not settings.get("adult_trade_sequence"):
                logic = None  # adult trade sequence items only count with adult_trade_sequence
            self.items[name] = Item(name, logic, body.get("level"))
        for kd in self.key_dungeons.values():  # one key item per dungeon (data/keys.json)
            for kind in (keys_mod.SMALL, keys_mod.BOSS):
                if kind == keys_mod.BOSS and not kd.boss_key:
                    continue
                logic_name = keys_mod.logic_name(kind, kd.name)
                self.logic_items[logic_name] = {}
                self.items[keys_mod.item_name(kind, kd.game)] = Item(keys_mod.item_name(kind, kd.game), logic_name, None)
        self.ground: set[str] = set(items_raw.get("ground", []))
        self.progressive: list[list[str]] = [list(c) for c in items_raw.get("progressive", [])]
        self.progressive_pouch: dict[str, str] = dict(items_raw.get("progressive_pouch", {}))
        self.progressive_kept: list[str] = list(items_raw.get("progressive_kept", []))
        self.progressive_logic: list[str] = list(items_raw.get("progressive_logic", []))
        self.progressive_whole: list[str] = list(items_raw.get("progressive_whole", []))
        self.ground_native: dict[str, str] = dict(items_raw.get("ground_native", {}))
        for name in self.ground | set(self.ground_native):
            if name not in self.items:
                raise DataError(f"items.json : objet au sol inconnu « {name} »")

        # --- événements (déclarés dans les régions)
        event_names = set()
        for rname, body in regions_raw.items():
            for ename in body.get("events", {}):
                if ename in self.logic_items:
                    raise DataError(f"région {rname} : l'événement « {ename} » porte le nom d'un objet")
                event_names.add(ename)
        if self.GOAL_EVENT not in event_names:
            raise DataError(f"aucun événement « {self.GOAL_EVENT} » (condition de victoire)")

        # grotto rooms (data/grottos.json): one region each, behind the mouth in the region the hole is in
        for name, hole in grottos_mod.holes().items():
            inside = grottos_mod.room_region(name)
            regions_raw[inside] = {"exits": {hole["region"]: "True"}}
            body = dict(regions_raw[hole["region"]])
            body["exits"] = {**body.get("exits", {}), inside: hole["open"]}
            regions_raw[hole["region"]] = body

        usable = {n: b["use"] for n, b in self.logic_items.items() if b.get("use")}
        from .starting import add_spawn_exits
        regions_raw = add_spawn_exits(regions_raw)  # Root -> point d'apparition (spawn_point)
        self.compiler = RuleCompiler(self.logic_items, event_names, helpers_raw, settings, usable)
        try:
            self.compiler.compile_all_helpers()
            self.adult_weapon = self.compiler.compile("adult_weapon", "swordless adult")  # see search.State.expand
            self._build_regions(regions_raw, extra_locations)
        except RuleError as exc:
            raise DataError(str(exc)) from None
        self._validate()
        self.entrances: dict[str, str] = {}  # {entrance: dungeon behind it}, see set_entrances
        self._vanilla_exits = {name: list(region.exits) for name, region in self.regions.items()}
        self.bosses: dict[str, str] = {}  # {dungeon: dungeon whose boss is behind its boss door}, see set_bosses
        self.moved_bosses = False  # set by build_patch: this mod moves bosses (shuffle_bosses or --test-boss)
        self._vanilla_bosses: dict = {}  # the locations and events set_bosses moves, as the data wrote them
        self.starting_with: list[str] = self._starting_with()
        self.grottos: dict[str, str] = {}  # {hole whose mouth it is: hole whose room is behind it}, see set_grottos
        self._grotto_mouths: dict[str, tuple[int, Exit]] = {}  # {hole: (place of its mouth's exit, the exit)}
        for name, hole in grottos_mod.holes().items():
            exits = self.regions[hole["region"]].exits
            index = next(i for i, ex in enumerate(exits) if ex.target == grottos_mod.room_region(name))
            self._grotto_mouths[name] = (index, exits[index])
        self._apply_grottos()

    # ------------------------------------------------------------------ grottos (data/grottos.json)
    def set_grottos(self, mapping: dict[str, str] | None) -> None:
        """Puts `mapping` ({mouth: room behind it}, grottos.draw) in the region graph; None or {}: every room behind
        its own mouth."""
        if mapping:
            grottos_mod.check_mapping(mapping)
        self.grottos = dict(mapping or {})
        self._apply_grottos()

    def _apply_grottos(self) -> None:
        for mouth, hole in grottos_mod.holes().items():
            outside, inside = hole["region"], grottos_mod.room_region(self.grottos.get(mouth, mouth))
            index, exit_ = self._grotto_mouths[mouth]
            self.regions[outside].exits[index] = Exit(outside, inside, exit_.rule, exit_.rule_src)
            self.regions[inside].exits[:] = [Exit(inside, outside, self.compiler.compile("True"), "True")]
            for loc in self.regions[inside].locations:
                loc.grotto_area = outside  # hints

    # ------------------------------------------------------------------ boss rooms (data/bosses.json)
    def set_bosses(self, mapping: dict[str, str] | None) -> None:
        """Puts `mapping` ({dungeon: dungeon whose boss is behind its boss door}, bosses.draw) in the region graph;
        None or {}: every boss at home. What a door's dungeon gives (heart, reward, clear event) stays with the
        dungeon, and now asks for the door's original rule and the fight rule of the boss behind it."""
        data = bosses_mod.bosses()
        if not self._vanilla_bosses:
            events = {e.name: e for e in self.events}
            for dungeon, boss in data.items():
                locs = [self.locations[n] for n in boss["locations"]]
                event = events[boss["event"]] if boss.get("event") else None
                room = [self.locations[n] for n in boss.get("room_locations", ()) if n in self.locations]
                self._vanilla_bosses[dungeon] = (
                    [(l, l.region, l.rule, l.rule_src) for l in locs],
                    (event, event.region, event.rule, event.rule_src) if event else None,
                    [(l, l.region, l.rule, l.rule_src) for l in room])

        def place(thing, kind: str, region: str, rule, src: str) -> None:
            getattr(self.regions[thing.region], kind).remove(thing)
            thing.region, thing.rule, thing.rule_src = region, rule, src
            getattr(self.regions[region], kind).append(thing)

        for locs, event, room in self._vanilla_bosses.values():
            for loc, region, rule, src in locs + room:
                place(loc, "locations", region, rule, src)
            if event:
                place(event[0], "events", *event[1:])
        self.bosses = dict(mapping or {})
        if not self.bosses:
            return
        bosses_mod.check_mapping(self.bosses)
        for door, guest in self.bosses.items():
            if door == guest:
                continue
            # the door's dungeon keeps its heart, reward and clear event; the guest only brings its fight
            locs, event, _ = self._vanilla_bosses[door]
            # what lies in the guest's room is reached through this door, before any fight
            _, door_region, door_rule, door_src = locs[0]
            for loc, *_ in self._vanilla_bosses[guest][2]:
                place(loc, "locations", door_region, door_rule, door_src)
            for loc, region, _, door_src in locs:
                src = f"({door_src}) and ({data[guest]['fight']})"
                place(loc, "locations", region, self.compiler.compile(src, f"boss {guest} behind {door}"), src)
            if event:
                ev, region, _, door_src = event
                src = f"({door_src}) and ({data[guest]['fight']})"
                place(ev, "events", region, self.compiler.compile(src, f"boss {guest} behind {door}"), src)

    # ------------------------------------------------------------------ dungeon entrances (data/entrances.json)
    def set_entrances(self, mapping: dict[str, str] | None) -> None:
        """Puts `mapping` ({entrance: dungeon behind it}, entrances.draw) in the region graph; None or {}: the
        original entrances. The fill draws a new one at each attempt (setting shuffle_dungeon_entrances)."""
        for name, exits in self._vanilla_exits.items():
            self.regions[name].exits[:] = exits
        self._apply_grottos()  # the exits above are the data's: put the rooms' swap back
        self.entrances = dict(mapping or {})
        if not self.entrances:
            return
        entrances_mod.check_mapping(self.entrances)
        data = entrances_mod.dungeons()

        def replace(region: str, target: str, new: Exit) -> None:
            found = [i for i, ex in enumerate(self._vanilla_exits[region]) if ex.target == target]
            if len(found) != 1:
                raise DataError(f"entrances.json: expected one exit {region} -> {target}")
            self.regions[region].exits[found[0]] = new

        for entrance, dungeon in self.entrances.items():
            if entrance == dungeon:
                continue
            host, guest = data[entrance], data[dungeon]
            src = entrances_mod.exit_rule(entrance, dungeon)
            replace(host["outside"], host["lobby"],
                    Exit(host["outside"], guest["lobby"], self.compiler.compile(src, f"entrance {entrance}"), src))
            replace(guest["lobby"], guest["outside"],
                    Exit(guest["lobby"], host["outside"], self.compiler.compile("True"), "True"))

    # ------------------------------------------------------------------ dungeon keys (data/keys.json)
    def key_mode(self, kind: str) -> str:
        return keys_mod.mode(self.settings, kind) if self.key_dungeons else "vanilla"

    def boss_mode(self, kd: keys_mod.KeyDungeon) -> str:
        """Mode of a dungeon's boss key: boss_keys, except Ganon's Castle's with its own setting (ganon_boss_key);
        "condition": given by stones, medallions, dungeons or hearts."""
        if kd.name != GANON_KEY_DUNGEON or self.ganon_key == "boss_keys":
            return keys_mod.mode(self.settings, keys_mod.BOSS)
        return "condition" if self.ganon_key in COUNT_LIMITS else self.ganon_key

    def _key_item_mode(self, key: tuple[str, str]) -> str:
        """Mode of a key item (keys_mod.parse_item)."""
        return self.boss_mode(self._key_game[key[1]]) if key[0] == keys_mod.BOSS else self.key_mode(key[0])

    def _boss_terms(self, src) -> str:
        """Boss key terms of a rule: vanilla keys -> their events, removed -> True, Ganon's Castle's with a condition
        -> the condition; shuffled keys stay items."""
        src = keys_mod.vanilla_terms(src, self._vanilla_boss_dungeons, (keys_mod.BOSS,))
        for kd in self._all_key_dungeons.values():
            mode = self.boss_mode(kd)
            if kd.boss_key and mode not in keys_mod.SHUFFLED:
                name = keys_mod.logic_name(keys_mod.BOSS, kd.name)
                src = re.sub(rf"has\(\s*{name}\s*,\s*1\s*\)|(?<!\w){name}(?!\w)",
                             GANON_KEY_HELPER if mode == "condition" else "True", str(src))
        return str(src)

    def _add_key_data(self, regions_raw: dict[str, dict], extra_locations: dict[str, dict]) -> None:
        """Shuffled key chests and, with key_locations=ground, freestanding keys become locations; key-data events
        are added to their regions."""
        for kd in self.key_dungeons.values():
            for chest in kd.small + ([kd.boss_key] if kd.boss_key else []):
                if chest.get("region", kd.region) not in kd.regions:
                    raise DataError(f"keys.json: {kd.name}: key chest region {chest['region']!r} is not one of the "
                                    "dungeon's regions")
            for key in kd.freestanding:
                if key.get("region", kd.region) not in kd.regions:
                    raise DataError(f"keys.json: {kd.name}: ground key region {key['region']!r} is not one of the "
                                    "dungeon's regions")
            self._add_events(regions_raw, kd.events)
            if self.key_mode(keys_mod.SMALL) != "vanilla":
                for i, chest in enumerate(kd.small):
                    extra_locations[kd.small_location(i)] = {
                        "region": chest.get("region", kd.region), "rule": self._key_chest_rule(kd, chest, kd.small_location(i)),
                        "hashes": [chest["hash"]],
                        "vanilla": keys_mod.item_name(keys_mod.SMALL, kd.game), "key_room": chest["room"]}
                if self.keys_on_ground:
                    for i, key in enumerate(kd.freestanding):
                        name = key.get("name") or f"{kd.name} Ground Small Key {i + 1}"
                        extra_locations[name] = {
                            "region": key.get("region", kd.region), "rule": key.get("rule", kd.rule),
                            "hashes": [key["hash"]], "vanilla": keys_mod.item_name(keys_mod.SMALL, kd.game),
                            "pickup": "key", "key_room": key.get("room")}
            if kd.boss_key and self.boss_mode(kd) != "vanilla":
                # the chest's event (Navi's line, ForesetTemple_GetBossKey) belongs to the boss key: "drop"
                extra_locations[kd.boss_location] = {
                    "region": kd.boss_key.get("region", kd.region), "rule": self._key_chest_rule(kd, kd.boss_key, kd.boss_location),
                    "hashes": [kd.boss_key["hash"]],
                    "vanilla": keys_mod.item_name(keys_mod.BOSS, kd.game), "event": "drop",
                    "key_room": kd.boss_key["room"]}

    def _add_events(self, regions_raw: dict[str, dict], added: dict[str, dict[str, str]]) -> None:
        """Events of the key data, added to their regions (no extra key requirement, see _build_regions)."""
        for rname, events in added.items():
            body = dict(regions_raw[rname])
            body["events"] = {**body.get("events", {}), **events}
            regions_raw[rname] = body
            self._key_events |= set(events)

    @staticmethod
    def _key_chest_rule(kd: keys_mod.KeyDungeon, chest: dict, lname: str) -> str:
        """Rule of a key chest: its own "rule" in keys.json, else the dungeon's. Without its key terms it must ask
        nothing more than the dungeon's rule: with small_keys=own_dungeon the key chests are the key spots."""
        rule = str(chest.get("rule", kd.rule))
        if kd.layout:  # the key spots do not depend on the rules there
            return rule
        if not keys_mod.conjuncts(keys_mod.without_key_terms(rule)) <= keys_mod.conjuncts(kd.rule):
            raise DataError(f"{lname} : règle « {rule} » plus exigeante que celle du donjon ({kd.rule}), "
                            "data/keys.json")
        return rule

    def _is_key_spot(self, lname: str, rname: str, lbody: dict, src: str, kd: keys_mod.KeyDungeon) -> bool:
        """small_keys=own_dungeon: may this chest hold one of the dungeon's small keys?

        Prudent rule without the door layout: a key only moves to a chest of the same room as a vanilla key
        chest (the number of keys per room stays the vanilla one, so the doors open in the vanilla order),
        in the key chests' region, whose rule asks nothing more than the key chests' rule. Then every key can
        be collected with that rule, and only the other locations of the dungeon need its keys.

        Dungeon with its layout written (keys.json "layout"): any chest of the dungeon, the logic places the keys."""
        if self.key_mode(keys_mod.SMALL) != "own_dungeon":
            return False
        ground = ("pickup", "skulltula") if self.keys_on_ground else ()
        if not lbody.get("hashes") or lbody.get("kind", "general") != "general" or any(
                lbody.get(f) for f in ("pickup", "scrub", "skulltula", "pot", "shop", "gift", "ocarina") if f not in ground):
            return False
        if kd.layout:
            return rname in kd.regions
        if any(lbody.get(f) for f in ground):
            return False  # without the door layout, key spots are the vanilla key rooms' chests
        if rname != kd.region:
            return False
        room = lbody.get("key_room", self.key_rooms.get(lname))
        if room is None or room not in kd.key_rooms:
            return False
        # a key count in the rule does not matter here: a key spot needs the key chests' rule instead
        src = keys_mod.without_key_terms(src, (keys_mod.SMALL,))
        return src.strip() == "True" or keys_mod.conjuncts(src) <= keys_mod.conjuncts(kd.rule)

    def _key_terms(self, src, where: str = "") -> str:
        """Key terms of a rule (has(Small_Key_<Dungeon>, n), Boss_Key_<Dungeon>): counted on the vanilla key events
        (vanilla keys) or true (removed keys), and a small key count above the keys of the logic asks for all of them
        (the data writes the dungeon's total, ground keys included: those join the pool with shuffled small keys)."""
        if self._vanilla_small:
            src = keys_mod.vanilla_terms(src, self._all_key_dungeons, (keys_mod.SMALL,), where)
        src = self._boss_terms(src)
        if self.key_mode(keys_mod.SMALL) not in keys_mod.SHUFFLED:
            src = keys_mod.without_key_terms(src, (keys_mod.SMALL,))
        if self.key_mode(keys_mod.SMALL) in keys_mod.SHUFFLED:
            for kd in self.key_dungeons.values():
                src = keys_mod.clamp_counts(src, kd.name, self.small_key_count(kd), kd.start_keys)
        for kd in self._precompleted_key_dungeons():  # its shuffled keys are owned from the start (start_flags)
            kinds = [k for k in (keys_mod.SMALL, keys_mod.BOSS) if self._precompleted_keys_given(kd, k)]
            for kind in kinds:
                name = keys_mod.logic_name(kind, kd.name)
                src = re.sub(rf"has\(\s*{name}\s*,\s*\d+\s*\)|(?<!\w){name}(?!\w)", "True", str(src))
        return str(src)

    def _precompleted_key_dungeons(self) -> list[keys_mod.KeyDungeon]:
        return [kd for kd in self.key_dungeons.values() if kd.name in self.precompleted]

    def _precompleted_keys_given(self, kd: keys_mod.KeyDungeon, kind: str) -> bool:
        """A pre-completed dungeon's keys of this kind are given at the start: shuffled keys (they left the pool)."""
        if kd.name not in self.precompleted:
            return False
        if kind == keys_mod.BOSS:
            return bool(kd.boss_key) and self.boss_mode(kd) in keys_mod.SHUFFLED
        return self.key_mode(keys_mod.SMALL) in keys_mod.SHUFFLED

    def _vanilla_boss(self, src, name: str) -> str:
        """With vanilla boss keys, a location or event behind a boss door also asks for its boss key; not the reward
        and the clear events of a pre-completed dungeon, given at the start."""
        for dungeon in self.precompleted:
            body = precompleted_mod.data()[dungeon]
            if name == body["boss"] or name in body.get("events", []):
                return str(src)
        return keys_mod.vanilla_boss_rule(src, name, self._vanilla_boss_dungeons)

    def _key_rule(self, kd: keys_mod.KeyDungeon, key_spot: bool, boss: bool, src: str = "True") -> str:
        """Extra requirement of a location or event of a dungeon with keys (prudent: no door layout).

        Small keys placed by the fill: every location needs all the dungeon's small keys, except the key spots
        of own_dungeon (they need the key chests' rule instead) and the locations whose rule asks for a number of
        keys itself (src: has(Small_Key_<Dungeon>, n)). Boss keys placed by the fill: the locations behind the boss
        door need the boss key (unless src already asks for it). Dungeon with its layout written: its rules say
        how many small keys they need, nothing is added for them."""
        parts = []
        if kd.name in self.precompleted:
            return ""  # its keys are owned from the start (_key_terms)
        small = self.key_mode(keys_mod.SMALL)
        if small in keys_mod.SHUFFLED and not kd.layout:
            if key_spot:
                parts.append(f"({kd.rule})")
            elif not keys_mod.mentions(src, keys_mod.SMALL, kd.name):
                parts.append(f"has({keys_mod.logic_name(keys_mod.SMALL, kd.name)}, {self.small_key_count(kd)})")
        if (boss and kd.boss_key and self.boss_mode(kd) in (*keys_mod.SHUFFLED, "condition")
                and not keys_mod.mentions(src, keys_mod.BOSS, kd.name)):
            parts.append(self._boss_terms(keys_mod.logic_name(keys_mod.BOSS, kd.name)))
        return " and ".join(parts)

    def small_key_count(self, kd: keys_mod.KeyDungeon) -> int:
        """Small keys of the dungeon in the logic: the chests', plus the ground keys when those leave the map
        (shuffled small keys: their keys join the item pool)."""
        return len(kd.small) + (len(kd.freestanding) if self.ground_keys_moved else 0)

    @property
    def ground_keys_moved(self) -> bool:
        """Shuffled small keys (own_dungeon, any_dungeon, random): freestanding keys join the item pool."""
        return self.key_mode(keys_mod.SMALL) in keys_mod.SHUFFLED

    def location_game_dungeon(self, loc: Location) -> str | None:
        """Game dungeon (DungeonInfo / Banc name) of a location, for the keys given by its chest."""
        if loc.key_dungeon:
            return self.key_dungeons[loc.key_dungeon].game
        return GAME_DUNGEONS.get(loc.dungeon) if loc.dungeon else None

    @property
    def keys_on_ground(self) -> bool:
        """key_locations = ground: ground items (Heart Containers, Pieces of Heart, Gold Skulltula drops) may hold
        a small key of their own dungeon."""
        return self.settings.get("key_locations", "chests") == "ground"

    def ground_key(self, item: str, loc: Location) -> bool:
        """Is this a small key lying on the ground in its own dungeon? The game adds a ground key (the item
        Item_Dungeon_SmallKey picked up) to the dungeon of the current map, so only there [game, 2026-11-22]. With
        own_dungeon the location must also be one of the dungeon's key spots."""
        key = keys_mod.parse_item(item)
        if key is None or key[0] != keys_mod.SMALL or not self.keys_on_ground:
            return False
        if not (loc.pickup or loc.skulltula) or loc.kind != "general":
            return False
        if self.location_game_dungeon(loc) != key[1]:
            return False
        return loc.key_spot or self.key_mode(keys_mod.SMALL) != "own_dungeon"

    def _can_hold_key(self, item: str, loc: Location) -> bool | None:
        """Placement rule of a key item (None: not a key). Keys only go to chests (the PC-built mod gives a key
        of another dungeon through the chest's event, so not to a chest whose event is kept)."""
        key = keys_mod.parse_item(item)
        if key is None:
            return None
        kind, game = key
        if self.ground_key(item, loc):
            return True  # a small key lying in its own dungeon (key_locations = ground)
        if not loc.is_chest or loc.kind != "general" or loc.gift or loc.ocarina:
            return False
        kd = self._key_game[game]
        mode = self._key_item_mode(key)
        if mode == "own_dungeon":
            if loc.key_dungeon != kd.name or (kind == keys_mod.SMALL and not loc.key_spot):
                return False
        elif mode == "any_dungeon" and loc.dungeon is None and loc.key_dungeon is None:
            return False
        if self.location_game_dungeon(loc) != game and loc.event == "keep":
            return False
        return True

    # ------------------------------------------------------------------
    def _add_location(self, lname: str, rname: str, lbody: dict | str) -> None:
        if lname in self.locations:
            raise DataError(f"lieu « {lname} » défini deux fois")
        if isinstance(lbody, str):
            lbody = {"rule": lbody}
        if rname not in self.regions:
            raise DataError(f"lieu {lname} : région inconnue « {rname} »")
        kind = lbody.get("kind", "general")
        if kind not in LOCATION_KINDS:
            raise DataError(f"lieu {lname} : type inconnu « {kind} »")
        hashes = [int(h) for h in lbody.get("hashes", [])]
        event = lbody.get("event")
        if event not in (None, "keep", "drop"):
            raise DataError(f"lieu {lname} : event doit valoir keep ou drop")
        src = lbody.get("rule", "True")
        if lname in self._start_location_names():
            # objet donné dès la nouvelle partie : le lieu est atteint d'office
            rname, src = self.ROOT, "True"
        region = self.regions[rname]
        written = str(src)  # the data's rule: does it give its own key count? (_key_terms may turn it into True)
        src = self._key_terms(self._vanilla_boss(src, lname), lname)
        kd = self._key_region.get(rname)
        key_spot = bool(kd) and self._is_key_spot(lname, rname, lbody, str(src), kd)
        if key_spot and not kd.layout:  # the key chests' rule replaces the key count (see _key_rule)
            src = keys_mod.without_key_terms(src, (keys_mod.SMALL,))
        if kd:
            extra = self._key_rule(kd, key_spot, boss=lname in kd.boss, src=written)
            if extra:
                src = f"({src}) and {extra}"
        loc = Location(
            name=lname,
            region=rname,
            kind=kind,
            rule=self.compiler.compile(src, f"lieu {lname}"),
            rule_src=str(src),
            vanilla=lbody.get("vanilla"),
            dungeon=region.dungeon,
            hashes=hashes,
            shuffle=bool(lbody.get("shuffle", bool(hashes))),
            event=event,
            dungeon_item=lbody.get("dungeon_item"),
            conditional=bool(lbody.get("conditional", False)), trap=bool(lbody.get("trap", False)),
            fixed_actor=bool(lbody.get("fixed_actor", False)),
            pickup=lbody.get("pickup"),
            actor=lbody.get("actor"),
            no_progression=bool(lbody.get("no_progression", False)),
            scrub=bool(lbody.get("scrub", False)),
            skulltula=bool(lbody.get("skulltula", False)),
            pot=bool(lbody.get("pot", False)),
            breakable=str(lbody.get("breakable", "pot")),
            shop=int(lbody.get("shop", 0)),
            shop_actor=lbody.get("shop_actor"),
            price=int(lbody.get("price", 0)),
            ocarina=bool(lbody.get("ocarina", False)),
            gift=bool(lbody.get("gift", False)),
            trade=bool(lbody.get("trade", False)),
            key_dungeon=kd.name if kd else None,
            key_spot=key_spot,
            key_room=lbody.get("key_room", self.key_rooms.get(lname)),
        )
        if loc.trade and not self.settings.get("adult_trade_sequence"):
            loc.no_progression = True  # the trade sequence is out of the logic: never an item needed to finish
        if loc.dungeon_item and self.settings.get("maps_compasses", "vanilla") == "vanilla":
            loc.shuffle = False
        if loc.pickup == "key":
            loc.shuffle = self.key_mode(keys_mod.SMALL) in keys_mod.SHUFFLED
        elif loc.pickup:
            mode = self.settings.get("shuffle_hearts", "none")
            loc.shuffle = mode == "all" or (mode == "freestanding" and loc.pickup == "freestanding")
            if loc.pickup == "item":  # objet unique posé au sol (Flèche de feu) : comme les cadeaux
                loc.shuffle = bool(self.settings.get("shuffle_gifts"))
        if loc.scrub:
            loc.shuffle = bool(self.settings.get("shuffle_scrubs"))
        if loc.skulltula:
            mode = self.settings.get("shuffle_skulltulas", "off")
            loc.shuffle = mode == "all" or mode == ("overworld" if loc.dungeon is None else "dungeons")
        if loc.pot:
            mode = self.settings.get(BREAKABLE_SETTINGS[loc.breakable], "off")
            loc.shuffle = mode is True or mode == "all" or mode == ("overworld" if loc.dungeon is None else "dungeons")
        if loc.shop:
            loc.shuffle = loc.shop <= shop_count(self.settings)
        if loc.ocarina:
            loc.shuffle = bool(self.settings.get("shuffle_ocarinas"))
        if loc.kind == "song":
            loc.shuffle = self.settings.get("shuffle_songs", "vanilla") == "random"
        if loc.gift:
            loc.shuffle = bool(self.settings.get("shuffle_gifts"))
        if lname == GERUDO_CARD_LOCATION and self.settings.get("gerudo_card", "random") == "vanilla":
            loc.shuffle = False  # the Gerudo gives the card itself (fixed location, vanilla script)
        if lbody.get("token_reward"):
            top = self.settings.get("skulltula_max_reward", "50")
            if lbody["token_reward"] > (0 if top == "none" else int(top)):
                loc.shuffle = False  # above the highest shuffled House of Skulltula reward: vanilla
        if lbody.get("setting") and not self.settings.get(lbody["setting"]):
            loc.shuffle = False  # a check of its own setting (PC-built mod only): off = vanilla (fixed, script untouched)
        region.locations.append(loc)
        self.locations[lname] = loc

    def _build_regions(self, regions_raw: dict[str, dict], extra_locations: dict[str, dict]) -> None:
        self.regions: dict[str, Region] = {}
        self.locations: dict[str, Location] = {}
        self.events: list[Event] = []
        c = self.compiler

        for rname, body in regions_raw.items():
            region = Region(rname, body.get("dungeon"))
            for target, src in body.get("exits", {}).items():
                src = self._key_terms(src)
                region.exits.append(Exit(rname, target, c.compile(src, f"sortie {rname} -> {target}"), str(src)))
            for ename, src in body.get("events", {}).items():
                if ename.endswith("_Bean_Planted") and self.settings.get("planted_beans"):
                    src = "True"  # the soil is planted from the new game, no bean to buy
                written = str(src)  # its own key count, before _key_terms may turn it into True
                src = self._key_terms(self._vanilla_boss(src, ename))
                kd = self._key_region.get(rname)
                if kd and ename not in self._key_events:
                    extra = self._key_rule(kd, False, boss=ename in kd.boss_events, src=written)
                    if extra:
                        src = f"({src}) and {extra}"
                ev = Event(ename, rname, c.compile(src, f"événement {ename}"), str(src))
                region.events.append(ev)
                self.events.append(ev)
            self.regions[rname] = region
        for rname, body in regions_raw.items():
            for lname, lbody in body.get("locations", {}).items():
                self._add_location(lname, rname, lbody)
        for lname, lbody in extra_locations.items():
            self._add_location(lname, lbody.get("region", ""), lbody)
        # items that are the vanilla content of several locations (Pieces of Heart, seeds, Gold tokens…): never
        # sold by a shuffled Deku Scrub, so the 5 scrubs always sell 5 different items (the PC-built mod
        # recognises a sale by its item name in the shared scrub script). Same rule in the native generator.
        for loc in self.locations.values():
            loc.trap_ok = loc.trap or loc.name in self._trap_chests
        counts = Counter(loc.vanilla for loc in self.locations.values())
        self.repeated_items = {name for name, n in counts.items() if n > 1}

    def _validate(self) -> None:
        if self.ROOT not in self.regions:
            raise DataError(f"région de départ « {self.ROOT} » absente")
        for region in self.regions.values():
            for ex in region.exits:
                if ex.target not in self.regions:
                    raise DataError(f"sortie {region.name} -> {ex.target} : région cible inconnue")
        seen_hashes: dict[int, str] = {}
        for loc in self.locations.values():
            if loc.vanilla is None:
                raise DataError(f"lieu {loc.name} : objet vanilla manquant")
            if loc.vanilla not in self.items:
                raise DataError(f"lieu {loc.name} : objet inconnu « {loc.vanilla} » (absent de items.json)")
            if loc.shuffle and not loc.hashes and not loc.ocarina and loc.kind != "song" and not loc.gift:
                raise DataError(f"lieu {loc.name} : seuls les coffres (avec hashes) peuvent être mélangés")
            for h in loc.hashes:
                if h in seen_hashes:
                    raise DataError(f"hash {h} utilisé par {seen_hashes[h]} et {loc.name}")
                seen_hashes[h] = loc.name
            if loc.pickup:
                if loc.pickup not in ("freestanding", "boss", "item", "key"):
                    raise DataError(f"lieu {loc.name} : pickup invalide")
                if loc.pickup == "key":
                    key = keys_mod.parse_item(loc.vanilla)
                    if not loc.hashes or not key or key[0] != keys_mod.SMALL or loc.key_dungeon is None:
                        raise DataError(f"lieu {loc.name} : une clé au sol doit avoir un hash et être une petite clé")
                    if self._key_game[key[1]].name != loc.key_dungeon:
                        raise DataError(f"lieu {loc.name} : la clé vanilla doit appartenir à son donjon")
                elif loc.pickup == "item":
                    if not loc.actor or not loc.hashes:
                        raise DataError(f"lieu {loc.name} : un objet au sol doit avoir un hash et son acteur (actor)")
                elif loc.vanilla not in self.ground_native or not loc.hashes:
                    raise DataError(f"lieu {loc.name} : un cœur au sol doit avoir un hash et un objet d'origine au sol")
            if loc.gift and loc.name not in self.gift_edits:
                raise DataError(f"lieu {loc.name} : cadeau absent de gifts.json")
            if loc.dungeon_item:
                if loc.dungeon_item not in ("map", "compass"):
                    raise DataError(f"lieu {loc.name} : dungeon_item doit valoir map ou compass")
                if loc.dungeon not in GAME_DUNGEONS:
                    raise DataError(f"lieu {loc.name} : carte/boussole hors d'un donjon connu")

    # ------------------------------------------------------------------
    def shuffled_locations(self) -> list[Location]:
        return [l for l in self.locations.values() if l.shuffle]

    def fixed_locations(self) -> list[Location]:
        return [l for l in self.locations.values() if not l.shuffle]

    def pool(self) -> list[tuple[str, str | None]]:
        """Objets à répartir dans les coffres mélangés : (objet, donjon imposé ou None).

        Cartes et boussoles : « shuffle » = dans un coffre de leur propre donjon
        (le jeu les attribue au donjon où le coffre est ouvert) ; « removed » et
        « start_with » = remplacées par un rubis vert."""
        mode = self.settings.get("maps_compasses", "vanilla")
        out: list[tuple[str, str | None]] = []
        done = {GAME_DUNGEONS[d] for d in self.precompleted}  # pre-completed dungeons: no key, map or compass
        for loc in self.shuffled_locations():
            key = keys_mod.parse_item(loc.vanilla)
            if loc.dungeon in self.precompleted and (loc.dungeon_item or (key and key[1] in done)):
                out.append((JUNK_REPLACEMENT, None))
            elif loc.dungeon_item and mode == "shuffle":
                out.append((loc.vanilla, loc.dungeon))
            elif (loc.dungeon_item or loc.vanilla == MAGIC_JAR
                  or (key and self._key_item_mode(key) in ("removed", "condition"))):
                out.append((JUNK_REPLACEMENT, None))  # removed keys: the counters start full (start_flags)
            elif loc.vanilla == ICE_TRAP and self.settings.get("ice_traps") == "off":
                out.append((ICE_TRAP_OFF, None))
            else:
                out.append((loc.vanilla, None))
        if self.ground_keys_moved and not self.keys_on_ground:
            # With chests-only placement, ground key actors leave the map and replace rupees in the pool.
            extra = [keys_mod.item_name(keys_mod.SMALL, kd.game)
                     for kd in self.key_dungeons.values() for _ in kd.freestanding if kd.game not in done]
            for i, (item, dungeon) in enumerate(out):
                if not extra:
                    break
                if dungeon is None and item.startswith("TBox_Rupee_"):
                    out[i] = (extra.pop(0), None)
            if extra:
                raise DataError("not enough rupees in the pool for the ground small keys")
        if self.master_sword_shuffled():  # takes the place of a rupee
            i = next((i for i, (item, dungeon) in enumerate(out)
                      if dungeon is None and item.startswith("TBox_Rupee_")), None)
            if i is None:
                raise DataError("no rupee in the pool to make room for the Master Sword")
            out[i] = (MASTER_SWORD, None)
        level = ICE_TRAP_LEVELS.get(self.settings.get("ice_traps"))
        if level:
            traps = sum(item == ICE_TRAP for item, _ in out)
            rupees = [i for i, (item, dungeon) in enumerate(out) if dungeon is None and item in ICE_TRAP_EXTRA]
            most = min(sum(l.trap_ok for l in self.shuffled_locations()), traps + len(rupees))
            for i in rupees[:max(0, round(most * level) - traps)]:
                out[i] = (ICE_TRAP, None)
        return out

    def start_flags(self) -> dict[str, bool]:
        """Drapeaux de sauvegarde à activer dès la nouvelle partie."""
        flags: dict[str, bool] = {}
        # cycle jour / nuit : voir TIME_FLOW_FLAG (toujours, quels que soient les réglages)
        flags[TIME_FLOW_FLAG] = True
        # Hyrule Field music: see FIELD_BGM_RANGE_END (always, whatever the settings)
        flags[FIELD_BGM_RANGE_END] = True
        flags[NIGHT_FLAG] = True
        # Gold Skulltula tokens count as already obtained once: no item-get stop (ModBuilder._write_silent_token)
        flags[TOKEN_SEEN_FLAG] = True
        flags[ADULT_MAP_FLAG] = True
        flags[CHILD_BRIDGE_FLAG] = False
        # adult Goron City: the rolling Goron is there whatever the entrance, see ROLLING_GORON_FLAGS
        flags.update(ROLLING_GORON_FLAGS)
        # onglet des quêtes du menu (tapisserie : pierres, médaillons) : voir CHALLENGE_MENU_FLAG
        flags[CHALLENGE_MENU_FLAG] = True
        # Malon and Talon stay at the ranch after a stone: see MALON_REMINDER_OFF_FLAG
        flags[MALON_REMINDER_OFF_FLAG] = True
        # Epona rideable as soon as the adult has Epona's Song: see EPONA_OWNED_FLAGS
        flags.update(EPONA_OWNED_FLAGS)
        # D-pad guide shown from the start: see NAVI_GUIDE_FLAG
        flags[NAVI_GUIDE_FLAG] = True
        # adult Mido listens to Saria's Song without being talked to first: his interest in the ocarina is excluded
        # until this flag is set (Npc_Kokiri_Mido_Adult_OcarinaReactionStop_BoolExp = NOT flag), which a Lost Woods
        # logic module does once he stands at his post [files; to validate in game]
        flags["Npc_Kokiri_Mido_Adult_OcarinaReactionStop"] = True
        flags[MIDO_MET_FLAG] = True  # MIDO_QUIET_STEPS
        if self.settings.get("planted_beans"):
            flags.update(dict.fromkeys(PLANTED_BEAN_FLAGS, True))
        if self.settings.get("cheap_great_fairies"):  # the price shown in the fountains' messages
            flags.update({name: CHEAP_FAIRY_PRICE for name in FAIRY_PRICE_FLAGS})
        if self.settings.get("maps_compasses") == "start_with":
            for loc in self.locations.values():
                if loc.dungeon_item:
                    field_name = "IsGetMap" if loc.dungeon_item == "map" else "IsGetCompass"
                    flags[f"DungeonInfo.{GAME_DUNGEONS[loc.dungeon]}.{field_name}"] = True
        # small keys owned from the start (keys.json start_keys, e.g. the Fire Temple key whose chest holds an item)
        for game, n in self.start_keys.items():
            flags[keys_mod.COUNTER[keys_mod.SMALL].format(game=game)] = n
        # doors unlocked from the start: the door's saved "unlocked" Bool (e.g. the Fire Temple hammer door)
        flags.update(self.door_flags)
        # removed keys: each dungeon's counter starts with all its small keys (chests, ground, start), boss keys owned
        for kd in self.key_dungeons.values():
            if self.key_mode(keys_mod.SMALL) == "removed":
                flags[keys_mod.COUNTER[keys_mod.SMALL].format(game=kd.game)] = (len(kd.small) + len(kd.freestanding)
                                                                                 + kd.start_keys)
            if kd.boss_key and self.boss_mode(kd) == "removed":
                flags[keys_mod.COUNTER[keys_mod.BOSS].format(game=kd.game)] = True
        # pre-completed dungeons: their shuffled keys left the pool and are owned instead, as removed keys
        for kd in self._precompleted_key_dungeons():
            if self._precompleted_keys_given(kd, keys_mod.SMALL):
                flags[keys_mod.COUNTER[keys_mod.SMALL].format(game=kd.game)] = (len(kd.small) + len(kd.freestanding)
                                                                                 + kd.start_keys)
            if self._precompleted_keys_given(kd, keys_mod.BOSS):
                flags[keys_mod.COUNTER[keys_mod.BOSS].format(game=kd.game)] = True
        # forêt ouverte : ces drapeaux font apparaître les murs invisibles devant les passages
        forest = self.settings.get("open_forest", "closed")
        if forest in ("closed_deku", "open"):
            flags["KokiriForest_Npc_Kokiri_007_Child_Blocker_00"] = False
        if forest == "open":
            flags["KokiriForest_Npc_Kokiri_Mido_Child_Blocker"] = False
        if self.skip_rauru():
            for name in SKIP_RAURU_FLAGS:
                flags[name] = True
        if self.settings.get("skip_child_zelda") or self.settings.get("open_door_of_time"):
            # Zelda already met: castle quest done (time flows), Door of Time at Step01
            # Goto_HyruleCastle = Complete makes Mido leave his post (seen in game, 2026-11-26): only with the forest open;
            # otherwise Step04, Malon and Talon back at the ranch (MALON_HOME_QUEST)
            if self.settings.get("open_forest") == "open":
                flags[f"#{MEET_ZELDA_QUEST[1]}"] = MEET_ZELDA_QUEST[2]
            else:
                flags[f"#{MALON_HOME_QUEST[1]}"] = MALON_HOME_QUEST[2]
                # without "quest complete", Saria stays in the village and her start scene would play again
                flags.update(KOKIRI_START_SEEN)
            flags[KAKARIKO_GATE_FLAG] = True
            if not self.settings.get("open_door_of_time"):
                flags[f"#{MEET_ZELDA_DOOR_STEP[1]}"] = MEET_ZELDA_DOOR_STEP[2]
        if self.settings.get("start_with_consumables"):
            for name, count in START_CONSUMABLES:
                flags[f"PouchData.{name}.StockNum"] = count
        if self.settings.get("complete_mask_quest"):
            flags[f"#{MASK_QUEST[1]}"] = MASK_QUEST[2]
        if self.settings.get("gerudo_fortress") == "fast":
            flags.update(CARPENTER_COUNTERS)
        flags[f"#{SPIRIT_QUEST_STEP[1]}"] = SPIRIT_QUEST_STEP[2]  # see SPIRIT_QUEST_STEP
        if self.settings.get("skip_trials"):
            flags.update(TRIAL_FLAGS)
        if self.settings.get("starting_age") == "adult":
            # comme Market_Child_Field_ChildToAdult (l'âge suit ce drapeau et la carte d'arrivée)
            flags[ADULT_FLAG] = False
            # the sword the intro adds to the pouch (ADULT_START_ITEMS) is not equipped by the add
            if not self.master_sword_shuffled():  # otherwise a swordless adult start
                flags["PlayerStatus.EquipWeapon"] = ADULT_START_ITEMS[0]
        if self.settings.get("open_door_of_time"):
            # posés par le jeu quand la porte s'ouvre (événement DoorOfTime_OpenDoor)
            flags["Market_Child_TimeTempleDoor_Opened"] = True
            flags["HavePlayedEvent.Dm_TimeTemple_0010"] = True
            # la porte s'ouvre selon l'étape de la quête « DoorOfTime » (module Market_Common_f252)
            flags[f"#{DOOR_OF_TIME_STEP[1]}"] = DOOR_OF_TIME_STEP[2]
        if self.settings.get("skip_cutscenes") == "safe":
            path = DATA_DIR / "cutscenes.json"
            if not path.exists():
                raise DataError("data/cutscenes.json absent : lance python -m ootrr.tools.cutscenes --romfs ...")
            for name in SKIP_FLAGS + tuple(f"IsGet.{item}" for item in CONSUMABLES):
                flags[name] = True
            for name in list(_read_json(path)["skippable"]) + list(EXTRA_SKIPPED):
                flags[f"HavePlayedEvent.{name}"] = True
            # Navi stops Link at the Lost Woods entrance (NaviStop_01..03, Dm_SY_BancChangeArrive): the talk is
            # skipped once this HaveTalked flag is set; the quest step after it still runs [files]
            flags["HaveTalked_Special.Dm_SY_BancChangeArrive_Get_StoneOfFire_ArriveFromKokiri_Event312"] = True
            from .mw_navi import NUMBERS as OWN_BALLOONS  # the mod's own balloons (gifts, pickups, multiworld) stay free
            for n in _read_json(DATA_DIR / "navi_balloons.json")["types"]:  # Navi's area balloons stay quiet
                if n in OWN_BALLOONS:
                    continue
                flags[f"HavePlayedNaviBalloonMessage.type{n:03d}"] = True
            flags["HavePlayedEvent.Dm_Kokiri_0070"] = True  # fog over the tree's face until then (map presence only)
            flags["HavePlayedEvent.Dm_Kokiri_0075"] = True
            flags[DEKU_MOUTH_FLAG] = True  # the Great Deku Tree's mouth is open from the start (no meeting scene)
            for name in LOCATIONS_NEVER_ANNOUNCED:  # no place-name card on the first visit
                flags[f"IsVisitLocation.{name}"] = True
        for dungeon in self.precompleted:  # its boss-clear world changes (data/precompleted.json)
            flags.update(precompleted_mod.data()[dungeon].get("flags", {}))
        return flags

    def removed_actors(self) -> list[int]:
        """Acteurs retirés des cartes (hash), ex. les Kokiri qui bloquent la forêt."""
        mode = self.settings.get("open_forest", "closed")
        out: list[int] = []
        if mode in ("closed_deku", "open"):
            out += OPEN_FOREST_REMOVALS["exit"]
        if mode == "open":
            out += OPEN_FOREST_REMOVALS["deku"]
        if self.ground_keys_moved and not self.keys_on_ground:
            out += [k["hash"] for kd in self.key_dungeons.values() for k in kd.freestanding]
        if self.precompleted:
            out += [h for d in self.precompleted for h in precompleted_mod.data()[d].get("removed", []) if h not in out]
        return out

    def precompleted_locations(self) -> list[Location]:
        """Every location inside a pre-completed dungeon (shuffled or not): junk, left out of the "all locations"
        check (its keys left the pool)."""
        return [l for l in self.locations.values() if l.dungeon and l.dungeon in self.precompleted]

    def skip_rauru(self) -> bool:
        return self.settings.get("skip_cutscenes") == "safe" or self.settings.get("shuffle_rewards") != "vanilla"

    def _start_location_names(self) -> tuple[str, ...]:
        names: tuple[str, ...] = ()
        if self.settings.get("open_door_of_time"):
            names = OPEN_DOOR_START
        elif self.settings.get("skip_child_zelda"):
            names = SKIP_CHILD_ZELDA
        if self.skip_rauru():
            names += (LINKS_POCKET,)
        names += tuple(precompleted_mod.data()[d]["boss"] for d in getattr(self, "precompleted", ()))
        return names

    def start_location_names(self) -> tuple[str, ...]:
        return self._start_location_names()

    def reward_locations(self) -> list[Location]:
        return [l for l in self.locations.values() if l.kind == "reward"]

    def song_locations(self) -> list[Location]:
        return [l for l in self.locations.values() if l.kind == "song"]

    def song_gives(self, placements: dict[str, str]) -> dict[str, str]:
        """{chant d'origine: objet donné à sa place} pour les dons de Dm_SY_Ocarina (un don par chant,
        choisi selon la mélodie de la scène) ; vide si les chants sont à leur place."""
        return {l.vanilla: placements.get(l.name, l.vanilla) for l in self.song_locations()
                if placements.get(l.name, l.vanilla) != l.vanilla}

    def fast_songs(self, placements: dict[str, str]) -> dict[str, str]:
        """fast_songs: {vanilla song: item placed at its location} for every song location (the builder gives it
        directly in place of the song scene, ModBuilder.FAST_SONGS); empty when the setting is off."""
        if not self.settings.get("fast_songs"):
            return {}
        return {l.vanilla: placements.get(l.name, l.vanilla) for l in self.song_locations()}

    def reward_event_changes(self, placements: dict[str, str]) -> dict[str, dict[str, str]]:
        """{scène: {récompense d'origine: nouvelle récompense}} pour les boss dont la récompense change."""
        out: dict[str, dict[str, str]] = {}
        for name, flows in REWARD_EVENTS.items():
            loc = self.locations[name]
            if placements[name] != loc.vanilla:
                for flow in flows:
                    out.setdefault(flow, {})[loc.vanilla] = placements[name]
        return out

    def trial_event_changes(self) -> dict[str, dict[str, str]]:
        """skip_trials: {script: {quest step: step with the trials done}}."""
        return {f: dict(m) for f, m in TRIAL_QUEST_STEP.items()} if self.settings.get("skip_trials") else {}

    def ocarina_event_changes(self, placements: dict[str, str]) -> dict[str, dict[str, str]]:
        """shuffle_ocarinas (mod sans menu) : {scène: {ocarina d'origine: objet placé}} pour Saria et les
        douves (action d'inventaire, affichage de l'objet obtenu)."""
        out: dict[str, dict[str, str]] = {}
        for name, (flow, vanilla) in OCARINA_EVENTS.items():
            item = placements.get(name, vanilla)
            if self.locations[name].shuffle and item != vanilla:
                out.setdefault(flow, {})[vanilla] = item
        return out

    def gift_event_changes(self, placements: dict[str, str]) -> dict[str, list[tuple[int, str, str, str]]]:
        """shuffle_gifts (mod sans menu) : {scène: [(événement, paramètre, texte d'origine, objet placé)]}.
        Avec le menu natif, ootrr.native_logic.gift_tokens donne le jeton du lieu à la place de l'objet."""
        out: dict[str, list[tuple[int, str, str, str]]] = {}
        for name, edits in self.gift_edits.items():
            if not self.locations[name].shuffle:
                continue
            item = placements.get(name)
            for flow, event, param, old in edits:
                if item and item != old:
                    out.setdefault(flow, []).append((event, param, old, item))
        return out

    def moat_items(self, placements: dict[str, str]) -> tuple[str, ...]:
        """Objets donnés directement aux douves (porte ouverte) : l'objet du lieu de l'Ocarina du Temps
        et le Chant du Temps."""
        return (placements.get(OCARINA_OF_TIME_LOCATION, "Item_Ocarina_Time"),
                placements.get(SONG_OF_TIME_LOCATION, "Item_Melody_TimeSong"))

    def logic_patches(self) -> dict[str, dict[str, str]]:
        """Chaînes à remplacer dans les modules de logique (Logic/<module>.logic.module.ainb)."""
        out: dict[str, dict[str, str]] = {}
        out.update(PRELUDE_MODULES)
        out.update(SARIA_MEADOW_MODULES)
        if self.settings.get("free_time_travel"):
            out.update(FREE_TIME_TRAVEL)
        if self.settings.get("bridge", "vanilla") != "vanilla":
            out.update(BRIDGE_MODULE)
        out.update(ROLLING_GORON_MODULES)
        out.update(LAKE_OWL_MODULE)
        return out

    def logic_graph_edits(self) -> dict[str, dict]:
        """Runtime AI-module gates that cannot be represented by same-length string replacements."""
        return {**LIGHT_ARROW_LOGIC_GRAPH_EDITS, **CRATER_SHEIK_LOGIC_GRAPH_EDITS, **MOAT_OCARINA_LOGIC_GRAPH_EDITS,
                **GERUDO_CARD_LOGIC_GRAPH_EDITS,
                **(JABU_FISH_LOGIC_GRAPH_EDITS if self._jabu_fish_stays() else {})}

    def schedule_flags(self) -> dict[str, dict[str, str]]:
        """NPC AI schedule conditions to change: {actor: {old ConditionFlag: new}} (ModBuilder._write_schedule_flags)."""
        return {actor: dict(changes) for actor, changes in GERUDO_CARD_SCHEDULES.items()}

    def event_entry_gates(self) -> dict[str, dict[str, dict[str, str]]]:
        """Conditions inserted in scripts: call an existing entry ("entry") or jump to an event ("skip_to") when true."""
        gates = {flow: {entry: dict(gate) for entry, gate in entries.items()}
                 for flow, entries in {**DARUNIA_JOY_STEP_GATES, **KING_ZORA_STEP_GATES}.items()}
        if self._jabu_quest_split():
            gates["Get_StoneOfWater"]["StoneOfWater_ShowLetter"] = dict(LETTER_AFTER_JABU_GATE)
        return gates

    def event_strings(self) -> dict[str, list[tuple[int, str, str, str]]]:
        """Text parameters of precise script events: {flow: [(event, parameter, vanilla text, new text)]}."""
        out = {DARUNIA_JOY_FLOW: list(DARUNIA_JOY_STRINGS), BED_FLOW: list(BED_STRINGS),
               GERUDO_CAPTURE_FLOW: list(GERUDO_CAPTURE_STRINGS), GREAT_FAIRY_FLOW: list(GREAT_FAIRY_STRINGS),
               HBA_FLOW: list(HBA_STRINGS)}
        for dungeon in self.precompleted:  # quest steps kept at their boss-clear value (data/precompleted.json)
            for flow, edits in precompleted_mod.data()[dungeon].get("event_strings", {}).items():
                out.setdefault(flow, []).extend(tuple(e) for e in edits)
        return out

    def logic_ints(self) -> dict[str, list[tuple[int, str, int, int]]]:
        """Integer inputs to change in logic modules: {module: [(node, input, vanilla value, new value)]}."""
        n = self.settings.get("cucco_count", CUCCOS_VANILLA)
        if n == CUCCOS_VANILLA:
            return {}
        return {CUCCO_MODULE: [(CUCCO_COMPARE_NODE, "Int_A", CUCCOS_VANILLA, n)]}

    def event_ints(self) -> dict[str, list[tuple[int, str, int, int]]]:
        """Integer parameters to change in scripts: {flow: [(event, parameter, vanilla value, new value)]}."""
        out: dict[str, list[tuple[int, str, int, int]]] = {}
        n = self.settings.get("cucco_count", CUCCOS_VANILLA)
        if n != CUCCOS_VANILLA:
            out[CUCCO_FLOW] = [(e, "Value", CUCCOS_VANILLA, n) for e in CUCCO_FLOW_EVENTS]
        n = self.settings.get("big_poe_count", BIG_POES_VANILLA)
        if n != BIG_POES_VANILLA:
            # points before the sale that completes the count
            old, new = (BIG_POES_VANILLA - 1) * POE_POINTS, (n - 1) * POE_POINTS
            out[POE_FLOW] = [(e, "Value", old, new) for e in POE_FLOW_EVENTS]
        if self.settings.get("easy_fishing"):
            out[FISHING_FLOW] = [(e, "Value", size, FISHING_MIN_SIZE) for e, size in FISHING_SIZE_EVENTS]
        if self.settings.get("cheap_great_fairies"):
            for flow, (test, pay, price) in FAIRY_PRICE_EVENTS.items():
                out[flow] = [(test, "Value", price, CHEAP_FAIRY_PRICE), (pay, "Value", -price, -CHEAP_FAIRY_PRICE)]
        return out

    def event_bools(self) -> dict[str, list[tuple[int, str, bool, bool]]]:
        """Boolean parameters to change in scripts: {flow: [(event, parameter, vanilla value, new value)]}."""
        return {CHILD_BRIDGE_FLOW: [(CHILD_BRIDGE_CLOSE_EVENT, "Value", True, False)]}

    def bool_exps(self) -> dict[str, list[tuple]]:
        """Expressions booléennes ajoutées aux données de sauvegarde (non sauvegardées)."""
        out = {**RUNTIME_EVENT_EXPS, **LAKE_OWL_EXPS, **SARIA_MEADOW_EXPS, **MOAT_OCARINA_EXPS, **GERUDO_CARD_EXPS, **EPONA_OWNED_EXPS, **(BOOL_EXPS if self.settings.get("open_door_of_time") else {})}
        out.update(bridge_exps(self.settings.get("bridge", "vanilla"), self.settings.get("bridge_count", 0)))
        out.update(ganon_key_exps(self.ganon_key, self.settings.get("ganon_boss_key_count", 0)))
        if self.settings.get("fast_bunny_hood"):
            out[BUNNY_WORN_EXP] = [("Bool", BUNNY_WORN_FLAG)]
        if self._jabu_quest_split():
            out.update(JABU_QUEST_EXPS)
        elif self._jabu_fish_stays():
            out[JABU_FED_EXP] = JABU_QUEST_EXPS[JABU_FED_EXP]
        return out

    def _jabu_fish_stays(self) -> bool:
        """Jabu-Jabu takes the fish until he was fed, whatever the Sapphire quest's step. Also with moved bosses:
        his arena is entered from another dungeon, and walking on inside him moves the quest past the fish's step."""
        return self._jabu_quest_split() or (self.moved_bosses and "Jabu Jabus Belly" not in self.precompleted)

    def _jabu_quest_split(self) -> bool:
        return bool(self.settings.get("shuffle_dungeon_entrances")) and "Jabu Jabus Belly" not in self.precompleted

    def navi_return(self) -> dict[str, Any]:
        points = {age: list(p) for age, p in RETURN_POINTS.items()}
        from .starting import spawn
        sp = spawn(self.settings)
        if sp:
            points[sp["age"]] = [sp["banc"], sp["pos"]]
        return {"actors": list(PLAYER_PACKS), "file": NAVI_MODULE, "points": points,
                "dungeons": dict(DUNGEON_ENTRANCES), "outside": {a: list(m) for a, m in OUTSIDE_MAPS.items()}}

    def ainb_edits(self) -> dict[str, dict]:
        """Nodes added to AI modules of actor packs or to logic modules (ModBuilder._write_ainb_edits)."""
        out: dict[str, dict] = {"still_floors": still_floors(), "navi_return": self.navi_return()}
        out["goron_cells"] = {module: {"source": source, "flag": f"Npc_Goron_{k:03}_Delete"}
                              for module, (source, k) in FIRE_TEMPLE_CELL_CHESTS.items()}
        if self.settings.get("fast_bunny_hood"):
            out["fast_walk"] = {"actors": list(PLAYER_PACKS), "file": PLAYER_WALK_MODULE, "bool_exp": BUNNY_WORN_EXP,
                                "head_flag": BUNNY_HEAD_FLAG, "head_actor": BUNNY_HOOD, "factor": BUNNY_SPEED}
        if self.settings.get("blue_fire_arrows"):
            out["blue_fire_arrows"] = {"timer": BLUE_FIRE_TIMER, "arrow": dict(BLUE_FIRE_ARROW),
                                       "red_ice": list(RED_ICE_PACKS), "file": RED_ICE_AI,
                                       "points": {a: list(v) for a, v in RED_ICE_POINTS.items()},
                                       "slots": {a: [f"OoTRR.IceAim_{a[-2:]}_{j}" for j in range(len(v))]
                                                 for a, v in RED_ICE_POINTS.items()}}
            if os.environ.get("OOTRR_ICE_DEBUG"):   # temporary diagnosis counters
                out["blue_fire_arrows"]["debug"] = {k: f"OoTRR.IceDbg_{k}" for k in ("nocked", "fired", "aim", "melt", "active", "near", "cone", "ray")}
        if self.ganon_key in COUNT_LIMITS:
            game = self._all_key_dungeons[GANON_KEY_DUNGEON].game
            out["ganon_boss_key"] = {"module": GANON_KEY_MODULE, "bool_exp": GANON_KEY_EXP,
                                     "flag": keys_mod.COUNTER[keys_mod.BOSS].format(game=game)}
        return out

    def actor_changes(self) -> dict[int, dict]:
        """Modifications d'acteurs liées aux réglages (hors contenu des coffres)."""
        out: dict[int, dict] = {}
        out[TALON_CASTLE] = {"Presence": dict(TALON_GONE)}
        if (self.settings.get("skip_child_zelda") or self.settings.get("open_door_of_time")) \
                and self.settings.get("open_forest") != "open":
            # the castle quest starts at Step04 (MALON_HOME_QUEST): no Zelda meeting in the courtyard
            out[CASTLE_MEET_ZELDA_REQUEST] = {"Presence": {"FlagName": CHALLENGE_MENU_FLAG, "IsCheckLazy": False,
                                                           "IsNegation": True}}
        for wall in (LAKE_SWITCH_AIR_WALL, LAKE_TREE_AIR_WALL,
                     *(h for walls in ZORA_RIVER_AIR_WALLS.values() for h in walls)):
            out[wall] = {"Presence": {"FlagName": CHALLENGE_MENU_FLAG, "IsCheckLazy": False, "IsNegation": True}}
        out[CHILD_BRIDGE_AIR_WALL] = {"Presence": {"FlagName": CHALLENGE_MENU_FLAG, "IsCheckLazy": False,
                                                   "IsNegation": True}}
        out[SHADOW_FALLING_FLOOR] = {"PreFallTime": SHADOW_FALLING_FLOOR_DELAY}
        out[LAKE_OWL] = {"Presence": None}  # see LAKE_OWL
        if self.settings.get("skip_cutscenes") == "safe":
            for k, h in FIRE_TEMPLE_GORONS.items():
                out[h] = {"Presence": {"FlagName": f"Npc_Goron_{k:03}_Delete", "IsCheckLazy": False,
                                       "IsNegation": True}}
        if self.settings.get("fast_songs"):
            for h in REQUIEM_REQUESTS:
                out[h] = {"RequestEventName": REQUIEM_FAST_EVENT}
        for h in KAKARIKO_ENTRANCES:  # see KAKARIKO_NOCTURNE_ARRIVAL
            out[h] = dict(KAKARIKO_NOCTURNE_ARRIVAL)
        out.update(entrances_mod.actor_changes(self.entrances))  # shuffle_dungeon_entrances
        if "reverse_wasteland" in str(self.settings.get("tricks", "")).split(","):  # see GERUDO_WASTELAND_GUARD
            def link(dst):
                return {"Dst": dst, "Gyaml": "Reference", "Name": "Reference", "Src": GERUDO_WASTELAND_GUARD}
            yaw = [0.0, GERUDO_WASTELAND_GUARD_YAW, 0.0]
            out[GERUDO_GATE_ANCHOR] = {"__clone": [{"Hash": GERUDO_WASTELAND_ANCHOR, "Rotate": list(yaw),
                                                    "Translate": list(GERUDO_WASTELAND_ANCHOR_AT)}]}
            out[GERUDO_GATE_GUARD] = {"__clone": [{
                "Hash": GERUDO_WASTELAND_GUARD, "Translate": list(GERUDO_WASTELAND_GUARD_AT), "Rotate": list(yaw),
                "Links": [link(GERUDO_WASTELAND_ANCHOR), *(link(d) for d in GERUDO_WASTELAND_GUARD_LINKS)],
                "AiGroups": [{"Hash": GERUDO_WASTELAND_GROUP, "Logic": GERUDO_WASTELAND_GROUP_LOGIC, "References": [
                    {"Id": "AnchorAction1_8018", "Path": "AnchorAction1_8018", "Reference": GERUDO_WASTELAND_ANCHOR},
                    {"Id": "Npc_Gerudo_006_2e32", "Path": "Npc_Gerudo_006_2e32", "Reference": GERUDO_WASTELAND_GUARD}]}]}]}
        # a closed fight-room shutter forbids saving and warping, and the lock survives leaving the dungeon (Navi, a
        # warp song) until the room's switch is hit: a chest can be opened without the weapon that hits it
        for hashes in _read_json(DATA_DIR / "shutters.json")["shutters"].values():
            for h in hashes:
                out.setdefault(h, {})["IsDisableSaveAndWarp"] = False
        out[VALLEY_CARPENTER_STOP] = {"Presence": dict(NEVER_AFTER_INTRO)}  # see SPIRIT_QUEST_STEP
        if self.settings.get("skip_cutscenes") == "safe":
            for h in KOKIRI_INTERRUPTIONS:
                out[h] = {"Presence": dict(NEVER_AFTER_INTRO)}

        if self.settings.get("open_door_of_time"):
            presence = {"FlagName": HAS_ALL_STONES_EXP, "IsCheckLazy": False, "IsNegation": False}
            out[OCARINA_OF_TIME_ACTOR] = {"Presence": presence}
        for dungeon in self.precompleted:  # actors kept or hidden despite the boss-clear flags (data/precompleted.json)
            body = precompleted_mod.data()[dungeon]
            for h in body.get("present", []):
                out[h] = {"Presence": {"FlagName": CHALLENGE_MENU_FLAG, "IsCheckLazy": False, "IsNegation": False}}
            for h in body.get("hidden", []):
                out[h] = {"Presence": {"FlagName": CHALLENGE_MENU_FLAG, "IsCheckLazy": False, "IsNegation": True}}
        return out

    def pack_changes(self, romfs: Path | None = None, codec=None) -> dict[str, dict[str, dict]]:
        """Parameters changed inside actor archives: {actor: {inner file: {key: value}}}."""
        out = {SARIA_MEADOW_ACTOR: {SARIA_MEADOW_SPECIAL_PARAM: dict(SARIA_MEADOW_NO_WARP)},
               **entrances_mod.pack_changes(self.entrances)}  # shuffle_dungeon_entrances: the Deku Tree's mouth
        if self.master_sword_shuffled():
            out[MASTER_SWORD] = {
                MASTER_SWORD_PARAM: {"GetDemoOffsetPos": dict(MASTER_SWORD_DEMO_OFFSET)},
                MASTER_SWORD_ANIMATION: {
                    "__copy_from": "Component/AnimationParam/Weapon_Sword_070.engine__component__AnimationParam.bgyml",
                    "AnimationResources": [dict(r) for r in MASTER_SWORD_ANIMATIONS]},
                MASTER_SWORD_ACTOR_PARAM: {"Components": {"__merge": {
                    "ASRef": "?AS/Item_Common.root.asb", "AnimationRef": "?" + MASTER_SWORD_ANIMATION}}}}
        if self.settings.get("easy_fishing"):
            out[FISHING_FISH_ACTOR] = {FISHING_FISH_PARAM: fishing_fish_changes()}
        if self.settings.get("ice_traps", "off") != "off":
            out["Player_Child"] = {CHILD_CONDITION_PARAM: {"IsEnableFrozen": True}}
        return out

    def script_changes(self) -> dict[str, list]:
        return entrances_mod.script_changes(self.entrances) if self.entrances else {}

    def collision_removals(self) -> dict[str, list[int]]:
        """Baked map collision to take away: {static compound file: [actor hash]} (ModBuilder._write_collision)."""
        return {**{cell: list(walls) for cell, walls in ZORA_RIVER_AIR_WALLS.items()},
                **entrances_mod.collision_removals(self.entrances)}

    def extra_pickups(self) -> dict[str, str]:
        return {}

    def master_sword_shuffled(self) -> bool:
        """The Master Sword is in the item pool: helpers.json master_sword_shuffled (an adult start without
        swordless_adult still gives it)."""
        return bool(self.settings.get("shuffle_master_sword")
                    and (self.settings.get("swordless_adult") or self.settings.get("starting_age") != "adult"))

    def swordless_adult(self) -> bool:
        return bool(self.settings.get("shuffle_master_sword") and self.settings.get("swordless_adult"))

    def free_return_to_child(self) -> bool:
        return bool(self.settings.get("free_time_travel"))

    def _starting_with(self) -> list[str]:
        """Setting start_with: the chosen items, the steps below a chosen upgrade included (in chain order)."""
        items = [i for i in str(self.settings.get("start_with", "")).split(",") if i]
        if not items:
            return []
        from .plando import validate_start_items
        errors = validate_start_items(self, items)
        if errors:
            raise DataError("start_with: " + "; ".join(errors))
        for chain in self.progressive:
            chosen = [chain.index(i) for i in items if i in chain]
            if chosen:
                level = min(len(chain), max(len(chosen), max(chosen) + 1))
                items = [i for i in items if i not in chain] + chain[:level]
        return items

    def start_items(self, placements: dict[str, str] | None = None) -> list[str]:
        """Objets ajoutés à l'inventaire dès la nouvelle partie (action insérée dans l'intro)."""
        items = [(placements or {}).get(name, self.locations[name].vanilla) for name in self._start_location_names()]
        if self.settings.get("starting_age") == "adult" and not self.master_sword_shuffled():
            items += list(ADULT_START_ITEMS)
        if self.settings.get("start_with_consumables"):
            items += list(START_CONSUMABLE_BAGS) + [name for name, _ in START_CONSUMABLES]
        return items + self.starting_with

    def rsdb_changes(self, romfs_locations: list[str] | None = None) -> dict[str, dict[str, dict]]:
        """Lignes des tables RSDB à modifier : {table: {__RowId: {champ: valeur}}}.

        skip_cutscenes=safe : la première découverte d'un lieu (nom, carte et mini-carte) est faite
        par sa scène d'arrivée (EventTriggerOpenLocationUI) quand IsShowLocationUIFirstTimeInDemo est
        vrai ; la scène étant marquée vue, le lieu resterait « ??? ». Champ mis à faux : le jeu le
        découvre à la première entrée (validé en jeu : sans ce champ, carte de l'Arbre Mojo absente)."""
        out: dict[str, dict[str, dict]] = {}
        if self.master_sword_shuffled():  # the held pose's animations are loaded with the actor (pack_changes)
            out["ActorInfo"] = {MASTER_SWORD: {"AnimationResources": [dict(r) for r in MASTER_SWORD_ANIMATIONS]}}
        if self.settings.get("lens_of_truth_walls"):
            out["GameActorInfo"] = {
                actor: {"IsDisappearWithGlassTruth": True} for actor in GLASS_TRUTH_DISAPPEAR_ACTORS
            }
        if self.settings.get("skip_cutscenes") == "safe":
            rows = romfs_locations if romfs_locations is not None else LOCATIONS_SHOWN_IN_DEMO
            out["Location"] = {f"Work/Location/{name}.game__location__Location.gyml":
                               {"IsShowLocationUIFirstTimeInDemo": False} for name in rows}
        return out

    def event_skips(self) -> dict[str, list[str]]:
        """Étapes d'événements à sauter : scènes jouées sans condition (ex. l'introduction), et
        avec la porte du temps ouverte, toute progression de la quête « DoorOfTime » (sinon la
        scène de l'Ocarina du Temps la ferait reculer et la porte se refermerait)."""
        skips: dict[str, list[str]] = {}
        if self.settings.get("skip_cutscenes") == "safe":
            skips.update(_read_json(DATA_DIR / "cutscenes.json").get("event_skips", {}))
        if self.settings.get("open_door_of_time"):
            skips.setdefault("DoorOfTime", []).append("DoorOfTime")
        if self.settings.get("skip_cutscenes") == "safe":
            # après l'achat du bouclier Mojo, la vendeuse lance le tutoriel du bouclier d'une autre Kokiri
            skips.setdefault("Npc_Kokiri_001_Shop_Child", []).append("DekuShield_TutorialTalk")
            # Navi's tutorial on entering the Deku Tree (arrival script, after Dm_Deku_0000): its action guide is set at
            # the start (NAVI_GUIDE_FLAG); the quest step MeetBoss that follows is kept
            skips.setdefault("Dm_SY_BancChangeArrive", []).append("Hint_Dungeon_Tutorial_Event")
            # the Great Deku Tree's meeting: its entry is replaced by ModBuilder._skip_deku_meeting (this skip only
            # lists the script and switches that on)
            skips.setdefault("Meet_DekuTree", []).append("Dm_Kokiri_0070")
        for flow, steps in MIDO_QUIET_STEPS.items():
            skips.setdefault(flow, []).extend(steps)
        # cycle jour / nuit (tous réglages) : voir FIELD_FIRST_PALETTE_STEP
        skips.setdefault(FIELD_FIRST_PALETTE_STEP[0], []).append(FIELD_FIRST_PALETTE_STEP[1])
        # Hyrule Field music after leaving the forest (all settings): see FIELD_BGM_STOP_STEP
        skips.setdefault(FIELD_BGM_STOP_STEP[0], []).append(FIELD_BGM_STOP_STEP[1])
        # time frozen after the first awakening as an adult (all settings): see ADULT_TIME_FREEZE_STEP
        skips.setdefault(ADULT_TIME_FREEZE_STEP[0], []).append(ADULT_TIME_FREEZE_STEP[1])
        # Gerudo card (all settings): see GERUDO_CARD_LOGIC_GRAPH_EDITS
        skips.setdefault(GERUDO_GATE_STEP[0], []).append(GERUDO_GATE_STEP[1])
        if self.malon_home_start():
            # see MALON_HOME_STEP_BACK, MALON_HOME_STEPS_BACK
            skips.setdefault(MALON_HOME_STEP_BACK[0], []).append(MALON_HOME_STEP_BACK[1])
            skips.setdefault(MALON_HOME_STEPS_BACK[0], []).extend(MALON_HOME_STEPS_BACK[1])
        return skips

    def malon_home_start(self) -> bool:
        """The castle quest starts at Step04 (MALON_HOME_QUEST): Zelda skipped or the door open, forest not open."""
        return bool(self.settings.get("skip_child_zelda") or self.settings.get("open_door_of_time")) \
            and self.settings.get("open_forest") != "open"

    def timeline_skips(self) -> tuple[dict[str, list[str]], list[str]]:
        """skip_cutscenes=safe: cutscenes the game lets the player skip (+ / X), never played.

        Returns ({parent script: [scenes]}, scenes needing a fade-in). In each parent script the
        EventTransition step that plays the scene is replaced with HavePlayedEvent.<scene> = true (the flag
        maps and logic modules read); scenes already marked as seen at the start are left alone."""
        if self.settings.get("skip_cutscenes") != "safe":
            return {}, []
        data = _read_json(DATA_DIR / "cutscenes.json")
        seen = {k[len("HavePlayedEvent."):] for k, v in self.start_flags().items()
                if k.startswith("HavePlayedEvent.") and v is True}
        table = {flow: list(scenes) for flow, scenes in data.get("timeline_skips", {}).items()}
        table.setdefault(FIELD_OWL_SCENES[0], []).extend(s for s in FIELD_OWL_SCENES[1] if s not in table[FIELD_OWL_SCENES[0]])
        for flow, scenes in (*ZONE_INTRO_PARENTS.items(), *TEMPLE_SCENES.items()):
            table.setdefault(flow, []).extend(s for s in scenes if s not in table.get(flow, []))
        # the owl's scenes stay replaced even when seen at the start (FIELD_BGM_RANGE_END): its transitions would play them
        keep = set(FIELD_OWL_SCENES[1]) | {"Dm_LostWood_0025"}
        skips = {flow: [s for s in scenes if s not in seen or s in keep] for flow, scenes in table.items()}
        skips = {flow: scenes for flow, scenes in skips.items() if scenes}
        played = {s for scenes in skips.values() for s in scenes}
        fade = set(data.get("timeline_fade_in", [])) | {s for v in ZONE_INTRO_PARENTS.values() for s in v}
        fade |= set(TEMPLE_FADE_IN)
        return skips, sorted(s for s in fade if s in played)

    def scene_stubs(self) -> dict[str, str]:
        """skip_cutscenes=safe: scenes whose start is replaced (ModBuilder._stub_scene): {scene: kind}, "wait" for
        ZONE_INTRO_SCENES, "arrival" (a fade-in first) for ARRIVAL_SCENES."""
        if self.settings.get("skip_cutscenes") != "safe":
            return {}
        return {**{s: "wait" for s in ZONE_INTRO_SCENES}, **{s: "arrival" for s in ARRIVAL_SCENES}}

    def can_place(self, item: str, loc: Location) -> bool:
        """Contraintes d'emplacement : objets au sol limités, emplacements incertains sans progression."""
        if item == ICE_TRAP:
            return loc.trap_ok
        if item == MASTER_SWORD and not loc.is_chest:
            return False
        key = self._can_hold_key(item, loc)
        if key is not None:
            return key and not (loc.no_progression and self.is_progression(item))
        if loc.fixed_actor and (item.startswith(BOMB_ITEM_PREFIX) or any(item in c for c in self.progressive)):
            return False  # those need a conditional chest (patch.chest_changes): it would replace the actor
        if loc.pickup and item not in self.ground and item not in self.ground_native:
            return False
        if loc.skulltula and item not in self.ground and item not in self.ground_native:
            return False  # lâché par la Skulltula : objet ramassable (objet sur mesure ou version au sol)
        if loc.pot and item not in self.ground and item not in self.ground_native:
            return False  # dropped by the pot: a pickup item (custom or ground version)
        if loc.shop and item not in self.ground and item not in self.ground_native:
            return False  # article de boutique : objet donné par le jeton (le module natif ajoute les rubis)
        if loc.scrub and (item not in self.ground and item not in self.ground_native
                          or item.startswith("TBox_Rupee_") or item in self.repeated_items):
            # sold by a Deku Scrub: ground items (a rupee sold would not go to the wallet), one copy only
            return False
        if loc.ocarina and item.startswith(OCARINA_FORBIDDEN_PREFIX):
            return False  # bombes données par la scène de Saria / des douves : le jeu pourrait donner le sac
        if loc.gift and (item.startswith(OCARINA_FORBIDDEN_PREFIX) or item.startswith("TBox_Rupee_")):
            return False  # bombes (le jeu pourrait donner le sac) et rubis (pas d'inventaire) : pas donnés par une scène
        if loc.no_progression and self.is_progression(item):
            return False
        return True

    def is_progression(self, item: str) -> bool:
        info = self.items.get(item)
        return bool(info and info.progression)

    def collect(self, inventory: Counter, item: str) -> None:
        """Ajoute un objet à un inventaire de capacités logiques.

        Objet à niveau (level) : on garde le maximum, car le jeu ne rétrograde
        jamais (le Grappin obtenu après le Super Grappin ne change rien).
        Événement ou objet sans niveau : +1."""
        info = self.items.get(item)
        if info is None:
            inventory[item] += 1  # événement
        elif info.logic is None:
            return
        elif info.level is None:
            inventory[info.logic] += 1
        else:
            inventory[info.logic] = max(inventory[info.logic], info.level)
