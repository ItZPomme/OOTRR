# What we know about the game

Knowledge gathered while developing the randomizer (game version: update 131072, files `*.Product.110/111`).
Legend: **[game]** validated in game, **[files]** observed in the files but not tested yet, **[hypothesis]** to be
confirmed.

## General

- *Tears of the Kingdom* engine: BYML maps, BFEVFL scripts, AINB logic modules, RSDB tables, GameData save (flags
  identified by the MurmurHash3 of their name).
- Title: `0400486024DEC000`. Mods: `<emulator>\load\0400486024DEC000\<mod>\romfs\...` (`%APPDATA%\fritchii` for
  recent Fritchii, `%APPDATA%\eden` for Eden).
- Answers of **script queries** are **0 = yes, 1 = no** (e.g. the Deku Scrub script: "has the medium bag?" -> 0 =
  sells the big bag). A case that ends the script is **omitted** from the case table (never a jump to 0xFFFF)
  **[game]**.
- GameData flags (`DefaultValue`) only apply to a **new game** **[game]**.

## Items

- Any item in any chest works (`Dynamic.Drop__DropActor`) **[game]**.
- Upgrades never downgrade (Hookshot after Longshot) **[game]**, **except the ocarina**: receiving the Fairy Ocarina
  replaces the Ocarina of Time **[game]** (guard added in Saria's script).
- **Progressive items, native menu [files]** (2026-11-15, to test in game): `ingame::AdjustItem` (chest content at
  the source and the `PouchAdd` hook) replaces any item of a chain with the step after the highest one Link owns,
  read from `IsGet.*` flags: Hookshot -> Longshot; Bow -> Quiver_Medium -> Quiver_Large; SlingShot ->
  BulletBag_Medium -> BulletBag_Large; StickBag_Medium -> Large; NutBag_Medium -> Large; BombBag_Small -> Medium ->
  Large; Gauntlet_Goron -> Silver -> Gold (`IsGet.Armor_*`); Scale_Silver -> Gold; Wallet_Medium -> Large;
  ocarinas (above). Not the magic: every magic item (Din's Fire, Farore's Wind, Nayru's Love, Lens of Truth,
  Fire / Ice / Light Arrows) has `ExpansionAvility: MPMaxUP`, `MPMax: 24` and gives the first magic itself
  (seen in game), without `Item_FairyBless_MP` in the pouch: a chain would give the single magic again. There is no `IsGet.Item_Range_Bow` / `_SlingShot`: owning the bow is read from
  `IsGet.Weapon_Range_Bow` or `IsGet.Item_Quiver_Small` **[hypothesis]** (same for the slingshot). Logic: each
  Hookshot / Longshot adds one level (no `level` in `items.json`), which is also safe for a PC-built mod (each level
  is in the pool once). Quivers and bullet bags still give no logic item: only `Item_Range_Bow` counts as the bow,
  so the player may have it before the logic expects.
- **Conditional chests [game]** (Longshot, 2026-11-15, test mods built with `--test-chest` / `--test-set`): the
  condition `Drop__CheckActor` / `Drop__DropActor_Substitute` ("if Link owns CheckActor, give Substitute") is read
  by the `Obj_TBox_A_06` AI (`AI/Obj_TBox_A_06.root.ainb`), not by the plain chests: an `Obj_TBox_A_01` with the
  same fields gave the Hookshot twice; changing its `Gyaml` to `Obj_TBox_A_06` made it work (small, then medium
  bomb bag). There is an `Obj_TBox_A_06_NoBake`, no big (`A_02`) or invisible (`GlassTruth`) conditional chest.
  The AI counts `Drop__CheckActor` in the pouch (`QueryGetPouchContentNumByActorName` > 0, XOR the blackboard
  bool `Drop__CheckCondition`), under the pouch name = RSDB `ActorInfo.ActorName`: `Weapon_Range_SlingShot` /
  `Weapon_Range_Bow` for `Item_Range_SlingShot` / `Item_Range_Bow`; with the slingshot owned, `CheckActor` =
  `Weapon_Range_SlingShot`, `Item_Range_SlingShot` and `Pouch_Range_SlingShot` all match, `Item_BulletBag_Small`
  does not (the slingshot given at the start brings no small bag) **[game]** (Longshot, 2026-11-15). Earlier
  "slingshot only" results came from the opening order of a 3-step chain (one condition per chest).
  Progressive Hookshot -> Longshot in converted Mido chests **[game]** (2026-11-15).
- **Replacing the item of a vanilla conditional chest [game]** (Longshot, 2026-11-30: Hammer in the Graveyard shield
  grave, Boomerang and Hover Boots in the two Dodongo's Cavern Deku Shield chests, child, new game): put the item in
  both `Drop__DropActor` and `Drop__DropActor_Substitute` and keep `Drop__CheckActor`. Removing the two fields (done
  until 0.17.0) does not disable the test: from the AI, an empty field falls back to `DefaultDropActorName`
  (`Obj_Rupee_Green`) and the substitute branch stays reachable. Reported in a multiworld seed (0.10.1): the
  Boomerang placed in Dodongo's Cavern Deku Shield chest 1 was not what the player got **[hypothesis]** for the cause.
- **Bags and quivers [game]** (Longshot, 2026-11-15, test mod: slingshot, big bullet bag and medium bomb bag at the
  start): a smaller bag received after a bigger one changes nothing (still 50 seeds); the pouch only counts the
  biggest bag (`CheckActor` = the small bomb bag with the medium one, or the medium bullet bag with the big one,
  did not match), while the bow / slingshot stays counted after its upgrades.
- **Multiworld Bow + quiver [files]**: if a larger quiver arrived before the Bow, the bridge could skip the small
  quiver needed alongside it. It now adds the small quiver whenever that specific upgrade is missing (regression
  tested; the reported order still needs in-game validation).
- **Progressive items, PC-built mod [files]** (2026-11-15): a chest with
  an item of a chain becomes `Obj_TBox_A_06` (`_NoBake` kept), so invisible chests become visible. Big chests
  (`A_02`, `A_03` = boss key chests, `_NoBake` too) became small ones as well, and the Forest Temple boss key chest
  (`A_03_NoBake`, twisted corridor) no longer turned with its room (reported 2026-12-07). Since then they get their
  own conditional copy, `Obj_OoTRR_TBoxC_<type>` (3 steps: `Obj_OoTRR_TBox3_<step 1>_<type>`): the big chest's
  pack plus the A_06 AI, holder list, drop parameters and blackboard table, its ActorParam inheriting the big
  chest's (`ModBuilder._write_conditional_chests`). **[game]** (Longshot, 2026-12-07, Hookshot in the Forest Temple
  boss key chest): the chest stays big and turns with its room. The A_06 AI drops the A_02 AI's enemy-sensor check.
  2-step chains: one condition, exact. 3-step chains (2026-11-28; **[game]** for strength and
  bomb bags: Mido's chests with Gold, Silver, Goron and a Large Bomb Bag gave Goron, Silver, Gold and the small bag,
  each chest showing its step; same for the bow, slingshot, scale, wallet and nut chains, 2026-11-28, each chain's
  biggest step opened first; sticks, magic and ocarina too, the Ocarina of Time replacing the Fairy Ocarina):
  the chain's own copy of the chest, `Obj_OoTRR_TBox3_<step 1>` (+ `_NoBake`), whose AI opens a third holder
  (`ainb_graph.three_step_chest`, see "Conditional chest AI"): exact too, and the chest shows the step it gives
  (before: one condition, step 1 then the last step). Gifts and ground pickups have their own progressive paths below.
  The logic chains (`progressive_logic`) are progressive only when every copy is in a supported source
  (`patch.progressive_chains`); otherwise a chest opened first could give step 1 again before an unsupported
  source's fixed step 1 (two Hookshots, the logic counting a Longshot).
- **Progressive gifts, PC-built mod [game]** (Longshot, 2026-11-16, plando test: Mido's chests, man on the roof,
  market shooting gallery and potion shop bottle): before each gift step of
  `data/gifts.json`, questions `PouchSystemActor.EventQueryIsExistInPouch` from the last step down lead to copies
  of the step (`insert_flow` `copy_event` + `set`) that give the next step (`ModBuilder._progressive_gift`,
  `patch.progressive_gifts`). Exact for every chain. Re-read with `tools.events`: e.g. the man on the roof
  (`Npc_Hylia_001_Adult`, entry `Get_HeartPiece`).
- **Progressive ground items, PC-built mod** (2026-11-25): the biggest quiver on Gohma's heart came before the bow
  **[game]** (2026-11-24), a ground item giving its item as placed. A chain item on the ground (hearts, Skulltula drops)
  gives the chain's **last** step.
  **First version [game]** (Longshot, 2026-11-28, plando `output/plando/sources.json`): the pickup script `Dm_SY_Get`
  checked each chain after `EventTriggerAddOwnToPouch` (last step owned without the step before -> last step removed,
  missing step added). It acted one pickup late, like the post-add fix of `GetPouchContent` below: the Large Wallet
  (Market guard house Skulltula) and the Longshot (castle tree Skulltula) stayed until a zone change, then became the
  Medium Wallet and the Hookshot. The potion shop gift (Medium Wallet copy) then gave the Large Wallet, which the late
  fix would have taken back if it came first. The Gold Scale (ranch tree Skulltula) was never put right.
  **Now [files]** (`ModBuilder._ground_pre_add`, in `Dm_SY_Get` and `Dm_SY_Get_WithoutPlayer`): after
  `EventTriggerSetOwnNameToMessage`, before the get window, a question `EventQueryIsGameDataString64` on
  `UI_MessageTargetActorName` = the chain's last step. That command belongs to the item's own event AI
  (`AI/PouchContentUtuwa.event.root.ainb` in the pickup's pack: `OneShotSetNonStructGameDataString64`
  `UI_MessageTargetActorName` = `QueryGenericGetActorName`.ActorName of the item itself) and is applied at the AI's
  next update: asked right after it, the question never matched **[game]** (castle tree Skulltula: Longshot kept,
  Gold Scale kept, 2026-11-28). Three 1-frame `EventWait` now come first: **[game]** (2026-11-28, castle tree Skulltula with the Longshot, nothing owned) the window says Hookshot and the inventory has the Hookshot; Link still holds the Longshot's model (the pickup's own model). Then
  pouch questions from the top step down (the weapon first), read **before** any add. The next step is written to
  `UI_MessageTargetActorName` (so the window names it), added by `AddOrRemovePouchContent` (with the small quiver /
  seed bag for the bow / slingshot), and the window is opened; the flow then jumps past `EventTriggerAddOwnToPouch`.
  The old post-add check stays as a fallback. To test in game.
- **Progressive Gold Skulltula drops, PC-built mod** (2026-11-28): the dropped item should show the step Link gets.
  No drop table depends on the pouch (no condition in any `DropSubTable`), and only `Obj_TBox_A_06` has
  `Drop__DropActor_Substitute` / `Drop__CheckActor`.
  **Tried and failed [game]**: writing the Skulltula's blackboard string `Drop__DropActor` (an instance parameter of
  the map, `Component/Blackboard/BlackboardParamTable/Drop`) from its brain AI
  (`AI/Enemy_Skulltula_Gold.brain.root.ainb`). The game crashed as soon as Kokiri Forest loaded (access violation,
  a write to -1, inside the AI node update: guest `0x8076d954` recursion then `0x807cc2b8`). Bisection: the file only
  read and rewritten by the `ainb` library is fine (the library rebuilds the query index table in another order,
  harmless); a single `ExecuteBlackboardSetString` of `Drop__DropActor` with a constant crashes, in the Update group
  (with or without the `Is Root Node` flag its siblings carry) or in the Enter group.
  **Works [game]**: writing `Drop__DropTableOverWrite` (not an instance parameter; the Like Like does it,
  `AI/Enemy_LikeLike.utility.root.ainb` node 7, BlackboardType 1) from the Enter group, with a drop table added to
  the pack (`Drop/DropTable` + `Drop/DropSubTable` + the Skulltula's `DropParam` list): no crash. But a map's
  `Drop__DropActor` beats it (the castle Skulltula still dropped its Longshot; the pickup script then gave the
  Hookshot).
  **Now [game]** (2026-11-28, plando `output/plando/sources.json`: castle, guard house, ranch and Kakariko tree
  Skulltulas dropped the Hookshot, the Medium Wallet, the Silver Scale and the bow, each with its own model)
  (`patch.progressive_drops`, `ModBuilder._write_progressive_drops`, `ainb_graph.progressive_drop_ai`): a chain's
  Skulltulas lose `Drop__DropActor` and get `Drop__DropTable` =
  the chain's marker table (`OoTRR_Drop_<n>`, its last step); a table per step (`OoTRR_Drop_<n>_<step>`); in the
  Enter group, `QueryBlackboardGetString` (BlackboardType 1, copied from `Npc_Hylia_Dampe_001`) reads
  `Drop__DropTable`, and on a marker `Drop__DropTableOverWrite` = the table of the next step, read from the pouch
  (`QueryGetPouchContentNumByActorName`, the weapon first); "" otherwise. Every step has its own pickup. A pickup of
  the bow itself froze Link in the get animation **[game]**: the weapon step drops a pickup of its small bag
  (`Item_Quiver_Small` / `Item_BulletBag_Small`) with the weapon's model (`patch.WEAPON_DROPS`, pickup spec
  `ITEM%MODEL`), and the pickup script's fix gives the weapon and the bag, the window naming the weapon. That froze
  Link the same way **[game]**: the fix gave the step with a bare `AddOrRemovePouchContent` + `OpenGetWindow` (fine
  for the Hookshot). Every fix now calls `GetPouchContent:GetPouchContentByActorName` (window set-up, window, add,
  autosave), as chests and gifts give a bow: the game closed when Link took it **[game]** (`FATAL: indirect call to
  an address with no function`, ModuleSystemWorker). The common factor of the three failures is the bow's look:
  `Item_Range_Bow` has no model of its own (`ModelInfoRef` = the weapon's, `Weapon_Range_Bow`), unlike the Hookshot
  (`Item_Hookshot`). The small bag with its own model then crashed the same way **[game]**: the decompiled crash
  site holds the evfl assertion `pActor != NULL` (`evfl_FlowchartContext.cpp`), so the `GetPouchContent` call from
  the pickup script is what crashes, whatever the look; the bare add gave the Hookshot fine but froze Link with the
  bow. `GetPouchContent` is already in the event's `SubFlowList` (RSDB `GameAnalyzedEventInfo`), so the call is not
  undeclared. Now **[game]** (2026-11-28, Kakariko tree Skulltula with the Large Quiver, no bow owned: it dropped
  the small quiver with the bow's look, and Link got the bow, the small quiver and arrows, the window naming the
  bow) the fix runs GetPouchContent's own steps inline, without calling it: name,
  `PouchSystemActor.EventTriggerSetForGetWindow` (template `SubEvent_AllBossBattle` step 83, whose Actor is written;
  GetPouchContent's reads an argument), the get window, the pouch add (+ the small bag), then past the item's own
  add. The bare add had no `SetForGetWindow`; the bow's window may need it. The weapon step drops its small bag with
  the weapon's look again (`ITEM%MODEL`). A restriction keeping the bow and slingshot bags off the ground was tried
  and dropped: every item may be on the ground or dropped by a Skulltula.
  The slingshot follows the same paths with its small seed bag (`SMALL_CONTAINERS`): **[game]** (2026-11-28, plando
  `output/plando/slingshot.json`, the chain on the Market bazaar, the castle tree Skulltula and the Kakariko roof
  man): the first source gave the slingshot with its seed bag and seeds.
  Node copies from other files get their input plugs reset (`_fix_plugs`).
- **Common pouch add `GetPouchContent` [files]** (2026-11-28): entry `GetPouchContent` = `SetForGetWindow` (6),
  `OpenGetWindow` (3), `OpenRupeeUIIfNeed` (69), then the real add `AddOrRemovePouchContent` (0, `Actor` = argument)
  -> 70. It is called by the chests (`Dm_SY_TreasureboxSmall` / `Dm_SY_Treasurebox`, `ItemDisplay` ->
  `GetPouchContentByActorNameForTreasureBox`), NPC gifts (`Dm_SY_GetInEvent`), shops (`Dm_SY_ShopGet`), songs
  (`Dm_MelodyGet_*`), many scenes (`Dm_Kokiri_0155`, `Dm_Awake_*_Get`...) and `Dm_SY_Get`: 36 flows. A fix after
  event 0 would be the PC-built equivalent of OoTR's single get-item hook. `EventQueryCheckUIMessageTargetActorName`
  only answers a category (heart piece, token, bottle...), not the item's name.
  **First try [game]** (Longshot, 2026-11-28, Mido's chests with Longshot x2 and Gold Gauntlets x2, the ground-pickup
  fix `_progressive_ground` after event 0): a script after a chest's add does run (the get window still names the
  placed item), but every copy became step 1, even after setting `IsGet.Item_Hookshot` itself: after the add, the
  `IsGet` flags cannot tell the level Link had (and `IsGet.Item_Gauntlet_Silver` / `_Gold` do not exist).
  Now (`ModBuilder._pouch_fix`, `--test-pouch-fix Item_Hookshot`): before the add, pouch questions write the level
  owned into a saved Int (`OoTRR_ProgLevel_<step 1>`); after it, last step in the pouch with a level below n-1 ->
  last step taken back, step `level` given. **Failed [game]** (same test, new game): Hookshot and Goron Bracelet
  again, the Longshot turning into the Hookshot only at the next chest (Gold Gauntlets, with a fade to black): the
  pouch questions in GetPouchContent do not see the item just added by event 0 (the add seems applied later), so a
  fix after the add acts one get late. Dropped: it could never show the right item in the chest either (window and
  model come before the add).
- **Conditional chest AI [files]** (`AI/Obj_TBox_A_06.root.ainb`): nodes 9-12 create the candidate actors in actor
  holders beforehand ("Content" = `Drop__DropActor`, "SubContent" = `Drop__DropActor_Substitute`); node 16
  `QueryGetPouchContentNumByActorName` (`Drop__CheckActor`) -> 30 `QueryMathLessS32` -> 29 XOR -> 34 / 32 / 25
  `QuerySelectStringByBool` -> `HolderKey` of the `TreasureBox.module` (node 13): the chest opens with the chosen
  holder, so its model and get window are the right item. `QuerySelectStringByBool` gives `A` when its Bool is true
  (node 25: Bool = XOR(owned, `Drop__CheckCondition` = true) -> A = "Content"). The inputs come from the actor's
  blackboard (string 2 `CheckActorName`, 3 `Drop__DropActor`, 4 `Drop__DropActor_Substitute`), shared by every
  A_06 chest, hence one copy of the chest per 3-step chain with the names as constants (`three_step_chest`: new
  holder `SubContent2` in the copy's `ActorHolderParam`, its creation added to node 7, two more pouch counts).
  The copy's inner files get new names (AI, AIInfo, ActorHolderParam, ActorParam with `$parent` = the A_06 one),
  as resources are shared by path between packs.
- **Progressive Deku Scrub sales, PC-built mod [files]** (2026-11-25, not yet validated in game): shuffled chain items
  sold by scrubs use pouch queries in the scrub's sale flow, selecting the next step before the item is handed over
  (`ModBuilder._scrub_sales`). This lets the logic chains remain progressive when a copy is sold by a scrub.
  **[game]** (2026-11-28): the Lost Woods stick-upgrade scrub sold the Medium Quiver as placed, the bow being owned.
  **[game]** (2026-11-29): a scrub's progressive Medium Quiver gave the bow (none owned) without its quiver: the sale
  (`Dm_SY_GetInEvent:GetInEvent_NotTurn_2DShop`) adds the weapon alone. Now a bow / slingshot sale is followed by
  "`ScrubBusiness_BuySuccess`?" (true on a purchase, false on "no" or too few rupees) -> add the small container
  (`ModBuilder._scrub_container_nodes`) **[files]**, not yet validated in game.
- **Every scripted bow / slingshot brings its small container [files]** (2026-11-29): a final pass over each edited
  script (`ModBuilder._weapon_containers`) finds the steps the mod wrote or changed that give the weapon (pouch add,
  or a subflow such as `Dm_SY_GetInEvent:GetInEvent_NotTurn` with `ActorName` = the weapon) and are not followed
  by its container, and adds "owns the container? no -> add it" after them. It covers the paths that give a
  `progressive_kept` chain as placed (plain gifts, songs, fast songs, moat). Chests give the quiver themselves;
  shops, scrubs, start items, progressive gifts and ground fixes already added it; a multiworld item received
  through the Longshot bridge gets it from `mw_items.WITH` (simulated on the game's GameData: `IsGet` + `StockNum`
  of the bag, 30 seeds / arrows). Reported 2026-11-29: a slingshot sent to another player came without its bag
  (his bridge log not seen; the bridge writes the bag, cause not found).
- **Progressive song locations, PC-built mod** (2026-11-28, `shuffle_songs = random`; **[game]**: with the Hookshot given at
  the start, Malon's song with a Hookshot gave the Longshot, window included; Saria's not tested, see below): a
  chain item on a song location is given as the next step, like the gifts. `Dm_SY_Ocarina`: the copy of the song's
  gift action (`ModBuilder._song_gives`) gets the gift questions (`_progressive_gift`); the scene's window
  (`Dm_MelodyGet_*`, `GetPouchContent:DisplayGetByActorName`, see "song scenes" below) gets the same questions
  without the weapon's bag (`containers=False`), so it names the step Link gets if the window is shown before the
  add. The Song of Time's location is not progressive (`patch._source`): with the door open the moat gives its
  item directly (`World.moat_items`). Locations given by the intro (`World.start_location_names`: with
  `skip_child_zelda` the Song from Impa and Zelda's Letter, Link's pocket, the open door's) were given as placed;
  their chain copies now become the chain's first steps, in order (`patch.progressive_start`, source "start").
  **[game]**: Impa's Longshot arrived as the Hookshot at the start. Plando `output/plando/songs.json`
  (`skip_child_zelda`; Impa: Longshot -> Hookshot at the start, Malon: Hookshot, Saria: Large Quiver).
  **Saria absent from Sacred Forest Meadow [game]** (2026-11-28, `skip_child_zelda` + open forest, daytime): her
  module (`SacredForestMeadow_Child_Prefab_3265`, ActorLogicNpc created by `DoorOfTime_IsAfter_Step01_Exp`, code 12 =
  "from") should create her; the save had DoorOfTime = Step01, Goto_HyruleCastle = Complete, Zelda's Letter owned,
  `Dm_MelodyGet_Saria` not played, and the meadow map is vanilla but one chest. Cause: see "Saria absent from Sacred
  Forest Meadow" below (`DoorOfTime_IsAfter_Step01_Exp` false at Step01).
- **Values the game derives when it adds an item [files]** (RSDB `ExpansionAvility`): strength =
  `PlayerStatus.LiftGrade` (Enum None / Low / Middle / High), magic = `PlayerStatus.MPMax` / `MP` (240 with the single
  magic in a save, double = 480). Writing only the pouch leaves a bracelet that lifts nothing **[game]** (2026-11-24).
- **Boss key in a small chest [game]** (2026-11-24, Fire Temple): small chests open with `Dm_SY_TreasureboxSmall`, which
  only adds to the pouch: `IsGetBossKey` stays false. Chests holding a boss key now get the event of the vanilla boss
  key chests (`ForesetTemple_GetBossKey`, big chest script) **[files]**.
- **Master Sword [game]** (2026-11-24): equipped at the first change of era but not in the pouch (the Door of Time
  step that adds it is skipped). Added by `ReplaceEquipmentForEraChange` when Link (child) has none **[files]**.
- **"Already given" tests on the vanilla item**: Dampé's race (script + modules `UnderTheGrave_Prefab_0a7f` / `_6971`:
  Hookshot) and the windmill man (`IsGet.Item_Melody_StormSong`) **[game]** (2026-11-24). They read a saved flag of our
  own set when the check is given (`ModBuilder._given_flag`, PC-built mod) **[files]**.
- **Volvagia's blue warp [game]** (2026-11-24): stuck in Kakariko without the reward, because the scene
  `Dm_Kakariko_0025` between two map changes is skipped. The warp goes straight to the Chamber of Sages **[files]**.
- **Rolling Goron (child) [files]** (2026-12-12, reported in game: with the Large Bomb Bag he gave nothing):
  `Npc_Goron_006_Child`, entry `Talk`. Once stopped and while `GoronCity_GetBombBag_fromGoron006` is false, the script
  asks which bag is in the pouch and `IsGet.Item_BombBag_Small`: only the Small or Medium one leads to a gift (events
  72 / 73), anything else to event 12 (a line, no flag set). `ModBuilder._child_goron_any_bag` sends those three
  answers to event 75 (then the gift 72). **[game]** (2026-12-12, Longshot, test mod: Large Bomb Bag, the Goron gave the
  placed Hookshot).
- **Rolling Goron (adult)**: created by `SageOfFire_GenerateDaruniaJr` (scene `SageOfFire_CityIn`), rolls while the quest
  `SageOfFire` is at `StopDaruniaJr`; entering the crater (`MeetSheik`) or the Fire Temple moves the quest past it, then
  he blocks the tunic **[game]** (2026-11-24). Scene result at the start, crater steps neutralised
  (`world.ROLLING_GORON_*`) **[files]**. Not solved: the Fire Temple's own steps (MeetDarunia, GetBossKey...).
  After the Fire Temple the quest is `Complete`, the Goron stands still and talks as if he had been stopped (Longshot, 2026-12-08, new
  game). Nothing sets the quest back **[game]**: flags and step written directly change nothing; the scene `SageOfFire_CityIn` (step
  168, progress to `StopDaruniaJr`) replayed with its flag cleared made him roll, but only from some entrances; the progress action
  alone, called from a script, leaves the step at `Complete` / `DefeatBoss` (he half-rolls); `EventExecuteRollbackChallengeStep`
  (as the minigames) left it at `Complete` too. `ModBuilder._rolling_goron_again`: while `BombHit` is false his completed-quest
  talk script sets it, gives the check's item with a bare pouch add (+ the item's "You got" text) and goes on with his usual lines
  **[game]** (2026-12-09, Longshot: the item arrives, once). Calling `SageOfFire:Step02_DaruniaJr_FirstTalk` from his script as a remote subflow
  softlocked the game **[game]** (2026-12-08).
- **Adult Link has no map without a scene [game]** (2026-11-25, Longshot, test mod: with the flag, the minimap shows as
  adult in the Desert Colossus and the Spirit Temple): main 0x582cf0 (is the map shown?) returns "no" for an
  adult whose `HavePlayedEvent.Dm_TimeTemple_0065` (way out of the Temple of Time) is false, hidden too while
  `GreatFairyFountain_In`, `MapIconPlayerStop` or `MapIconDeactivateByAreaActor` is true. The flag was false in a save
  where the maps only showed in child dungeons **[game]** (2026-11-24): start flag `world.ADULT_MAP_FLAG`.
- **Way back [game]** (2026-11-25, Longshot, new game, child and adult; the locked rooms of the report not tested):
  Link's AI calls Navi (D-pad right) through the `Summon` command of `Player.sp.action`
  (`_LocalModule_ff99ea2070f1.module`). Both where Navi can be called (`QueryNaviIsNaviFlag`, the module does nothing
  itself) and where it showed "cannot call Navi", it now asks for the event named after the current map (`QueryGetCurrentNormalizedBancName` -> `QueryGetFileName` ->
  `OneShotEventPerformerRequestEventByEventName`, the node the game uses for `NaviTips_Gauntlet_01`). The events are one
  script (`OoTRR_Return`, renamed copy of `WarpEvent`, whose entry points become 12 dungeons + one outside question
  for both ages, see below): question, then `EventReserveBancChange` to the entrance (`StartPos` of the map) or to the starting point.
  RomFS only: every platform. Tested: question in a dungeon and outside, cancel, entrance, starting point of both ages,
  during a fight. Navi's own hints may no longer be heard (the question comes first).
  **Deku Tree [game]** (2026-12-08, Longshot, reported by the player, reproduced): Navi did nothing in the Deku Tree (the
  HUD blinked, no question). `WarpEvent`'s first entry point, `FaroreWind`, never runs from our event row, whatever the
  graph: the Deku Tree (the first map) was given it; with the entry points shifted by one the Deku Tree worked and the
  adult outside maps (then on `FaroreWind`) did not. The other 13 entry points work. So `FaroreWind` is left unused
  (`ModBuilder.UNUSABLE_ENTRY`) and the two outside questions are one script that branches on `EventQueryPlayerIsChild`
  (13 entry points left for 12 dungeons + outside). Validated in game: the Deku Tree, Forest Temple, Dodongo's Cavern and
  both ages outside ask the question; "Stuck? / Starting point" goes to the child (Kokiri Forest) or adult (Temple of
  Time) start. Cause of the entry's failure unknown.
  **Bottom of the Well escape [files]** (2026-12-03): leaving Dead Hand with Navi left
  `SubEvent_GetStormSong` at `step04` (a minigame), including after returning to Goron City; saving and warp songs
  were unavailable in the reported game. The well's room 6 logic advances `BeforeBossRoom` to `step04`, then
  `step04` to `step05` when `BottomOfTheWell_Level_Room_06_Boss_Defeat` is true. Both `BeforeBossRoom` and
  `step04` are minigame steps. Before a chosen Navi return, the return event now checks for either step and moves the
  quest back to `step03`, or to `step05` if the boss was already defeated, without changing the boss defeat flag.
  This also handles a save already outside the well; cancelling does not change it. **Validated in game**
  (2026-12-03, Longshot: a return from Goron City recovered the affected save). Escaping the well directly with
  the fix and cancelling the question remain to be tested in game.
  **Boss Rewards [game]** (2026-11-30, Longshot, test mod, reported working by the player): with the seed's rewards (`ModBuilder.boss_rewards`, patch
  `rewards`), each entry first asks "Boss Rewards / Stuck? / Cancel" (`OoTRR_Return_menu`). Boss Rewards chains plain
  `EventTalk` messages (`OoTRR_Return_reward0..2`, 3 lines each: the 8 bosses and Link's Pocket); Stuck? leads to the
  question above. The in-game menu mod draws its seed in the game, so it keeps the way-back question only.
- **Spirit Temple**: the statue room's west door (room 7 -> 6) opens with the sun switch of the child side only
  (`SpiritTemple_Level_Room_07_SunSwitchOn`) **[game]** (2026-11-24): the Bombchu Chest is child only in the logic.
- **Strength [files]**: the pouch holds `Armor_Child_Gauntlet_Goron`, `Armor_Adult_Gauntlet_Silver`,
  `Armor_Adult_Gauntlet_Gold` (RSDB `ActorInfo.ActorName`); flags `IsGet.Armor_*` (no `IsGet.Item_Gauntlet_*`).
  `CheckActor = Armor_Child_Gauntlet_Goron` matches once the bracelet is owned **[game]** (2026-11-16: Mido chest
  gave the bracelet, then the Lost Woods chest the Golden Gauntlets, strength mixed with a gift). Still a
  hypothesis: the bracelet stays counted after the adult gauntlets (matters only for all-chest seeds). A Longshot
  report: Silver Gauntlets received as adult, with the bracelet owned, appeared in the pouch but did not let Link
  lift silver blocks; the bridge queues `PlayerStatus.LiftGrade = Middle`, but the applied value is unverified. The
  Silver row in `PouchActorInfo` also has `ExpansionAvility=LiftGradeUP`, `LiftableGrade=Middle`,
  `PouchSpecialDeal=Gauntlet`, and an adult equipment actor **[files]**. A file-verified Multiworld test dispatcher
  now routes received Gauntlets through `EventTriggerAddOrRemovePouchContent`; whether it restores lifting and the
  proper equipment still requires an in-game test.
- Bombs require the bag **and** the Goron Bracelet **[game]** (`has_explosives`).
- A chest's "GetEventName" may belong to the item (Kokiri Sword: the sword appears on the back) -> `event: drop` when
  the item changes; or to the location (Dampé, Ruto) -> `keep`.
- `Obj_TBox_A_06` chests: conditional content (`Drop__CheckActor` / `Drop__DropActor_Substitute`).
- **Custom ground items**: copy of `Obj_Heart_Container` (renamed archive) + RSDB rows (`ActorInfo.ActorName` = item
  given, `PouchActorInfo` copied from the item). Works for simple items, songs, Pieces of Heart **[game]**. Model and
  animation copied from the item, inventory parameters (`PouchContentRef`) too.
- **An ocarina given by a ground item is not playable**, even with its inventory parameters **[game]**. Only script
  "gifts" (`PouchSystemActor.EventTriggerAddOrRemovePouchContent`) and chests make it playable. Equipment (bow, boots)
  is not added from the ground either (before copying the inventory parameters; not retested).
- Silent gift at the start: action `EventTriggerAddOrRemovePouchContent` (template: `Dm_Kokiri_0155`,
  `IsGetEvent = 0`) inserted in `OpeningEvent:Opening_Introduction` **[game]**.
- `IsGet.<item>` flags are set when the item is obtained; setting them to true does **not** remove the first-obtain
  animation of consumables **[game]** (decided by the engine).
- **Freestanding hearts, native menu [game]** (2026-11-11): the actor becomes a token `OoTRR_Lnnnn` (copy of the
  original heart, `ActorInfo.ActorName` = the token itself, `PouchActorInfo` copied from the heart). On pickup, the
  "item obtained" sequence looks up `<item>_GetMessage` / `_GetCaption` in `ActorMsg/PouchContent`: **a missing text
  blocks the game** (the heart spins forever); the token's texts are redirected to those of the seed item, then the
  add (`0x110d570`) too.
- **Model of a ground item chosen in game [game]** (2026-11-11): an actor's components (`ModelInfoRef`,
  `AnimationRef`…) are looked up by their path in its SARC archive (`0x32ade0`, path -> file number), not by the
  resource loader `0xa57350`. The token references `Component/ModelInfo/<token>…`; the lookup is redirected to the
  item's `ModelInfo` / `AnimationParam`, copied into the token's archive under their original path. Songs: rupee
  model without animation, they keep the heart's.
