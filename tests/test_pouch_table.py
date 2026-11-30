import unittest

from ootrr.modbuild import open_key_items_with_medals


class PouchTableTests(unittest.TestCase):
    def test_medals_are_listed_after_the_stones_and_stay_in_their_own_list(self):
        stones = [{"BtnName": f"N_Info_0{i}"} for i in range(3)]
        medals = [{"BtnName": f"N_Info_0{i}"} for i in range(3, 9)]
        table = {"StoneArray": list(stones), "MedalArray": list(medals), "ItemArray": []}
        open_key_items_with_medals(table)
        self.assertEqual(table, {"StoneArray": stones + medals, "MedalArray": medals, "ItemArray": []})
        self.assertIsNot(table["StoneArray"][3], table["MedalArray"][0])


if __name__ == "__main__":
    unittest.main()
