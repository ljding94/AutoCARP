"""Descriptive resources/outcomes from immutable attempt records; no regrading."""
import argparse
from collections import defaultdict
import hashlib
import json
import math
from pathlib import Path
import statistics

TOKEN_KEYS=('input','output','cacheRead','cacheWrite')


def number(value):
    return value if isinstance(value,(int,float)) and not isinstance(value,bool) and math.isfinite(value) and value>=0 else None


def distribution(values):
    known=sorted(v for v in values if v is not None)
    if not known:return {'known':0,'missing':len(values),'sum':None,'mean':None,'median':None,'p90':None}
    return {'known':len(known),'missing':len(values)-len(known),'sum':sum(known),'mean':statistics.mean(known),'median':statistics.median(known),
            'p90':known[min(len(known)-1,max(0,math.ceil(.9*len(known))-1))]}


def dollar_cost(usage,pricing):
    """Prices require an explicit per-million basis. Zero-valued defaults are not invoices."""
    if pricing is None:return None
    if not isinstance(pricing,dict) or pricing.get('currency')!='USD' or not pricing.get('source'):raise ValueError('Pricing needs USD and a stated source')
    rates=pricing.get('per_million',{})
    total=0
    for key in TOKEN_KEYS:
        tokens=number(usage.get(key));rate=number(rates.get(key))
        if tokens is None or (tokens>0 and rate is None):return None
        if tokens:total+=tokens*rate/1_000_000
    return total


def attempt(case,pricing=None):
    raw=case.get('usage') if isinstance(case.get('usage'),dict) else {}
    tokens={k:number(raw.get(k)) for k in TOKEN_KEYS}
    exposure=sum(tokens[k] for k in ('input','cacheRead','cacheWrite')) if all(tokens[k] is not None for k in ('input','cacheRead','cacheWrite')) else None
    total=exposure+tokens['output'] if exposure is not None and tokens['output'] is not None else None
    return {'case_path':case.get('case_path'),'task_id':case.get('task_id'),'trial':case.get('trial'),'family':case.get('family'),
        'arm':case['arm'],'passed':case.get('passed') is True,'failure_class':case.get('failure_class'),
        'duration_s':number(case.get('duration_s')),'tool_calls':number(case.get('tool_calls')),
        'tokens':tokens,'pi_input_exposure_tokens':exposure,'pi_total_reported_tokens':total,
        'reasoning_tokens':number(raw.get('reasoning')),'model_calls':number(case.get('model_calls')),
        'usage_coverage':case.get('usage_coverage'),'estimated_usd':dollar_cost(tokens,pricing)}


def group(rows):
    accepted=[r for r in rows if r['passed']];count=len(accepted);total=len(rows)
    result={'attempts':total,'passed':count,'pass_fraction':count/total if total else None,'resources':{},'successful_attempt_resources':{}}
    getters={'duration_s':lambda r:r['duration_s'],'tool_calls':lambda r:r['tool_calls'],'model_messages':lambda r:r['model_calls'],
        **{'tokens_'+k:(lambda r,key=k:r['tokens'][key]) for k in TOKEN_KEYS},
        'pi_input_exposure_tokens':lambda r:r['pi_input_exposure_tokens'],'pi_total_reported_tokens':lambda r:r['pi_total_reported_tokens'],
        'reasoning_tokens':lambda r:r['reasoning_tokens'],'estimated_usd':lambda r:r['estimated_usd']}
    for name,get in getters.items():
        stats=distribution([get(r) for r in rows]);result['resources'][name]=stats
        result['successful_attempt_resources'][name]=distribution([get(r) for r in accepted])
        # Do not hide missing usage by treating its partial sum as total cost.
        stats['all_attempt_resources_per_accepted_deliverable']=stats['sum']/count if count and not stats['missing'] else None
        if name.startswith('tokens_') or name in ('pi_input_exposure_tokens','pi_total_reported_tokens','reasoning_tokens','estimated_usd'):
            coverage=[r['usage_coverage'] for r in rows]
            stats['usage_coverage_complete']=all(isinstance(v,dict) and v.get('complete') is True for v in coverage)
            if any(isinstance(v,dict) and v.get('complete') is not True for v in coverage):
                stats['all_attempt_resources_per_accepted_deliverable']=None
    result['token_usage_coverage']={'audited_attempts':sum(r['usage_coverage'] is not None for r in rows),'complete_attempts':sum(isinstance(r['usage_coverage'],dict) and r['usage_coverage'].get('complete') is True for r in rows)}
    result['failure_classes']={k:sum(r['failure_class']==k for r in rows if not r['passed']) for k in dict.fromkeys(r['failure_class'] for r in rows if not r['passed'])}
    return result