- **Item models [files]** (2026-12-07): `ModelInfo` names `ModelProjectName` + `FmdbName`, the file is
  `Model/<project>.<fmdb>.bfres.zs`; its textures are separate files `Tex/<texture>.bntx.zs`, named by the material's
  texture list (no texture inside the BFRES). RESTBL entry of a simple item model: file size + ~20 KB. A new model is
  possible without new engine data: `ootrr/ap_model.py` copies the Claim Check's model and textures under new names
  (Archipelago logo; layout in docs/FORMATS.md). **[game]** 2026-12-07: shown in chests and on the ground.
- Chest rupees `TBox_Rupee_*` do not have these texts (`Obj_Rupee_*` do). Rupees do not go through the inventory:
  adding them has no effect, money is the integer `PlayerStatus.CurrentRupee` **[game]**.
- Inventory: binary block of the save, no per-item flags (except `PouchData.<item>.StockNum`).
- Useful values: `PlayerStatus.MaxLife` (quarter hearts, 12 = 3 hearts), `PlayerStatus.Life`,
  `PouchData.Item_Token_Gold.StockNum` (Gold Skulltula tokens).

- Inventory add (`0x110d570`): chests give with reason 7 (event), like scenes (seen in the log): name + reason are
  not enough to know where an item comes from.
