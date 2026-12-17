import unittest
from dataclasses import FrozenInstanceError

from experiments.reservations import Claim, Reservations
from experiments.reservations.demo import inspection_desk, orbit_board


class ReservationExperimentTests(unittest.TestCase):
    def test_ordinary_inspection_consumer(self):
        outcomes = inspection_desk()
        self.assertEqual(len(outcomes), 5)
        self.assertTrue(all(outcomes.values()), outcomes)

    def test_board_game_consumer_handles_the_delayed_same_worker_release(self):
        outcomes = orbit_board()
        self.assertEqual(len(outcomes), 3)
        self.assertTrue(all(outcomes.values()), outcomes)

    def test_a_different_order_for_the_same_worker_cannot_replace_a_live_claim(self):
        table = Reservations()
        self.assertTrue(table.claim("tile", "same person", "old"))
        self.assertFalse(table.claim("tile", "same person", "new"))
        snapshot = table.owner("tile")
        self.assertEqual(snapshot, Claim("same person", "old"))
        with self.assertRaises(FrozenInstanceError):
            snapshot.order = "new"
        self.assertFalse(table.release("tile", "same person", "new"))
        self.assertEqual(table.owner("tile"), snapshot)

    def test_opaque_ids_and_targets_do_not_alias(self):
        table = Reservations()
        self.assertTrue(table.claim("A", "worker", "one"))
        self.assertTrue(table.claim("a", "worker", "two"))
        self.assertFalse(table.release(" a", "worker", "two"))
        self.assertIsNone(table.owner(" a"))
        self.assertEqual(table.owner("a"), Claim("worker", "two"))
        self.assertEqual(table.owner("A"), Claim("worker", "one"))
        self.assertIsNone(Reservations().owner("a"))

    def test_invalid_arguments_are_rejected_before_changing_the_table(self):
        table = Reservations()
        self.assertTrue(table.claim("slot", "worker", "order"))
        for operation in (table.claim, table.release):
            for args in (("", "worker", "order"), ("slot", "", "order"), ("slot", "worker", 1)):
                with self.subTest(operation=operation, args=args), self.assertRaises(ValueError):
                    operation(*args)
        with self.assertRaises(ValueError):
            table.owner(None)
        self.assertEqual(table.owner("slot"), Claim("worker", "order"))