def event_usage(path):
    """Count completed/missing model responses without copying private text."""
    totals={k:0 for k in TOKEN_KEYS};starts=0;ends=0;reported=0;reasoning=[];missing_fields=0
    h=hashlib.sha256()
    with Path(path).open('rb') as stream:
        for raw in stream:
            h.update(raw)
            if b'"message_start"' not in raw and b'"message_end"' not in raw:continue
            try:event=json.loads(raw)
            except (ValueError,UnicodeError):continue
            message=event.get('message',{})
            if not isinstance(message,dict) or message.get('role')!='assistant':continue
            if event.get('type')=='message_start':starts+=1;continue
            if event.get('type')!='message_end':continue
            ends+=1;usage=message.get('usage')
            if not isinstance(usage,dict):missing_fields+=1;continue
            values={k:number(usage.get(k)) for k in TOKEN_KEYS}
            if any(v is None for v in values.values()):missing_fields+=1
            else:reported+=1
            for k,v in values.items():
                if v is not None:totals[k]+=v
            detail=usage.get('completion_tokens_details',{})
            detail=detail if isinstance(detail,dict) else {}
            value=number(usage.get('reasoning',detail.get('reasoning_tokens')))
            if value is not None:reasoning.append(value)
    complete=bool(starts) and starts==ends==reported and not missing_fields
    return {'tokens':totals,'reasoning_tokens':sum(reasoning) if len(reasoning)==ends and ends else None,
            'coverage':{'started_model_messages':starts,'ended_model_messages':ends,'complete_usage_messages':reported,'missing_field_messages':missing_fields,'complete':complete},'events_sha256':h.hexdigest()}


def compare(summary,pricing=None):
    cases=summary['cases'];protocol=summary.get('protocol',{});records=[attempt(c,pricing) for c in cases]
    arms=sorted({r['arm'] for r in records});groups={arm:group([r for r in records if r['arm']==arm]) for arm in arms}
    families={f:{arm:group([r for r in records if r['family']==f and r['arm']==arm]) for arm in arms} for f in dict.fromkeys(r['family'] for r in records)}
    pairs={};by_key=defaultdict(dict)
    for r in records:
        key=(r['task_id'],r['trial'])
        if r['arm'] in by_key[key]:raise ValueError('Duplicate task/trial/arm; do not pool distinct models or cohorts')
        by_key[key][r['arm']]=r
    for i,a in enumerate(arms):
        for b in arms[i+1:]:
            matched=[(x[a],x[b]) for x in by_key.values() if a in x and b in x]
            pairs[a+'__'+b]={'matched_pairs':len(matched),'both_passed':sum(x['passed'] and y['passed'] for x,y in matched),
                'only_first_passed':sum(x['passed'] and not y['passed'] for x,y in matched),'only_second_passed':sum(not x['passed'] and y['passed'] for x,y in matched),
                'both_failed':sum(not x['passed'] and not y['passed'] for x,y in matched),
                'first_minus_second_duration_s':distribution([x['duration_s']-y['duration_s'] for x,y in matched if x['duration_s'] is not None and y['duration_s'] is not None]),
                'first_minus_second_tools':distribution([x['tool_calls']-y['tool_calls'] for x,y in matched if x['tool_calls'] is not None and y['tool_calls'] is not None])}
    planned=protocol.get('planned_attempts');complete=isinstance(planned,int) and planned==len(cases)
    return {'schema_version':1,'scope':protocol.get('scope'),'model':protocol.get('model'),'planned_attempts':planned,'recorded_attempts':len(cases),'cohort_complete':complete,
        'verdict_basis':'Unchanged case.passed; no audit outcomes substituted','groups':groups,'families':families,'paired_descriptive':pairs,'attempts':records,'pricing':pricing,
        'definitions':{'input':'Pi-reported input counter; backend/adapter semantics apply.','cacheRead':'Pi-reported cache-read counter, separate from input and cache writes.','cacheWrite':'Pi-reported cache-write counter.',
            'pi_input_exposure_tokens':'Arithmetic sum of Pi input/cacheRead/cacheWrite counters across requests, not unique research text.','pi_total_reported_tokens':'Input exposure plus Pi output; reasoning may already be included in output and is never added again.',
            'model_messages':'Pi assistant-message starts, not an independently measured HTTP request/retry count.',
            'resources_per_accepted_deliverable':'All attempt resources including failures / unchanged accepted count; undefined for zero accepted or missing resource observations.',
            'estimated_usd':'Unknown unless explicit sourced per-million prices are supplied. Local model config zero prices do not establish zero compute cost.'},
        'limitations':['Descriptive within one cohort/model; parameter variants and repeats are correlated. No independent-problem significance claim.',
            'Both full-cohort and success-only resources shown; the latter conditions on success and can favor selective completion.',
            'Timeouts and tool-limit attempts remain included. Wall time is not isolated simulator time or GPU compute time.',
            'Historical Pi summaries use zero defaults for missing usage; raw-event coverage audit is needed before treating their zero counters as complete measurements.',
            'Cache semantics differ across providers/adapters. Cross-model token and latency comparisons are not controlled hardware-efficiency claims.',
            'A lower token/tool total alone does not establish better scientific correctness. Primary grading-contract limitations still apply.']}


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('summary');p.add_argument('--output',required=True);args=p.parse_args()
    path=Path(args.summary);raw=path.read_bytes();v=compare(json.loads(raw));v['source_summary_sha256']=hashlib.sha256(raw).hexdigest();v['metrics_source_sha256']=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    out=Path(args.output)
    with out.open('x') as f:json.dump(v,f,indent=2,allow_nan=False);f.write('\n')
    print(json.dumps({arm:{'passed':g['passed'],'total':g['attempts'],'median_tools':g['resources']['tool_calls']['median'],'median_seconds':g['resources']['duration_s']['median']} for arm,g in v['groups'].items()}))