- Bombs (`Item_BombBundle_*`) obtained without a bag: the game gives the bomb bag (reported in game). Replacing the
  name in the inventory add (`0x110d570`) is not enough: the bag still arrives (observed, sword chest). Native menu:
  the chest receives a blue rupee at the source if there is no `IsGet.Item_BombBag_*` **[files]** (to test).
  The game adds the bag through RSDB `PouchActorInfo` (`Item_Bomb` / `Item_Bombchu`: `SmallBagActor` =
  `Item_BombBag_Small`). PC-built mod (2026-11-29, reported in game: a chest's 5 bombs gave the bag): every chest
  holding bombs or bombchus becomes an `Obj_TBox_A_06` "`Item_Bomb` in the pouch? the bombs : a blue rupee"
  (`patch.bomb_chest`); the pouch only counts the biggest bag, so the bag itself cannot be the test, and with a bag
  but no bomb left the chest gives the rupee **[files]**. Ground items and NPC gifts are not covered.
- **Bag in use [files]**: String64 GameData `CurrentExpansionActor_<MaxNumGameData>` (PouchActorInfo
  `MaxNumGameData`: `Bomb`, `Arrow`, `DekuSeed`, `DekuNut`, `DekuStick`, `Rupee`) holds the bare actor name of the
  current bag (`Item_BombBag_Medium`, `Item_Wallet_Small`... in a save; name format `CurrentExpansionActor_%s` in
  main). It sets the maximum: a bag given by IsGet / StockNum writes alone has maximum 0 (white count, emptied by
  the first use, multiworld 2026-12-07). The bow and slingshot have no bag of their own (no `MaxNumGameData`).
- Large Magic Jar (`Tbox_MagicJar_Large`, Shadow Temple chest; PouchActorInfo `MPRecover` 120, `NotPushToPouch`):
  placed elsewhere, it gave the magic meter to a Link without magic (reported 2026-12-07). It joins the pool as a
  green rupee (`world.MAGIC_JAR`, native `kMagicJar`).
- Horseback archery (`Minigame_HorsebackArchery:Ready_Npc_Gerudo_008_Talk`, events 135 and 142) asks for
  `Get_Epona_IsCompleted_Exp` (Ingo's race) before offering the game. Epona is owned from the start, so both read
  `OoTRR_EponaOwned_Exp` (always true, `world.HBA_STRINGS`) **[files, to validate in game]**.
- Kokiri Sword chest: `GetEventName = Get_StoneOfForest_GetSword` -> `Dm_Kokiri_0063` puts a sword in Link's hand
  (`EventTriggerPlayerRequestCreateDynamicEquipmentNoRelationPouch`) even if the chest contained something else; the
  sword disappears on reload (reported in game, native menu: removing `GetEventName` at the source is not enough).
  Guard added: the scene only plays if `IsGet.Weapon_Sword_Kokiri` **[files]** (to test).
- **Rows added to PouchActorInfo must sort after the vanilla ones [game]** (Longshot v3.2.0, 2026-12-05). The table is
  sorted by row name and the game seems to index per-row state by position: the multiworld mod's 48 placeholder rows
  (`OoTRR_MW_A<rank>`, which sort before `Weapon_Range_Bow`) moved the bow's index from 385 to 433 and the Items tab
  then showed an **Ice Arrow** (real name and description) under the bow as soon as the bow was in the pouch, with
  `IsGet.Item_Arrow_Ice` false and `PouchData.Item_Arrow_Ice.StockNum` 0. Bisected on a new game with the bow given by
  the bridge: no mod, none; mod without RSDB, none; without PouchActorInfo, none; without the 48 MW rows, none; first 24
  rows, none; first 36, shown; all 48 renamed `ZZZ_...` so they sort last, none; the 4 `Obj_OoTRR_Pickup_*` rows alone, none.
  Fix: `multiworld.remote_actor` names the rows `ZZ_OoTRR_MW_A<rank>`, checked in game (no Ice Arrow with the rebuilt mod).
  Any new row of a table the Items tab reads should sort after `Weapon_Sword_Master`.
- **Ice Arrows lost as child [game]** (2026-11-13): Ice Arrows from a chest (Graveyard shield grave, no bow) as
  child, with nothing else to put on the item buttons: the game equips the bow with Ice Arrows by itself, then the
  arrows are missing from the Items tab, child and adult, although `IsGet.Item_Arrow_Ice` is set in the save. Same
  chest with Deku Sticks and Nuts from the start (`start_with_consumables`): the arrows are in the inventory. Fire
  Arrows obtained as adult were fine. Not yet known: whether Fire / Light Arrows or the Bow are lost the same way as
  child, and why Mido's chests (test 13) did not lose them. Tools: `testmod --test 13|14`.
- Reading a GameData boolean (non-struct): `0x3744460` (manager, bool*, hash, index >= 0), function of the
  `SeqQueryGetNonStructGameDataBool` node **[files]**.

## Dungeon entrances (2026-11-30)

- **[game]** (reported by the player, Longshot, test mod with `logic=none` and two forced swaps): Deku Tree <->
  Dodongo's Cavern as child, Forest <-> Fire Temple as adult; the requested checks (entering, leaving, Navi's
  "Dungeon entrance") all worked. The other doors have not been tried.
- **[files]** Every dungeon door is a map actor `FieldAndDungeonEntranceEventRequestActor`, both ways. Its `Dynamic` values give
  the destination: `NextBancParamNameAdult` / `Child` (map), `NextStartPosName`, `NextEventName` (arrival event), on
  the way in `InitEventName` / `InitEventFlag` (first visit), on some ways out `IsAlternativeGameDataBool` (well ->
  Kakariko) and `AddEventFlag` / `AddEventName` (Gerudo Training Ground). `FirstEventName` is the way of leaving
  (Jabu's swallow, the swim into the Water Temple) and stays with the actor. Redirecting a door = rewriting these
  values (`data/entrances.json`, `ootrr/entrances.py`).
- Extra doors: the Spirit Temple's hands (two each way, their chests are on the statue) and the Ice Cavern's back door.
- Not touched, still to check in game: blue warps (`Dm_SY_BancChange_EscapeDungeon`, `ChangeBancBeforehandAnchor` in the
  dungeon maps), the arrival events when reached from another place, the map icons (`MapIconEntranceAnchor`).
- **[files]** Adult Kokiri Forest closes the Deku Tree's mouth with `Land_Kokiri_RockMossy_A_01` x2 and
  `Land_Kokiri_FieldProp_A_32` x3 (`adult_blockers` in `data/entrances.json`), actors the child map does not have there.
  They are `Bakeable` and listed in `Phive/StaticCompoundBody/KokiriForest/KokiriForest_Adult_X2_Z1` (hash +
  SRTHash). Deleted from the map, they are gone **[game]** (2026-11-30); their mouth then stayed shut by the tree.
- Deku Tree mouth **[files]**: `Land_Kokiri_DekuTree_A_04` (beard model, `ActorLogicDekuTree`) plays `Open_Close` when
  the saved Bool named by its `NpcKokiriDekuTreeParam` is true: `OpendMouth_Child` for child Link
  (`KokiriForest_Meet_DekuTree_OpenDekuTreeMouth`), `OpendMouth_Adult` for adult Link, not set by the game (empty =
  shut). `A_07` (child map) and `A_08` (adult map) have no model, only the mouth's collision and air wall.
- **Baked collision [game]** (2026-11-30): with the rocks deleted, `A_08` changed to `A_07` and the mouth open, an
  invisible wall stayed. The static compound of the cell holds their shapes (`formats/bphsc.py`, FORMATS.md): 1
  instance per rock, 2 for `A_08` (which is not `Bakeable`); changing the map does not change them. The mod moves those
  instances 10 km down: adult Link then goes in through the Deku Tree **[game]** (2026-11-30, Longshot, reported by
  the player).
- Logic: a dungeon's chest rules take its original door for granted (age, Goron Tunic, Iron Boots...), so a moved
  dungeon keeps those requirements (`inside`) on top of the new door's (`door`).

## Ocarinas

- Saria (`Dm_Kokiri_0155`, called by `Goto_HyruleCastle:KokiriForest_ArriveLostWood`) and the moat
  (`Dm_MelodyGet_Time`, after `DoorOfTime:DoorOfTime_GetOcarinaOfTime`) name the ocarina 4 times: inventory action,
  `GetPouchContent:DisplayGetByActorName`, ZeldaNotes and an actor of the scene.
- Saria's scene is no longer skipped (the Fairy Ocarina is no longer given at the start). `shuffle_ocarinas`: native
  menu = the scenes give the location's token (copy of the ocarina), the module gives the seed item; progressive
  ocarinas (the second one obtained is the Ocarina of Time); double gift at the moat (direct gift + scene) ignored
  **[files]** (to test in game).
- Longshot multiworld report: a received ocarina appeared in the pouch but was not assigned to a D-pad button, even
  after saving and reloading. The vanilla Ocarina of Time event calls
  `PouchSystemActor.EventTriggerAddOrRemovePouchContent`; the shared `GetPouchContent` flow uses the same action with
  `IsEquipDIrect=False` **[files]**. No separate D-pad assignment action was found in that flow, and the assignment
  state has not been identified. A file-verified Multiworld test dispatcher now routes received ocarinas through the
  same native action; D-pad assignment remains to be tested in game. The action now runs at the start of the way
  back's event (call Navi), after requests from Link's root AI and walk module failed (docs/MULTIWORLD.md): the
  received Fairy Ocarina is then on the D-pad **[game]** (Longshot, 2026-11-30).
- An ocarina received through GameData writes only (`IsGet.Item_Ocarina_Fairy` + `PouchData...StockNum`) is in the
  inventory but cannot be equipped **[game]** (Longshot, 2026-11-30).

## Pierre the scarecrow (Scarecrow's Song) **[files]** (2026-11-29; `free_scarecrow` **[game]**)

- Each of the 16 spots has an `Npc_Pierre_CallOcarina` (instance `SCARECROW_<AREA>_0N`, present while
  `Appear_SCARECROW_<AREA>_0N`) and one or more `AreaCanCallPierre` (present while that flag is false). The area's AI
  (`OneShotSetContactAreaCanCallPierre` / `Reset...`) records which spot Link stands in. The flags are saved like
  `IsGet.*` (ResetTypeValue 8); `AppearPierre_ByScarecrowSong:AppearPierre_FlagReset` clears all 16 before a new spot is
  set, so Pierre stands at one spot at a time. The marker `Obj_ScarecrowMarker_B_00` (module
  `AppearPierre_Prefab_a308`) only shows near a call area. Song learnt: `IsGet.Item_Melody_ScarecrowSong`.
- Calling him: taking out the ocarina runs `Dm_SY_Ocarina:EntryPoint0` -> `PlayOcarinaFree`. After the song,
  `PlayAuto` asks `EventQueryMelodyTypeForNormal` (12 = Scarecrow's Song), then
  `GameSystemActor.EventQueryCheckContactAreaCanCallPierre` (0 = in no call area, 1 to 16 = the spot), waits 80
  frames and calls `AppearPierreEventTransition`, which asks the same question and plays the spot's
  `AppearPierre_*` event (sets the flag, Pierre's balloon, camera).
- **`free_scarecrow`** (`ModBuilder._free_scarecrow`): the same question is inserted at the start of `EntryPoint0`;
  in a call area it jumps straight to `AppearPierreEventTransition` (event 134), otherwise free play as usual.
  **[game]** (2026-11-29, test mod, adult at Lake Hylia, spot `LAKE_HYLIA_01`): Pierre appeared when the ocarina was
  taken out; the other 15 spots not tried. The logic never asks for the Scarecrow's Song (no
  rule names it), with or without the setting.

## Songs

- **Sheik's Prelude of Light (Temple of Time, adult)**: the area in front of the pedestal (`Market_Adult_Static`,
  `Area` 3406708549665898725, module `Market_Adult_Prefab_edc2`) requests `AllSage:Market_Adult_Field_GetLightPrelude`
  (scene `Dm_MelodyGet_Shine`) when Link is inside **and** `SageOfForest_IsCompleted_Exp`; Sheik
  (`Npc_Hylia_Sheik_Adult`, module `_7f43`) and the area disappear once `Market_Adult_GetLightPrelude` is true.
  `SageOfForest` only reaches `Complete` at the very end of the Forest Temple blue warp
  (`Dm_SY_BancChange_EscapeDungeon:ForestTemple_SageOfForest_EscapeFromTempleOutSide`, step 4, after Navi's talk in
  Kokiri Forest): owning the medallion does not count. With shuffled rewards, a Forest Medallion from another boss
  brought no Sheik (reported 2026-11-25). The module now reads `OoTRR_HasForestMedallion_Exp` (`IsGet.Item_Medal_Forest`
  only), `world.PRELUDE_*` **[files]** (to test in game). The way back to childhood
  (`Market_Adult_Prefab_89da`) still needs the quest: logic event `Forest_Temple_Clear` (Phantom Ganon), not the
  medallion (`search.RETURN_TO_CHILD`, helper `child_access`).
- **Light Arrow cutscene (Temple of Time, adult)**: `Market_Adult_Prefab_c668` originally checked
  `AllSage:Step02`. The runtime graph now replaces that check with `OoTRR_HasShadowSpiritMedallions_Exp`
  (`IsGet.Item_Medal_Shadow` AND `IsGet.Item_Medal_Spirit`) and keeps a guard against replaying
  `Dm_TimeTemple_0130` **[files]** (to test in game).
- **Nocturne of Shadow (Kakariko, adult)** **[game]** (2026-11-29, Longshot, three medallions given by hand, entering
  from Hyrule Field: Nocturne received, Link free). The entrances of Kakariko (`FieldAndDungeonEntranceEventRequestActor`
  in Hyrule Field, Death Mountain Trail and the Graveyard, child and adult maps, `world.KAKARIKO_ENTRANCES`) play
  `AddEventName` instead of their arrival event while `AddEventFlag` is true. The game's values: `KakarikoVillage_Arrive`
  (the burning village `Dm_Kakariko_0030` + `Dm_Kakariko_0040`, then a map change whose boot event is
  `Dm_SY_BancChangeArrive:KakarikoVillage_MelodyGet_Shadow`) while `SageOfShadow_BurningEventShouldPlayed` (adult AND
  `SageOfForest/Fire/Water_IsCompleted_Exp` AND NOT `Dm_Kakariko_0030` played), i.e. only once the three temples are
  finished: with the medallions alone Sheik never came. They now play `KakarikoVillage_MelodyGet_Shadow` itself while
  `OoTRR_CanGetNocturne_Exp` (the three medallions, adult, Nocturne's scene not played); the burning village no longer
  plays. Tried first and dropped: a gate in the arrival entries (`Dm_SY_BancChangeArrive_KakarikoVillage_01/02`)
  calling Nocturne's entry as a sub-flow crashed (the inserted local sub-flow call had a null script name, see
  Formats pitfalls), then froze Link (even on a bare pouch add), and a copy of the game's map change (step 324) in the
  arrival stayed reserved, Link frozen. The logic (`Sheik in Kakariko`) now asks for the three medallions (was the
  three temples), and `Sheik at Temple` for the Forest Medallion (was `Forest_Temple_Clear`), as the in-game gates.
- **Sheik in Crater (Fire Bolero)**: the location is adult-only (`is_adult`). The game's own trigger is module
  `DeathMountainCrater_Adult_Prefab_e63c`: the area `Area_c294` exists while `Dm_MelodyGet_Fire` has not played AND
  the `SageOfFire` quest is before `EnterTemple`; Link walking in makes `EventRequestActor_0220` (hash
  13416397632384752550) request `SageOfFire:SageOfFire_MelodyGetFire` as a standalone event, and the end of that
  event sets the quest to `EnterTemple`. `world.CRATER_SHEIK_LOGIC_GRAPH_EDITS` replaces the step check with
  `OoTRR_CanGetFireBolero_Exp` (adult, scene not played) and points the step set to a missing step, so the quest stays
  at `StopDaruniaJr` for the rolling Goron. Sheik's scene plays and gives the song **[game]** (2026-11-26). Calling the scene from the arrival flows
  (`Dm_SY_BancChangeArrive`, 2026-11-26) did not work: as a sub-flow (`SageOfFire_MelodyGetFire` starts a player
  event while the arrival flow already runs one) it froze the game, and the gate in `DeathMountainCrater_Arrive`
  sat behind Navi's tunic remark, so later arrivals never reached it. No Fire Temple-clear requirement is added.

- The 12 songs are given by the common script `Dm_SY_Ocarina` (called by the `Dm_MelodyGet_*` scenes): a query
  `EventQueryMelodyTypeForNormal` (melody of the scene) leads to one inventory action per song. The Lullaby's name is
  also used there for `EventQueryCheckIsGet` (free ocarina play): only the gift action is copied with the other item
  (`ModBuilder.song_gives`), the original one is skipped **[files]**.
- `shuffle_songs`: vanilla, shuffle (permutation between song locations, like boss rewards), random (song locations
  in the pool). Native menu: each gift becomes its location's token; the Song of Time is also given directly at the
  moat (duplicate ignored). Only the seed's song is given **[game]** (2026-11-12); the scene's lesson still plays the
  original song.
- Learning a song does not need an ocarina, except the Song of Storms (windmill) and Epona's Song (Malon) **[game]**
  (2026-11-24). The logic matches: only `Song from Windmill` and `Song from Malon` ask for `Ocarina`; playing a song
  (`can_play`) always does.
- Each of the 12 song scenes (`Dm_MelodyGet_*`, Sun's Song: `Dm_MelodyGet_Sun_03`) **also** gives its own song:
  `GetPouchContent:GetPouchContentByActorName` (get window + a real `EventTriggerAddOrRemovePouchContent`). In
  vanilla the double gift is invisible; with shuffled songs the PC-built mod gave the original song on top of the
  seed's one (seen at Malon: Serenade + Epona's Song). The native module blocks that add; the PC mod retargets the
  call to `GetPouchContent:DisplayGetByActorName` (window only) naming the seed's item
  (`ModBuilder.song_scene_display`) **[files]** (to test in game).

- **`fast_songs`** (2026-11-28): the parent script's `EventTransition` of each song scene is replaced
  (`ModBuilder._fast_songs`) with a fade-in when `FadeInTypeEventEnd` != 2, a bare pouch add of the seed's item
  (`PouchSystemActor.EventTriggerAddOrRemovePouchContent`, no get window), then `HavePlayedEvent.<scene>` and the
  scene's own flags read elsewhere. **[game]** (Longshot, plando `output/plando/fast_songs.json`): Saria gave a Piece of
  Heart and Sheik in the meadow Saria's Song, Link free after both; Nocturne (Kakariko) and Requiem too (2026-11-29). Parents: Saria `SacredForestMeadow` 0 (a fade-out
  runs just before), Minuet `SageOfForest` 3, Bolero `SageOfFire` 26, Serenade `SageOfWater` 273 / 275, Nocturne
  `Dm_SY_BancChangeArrive` 308, Prelude `AllSage` 17, Storms `Npc_Hylia_009_Adult` 55 (after
  `Dm_SY_Ocarina:PlayOcarinaFree` and the man's talk), Epona `SubEvent_GetEponaSong` 0 (others **[files]**).
  Navi says the item **[game]** (2026-11-29): right after the gift, `Npc_Navi.EventNaviRequestBallonMessage {Index}`
  (template `DisplayShop` step 415) asks for one of the mod's balloons ("You got X!", built as the multiworld ones,
  numbered from the bottom of the free numbers, `ModBuilder._fast_balloons`); Link keeps control.
  Pitfalls met, all in these area-requested events **[game]**:
  - **Flags last.** Set first, `HavePlayedEvent.<scene>` deleted the event's own requester (module `_bbc3`: the
    `EventRequestActor` exists while the scene has not played) and switched Saria's schedule: the event froze.
  - **No get window.** Every gift with a window froze Link: `Dm_SY_GetInEvent:GetInEvent_NotTurn_NotNpc` (Skull
    Kid's, item held up), `GetPouchContent:GetPouchContentByActorName` (the song scenes' own) and GetPouchContent's
    steps inline. Probe flags put the freeze inside `GetPouchContent:OpenGetWindow` (`EventCloseMessageDialog`,
    `SystemTextNPC.EventTalk`), with or without the fade-out before it, also with `GetPouchContent` added to the
    event's RSDB `GameAnalyzedEventInfo.SubFlowList` (it is read at boot anyway, `HOS_FS_TRACE`) and with
    `SystemTextNPC` / `EventCamera` / `Npc_Navi` declared. Cause unknown.
  - **No call to another script.** `AllSage:MeetSheik_And_Gone` called from Sheik's event crashed the game (`FATAL:
    indirect call to an address with no function`, as the pickup script's `GetPouchContent` call above). Its two
    steps are written inline (`AllSage_AwakeSage_Fire_Or_Forest` -> `AllSage_MeetSheik_And_Gone`).
  Scene side effects kept: `AllSage_MeetSheik_And_Gone` (Sheik scenes), `Market_Adult_GetLightPrelude` (Sheik and his
  area go), the windmill's `Npc_Hylia_009_Adult_IsStormSongPlayed` and `..._OcarinaStormSong_PlayedFront`,
  `Forbid_MelodyGet_Epona`. Not kept: `AllSage_MeetSheikCount` + 1 (lines of the skipped Sheik scenes), Bolero's
  `IsGet.Item_Melody_FireBolero`, the windmill's `IsHighSpeed` / `After_GetStormSong` (talk, slowdown, quest step02),
  `SageOfWater:Dm_MelodyGet_WaterAfter` (Navi's talk); Prelude and Requiem may chain into the light-arrow scenes
  (`AllSage:MelodyOfShine` / `MelodyOfSpirit_*`, left to the Temple of Time trigger). The Song of Time's scene also
  gives the Ocarina of Time: not handled yet.
  **Requiem [game]** (2026-11-29, Requiem received, Link free): no script plays its scene; a map actor
  (`Banc/DesertColossus/*_Static`, `EventRequestActor` 5908239113959309063 / 6553787065434503832, module
  `DesertColossus_Common_665d`, which sets `SageOfSpirit` to Step05 when the event ends) requests the timeline
  `Dm_MelodyGet_Spilit` itself. It now requests `OoTRR_FastRequiem` (`world.REQUIEM_REQUESTS`), a new EventSetting /
  GameAnalyzedEventInfo row built exactly as the Navi way back (`ModBuilder._fast_requiem`): rows copied from
  `NaviTips_Gauntlet_00` unchanged but the flowchart, entry `Stop` of a renamed copy of `WarpEvent` (participate, pouch
  add, flags). Not run at all (probe flags): a copy of `Market_Child_Field_ChildToAdult` (entry named after the
  script); the scene's own timeline row turned into a flowchart event (event began, Link held, nothing ran); the
  `WarpEvent` copy on entry `FaroreWind` with the row's `SubFlowList` emptied. Which of the last two changes mattered
  is not known.
  **Pitfall [files + game]**: `insert_flow` wrote a null script-name pointer for a local sub-flow call; the game's own
  local calls name the empty string, and the null one crashed the game (Kakariko arrival, `CRASH ... read
  0x100000000000`). Fixed in `formats/evfl.py`. The Kakariko arrival events
  that once called Nocturne's entry are no longer touched (see Nocturne of Shadow).

## Gifts (minigames, Great Fairies…) **[files]**

- These items do **not** go through `EventTriggerAddOrRemovePouchContent`: the scripts name them in a text parameter
  of a sub-flow. Two mechanisms: `NpcCommon:NpcCommon_HandOver_NpcToPlayer_NoDisplay` (parameter `ReveiveItem`;
  shooting galleries `MiniGame_HitTarget`, bowling, fishing, Anju `Minigame_CatchCucco`) and
  `Dm_SY_GetInEvent:GetInEvent_*` (parameter `ActorName`; Great Fairies `Dm_FairyFountain_*`, Darunia
  `Dm_Goron_0030`, Gerudo card `Dm_Gerudo_0025`, `Dm_LostWood_0040`, horseback archery, diving, Light Arrows
  `Dm_TimeTemple_0130`, man on the roof `Npc_Hylia_001_Adult`, Dampé's tour `Npc_Hylia_Dampe_001`). The bag / quiver
  given depends on what Link owns (condition `EventQueryIsExistInPouch` on the medium level): one variant per item,
  listed in `data/gifts.json` (flow, event number, parameter, original text).
- `evfl.replace_event_strings` only changes these precise events: the string "Item_BulletBag_Medium" is **shared**
  with the `IsExistInPouch` condition (single pointer), `replace_strings` would break it.
- **An ocarina cannot be named as the actor of a scene gift [game]** (Longshot v3.2.0, 2026-12-01, `LW Target in Woods`,
  `Dm_LostWood_0040`): `Dm_SY_GetInEvent:GetInEvent_NotLookatObjectTurnOff {ActorName: Item_Ocarina_Fairy}` crashed the
  game before the item showed (read of `[x0+0x270]` with `x0` = 0, in the "ShowItem" handler: the item display could
  not be created because the scene only loads its own item actors, here the two bullet bags). Naming a bag instead
  gave the bag as well. Now (`ModBuilder._progressive_gift`, ocarina steps): the copies name `TBox_Rupee_Green` (no
  actor needed, gives nothing; the script already does it when the wallet is full), the ocarina is added by the pouch
  action (as Saria's scene). A balloon asked for in this cutscene (`EventNaviRequestBallonMessage`) was never shown
  **[game]**, so the scene's own get display is skipped (silent pouch add) and Navi says "You got X!" in a balloon after
  the scene. The gift sets the saved Int `OoTRR.GiftBalloon` to a code of its item. **Scenes played by another script's
  `EventTransition`** (`ModBuilder.GIFT_PARENTS`: Lost Woods target, Great Fairies, Goron Ruby, Spirit, Time Temple
  scenes): the parent script asks for the balloon right after the transition (Int branch, then the Int is cleared)
  **[game]** (Lost Woods target, 2026-12-04: Navi spoke; the others not tested yet). **Other gifts** (NPC and minigame
  scripts): neither Navi's balloon (with the camera sent back to Link) nor `Npc_Navi.EventTalk` works there **[game]**
  (Skull Mask Deku theater, Longshot 2026-12-04: no text, the Int stayed set, the script stopped at the Navi action:
  Navi is not one of the event's actors). The same Int branch is put before each last step of the script
  (`evfl.tail_ends`, which follows a fork's join; a join that ends the script makes the end of the branch before it the
  end), or right after the gift if it is the last step, with a plain `SystemTextNPC.EventTalk` box "You got X!" (text
  of the item's NaviChat balloon), after an `EventWait` of 3 frames: the Int write goes through the game's queue and
  a question asked in the same frame read the old value (Int left at 2, no text) **[game]** (Skull Mask Deku theater,
  2026-12-04; the other NPC and minigame gifts not tested yet). If the end cannot be told (a switch case that ends the script), the old
  rupee display is kept with the same box (no gift is in that case now).
- The HC Great Fairy flow (`Dm_FairyFountain_Power`) calls `ActionGuide:OpenActionGuideSceenForce` after the reward, for the magic guide. If that
  reward is shuffled away from `Item_FairyBless_MP`, the mod skips the stale guide call **[files]** (not validated in game).
- **Great Fairies need Din's Fire in the vanilla game [files]** (reported by players 2026-11-30): after Zelda's Lullaby,
  `TriForcePoint` asks which fairy it is (`EventQueryFairyFountainSelectSpecialAbility`); all but Din's then test
  `IsGet.Item_DinFire` (event 3), else Navi only talks. Event 3 now reads `UI_IsFinishChallengeMenuOpenEvent` (true
  from the start; `world.GREAT_FAIRY_*`). **Not validated in game yet.**
  - The fountain flows tell "reward taken" (free magic refill, `RecoverSequence`) from "visited, no reward" by the
    vanilla reward (`IsGet.<item>`, event 4; Din: event 21, once `GreatFairy_MeetFirst` is set), so owning that item from
    another check hid the fountain's check (reported 2026-12-10), and a shuffled reward left the fountain repeatable.
    The test now reads our own saved flag `OoTRR.Given.Fairy.<Name>` (`world.FAIRY_GIVEN`), set at the start of the
    reward demo (the entry named like the flow; `ModBuilder._given_flag`, as Dampé's). **[files]** (flows re-read with
    `tools.events`; **validated in game** 2026-12-10). `HavePlayedEvent.Dm_FairyFountain_*` is a "visited" marker, not usable.
    The fountains also ask for rupees (Din 25, Power 50, Frore 100, Wisdom 200, Nayru 300, Courage 500), which the
    logic ignores. The messages read the saved Ints `GreatFairy_Price1`..`6` (their defaults, Din = 1); the scripts test
    and pay with literals (`EventQueryHasRuppe` and the `Dm_FairyFountain_Din:Pay` call's `Value`). Setting
    `cheap_great_fairies` sets all six Ints to 25 and rewrites those literals (`world.FAIRY_PRICE_EVENTS`) **[files + game]** (2026-12-10).
- **Darunia's Joy after Dodongo's Cavern [files + game]** (2026-11-27): Darunia hears the ocarina once `Dm_Goron_0020` has
  played (`ReplaceEventParam` of `Npc_Goron_Darunia_Child`, `GoronCity_CanDaruniaNotHearOcarina`); the RSDB
  EventSetting `Meet_Darunia_PlayOcarina` always runs `Get_StoneOfFire:Get_StoneOfFire_PlayOcarina`. After Saria's Song
  and the dance (`Dm_Goron_0025`), event 16 plays the reward scene `Dm_Goron_0030` only while
  `Get_StoneOfFire_IsAfter_SariaMelodyPlay_Exp` is false; otherwise Darunia only talks. Clearing Dodongo's Cavern first
  moves the quest past that step, so the check was lost (seen in game). Event 16 now reads `OoTRR_DaruniaJoyDone_Exp`
  (`HavePlayedEvent.Dm_Goron_0030`), and the end of the scene (`C11`, event 164: step `DodongoCavernOpne`) is skipped
  when the quest is already past it (`world.DARUNIA_JOY_*`). `Dm_Goron_0030`'s entries `C01`..`C11` are the parts of a
  single scene (EntryPoint0 plays them in a row): `C10` gives the item, `C11` is the ending, not a post-clear entry.
  **Validated in game** (2026-11-27: Darunia's Joy after clearing Dodongo's Cavern).
- With the native menu, each location gives the token `OoTRR_Lnnnn` (copy of the original item) and the `PouchAdd`
  hook gives the seed item, as for ocarinas; setting `shuffle_gifts`, "Gifts" row (page 3). Without the menu, the
  placed item's name directly replaces the text. **Not fully validated in game yet.**
- Adult Anju (`Npc_Hylia_049_Adult`, event 223, `ReveiveItem` = `Item_PocketEgg`): location "Kak Anju as Adult". After
  the gift the script moves the quest `SubEvent_GetSwordBigGoron` to `StartSubEvent` whatever item was given; the
  rest of the Biggoron trade quest (Cojiro at event 194, etc.) stays vanilla.
- Biggoron (`Npc_Goron_Biggoron_Adult`, entry `SubEvent_GetSwordBigGoron_Step11`, event 95 = sub-sequence
  `Dm_SY_GetInEvent:GetInEventItemSwordBiggoron`, `ActorName` = `Item_Sword_Biggoron`): location "DMT Biggoron".
  Every path after the Claim Check is shown (Talk_301 / Talk_312, removal of `Weapon_Sword_Giant` or
  `Weapon_Sword_BrokenGiant` if Link has one) reaches this event; then the quest step `Complete`. Saved flag
  `IsGet.Weapon_Sword_Biggoron`; PouchActorInfo: `PouchTabCategory` Equipment (so not a ground item).
  `adult_trade_sequence`: the logic follows the vanilla quest through events `Trade_*` (Kakariko: Cojiro once Talon
  is woken with the hatched egg, Granny's Odd Potion; Lost Woods: Grog, Fado; Gerudo Fortress side: carpenter boss;
  summit: Prescription; Zora's Domain: Eyeball Frog, King Zora thawed with Blue Fire; Lake Hylia lab: Eyedrops).
  Timers (Odd Potion, Eyedrops) are not modelled. Off: the location has `no_progression` (`trade: true`) and
  `Item_PocketEgg` gives no logic item. **Verified in the files, not validated in game** (an item other than the
  sword given by `GetInEventItemSwordBiggoron`, and a Pocket Egg found elsewhere than at Anju's).
- Not done: Zelda's letter (`Dm_HrlCastle_0050`, interferes with `skip_child_zelda`), the Ghost Shop's 1000-point
  "golden reward", bowling 2nd prize, horseback archery 1000 points and other Pieces of Heart: mechanism not found
  yet.

### Bottles **[files]** (2026-11-14, not validated in game)

The five bottles that exist in the game files (scan of every `Event/EventFlow` script for `Bottle` / `Letter` /
`Poe`) are all locations shuffled with `shuffle_gifts`:

| Location | Giver | Mechanism |
|---|---|---|
| `Kak Anju as Child` | Anju, cuccos (`Minigame_CatchCucco` 124) | `HandOver_NpcToPlayer_NoDisplay`, `ReveiveItem` = `Item_Bottle` |
| `LLR Talons Chickens` | Talon, child (`Minigame_FindOutCucco` 262) | same, `Item_Bottle_Milk`. First win only (`IsClear_Minigame_FindOutCucco` false); later wins refill an empty bottle (event 190, `NpcCommon_HandOver_NpcToPlayer_EmptyBottle`), left alone |
| `Market Potion Shop Bottle` | child potion shop keeper (`Npc_Hylia_020_Shop_Child` 162), remake addition: "bottle tutorial" on first talk (`Market_Item_Bottle_TutorialEvent`, then catch a bug) | `GetInEvent_NotTurn_FixedCamera_WarpLink`, `ActorName` = `Item_Bottle` |
| `Market 5 Big Poes` | Ghost Shop (`Npc_Hylia_048_BottleShop` 319, adult market) | `GetInEvent_Poeshop`, `ActorName` = `Item_Bottle`. 100 points (`GhostShop_CouponNum`) per Big Poe, the bottle comes with the sale that reaches 500 (10 `Enemy_Poe_Big` in `HyruleField_Adult_Static`). Rule copied from OoT (Epona, bow, bottle), not checked in game |
| `LH Underwater Item` | Ruto's letter on the lake floor: ground actor `Obj_Bottle_Letter` (hash 474136620438465634, `HyruleField_Child_Static`) | `pickup: "item"` like the Fire Arrows (the actor's type is changed) |

- Ruto's letter quest step: `Dm_SY_Get` (generic "get item" flow) calls `Get_StoneOfWater:StoneOfWater_GetRutoletter`
  (sets `Get_StoneOfWater_GetRutoLetter`, Step05_01) when the obtained actor has the tag `LetterBottle`, which both
  `Obj_Bottle_Letter` and `Item_Bottle_Letter` carry (RSDB `Tag`). So the letter given from elsewhere should still
  advance the quest, *if* that gift goes through `Dm_SY_Get` (unknown for chests and NPC gifts).
- The Longshot multiworld bridge bypasses `Dm_SY_Get`; it therefore also writes the `Get_StoneOfWater` challenge Enum
  to `Step05_01` when it gives the letter, unless the letter has already been read or Jabu-Jabu has been fed. Verified
  against the RomFS Enum and by unit tests; not yet validated in game.
- **Potion shop bug tutorial softlock** **[game]** (2026-11-21, Longshot, PC-built mod: with a Piece of Heart as the
  gift and no bottle, the door opens after the gift; native menu mod not tested):
  after the gift, `Item_Bottle_TutorialEvent_Talk` sets `Market_Item_Bottle_TutorialEvent_Started` (19) and
  starts the challenge `Market_Item_Bottle_TutorialEvent`, step `Playing` (50, `IsMiniGame`; its `GameSafetySetting`
  is a no-escape area `NoEscapeArea_Market_Item_Bottle_TutorialEvent` / `StartPos_..._TutorialEvent`). The door's AI
  module (`Logic/Obj_Door_ShopMedicine_9089`) only opens from inside once `Market_Item_Bottle_TutorialEvent_Cleared`
  is set (the door talk is `CheckRestrictedDoor`: Started and not Cleared -> "catch the bug" line), and only
  catching the bug in a bottle sets it (`Item_Bottle_TutorialEvent_Animal_Insect_GetEvent`, which also gives a Red
  Potion in that bottle). With the gift shuffled, Link may have no bottle: stuck inside. Fix
  (`ModBuilder._skip_bottle_tutorial`, whenever the gift is edited, so also in the native menu mod): the `Playing`
  step is replaced with a copy of step 19 that sets `..._Cleared`, then the script ends. The minigame never starts
  and the free Red Potion of the tutorial is lost (not a location).
  **Later bug [game + files]** (2026-11-29): the bug (`Animal_Insect` `Item_Bottle_TutorialEvent`, logic module
  `Market_Child_Prefab_f039`: present while `..._Started` and not `..._Insect_Delete`) can still be bottled, but the
  shopkeeper's scene (`Item_Bottle_TutorialEvent_Animal_Insect_GetEvent`: Red Potion, `Insect_Delete`) only plays while
  the challenge is `Playing`: caught later, nothing happened. Now the `Playing` step only gives way to `..._Cleared`
  without an empty bottle (`PouchSystemActor.EventQueryIsAnyBottleEmpty`, 0 = yes, as in the Deku Scrubs' script),
  and a later talk (`Item_Bottle_TutorialEvent_Talk`, `..._Started` true) with the bug still there and an empty
  bottle starts the minigame before his line **[files]**, not yet validated in game.
  **[game]** (2026-11-29): caught later, he still panicked. Once `..._Cleared` is set he talks through his shop entry
  (`Talk`), and his scene needs `..._Cleared` false (BoolExp `Market_Item_Bottle_TutorialEvent_Before_Clear` =
  not Cleared AND an Enum at NotReady; his `NpcReactionParam` shows the panic lines while it holds, otherwise he is
  just scared of the bug). Now his shop talk, with the tutorial started, the bug there and an empty bottle, sets
  `..._Cleared` false, starts the minigame and says `Talk_115` **[files]**.
- Not locations: the Business Scrubs give a free `Item_Bottle` (`GetInEvent_NotTurn_2DShop`, price 0) when Link has
  no bottle and buys bottled content (`Enemy_Scrub_Business_Common` 444, `_Dream` 291): anti-softlock, left alone.
- The pickup location can only hold "ground" items (`items.json`), so the letter itself goes to chests and gifts.

- **Minigame counts** **[files]** (settings `cucco_count`, `big_poe_count`; PC-built mod only, not validated in
  game). `EventQueryIsGameDataInt` answers 0 = less, 1 = equal, 2 = greater (value compared with `Value`).
  - Anju: the logic module `MiniGame_CatchCucco_c69b` counts the 7 cuccos in the pen (`OperateBoolCount`, node 9,
    into `MiniGame_CatchCucco_InFenceCount`) and compares 7 with it (`OperateCompareInt` node 17, `Int_A` = 7):
    Equal sets `Npc_Hylia_049_Child_Cucco06_IsInTheCage` (in fact "all in the pen"), A_Bigger clears it, only when
    the count changes. The script `Minigame_CatchCucco` checks that flag before `Ready_Npc_Hylia_049_Complete_Talk`
    and computes the remaining count from the same 7 (events 30 and 17). The generator changes these three 7s;
    the in-place patch of the module changes 4 bytes (the `ainb` library re-serialises with other flag bytes).
  - Poe buyer (`Npc_Hylia_048_BottleShop`): 100 points per Big Poe in `GhostShop_CouponNum`; before a sale the
    points are compared with 400 (events 242, 243, 244 for the sale paths, 246, 248, 250, 252 for texts): equal ->
    the sale that reaches 500 gives the bottle (event 319). **The remake's bottle needs 5 Big Poes**, not 10; at
    1000 points (compare with 900) he gives a Gold Rupee and completes `SubEvent_GhostShop`. The generator moves
    the 400s to (count - 1) x 100. Texts that say "7 cuccos" / "500 points" are not changed.
- **Fire Arrows**: ground item `Obj_Arrow_Fire` (base `Obj_Item_Base`, like Pieces of Heart) in
  `HyruleField_Adult_Static`, created by `HyruleField_LakeHylia_Adult_Prefab_5313` (quest `SubEvent_GetFireArrow`
  at Ready, time window, arrow shot into the sun -> scene `Dm_LakeHrl_0030`, Step03). Location `pickup: "item"`
  (with `actor`), shuffled with `shuffle_gifts`; token like freestanding hearts **[files]**.
- Zora's River (child): rocks `Obj_BrokenRock_A_01` at the entrance, to blow up with a bomb (no adult version)
  **[game, original behaviour]**. A row of 7 `FldObj_AirWall_Player_GenerateNavMesh` per age (no `Presence`,
  `ZoraRiver_{Child,Adult}_Static`) closes the river around the rocks' gap; a swimmer can be stuck behind it
  **[game]**. The mod makes them absent and takes their baked collision away (`world.ZORA_RIVER_AIR_WALLS`,
  2026-12-12) **[game]** (2026-12-12, Longshot, test mod).
- Dampé's grave (adult race): the exit of the arrival room needs the Hookshot, which is in the race chest; without
  it, talking to Dampé warps out (standalone copy of event 70 of the flow) **[game]**.

- **Fishing pond** (`MiniGame_Fishing`; the pond is in the `HyruleField_<age>` maps) **[files]** (2026-12-12):
  - Prize: `GiveReward` compares `MiniGame_Fishing_KeepFishSize` (cm) with 40 (event 218) and 50 (213), then, adult
    only, 60 (219). Under 40: nothing or 5 rupees; 40 to 50: 20 rupees; child 50+: the Heart Piece; adult 60+: the
    Golden Scale. A fish caught with the sinking lure wins no prize; the loach has its own branch. Entry price 10
    rupees (child), 30 (adult).
  - Fish: `Animal_Fish_Bass` / `_Loach` placed in `HyruleField_<age>_Static` with `Min/MaxFishSizeCMRange` (child bass
    26-32, 40-45 or 55-59; adult 30-45, 50-55, 60-75 or 65-75; loach 76-99). `Animal_Fish_Bass` is placed nowhere else.
  - Behaviour: the bass pack's `FishParam.SituationParams`, keys = murmur3 of `Default`, `Rainy`, `DawnOrDusk`,
    `SinkingLure`: `ParamInterest` (bite), `ParamBattleStamina` (fight), and in `Default` `ParamInterestAfterBite` and
    `ParamBattleMissFinishTime` (losing the fish). The lures' `LureParam` is in `Weapon_Lure` / `Weapon_SinkingLure`.
  - `easy_fishing` sets the three compared sizes to 1 and tunes the bass (`world.fishing_fish_changes`, merged into
    the file by `ModBuilder._merge_param`). **Validated in game** as child and adult (2026-12-12); the units of most
    values are still guesses.

## Shops, Deku Scrubs, Skulltulas

- **House of Skulltula rewards** **[files]** (script `GatheringTokenGold`): entry `TokenCheck_Reward` reads
  `PouchData.Item_Token_Gold.StockNum` and the flags `KakarikoVillage_GatheringTokenGold_GetReward10..50`; each
  reward is a call of the local subflow `TakenReward_Common_Event {TakenRewardActor}` (events 245 = 10 Medium
  Wallet, 246 = 20 Stone of Agony, 247 = 30 Large Wallet, 248 = 40 bombchus, 249 = 50 Piece of Heart), which
  passes the actor to `Dm_SY_GetInEvent:GetInEvent_NotTurn(_PosCam_InvNPC)` `ActorName`. 100 tokens: entry
  `FinishTalk_SkullDad` plays `Reward100` while `GatheringTokenGold_IsCompleted_Exp` is false (the father turns
  human, `TokenCheck_Reward` -> event 250 `TakenReward_Common_Event_200Rupee {Obj_Rupee_Gold}`), then each later
  talk gives `Obj_Rupee_Gold` directly (event 573). The randomizer edits `TakenRewardActor` of 245-250 (gifts.json).
  The father's "next goal" lines (entry `NextGoal`, `EventFlowMsg/Npc_SkullDad`): Talk_28 = 10, Talk_23..26 = 20..50,
  Talk_27 = 100; they name no reward. The PC-built mod adds a page "Reward: <item>" to each (`ModBuilder._skulltula_texts`).
  The cursed sons (`Npc_SkullChild_001..005`, one line `Talk_00` "Yeaaarrgh! I'm cursed!") name no reward either;
  son N stands where `Npc_Hylia_0(30-N)` appears once freed (`Reward10..50` free `Npc_Hylia_029..025`), so son 5 =
  10 tokens ... son 1 = 50. The PC-built mod adds a page "For N tokens: <item>" to each son's line **[files]**.

- **A merchant's list: never add `Release` to an item that has none**: reading `GoodsList` calls a null pointer
  (`0x612b24`, `Release` field read by `0x3051480`) -> endless loading (Goron City, shops with 4 items, seen in the
  Eden log). Goron, Zora and Bombchu have no original `Release`; `shops.py` only lifts the condition where it exists
  **[files]**. Adding new keys or conditions on new GameData to make a "Sold out" sign also crashed at 0x612850
  **[game]** (see ROADMAP).

- **Shuffled shops (native menu) [game]** (2026-11-11): see native/README.md ("Shops"). A merchant's item list:
  `Component/ShopParam/…` in its archive, `GoodsList` in `ShopItemIndex` order; `Release` = appearance condition
  ("Coming Soon": Kokiri shop before the Deku Tree; "sold out": bazaar bombs before the fire stone). The Bombchu
  merchant only appears after the fire stone (presence removed). An item must be in the list AND linked to the
  merchant (`ForSale`, `Reference` links) to be chosen. The price comes from the RSDB row
  `PouchActorInfo.BuyingPrice`. Single sale: saved integer `OoTRR.ShopSold` (one bit per item), price 999 after
  purchase, refund of a repurchase **[game]** (2026-11-12).

- **Shuffled shops, PC-built mod [game]** (2026-11-28, Longshot, plando `output/plando/shops.json`: Kokiri shop and
  Market bazaar sold their shuffled articles once at 10 rupees, the Sun's Song with the Fairy Ocarina's look; `__main__._shop_changes`,
  `shops.pc_item_changes` / `pc_shopkeeper_changes`): the seed is known at build time, so no token or flag. Each
  shuffled item becomes its own article `Shop_OoTRR_<n>`, a copy of `Shop_Weapon_Shield_Deku` (always shown, as the
  native tokens) selling the placed item with its model (`ModBuilder._write_pickups` "ITEM@Shop_..."), sold once
  (`NoRespawn`), priced in its RSDB `PouchActorInfo.BuyingPrice` (`shop_price`, as the native module). The map's
  item actor takes that type (the merchant's ForSale / Reference links still point at it); its quantity boards
  (Reference links) are removed. The merchant's `GoodsList` names the article, every `Release` lifted; the Kokiri
  shop's two sets are merged, the gated boards removed and the Bombchu merchant always present (as the native
  menu). **[game]** (2026-11-28): the Kokiri shop sold its two shuffled articles at 10 rupees; the Sun's Song showed
  the Deku Shield (a song's pack has a rupee model). Now a song, on the ground or in a shop, has the Fairy Ocarina's
  model (`ModBuilder.SONG_MODEL`) and a rupee sold in a shop its own rupee model. `shuffle_shops` /
  `shop_prices` are on the app's "Shops" page. Plando `output/plando/shops.json`.
- **Progressive items in shops, PC-built mod, first tries [game]** (2026-11-28; replaced by the per-level articles below): the
  purchase is in `DisplayShop`. First purchase of an item: `Dm_SY_ShopGet:ShopGet` (293) plays the get demo that
  adds the **article itself** (`EventTriggerShopItemGetDemoStart` / `...DemoEnd` 312), then the payment (140).
  Later purchases: `EventQueryHavePlayedGetEventAtShop` -> payment (139) and `EventTriggerShopItemPutInPouch` (250).
  `Shop_SelectItemName` holds the item's name (`DisplayShop` compares it with `Item_Bottle_Fish`), but rewriting it at
  the start of `ShopGet` changed neither the item given nor the window **[game]** (probe: the Boomerang article
  renamed to the Hookshot gave the Boomerang). The usual purchase (entry at step 22) runs `ShopGet`, the payment, then
  the add `EventTriggerGetItemAtShop` (16 or 461, joined at 430); other adds: 156 (`GetItemAtShop`), 144 and 250
  (`ShopItemPutInPouch`); bottles: 19, 258. A first version hooked only after 293's demo and after 250: the Kokiri
  shop gave the Large Quiver and the Large Wallet as placed **[game]**. Second version, the fix right after every add
  (last step removed, next step added): the bow came with no quiver icon but 50 arrows, and the Large Wallet left no
  wallet icon but a 1000-rupee capacity **[game]**: the capacity is applied by the add (`ExpansionAvility`), a removal
  does not undo it, and the smaller bag added next was ignored. Now (to test) the questions come **before** each add
  (16, 156, 461, 144, 250): if `Shop_SelectItemName` is a chain's last step, the step Link gets is read from `IsGet`
  (bags) or the pouch (the weapon), the last step first; unless it is the last step, that step is added (+ the small
  bag with a weapon) and the shop's add is skipped (whether the article then stays sold is to check). The window and
  the shelf show the last step. Plando `output/plando/shops_progressive.json`.
- **Per-level shop articles, PC-built mod [game]** (2026-11-28, validated; `ootrr/shop_levels.py`,
  `ModBuilder._shop_sold_flags` / `_write_merchant_variants`): the shelf shows the step Link gets. The game swaps a
  merchant's list without code: `Npc_Kokiri_001_Shop_Child_ShortStock` is an ActorParam whose `$parent` is
  `Npc_Kokiri_001_Shop_Child` and which only sets `ShopRef` (its own ShopParam); its RSDB `ActorInfo.ActorName` stays
  the merchant's (same talk scripts), and only `ActorInfo` / `GameActorInfo` have its rows. So a chain's place gets
  one article per step (`Shop_OoTRR_<place>_<step>`, at the vanilla article's position, present while BoolExp
  "next step is k" over `IsGet` flags, `IsGet.Weapon_*` for the weapon, and not sold), the vanilla article stays for
  "sold", and each merchant gets a copy per combination of its chain places' states (`<merchant>_OoTRR<n>`, own list
  and links, present for that combination; the vanilla merchant for "all sold"). The shop adds the article itself
  (sold once); right after each add, `DisplayShop` adds a weapon's small bag and sets the saved flag
  `OoTRR.ShopSold.<place>`: the shop by the flag its merchant's script passes (`<area>_Shop_Talking`, one per shop:
  `KokiriForest_`, `Market_Hylia_018_` / `020_` / `021_`, `KakarikoVillage_Hylia_018_` / `020_`, `GoronCity_`,
  `ZoraDomain_Shop_Talking`), the place by the item bought (`Shop_SelectItemName`, one of its chain's steps; two
  places of one chain in a shop: the first one not sold yet).
  **[game]** (2026-11-28): the shelves showed the right step, and switched at once after a purchase (the bow's
  article became the Medium Quiver's: presence is re-read in place, not only when the area loads). But the places
  stayed for sale: the first version checked the place with `EventQueryCheckShopSelectItemName`, which answers the
  item's kind (DisplayShop: 2 seeds -> `IsGet.Item_BulletBag_Small`, 3 arrows -> `IsGet.Item_Quiver_Small`, 4 bombs,
  5 bottle), not its index. Now by the item's name: each place sold once, then back to its vanilla article **[game]**
  (Kokiri shop bow and wallet, Market bazaar Hookshot, plando `output/plando/shops_progressive.json`).
- **A merchant linked to an actor missing from the map crashes the game on talk** **[game]** (2026-11-30, Longshot,
  0.16.0, Market bazaar: unhandled exception while the game walks the actor links, main `0x87f7c4`). The merchant
  copies are built from the original map's links, which brought back the links to the removed quantity boards (needs a
  progressive item and a board in the same shop). `ModBuilder.build` now drops, from a clone's own links, those to the
  actors removed from the map; on that seed, new dangling links went from 15 (Market bazaar and Bombchu shop, Zora
  shops) to 0 **[files]**. The user then talked to the Market bazaar merchant without a crash **[game]**.
- **A renamed actor has no tags: add its row to the RSDB `Tag` table** **[game]** (2026-11-30, Longshot, child Zora
  shop): with a merchant copy (`Npc_Zora_011_Shop_Child_OoTRR10`), talking showed the view under the world, Link fell,
  respawned with less health and the merchant was gone. The vanilla map, or the copies using the vanilla type, did not;
  with the keeper's tags copied (`ModBuilder._write_actor_tags`, `formats/tagtable.py`; the keepers have
  `NpcThroughGround`) the copy stayed in place: talk, browse, goodbye, talk again (nothing bought). Earlier "only
  `ActorInfo` / `GameActorInfo` have its rows" is wrong: `Tag` has them too. Other copied actors (pickups, shop
  articles, chests) get no `Tag` row yet.
- **Shop price offsets turn a 10-rupee price negative [files]** (2026-12-10, reported by a player: a Boomerang "at -10
  rupees" in the Zora shop paid Link): a merchant's `GoodsList` entry may carry `PriceOffset` (Zora `Shop_Bottle_Fish`
  -20, Goron `Shop_BombBundle_01` -10) or `ConditionalPriceOffsetList` (Hylian Shield -20 once the castle gate is open),
  added to the article's `BuyingPrice`. A shuffled slot now has them cleared (`shops.set_article`). Not yet tested in game.
- **Shuffled shop articles that are never "owned" sold again and again [game]** (2026-12-10, reported by a player:
  rupees and hearts in a shop bought endlessly): an item Link owns (Hookshot, a shield...) is sold out by the shop's own
  check, a rupee, heart or ammunition never is. `StockNum: 1` in the merchant's `GoodsList` did **not** stop it [game]
  (the nuts of the Kokiri "ShortStock" shop have it, with `AlwaysRespawn`). Now every shuffled article that is not a
  chain's sets its place's saved flag `OoTRR.ShopSold.<place>` after a purchase (the script edit of
  `ModBuilder._shop_sold_flags`, `__main__._shop_changes`), and its `GoodsList` entry has a
  `ConditionalPriceOffsetList` (the Hylian Shield's mechanism) adding 99999 once the flag is set (`shops.set_article`):
  it stays on the shelf, unpayable. **Validated in game** (2026-12-10, Longshot, new game): rupees and hearts bought once.
- Shop item = actor `Shop_*`; `ActorInfo.ActorName` = item sold; price in the archive's `PriceParam`. Copy of an item
  = another item sold **[game]**; `ActorGameDataSetting` = `NoRespawn` for a single sale **[game]**.
- Deku Scrub salesmen (`Enemy_Scrub_Business`): `Dynamic.ScrubBusiness_ShopItemActorName0..2`, `TalkEventName`. The
  script `Enemy_Scrub_Business_Common` compares the name with a fixed list. Method **[game]**: "stick bag" script for
  all of them, inserted queries ("item = X?") that lead to the single sale `SimpleShopSub_Scrub_Business_OneTime`
  (integer price, message).
- **Shuffled Deku Scrubs (native menu) [game]** (2026-11-11): 5 sellers of a unique item (field, crater, sticks
  forest/Lost Woods, nuts). The item must stay a **real item** (`EventScrubBusinessWriteGameDataBancItemName` ignores
  an unknown name): it is used as a marker, an inserted query sells the token. The field one sells directly (`Secret`
  entry). Name in the message: shop tag `[2:3 Shop_SelectItemName]` (set before the sale), resolved by the inner
  lookup `0xa6b060` (not `0xa6afe0`) where the token's text is redirected.
- A Piece of Heart added under another name (token) is **not counted**: the module increments
  `PouchData.Obj_Heart_Piece.StockNum` (going to 4 pieces -> container: not verified).
- **Hookshot / Boomerang on dropped items [files]** (2026-11-29, reported in game: an item dropped high up by a Gold
  Skulltula could not be brought back): what the Hookshot can carry is set by the actor's `LiftableRef`
  (`LiftableParam` with an `AdditionalLiftablePositionsList.Shootable_Hook` position: rupees `Obj_Item_Rupee_Green`,
  hearts `Obj_Item_Heart`, the token `Obj_Item_Token_Gold`). `Obj_Heart_Container` and `Obj_Heart_Piece` set
  `LiftableRef: ''`, so the custom pickups copied from the Heart Container could not be pulled. They now get the
  rupee's param (`ModBuilder.PICKUP_LIFTABLE_FILES`, both files copied into the pack); shop articles are left alone.
  **[game]** (2026-11-29): still not pullable, the Hookshot went through (the token is pullable). The Heart
  Container's physics (`Phive/ControllerSetParam/Heart`) has no target sensor (`CColSensorNamePathAry` empty); the
  rupee's and the token's have one (`Tgt`: `RigidBodyControllerSensorParam/Item_Pouch_Tgt`,
  `ContactCollectionSensorParam/SensorHitGetObject`). The pickups now take the rupee's physics too
  (`PhysicsRef` = `Component/Physics/Rupee`, its `Phive/*` files copied) **[files]**.
  Not yet validated in game.
- Gold Skulltula: `Dynamic.Drop__DropActor` replaces the token **[game]**; it needs a collectable item (copy of
  `Obj_Token_Gold` or of the container). As long as the item is not picked up, the Skulltula reappears.
- Shuffled Gold Skulltulas: the Skulltula drops its token `OoTRR_Lnnnn` (copy of `Obj_Token_Gold`), model, texts and
  add redirected to the seed item — **validated in game** (Deku Tree). The token is not replaced at the source
  (`KeepsToken`). Gold token placed in a chest: **validated in game**.
- Useful `Enemy_Skulltula_Gold` (Dynamic) parameters to identify each Skulltula:
  `Enemy_Skulltula_Gold_IsMagicBeanSoil` (soft soil, presence = flag `Gimmick_MagicBeanSoil_<area>`, set when bugs
  are released), `Enemy_Skulltula_Gold_Nocturnal` (night), `AppearPopOut` + `AppearWarpRotOffset` (tree), an
  `Obj_BrokenBox_A_*` crate at the same position, `DefaultDungeonRoomIndex`. Rules in `skulltulas.json` (9 uncertain
  ones keep `no_progression`): **verified in the files**, not yet validated in game one by one.

## Masks, Blue Fire, player movement **[files]** (2026-11-14)

- **Happy Mask Shop quest**: GameData Enum without a known name, hash `3925934864` (found in
  `SubEvent_MaskSalesman_IsCompleted_Exp`): NotReady, Ready, UntilRentMaskOfKeaton, Step01_Hint, Step01, Step02,
  UntilRentMaskOfSkull, Step03_Hint, Step03, Step04, UntilRentMaskOfSpooky, Step05_Hint, Step05, Step06,
  UntilRentMaskOfBunny, Step07_Hint, Step07, Step08, Complete. Buyers in `SubEvent_MaskSalesman` (Kakariko guard
  `Npc_Hylia_Soldier_003` Step01/02, Skull Kid Step03/04, Running Man Step07/08; the Spooky Mask buyer is not in
  this flow), payments in `Npc_Hylia_023_Shop_Child` (`Pay_ki-tan`, `Pay_dokuro`, `Pay_kowaso`, `Pay_usagi`; at
  Complete the talk goes to `TalkWithoutMask_Complete`). The shop's `ShopParam` (`Npc_Hylia_023_Shop_Child`) shows
  each mask while the BoolExp `HappyMaskShop_HasMask_<mask>` is true: quest after Step01 (Skull), Step03 (Spooky),
  Step05 (Bunny), Step07 (Zora, Goron, Gerudo, Truth; Truth also needs `IsPlayingFirstTruthMaskGetDemo` false),
  `PouchData.Armor_Child_Mask_<mask>.StockNum` = 0 and the lent-mask integer (hash 3472691999, -1 at the start)
  not equal to the mask's rank in the list (Spooky 0, Keaton 1, Bunny 2, Skull 3, Zora 4, Goron 5, Gerudo 6,
  Truth 7). Keaton needs `Npc_Hylia_Soldier_003_GateOpen` (Kakariko gate) instead of a step. Setting
  `complete_mask_quest`: the Enum starts at Complete (start flag, PC-built mod only). The Lost Woods Skull Kid
  only disappears with `NPC_SkullKid_Delete` (set when he buys the mask), not with the quest step. **To test in
  game.**
- **Lost Woods ocarina memory game** (`Npc_SkullKid_Child_02`, entry `SessionStart`, [files, game] 2026-12-01): three phases
  kept in `Minigame_SkullKidSession_CurrentGradeSoundNumForSession` (the query answers 0 = less, 1 = equal, 2 = greater).
  After a won phase step 8 asks the grade against 6 and step 9 against 8: grade < 6 sets 6 and pays a Blue Rupee
  (step 201), grade < 8 sets 8 and pays a Red Rupee (202), otherwise step 161 -> 35 asks
  `Minigame_SkullKidSession_IsGetHeartPiece`: Piece of Heart (203, the gift) the first time, Blue Rupee after.
  `short_memory_game` redirects every link to step 201 to step 161 (a 2-byte change). The grade is still set to 6, so
  talking again plays phase 2 (20 rupees). **Validated in game** (2026-12-01).
- **Red ice and Blue Fire**: `Obj_RedIce_A_*` has no Chemical or Life component: its AI (`Obj_RedIce_A_01.root`)
  only melts on a message `QueryMessageBlueFireReceiveMessage` (MessageType 890699779), then relays it to its
  linked actors. The poured Blue Fire (`Obj_BlueFire_A_03`, ActorHolder of `Weapon_Bottle_BlueFire`) finds the
  target with `QueryBlueFireFindTarget` (attention client `Obj_RedIce_A_01_BlueFireTarget`, range 4 m), flies to
  it (`ExecuteBlueFireMove`) and sends that message (`OneShotMessageBlueFireSendMessage`). King Zora has his own
  Blue Fire handling in `Npc_Zora_KingZora_adult.event.root`.
- **Ice Arrows**: every arrow is the actor `NormalArrow` (`AssginableItemParam.ShootableActor`), without AI; the
  arrow type picks an entry of `GameBalance/AttackParam/NormalArrow` by `AttackType` (Ice Arrow = 3740198074 =
  `AssignableItem` of `Item_Arrow_Ice`, `DamageElements` [2817341698], multiplier 2). The element only reaches
  actors with a damage receiver (Life / DamageCalculator, e.g. `QueryGetLastDamageIsOnDamageElementFromExternal...`),
  which red ice does not have, and no hit of any kind reaches red ice (see "Red ice graft" below).
- **Ice Arrows melt red ice (`blue_fire_arrows`) [game]** (Longshot, 2026-11-15; prototype mods
  `OoTRR-essai-fleche11`, `roizora4..6`, script `output/essai/exp_ice3.py`; setting built by the generator,
  `ainb_graph.ice_arrow_ai` / `red_ice_melt`, validated with the generator-built mod `OoTRR-essai-bluefire1` on
  King Zora). Two AIs linked by a saved GameData Int (`OoTRR.IceArrowShot`):
  The setting changes the arrow and red-ice AI; it does not add Ice Arrows when the Bow is acquired **[files]**.
  - `NormalArrow` gets an AI (`AIInfoRef` -> `PostSensorAIRef`; the actor had none). It runs while the arrow is
    nocked (`QueryShootableGetState` 1) and **only 2 more frames after the shot** (state 2, then 0; selector-free
    count, `roizora6`); not in flight nor stuck. There the blackboard S32
    `ShootableArrow_ArrowType` (`QueryBlackboardGetS32NoError`, `BlackboardType` 1) is 0 for a normal arrow, 2 for an
    Ice Arrow. While it is 2, the arrow writes 60 to `OoTRR.IceAim`, a **saved** Int (SaveFileIndex 0). A runtime
    Int or Bool (SaveFileIndex -1) written by the arrow was never seen by red ice; a Bool also cleared by normal
    arrows stayed false.
  - Red ice (`AI/Obj_RedIce_A_01.root.ainb`, 7 packs) decrements it while > 0 and melts on the Blue Fire message OR
    (`0 < OoTRR.IceAim` AND camera aim): `QueryCameraGetGameCameraWorldPosition` (vec3f outputs `DIrZ`, `Position`,
    used in that order), direction camera -> actor position + (0, 1.5, 0) normalised, `dot(direction, DIrZ) > 0.9`
    (DIrZ points forward) and `QueryMathCalcVectorDistance` < 15 m (the `Magnitude` output of
    `QueryMathNormalizeVector` is not usable). The melt condition is ORed into the two original selectors that
    wait for the Blue Fire message (nodes 28 and 45).
  - `fleche11`: the timer was written while nocked, so the ice melted while aiming. **Melting on the shot [game]**
    (`roizora6`, King Zora): the arrow writes the timer only when it is an Ice Arrow AND `1 < state` (the 2 frames
    after the release), with `QuerySelectS32ByBool` (60, else the current value) into an `ExecuteEveryFrame`
    `OneShotSetNonStructGameDataInt`; the camera still points at the ice then. Aiming without shooting no longer
    melts it. Possible flaw, not checked: nocked arrows write back the current value every frame, which may keep
    the timer alive after an Ice Arrow shot while the bow stays drawn.
  - **King Zora [game]** (mod `OoTRR-essai-roizora4`): his ice is `Obj_RedIce_A_02` (same position as
    `Npc_Zora_KingZora_adult`, which links to it; `NpcZora.interruptseq.ControlFrozen` keeps him frozen while that
    ice actor exists). Melting it this way thaws him with the vanilla scene and the Zora Tunic. A cone around
    actor position + 1.5 m missed this 7.5 m ice: each pack now aims at the centre of its own Tgt shape
    (`AutoCalc.Center`) and also melts when the camera ray passes within a radius of it (|v|^2 < t^2 + r^2, t > 0,
    with `QueryMathCalcVectorDistance` `IsCalcSquareDistance`). With the bow drawn the ray passed 4 to 8 m from
    King Zora's ice centre (r = 4.1 m: 52 aimed frames out of 1163), so r is now twice the Tgt half size
    (`roizora5`; `roizora6` with it melted King Zora's ice on the shot). `Obj_RedIce_A_03` (Zora's Domain adult,
    no AI) is a decoration.
  - Not tested: the other red ice packs one by one, Blue Fire from a bottle with the mod.
- **Fast Bunny Hood (`fast_bunny_hood`) [game]** (Longshot, 2026-11-14, PC-built mod): nodes added to Link's
  `Player.action.walk.module` (`ootrr/ainb_graph.py`). `ExecutePlayerMove` has no parameter and masks have no
  movement data, but `QueryPhysicsCctGetForwardSpeedMps` x factor -> `ExecutePhysicsCctSetForwardSpeedMps` after it
  scales Link's speed and follows the stick (a constant forward speed or `ExecutePhysicsCctSetForwardAndSide...Rate`
  do not: the side rate pushed Link sideways). Condition: BoolExp `OoTRR_HoodWorn_Exp` = the unnamed saved
  `PlayerStatus` Bool (member key 3947362076, flag hash 3262939387: 0 without the hood, 1 with it, read in
  progress.sav) AND `PlayerStatus.EquipHeadArmor` == `Armor_Child_Mask_Bunny` (that String64 keeps the last mask
  after it is taken off). Tested in game with x1.6; the setting uses x1.5.

- **Adding nodes to actor AI modules [game]** (Longshot, 2026-11-14; experiment scripts in `output/essai/`):
  - **Each file inside a pack has its own RESTBL entry**, only ~0x190 bytes over its size. A bigger `.ainb`
    without a bigger entry overwrites memory: black screen when Link is created, Bunny Hood that no longer equips.
    Raising the pack's entry or RSDB `InstanceHeapSize` does not help. With the inner entry raised, nodes copied
    from other packs work (`ainb_graph.inner_size_entry`).
  - A file shared by several packs (the walk module: `Player_Child`, `Player_Adult`, `Player_Base`) is edited in
    each of them.
  - `Element_BoolSelector` with `CalculateTiming` 1 re-evaluates its input every frame (0 keeps its choice while
    the child runs). `QueryGetNonStructGameDataBool` reads flags correctly (control test).
  - **A selector added beside the original tree of an AI that keeps running is only evaluated on its first
    frame** (red ice, 2026-11-15), even with `CalculateTiming` 1 and branches that never finish: every condition
    logged that way was its first-frame value (counters equal to 0 or to the frame count). The walk module and the
    arrow AI are re-entered, so selectors work there. What works in a running AI: an `ExecuteEveryFrame` action
    whose input comes from a query (re-read every frame), e.g. `QuerySelectS32ByBool` -> `OneShotAdd...Int` to
    count frames, and conditions ORed into the original tree's own selectors. **The red ice logs of
    `glace2`..`glace14` and `fleche5`..`fleche9` were therefore first-frame values only.**
  - `QueryMathLessF32` / `QueryMathLessS32` = (`F32` < `F32Base`).
  - The AI of `Armor_Child_Mask_Bunny` only runs for a moment when the actor is created (a saved frame counter
    written by it stopped at 96): it cannot report "worn" every frame. Wrapping its root in a `SplitTiming` broke
    the hood (before the RESTBL fix).
  - **Logging**: an AI can write saved GameData Ints (`OneShotSetNonStructGameDataInt`, new entries saved with
    `ingame_menu.add_saved_entries`); the values are read back from `user/save/*/slot_*/progress.sav` (pairs hash,
    value after a 0x20 header; String64 values are offsets in the file). Longshot saves in rotating slots.
  - Red ice + `LifeRef` / `SensorHitRef` components copied from `Obj_LakeHrl_SwitchHit_A_01`: **crash** when
    Zora's Domain (adult) creates `Obj_RedIce_A_02` (heap corruption in the engine's allocator), also with the
    original AI and with `InstanceHeapSize` + 256 KB; tried before the RESTBL fix above.
  - **Red ice graft, with the inner RESTBL entries raised [game]** (Longshot, 2026-11-14/15, mods
    `OoTRR-essai-glace2`..`glace14`, scripts `output/essai/exp_ice.py`, `ice_*.py`): no crash, the added AI runs
    (frame counter), but no hit was logged on the red ice (first-frame values only, see above), with normal or Ice Arrows (TgHit, TgIgnore,
    DamageTypeAny, IsDamaged, Life external damage, damage elements 0..10: all 0). Tried, cumulatively: Chemical
    (`Obj_BrokenIcePillar_A_01`), Life (pillar's, made invincible), SensorHit (pillar's, then `Obj_Ice_A_01`'s with
    `IsIgnoreOcclusionCheckTgHit`), Tg sensor layer `EnemyReceipt` / `Default` + `MotionType` like
    `Ptm_DgnObjStatic_00_Tgt`, and the actor class `ActorLogicSimpleActor` instead of `ActorLogicRedIce`. Same Tgt
    / Physical shape sizes as `Obj_Ice_A_01` (which fire arrows melt via TgHit AND `QueryChemicalIsContactFire`).
    Control: the same log beside the AI of `Obj_BlueFirePedestalLid_A_01` (Ice Cavern, root
    `Obj_BrokenIcePillar_A_01.root`, `PreActorSetting` ActorOnly) never ran at all, even when shot (frame counter
    0): likely a pre-actor that only becomes a full actor on an effective hit. The ice never melted either, so
    hits really do not reach it; the aim method above replaces this graft. Test mods with the bow need `Item_Quiver_Small`, `Item_Arrow_Normal` and
    `PouchData.Item_Arrow_Normal.StockNum`; a start in a banc without an `_Adult` variant (IceCavern) makes Link a
    child even with `starting_age=adult` (use `ZoraFountain_Adult=ZoraFountain_FromIceCavern`).

## Dungeon keys **[files]** (2026-11-15, not validated in game)

- Per dungeon, saved GameData members (SaveFileIndex 0) `DungeonInfo.<game>.SmallKeyNum` (Int) and
  `DungeonInfo.<game>.IsGetBossKey` (Bool), beside `IsGetMap` / `IsGetCompass`; they exist for the 8 dungeons with
  keys (`ForestTemple`, `FireTemple`, `WaterTemple`, `ShadowTemple`, `SpiritTemple`, `BottomOfTheWell`,
  `GerudoTrainingGround`, `InsideGanonCastle`) and `GerudoFortress`. The struct has 4 more members, names unknown.
- Key chests (`tools.inventory`): `Drop__DropActor` = `Item_Dungeon_SmallKey` (37 chests) or `Item_Dungeon_BossKey`
  (6 chests, Ganon's Castle included). Ground keys `Obj_Dungeon_SmallKey`: one in Bottom of the Well (room 3), one in
  the Shadow Temple (room 13). Gerudo Fortress carpenters drop `Obj_Dungeon_SmallKey_GerudoFortress_0N` (untouched):
  same actor plus an AI that only sets `IsGet_SmallKey_GerudoFortress.SmallKey0N` on pickup.
- Keys on the ground **[game, 2026-11-22]**: a custom ground item (copy of `Obj_Heart_Container`, see "Custom ground
  items") giving `Item_Dungeon_SmallKey` adds 1 to `SmallKeyNum` of the dungeon of the current map (Fire Temple test).
  One giving `Item_Dungeon_BossKey` is picked up but leaves `IsGetBossKey` false (the boss door stays shut): the
  chest event sets it, not the pouch add. So `key_locations = ground` puts only small keys, and only in ground items
  of their own dungeon's map (every boss Heart Container and dungeon Gold Skulltula lies in its dungeon's Banc,
  checked in the maps). **Validated in game** with a seed (plando, 2026-11-22): a small key placed in the Fire
  Temple Volvagia Heart is given after the fight. Gold Skulltula drops use the same item but are not tested (dungeon
  Skulltulas never hold progression anyway). Untested lead for boss keys: a copy of the Gerudo key actor whose AI sets
  `DungeonInfo.<game>.IsGetBossKey` instead.
  Hashes and rooms (`DefaultDungeonRoomIndex`) are in `data/keys.json`.
- With shuffled small keys and `key_locations = ground`, the vanilla ground-key spots (Shadow Temple giant pot and
  Bottom of the Well) are now shuffled ground checks instead of being removed from the map. This is verified in the
  generated patch and spoiler, **not yet validated in game**.
- Shadow Temple room 13's `Obj_ShadowTemple_SwitchShutter_A_04` links to an enemy counter for four Keese; the key
  graph treats the room 12-to-13 route as a non-key passage. A user reports the combat gate blocking entry on a fresh
  save; this has not been reproduced in game, and the gate was not changed.
- A chest gives a key through `Dm_SY_Treasurebox` (`Success_AddContent`): `EventQueryTreasureBoxIsDungeonCommonItemInside`
  (0 map, 1 compass, 2 boss key, 3 small key, 4 other) -> `GameSystemActor.EventGetDungeonSmallKey` /
  `EventGetDungeonBossKey`, **without a dungeon parameter**: the key goes to the dungeon of the current map. Hence a
  key of dungeon A found elsewhere needs another way:
  - the chest drops `Obj_MiniGame_SmallKey` (the Treasure Chest Shop's key: "You got a door key!", PouchSpecialDeal
    `NotPushToPouch`, so it is not counted anywhere by itself);
  - its `GetEventName` names a new RSDB `EventSetting` row (+ `GameAnalyzedEventInfo` row), copy of
    `ForesetTemple_GetBossKey` (the event of every vanilla boss key chest, flow `ForestTemple_Gimmick`, entry
    `TreasureBoxDM_NaviChat_ForestTemple_BossKey`: `EventTransition Dm_SY_Treasurebox`, then Navi's line, step 101).
    A chest event replaces the default opening and plays `Dm_SY_Treasurebox` itself; the vanilla row is used in
    Fire / Water / Shadow / Spirit, whose maps have none of the flow's other actors (Stalfos...), so missing actors
    of unused steps are fine;
  - the row's `FlowchartFileName` points to a copy of `ForestTemple_Gimmick` (`OoTRR_SmallKey_<game>.bfevfl`, new
    RESTBL entry) where step 101 becomes `GameDataActor.EventTriggerAddOrSubGameDataInt`
    (`DungeonInfo.<game>.SmallKeyNum`, Value 1; template step 33 of `MiniGame_SequentialChoiceTreasure`, which counts
    the shop's keys the same way in `MiniGame_SmallKeyNum`) or `EventTriggerSetGameDataBool` (`IsGetBossKey`, True;
    template step 195). To check in game: the new script file is found, the counter goes up, the HUD count follows.
- `removed`: the counters start at the dungeon's total of keys (chests + ground) and `IsGetBossKey` at true
  (DefaultValue). Not known yet whether the boss door only reads `IsGetBossKey`.
- Locked doors: `Obj_DoorChainLock_A_01` (one per side, e.g. 10 in the Forest Temple = 5 doors, `_A_02` = boss
  door, Fire Temple `_A_04`, Spirit Temple `Obj_SpiritTemple_DoorChainLock_A_01`), driven by logic modules
  `DungeonDoorSingleWithChainLockSet_*` (`ActorLogicDoorChainLock` input `OpenKey`, output `IsKeyOpen`). No room
  connection table was found (RSDB `DungeonParam` only lists rooms), so the logic does not know the door layout.
  The layout can be written by hand instead (2026-11-21): a key chest may have its own `rule` in `keys.json`, and
  any location / event / exit rule may ask for a number of keys (`has(Small_Key_Forest_Temple, 2)`), which replaces
  the prudent "all the dungeon's small keys" (see the `_doc` of `keys.json`, `World._key_rule`). A dungeon marked
  `"layout": true` has all its counts written (worst case): rules without a count need no key, and
  `small_keys=own_dungeon` places its keys anywhere in it by the logic instead of in their vanilla rooms.
- Locked doors **[files]**: the door (`DungeonDoor`, or a `SwitchShutterWithChainLock` shutter) links to its chain
  locks; both locks carry the door's own `DefaultDungeonRoomIndex`, so the map does not say which two rooms a door
  joins. Boss doors use `Obj_DoorChainLock_A_02` (Fire Temple: `Dm_Obj_DoorChainLock_A_01`); every other chain-locked
  door is one small key, and each dungeon has exactly as many as small keys (chests + ground). `Obj_Door_Hinge_A_01`
  is a part of a door. `tools.key_graph propose` guesses the room graph from that (to check by hand: open passages,
  ladders, elevators and holes have no door actor); `counts` then gives the worst-case keys per location.
- Water Temple door layout **[game, 2026-11-22, described by the player; rooms matched in the files]**: the 4
  chain-locked doors are all in the hub (room 0), at the height of a water level, and are only reached with the
  water at that level, except the boss key door. The water is at 3F on entering. Tablets (Zelda's Lullaby): two at
  3F, one in room 17 (sets 1F, no key, beside the Map Chest) and one in room 10 (sets 3F, behind the 2F door); the
  central tower's one (room 1) sets 2F, behind the tower's 1F door. So 2F water needs the tower door. Doors: 3F
  `14915175233807466033` (Y 119.3, towards Dark Link and the Longshot), 2F `2202807660383340401` (Y 111.4, 3F
  tablet), tower 1F `15319553007255647544` (Y 100.8; its 2F exit is the switch shutter `1311186950182408800`),
  boss key wing 1F `8936252369722474095` (Y 100.0, any level). In `key_graph.json` with `water` levels:
  0 keys for the Map / Compass Chests, the key chests of rooms 8 and 18 and Morpha's Heart; 3 for everything that
  needs 2F water (tower, B1, the keys of rooms 4 and 20, GS 1-3); 4 for the Longshot, the boss key and GS 4-5.
  Only 2 chests with no key door hold a key when the map and compass stay in place, so a player could waste both
  keys on the 3F and boss key doors and be stuck, and `own_dungeon` had no safe placement. So the tower door is
  unlocked from the start (`keys.json` `unlocked_doors`): its saved Bool is `#3955751124` (ResetTypeValue 24, like
  the Fire Temple one), set as the door's chain event plays **[game, 2026-11-22, tools.checkwatch]**; `#2781265563`
  (same moment) and `#2864701182`, `#35229712` (normal opening) are ResetTypeValue 8. The key chest of room 20
  (`3693930347660122883`) is a normal location (Red Rupee as its vanilla item): 3 keys for 3 doors. Counts then:
  0 for everything up to 2F water, 3 for the Longshot, the boss key, GS 4-5 and Morpha (the boss door is only
  reached with the water at 3F, which comes back only through the 2F door once lowered); `layout: true`. **Validated in
  game** on a new game (Longshot, 2026-11-22, `small_keys=own_dungeon` test mod): the tower door opens without a key.
