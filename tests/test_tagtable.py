import unittest

from ootrr.formats.tagtable import copy_actor_tags

FOLDER, EXT = "Work/Actor/", ".engine__actor__ActorParam.gyml"


def table(rows: dict[str, int], count: int = 11) -> dict:
    names = sorted(rows)
    bits = sum(rows[n] << (i * count) for i, n in enumerate(names))
    return {"PathList": [p for n in names for p in (FOLDER, n, EXT)], "TagList": [f"T{i}" for i in range(count)],
            "BitTable": bits.to_bytes((len(names) * count + 7) // 8, "little"), "RankTable": b"rank"}


class TagTableTests(unittest.TestCase):
    def test_new_actors_get_the_source_tags_and_others_keep_theirs(self):
        rows = {"Npc_A": 0b10000000001, "Npc_Shop": 0b00100100000, "Npc_Z": 0b01010101010}
        data = table(rows)
        copy_actor_tags(data, {"Npc_Shop_Copy0": "Npc_Shop", "Npc_Shop_Copy1": "Npc_Shop"})
        expected = {**rows, "Npc_Shop_Copy0": rows["Npc_Shop"], "Npc_Shop_Copy1": rows["Npc_Shop"]}
        self.assertEqual(data, table(expected))

    def test_unknown_source_is_an_error(self):
        with self.assertRaises(KeyError):
            copy_actor_tags(table({"Npc_A": 1}), {"Npc_B": "Npc_Missing"})


if __name__ == "__main__":
    unittest.main()
