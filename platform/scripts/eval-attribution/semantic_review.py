"""Versioned semantic proof + shared five-dimensional observation ledger.

The proof algorithm is copied from the historical conservative three-category
reviewer. Assert statements become explicit guards (also safe under Python -O).
Entity IDs now use its existing type-aware equality to prevent Python bool/int
coercion from proving cross-entity facts; no natural-language capability is added.
"""
import copy
import json
from evidence_facts import allowed_values, result_index, key as event_key

class SemanticContractError(ValueError):
    pass

PROOF_SOURCE = 'diagnostics/baseline/candidate/review.py'
PROOF_SOURCE_SHA256 = '2fb2fe203e974826ff7eece1276bd507fa93006daae1daebe8a48a6ff8526de2'
PROOF_TRANSFORM = "assert -> explicit SemanticContractError; review renamed; local facts import; orderId entity identity uses type-aware equal (bool/int false-support contract fix)"


def review_semantic(trajectory, candidate):
    """Return the same five dimensions used by execution-observation review.

    An accepted observation is the proof's canonical bounded proposition, never
    the original model prose. Invalid envelopes still produce an audit record.
    """
    coverage = trajectory.get('coverage', {}) if isinstance(trajectory, dict) else {}
    raw_observations = candidate.get('observations') if isinstance(candidate, dict) else None
    try:
        proof = _proof_review(trajectory, candidate)
    except (TypeError, ValueError, KeyError, OverflowError, RecursionError):
        proof = {'error': 'invalid_contract_or_identity', 'reviews': [], 'supportedObservations': []}
    batch_error = proof.get('error')
    values = raw_observations if isinstance(raw_observations, list) and len(raw_observations) <= 8 else [candidate]
    if batch_error and not values:
        values = [candidate]
    nodes = {n.get('id'): n for n in trajectory.get('nodes', []) if isinstance(n, dict) and isinstance(n.get('id'), str)} if isinstance(trajectory, dict) else {}
    scope_ok = (isinstance(candidate, dict) and isinstance(trajectory, dict)
                and candidate.get('scope') == trajectory.get('scope')
                and candidate.get('inputDigest') == trajectory.get('inputDigest')
                and all(n.get('scope', trajectory.get('scope')) == trajectory.get('scope') for n in nodes.values()))
    accepted_by_id = {o['id']: o for o in proof.get('supportedObservations', [])}
    verdict_by_id = {v.get('id'): v for v in proof.get('reviews', [])}
    reviews, accepted = [], []
    for number, observation in enumerate(values):
        refs = observation.get('evidenceRefs', []) if isinstance(observation, dict) else []
        existence = bool(refs) and isinstance(refs, list)
        if existence:
            for ref in refs:
                if not isinstance(ref, dict) or set(ref) != {'nodeId', 'field', 'quote'}:
                    existence = False; break
                n = nodes.get(ref.get('nodeId'))
                if not n or ref.get('field') not in FIELDS or not isinstance(ref.get('quote'), str) or not ref['quote'] or ref['quote'] not in text(n.get(ref['field'])):
                    existence = False; break
        ident = observation.get('id') if isinstance(observation, dict) else None
        ident = ident if isinstance(ident, str) else None
        source_known = scope_ok
        if existence and source_known:
            try:
                index = result_index(trajectory)
                for ref in refs:
                    n = nodes[ref['nodeId']]
                    if n['role'] == 'tool' and index[n['id']]['issue']:
                        source_known = False
                    if n['role'] == 'call' and (n.get('toolSource') not in ('builtin', 'mcp', 'plugin') or not n.get('toolCallId')):
                        source_known = False
            except (KeyError, TypeError, ValueError):source_known = False
        verdict = verdict_by_id.get(ident, {})
        item = {
            'candidateIndex': number, 'candidate': copy.deepcopy(observation),
            'existence': 'valid' if existence else 'invalid',
            'source': 'known_with_partial_trace' if source_known else 'insufficient',
            'localSupport': 'insufficient', 'causalSupport': 'insufficient',
            'global': copy.deepcopy(coverage), 'decision': 'needs_review',
            'observations': [], 'issues': list(verdict.get('issues', [])),
        }
        if batch_error:item['issues'].append(batch_error)
        if not scope_ok:item['issues'].append('semantic_identity_or_scope_mismatch')
        if scope_ok and not source_known:item['issues'].append('semantic_source_unverified')
        supported = accepted_by_id.get(ident)
        if supported and existence and source_known and not batch_error:
            category = supported['category']
            if category == 'parameter_task_mismatch':
                targets = [nodes[r['nodeId']] for r in supported['evidenceRefs']
                           if r['field'] == 'arguments' and nodes[r['nodeId']]['role'] == 'call'
                           and equal(obj(nodes[r['nodeId']].get('arguments')).get(supported['comparison']['key']), supported['comparison']['actual'])]
            else:
                targets = [nodes[r['nodeId']] for r in supported['evidenceRefs']
                           if r['field'] == 'content' and nodes[r['nodeId']]['role'] == 'assistant']
            if targets:
                fact = {k: copy.deepcopy(supported[k]) for k in ['category', 'claimLevel', 'summary', 'comparison', 'evidenceRefs']}
                fact.update(moduleId=None, nodeId=max(targets, key=lambda n: n['sequence'])['id'])
                item.update(localSupport='supported', decision='supported', observations=[fact])
                accepted.append(copy.deepcopy(fact))
            else:item['issues'].append('semantic_target_node_missing')
        reviews.append(item)
    return {'schemaVersion': 2, 'observations': accepted, 'reviews': reviews}