- Unlocking a chain-locked door without a key failed **[game, 2026-11-21, 7 tries on the Fire Temple hammer door,
  room 0 -> 15]**: removing the locks (the builder's `__delete` also drops the whole AiGroup that references them),
  swapping the door to the plain `DungeonDoorSingleSetLarge_bda0` module, removing its `PushAirWall_DoorFront`, or
  feeding the locks' `OpenKey` from logic (at creation, `Logic_Alive` edge, pillar destroyed) all leave the door
  impassable (it opens, Link is sent back) or still locked. The door's AI (`Obj_DungeonDoor.root.ainb`) opens through
  an event: after a key, `Common_Dungeon_OpenDungeonDoorSingleChainLockMove` / `UnlockMoveTo` plays
  `EventDoorUnlockChain` before `EventPlayerOpenDoor`; the normal path skips it (untested lead: `NomralEvent` set to
  the chain event). Note: the `ainb` library rewrites `DungeonDoorSingleWithChainLockSetLarge_f25d` 24 bytes shorter
  even without changes, so patch that module in place.
- A chain-locked door's unlocked state is a saved, unnamed GameData **Bool** (not a `Bool64bitKey`: no door or chain
  lock of any dungeon has one). Fire Temple hammer door (room 0 -> 15): `#749909151` (ResetTypeValue 24), set as the
  chain event starts, before `SmallKeyNum` drops **[game, 2026-11-22, tools.checkwatch]**. Writing it true (control
  pipe, with the door still locked and the key kept) then reloading the room leaves the door unlocked **[game,
  2026-11-22]**. Other Bools set at the same time, not needed: `#2695376648` (during the chain event),
  `FireTemple_NaviHelp_Room0_02` (`#3238202950`, end of it), `#2560034628` and `#631556084` (the normal opening
  that follows). So the door is unlocked from the start (`keys.json` `unlocked_doors`, flag set at the new game), no
  key is owned from the start, and its key chest (room 22) is a normal location. **Validated in game** on a new game
  (2026-11-22, seed 2211, own_dungeon keys, adult start in the crater): the hammer door opens without a key. To find
  another door's Bool: run `tools.checkwatch` and open that door with a key.

