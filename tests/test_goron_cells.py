"""Fire Temple cell chests stay openable after the boss (every mod)."""

import os
import unittest
from pathlib import Path

from ootrr import settings
from ootrr.fill import generate
from ootrr.patch import build_patch
from ootrr.world import FIRE_TEMPLE_CELL_CHESTS, World

ROMFS = os.environ.get("OOTRR_ROMFS")


class GoronCellsTest(unittest.TestCase):
    def test_every_seed(self):
        world = World(settings.build({}))
        edit = build_patch(world, generate(world, 1), "TEST")["ainb_edits"]["goron_cells"]
        self.assertEqual(set(edit), set(FIRE_TEMPLE_CELL_CHESTS))
        self.assertEqual({e["flag"] for e in edit.values()},
                         {f"Npc_Goron_{k:03}_Delete" for k in (1, 2, 3, 4, 5, 7, 8, 9, 10)})

    @unittest.skipUnless(ROMFS, "OOTRR_ROMFS not set")
    def test_modules(self):
        import ainb

        from ootrr.ainb_graph import open_goron_cell

        for module, (source, k) in FIRE_TEMPLE_CELL_CHESTS.items():
            with self.subTest(module):
                raw = (Path(ROMFS) / "Logic" / f"{module}.logic.module.ainb").read_bytes()
                nodes = ainb.AINB.from_binary(
                    open_goron_cell(raw, ROMFS, source, f"Npc_Goron_{k:03}_Delete")).nodes
                either = nodes[-1]
                self.assertEqual((either.name, nodes[-2].name), ("OperateOR", "HoldGameDataGetBoolExpSimple"))
                freed = next(n for n in nodes if n.name == "HoldGameDataGetBoolSimple")
                sources = next(p for p in either.params.bool_inputs if p.name == "BoolMulti").source
                self.assertEqual({s.src_node_index for s in sources}, {freed.index, nodes[-2].index})
                # the chest (or the AND in front of it) reads the OR, nothing else reads the flag alone
                readers = [n.name for n in nodes[:-2] for p in n.params.bool_inputs
                           for s in (p.source if isinstance(p.source, list) else [p.source])
                           if s.src_node_index in (either.index, freed.index)]
                self.assertEqual(len(readers), 1)
                self.assertIn(either.index, {q for n in nodes[:-2] for q in n.queries})


if __name__ == "__main__":
    unittest.main()
