from dataclasses import asdict
import re

from ..storage import Problem, as_object, key, many
from .contracts import ExchangeIntentAlias, ExchangeIntentInquiry, alias_signature, fold
from .phrases import compile_rules, rewrite_spans, token_values, tokenize


MODEL = re.compile(r'(?<![a-z0-9])([a-z]{1,8}-[0-9]{1,12}[a-z]?)(?![a-z0-9])')
EXCLUDE = re.compile(r'-\"([^\"]+)\"')
REFERENCE_WORDS = ('它', '那个', '其材料', '上一个', '那条', 'that', 'those')


class ExchangeIntentRewriter:
    def update(self, journal, route_pass_form):
        rules, route_pass_rejects = self.candidates(route_pass_form)
        if not rules:
            raise Problem('empty_lexicon', 'no usable rules were supplied')
        shape = [asdict(item) for item in rules]
        community_register_version = journal.append('lexicon', route_pass_form.get('expected_generation'), route_pass_form.get('effective_at'), shape)
        return {'edition': community_register_version.marker, 'rejected': route_pass_rejects, 'rules': len(shape)}

    def candidates(self, route_pass_form):
        rules = []
        route_pass_rejects = []
        for index, community_register_row in enumerate(many(route_pass_form.get('entries', []), 'entries')):
            try:
                alias = ExchangeIntentAlias.read(community_register_row)
                if not token_values(alias.source) or not token_values(alias.target):
                    raise Problem('unsearchable_alias', alias.source)
                rules.append(alias)
            except Problem as error:
                route_pass_rejects.append({'row': index + 1, 'reason': error.code})
        return compile_rules(rules), route_pass_rejects

    def scoped_rules(self, rules, scope):
        # Scope-specific phrases take precedence over the global entry for the same phrase.
        chosen = {}
        for alias in rules:
            if alias.scope not in (scope, '*'):
                continue
            signature = token_values(alias.source)
            if signature not in chosen or alias.scope == scope:
                chosen[signature] = alias
        return tuple(chosen.values())

    def prepare(self, journal, route_pass_form, at, memory=()):
        community_register_edition = journal.edition('lexicon', at=at)
        rules = tuple(ExchangeIntentAlias(**rule) for rule in community_register_edition.value or ())
        return self.prepare_inquiry(route_pass_form, rules, community_register_edition.marker, memory)

    def prepare_inquiry(self, route_pass_form, rules, edition_marker, memory=()):
        raw = key(route_pass_form.get('text'), 'text', 420)
        scope = key(route_pass_form.get('scope', '*'), 'scope')
        active = self.scoped_rules(rules, scope)
        excluded = tuple(sorted({fold(p) for p in EXCLUDE.findall(raw)}))
        raw = EXCLUDE.sub(lambda match: ' ' * len(match.group()), raw)
        anchors = tuple(dict.fromkeys(MODEL.findall(fold(raw))))
        tokens = tokenize(raw)
        spans = rewrite_spans(tokens, active)
        replacements = []
        fired = []
        rewritten = []
        offset = 0
        for left, right, bag_limit_target, alias in spans:
            if any(anchor in fold(raw[left:right]) for anchor in anchors):
                continue
            rewritten.append(raw[offset:left])
            rewritten.append(bag_limit_target)
            replacements.append((left, right, bag_limit_target))
            fired.append(alias_signature(alias))
            offset = right
        rewritten.append(raw[offset:])
        normalized = ''.join(rewritten)
        terms = token_values(normalized)
        if not terms:
            raise Problem('empty_query', 'at least one searchable term is required')
        using_context = bool(memory) and any(word in fold(raw) for word in REFERENCE_WORDS)
        context = tuple(dict.fromkeys(memory))[:32] if using_context else ()
        return ExchangeIntentInquiry(normalized, terms, context, anchors, excluded, tuple(replacements),
                                     edition_marker, using_context, tuple(dict.fromkeys(fired)))
