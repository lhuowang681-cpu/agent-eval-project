"""Five-dimensional tool-observation review; local evidence is not causal proof.

Reuses the frozen explicit_review function and exact provenance parser. The
wrapper validates all references/source identities before accepting a candidate,
then removes any unsupported partial output and limits accepted facts to tool
execution observations. No model, network, database or rule classifier calls.
"""
import copy
import json
from evidence_facts import obj, result_index, key

REVIEW_SOURCE_SHA256 = 'a105cc8fe311e087fc74096d25bdc60182cc60a141e2a023ee770b5acfbe2665'
FACTS_SOURCE_SHA256 = '46ac60691cbf162a39967527e5fd1bc0ebd3e348c8fdb7f33284f7dec27a9d49'
REVIEW_SOURCE = "diagnostics/vnext/review.py"
FACTS_SOURCE = "diagnostics/baseline/candidate/facts.py"

def wire(v):return v if isinstance(v,str) else json.dumps(v,ensure_ascii=False,sort_keys=True)
def explicit_review(t,refs,claim='observation'):
 r={'schemaVersion':2,'existence':'valid','source':'insufficient','localSupport':'insufficient','causalSupport':'insufficient','global':t['coverage'].copy(),'decision':'needs_review','observations':[],'issues':[]}
 try:
  if not isinstance(refs,list) or len(refs)>32:raise ValueError('invalid_references')
  nodes={n['id']:n for n in t['nodes']};index=result_index(t)
  if len(nodes)!=len(t['nodes']):raise ValueError('duplicate_node')
  for ref in refs:
   n=nodes.get(ref.get('nodeId'));field=ref.get('field');quote=ref.get('quote')
   if not n or field not in ('content','error','arguments') or not isinstance(quote,str) or not quote or quote not in wire(n[field]):raise ValueError('invalid_reference')
  if any(n.get('scope',t['scope'])!=t['scope'] for n in t['nodes']):r['issues'].append('scope_mismatch');return r
  r['source']='known_with_partial_trace'
  for ref in refs:
   n=nodes[ref['nodeId']];field=ref['field'];body=obj(n['content'])
   if n['role']!='tool' or index[n['id']]['issue']:continue
   failed=(body.get('success') is False or body.get('ok') is False) if field=='content' else bool(n.get('error')) and isinstance(n['error'],dict) and not (body.get('success') is True or body.get('ok') is True) if field=='error' else False
   if failed:r['observations'].append({'category':'observed_execution_failure','claimLevel':'observation','nodeId':n['id'],'evidenceRefs':[ref.copy()],'summary':'Original cited field records an execution failure; causal owner unknown.'})
  if r['observations']:r['localSupport']='supported'
  if claim!='observation':r['issues'].append('causal_chain_unavailable');return r
  r['decision']='supported' if r['observations'] else 'needs_review'
 except (KeyError,TypeError,ValueError):r.update(existence='invalid');r['issues'].append('invalid_reference_or_source')
 return r


def _invalid(review, code, *, existence=False):
    if existence:
        review['existence'] = 'invalid'
    review['decision'] = 'needs_review'
    review['localSupport'] = 'insufficient'
    review['observations'] = []
    review['issues'].append(code)
    return review


def local_source_issue(trajectory, node, index=None):
    """Missing request capture is distinct from an ambiguous or conflicting call.

    A result's own identity can establish where a local failure was recorded.
    This exception supplies no request arguments, recovery or causal evidence.
    """
    if node.get('role') != 'tool':
        return None, None
    index = result_index(trajectory) if index is None else index
    issue = index[node['id']]['issue']
    if issue == 'ambiguous_or_missing_call':
        calls = [n for n in trajectory['nodes'] if n.get('role') == 'call'
                 and n.get('toolCallId') == node.get('toolCallId')]
        if (not calls and node.get('toolCallId') and node.get('toolName')
                and node.get('toolSource') in ('builtin', 'mcp', 'plugin')):
            return None, 'request_record_unavailable_local_only'
    return issue, None