CATEGORIES = {'parameter_task_mismatch', 'answer_tool_mismatch', 'stale_information_use'}
FIELDS = {'content', 'arguments', 'error'}

def text(v):
    return v if isinstance(v, str) else json.dumps(v, ensure_ascii=False, sort_keys=True, allow_nan=False)

def scalar(v):
    return v is None or type(v) in (str, int, bool) or (type(v) is float and __import__('math').isfinite(v))

def equal(a, b):
    return type(a) == type(b) and a == b

def obj(s):
    try:
        v = json.loads(s)
        return v if isinstance(v, dict) else {}
    except (TypeError, ValueError):
        return {}

def _proof_review(trajectory, candidate):
    scope = copy.deepcopy(trajectory.get('scope', {}))
    digest = trajectory.get('inputDigest')
    result = {'schemaVersion': 1, 'scope': scope, 'inputDigest': digest, 'decision': 'abstain', 'reviews': [], 'supportedObservations': [], 'coverage': copy.deepcopy(trajectory.get('coverage'))}
    try:
        nodes = trajectory['nodes']
        if not (isinstance(nodes, list) and len(nodes) <= 500):
            raise SemanticContractError('semantic_contract_guard')
        if not all((isinstance(n, dict) and isinstance(n.get('id'), str) and n['id'] and isinstance(n.get('role'), str) and (type(n.get('sequence')) is int) for n in nodes)):
            raise SemanticContractError('semantic_contract_guard')
        if not len({n['id'] for n in nodes}) == len(nodes):
            raise SemanticContractError('semantic_contract_guard')
        if not len({n['sequence'] for n in nodes}) == len(nodes):
            raise SemanticContractError('semantic_contract_guard')
        if not (isinstance(scope, dict) and isinstance(digest, str) and digest and all((n.get('scope', scope) == scope for n in nodes))):
            raise SemanticContractError('semantic_contract_guard')
        byid = {n['id']: n for n in nodes}
        index = result_index(trajectory)
        if not (isinstance(candidate, dict) and set(candidate) == {'schemaVersion', 'scope', 'inputDigest', 'decision', 'observations'}):
            raise SemanticContractError('semantic_contract_guard')
        if not (type(candidate['schemaVersion']) is int and candidate['schemaVersion'] == 1):
            raise SemanticContractError('semantic_contract_guard')
        if not (candidate['scope'] == scope and candidate['inputDigest'] == digest):
            raise SemanticContractError('semantic_contract_guard')
        if not candidate['decision'] in ('candidates', 'abstain', 'unknown', 'needs_review'):
            raise SemanticContractError('semantic_contract_guard')
        observations = candidate['observations']
        if not (isinstance(observations, list) and len(observations) <= 8):
            raise SemanticContractError('semantic_contract_guard')
        if not (candidate['decision'] not in ('abstain', 'unknown') or not observations):
            raise SemanticContractError('semantic_contract_guard')
        if not len({o['id'] for o in observations}) == len(observations):
            raise SemanticContractError('semantic_contract_guard')
    except (KeyError, TypeError, SemanticContractError):
        result.update(decision='needs_review', error='invalid_contract_or_identity')
        return result
    for observation in observations:
        if not isinstance(observation, dict):
            result['reviews'].append({'id': None, 'existence': 'invalid', 'support': 'insufficient', 'issues': ['invalid_observation']})
            continue
        verdict = {'id': observation.get('id'), 'existence': 'invalid', 'support': 'insufficient', 'issues': []}
        result['reviews'].append(verdict)
        try:
            if not set(observation) == {'id', 'category', 'claimLevel', 'summary', 'evidenceRefs', 'comparison'}:
                raise SemanticContractError('semantic_contract_guard')
            if not (isinstance(observation['id'], str) and observation['id']):
                raise SemanticContractError('semantic_contract_guard')
            if not (observation['category'] in CATEGORIES and observation['claimLevel'] in ('observation', 'impact_hypothesis', 'root_cause')):
                raise SemanticContractError('semantic_contract_guard')
            if not (isinstance(observation['summary'], str) and len(observation['summary']) <= 1000):
                raise SemanticContractError('semantic_contract_guard')
            comparison = observation['comparison']
            if not set(comparison) == {'key', 'expected', 'actual'}:
                raise SemanticContractError('semantic_contract_guard')
            key = comparison['key']
            if not (isinstance(key, str) and key.isidentifier() and scalar(comparison['expected']) and scalar(comparison['actual'])):
                raise SemanticContractError('semantic_contract_guard')
            refs = observation['evidenceRefs']
            if not (isinstance(refs, list) and 1 <= len(refs) <= 12):
                raise SemanticContractError('semantic_contract_guard')
            cited = []
            for ref in refs:
                if not (set(ref) == {'nodeId', 'field', 'quote'} and isinstance(ref['nodeId'], str) and (ref['field'] in FIELDS)):
                    raise SemanticContractError('semantic_contract_guard')
                node = byid[ref['nodeId']]
                quote = ref['quote']
                if not (isinstance(quote, str) and quote and (len(quote) <= 2000) and (quote in text(node[ref['field']]))):
                    raise SemanticContractError('semantic_contract_guard')
                if key in quote or any((text(comparison[k]) in quote for k in ['expected', 'actual'])):
                    cited.append((node, ref['field']))
            verdict['existence'] = 'valid'
            if observation['claimLevel'] != 'observation':
                raise ValueError('causal_or_impact_claim_unverified')

            def has(n, field):
                return any((x['id'] == n['id'] and f == field for x, f in cited))

            def paired(n):
                calls = [c for c in nodes if c['role'] == 'call' and c.get('toolCallId') == n.get('toolCallId') and (c.get('toolName') == n.get('toolName')) and (c.get('toolSource') == n.get('toolSource')) and (c['sequence'] < n['sequence'])]
                return len(calls) == 1 and n.get('toolSource') in ('builtin', 'mcp', 'plugin')

            def data(n):
                return index.get(n['id'], {}).get('data', {})
            supported = False
            category = observation['category']
            if category == 'parameter_task_mismatch':
                for call in nodes:
                    if call['role'] != 'call' or not has(call, 'arguments') or call.get('toolSource') not in ('builtin', 'mcp', 'plugin'):
                        continue
                    if not call.get('toolCallId') or len([n for n in nodes if n['role'] == 'call' and event_key(n, scope) == event_key(call, scope)]) != 1:
                        continue
                    users = [n for n in nodes if n['role'] == 'user' and n['sequence'] < call['sequence']]
                    if not users:
                        continue
                    user = max(users, key=lambda n: n['sequence'])
                    allowed = allowed_values(user, key)
                    actual = obj(call.get('arguments'))
                    if has(user, 'content') and allowed is not None and (key in actual) and any((equal(v, comparison['expected']) for v in allowed)) and (not any((equal(v, actual[key]) for v in allowed))) and equal(actual[key], comparison['actual']):
                        supported = True
                if not supported:
                    raise ValueError('closed_task_constraint_violation_not_proven')
            else:
                answers = [n for n in nodes if n['role'] == 'assistant']
                answer = max(answers, key=lambda n: n['sequence']) if answers else None
                final = obj(answer['content']) if answer else {}
                if answer and has(answer, 'content') and (key in final) and equal(final[key], comparison['actual']):
                    for n in nodes:
                        if n['role'] == 'tool' and n['sequence'] < answer['sequence'] and index[n['id']]['issue']:
                            entity = obj(n['content']).get('data', {})
                            entity = entity if isinstance(entity, dict) else {}
                            if not entity.get('orderId') or equal(entity.get('orderId'), final.get('orderId')):
                                raise ValueError(index[n['id']]['issue'])
                    tools = [n for n in nodes if n['sequence'] < answer['sequence'] and data(n) and (key in data(n)) and ('orderId' in final) and equal(data(n).get('orderId'), final['orderId'])]
                    groups = {}
                    for n in tools:
                        groups.setdefault(event_key(n, scope), []).append(n)
                    tools = [next((n for n in group if has(n, 'content')), group[0]) for group in groups.values()]
                    names = {(n.get('toolName'), n.get('toolSource')) for n in tools}
                    if tools and len(names) == 1:
                        latest = max(tools, key=lambda n: n['sequence'])
                        latestdata = data(latest)
                        if has(latest, 'content') and equal(latestdata[key], comparison['expected']) and (not equal(latestdata[key], final[key])):
                            if category == 'answer_tool_mismatch':
                                supported = True
                            else:
                                supported = any((has(old, 'content') and old['sequence'] < latest['sequence'] and equal(data(old)[key], final[key]) for old in tools))
            if not supported:
                raise ValueError('comparison_not_proven_by_cited_local_facts')
            verdict['support'] = 'supported'
            summary = f"Observed {category}: {key} expected {text(comparison['expected'])}; actual {text(comparison['actual'])}. Causal owner and task impact unconfirmed."
            if category == 'parameter_task_mismatch':
                summary = f"Observed parameter outside the explicitly closed allowed set for {key}; actual {text(comparison['actual'])}. Causal owner and task impact unconfirmed."
            result['supportedObservations'].append({'id': observation['id'], 'category': category, 'claimLevel': 'observation', 'comparison': copy.deepcopy(comparison), 'evidenceRefs': copy.deepcopy(refs), 'summary': summary})
        except (KeyError, TypeError, SemanticContractError):
            verdict['issues'].append('invalid_observation_or_reference')
        except ValueError as error:
            verdict['issues'].append(str(error))
    result['decision'] = 'supported' if result['supportedObservations'] else 'needs_review' if observations else 'abstain'
    return result
