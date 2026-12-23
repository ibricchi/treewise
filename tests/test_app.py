import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from treewise import create_app


class TreewiseTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.data_dir = Path(self.tmp.name) / "data"
        self.fetch_rates_patcher = mock.patch(
            "treewise.currency.fetch_usd_rates",
            return_value={"USD": 1.0, "EUR": 0.9, "GBP": 0.8, "JPY": 150.0},
        )
        self.mock_fetch_rates = self.fetch_rates_patcher.start()
        self.addCleanup(self.fetch_rates_patcher.stop)
        self.app = create_app(self.data_dir)
        self.client = self.app.test_client()
        res = self.client.post(
            "/api/setup", json={"username": "admin", "password": "secret1"}
        )
        self.assertEqual(res.status_code, 201, res.get_json())

    def tearDown(self):
        self.tmp.cleanup()

    def login_client(self, username="admin", password="secret1"):
        client = self.app.test_client()
        res = client.post(
            "/api/auth/login", json={"username": username, "password": password}
        )
        self.assertEqual(res.status_code, 200, res.get_json())
        return client

    def create_ledger(self, client=None, **body):
        client = client or self.client
        payload = {"name": "Trip", "currencies": ["GBP"]}
        payload.update(body)
        res = client.post("/api/ledgers", json=payload)
        self.assertEqual(res.status_code, 201, res.get_json())
        return res.get_json()

    def add_person(self, ledger_id, name, client=None):
        client = client or self.client
        res = client.post(f"/api/ledgers/{ledger_id}/people", json={"name": name})
        self.assertEqual(res.status_code, 201, res.get_json())
        return res.get_json()

    def get_ledger(self, ledger_id, client=None):
        client = client or self.client
        res = client.get(f"/api/ledgers/{ledger_id}")
        self.assertEqual(res.status_code, 200, res.get_json())
        return res.get_json()

    def test_create_ledger_writes_uuid_folder_and_jsonl(self):
        ledger = self.create_ledger(currencies=["gbp", "USD", "GBP"])
        parts = ledger["id"].split("-")
        self.assertEqual(len(parts), 5)
        self.assertEqual(len(set(parts)), 5)

        ledgers_root = self.data_dir / "ledgers"
        folders = [path for path in ledgers_root.iterdir() if path.is_dir()]
        self.assertEqual(len(folders), 1)
        folder = folders[0]
        # Folder name is a UUID.
        self.assertEqual(len(folder.name.split("-")), 5)
        self.assertTrue((folder / "config.json").is_file())
        self.assertTrue((folder / "transactions.jsonl").is_file())
        self.assertEqual((folder / "transactions.jsonl").read_text(), "")

        config = json.loads((folder / "config.json").read_text())
        self.assertEqual(config["id"], ledger["id"])
        self.assertEqual(config["currencies"], ["GBP", "USD"])
        self.assertNotIn("password_hash", ledger)

    def test_update_expense_rewrites_transaction_and_recalculates_settlement(self):
        ledger = self.create_ledger()
        gid = ledger["id"]
        alice = self.add_person(gid, "Alice")
        bob = self.add_person(gid, "Bob")

        res = self.client.post(
            f"/api/ledgers/{gid}/transactions",
            json={
                "description": "Dinner",
                "amount": 100,
                "currency": "GBP",
                "paid_by": alice["id"],
                "shares": [{"person_id": bob["id"], "weight": 1}],
            },
        )
        self.assertEqual(res.status_code, 201, res.get_json())
        original = res.get_json()

        res = self.client.put(
            f"/api/ledgers/{gid}/transactions/{original['id']}",
            json={
                "description": "Lunch",
                "amount": 200,
                "currency": "GBP",
                "paid_by": bob["id"],
                "shares": [{"person_id": alice["id"], "weight": 1}],
            },
        )
        self.assertEqual(res.status_code, 200, res.get_json())
        updated = res.get_json()
        self.assertEqual(updated["id"], original["id"])
        self.assertEqual(updated["created_at"], original["created_at"])
        self.assertEqual(updated["description"], "Lunch")
        self.assertEqual(updated["amount"], 200)
        self.assertEqual(updated["paid_by"], bob["id"])

        data = self.get_ledger(gid)
        gbp = next(c for c in data["settlement"]["currencies"] if c["currency"] == "GBP")
        balances = {row["name"]: row["amount"] for row in gbp["balances"]}
        self.assertAlmostEqual(balances["Alice"], -200.0)
        self.assertAlmostEqual(balances["Bob"], 200.0)

        tx_path = next(path for path in (self.data_dir / "ledgers").glob("*/transactions.jsonl"))
        lines = [json.loads(line) for line in tx_path.read_text().splitlines() if line.strip()]
        self.assertEqual(len(lines), 1)
        self.assertEqual(lines[0]["description"], "Lunch")

        res = self.client.put(
            f"/api/ledgers/{gid}/transactions/not-a-transaction",
            json={
                "description": "Nope",
                "amount": 10,
                "currency": "GBP",
                "paid_by": alice["id"],
                "shares": [{"person_id": bob["id"], "weight": 1}],
            },
        )
        self.assertEqual(res.status_code, 404)

    def test_update_expense_before_conversion_to_new_currency_stays_unconverted(self):
        ledger = self.create_ledger(currencies=[])
        gid = ledger["id"]
        alice = self.add_person(gid, "Alice")
        bob = self.add_person(gid, "Bob")
        res = self.client.post(
            f"/api/ledgers/{gid}/transactions",
            json={
                "description": "Hotel",
                "amount": 100,
                "currency": "USD",
                "paid_by": alice["id"],
                "shares": [{"person_id": bob["id"], "weight": 1}],
            },
        )
        tx = res.get_json()

        with mock.patch(
            "treewise.currency.conversion_rates",
            return_value={"USD": 0.9},
        ):
            res = self.client.post(
                f"/api/ledgers/{gid}/conversion",
                json={"to_currency": "EUR"},
            )
        self.assertEqual(res.status_code, 201, res.get_json())
        self.assertEqual(res.get_json()["rates"], {"USD": 0.9})

        res = self.client.put(
            f"/api/ledgers/{gid}/transactions/{tx['id']}",
            json={
                "description": "Hotel (edited)",
                "amount": 200,
                "currency": "USD",
                "paid_by": alice["id"],
                "shares": [{"person_id": bob["id"], "weight": 1}],
            },
        )
        self.assertEqual(res.status_code, 200, res.get_json())
        data = self.get_ledger(gid)
        eur = next(c for c in data["settlement"]["currencies"] if c["currency"] == "EUR")
        balances = {row["name"]: row["amount"] for row in eur["balances"]}
        self.assertAlmostEqual(balances["Alice"], 180.0)
        self.assertAlmostEqual(balances["Bob"], -180.0)

        # Changing to GBP (not in the conversion's rates) is allowed;
        # that balance simply stays in GBP until a new conversion is added.
        res = self.client.put(
            f"/api/ledgers/{gid}/transactions/{tx['id']}",
            json={
                "description": "Hotel (GBP)",
                "amount": 200,
                "currency": "GBP",
                "paid_by": alice["id"],
                "shares": [{"person_id": bob["id"], "weight": 1}],
            },
        )
        self.assertEqual(res.status_code, 200, res.get_json())
        data = self.get_ledger(gid)
        gbp = next(c for c in data["settlement"]["currencies"] if c["currency"] == "GBP")
        balances = {row["name"]: row["amount"] for row in gbp["balances"]}
        self.assertAlmostEqual(balances["Alice"], 200.0)
        self.assertAlmostEqual(balances["Bob"], -200.0)
        self.assertEqual(
            {entry["currency"] for entry in data["settlement"]["currencies"]}, {"GBP"}
        )

        with mock.patch(
            "treewise.currency.conversion_rates",
            return_value={"GBP": 1.2},
        ) as mocked_rates:
            res = self.client.post(
                f"/api/ledgers/{gid}/conversion",
                json={"to_currency": "EUR"},
            )
        self.assertEqual(res.status_code, 201, res.get_json())
        mocked_rates.assert_called_once_with(["GBP"], "EUR")
        data = self.get_ledger(gid)
        eur = next(c for c in data["settlement"]["currencies"] if c["currency"] == "EUR")
        balances = {row["name"]: row["amount"] for row in eur["balances"]}
        self.assertAlmostEqual(balances["Alice"], 240.0)
        self.assertAlmostEqual(balances["Bob"], -240.0)

    def test_random_words_are_loaded_from_file(self):
        from treewise.words import WORDS_FILE

        words = set(WORDS_FILE.read_text(encoding="utf-8").splitlines())
        ledger = self.create_ledger()
        self.assertTrue(set(ledger["id"].split("-")).issubset(words))

    def test_optional_transaction_date_and_notes(self):
        ledger = self.create_ledger(currencies=["GBP", "EUR"])
        gid = ledger["id"]
        alice = self.add_person(gid, "Alice")
        bob = self.add_person(gid, "Bob")
        res = self.client.post(
            f"/api/ledgers/{gid}/transactions",
            json={
                "description": "Dinner",
                "amount": 100,
                "currency": "GBP",
                "paid_by": alice["id"],
                "shares": [{"person_id": bob["id"], "weight": 1}],
                "date": "2025-02-03",
                "notes": "Birthday dinner",
            },
        )
        self.assertEqual(res.status_code, 201, res.get_json())
        tx = res.get_json()
        self.assertEqual(tx["date"], "2025-02-03")
        self.assertEqual(tx["notes"], "Birthday dinner")

        res = self.client.put(
            f"/api/ledgers/{gid}/transactions/{tx['id']}",
            json={
                "description": "Dinner",
                "amount": 100,
                "currency": "GBP",
                "paid_by": alice["id"],
                "shares": [{"person_id": bob["id"], "weight": 1}],
                "date": "",
                "notes": "",
            },
        )
        self.assertEqual(res.status_code, 200, res.get_json())
        self.assertIsNone(res.get_json()["date"])
        self.assertIsNone(res.get_json()["notes"])

        res = self.client.post(
            f"/api/ledgers/{gid}/transactions",
            json={
                "description": "Dinner",
                "amount": 100,
                "currency": "GBP",
                "paid_by": alice["id"],
                "shares": [{"person_id": bob["id"], "weight": 1}],
                "date": "not-a-date",
            },
        )
        self.assertEqual(res.status_code, 400)

        with mock.patch(
            "treewise.currency.conversion_rates",
            return_value={"GBP": 2.0},
        ):
            res = self.client.post(
                f"/api/ledgers/{gid}/conversion",
                json={
                    "to_currency": "EUR",
                    "date": "2025-02-04",
                    "notes": "Converted for trip",
                },
            )
        self.assertEqual(res.status_code, 201, res.get_json())
        conversion = res.get_json()
        self.assertEqual(conversion["date"], "2025-02-04")
        self.assertEqual(conversion["notes"], "Converted for trip")

    def test_delete_expense_removes_transaction_and_updates_settlement(self):
        ledger = self.create_ledger()
        gid = ledger["id"]
        alice = self.add_person(gid, "Alice")
        bob = self.add_person(gid, "Bob")
        res = self.client.post(
            f"/api/ledgers/{gid}/transactions",
            json={
                "description": "Dinner",
                "amount": 100,
                "currency": "GBP",
                "paid_by": alice["id"],
                "shares": [{"person_id": bob["id"], "weight": 1}],
            },
        )
        self.assertEqual(res.status_code, 201, res.get_json())
        tx = res.get_json()

        res = self.client.delete(f"/api/ledgers/{gid}/transactions/{tx['id']}")
        self.assertEqual(res.status_code, 200, res.get_json())
        self.assertEqual(res.get_json(), {"ok": True})

        data = self.get_ledger(gid)
        self.assertEqual(data["transactions"], [])
        gbp = next(c for c in data["settlement"]["currencies"] if c["currency"] == "GBP")
        self.assertTrue(all(row["amount"] == 0 for row in gbp["balances"]))

        tx_path = next(path for path in (self.data_dir / "ledgers").glob("*/transactions.jsonl"))
        self.assertEqual(tx_path.read_text(), "")
        res = self.client.delete(f"/api/ledgers/{gid}/transactions/{tx['id']}")
        self.assertEqual(res.status_code, 404)

    def test_joint_payer_splits_settlement_per_individual(self):
        ledger = self.create_ledger()
        gid = ledger["id"]
        alice = self.add_person(gid, "Alice")
        bob = self.add_person(gid, "Bob")

        res = self.client.post(
            f"/api/ledgers/{gid}/people",
            json={
                "name": "Household",
                "kind": "joint",
                "members": [
                    {"person_id": alice["id"], "weight": 3},
                    {"person_id": bob["id"], "weight": 7},
                ],
            },
        )
        self.assertEqual(res.status_code, 201, res.get_json())
        joint = res.get_json()

        res = self.client.post(
            f"/api/ledgers/{gid}/transactions",
            json={
                "description": "Dinner",
                "amount": 100,
                "currency": "GBP",
                "paid_by": joint["id"],
                "shares": [
                    {"person_id": alice["id"], "weight": 1},
                    {"person_id": bob["id"], "weight": 1},
                ],
            },
        )
        self.assertEqual(res.status_code, 201, res.get_json())

        data = self.get_ledger(gid)
        gbp = next(c for c in data["settlement"]["currencies"] if c["currency"] == "GBP")
        balances = {row["name"]: row["amount"] for row in gbp["balances"]}
        self.assertAlmostEqual(balances["Alice"], -20.0)
        self.assertAlmostEqual(balances["Bob"], 20.0)
        self.assertEqual(len(gbp["transfers"]), 1)
        self.assertEqual(gbp["transfers"][0]["from_name"], "Alice")
        self.assertEqual(gbp["transfers"][0]["to_name"], "Bob")
        self.assertAlmostEqual(gbp["transfers"][0]["amount"], 20.0)

    def test_joint_as_participant_splits_owed_share(self):
        ledger = self.create_ledger()
        gid = ledger["id"]
        alice = self.add_person(gid, "Alice")
        bob = self.add_person(gid, "Bob")
        joint = self.client.post(
            f"/api/ledgers/{gid}/people",
            json={
                "name": "Household",
                "kind": "joint",
                "members": [
                    {"person_id": alice["id"], "weight": 3},
                    {"person_id": bob["id"], "weight": 7},
                ],
            },
        ).get_json()

        res = self.client.post(
            f"/api/ledgers/{gid}/transactions",
            json={
                "description": "Groceries",
                "amount": 100,
                "currency": "GBP",
                "paid_by": alice["id"],
                "shares": [{"person_id": joint["id"], "weight": 1}],
            },
        )
        self.assertEqual(res.status_code, 201, res.get_json())

        data = self.get_ledger(gid)
        gbp = next(c for c in data["settlement"]["currencies"] if c["currency"] == "GBP")
        balances = {row["name"]: row["amount"] for row in gbp["balances"]}
        self.assertAlmostEqual(balances["Alice"], 70.0)
        self.assertAlmostEqual(balances["Bob"], -70.0)
        self.assertEqual(gbp["transfers"][0]["from_name"], "Bob")
        self.assertEqual(gbp["transfers"][0]["to_name"], "Alice")
        self.assertAlmostEqual(gbp["transfers"][0]["amount"], 70.0)

    def test_joint_weight_changes_only_apply_to_new_expenses(self):
        ledger = self.create_ledger()
        gid = ledger["id"]
        alice = self.add_person(gid, "Alice")
        bob = self.add_person(gid, "Bob")
        res = self.client.post(
            f"/api/ledgers/{gid}/people",
            json={
                "name": "Household",
                "kind": "joint",
                "members": [
                    {"person_id": alice["id"], "weight": 1},
                    {"person_id": bob["id"], "weight": 1},
                ],
            },
        )
        joint = res.get_json()

        def add_joint_expense(description):
            res = self.client.post(
                f"/api/ledgers/{gid}/transactions",
                json={
                    "description": description,
                    "amount": 100,
                    "currency": "GBP",
                    "paid_by": joint["id"],
                    "shares": [{"person_id": alice["id"], "weight": 1}],
                },
            )
            self.assertEqual(res.status_code, 201, res.get_json())
            return res.get_json()

        old_expense = add_joint_expense("Old expense")

        res = self.client.put(
            f"/api/ledgers/{gid}/people/{joint['id']}",
            json={
                "name": "Household",
                "members": [
                    {"person_id": alice["id"], "weight": 2},
                    {"person_id": bob["id"], "weight": 8},
                ],
            },
        )
        self.assertEqual(res.status_code, 200, res.get_json())
        self.assertEqual(res.get_json()["members"][0]["weight"], 2)
        self.assertEqual(res.get_json()["members"][1]["weight"], 8)

        data = self.get_ledger(gid)
        gbp = next(c for c in data["settlement"]["currencies"] if c["currency"] == "GBP")
        balances = {row["name"]: row["amount"] for row in gbp["balances"]}
        self.assertAlmostEqual(balances["Alice"], -50.0)
        self.assertAlmostEqual(balances["Bob"], 50.0)

        add_joint_expense("New expense")
        data = self.get_ledger(gid)
        gbp = next(c for c in data["settlement"]["currencies"] if c["currency"] == "GBP")
        balances = {row["name"]: row["amount"] for row in gbp["balances"]}
        self.assertAlmostEqual(balances["Alice"], -130.0)
        self.assertAlmostEqual(balances["Bob"], 130.0)

        # Editing an old expense keeps its original joint weights.
        res = self.client.put(
            f"/api/ledgers/{gid}/transactions/{old_expense['id']}",
            json={
                "description": "Old expense edited",
                "amount": 200,
                "currency": "GBP",
                "paid_by": joint["id"],
                "shares": [{"person_id": alice["id"], "weight": 1}],
            },
        )
        self.assertEqual(res.status_code, 200, res.get_json())
        data = self.get_ledger(gid)
        gbp = next(c for c in data["settlement"]["currencies"] if c["currency"] == "GBP")
        balances = {row["name"]: row["amount"] for row in gbp["balances"]}
        self.assertAlmostEqual(balances["Alice"], -180.0)
        self.assertAlmostEqual(balances["Bob"], 180.0)

    def test_conversion_merges_balances_into_target_currency(self):
        ledger = self.create_ledger(currencies=["USD", "EUR"])
        gid = ledger["id"]
        alice = self.add_person(gid, "Alice")
        bob = self.add_person(gid, "Bob")

        res = self.client.post(
            f"/api/ledgers/{gid}/transactions",
            json={
                "description": "Hotel",
                "amount": 100,
                "currency": "USD",
                "paid_by": alice["id"],
                "shares": [{"person_id": bob["id"], "weight": 1}],
            },
        )
        self.assertEqual(res.status_code, 201, res.get_json())

        with mock.patch(
            "treewise.currency.conversion_rates",
            return_value={"USD": 0.9},
        ) as mocked_rates:
            res = self.client.post(
                f"/api/ledgers/{gid}/conversion",
                json={"to_currency": "EUR", "description": "Settle in EUR"},
            )
            mocked_rates.assert_called_once_with(["USD"], "EUR")
        self.assertEqual(res.status_code, 201, res.get_json())
        self.assertEqual(res.get_json()["rates"], {"USD": 0.9})

        data = self.get_ledger(gid)
        by_currency = {c["currency"]: c for c in data["settlement"]["currencies"]}
        eur_balances = {row["name"]: row["amount"] for row in by_currency["EUR"]["balances"]}
        self.assertAlmostEqual(eur_balances["Alice"], 90.0)
        self.assertAlmostEqual(eur_balances["Bob"], -90.0)
        self.assertEqual(by_currency["USD"]["transfers"], [])

        lines = (self.data_dir / "ledgers").glob("*/transactions.jsonl")
        tx_path = next(path for path in lines if path.read_text().strip())
        txs = [json.loads(line) for line in tx_path.read_text().splitlines()]
        self.assertEqual([tx["type"] for tx in txs], ["expense", "conversion"])

    def test_empty_currencies_allow_all_and_settings_can_restrict(self):
        ledger = self.create_ledger(currencies=[])
        gid = ledger["id"]
        alice = self.add_person(gid, "Alice")
        bob = self.add_person(gid, "Bob")

        res = self.client.post(
            f"/api/ledgers/{gid}/transactions",
            json={
                "description": "Sushi",
                "amount": 100,
                "currency": "JPY",
                "paid_by": alice["id"],
                "shares": [{"person_id": bob["id"], "weight": 1}],
            },
        )
        self.assertEqual(res.status_code, 201, res.get_json())

        with mock.patch(
            "treewise.currency.conversion_rates",
            return_value={"JPY": 0.01},
        ) as mocked_rates:
            res = self.client.post(
                f"/api/ledgers/{gid}/conversion",
                json={"to_currency": "EUR"},
            )
            mocked_rates.assert_called_once_with(["JPY"], "EUR")
        self.assertEqual(res.status_code, 201, res.get_json())

        data = self.get_ledger(gid)
        by_currency = {c["currency"]: c for c in data["settlement"]["currencies"]}
        eur = {row["name"]: row["amount"] for row in by_currency["EUR"]["balances"]}
        self.assertAlmostEqual(eur["Alice"], 1.0)
        self.assertAlmostEqual(eur["Bob"], -1.0)

        res = self.client.put(
            f"/api/ledgers/{gid}/config", json={"currencies": ["GBP"]}
        )
        self.assertEqual(res.status_code, 200)
        res = self.client.post(
            f"/api/ledgers/{gid}/transactions",
            json={
                "description": "Tea",
                "amount": 5,
                "currency": "USD",
                "paid_by": alice["id"],
                "shares": [{"person_id": alice["id"], "weight": 1}],
            },
        )
        self.assertEqual(res.status_code, 400)

        res = self.client.put(
            f"/api/ledgers/{gid}/config", json={"currencies": []}
        )
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.get_json()["currencies"], [])

    def test_multiple_conversions_include_prior_target_currencies(self):
        ledger = self.create_ledger(currencies=["USD", "EUR", "GBP"])
        gid = ledger["id"]
        alice = self.add_person(gid, "Alice")
        bob = self.add_person(gid, "Bob")
        res = self.client.post(
            f"/api/ledgers/{gid}/transactions",
            json={
                "description": "Hotel",
                "amount": 100,
                "currency": "USD",
                "paid_by": alice["id"],
                "shares": [{"person_id": bob["id"], "weight": 1}],
            },
        )
        self.assertEqual(res.status_code, 201)

        with mock.patch(
            "treewise.currency.conversion_rates",
            side_effect=[
                {"USD": 0.9},
                {"EUR": 0.8, "USD": 0.75},
            ],
        ) as mocked_rates:
            res = self.client.post(
                f"/api/ledgers/{gid}/conversion", json={"to_currency": "EUR"}
            )
            self.assertEqual(res.status_code, 201, res.get_json())
            res = self.client.post(
                f"/api/ledgers/{gid}/conversion", json={"to_currency": "GBP"}
            )
            self.assertEqual(res.status_code, 201, res.get_json())
            self.assertEqual(
                [call.args for call in mocked_rates.call_args_list],
                [(["USD"], "EUR"), (["EUR", "USD"], "GBP")],
            )

        data = self.get_ledger(gid)
        by_currency = {c["currency"]: c for c in data["settlement"]["currencies"]}
        gbp = {row["name"]: row["amount"] for row in by_currency["GBP"]["balances"]}
        self.assertAlmostEqual(gbp["Alice"], 72.0)
        self.assertAlmostEqual(gbp["Bob"], -72.0)

    def test_scoped_conversion_limits_people_and_source_currencies(self):
        ledger = self.create_ledger(currencies=["USD", "GBP", "EUR"])
        gid = ledger["id"]
        alice = self.add_person(gid, "Alice")
        bob = self.add_person(gid, "Bob")
        carol = self.add_person(gid, "Carol")
        dave = self.add_person(gid, "Dave")

        def add_expense(description, amount, currency, paid_by, shares):
            res = self.client.post(
                f"/api/ledgers/{gid}/transactions",
                json={
                    "description": description,
                    "amount": amount,
                    "currency": currency,
                    "paid_by": paid_by["id"],
                    "shares": [{"person_id": shares["id"], "weight": 1}],
                },
            )
            self.assertEqual(res.status_code, 201, res.get_json())

        add_expense("A-B", 100, "USD", alice, bob)
        add_expense("C-D", 60, "USD", carol, dave)
        add_expense("A-B GBP", 50, "GBP", alice, bob)

        with mock.patch(
            "treewise.currency.conversion_rates",
            return_value={"USD": 0.9},
        ) as mocked_rates:
            res = self.client.post(
                f"/api/ledgers/{gid}/conversion",
                json={
                    "to_currency": "EUR",
                    "from_currencies": ["USD"],
                    "people": [alice["id"], bob["id"]],
                },
            )
        self.assertEqual(res.status_code, 201, res.get_json())
        mocked_rates.assert_called_once_with(["USD"], "EUR")
        conversion = res.get_json()
        self.assertEqual(conversion["people"], [alice["id"], bob["id"]])
        self.assertEqual(conversion["rates"], {"USD": 0.9})

        data = self.get_ledger(gid)
        by_currency = {c["currency"]: c for c in data["settlement"]["currencies"]}
        usd = {row["name"]: row["amount"] for row in by_currency["USD"]["balances"]}
        eur = {row["name"]: row["amount"] for row in by_currency["EUR"]["balances"]}
        gbp = {row["name"]: row["amount"] for row in by_currency["GBP"]["balances"]}
        self.assertAlmostEqual(usd["Alice"], 0.0)
        self.assertAlmostEqual(usd["Bob"], 0.0)
        self.assertAlmostEqual(usd["Carol"], 60.0)
        self.assertAlmostEqual(usd["Dave"], -60.0)
        self.assertAlmostEqual(eur["Alice"], 90.0)
        self.assertAlmostEqual(eur["Bob"], -90.0)
        self.assertAlmostEqual(gbp["Alice"], 50.0)
        self.assertAlmostEqual(gbp["Bob"], -50.0)

    def test_conversion_still_handles_currency_removed_from_allowed_list(self):
        ledger = self.create_ledger(currencies=["USD", "EUR"])
        gid = ledger["id"]
        alice = self.add_person(gid, "Alice")
        bob = self.add_person(gid, "Bob")
        self.client.post(
            f"/api/ledgers/{gid}/transactions",
            json={
                "description": "Hotel",
                "amount": 100,
                "currency": "USD",
                "paid_by": alice["id"],
                "shares": [{"person_id": bob["id"], "weight": 1}],
            },
        )
        res = self.client.put(f"/api/ledgers/{gid}/config", json={"currencies": ["EUR"]})
        self.assertEqual(res.status_code, 200)

        with mock.patch(
            "treewise.currency.conversion_rates",
            return_value={"USD": 0.9},
        ) as mocked_rates:
            res = self.client.post(
                f"/api/ledgers/{gid}/conversion", json={"to_currency": "EUR"}
            )
            self.assertEqual(res.status_code, 201, res.get_json())
            mocked_rates.assert_called_once_with(["USD"], "EUR")

        data = self.get_ledger(gid)
        eur = next(c for c in data["settlement"]["currencies"] if c["currency"] == "EUR")
        balances = {row["name"]: row["amount"] for row in eur["balances"]}
        self.assertAlmostEqual(balances["Alice"], 90.0)
        self.assertAlmostEqual(balances["Bob"], -90.0)

    def test_invalid_weight_and_password_types_rejected(self):
        res = self.client.post(
            "/api/ledgers",
            json={"name": "Bad password", "currencies": [], "password": 1234},
        )
        self.assertEqual(res.status_code, 400)

        ledger = self.create_ledger()
        gid = ledger["id"]
        alice = self.add_person(gid, "Alice")
        bob = self.add_person(gid, "Bob")
        res = self.client.post(
            f"/api/ledgers/{gid}/people",
            json={
                "name": "Household",
                "kind": "joint",
                "members": [
                    {"person_id": alice["id"], "weight": 3},
                    {"person_id": bob["id"], "weight": "1e10000"},
                ],
            },
        )
        self.assertEqual(res.status_code, 400)

    def test_corrupt_ledger_config_does_not_break_other_ledgers(self):
        ledger = self.create_ledger()
        corrupt = self.data_dir / "ledgers" / "00000000-0000-0000-0000-000000000000"
        corrupt.mkdir(parents=True)
        (corrupt / "config.json").write_text("{not json")
        data = self.get_ledger(ledger["id"])
        self.assertEqual(data["id"], ledger["id"])

    def test_disallowed_currency_rejected(self):
        gid = self.create_ledger(currencies=["GBP"])["id"]
        alice = self.add_person(gid, "Alice")
        res = self.client.post(
            f"/api/ledgers/{gid}/transactions",
            json={
                "description": "Coffee",
                "amount": 5,
                "currency": "USD",
                "paid_by": alice["id"],
                "shares": [{"person_id": alice["id"], "weight": 1}],
            },
        )
        self.assertEqual(res.status_code, 400)

    def test_password_protection_flow(self):
        creator = self.login_client()
        ledger = self.create_ledger(client=creator, password="secret")
        gid = ledger["id"]

        # The creator is remembered as unlocked.
        unlocked = self.get_ledger(gid, client=creator)
        self.assertFalse(unlocked["locked"])
        self.assertTrue(unlocked["has_password"])

        other = self.app.test_client()
        res = other.get(f"/api/ledgers/{gid}")
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.get_json()["locked"])
        self.assertNotIn("people", res.get_json())

        res = other.post(f"/api/ledgers/{gid}/people", json={"name": "Alice"})
        self.assertEqual(res.status_code, 403)

        res = other.post(f"/api/ledgers/{gid}/unlock", json={"password": "wrong"})
        self.assertEqual(res.status_code, 401)

        res = other.post(f"/api/ledgers/{gid}/unlock", json={"password": "secret"})
        self.assertEqual(res.status_code, 200)
        unlocked = self.get_ledger(gid, client=other)
        self.assertFalse(unlocked["locked"])
        self.assertEqual(unlocked["people"], [])

        res = other.put(f"/api/ledgers/{gid}/config", json={"remove_password": True})
        self.assertEqual(res.status_code, 200)
        self.assertFalse(res.get_json()["has_password"])
        self.assertFalse(self.get_ledger(gid, client=creator)["locked"])

    def test_delete_ledger_removes_folder_and_requires_password(self):
        protected = self.login_client()
        ledger = self.create_ledger(client=protected, password="secret")
        gid = ledger["id"]
        self.add_person(gid, "Alice", client=protected)
        ledger_folder = next((self.data_dir / "ledgers").iterdir())

        other = self.app.test_client()
        res = other.delete(f"/api/ledgers/{gid}")
        self.assertEqual(res.status_code, 403)
        res = other.post(f"/api/ledgers/{gid}/unlock", json={"password": "secret"})
        self.assertEqual(res.status_code, 200)
        res = other.delete(f"/api/ledgers/{gid}")
        self.assertEqual(res.status_code, 200, res.get_json())
        self.assertEqual(res.get_json(), {"ok": True})

        self.assertFalse(ledger_folder.exists())
        self.assertEqual(list((self.data_dir / "ledgers").iterdir()), [])
        self.assertEqual(self.client.get(f"/api/ledgers/{gid}").status_code, 404)

    def test_person_in_use_cannot_be_deleted(self):
        gid = self.create_ledger()["id"]
        alice = self.add_person(gid, "Alice")
        bob = self.add_person(gid, "Bob")
        res = self.client.post(
            f"/api/ledgers/{gid}/transactions",
            json={
                "description": "Snacks",
                "amount": 10,
                "currency": "GBP",
                "paid_by": alice["id"],
                "shares": [{"person_id": bob["id"], "weight": 1}],
            },
        )
        self.assertEqual(res.status_code, 201)
        res = self.client.delete(f"/api/ledgers/{gid}/people/{bob['id']}")
        self.assertEqual(res.status_code, 409)

    def test_first_run_setup_and_login(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = create_app(Path(tmp) / "data")
            client = app.test_client()
            res = client.get("/api/setup/status")
            self.assertEqual(res.status_code, 200)
            self.assertEqual(res.get_json(), {"setup_required": True})
            self.assertEqual(client.get("/api/auth/me").status_code, 401)

            res = client.post("/api/setup", json={"username": "ad", "password": "secret1"})
            self.assertEqual(res.status_code, 400)
            res = client.post("/api/setup", json={"username": "admin", "password": "123"})
            self.assertEqual(res.status_code, 400)

            res = client.post(
                "/api/setup", json={"username": "admin", "password": "secret1"}
            )
            self.assertEqual(res.status_code, 201, res.get_json())
            self.assertEqual(res.get_json()["role"], "admin")
            self.assertFalse(
                client.get("/api/setup/status").get_json()["setup_required"]
            )
            self.assertEqual(client.get("/api/auth/me").get_json()["username"], "admin")

            res = client.post(
                "/api/setup", json={"username": "other", "password": "secret2"}
            )
            self.assertEqual(res.status_code, 409)

            users_file = Path(tmp) / "data" / "users.json"
            self.assertTrue(users_file.is_file())
            stored = json.loads(users_file.read_text())
            self.assertNotIn("password", stored["users"][0])
            self.assertNotEqual(stored["users"][0]["password_hash"], "secret1")

            self.assertEqual(client.post("/api/auth/logout").status_code, 200)
            self.assertEqual(client.get("/api/auth/me").status_code, 401)
            res = client.post(
                "/api/auth/login", json={"username": "admin", "password": "wrong"}
            )
            self.assertEqual(res.status_code, 401)
            res = client.post(
                "/api/auth/login", json={"username": "admin", "password": "secret1"}
            )
            self.assertEqual(res.status_code, 200)

    def test_admin_creates_users_and_lists_all_ledgers(self):
        self.assertFalse(self.client.get("/api/setup/status").get_json()["setup_required"])

        res = self.client.post(
            "/api/users",
            json={"username": "alice", "password": "secret2", "role": "member"},
        )
        self.assertEqual(res.status_code, 201, res.get_json())
        alice_id = res.get_json()["id"]
        res = self.client.get("/api/users")
        self.assertEqual(res.status_code, 200)
        self.assertEqual({u["username"] for u in res.get_json()}, {"admin", "alice"})

        alice = self.login_client("alice", "secret2")
        self.assertEqual(alice.get("/api/users").status_code, 403)
        self.assertEqual(
            alice.post(
                "/api/users",
                json={"username": "bob", "password": "secret3", "role": "member"},
            ).status_code,
            403,
        )

        trip = self.create_ledger(name="Trip", currencies=[])
        trip_alice = self.add_person(trip["id"], "Alice")
        trip_bob = self.add_person(trip["id"], "Bob")
        res = self.client.post(
            f"/api/ledgers/{trip['id']}/people",
            json={
                "name": "Household",
                "kind": "joint",
                "members": [
                    {"person_id": trip_alice["id"], "weight": 1},
                    {"person_id": trip_bob["id"], "weight": 1},
                ],
            },
        )
        self.assertEqual(res.status_code, 201, res.get_json())
        secret = self.create_ledger(name="Secret", password="pass", currencies=["GBP"])
        self.add_person(secret["id"], "Carol")
        alice_trip = self.create_ledger(client=alice, name="Alice trip", currencies=[])

        # Admin sees every ledger; a normal user only sees their own.
        res = self.client.get("/api/ledgers")
        self.assertEqual(res.status_code, 200)
        ledgers = {ledger["id"]: ledger for ledger in res.get_json()}
        self.assertEqual(len(ledgers), 3)
        self.assertEqual(ledgers[trip["id"]]["people"], ["Alice", "Bob"])
        self.assertTrue(ledgers[secret["id"]]["locked"])
        self.assertEqual(ledgers[alice_trip["id"]]["owner_id"], alice_id)
        self.assertNotIn("password_hash", ledgers[secret["id"]])

        res = alice.get("/api/ledgers")
        self.assertEqual(res.status_code, 200)
        self.assertEqual([ledger["id"] for ledger in res.get_json()], [alice_trip["id"]])

        # Non-admin cannot clear someone else's ledger or delete it.
        self.assertEqual(
            alice.post(f"/api/ledgers/{secret['id']}/clear-password").status_code, 403
        )
        self.assertEqual(alice.delete(f"/api/ledgers/{secret['id']}").status_code, 403)

        # Admin can clear a password and delete without unlocking it.
        res = self.client.post(f"/api/ledgers/{secret['id']}/clear-password")
        self.assertEqual(res.status_code, 200, res.get_json())
        self.assertFalse(self.client.get(f"/api/ledgers/{secret['id']}").get_json()["locked"])
        self.assertEqual(self.client.delete(f"/api/ledgers/{secret['id']}").status_code, 200)

        # Owner can delete their own ledger from the list.
        self.assertEqual(alice.delete(f"/api/ledgers/{alice_trip['id']}").status_code, 200)
        self.assertEqual(alice.get("/api/ledgers").get_json(), [])

        # Profile update and user deletion protections.
        res = alice.put("/api/auth/profile", json={"username": "alice2"})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.get_json()["username"], "alice2")
        res = alice.put(
            "/api/auth/profile",
            json={"current_password": "wrong", "new_password": "newsecret"},
        )
        self.assertEqual(res.status_code, 400)
        res = alice.put(
            "/api/auth/profile",
            json={"current_password": "secret2", "new_password": "newsecret"},
        )
        self.assertEqual(res.status_code, 200)
        self.assertEqual(alice.get("/api/auth/me").status_code, 200)
        self.assertEqual(
            self.client.delete(f"/api/users/{self.client.get('/api/auth/me').get_json()['id']}").status_code,
            400,
        )
        self.assertEqual(self.client.delete(f"/api/users/{alice_id}").status_code, 200)

    def test_page_and_static_frontend_are_served(self):
        res = self.client.get("/")
        self.assertEqual(res.status_code, 200)
        self.assertIn(b"Treewise", res.data)
        self.assertIn(b"/manifest.json", res.data)
        res = self.client.get("/static/js/app.js")
        self.assertEqual(res.status_code, 200)
        res = self.client.get("/static/js/ledger.js")
        self.assertEqual(res.status_code, 200)
        res = self.client.get("/static/js/auth.js")
        self.assertEqual(res.status_code, 200)
        res = self.client.get("/static/js/settings.js")
        self.assertEqual(res.status_code, 200)
        res = self.client.get("/static/js/ledgers.js")
        self.assertEqual(res.status_code, 200)
        res = self.client.get("/static/js/i18n.js")
        self.assertEqual(res.status_code, 200)
        res = self.client.get("/static/i18n/languages.json")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.get_json(), ["en", "es", "fr"])
        res = self.client.get("/static/i18n/en.json")
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertEqual(data["flag"], "🇬🇧")
        self.assertIn("messages", data)
        res = self.client.get("/static/js/theme.js")
        self.assertEqual(res.status_code, 200)
        res = self.client.get("/api/themes")
        self.assertEqual(res.status_code, 200)
        themes = res.get_json()
        for name in ("nord", "light"):
            self.assertIn(name, themes)
        self.assertNotIn("composition-red-yellow", themes)
        self.assertNotIn("composition-blue-yellow", themes)
        res = self.client.get("/static/theme/light.json")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.get_json()["icon"], "☀️")
        res = self.client.get("/static/theme/nord.json")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.get_json()["icon"], "🌙")
        res = self.client.get("/admin")
        self.assertEqual(res.status_code, 404)

    def test_currencies_are_loaded_from_file_at_startup(self):
        res = self.client.get("/api/currencies")
        self.assertEqual(res.status_code, 200)
        codes = res.get_json()
        self.assertEqual(codes[:4], ["ARS", "EUR", "GBP", "USD"])
        self.assertIn("JPY", codes)
        self.assertEqual(len(codes), len(set(codes)))
        self.mock_fetch_rates.assert_not_called()

    def test_pwa_manifest_service_worker_and_icons(self):
        res = self.client.get("/manifest.json")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.mimetype, "application/manifest+json")
        manifest = res.get_json()
        self.assertEqual(manifest["name"], "Treewise")
        self.assertEqual(manifest["display"], "standalone")
        self.assertEqual(manifest["start_url"], "/")
        self.assertTrue(any(icon["sizes"] == "512x512" for icon in manifest["icons"]))
        for icon in manifest["icons"]:
            icon_res = self.client.get(icon["src"])
            self.assertEqual(icon_res.status_code, 200, icon["src"])

        res = self.client.get("/sw.js")
        self.assertEqual(res.status_code, 200)
        self.assertIn("treewise", res.get_data(as_text=True))
        self.assertEqual(res.headers.get("Cache-Control"), "no-cache")
        self.assertIn("javascript", res.mimetype)


if __name__ == "__main__":
    unittest.main()
