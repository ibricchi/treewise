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

    def tearDown(self):
        self.tmp.cleanup()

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
            return_value={"USD": 0.9, "EUR": 1.0},
        ):
            res = self.client.post(
                f"/api/ledgers/{gid}/conversion",
                json={"to_currency": "EUR", "description": "Settle in EUR"},
            )
        self.assertEqual(res.status_code, 201, res.get_json())
        self.assertEqual(res.get_json()["rates"], {"USD": 0.9, "EUR": 1.0})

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
            return_value={"EUR": 1.0, "JPY": 0.01},
        ) as mocked_rates:
            res = self.client.post(
                f"/api/ledgers/{gid}/conversion",
                json={"to_currency": "EUR"},
            )
            mocked_rates.assert_called_once_with(["EUR", "JPY"], "EUR")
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
                {"EUR": 1.0, "USD": 0.9},
                {"EUR": 0.8, "GBP": 1.0, "USD": 0.75},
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
                [(["EUR", "USD"], "EUR"), (["EUR", "GBP", "USD"], "GBP")],
            )

        data = self.get_ledger(gid)
        by_currency = {c["currency"]: c for c in data["settlement"]["currencies"]}
        gbp = {row["name"]: row["amount"] for row in by_currency["GBP"]["balances"]}
        self.assertAlmostEqual(gbp["Alice"], 72.0)
        self.assertAlmostEqual(gbp["Bob"], -72.0)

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
            return_value={"EUR": 1.0, "USD": 0.9},
        ) as mocked_rates:
            res = self.client.post(
                f"/api/ledgers/{gid}/conversion", json={"to_currency": "EUR"}
            )
            self.assertEqual(res.status_code, 201, res.get_json())
            mocked_rates.assert_called_once_with(["EUR", "USD"], "EUR")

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
        creator = self.app.test_client()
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
        protected = self.app.test_client()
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

    def test_admin_setup_login_and_ledgers_listing(self):
        admin = self.app.test_client()

        res = admin.get("/admin")
        self.assertEqual(res.status_code, 200)
        self.assertIn(b"Admin", res.data)

        res = admin.get("/api/admin/status")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(
            res.get_json(),
            {"setup_required": True, "authenticated": False, "username": None},
        )
        self.assertEqual(admin.get("/api/admin/ledgers").status_code, 401)

        res = admin.post("/api/admin/setup", json={"username": "ad", "password": "secret1"})
        self.assertEqual(res.status_code, 400)
        res = admin.post("/api/admin/setup", json={"username": "admin", "password": "123"})
        self.assertEqual(res.status_code, 400)

        res = admin.post("/api/admin/setup", json={"username": "admin", "password": "secret1"})
        self.assertEqual(res.status_code, 201, res.get_json())
        self.assertEqual(res.get_json()["username"], "admin")

        admin_file = self.data_dir / "admin.json"
        self.assertTrue(admin_file.is_file())
        stored = json.loads(admin_file.read_text())
        self.assertNotIn("password", stored)
        self.assertNotEqual(stored["password_hash"], "secret1")

        res = admin.post("/api/admin/setup", json={"username": "other", "password": "secret2"})
        self.assertEqual(res.status_code, 409)

        res = admin.get("/api/admin/status")
        self.assertEqual(
            res.get_json(),
            {"setup_required": False, "authenticated": True, "username": "admin"},
        )

        trip = self.create_ledger(name="Trip", currencies=[])
        self.add_person(trip["id"], "Alice")
        self.add_person(trip["id"], "Bob")
        secret = self.create_ledger(name="Secret", password="pass", currencies=["GBP"])
        self.add_person(secret["id"], "Carol")

        res = admin.get("/api/admin/ledgers")
        self.assertEqual(res.status_code, 200)
        ledgers = {ledger["id"]: ledger for ledger in res.get_json()}
        self.assertEqual(len(ledgers), 2)
        self.assertEqual(ledgers[trip["id"]]["name"], "Trip")
        self.assertEqual(ledgers[trip["id"]]["people"], ["Alice", "Bob"])
        self.assertFalse(ledgers[trip["id"]]["locked"])
        self.assertEqual(ledgers[secret["id"]]["people"], ["Carol"])
        self.assertTrue(ledgers[secret["id"]]["locked"])
        self.assertNotIn("password_hash", ledgers[secret["id"]])

        res = admin.post("/api/admin/logout")
        self.assertEqual(res.status_code, 200)
        self.assertFalse(admin.get("/api/admin/status").get_json()["authenticated"])
        self.assertEqual(admin.get("/api/admin/ledgers").status_code, 401)

        res = admin.post("/api/admin/login", json={"username": "admin", "password": "wrong"})
        self.assertEqual(res.status_code, 401)
        res = admin.post("/api/admin/login", json={"username": "admin", "password": "secret1"})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(admin.get("/api/admin/ledgers").status_code, 200)

    def test_page_and_static_frontend_are_served(self):
        res = self.client.get("/")
        self.assertEqual(res.status_code, 200)
        self.assertIn(b"Treewise", res.data)
        self.assertIn(b"/manifest.json", res.data)
        res = self.client.get("/static/js/app.js")
        self.assertEqual(res.status_code, 200)
        res = self.client.get("/static/js/ledger.js")
        self.assertEqual(res.status_code, 200)

    def test_supported_currencies_are_fetched_once_at_startup(self):
        res = self.client.get("/api/currencies")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(
            [entry["code"] for entry in res.get_json()],
            ["EUR", "GBP", "JPY", "USD"],
        )
        self.client.get("/api/currencies")
        self.assertEqual(self.mock_fetch_rates.call_count, 1)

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
