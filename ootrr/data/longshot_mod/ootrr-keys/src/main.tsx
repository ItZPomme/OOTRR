// OoTRR keys: a "Keys" tab in the pause menu (after the Map) with every dungeon's small keys and boss key.
// The values are the game's own saved counters (`DungeonInfo.<dungeon>.SmallKeyNum` / `.IsGetBossKey`), which the
// seed's mod also counts for keys found outside their dungeon. Read when the tab opens: the game is paused there.

import game from "longshot/game";
import { Box, Text, createPausePage, styles } from "longshot/ui";

// [name, the game's DungeonInfo name, the dungeon has a boss key]
const DUNGEONS: readonly (readonly [string, string, boolean])[] = [
  ["Forest Temple", "ForestTemple", true],
  ["Fire Temple", "FireTemple", true],
  ["Water Temple", "WaterTemple", true],
  ["Shadow Temple", "ShadowTemple", true],
  ["Spirit Temple", "SpiritTemple", true],
  ["Bottom of the Well", "BottomOfTheWell", false],
  ["Gerudo Training Ground", "GerudoTrainingGround", false],
  ["Ganon's Castle", "InsideGanonCastle", true],
];

const s = styles({
  body: { flexDirection: "column", alignItems: "center", justifyContent: "center", size: { width: "100%", height: "100%" } },
  row: { flexDirection: "row", alignItems: "center", size: { height: 52 }, padding: { left: 24, right: 24 } },
  name: { size: { width: 460 }, fontSize: 30, color: "#ffffff", textWrapMode: "noWrap" },
  cell: { size: { width: 220 }, fontSize: 30, color: "#ffffff", textWrapMode: "noWrap" },
  head: { size: { width: 220 }, fontSize: 24, fontWeight: "bold", color: "#c8c8c8", textWrapMode: "noWrap" },
  headName: { size: { width: 460 }, fontSize: 24, fontWeight: "bold", color: "#c8c8c8" },
});

/** A counter's value, null while the game has no flags to read. */
function read(name: string): number | null {
  try {
    return game.flags.get(name);
  } catch {
    return null;
  }
}

function view() {
  return (
    <Box style={s.body}>
      <Box style={s.row}>
        <Text style={s.headName}>Dungeon</Text>
        <Text style={s.head}>Small keys</Text>
        <Text style={s.head}>Boss key</Text>
      </Box>
      {DUNGEONS.map(([name, id, boss]) => {
        const small = read(`DungeonInfo.${id}.SmallKeyNum`);
        const held = boss ? read(`DungeonInfo.${id}.IsGetBossKey`) : null;
        return (
          <Box key={id} style={s.row}>
            <Text style={s.name}>{name}</Text>
            <Text style={s.cell}>{small === null ? "?" : small}</Text>
            <Text style={s.cell}>{!boss ? "-" : held === null ? "?" : held ? "Yes" : "No"}</Text>
          </Box>
        );
      })}
    </Box>
  );
}

const page = createPausePage({ id: "keys", label: "Keys" }, { after: "map" });
const body = page.mount(view());
page.onEnter.on(() => body.update(view()));
