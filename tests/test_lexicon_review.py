from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from bookrelay.desk import RelayDesk
from bookrelay.fixtures import load_scenario, load_settings, stage_initial
from bookrelay.storage import Problem


def alias(source, target, priority=10, scope='*'):
    row = {'source': source, 'target': target, 'priority': priority}
    if scope != '*':
        row['scope'] = scope
    return row


class TestLexiconTrial(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.now = 1780000400
        self.desk = RelayDesk(Path(folder.name) / 'lexicon.sqlite3', load_settings(), lambda: self.now)
        self.scenario = load_scenario()
        stage_initial(self.desk, self.scenario)

    def manage(self, operation, payload):
        return self.desk.manage(operation, payload)

    def assert_code(self, code, callable_, *args):
        with self.assertRaises(Problem) as caught:
            callable_(*args)
        self.assertEqual(caught.exception.code, code)

    def trial(self, trial_id, entries, probes, generation=1):
        return self.manage('lexicon_trial', {'trial': trial_id, 'expected_generation': generation,
                                             'entries': entries, 'probes': probes})

    def publish(self, trial_id, entries, effective_at=None, generation=1):
        return self.manage('lexicon', {'trial': trial_id, 'expected_generation': generation,
                                       'effective_at': self.now if effective_at is None else effective_at,
                                       'entries': entries})

    def head(self):
        with self.desk.ledger.transaction() as tx:
            return tx.edition('lexicon')

    def test_publish_requires_a_trial_conclusion(self):
        entries = [alias('童书接力', '童书交换')]
        self.assert_code('invalid_text', self.manage, 'lexicon',
                         {'expected_generation': 1, 'effective_at': self.now, 'entries': entries})
        # A missing trial id can never promote a new lexicon edition.
        self.assertEqual(self.head().generation, 1)

    def test_unknown_trial_is_rejected(self):
        entries = [alias('童书接力', '童书交换')]
        self.assert_code('trial_missing', self.publish, 'never-run', entries)

    def test_verified_alias_is_published_and_unverified_alias_withheld(self):
        # 通用地标可核实配对；街区同名旧称没有任何探针触发，必须扣留。
        entries = [alias('童书接力', '童书交换', 20), alias('无证据旧称', '童书交换', 5)]
        verdict = self.trial('partial-trial', entries, [{'probe_id': 'p1', 'text': '童书接力'}])
        self.assertEqual(verdict['sample_count'], 1)
        self.assertTrue(verdict['probes'][0]['paired'])
        outcome = self.publish('partial-trial', entries)
        self.assertEqual(outcome['published'], 1)
        self.assertEqual(outcome['withheld'], ['无证据旧称'])
        self.assertEqual(self.head().generation, 2)
        sources = {rule['source'] for rule in self.head().value}
        self.assertEqual(sources, {'童书接力'})

    def test_failed_publish_keeps_the_previous_lexicon_edition(self):
        # The candidate rewrite points at a term that no catalog entry carries, so pairing fails.
        entries = [alias('查无此地', '无人使用的词')]
        self.trial('dead-trial', entries, [{'probe_id': 'p1', 'text': '查无此地'}])
        before = self.head().marker
        self.assert_code('lexicon_without_verified_pairing', self.publish, 'dead-trial', entries)
        self.assertEqual(self.head().marker, before)
        self.assertEqual(self.head().generation, 1)

    def test_same_probe_retry_is_idempotent_and_counted_once(self):
        entries = [alias('童书接力', '童书交换')]
        probe = {'probe_id': 'p1', 'text': '童书接力'}
        first = self.trial('retry-trial', entries, [probe])
        second = self.trial('retry-trial', entries, [probe])
        self.assertEqual(first['sample_count'], 1)
        self.assertEqual(second['sample_count'], 1)
        self.assertTrue(second['duplicate'])
        # Replaying the whole trial document leaves the verdict unchanged.
        self.assertEqual(first['verified'], second['verified'])

    def test_same_probe_id_with_changed_request_conflicts(self):
        entries = [alias('童书接力', '童书交换')]
        self.trial('conflict-trial', entries, [{'probe_id': 'p1', 'text': '童书接力'}])
        self.assert_code('probe_conflict', self.trial, 'conflict-trial', entries,
                         [{'probe_id': 'p1', 'text': '亲子阅读'}])

    def test_distinct_probes_each_count_as_a_sample(self):
        entries = [alias('童书接力', '童书交换'), alias('亲子阅读', '童书交换', 12)]
        verdict = self.trial('two-sample-trial', entries,
                             [{'probe_id': 'p1', 'text': '童书接力'}, {'probe_id': 'p2', 'text': '亲子阅读'}])
        self.assertEqual(verdict['sample_count'], 2)
        self.assertEqual(len(verdict['verified']), 2)

    def test_upstream_change_invalidates_the_trial_conclusion(self):
        entries = [alias('童书接力', '童书交换')]
        self.trial('stale-upstream-trial', entries, [{'probe_id': 'p1', 'text': '童书接力'}])
        # A new restrictions edition moves an upstream edition recorded by the verdict.
        self.manage('restrictions', {'expected_generation': 1, 'effective_at': self.now, 'rules': []})
        self.assert_code('trial_upstream_changed', self.publish, 'stale-upstream-trial', entries)
        # The stale conclusion cannot be extended either; a fresh trial id must rebind upstream.
        self.assert_code('trial_upstream_changed', self.trial, 'stale-upstream-trial', entries,
                         [{'probe_id': 'p1', 'text': '童书接力'}])
        self.assertEqual(self.trial('rebound-trial', entries,
                                    [{'probe_id': 'p1', 'text': '童书接力'}])['verified'],
                         self.trial('rebound-trial', entries, [{'probe_id': 'p1', 'text': '童书接力'}])['verified'])
        self.assertEqual(self.publish('rebound-trial', entries)['published'], 1)

    def test_trial_rejects_stale_lexicon_generation(self):
        entries = [alias('童书接力', '童书交换')]
        self.trial('gen-trial', entries, [{'probe_id': 'p1', 'text': '童书接力'}])
        self.publish('gen-trial', entries)
        self.assert_code('stale_generation', self.trial, 'gen-trial', entries,
                         [{'probe_id': 'p1', 'text': '童书接力'}])

    def test_publishing_different_candidates_than_trial_is_rejected(self):
        trial_entries = [alias('童书接力', '童书交换')]
        self.trial('candidate-trial', trial_entries, [{'probe_id': 'p1', 'text': '童书接力'}])
        swapped = [alias('童书接力', '亲子阅读')]
        self.assert_code('trial_candidate_changed', self.publish, 'candidate-trial', swapped)

    def test_scope_specific_alias_needs_a_matching_scope_probe(self):
        entries = [alias('童书接力', '童书交换', scope='shift')]
        # A global probe never fires the scope-scoped alias, so it cannot be verified.
        self.trial('scope-trial', entries, [{'probe_id': 'p1', 'text': '童书接力'}])
        before = self.head().marker
        self.assert_code('lexicon_without_verified_pairing', self.publish, 'scope-trial', entries)
        self.assertEqual(self.head().marker, before)
        # The matching scope probe exercises the alias and produces the pairing evidence.
        scoped = self.trial('scope-trial', entries,
                            [{'probe_id': 'p1', 'text': '童书接力'},
                             {'probe_id': 'p2', 'text': '童书接力', 'scope': 'shift'}])
        self.assertEqual(scoped['sample_count'], 2)
        self.assertEqual(self.publish('scope-trial', entries)['published'], 1)

    def test_trial_does_not_persist_a_receipt(self):
        entries = [alias('童书接力', '童书交换')]
        before = self.count('lexicon_trials')
        self.trial('no-receipt-trial', entries, [{'probe_id': 'p1', 'text': '童书接力'}])
        with self.desk.ledger.transaction() as tx:
            self.assertEqual(tx.sql.execute('SELECT COUNT(*) FROM receipts').fetchone()[0], 0)
            self.assertEqual(tx.sql.execute('SELECT COUNT(*) FROM lexicon_trials').fetchone()[0], before + 1)

    def count(self, table):
        with self.desk.ledger.transaction() as tx:
            return tx.sql.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0]

    def test_trial_runs_against_the_candidate_lexicon_not_the_published_one(self):
        # The live lexicon only knows 童书接力 -> 童书交换; the candidate adds a fresh landmark alias.
        entries = [alias('童书接力', '童书交换'), alias('新地标', '童书交换', 8)]
        verdict = self.trial('candidate-shadow-trial', entries,
                             [{'probe_id': 'p1', 'text': '童书接力'}, {'probe_id': 'p2', 'text': '新地标'}])
        fired = {item['probe_id']: item['fired'] for item in verdict['probes']}
        self.assertTrue(all(fired.values()))
        # The new alias is only promoted once its own probe verifies the pairing.
        self.assertEqual(self.publish('candidate-shadow-trial', entries)['published'], 2)


if __name__ == '__main__':
    unittest.main()
