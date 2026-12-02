"""Controlled CCP canary experiment; run from repository root."""
import asyncio
import csv
import getpass
import json
import math
import time
from datetime import datetime, timezone
from pathlib import Path

import boto3
import httpx

URL = 'https://cl-bd80db73859645b0bc23771d568b8f25.ecs.ca-central-1.on.aws'
REGION = 'ca-central-1'
GROUP = '/aws/ecs/default/cloud-course-planner-5700'
STAGES = (0, 10, 25, 50, 100)
RATE, DURATION = 2, 120
MAX_COST, MAX_AVG = 1.0, 0.001
CASES = [
    ([], ['COEN-6311', 'COMP-6481', 'ELEC-6851']),
    (['COMP-6481'], ['COEN-6311', 'COEN-6313', 'ELEC-6851']),
    (['COMP-6481', 'ELEC-6851'], ['COEN-6311', 'COEN-6313', 'COEN-6841', 'COEN-6861']),
    (['COEN-6311', 'ELEC-6851'], ['COEN-6731', 'COEN-6841', 'COEN-6861', 'COMP-6481']),
]
OUT = Path('evidence') / ('canary-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ'))


def p95(values):
    return sorted(values)[math.ceil(.95 * len(values)) - 1] if values else None


def logs_between(logs, start, end, pattern, namespace):
    events = {}
    for page in logs.get_paginator('filter_log_events').paginate(
        logGroupName=GROUP, startTime=start, endTime=end, filterPattern=pattern
    ):
        for event in page.get('events', []):
            data = json.loads(event['message'])
            namespaces = {m.get('Namespace') for m in data.get('_aws', {}).get('CloudWatchMetrics', [])}
            if namespace in namespaces:
                events[event['eventId']] = data
    return list(events.values())


