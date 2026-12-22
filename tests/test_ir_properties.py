"""Property tests for WP-03 (stdlib, seeded): schema closure and canonical form.

Each property runs over ITERATIONS generated assemblies from a fixed seed.
A failure names the iteration's seed so it can be replayed with
`IrGenerator(random.Random(seed)).assembly()`.
"""

from __future__ import annotations

import json
import random
import unittest

from tests.helpers import IR_SCHEMA, NoNetworkTestCase, import_script
from tests.ir_generator import IrGenerator, shuffle_keys
from tests.ir_semantics import output_reference_problems

BASE_SEED = 20261222
ITERATIONS = 100


def seeds():
    return [BASE_SEED + i for i in range(ITERATIONS)]


class IrPropertyTests(NoNetworkTestCase):
    @classmethod
    def setUpClass(cls):
        cls.schema = json.loads(IR_SCHEMA.read_text(encoding="utf-8"))
        cls.docs = {seed: IrGenerator(random.Random(seed)).assembly() for seed in seeds()}

    def setUp(self):
        super().setUp()
        self.canonical = import_script("canonical_json")
        self.ir_validate = import_script("ir_validate")
        self.validator = self.ir_validate.make_validator(self.schema)

    def generate(self, seed):
        return json.loads(json.dumps(self.docs[seed]))

    def test_every_generated_ir_validates(self):
        for seed in seeds():
            doc = self.generate(seed)
            issues = self.ir_validate.validate(doc, self.validator)
            self.assertEqual(issues, [], f"seed {seed}")

    def test_generator_covers_every_schema_definition(self):
        seen = set()
        for seed in seeds():
            seen |= self.canonical.defs_visited(self.generate(seed), self.schema)
        self.assertEqual(sorted(self.canonical.schema_locations(self.schema) - seen), [])

    def test_generated_output_references_follow_the_reference_rule(self):
        for seed in seeds():
            self.assertEqual(output_reference_problems(self.generate(seed)), [], f"seed {seed}")

    def test_canonicalisation_is_idempotent(self):
        for seed in seeds():
            once = self.canonical.canonicalise(self.generate(seed), self.schema)
            twice = self.canonical.canonicalise(self.canonical.loads(once), self.schema)
            self.assertEqual(once, twice, f"seed {seed}")

    def test_canonical_form_preserves_content_up_to_set_order(self):
        for seed in seeds():
            doc = self.generate(seed)
            canonical = self.canonical.loads(self.canonical.canonicalise(doc, self.schema))
            expected = self.canonical.sort_sets(json.loads(json.dumps(doc)), self.schema)
            self.assertEqual(canonical, expected, f"seed {seed}")

    def test_reordering_object_keys_does_not_change_canonical_form(self):
        for seed in seeds():
            doc = self.generate(seed)
            shuffled = shuffle_keys(doc, random.Random(seed ^ 0x5EED))
            self.assertEqual(
                self.canonical.canonicalise(doc, self.schema),
                self.canonical.canonicalise(shuffled, self.schema),
                f"seed {seed}",
            )

    def test_shuffling_set_arrays_does_not_change_canonical_form(self):
        for seed in seeds():
            doc = self.generate(seed)
            shuffled = self.canonical.shuffle_sets(
                json.loads(json.dumps(doc)), random.Random(seed ^ 0xC0FFEE), self.schema
            )
            self.assertEqual(
                self.canonical.canonicalise(doc, self.schema),
                self.canonical.canonicalise(shuffled, self.schema),
                f"seed {seed}",
            )

    def test_canonical_numbers_round_trip(self):
        rng = random.Random(BASE_SEED)
        for _ in range(2000):
            value = rng.choice([
                rng.uniform(-1e3, 1e3),
                rng.random() * 10 ** rng.randint(-30, 30),
                float(rng.randint(-(2**53), 2**53)),
                rng.randint(-(2**53) + 1, 2**53 - 1),
            ])
            text = self.canonical.format_number(value)
            self.assertEqual(float(text), float(value), text)
            self.assertNotIn("E", text)


if __name__ == "__main__":
    unittest.main()
