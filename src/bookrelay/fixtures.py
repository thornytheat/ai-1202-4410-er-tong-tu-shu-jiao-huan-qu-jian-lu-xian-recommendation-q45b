from pathlib import Path
import json


ROOT = Path(__file__).resolve().parents[2]


def load_settings(directory=None):
    location = Path(directory) if directory else ROOT/'configs'/'policy.json'
    with location.open(encoding='utf-8') as handle:
        return json.load(handle)


def load_scenario(dirty=False):
    path = ROOT/'sample_data'/('operational_changes.json' if dirty else 'working_register.json')
    with path.open(encoding='utf-8') as handle:
        return json.load(handle)


def stage_initial(desk, community_register_data):
    with desk.ledger.transaction(writing=True) as community_register_transaction:
        if community_register_transaction.edition('catalog').generation:
            return False
        prepared = desk.catalog.stage(community_register_transaction, community_register_data['catalog'])
        if prepared['rejected']:
            raise ValueError('initial records failed validation')
        desk.catalog.publish(community_register_transaction, community_register_data['publication'])
        desk.policies.update(community_register_transaction, community_register_data['policy'])
        desk.features.append(community_register_transaction, community_register_data['observations'])
        # The lexicon entry only accepts a verdict produced against the live upstream editions.
        desk.trial_lexicon(community_register_transaction, community_register_data['lexicon_trial'])
        desk.publish_lexicon(community_register_transaction, community_register_data['lexicon'])
        if desk.experiments is not None:
            desk.experiments.update(community_register_transaction, community_register_data['experiment'])
    return True


def follow_changes(desk, updates):
    staged = desk.manage('stage', updates['catalog'])
    checked = {'feed': staged, 'publication': desk.manage('publish', updates['publication'])}
    for operation, field in [('restrictions', 'policy'), ('observations', 'observations')]:
        checked[field] = desk.manage(operation, updates[field])
    # Re-run the trial against the new catalog, restrictions and observations before publishing.
    checked['lexicon_trial'] = desk.manage('lexicon_trial', updates['lexicon_trial'])
    checked['lexicon'] = desk.manage('lexicon', updates['lexicon'])
    if desk.experiments is not None and 'experiment' in updates:
        checked['experiment'] = desk.manage('experiment', updates['experiment'])
    return checked


def walkthrough(desk, dirty=False):
    normal = load_scenario()
    if not stage_initial(desk, normal):
        raise ValueError('the walkthrough starts with an empty data file')
    handoff_order = normal['query']
    initial = desk.search(handoff_order, 'reader')
    out = {'initial': initial}
    if dirty:
        updates = load_scenario(True)
        out['changes'] = follow_changes(desk, updates)
        out['current'] = desk.search(updates['query'], 'reader')
        with desk.ledger.transaction() as community_register_transaction:
            out['observed_versions'] = {relay_name: community_register_transaction.edition(relay_name).marker for relay_name in desk.streams}
    else:
        out['current'] = initial
    return out
