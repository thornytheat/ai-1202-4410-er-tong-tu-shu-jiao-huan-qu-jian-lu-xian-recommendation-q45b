from dataclasses import asdict

from ..exchange_intent.contracts import alias_signature
from ..storage import Problem, fingerprint, key, whole
from .contracts import TrialRecord


class LexiconReview:
    """Persists pre-publication trial verdicts and gates the lexicon entry on them."""

    def __init__(self, rewriter):
        self.rewriter = rewriter

    def load(self, journal, trial_id):
        stored = journal.trial(trial_id)
        if stored is None:
            raise Problem('trial_missing', trial_id, 404)
        return TrialRecord.read(stored[0]), stored[1], stored[2]

    def save(self, journal, record, now):
        journal.save_trial(record.trial_id, asdict(record), now)

    def bind(self, journal, at):
        """Upstream editions the verdict stands or falls on."""
        upstream = {}
        for stream in ('catalog', 'restrictions', 'observations'):
            upstream[stream] = journal.edition(stream, at=at).marker
        return upstream

    def evaluate(self, journal, candidate_aliases, form, now):
        trial_id = key(form.get('trial'), 'trial')
        head = journal.edition('lexicon')
        base = whole(form.get('expected_generation'), 'expected_generation')
        if head.generation != base:
            raise Problem('stale_generation', f'lexicon head is {head.generation}', 409)
        candidate_digest = fingerprint([asdict(alias) for alias in candidate_aliases])
        stored = journal.trial(trial_id)
        if stored is None:
            record = TrialRecord(trial_id, base, candidate_digest, self.bind(journal, now), (), (), 0)
            created = True
        else:
            record, _, _ = TrialRecord.read(stored[0]), stored[1], stored[2]
            created = False
            if record.base_generation != base:
                raise Problem('stale_generation', f'lexicon head is {head.generation}', 409)
            if record.candidate_digest != candidate_digest:
                raise Problem('trial_candidate_changed', trial_id, 409)
            self.require_fresh(journal, record, now)
        return record, created

    def require_fresh(self, journal, record, at):
        """An upstream rule change invalidates the conclusion; the entry must not reuse it."""
        current = self.bind(journal, at)
        moved = sorted(stream for stream, marker in current.items() if record.upstream.get(stream) != marker)
        if moved:
            raise Problem('trial_upstream_changed', ', '.join(moved), 409)

    def merge_probe(self, record, probe, fired, paired):
        outcomes = {item['probe_id']: item for item in record.probes}
        previous = outcomes.get(probe.probe_id)
        if previous is not None:
            # Same trial id plus the same sample is a retry: it must not be counted twice.
            if previous['request_digest'] != fingerprint({'text': probe.text, 'scope': probe.scope}):
                raise Problem('probe_conflict', probe.probe_id, 409)
            return record, True
        outcomes[probe.probe_id] = {
            'probe_id': probe.probe_id,
            'request_digest': fingerprint({'text': probe.text, 'scope': probe.scope}),
            'fired': tuple(fired),
            'paired': paired,
        }
        probes = tuple(sorted(outcomes.values(), key=lambda item: item['probe_id']))
        verified = set(record.verified)
        if paired:
            verified.update(fired)
        return TrialRecord(record.trial_id, record.base_generation, record.candidate_digest,
                           record.upstream, probes, tuple(sorted(verified)), record.sample_count + 1), False

    def publish(self, journal, form, now):
        trial_id = key(form.get('trial'), 'trial')
        record, _, _ = self.load(journal, trial_id)
        head = journal.edition('lexicon')
        base = whole(form.get('expected_generation'), 'expected_generation')
        if head.generation != base:
            raise Problem('stale_generation', f'lexicon head is {head.generation}', 409)
        if record.base_generation != base:
            raise Problem('trial_base_changed', trial_id, 409)
        candidate_aliases, rejected = self.rewriter.candidates(form)
        if not candidate_aliases:
            raise Problem('empty_lexicon', 'no usable rules were supplied')
        candidate_digest = fingerprint([asdict(alias) for alias in candidate_aliases])
        if record.candidate_digest != candidate_digest:
            raise Problem('trial_candidate_changed', trial_id, 409)
        # Upstream rule updates invalidate the trial, so a stale conclusion can never be published.
        self.require_fresh(journal, record, now)
        evidence = {alias_signature(alias): alias for alias in candidate_aliases}
        admitted = [alias for signature, alias in evidence.items() if signature in set(record.verified)]
        withheld = [alias for signature, alias in evidence.items() if signature not in set(record.verified)]
        if not admitted:
            # Nothing survived adjudication: keep the previous lexicon edition untouched.
            raise Problem('lexicon_without_verified_pairing', 'no entry has verifiable route-pairing evidence', 422)
        shape = [asdict(alias) for alias in admitted]
        edition = journal.append('lexicon', base, whole(form.get('effective_at'), 'effective_at'), shape)
        return {'edition': edition.marker, 'trial': trial_id, 'rejected': rejected,
                'published': len(shape), 'withheld': sorted(alias.source for alias in withheld),
                'sample_count': record.sample_count}