## Messages (Mals)

- `Mals/<language>.Product.110.sarc.zs`: 16 languages, MSBT in **UTF-8** (byte 0x0C = 0).
- Tags: `0x0E` + group, type, size, data. E.g. color `[0:3:0000]`…`[0:3:ffff]`, price `[2:12:…SimpleShop_Price…]`
  (GameData value inserted), pause `[5:0:]`.
- A dialogue's answers (`ChoiceLabel1 = N`) are the message named `000N` **of the same file**.
- Item names: `ActorMsg/PouchContent.msbt`, labels `<item>_Name`.
- Messages can be added (`msbt.add_messages`, identical rewrite verified).

## Gossip stones and Ganondorf's line **[game]** (2026-11-29, Longshot, test mods)

- 40 stones (`Obj_GossipStone_A_01`, one `_A_02` in adult Zora's Domain) in the overworld maps, child and adult
  copies with the same instance `Name` (`GOSSIP_KOKIRI_FOREST_01`...). Their `Presence` is
  `GossipStoneDisappear.<name>` negated (a stone blown up stays gone). No stone was found in the grotto maps.
- Script `GossipStone` (entry `Talk`): without the Mask of Truth, Navi's remarks (`Talk_*`) and a random common
  rumour; with the mask worn, `InitTalk:InitTalk_GossipStone`, an intro line, then
  `Npc_EventStarter.EventTalkWithInstanceNameLabel` (`MstxtName` = `GossipStone`): the message of
  `EventFlowMsg/GossipStone.msbt` **named after the stone's instance** (`GOSSIP_*`, 40 labels). Each text starts
  with `[0:3:0100][0:2:5000][3:0:0f0000]` (colour 0x0100 = the stones' text colour).
- Setting `hints`: the `Talk` entry starts with the subflow `InitTalk:InitTalk_GossipStone`, then a copy of the
  instance-label talk, then ends (mask or not); the 40 messages are replaced (original leading tags kept, highlights
  `[0:3:0000]` back to `[0:3:0100]`). **Validated in game** (2026-11-29, Longshot): the stones say their hint
  without the mask.
- Ganondorf: `Defeat_Ganon:InsideGanonCastle_Dungeon_BossAppear_1` plays his scene (`EventTransition`
  `Dm_InsideGanonCastle_BossIn`, event 21), then `EventSetBattlePresentationOnPreState` (506). `hints` inserts a
  `SystemTextNPC.EventTalk` (template from `GetPouchContent`, as the way back) between the two, message
  `EventFlowMsg/Enemy_Event:OoTRR_Hint_Ganon`. **Validated in game** (2026-11-29, Longshot, test mod started at the
  boss door): the line shows after his scene, before the fight. That entry is called by the boss door
  (`Obj_InsideGanonCastle_SwitchShutter_A_03`, event `Common_Dungeon_OpenShutterMove:UnlockGanonBossRoomMoveTo0`,
  at (0.1, 171.0, -7.0)); `StartPos_Defeat_Ganon` (retry point) is inside the room, past the door. A test start in
  front of the door: move that StartPos to (0.1, 171.1, -2.0) in `InsideGanonCastle_Dynamic` (`--test-set
  HASH=Translate=[...]`) and in `Banc/BancBasedResource/StartPos.byml`. Not checked yet: whether the entry plays
  again after dying to him.

## Navi's balloons (NaviChat) **[game]** (2026-11-25, Longshot v3.2.0, test mod)

Navi's short lines ("You OK?" after a fall: `Near_18`, `Return000`) are balloons: no scene, Link keeps moving.
- **Asking for one = one GameData write**: the Enum `0x34c5d5f7` (name unknown, not saved, values `None`, `type001` to
  `type511`) set to `type<n>`; `OneShotNaviRequestBallonMessage` (0x28f37a0) does only that, and the game sets it back
  to `None` once shown. From the PC: `Longshot.set_enum(0x34c5d5f7, "type500")` (first Enum writes used live).
- `GameParameter/NaviMgrGlobalParam` (`BalloonMessageParamList`): Enum value hash -> parameter file
  `Game/NaviBalloonMessageParam/*` in `Pack/NaviBallonMess.pack`; 233 of 512 used (`type500`-`type511` free, among
  others). Text: label in `EventFlowMsg/NaviChat.msbt`.
- **New balloons work** (`Return000` copied with another `LabelList`, RESTBL entry, table entry, text added in every
  language). Line of 33 characters fine; `
` fine (two lines in the same box); colour tag (0, 3) fine; a line of 63
  characters runs off the screen (not wrapped).
- Shown about 2 s. A second request replaces the balloon shown. Asked in the pause menu: shown when it closes. The
  write queue refuses writes during a loading. Child and adult.
- **Shown once**: `HavePlayedNaviBalloonMessage.type<n>` (saved Bool) becomes true; set back to false first, it plays
  again. The multiworld bridge uses it to know that a balloon was shown (`IsSetReadFlagIfNoRequest` = false).
- During a fight: shown with `IsNotRequestInCombat` = false (Wolfos, Forest Temple); it follows Navi, so it can be off
  screen when she is behind the camera.
- 271 free balloons that no script, AI or map asks for: `mw_navi.NUMBERS` (some unused ones are asked for, e.g. 118).
- Not tested: a target lock, a scene, or with Navi away.

## Kokiri Forest

- Door of Link's house (`Obj_Kokiri_Door_A_01`, the only actor of this type): it plays `Dm_Kokiri_0045` (discovery of
  the forest) when opening, ignoring the "already seen" flag. Flag `KokiriForest_LinkHouseDoor_Open` true at the
  start: door open, no scene **[game]**. (Removing the door leaves an invisible wall; emptying `OpenEventName` keeps it
  from opening.)
- First-discovery map of a location: `IsVisitLocation.<location>` true = already discovered **[game]**.

- Blockers: `Npc_Kokiri_007_Child` (exit towards the bridge), `Npc_Kokiri_Mido_Child` (Deku Tree), invisible walls
  `FldObj_AirWall_Player_GenerateNavMesh` present depending on `KokiriForest_Npc_Kokiri_007_Child_Blocker_00` /
  `KokiriForest_Npc_Kokiri_Mido_Child_Blocker` (true at the start) **[game]**.
- Interruptions: Kokiri on the roof = event request `KokiriForest_Kokiri_011_StopInFrontOfShop_00` (made absent)
  **[game]**; shield tutorial = sub-flow called by the shopkeeper after the purchase (`Npc_Kokiri_001_Shop_Child` ->
  `Npc_Kokiri_010_Child:DekuShield_TutorialTalk`) **[game]**.
- Saria at the bridge (`Dm_Kokiri_0155`) gives the Fairy Ocarina through an inventory action.
- **Saria absent from Sacred Forest Meadow** (seen in game 2026-11-28, Longshot, `skip_child_zelda` + open forest,
  daytime). Her creation is fine (module `SacredForestMeadow_Child_Prefab_3265`: ActorLogicNpc created by
  `DoorOfTime_IsAfter_Step01_Exp` alone, code 12 = "at or after"). Her AI schedule is in the **base** RomFS only
  (`Component/AIScheduleParam/Npc_Kokiri_Saria_Child_SacredForestMeadow`: sits all day) **[files]**. Cause: her pack
  `Npc_Kokiri_Saria_Child_SacredForestMeadow` takes its NpcSpecialParam from the village Saria's
  (`Npc_Kokiri_Saria_Child.game__npc__NpcSpecialParam`), whose `OffScreenWarpList` warps the actor off screen to
  (-18.86, 110.05, 1.06) while `Npc_Kokiri_Saria_Child_WarpStandby` is true, then sets
  `Npc_Kokiri_Saria_Child_WarpDone`. That point is the village spot of `Npc_Kokiri_Saria_Child_OcarinaHolder`; in the
  meadow it is inside the maze cliffs. `KokiriForest_Child_Level_All_02_5b4e` sets WarpStandby once `Dm_Kokiri_0060`
  is seen and Link is outside the areas near his house (false inside them). Normally the village Saria warps there and
  sets WarpDone long before the meadow Saria exists. With `Goto_HyruleCastle` = Complete from the start (Zelda
  skipped or door open, forest open), the village Saria is deleted first (module `..._Saria_Child_a766`), so
  WarpDone stays false and the meadow Saria warps instead (reported save: WarpStandby = 1, WarpDone = 0) **[files]**.
  Fix: her own NpcSpecialParam takes the grandparent (`Npc_Kokiri_WC_Common`) as `$parent` and copies the other
  fields, so it has no warp list (`world.SARIA_MEADOW_NO_WARP`, applied to every mod). **Validated in game**
  (2026-11-28, Longshot, control pipe): with WarpStandby true and WarpDone false, she stays on her stump, WarpDone
  stays false, and she gives her song (that save's state is not known; a new game kept failing, see below). Not used:
  setting WarpDone at the start, because module `a766` would then
  create the ocarina-holding Saria in the village (WarpDone and the forest stone before `GoToWarpPoint`).
  Pitfalls met on the way: the first build crashed the game in the meadow (`GeneralFormatAsync_`, write to guest
  0x10). The file grew from 196 to 348 bytes and its own RESTBL entry inside the pack was not raised;
  `ModBuilder._write_packs` now raises it (`_raise_inner_entry`). Then a test with the mod reinstalled while Longshot
  was running still showed no Saria (the size table is read at boot): restart Longshot after every install.
  **Main cause [game, 2026-11-28, Longshot, control pipe]**: on a new game with `skip_child_zelda` (forest open), save
  and memory at `DoorOfTime = Step01`, `Goto_HyruleCastle = Complete`, Zelda's Letter owned, Saria was absent **with no
  mod at all**, and Link walking out of and back into her song's event area (`Area_0b11`, module `_bbc3`) started
  nothing: `DoorOfTime_IsAfter_Step01_Exp` (op 12 on the enum) is false at Step01, so op 12 is most likely "strictly
  after" (not verified in the code: memory writes to test Step02 were not allowed). Every `*_IsAfter_<step>_Exp` may
  then mean "past that step". Fix: both meadow modules read `OoTRR_HasZeldaLetterSaria_Exp` = `IsGet.Item_ZeldaLetter`
  OR the game's expression (`world.SARIA_MEADOW_*`, all mods), as the logic (`Song from Saria`: child + letter)
  **[game]** (2026-11-28: on the stump, her song's event starts). Also found: `Longshot.get_enum` read the enum's default (+0x18) instead of its current
  value (+0x1c); fixed.

## Door of Time, sword, time travel

- Quest `DoorOfTime` = GameData Enum without a known name, hash `931730378` (NotReady, Ready, Step01… Step06,
  Complete). The door (module `Market_Common_f252`) is open if the step is **≥ Step06**.
  `Market_Child_TimeTempleDoor_Opened` only skips the animation **[game]**.
- The remake counts **the Goron Ruby and the Zora Sapphire** for the door (`DoorOfTime_CheckStoneNum`).
- The child Market drawbridge is controlled by `IsHyruleFieldBridgeClose`: `DoorOfTime_CheckStoneNum` sets it true
  (raised), while `DoorOfTime_Escape` sets it false. The randomizer keeps it false on new games and changes the
  raising event to false. The bridge actors (`Land_HrlField_DrawBridge_A_01/_02`) and their logic module
  `HyruleField_Child_Prefab_0ce5` must stay vanilla: deleting the raised actor (and with it the module) left an
  invisible wall where the raised bridge stands **[game]** (2026-11-26, door open). Retest after 3 child dungeons.
- The moat ocarina (`Obj_Ocarina_Time_A_01`, module `HyruleField_Child_Prefab_91f9`) only exists at step **=
  Step04**; picking it up runs `DoorOfTime:DoorOfTime_GetOcarinaOfTime` (scene `Dm_MelodyGet_Time`). Open door:
  module changed for Step06 + "3 stones" presence + direct gifts in the script **[game]**.
- Native menu: the door opens by setting the Enum to Step06 at the start of the game (function `0x3e0980`); a hook on
  the quest step change (`0x2cf54a0`) prevents any going back. The moat module creates the ocarina "after Step03"
  instead of "= Step04", to work with the door closed or open. Door open (On) and door closed + empty moat (Off)
  validated **[game]** (2026-11-10); moat ocarina with the 3 stones not tested yet with the native menu.
- Rauru: the first sword pull checks `HavePlayedEvent.Dm_TimeTemple_0040`; marked as seen -> direct travel, the
  reward in Link's pocket is given at the start **[game]**.
- Returning to child: `Market_Adult_Prefab_89da` requires `SageOfForest_IsCompleted_Exp` (Forest Temple done).
  Replaced by an always-true expression if `free_time_travel` **[game]**. Native menu: the module reads
  `OoTRR_FreeTimeTravel_Exp` (saved flag `OoTRR.FreeTimeTravel`, set by the menu, OR
  `SageOfForest_IsCompleted_Exp`) **[game]** (2026-11-10).
- `ReplaceEquipmentForEraChange` equips the Kokiri Sword when going back to child even without owning it: guarded
  by a pouch query (`_guard_era_sword`) **[game]** (2026-11-12).

## Child Zelda and day / night cycle

- Meeting Zelda (`Goto_HyruleCastle:Goto_HyruleCastle_MeetZelda`) moves the quest `Goto_HyruleCastle` to `Complete`
  (enum hash 3683238313, found in `Goto_HyruleCastle_IsCompleted_Exp`) and `DoorOfTime` to `Step01`.
  `skip_child_zelda` (and the open door) set these states at the start, so that time flows as after Zelda
  **[files]**; this was not enough: see `HyruleField_ArriveEntrance` below.
- **Frozen light in the child field [files]**: `WorldParam/HyruleField_Child` has a `ConditionEnvTimePalette`
  (`GameDataCondition: HyruleField_ChangeENV`) towards `MainField_Bluesky_First` (`Pack/EnvPalette.pack`), copy of
  `MainField_Bluesky` with `IsForceMainLight: true` (fixed sun, elevation 18°): while the flag is true, the lighting
  no longer follows the time. Set true when leaving the forest (`Goto_HyruleCastle:KokiriForest_ArriveLostWood`,
  step 182), reset to false by the owl at the field entrance (`Goto_HyruleCastle_Kaepora_00`, step 181, then
  `Event_RebuildConditionEnvTimePalette`). The owl is only requested (module `HyruleField_Child_Prefab_de5f`: player
  in the area, `Dm_HrlField_0010` not seen, quest `Goto_HyruleCastle` at Step01) in a normal game: step 182 is
  skipped (`world.FIELD_FIRST_PALETTE_STEP`).
- **Clock held at 15:00 [game]** (2026-11-25): while `HavePlayedEvent.Dm_HrlField_0020` (Impa leads child Link out of
  the castle, reached from Zelda's courtyard, `DoorOfTime` event 1, which does not test the flag) is false, the time
  advance (main 0x3cdf70) clamps the clock at 54000 s: night only came with the Sun's Song. Clock read in Longshot
  (about 120 s per real second): stops at 15:00 with the flag false, passes 15:00, night and midnight with it true. Set
  from the start in all settings (`world.NIGHT_FLAG`) and at every change of age for older saves
  (`ReplaceEquipmentForEraChange`, **[files]**). Other readers: the owl at Zora's River (also wants Saria's Song scene),
  lines of two Market characters.
- **Castle quest with Zelda skipped and the forest not open [files + game]** (2026-11-27): `Goto_HyruleCastle` has
  the steps NotReady, Ready, Step01, Step02, Step02_01, Step03, Step03_01, Step03_02, Step04, Complete. `Complete`
  moves Mido, Saria and the Kokiri (they all read `Goto_HyruleCastle_IsCompleted_Exp`), so with the forest not open it
  starts at `Step04` (`world.MALON_HOME_QUEST`). Malon and Talon read `Goto_HyruleCastle_IsAfter_Step03_02_Exp`
  everywhere: map presences (courtyard Malon negated; ranch Malon and Talon), Malon's AI schedule (`Act_Song` at the
  ranch, `Act_Malon_Sleep` at night; `Act_SitChair_Wait` before), Talon's house door (`LonLonRanch_Child_NoTerrain_Prefab_3f29`,
  `_72fc`), Ingo, ranch and market dialogues. Marking only the ranch actors present left Malon sitting as at the castle
  and Talon's door shut (seen in game). Step04 readers: `HyruleCastle_Prefab_941f` requests the Zelda meeting
  (`HyruleCastle_Goto_HyruleCastle_MeetZelda`, EventRequestActor 9854201107877740182) while the quest equals Step04,
  made absent; the owl (`HyruleField_Child_Prefab_de5f`, deleted after Step01); the shop Kokiri (`_20f6`, already
  removed); `Entry_LonLonRanch` (after Step04). **Validated in game** (2026-11-27: Malon sings at the ranch, Talon's
  door open, nobody at the castle).
- **Malon and Talon back at the castle [files + save]** (2026-11-27): besides the first courtyard Malon
  (`Goto_HyruleCastle_IsAfter_Step03_02_Exp` negated) and Talon on the crates (`DoorOfTime_IsAfter_Step01_Exp`
  negated), `HyruleCastle_Static` has a second pair by the wagon (`Npc_Hylia_Malon_Child` 8238628486503174655,
  `Npc_Hylia_Talon_Child_SecondTime`) shown by `IsMalonAppear_HyruleCastleSecondTime` (`Market_Child_Static`: same with
  `IsMalonAppear_Market`). It is the remake's reminder to fetch Epona's Song: leaving Dodongo's Cavern / Jabu-Jabu
  (`Dm_SY_BancChange_EscapeDungeon`) runs `SubEvent_GetEponaSong:GetEponaSong_StepCheck`, which, while
  `IsArrived_LonLonRanch_AfterMalonAppear` is false and `Get_StoneOfFire` is complete, sets the castle flag (no
  Sapphire yet) or the market one. Talking to them or first entering the ranch clears it. The arrival flag is only set
  by `Entry_LonLonRanch` (quest after Step04) and module `HyruleField_Common_5e73` (quest after Step03_02, in the
  ranch); with the forest closed the quest stays at Ready, so seen in a save right after Dodongo's Cavern. Set true at
  the start in all settings (`world.MALON_REMINDER_OFF_FLAG`); **validated in game** (2026-11-27, with the Step04 start).
- **The Deku Tree's blue warp takes the castle quest back [files]** (2026-11-29, reported in game: door open,
  forest closed, Malon back in the castle courtyard and gone from the ranch): `Dm_SY_BancChange_EscapeDungeon:Warp_Kokiri`
  event 21 moves `Goto_HyruleCastle` to Step01 (`IsIgnoreCompletedChallenge` only spares a Complete quest). With the
  Step04 start the PC mod skips that step (`world.MALON_HOME_STEP_BACK`); the native menu's step hook already blocks it.
  **[game + save]** (2026-11-29, test seed): still Malon in the courtyard; the save had the quest at Step02_01. The
  quest's own script moves it back too: `Goto_HyruleCastle_EntryMarket` (event 22, Step02_01) runs on entering the
  Market; the field owl (event 1, Step02), `_AfterMalonAppear` (event 18, Step03) and Navi's step start (event 38,
  Step03_02) would too. With the Step04 start all four are skipped (`world.MALON_HOME_STEPS_BACK`).
