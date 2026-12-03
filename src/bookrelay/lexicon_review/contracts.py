from dataclasses import dataclass

from ..storage import as_object, key


@dataclass(frozen=True)
class LexiconProbe:
    """One retrieval and route-pairing sample run against a candidate lexicon."""
    probe_id: str
    text: str
    scope: str

    @classmethod
    def read(cls, raw):
        as_object(raw, 'probe')
        probe_id = key(raw.get('probe_id'), 'probe_id')
        text = key(raw.get('text'), 'text', 420)
        scope = key(raw.get('scope', '*'), 'scope')
        return cls(probe_id, text, scope)


@dataclass(frozen=True)
class TrialRecord:
    trial_id: str
    base_generation: int
    candidate_digest: str
    upstream: dict
    probes: tuple[dict, ...]
    verified: tuple[str, ...]
    sample_count: int

    @classmethod
    def read(cls, row):
        payload = dict(row)
        payload['probes'] = tuple(payload['probes'])
        payload['verified'] = tuple(payload['verified'])
        return cls(**payload)