def local_witness(node, field):
    """Read only the cited original field; history and unquoted errors are inert."""
    body = obj(node.get('content'))
    if node.get('role') == 'tool':
        if field == 'content':
            return body.get('success') is False or body.get('ok') is False
        return (field == 'error' and isinstance(node.get('error'), dict)
                and bool(node['error'])
                and not (body.get('success') is True or body.get('ok') is True))
    # Runtime errors are stored on the original assistant/error node. Their
    # existence proves a local execution error, never a responsible module.
    if node.get('role') in ('assistant', 'error') and field == 'error':
        error = node.get('error')
        return isinstance(error, dict) and bool(error) and any(
            isinstance(error.get(k), str) and bool(error[k].strip())
            for k in ('message', 'type', 'code', 'name'))
    return False


def _review_one(trajectory, candidate, number):
    coverage = trajectory.get('coverage') if isinstance(trajectory, dict) else None
    review = {
        'candidateIndex': number, 'candidate': copy.deepcopy(candidate),
        'existence': 'valid', 'source': 'insufficient',
        'localSupport': 'insufficient', 'causalSupport': 'insufficient',
        'global': copy.deepcopy(coverage) if isinstance(coverage, dict) else {},
        'decision': 'needs_review', 'observations': [], 'issues': [],
    }
    if not isinstance(candidate, dict):
        return _invalid(review, 'invalid_candidate', existence=True)
    allowed = {'category', 'moduleId', 'claimLevel', 'summary', 'evidenceRefs',
               'scope', 'inputDigest', 'trajectoryId', 'status', 'reasonCodes'}
    if set(candidate) - allowed or not isinstance(candidate.get('category'), str) or not candidate['category'] or not isinstance(candidate.get('summary'), str):
        return _invalid(review, 'invalid_candidate_fields', existence=True)
    refs = candidate.get('evidenceRefs')
    if not isinstance(refs, list) or not 1 <= len(refs) <= 32:
        return _invalid(review, 'invalid_references', existence=True)
    try:
        if not isinstance(trajectory, dict) or not isinstance(trajectory.get('scope'), dict) or not isinstance(coverage, dict) or type(coverage.get('complete')) is not bool:
            return _invalid(review, 'invalid_source_contract', existence=True)
        ns = trajectory['nodes']
        if not isinstance(ns, list) or len(ns) > 500 or not all(isinstance(n, dict) for n in ns):
            return _invalid(review, 'invalid_source_nodes', existence=True)
        nodes = {n['id']: n for n in ns}
        if len(nodes) != len(ns):
            return _invalid(review, 'duplicate_node', existence=True)
        seq = [n['sequence'] for n in ns]
        if any(type(v) is not int or v < 0 for v in seq) or len(set(seq)) != len(seq):
            return _invalid(review, 'invalid_or_duplicate_sequence', existence=True)
        # Validate the full citation set before gathering any witness. A later
        # bad reference must never leave an earlier accepted partial result.
        for ref in refs:
            if not isinstance(ref, dict) or set(ref) != {'nodeId', 'field', 'quote'}:
                return _invalid(review, 'invalid_reference_shape', existence=True)
            n = nodes.get(ref['nodeId'])
            if n is None or ref['field'] not in ('content', 'error', 'arguments') or not isinstance(ref['quote'], str) or not ref['quote'] or ref['quote'] not in wire(n[ref['field']]):
                return _invalid(review, 'invalid_reference', existence=True)
        if any(n.get('scope', trajectory['scope']) != trajectory['scope'] for n in ns):
            return _invalid(review, 'scope_mismatch')
        for identity in ('scope', 'inputDigest', 'trajectoryId'):
            if identity in candidate and candidate[identity] != trajectory.get(identity):
                return _invalid(review, 'candidate_identity_mismatch')
        index = result_index(trajectory)
        for ref in refs:
            n = nodes[ref['nodeId']]
            if n['role'] == 'tool':
                issue, warning = local_source_issue(trajectory, n, index)
                if issue:
                    return _invalid(review, issue)
                if warning:
                    review['issues'].append(warning)
                body = obj(n['content'])
                # Uncited success flags are only a contradiction veto. They
                # never provide affirmative evidence for a specific category.
                if (body.get('success') is True or body.get('ok') is True) and (body.get('success') is False or body.get('ok') is False or n.get('error')):
                    return _invalid(review, 'conflicting_success_and_error')
            elif n['role'] == 'call':
                ident = key(n, trajectory['scope'])
                same_calls = [c for c in ns if c['role'] == 'call' and key(c, trajectory['scope']) == ident]
                if len(same_calls) != 1 or not isinstance(ident[1], str) or not ident[1] or ident[2] not in ('builtin', 'mcp', 'plugin') or not isinstance(ident[3], str) or not ident[3]:
                    return _invalid(review, 'invalid_referenced_call_identity')
        review['source'] = 'known_with_partial_trace'
        # The frozen explicit_review remains available for exact historical
        # comparison. The maintained contract also recognizes original runtime
        # error fields and result-local facts when request capture is absent.
        original = {'observations': [
            {'nodeId': ref['nodeId'], 'evidenceRefs': [copy.deepcopy(ref)]}
            for ref in refs if local_witness(nodes[ref['nodeId']], ref['field'])
        ]}
        if original['observations']:
            review['localSupport'] = 'supported'
            review['decision'] = 'supported'
            review['issues'].append('bounded_fact_only_candidate_prose_unverified')
        # Ownership is a causal assertion even if the caller labels its claim
        # an observation. Do not silently drop moduleId and accept that claim.
        if candidate.get('moduleId') is not None:
            review['decision'] = 'needs_review'
            review['observations'] = []
            review['issues'].append('causal_module_claim_unavailable')
            return review
        if candidate.get('claimLevel') != 'observation':
            review['decision'] = 'needs_review'
            review['observations'] = []
            review['issues'].append('causal_or_impact_claim_unavailable')
            return review
        if review['existence'] != 'valid' or review['decision'] != 'supported':
            return _invalid(review, 'local_failure_not_supported')
        witnesses = {}
        for item in original['observations']:
            node_id = item['nodeId']
            bounded = witnesses.setdefault(node_id, {
                'category': 'observed_execution_failure', 'moduleId': None,
                'claimLevel': 'observation', 'nodeId': node_id,
                'summary': 'Original cited field records an execution failure; causal owner unknown.',
                'evidenceRefs': [],
            })
            for ref in item['evidenceRefs']:
                if ref not in bounded['evidenceRefs']:
                    bounded['evidenceRefs'].append(copy.deepcopy(ref))
        review['observations'] = list(witnesses.values())
        return review
    except (KeyError, TypeError, ValueError, OverflowError):
        return _invalid(review, 'invalid_reference_or_source', existence=True)


def review_observations(trajectory, candidates):
    """Independently review each old rule proposal, without trusting its prose.

    ``global`` preserves coverage verbatim; incomplete global coverage alone is
    never a veto on a cited, well-paired local execution failure. No accepted
    fact asserts recovery, final task failure, causal owner or a 14-way subtype.
    """
    if not isinstance(candidates, list) or len(candidates) > 500:
        r = _review_one(trajectory, None, 0)
        r['candidate'] = copy.deepcopy(candidates)
        r['issues'] = ['invalid_candidate_batch']
        return {'schemaVersion': 2, 'observations': [], 'reviews': [r]}
    reviews = [_review_one(trajectory, c, i) for i, c in enumerate(candidates)]
    accepted = {}
    for r in reviews:
        for item in r['observations']:
            ident = item['nodeId']
            if ident not in accepted:
                accepted[ident] = copy.deepcopy(item)
            else:
                for ref in item['evidenceRefs']:
                    if ref not in accepted[ident]['evidenceRefs']:
                        accepted[ident]['evidenceRefs'].append(copy.deepcopy(ref))
    return {'schemaVersion': 2, 'observations': list(accepted.values()), 'reviews': reviews}
