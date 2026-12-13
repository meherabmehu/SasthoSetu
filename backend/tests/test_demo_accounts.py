# -*- coding: utf-8 -*-
"""Accounts with published passwords must not appear on a reachable deployment.

The seed script runs on every production start. It used to create the demo
administrator, patient and doctor, and fifty seeded doctor logins, all with
passwords printed in this repository, and to re-enable and re-promote those
accounts on every restart. On a public deployment that is an administrator
account for anyone who reads the README.
"""
import importlib.util
import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

os.environ["APP_ENV"] = "test"
os.environ.setdefault("DATABASE_URL", "sqlite:///./test_demo_accounts.db")
os.environ.setdefault("SECRET_KEY", "test-secret-key-at-least-32-characters-long")

from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

from app.models.base import Base  # noqa: E402
from app.models.user import User  # noqa: E402

_SEED_PATH = Path(__file__).resolve().parents[2] / "scripts" / "seed_database.py"
if "seed_database" in sys.modules:
    seed = sys.modules["seed_database"]
else:
    _spec = importlib.util.spec_from_file_location("seed_database", _SEED_PATH)
    seed = importlib.util.module_from_spec(_spec)
    sys.modules["seed_database"] = seed
    _spec.loader.exec_module(seed)


def _plain_hash(password):
    """Stands in for bcrypt so the stored value shows which password was set."""
    return "plain:" + password


def _plain_verify(password, stored):
    return stored == "plain:" + password


class DemoAccountTests(unittest.TestCase):
    def setUp(self):
        engine = create_engine(
            "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool,
        )
        Base.metadata.create_all(bind=engine)
        self.db = sessionmaker(bind=engine)()
        self.addCleanup(self.db.close)
        for target, replacement in (("hash_password", _plain_hash), ("verify_password", _plain_verify)):
            patcher = patch.object(seed, target, replacement)
            patcher.start()
            self.addCleanup(patcher.stop)

    def _environment(self, app_env, explicit=None):
        env = {key: value for key, value in os.environ.items() if key != "SEED_DEMO_ACCOUNTS"}
        if explicit is not None:
            env["SEED_DEMO_ACCOUNTS"] = explicit
        return (
            patch.object(seed, "settings", SimpleNamespace(app_env=app_env)),
            patch.dict(os.environ, env, clear=True),
        )

    def test_demo_accounts_are_off_in_public_environments_unless_asked_for(self):
        cases = [
            ("development", None, True), ("test", None, True),
            ("staging", None, False), ("production", None, False),
            ("production", "true", True), ("development", "false", False),
        ]
        for app_env, explicit, expected in cases:
            settings_patch, env_patch = self._environment(app_env, explicit)
            with self.subTest(app_env=app_env, explicit=explicit), settings_patch, env_patch:
                self.assertIs(expected, seed.demo_accounts_enabled())

    def test_production_seeded_doctors_do_not_get_the_published_password(self):
        settings_patch, env_patch = self._environment("production")
        with settings_patch, env_patch:
            created = seed.seed_doctors(self.db)
        self.assertGreater(created, 0)
        doctors = self.db.query(User).filter(User.email.like(f"%{seed.SEEDED_DOCTOR_DOMAIN}")).all()
        self.assertEqual(created, len(doctors))
        self.assertFalse(any(
            doctor.password_hash == _plain_hash(seed.DEMO_DOCTOR_PASSWORD) for doctor in doctors
        ))

    def test_development_seeded_doctors_keep_the_documented_password(self):
        settings_patch, env_patch = self._environment("development")
        with settings_patch, env_patch:
            seed.seed_doctors(self.db)
        doctor = self.db.query(User).filter(User.email.like(f"%{seed.SEEDED_DOCTOR_DOMAIN}")).first()
        self.assertEqual(_plain_hash(seed.DEMO_DOCTOR_PASSWORD), doctor.password_hash)

    def test_reseeding_leaves_an_administrators_decision_in_place(self):
        seed.seed_demo_accounts(self.db)
        self.db.commit()
        admin = self.db.query(User).filter(User.email == "admin@sasthosetu.gov.bd").one()
        admin.is_active = False
        admin.role = "PATIENT"
        self.db.commit()

        seed.seed_demo_accounts(self.db)
        self.db.commit()
        self.db.refresh(admin)
        self.assertFalse(admin.is_active)
        self.assertEqual("PATIENT", admin.role)

    def test_accounts_still_using_a_published_password_are_reported(self):
        seed.seed_demo_accounts(self.db)
        self.db.commit()
        self.assertIn("admin@sasthosetu.gov.bd", seed.published_password_accounts(self.db))

        admin = self.db.query(User).filter(User.email == "admin@sasthosetu.gov.bd").one()
        admin.password_hash = _plain_hash("a-new-private-password")
        self.db.commit()
        self.assertNotIn("admin@sasthosetu.gov.bd", seed.published_password_accounts(self.db))


if __name__ == "__main__":
    unittest.main()