- **Owned horse (Epona) [files]**: Epona's Song (`Dm_SY_Ocarina_EponaSong:EponaSong`) as adult asks
  `EventQueryHasOwnedHorse`, then `EventQueryIsCurrentSceneEnableRide`, and calls the horse with
  `EventCreateAndCallOwnedHorse`; without an owned horse it only calls the ranch Epona inside the fence
  (`LonLonRanch_GambleRace_IsInsideFence`); as a child it always calls her over. Winning Ingo's race registers her
  with `Animal_Epona_Adult.EventCopyAndRegisterOwnedHorse` (`Get_Epona:Sub_Get_Epona_EscapeRanch_*_Warp`), which
  fills the `OwnedHorseList` struct (one horse, members: `ActorName` String64Array, `Name` WString16Array,
  `Familiarity` FloatArray, `Saddle` / `Mane` / reins EnumArrays, `Body` and `Hair` structs, `ColorType`, `Speed` and
  other IntArrays, a BoolArray, a UInt64Array). Epona's `HorseParam` has `InitFamiliarity` 1.0; her look and stats
  come from her own actor. The randomizer sets `ActorName` = `Animal_Epona_Adult`, `Name` = `Epona`, `Familiarity`
  = 1.0 at the start (`world.EPONA_OWNED_FLAGS`), so the logic's `can_ride_epona` (adult + Epona's Song) holds
  without the race. The `Get_Epona` quest is untouched (its first steps are child Malon's). **Validated in game**
  (2026-11-28: adult, Epona's Song in Hyrule Field calls her and she can be ridden; the other members left at their
  defaults).
- `IsWorldTimeStop` / `IsDisableTimeProgress` are event settings (EventSetting), not a global state.
- **Time only flows after `HyruleField_ArriveEntrance` [game, native trace]**: 0x345c020 freezes the time unless
  `Meet_DekuTree` is at Ready, or `HyruleField_ArriveEntrance` is true and `HrlField_HasEnteredFirstTime_Adult` false
  (set by `Dm_TimeTemple_0055`, cleared on arrival in an area by `Dm_SY_BancChangeArrive`). Frozen time = time
  requests ignored (Sun's Song: visual night only). The flag comes from the owl (`Goto_HyruleCastle_Kaepora_00`): set
  at the start, **validated in game** (2026-11-12). Observed speed: about 2 game minutes per second.
- **Frozen again after the first awakening as an adult [files]** (2026-11-25): 0x345c020 (decompiled) reads quest
  `Meet_DekuTree` (hash 0x4dbca27f, Ready 0x17bfaa46), then `HyruleField_ArriveEntrance` (0x804aec99), then returns
  `HrlField_HasEnteredFirstTime_Adult` (0x8592aa82) as "frozen". Sheik's scene `Dm_TimeTemple_0055` (played from
  `AllSage:Market_Adult_AllSage_Start` after `Dm_TimeTemple_0050`, entry `Ready`, step 183) sets the flag. The only
  step that clears it is `Dm_SY_BancChangeArrive:Dm_SY_BancChangeArrive_HyruleField_02` (step 424), and only
  `Market_Adult_Static` uses that entry (the Market gate to the field, as an adult). With warp songs or a return to
  child, the clock would stay frozen everywhere. Step 183 is skipped in all settings (`world.ADULT_TIME_FREEZE_STEP`),
  and the flag is cleared at every change of age (`ReplaceEquipmentForEraChange`). No other script, map or logic module
  uses it. **To validate in game.**
- **Fixed sun in towns [files], vanilla**: `WorldParam/FixedField` sets `IsSolarMotion: false`. Market, Kakariko,
  Graveyard, Hyrule Castle, Zora's River, Gerudo Valley, Death Mountain Trail, Desert Colossus, Zora's Fountain and
  Gerudo Fortress inherit it. There the sun and sky stay still while the clock and the time-of-day colors
  (`ResEnvPaletteTimeTable`) keep changing (user report 2026-11-25: the sky does not move, the cycle works). The mod
  does not touch WorldParam.
- Other ways the clock stops (0x3cc480 -> 0x3cdf70): a running event whose `GameFunctionSetting` keeps the default
  `IsWorldTimeStop` (flowchart and timeline events). NPC, SubEvent and NoPause lists use `KeepWorldTimeRunning`.

## Gerudo Fortress carpenters **[files]** (2026-11-16)

- The 4 carpenters are `Npc_Hylia_013_Adult` .. `016_Adult` (GerudoFortress_Adult_Static), each in a cell behind
  `Obj_Gerudo_SwitchShutter_A_03` and guarded by a `Enemy_MiddleBoss_GerudoThief*` that drops
  `Obj_Dungeon_SmallKey_GerudoFortress_0N`. Per carpenter: Bool `GerudoFortress_Saved_Npc_Hylia_0NN_Adult` (set by
  `Common_Dungeon_OpenDoorChainLockMove`, read by the `Logic/GerudoFortress_Common_Level_CarpenterSet_*` AINB
  modules), `GerudoFortress_DestroyGerudoThief_Npc_Hylia_0NN_Adult` (thief defeated).
- Opening a cell: `SageOfSpirit_RescueCarpenter:Check_NumOfCarpenterHelped` adds 1 to the Int
  `GerudoFortress_Meet_FourCarpenter_NumOfCarpenterHelped` (default 0) and -1 to `..._02` (default 4), then
  `StepCheck_Clear` reads the first: 1, 2, 3 = Navi says how many are left; 4 = `Meet_FourCarpenter_ClearEvent`
  (SageOfSpirit: scene `Dm_Gerudo_0025`, which gives `Item_Token_Gerudo`, then quest `SageOfSpirit` Step02).
  The counter is also read by `Npc_Hylia_012_Adult` (the carpenter boss, Gerudo Valley) and `Dm_Gerudo_0020`.
- Setting `gerudo_fortress = fast`: both counters start at 3 / 1 (start flags), so the first cell opened gives the
  card. **Validated in game** (2026-11-16, test mod OoTRR-essai: one carpenter freed, then the card scene gave the
  seed's item, `Item_ScrubBusinessSeed` with `gerudo_card = random`).
- The rescue needs quest `SageOfSpirit` at `Step01`, set by the carpenter boss (`Npc_Hylia_012_Adult`,
  entry `GerudoValley_StopInFrontOfGerudoFortress`: he stops Link in front of the fortress, coming from the
  valley). **[game]** (2026-11-16, test mod started inside the fortress): without it a carpenter only says his
  after-rescue lines (`Npc_Hylia_016_Adult` Talk_104 / 105, horseback archery) and no thief appears. So the adult
  start point "Gerudo Fortress" (`data/spawns.json`, `GerudoFortress_FromGerudoValley`) may leave the card
  unobtainable until Link walks back through the valley; not handled by the logic yet.

- **The Gerudo card is the membership [files]** (2026-11-29; reported in game: the card did nothing, only the
  rescue did). In the game, "member" = quest `SageOfSpirit` past Step01 (`Dm_Gerudo_0025` moves it to Step02). The
  guards' alarm is `ActorLogicNpcSecurityGuard.EnableSecurityGuard`, on while the quest is at Step01 or before
  (`HoldChallengeCurrentStepCheckOrder` SageOfSpirit Step01 in `GerudoFortress_Common_178b`, `_1d80`,
  `Level_Exterior_01_a401`, `Room_02_5d06`, `Room_05_ee1c`, `Room_06_ade9`, `MiniGame_HorsebackArchery_8380`); the
  capture scene `SageOfSpirit:GerudoFortress_GotoPrison_Alert` asks `SageOfSpirit_IsAfter_Step01_Exp` (events 174,
  230). These now read `OoTRR_HasGerudoCard_Exp` / `OoTRR_NoGerudoCard_Exp` (`IsGet.Item_Token_Gerudo`;
  `world.GERUDO_CARD_LOGIC_GRAPH_EDITS`, also HBA's start area). The desert gate (`Obj_Gerudo_SwitchShutter_A_01`,
  flag `Gerudo_phantomdesert_gate`) is opened by `Npc_Gerudo_006`'s talk, the training ground door (`_A_02`,
  `GerudoTrainingGround_Gate`) by `Npc_Gerudo_004`: both are guards, reachable once the alarm is off. The rescue
  keeps the quest (`CarpenterSet_*` modules, thieves, the card giver `Common_58a8`), so the card check stays possible
  with the card in hand. `Npc_Gerudo_006`'s first talk moves the quest to Step02 (event 4): skipped, otherwise a card
  holder talking to her before the rescue would lose Step01 (thieves, check). Not yet validated in game.
  **[game]** (2026-11-29): the guards stopped catching Link, but the training ground guard could not be talked to.
  Each guard's AI schedule (`Component/AIScheduleParam/Npc_Gerudo_*`, loose files) has a `ConditionalSchedule`
  entry for the member mode (friendly, talkable) under `SageOfSpirit_IsAfter_Step01_Exp`; otherwise the default
  "watch for intruders" schedule. These read the card too (`world.GERUDO_CARD_SCHEDULES`,
  `ModBuilder._write_schedule_flags`); the carpenter boss's (`Npc_Hylia_012_Adult`) keeps the quest.
  A schedule entry may have `IsReverseCondition: true` (it applies while its flag is false): the training ground
  guard's (`Npc_Gerudo_004`) member entry is reversed, i.e. her non-member mode, without a talk event; with the card
  she uses her default schedule (talk). **[game]** (2026-11-29): with that entry pointed at an always-false
  expression (misread as the member mode) she never talked. BoolExp code 12 + 2 is "Enum strictly after"
  (`Goto_HyruleCastle_IsAfter_Step03_02_Exp` holds at Step04), code 1 + 2 equality.

## Age and starting point

- Changing era (`Market_Child_Field_ChildToAdult` / `Market_Adult_Field_AdultToChild`) = sub-flow
  `ReplaceEquipmentForEraChange`, flag `Sequence_IsChildhood` (true = childhood), then `EventReserveBancChange`
  towards the other era's map (`Market_Adult` / `Market_Child`) **[files]**.
- Adult start: `Sequence_IsChildhood` false at the start, teleport to the Temple of Time (`Market_Adult` /
  `LightPrelude`), `Weapon_Sword_Master` given; Door of Time open and free time travel forced (otherwise the child
  is only reachable after the Forest Temple, itself unreachable without Saria's Song learned as child) **[files]**
  (to test in game).
- Spawn points: `StartPos` actors (`Name` field) of the maps; selected list in `data/spawns.json` (33, outside
  dungeons). Native menu: the intro reads the integer `OoTRR.Spawn` (written by the module at generation) and
  reserves the matching map change **[files]**. The `random_spawn` setting was removed (the logic
  assumed a fixed start); the list still serves the adult start.
- **`EventQueryGameDataIntBranch`: 16 cases at most (strong hypothesis).** With 34 cases, value 22 led to case 15
  (seen in game: arrival in front of Jabu-Jabu instead of the Temple of Time). The spawn point now goes through two
  queries (tens `OoTRR.SpawnTens`, units `OoTRR.SpawnUnits`). Deku Scrub prices (20 values) too:
  `OoTRR.Price.<token>` (tens) and `OoTRR.PriceUnits.<token>` (units) of price / 5 **[files]**.
- Starting consumables **[game]** (2026-11-11): the maximum quantity comes from a bag (`ExpansionMaxNumActor`:
  `Item_StickBag_Small` 10, `Item_NutBag_Small` 20; maximum 0 without a bag). Adding the item does not count its
  quantity: small bag, then the item, then the stock written to `PouchData.<item>.StockNum`.
- The logic assumes that Root (back to the starting point) stays reachable, as for Link's house (not verified: the
  remake may resume the game where it was saved).

## Boss rewards

- Given by scenes that name the item: `Dm_Kokiri_0130` (emerald), `Dm_DeathMtTrail_0025` (ruby),
  `Dm_ZoraFountain_0030` + `Dm_InsideJabu_Jabu_0030` (sapphire), `Dm_Awake_<X>_Get` (medallions, also in `.110`
  version). Replacing the name in these scenes changes the reward (validated for the emerald) **[game]**.
- Native menu: hook on the inventory add `0x110d570`; an event gift (reason 7) of an original reward is replaced by
  the seed's one. Validated for Link's pocket at the start (Light Medallion -> Zora Sapphire) **[game]** (2026-11-10);
  boss scenes: same mechanism, not tested. Disabled while giving starting items (otherwise a starting medallion was
  replaced as well) **[game]** (2026-11-12). Reasons seen: 7 = event, 8 = starting equipment (wallet, tunics).
- The native module now forces the Key Items tab title open from the start (hook 0xa6ab50) **[files, not yet validated
  in game]**. The separate content hook (0x181160) remains reward-gated; before a stone or medallion, the screen may
  still say "Unavailable right now".
- Without the module, the tab and its screen open only if an item of `StoneArray` in
  `UI/Pouch/PouchTable/PouchTable.game__ui__PouchTable.bgyml` is obtained (`IsGet`, re-read each time the menu opens:
  adding then removing a stone closes it again). Every build appends the `MedalArray` entries to `StoneArray`, so a
  medallion alone opens it, with no false stone and no duplicate in the nine slots **[game]** (Longshot v3.2.0,
  2026-11-30, flags set over the control pipe, child and adult). Not tested: Fritchii / Eden, with the native module.

## Rainbow bridge

- Module `GanonCastle_Level_Field_00_Prefab_14ba`: the scene `GanonCastle_Adult_Field_Rainbow` (script
  `Defeat_Ganon`, moves the quest to Step01) triggers if `Defeat_Ganon_IsAfter_Ready_Exp` AND NOT
  `Defeat_Ganon_IsAfter_Step01_Exp`; the bridge (`Obj_GanonCastle_Bridge_A_01`) only exists once the scene is seen
  (`HavePlayedEvent`). **Only replace "Ready"** with the randomizer's condition: replacing both prevents the scene,
  hence the bridge **[game]** (native menu, "open" condition, 2026-11-10). Native menu: saved flags
  `OoTRR.Bridge.<condition>` set at the start.
- The game's BoolExp expressions: 26 elements at most; long conditions are split into sub-expressions (precaution,
  limit not verified).

