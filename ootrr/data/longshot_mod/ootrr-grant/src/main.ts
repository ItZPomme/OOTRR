// OoTRR item grants: gives the items other players send in an OoTRR multiworld / Archipelago game through Longshot's
// `items.grant`, at a frame where the game can take them (in play, not in a cutscene, not loading): no Navi, no button.
//
// The bridge (python, ootrr/tools/mw_longshot.py) asks through the mod's flags (src/content.ts), never through a file:
// Longshot reloads a mod whenever one of its files changes and then gives again every grant made since the last save,
// which doubled Pieces of Heart when the requests came in a file [game, 2026-12-15].
//   Code: 1 + the item's index in grants.json;  Seq: which grant it is (received item index * 4 + part + 1);
//   Req:  a new number for each request (the bridge counts it up); the mod answers Ack = Req once it took it.
// A request is taken only in play (a flag write is refused elsewhere) and while none of this mod's grants waits.
// `done` (storage.save, kept with the save slot and rolled back with it) is the last Seq granted: a request the save
// has already had is answered without a grant (the bridge asks again after an older save is loaded, from the
// received counter the save keeps). docs/MULTIWORLD.md, "Received items given by Longshot's grant".

import files from "longshot/files";
import game from "longshot/game";
import items from "longshot/items";
import log from "longshot/log";
import storage from "longshot/storage";
import time from "longshot/time";

let codes: string[] | null = null;
files.json("grants.json").then(
  (v) => { codes = v as string[]; },
  (e) => log.warn(`[ootrr-grant] grants.json not read: ${e}`),
);

time.every(0.25, () => {
  if (codes === null) return;
  const req = game.flags.get(":Req");
  if (req === 0 || req === game.flags.get(":Ack")) return;
  if (items.pending() > 0) return; // a grant still waits (maybe Longshot's own, given again after a load)
  const seq = game.flags.get(":Seq");
  const item = codes[game.flags.get(":Code") - 1];
  const done = (storage.save.get("done") as number | null) ?? 0;
  if (!game.flags.set(":Ack", req)) return; // not in play: asked again at the next look
  if (item === undefined) {
    log.warn(`[ootrr-grant] #${seq}: unknown code ${game.flags.get(":Code")}`);
    return;
  }
  if (seq <= done) {
    log.info(`[ootrr-grant] #${seq}: ${item} already given in this save`);
    return;
  }
  storage.save.set("done", seq);
  log.info(`[ootrr-grant] #${seq}: ${item}`);
  items.grant(item, { count: 1 }).then(
    (r) => { if (r === "dropped") log.warn(`[ootrr-grant] #${seq}: the game would not take ${item}`); },
    (err) => log.warn(`[ootrr-grant] #${seq}: ${item} failed: ${err}`),
  );
});