async def main():
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--preflight', action='store_true', help='Verify admin and log access without recommendation traffic')
    args = parser.parse_args()
    token = getpass.getpass('Production CANARY_ADMIN_TOKEN (hidden): ')
    if not token:
        raise SystemExit('No token provided')
    logs = boto3.client('logs', region_name=REGION)
    OUT.mkdir(parents=True, exist_ok=False)
    total_cost = 0.0
    summaries = []
    async with httpx.AsyncClient(base_url=URL, timeout=130, limits=httpx.Limits(max_connections=260)) as client:
        async def status():
            r = await client.get('/canary/status'); r.raise_for_status(); return r.json()

        async def set_weight(weight):
            r = await client.post(f'/admin/canary/{weight}', headers={'X-Admin-Token': token})
            r.raise_for_status()
            s = await status()
            if s['v2_percent'] != weight:
                raise RuntimeError('Weight verification failed')
            return s

        async def request(i):
            completed, expected = CASES[i % len(CASES)]
            begin = time.perf_counter()
            row = {'index': i, 'completed': ','.join(completed), 'status': 0, 'version': '', 'correct': False, 'error': ''}
            try:
                r = await client.post('/courses/recommendations', json={'completed_courses': completed})
                row.update(status=r.status_code, version=r.headers.get('X-Service-Version', ''))
                if r.status_code == 200:
                    data = r.json()
                    row['correct'] = (sorted(x['course_id'] for x in data['recommended_courses']) == sorted(expected)
                                      and data['recommendation_count'] == len(expected)
                                      and sorted(data['completed_courses']) == sorted(completed)
                                      and row['version'] in ('v1', 'v2'))
            except Exception as exc:
                row['error'] = type(exc).__name__
            row['latency_ms'] = round((time.perf_counter() - begin) * 1000, 3)
            return row

        initial = await status()
        if initial['v2_percent'] != 0:
            raise RuntimeError('Start only at 100% v1')
        # Verify admin access and log permission before enabling paid traffic.
        await set_weight(0)
        await asyncio.to_thread(logs_between, logs, int(time.time()*1000)-60000, int(time.time()*1000), '{ $.RequestCount = 1 }', 'CloudCoursePlanner/Gateway')
        if args.preflight:
            print('Preflight passed: admin authentication, v1-only state and log access verified.')
            return
        try:
            for weight in STAGES:
                print(f'\nStage {weight}% v2', flush=True)
                await set_weight(weight)
                start = int(time.time()*1000)
                clock = time.monotonic()
                tasks = []
                interrupted = False
                for i in range(RATE * DURATION):
                    await asyncio.sleep(max(0, clock + i/RATE - time.monotonic()))
                    if i % 10 == 0:
                        s = await status()
                        if s['v2_percent'] != weight or (weight and s['rollback_reason']):
                            interrupted = True; break
                    tasks.append(asyncio.create_task(request(i)))
                await asyncio.sleep(max(0, clock + DURATION - time.monotonic()) if not interrupted else 0)
                rows = await asyncio.gather(*tasks)
                end = int(time.time()*1000) + 5000
                await asyncio.sleep(5)
                final = await status()
                with (OUT / f'stage-{weight}.csv').open('w', newline='', encoding='utf-8') as f:
                    writer = csv.DictWriter(f, fieldnames=list(rows[0]) if rows else ['index']); writer.writeheader(); writer.writerows(rows)
                # Freeze this stage's observation window; wait for delayed log delivery.
                gateway, costs, tokens = [], [], []
                for attempt in range(19):
                    gateway = await asyncio.to_thread(logs_between, logs, start, end, '{ $.RequestCount = 1 }', 'CloudCoursePlanner/Gateway')
                    costs = await asyncio.to_thread(logs_between, logs, start, end, '{ $.CostType = "EstimatedModelInference" }', 'CloudCoursePlanner/Bedrock') if weight else []
                    tokens = await asyncio.to_thread(logs_between, logs, start, end, '{ $.BedrockCalls = 1 }', 'CloudCoursePlanner/Bedrock') if weight else []
                    token_match = all(sum(int(e.get(k, 0)) for e in tokens) == sum(int(e.get('Total'+k, 0)) for e in costs) for k in ('InputTokens', 'OutputTokens'))
                    n2 = sum(e.get('Version') == 'v2' for e in gateway)
                    if len(gateway) == len(rows) and len(costs) == n2 and token_match:
                        break
                    if attempt < 18: await asyncio.sleep(10)
                stage_cost = sum(float(e['ModelCostUSD']) for e in costs)
                total_cost += stage_cost
                versions = {}
                for v in ('v1', 'v2'):
                    ev = [e for e in gateway if e.get('Version') == v]
                    n = len(ev); errors = sum(int(e['ErrorCount']) for e in ev)
                    versions[v] = {'requests': n, 'errors': errors, 'availability': (1-errors/n) if n else None,
                                   'p95_ms': p95([float(e['AvailabilityLatencyMs']) for e in ev if 'AvailabilityLatencyMs' in e]),
                                   'model_cost_per_request': (stage_cost/n if v == 'v2' else 0.0) if n else None}
                n2 = versions['v2']['requests']
                successes = [r for r in rows if r['status'] == 200]
                correct = sum(r['correct'] for r in successes)
                observed_availability = len(successes)/len(rows) if rows else 0
                gate = (not interrupted and len(rows) == RATE*DURATION and len(gateway) == len(rows)
                        and final['v2_percent'] == weight and (weight == 0 or not final['rollback_reason'])
                        and observed_availability >= .95 and bool(successes) and correct == len(successes)
                        and p95([r['latency_ms'] for r in rows]) <= 30000
                        and all(v['availability'] >= .95 and v['p95_ms'] is not None and v['p95_ms'] <= 30000 for v in versions.values() if v['requests'])
                        and (n2 == 0 if weight == 0 else n2 >= 10 and len(costs) == n2 and stage_cost/n2 <= MAX_AVG)
                        and token_match and (not weight or bool(tokens))
                        and (weight != 100 or n2 == len(rows)) and total_cost <= MAX_COST)
                summary = {'weight': weight, 'start_ms': start, 'end_ms': end, 'planned': RATE*DURATION,
                           'sent': len(rows), 'successes': len(successes), 'correct': correct, 'availability': observed_availability,
                           'client_p95_ms': p95([r['latency_ms'] for r in rows]), 'versions': versions,
                           'cost_records': len(costs), 'bedrock_calls': len(tokens),
                           'input_tokens': sum(e.get('InputTokens', 0) for e in tokens),
                           'output_tokens': sum(e.get('OutputTokens', 0) for e in tokens),
                           'token_totals_match': token_match, 'estimated_model_cost_usd': stage_cost,
                           'cumulative_model_cost_usd': total_cost, 'gateway_status': final, 'passed': gate}
                summaries.append(summary)
                (OUT/'summary.json').write_text(json.dumps(summaries, indent=2), encoding='utf-8')
                (OUT/f'stage-{weight}-metrics.json').write_text(json.dumps({'gateway': gateway, 'costs': costs, 'tokens': tokens}, indent=2), encoding='utf-8')
                print(json.dumps(summary, indent=2), flush=True)
                if not gate:
                    raise RuntimeError('Stage failed or evidence incomplete; no further promotion')
                if (await status())['v2_percent'] != weight:
                    raise RuntimeError('Traffic changed during evaluation')
        finally:
            # Restore v1 even after a failure; preserve automatic rollback reason if already at zero.
            try:
                if (await status())['v2_percent'] != 0:
                    await set_weight(0)
                print('Final gateway state:', await status())
            except Exception as exc:
                print('WARNING: restore could not be verified. Manually set v2 to 0:', type(exc).__name__)
            print('Evidence directory:', OUT)


if __name__ == '__main__':
    asyncio.run(main())