## Ganon's Castle trials **[files]** (2026-11-23)

- Each trial ends with the script `Defeat_Ganon:InsideGanonCastle_Dungeon_BarrierRemove_<Trial>` (Forest, Water,
  Shadow, Fire, Light, Spirit): Bool `InsideGanonCastle_Dungeon_BarrierRemove_<Trial>` = true, Int
  `InsideGanonCastle_Dungeon_Barrier_Count` (default 6) - 1, then `..._BarrierRemove_All`: at count 0,
  `InsideGanonCastle_IsAllBarrierClear` = true, scene `Dm_InsideGanonCastle_0090`, quest `Defeat_Ganon` Step04; last,
  `InsideGanonCastle_Dungeon_SeeBarrierGuide` = true.
- Readers (scan of `Logic`, `Event`, `Banc`, GameData expressions, actor packs), all plain saved state:
  `InsideGanonCastle_Level_Room_01_Prefab_75af` deletes the tower barrier (`Obj_GanonCastle_Barrier_A_01`) while
  `IsAllBarrierClear` is true (its pots need `HavePlayedEvent.Dm_InsideGanonCastle_0090`); `..._Room_01_Prefab_4ab0`
  clears the main room at count 0; `InsideGanonCastle_Common_e780` removes each trial's flames and light beam;
  each trial's last room deletes its core (the Light Arrow target) and does not start the scene again;
  `..._Room_01_Prefab_e183` creates an elevator area once scene 0090 is seen.
- Explanations: `SeeBarrierGuide` false -> Rauru's scene (`Dm_InsideGanonCastle_0005`) at the first trial door opened;
  `HavePlayedEvent.GanonCastle_Dungeon_SeeTowerBarrier` false -> the tower scene (`Dm_InsideGanonCastle_0003`) at the
  castle's first door, which moves the quest to Step03 (its text shows the count).
- Setting `skip_trials`: start flags = the state after the six trials, both explanations included (`TRIAL_FLAGS`), and
  the rainbow bridge scene moves the quest to Step04 instead of Step02 (only `Step02` of the script). **Validated in
  game** (2026-11-23, Longshot, test mod OoTRR-essai: bridge and quest text, tower barrier gone, tower up to
  Ganondorf, a trial room, saved and reloaded).

## Tower collapse **[files]** (2026-11-24)

- Ganondorf beaten: `Defeat_Ganon:InsideGanonCastle_Dungeon_BossDie_1` (quest `Defeat_Ganon` Step06) reserves the map
  change to `CrumblingGanonCastle` (`CrumblingGanonCastle_StartPos`, boot event `CrumblingGanonCastle_Arrive`).
- The escape has its own quest (`EscapeFromCrumblingGanonCastle`, Step01 - Complete) and script of the same name. Its
  last door (`FieldAndDungeonEntranceEventRequestActor` BackEntrance) leads to `FinalBattleField`
  (`FinalBattleField_Entrance`, boot event `InsideGanonCaslte_Dungeon_Escape`, misspelt in the game: temporary save,
  Step07); the way out sets `FinalBattleField_ChangeENVForBeforeBattle`.
- Outside the tower, only the scene `Dm_InsideGanonCastle_0180` names the escape quest; the tower has 9 pots and no
  chest. The fight starts when Link walks into the arena (`InsideGanonCastle_Dungeon_BossAppear_2`, Step08).
- Setting `skip_tower_collapse`: the map change after Ganondorf takes the values of that last door, and the flag above
  is set; the escape quest is left untouched. **Validated in game** (2026-11-24, Longshot, test mod OoTRR-essai with
  `skip_cutscenes=safe`: both fights, up to the credits; the retry after dying to Ganon was not reported).
- Ganon's final blow (Master Sword, Y): `Defeat_Ganon:InsideGanonCastle_Dungeon_BossDie_2` (not in the dream world:
  `DreamBossStage:Rematch_Ganon_demo`) sets the Bool `FinalBattleField_DefeatGanonStart` first, then loads the staff
  roll, plays `Dm_FinalBattle_BossOut`, the sages' scenes, `EventTriggerDeathSignal`, quest `Defeat_Ganon` Complete,
  `Dm_Ending_0000`, `Dm_StaffCredit_0000`, and changes map to `Demo_ShootingLocation_Tapestry_ED`. The multiworld /
  Archipelago goal (`mw_longshot.GOAL_FLAG`). The only other writer is the dream world's rematch
  (`DreamBossStage:Rematch_Ganon_demo`, maps `Banc/DreamWorld/*`): true at the blow, false again at the end. **[files]** (2026-12-07)
- `Banc/BancBasedResource/StartPos.byml` holds a copy of every `StartPos` (position, rotation) per map: a start point
  moved for a test was changed in both.

## Ganon's Castle boss key condition **[files]** (2026-11-23, not validated in game)

- The boss door locks (`Obj_DoorChainLock_A_02`, Fire Temple `Dm_Obj_DoorChainLock_A_01`) run
  `AI/BossDoorChainLock.root.ainb`, which reads the boss key with `QueryDungeonIsGetBossKey` (dungeon of the current
  map).
- `TriggerGameDataSetBoolTrue` (logic modules) can write a member of `DungeonInfo`: the game does it for
  `DungeonInfo.WaterTemple.IsGetCompass` (`WaterTemple_Level_Room_03_Prefab_d37d`, node 14).
- Setting `ganon_boss_key`: `InsideGanonCastle_Level_Room_01_Prefab_4ab0` (main room, always crossed to reach the
  tower) gets 3 nodes: the condition's expression, an AND with "Link is in this room" (copy of the module's own AND,
  which clears the room at barrier count 0), and a `TriggerGameDataSetBoolTrue` of
  `DungeonInfo.InsideGanonCastle.IsGetBossKey` (`ainb_graph.set_flag_in_room`). First nodes added to a logic module by
  this project: its RESTBL entry is raised like those of the edited actor AIs.
- In a logic module a node input with several sources (`OperateAND.BoolMulti`) has one plug only, to the first node of
  its queries (every two-source AND of the game's modules).

## Boolean expressions (GameData `BoolExp`)

Postfix notation: `0` Bool flag, `10` another expression, `1`/`12` Enum (equal / from) followed by `2` value, `15`
integer + `16` constant (equality), `3` AND, `4` OR, `5` NOT. New ones can be added (not saved, the save size does
not change) **[game]**.

## Cutscenes

- `HavePlayedEvent.<scene>` true at the start -> the scene is considered seen **[game]**.
- Some scenes are played without a check (intro: `OpeningEvent` -> `Dm_Kokiri_0000/0030`): the step that plays them
  is skipped (`skip_event_steps`) **[game]**.
- Generated list: `ootrr/data/cutscenes.json` (`python -m ootrr.tools.cutscenes`).
- **Which cutscenes the player can skip (+ / X)** is decided per event in RSDB `EventSetting` (one row per event,
  `__RowId` = event name): its `EventSettingComponentList` (`Event/EventSetting/EventSettingComponentList/*.bgyml`,
  `$parent` lists inherited) must have the category `TimelineEvent`, and must not contain the component
  `SkipSetting/DisableSkip` (`IsDisableSkip: true`). Flowchart events (`FlowchartEvent`, `NPCTalk`...) are never
  skippable. Result: 100 skippable timelines; 8 timelines with `DisableSkip` (`Dm_Kokiri_0000` tapestry narration,
  `Dm_StaffCredit_0005`, `Dm_Title_*`) **[files]**. Lists in `cutscenes.json` (`game_skippable`, `game_no_skip`).
- A timeline is played by an `EventSystemActor.EventTransition` step of a parent script (`EventName` = the scene,
  `FadeInTypeEventEnd` 2 = the parent fades back in itself, 0/1 = the timeline does). Timeline files (`Dm_*.bfevfl`
  without flowchart, plus `_Env` / `_Effect`) only hold presentation (camera, animations, voices, fades, environment
  `EventWorldManagerController`), except: `EventTrigger_SetTime` (`Dm_HrlField_0005/0060`, `Dm_Kakariko_0030/0040`,
  `Dm_ZoraFountain_0020`), boss music (`*_BossIn`), heart refill and Navi (`Dm_InsideGanonCastle_BossIn`), credits
  **[files]**. After a transition, parents often ask `EventQueryIsEventSkipedMostRecent` (camera reset only).
- `HavePlayedEvent.<timeline>` is read by maps (presence), logic modules (`HoldGameDataHavePlayedEvent` by
  `EventName`), AI schedules and scripts: e.g. `Dm_Kokiri_0050` (Kokiri Forest), `Dm_LakeHrl_0020` (lake water),
  `Dm_DodongoCave_BossOut` (Gorons), `Dm_Kakariko_0025` (Death Mountain) **[files]**. So a skipped timeline must still
  set its flag.
- **A flag set up front is not the same as the scene played [game, 2026-11-22]**: with
  `HavePlayedEvent.Dm_FireTemple_BossIn` true from the new game (it was in the "skippable" list), the floor between
  Volvagia's door and the arena (`Obj_FireTemple_SinkFloor_A_02`, room 33, boss group of
  `FireTemple_Level_Room_26_Prefab_80f5`, which plays that scene) never appears and the boss cannot be reached.
  With the flag false, it appears (the 9 Gorons' flags play no part). So `tools.cutscenes` no longer marks as seen a
  scene that a logic module names (`logic_played`, 26 scenes: `Dm_Deku_BossIn`, Hyrule Field, Ganon's Castle...):
  they play as in the original game. Replacing a transition in a parent script (`timeline_skips`) is kept: it sets
  the flag when the scene would have played.
- `skip_cutscenes=safe` (and the in-game menu): in each parent script, the transition step of a skippable timeline is
  replaced with `HavePlayedEvent.<scene> = true` (+ a fade-in when `FadeInTypeEventEnd` != 2), see
  `ModBuilder._skip_timelines`: 81 scenes in 21 scripts (boss defeats, sages' awakenings, Ganon's castle, Epona,
  Sun's Song, Door of Time...) **[files; to validate in game]**. Still played (`timeline_kept`): ending and credits,
  the last two Ganondorf / Ganon fights, `Dm_InsideGanonCastle_0110` (AI schedule), and the five scenes that set the
  time. Scenes already marked as seen at the start (`skippable`, Rauru, Kaepora...) are not touched.
- **A scene's flag can gate a whole event on a map**: map actors (e.g. `FieldAndDungeonEntranceEventRequestActor`)
  start `InitEventName` only while `InitEventFlag` (`HavePlayedEvent.<scene>`) is false. `FrontDekuTree` (Kokiri
  Forest) starts `Dm_SY_BancChangeArrive` / `InsideTheDekuTree_Arrive`: `Dm_Deku_0000`, then Navi's "Talk to Navi"
  tutorial (`NaviHint:Hint_Dungeon_Tutorial_Event`, action guide 14), then the quest step `MeetBoss`. **The D-pad
  guide under the hearts (`PaGuideCross_00` in `PlayerStatus_00`) only appears after that tutorial** **[game,
  2026-11-21]**: the HUD (0xa77ff0) hides it until action guide 14 "Navi" has been opened (0xa76b10 reads the Bools
  of GameData struct `0x57f52eb8`, member = guide name; "Navi" -> entry `2078637232`, name unknown) **[files]**.
  `World.start_flags` sets it from the start (`NAVI_GUIDE_FLAG`) so the D-pad shows at once **[validated in game,
  2026-11-21]**. Marking `Dm_Deku_0000` as seen up front skipped all of it: no D-pad guide for the whole seed. Same for
  7 other arrival scenes (`Dm_DeathMtTrail_0000` also gated `Get_StoneOfFire_DeathMtTrailIn`). `tools.cutscenes`
  (`map_gates`) now keeps such scenes out of `skippable` and replaces only their transition step (`timeline_skips`)
  **[files; to validate in game]**.

- **Place-name card on the first visit** (`UISystemActor.EventTriggerOpenLocationUI`, 36 flows: arrival scenes,
  `Goto_*` dungeon entrances, `Dm_Kokiri_0045`...) **[files]**. `skip_cutscenes=safe` sets `IsVisitLocation.<name>`
  for all 36 RSDB `Location` rows from the start (`LOCATIONS_NEVER_ANNOUNCED`; before, only Kokiri Forest was set and
  the 3 rows without `IsShowLocationUIFirstTimeInDemo` kept the card). **To validate in game**: no name card in any
  area / dungeon / temple, and the maps still work.

- **Great Deku Tree meeting** (`Meet_DekuTree`, started by the `EventRequestActor` `KokiriForest_Meet_DekuTree_MeetDekuTree_01`):
  `Dm_Kokiri_0070` (timeline) then `Dm_Kokiri_0075` (flowchart: the tree talks; entry C04 sets
  `KokiriForest_Meet_DekuTree_OpenDekuTreeMouth`, completes the quest `Meet_DekuTree`, starts `Get_StoneOfForest` at
  `GoInside`) **[files]**. With `skip_cutscenes=safe` the mouth Bool is true from the start and
  `ModBuilder._skip_deku_meeting` replaces the transition to `0075` with those effects + a fade-in (a short black
  blink remains) **[to validate in game]**.
- **Navi in the Lost Woods**: area triggers of `LostWood_Child_Prefab_b943` (scrub stage) and
  `LostWood_Adult_Prefab_b5e7` (Skull Kid area) request a Navi balloon until `HavePlayedNaviBalloonMessage.type248` /
  `.type141` are true; set from the start with `skip_cutscenes=safe` **[files; to validate in game]**.

- **Navi on entering the Deku Tree**: `Dm_SY_BancChangeArrive:InsideTheDekuTree_Arrive` calls
  `NaviHint:Hint_Dungeon_Tutorial_Event` (Navi's lines + action guide 14) between `Dm_Deku_0000` and the quest step
  `MeetBoss`. With `skip_cutscenes=safe` that sub-flow call is skipped (`World.event_skips`): the guide is set at
  the start (`NAVI_GUIDE_FLAG`) and the quest step stays **[files; to validate in game]**.

- **Hyrule Field music, again (2026-12-05)**: silent whatever the settings, although the owl fix (ROADMAP) was in
  place. The map-less arrival entry `Dm_SY_BancChangeArrive:Dm_SY_BancChangeArrive_HyruleField` (only used by the
  forest exit's map change, step 21) now starts `BGM_HyruleField` itself (`ModBuilder._field_arrival_bgm`, all
  settings), whether or not the owl is requested **[files; to validate in game]**. Still silent in game (multiworld,
  2026-12-07, at all times, even after reloading): see the next entry.
- **Hyrule Field music: BGM disabled by sequence ranges (2026-12-07) [files]**: `Sound/Bgm/Game/BGMGeneralParam/
  BGMGeneralParam_Default` (Bootup pack) has `SequenceRangeDisableBgm`: a list of {property hash, Begin GameData hash,
  End GameData hash}; the property's BGM is off while Begin is set and End is not. Hyrule Field (property 1651218793)
  is off from `HavePlayedEvent.Dm_Kokiri_0155` (Saria at the bridge) to `HavePlayedEvent.Dm_HrlField_0000` (the owl's
  first timeline), and from `HavePlayedEvent.Dm_HrlField_0060` (Zelda's escape) to
  `HavePlayedEvent.HyruleField_DoorOfTime_GetOcarinaOfTime`. Other ranges seen: `Get_StoneOfForest_IsAfter_DefeatBoss_Exp`
  -> `Dm_HrlField_0000`, `Dm_HrlField_0000` -> `IsVisitLocation.GerudoValley`, `SageOfForest_IsAfter_Ready_Exp` ->
  `SageOfForest_IsAfter_Step08_Exp`, `Dm_SageRoom_0000` -> `SageOfWater_IsCompleted_Exp`, `SageOfWater_IsAfter_Step03_Exp`
  -> ?, ... -> `DoorOfTime_IsAfter_Step01_Exp` (properties not named yet). An event's `EventTriggerSoundStartSceneBgm`
  does not override a range, which is why the earlier fixes (owl, arrival entry) only worked when the owl set
  `Dm_HrlField_0000`. Fix: that flag is set at the start (`world.FIELD_BGM_RANGE_END`, all settings).
  **Validated in game** (2026-12-07, Longshot, settings of multiworld C9E9C69625: `closed_deku`, Zelda skipped,
  Door of Time open, so the owl never comes). Names found by hashing GameData / event / map strings (murmur3).

- **Kaepora's zone introductions (2026-12-05)**: `Dm_HrlField_0030/0040/0050` (field), `Dm_GerudoValley_0000`,
  `Dm_ZoraRiver_0000/0005` and the Lake Hylia arrival pan `Dm_LakeHrl_0000` are requested by logic modules (area
  trigger + the owl's actors, some also read `IsVisitLocation.<zone>`) and have no state of their own (no flag, item
  or quest action) **[files]**. They were in `logic_played`, so they still played. `skip_cutscenes=safe` now replaces
  their start entry with a one-frame wait (`World.scene_stubs`, `ModBuilder._stub_scene`): the event ends at once and
  the game sets the flag as after watching (a flag set up front is not the same, see the Fire Temple). The two
  parents that play them with `FadeInTypeEventEnd` 0 (`Get_StoneOfWater`, `Dm_SY_BancChangeArrive`) get the usual
  flag + fade-in replacement (`ZONE_INTRO_PARENTS`). Not touched: the Desert Colossus and Death Mountain Trail scenes
  (not Kaepora) and the first-visit scenes of other zones **[to validate in game]**.

## In-game menu (title sequence)

- Option rows of type 13 (OcarinaKeyAssign) are used as buttons ("Next Page" / "Start the Game"). A button row does
  not go through TrigA: the native module records type 13 (`SeqQueryGetSelectedOptionType`, 0x32f97a0) and injects B
  for 30 frames in `SeqQueryControllerTrigMaskChecker` (0x7550b0) **[game]**. The player's B sets
  `OoTRR.MenuBack`, read by a selector after each page in `Sequence/NormalTitle` **[game]**.
- `UI_IsFinishChallengeMenuOpenEvent` unlocks the Threads of Time tab **[game]**.

## Pre-completed dungeons (boss-clear world state)

Found in the files (2026-12-07) for `precompleted_dungeons` (`data/precompleted.json`). **Validated in game**
(2026-12-07, Longshot): Deku Tree and Water Temple pre-completed as described below (lake full, King Zora still
frozen with his gift, Ice Cavern reached over the kept ice sheet, lake still full after the Serenade).

- Blue warps (`Dm_SY_BancChange_EscapeDungeon`) end each dungeon's quest: `Warp_Kokiri` -> `Get_StoneOfForest`
  Complete and `Goto_HyruleCastle` Step01; `Get_StoneOfFire_Complete` (Tektites gone, DoorOfTime stone count,
  `Meet_GreatFairy`); `Get_StoneOfWater_Clear`; Forest / Fire / Water / Shadow / Spirit: `SageOf*` Complete,
  `AllSage_AwakeSageCount` - 1 and an `AllSage` step. Quest enums: `SageOfForest` 2841849034, `SageOfFire` 4004018924,
  `SageOfWater` 1443521711, `SageOfShadow` 2056379349, `SageOfSpirit` 421043869, `Get_StoneOfForest` 2104978273,
  `Get_StoneOfFire` 268612710, `Get_StoneOfWater` 1539965606, `AllSage` 3577013 (from `<quest>_IsCompleted_Exp`).
- **Lake Hylia's water** follows `SageOfWater_IsCompleted_Exp` (`Obj_LakeHrl_WaterPlane_A_04`,
  `Land_LakeHrl_DriedupRiver_A_01`, `AirWallEnemy`, `BGM_Silence` in `HyruleField_Adult_*`) and
  `HavePlayedEvent.Dm_LakeHrl_0020` (`Obj_LakeHrl_WaterPlane_A_05/06`, birds, fish). Morpha's warp plays
  `Dm_LakeHrl_0020` in `SageOfWater_Arrive_WaterSerenade`, sets `SageOfWater_Icedelete` and completes the quest.
- The same quest thaws the Zora areas: Zora's River ice and icicles, Zora's Domain (King Zora's ice `Obj_RedIce_A_02`,
  5554999686001029434 / 3341274640047764997 in the alternative map, is only present while the quest is not
  complete: he would be thawed, likely without his Zora Tunic scene, not tried), Zora's Fountain (`Land_ZoraFountain_Ice_B_01` 16744339961678199052 gone, snow and
  rubble, a Zora and two air walls appear). The Ice Cavern entrance and the other ice pieces have no condition.
- Later `SageOfWater` steps would take a completed quest back: `SageOfWater` events 0, 4, 34, 187, 272, 274
  (Serenade 272 / 274), `Dm_SY_BancChangeArrive` 39, 42, `Npc_Zora_010_Adult` 39 (`EventExecuteProgressChallengeStep`).
- Quests that also gate checks (why only the Deku Tree exit and the Water Temple are applied): `SageOfForest` Step03
  starts Dampe's race (`UnderTheGrave_Prefab_6971`); `SageOfFire` must stay at `StopDaruniaJr` for the rolling Goron;
  `SageOfSpirit` Step01 drives the carpenters and the Gerudo card; `Get_StoneOfFire` is read by Darunia, the Kakariko
  gate modules and Goron City; `Get_StoneOfForest` by the Kokiri Forest modules and Saria.

## Pitfalls met

- **Killing Link from an event [game]** (Longshot v4.0.0, 2026-12-07, DeathLink): `Player_Event.EventTriggerHealLife`
  with a negative `Value` (-400 quarter hearts) takes his life to 0 and the game runs its own death (game over
  screen, Try Again reloads the map; a bottled fairy revives him instead, the bottle then empty). An `EventSystemActor.EventTransition` to `DmF_SY_GameOver` (the steps of its
  entry `Start_Delayed`) from Navi's way back event did nothing. See docs/ARCHIPELAGO.md, "DeathLink".
- **Quest-gated invisible walls.** The Water Temple gate switch at the bottom of Lake Hylia
  (`Obj_LakeHrl_SwitchHit_A_01` 4869016827644661009) is wrapped in a `FldObj_AirWall_All` (2935529029587700987,
  `HyruleField_Adult_Dynamic`, scale 1.5) whose `Presence` is `SageOfWater_IsAfter_Step03_Exp` negated. Without the
  Water Serenade, the Hookshot aim state (Enum `#1049225769`) reads `HookshotInvalid` on the switch and the reticle
  stays red **[game, 2026-11-22, plando save, checkwatch]**. The wall's `Presence` was found in the files.
  Deleting the wall from the map (`__delete`) did **not** help: the switch stayed an invalid target, even after the
  Serenade, while the same map without the deletion worked **[game, 2026-11-22, Longshot, mod variants]**.
  `World.actor_changes` now keeps the wall and gives it an always-false `Presence` (`UI_IsFinishChallengeMenuOpenEvent`
  negated, a flag set at the start of every game): the reticle turns green without the Serenade **[game, 2026-11-22,
  Longshot, test mod]**. Lesson: to hide an actor next to a gimmick, prefer an always-false `Presence` to
  `__delete`. What the switch
  drives (logic module `HyruleField_LakeHylia_Common_Prefab_6a9d`): hitting it plays `Dm_WaterTemple_0000` (a
  scripted Hookshot pull, which sets `WaterTemple_EmitGatePillar`). The gate opens when
  `HavePlayedEvent.Dm_WaterTemple_0000` is set or SageOfWater is after Step05 (Enum `#1443521711`, `NotReady` ...
  `Complete`; Step05 = Serenade from Sheik with the Zora Tunic, else Step04). Other actors may be gated the same
  way: look for `Presence` on air walls near a blocked check.
- **Same kind of wall on the Lake Hylia tree [files]** (2026-12-12, reported in game: the Longshot could not grab the
  vines of the tall tree on the island above the Water Temple, under Gold Skulltula `HF GS 2`):
  `FldObj_AirWall_Hookshot` 9829790505452123995 (`HyruleField_Adult_Dynamic`), `Presence` = `WaterTemple_Room07_00`
  negated. It is the only Hookshot air wall of all the maps with a `Presence` (the child map has a copy). Given the
  same always-false `Presence` (`World.actor_changes`): the Longshot grabs the vines **[game]** (2026-12-12, Longshot, test mod).
- **Shadow Temple falling floor (Hover Boots tutorial).** On the way to the Hover Boots, the floor
  `Obj_ShadowTemple_FallingFloor_A_01` (1947304115190709465, `ShadowTemple_Static`, room 26, fog
  `ShadowTemple_HoverBootsPracticeRoom`) collapses to teach the boots, which cuts the way back without them. Its AI
  (`Obj_ShadowTemple_FallingFloor_A_01.root.ainb`, shared with the Deku Tree floors) waits for the player on it
  (`QueryPhysicsIsSpreadSupportActive`), counts `PreFallTime` seconds, then switches to the `PhysicalFalled` body
  and moves to the `DestinationAnchor` its `Reference` link names (8969531763233689982, where the fallen floor model
  `Obj_ShadowTemple_FallingFloor_A_03` stands). `PreFallTime` is a blackboard instance parameter (default 1.0), so a
  map `Dynamic` entry overrides it **[files]**. `World.actor_changes` sets it to 100000.0 (an F32, not an integer):
  the floor still makes its first small drop but never falls, and the player can walk back
  **[game, 2026-11-22, Longshot, test mod]**.
- **Deku Tree falling floor (Slingshot room, room 2).** The floor towards the Slingshot chest is two actors of
  `InsideTheDekuTree_Static`, `Obj_InsideTheDekuTree_FallingFloor_A_01` (16857684421111642545, root
  `AI/Obj_FallFloor_A_01.root.ainb`) and `_A_02` (7059309790216407104, its own root); `_A_03` is their end, without
  AI. Each starts to fall when Link stands on it (`QueryPhysicsIsSpreadSupportActive`) or when the other one sends the
  "fall" message (`OneShotInsideTheDekuFallingFloorSendFallMessage`). Only `_A_01` reads `PreFallTime`, and not after a
  message, so the Shadow Temple's fix is not enough. The way out of the pit is the ladder, shot down with the
  Slingshot (`Obj_EyeSwitch_A_02` -> `InsideTheDekuTree_RoomC_Cleared`: ladder and its stopper), so a child without it
  is stuck. `ainb_graph.still_floor` (`World.STILL_FLOORS`, every PC-built mod): the selector that waits for Link
  reads the message query instead, which is never true then. `Obj_FallFloor_A_01.root.ainb` is also in the pack of the
  Shadow Temple floor (which uses another root): edited the same there. **Validated in game** for the Deku Tree (2026-11-24, Longshot, test mod).
- Changing an actor's type through `Gyaml` (heart -> chest): nothing appears. A chest copied into a static map
  (`Obj_TBox_A_01_NoBake`) could not be opened.
- A copy of the Heart Container that gives HP (custom Piece of Heart) blocks the game.
- `insert_flow`: `set` only writes **strings**. An integer parameter (e.g. `Num` of `EventQueryIsExistInPouch`)
  receives the string's address (`Num = 12304`): keep the template's value. Query answers: 0 = yes. Always re-read
  the produced script with `tools.events` **[files]**.
- Jumping from a copied step to an event of another entry point (parallel branch) crashes the script engine: copy
  the needed event instead (`copy_event`) **[game]**.
- Texts of a layout's panes (e.g. `Pa_AmiiboBtn_00-T_BtnTitle_00`): read by 0xa6b250 (message file already loaded),
  not by 0xa6afe0 / 0xa6b060 **[files, Ghidra]**.
- An actor in a logic group (AiGroups) may ignore its presence condition depending on the module; test it.
- A **new** script copied from another one keeps the template's name inside the `.bfevfl` (file and flowchart names):
  a chest whose `GetEventName` runs such a copy never opens, without any error. Rename the copy
  (`replace_strings(raw, {template: new})`) **[game]** (Longshot, 2026-11-20; `ModBuilder._write_key_flows`, used by
  the keys of another dungeon and the multiworld chests).
- GameData written from outside the game (Longshot pipe, `ootrr/longshot_control.py`) **[game]** (2026-11-17/20):
  only writes appended to the game's write queues are saved and reach the objects behind some values (rupees,
  pouch); writing the entry directly shows for a while, is lost after save + reload and leaves a stale entry.
  `PlayerStatus.Life` / `MaxLife` are rewritten from Link's data every frame (a written max life goes back). An
  ammunition count needs its own flag: no bombs in the menu until `IsGet.Item_Bomb` is set, whatever
  `PouchData.Item_Bomb.StockNum` holds.
- Starting an event from an actor AI (`OneShotEventMemberRequestEventByEventName`, added to Link's walk module)
  **[game]** (Longshot, 2026-11-20): works; an added selector there is only evaluated when the module is entered
  (Link starts walking). In that event (row copied from a plain `FlowchartEvent`), the pouch action
  `EventTriggerAddOrRemovePouchContent` gives an item, but the get window subscript
  `GetPouchContent:GetPouchContentByActorName` never opens and the event stays stuck (softlock). GameData written
  inside an event is queued like any write: a branch right after reads the old value. See docs/MULTIWORLD.md.
- A **copy of a chest item actor with its own texts** works **[game]** (Longshot, 2026-11-21): renamed copy of
  `Obj_MiniGame_SmallKey`'s archive (ActorParam renamed) + RSDB rows `ActorInfo` (ActorName = the copy),
  `GameActorInfo`, `PouchActorInfo` copied from the key; the chest's get window shows the copy's
  `ActorMsg/PouchContent` texts `<copy>_GetMessage` / `_GetCaption` (`_Name` added too). The copy can also take
  another item's model as the ground items do (`ModelInfo` / `AnimationParam` copied under the copy's name): Link
  holds that model when the chest opens (Hookshot seen, 2026-11-21). Used by the multiworld chests (one copy per
  chest, "You found Bot's Hookshot!").
- PowerShell 5 adds a UTF-8 BOM with `Set-Content -Encoding utf8`: breaks JSON files.
- Windows paths too long: build in a temporary folder then copy.

## Pots, crates, grass and rocks (shuffled breakables) **[game]** (2026-12-05, Longshot, seed 14)

- **Drop limit per map [game]** (Longshot v4.0.0, 2026-12-07, `output/mw_budget_test.json`): the Market guard
  house Gold Skulltula (`Market_Child_Static`, popping out of a crate) dropped nothing, not even its vanilla token,
  with our shuffled pots (each with a pickup of its own). Breaking a pot that held an item brought the drop back; an
  empty pot did not, near or far. The limit is on the number of **different** drops a map registers
  (`Drop__DropActor` / `Drop__DropTable`, Static + Dynamic), not on the actors holding one: test maps with the extra
  pickups turned into `Obj_Rupee_Green`, nothing broken: 32 and 40 different drops worked, 45 and 50 did not. Vanilla
  never goes past 19 (Shadow Temple, Inside Ganon's Castle). No limit in `DropGlobalParam`, `WorldParam` or
  `ActorSystemSetting`. A fixed drop and a drop table fail the same way.
  **Now [files]**: `tools.drop_budget` writes `data/drop_budget.json`, the breakables left out of the shuffle so that
  every map, worst case (one drop per breakable and Skulltula location, plus the other actors' different drops),
  stays at 40; `World` skips them (131 left out: Shadow Temple 37, Bottom of the Well 24, Market child 21, ...).
- Their drops are custom pickups (copies of `Obj_Heart_Container`) or, for rupees and items with several copies,
  pickups of their own (`OWN%ITEM`, `patch.pot_own_pickups`). Picking one up runs `Dm_SY_Get`; the PC-built mod jumps
  over the get window: silent add, Navi balloon "You got X!", `RequestDeath` (`ModBuilder._pickup_shortcut`). Link
  still stops about 0.05 s (any pickup script holds him; measured with the control pipe, was 0.12-0.14 s with the
  cancelled get animation).
- **Tried and dropped**: a pickup made from `Obj_Rupee_Green` (auto-catch attention, `DefaultAutoGet`), its pouch
  parameters without `GetType` / `PlayGetEventManyTimes`, and RSDB `PouchActorInfo.PouchGetType = Small` (the rupee's;
  items have `Large`, Heart Piece / Gold Token `Medium`, Heart Container `Heart`): Link still started the get
  animation. A real rupee (`Obj_Rupee_*`) is picked up without any script, so nothing could mark its pot as emptied.
- The emptied object (a respawning clone) and the original swap on the pot's flag with `IsCheckLazy` on both, so the
  swap waits for the area to reload. **Known issue, left as is**: once the item under a grass tuft is taken, the
  original grass shows again under Link (still seen with the lazy presence; the drawing `Obj_Plant_Grass_A_04`, linked
  by `Reference`, is the guess).

## Leads not followed through

- **In-game** settings menu: done with native code (exlaunch), see `native/README.md`.
- **Maps and compasses "at the start": validated in game (2026-11-10, native menu).** The map stayed "???" (even the
  one from a real chest) because the arrival scenes, marked as seen, are the ones that **discover** a location
  (`EventTriggerOpenLocationUI`) when RSDB `Location` `IsShowLocationUIFirstTimeInDemo` is true (33 locations out of
  36): field set to false with `skip_cutscenes=safe` (`World.rsdb_changes`), the location is discovered on first
  entry. The native menu also gives the map and compass on entering the dungeon (functions of the
  `OneShotDungeonGetMap` node, `0x3282fe0` / `0x3283060`).
