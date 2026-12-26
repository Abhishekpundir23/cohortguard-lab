"""Render descriptive tables from the completed fixed experiment only."""
import json
from pathlib import Path
import statistics
import sys

run=Path(sys.argv[1])
r=json.loads((run/'results.json').read_text())
assert r['complete'] and not r['failures'] and len(r['cases'])==648
out=Path(sys.argv[2]); out.mkdir(parents=True,exist_ok=True)
policies=('minimax','threshold','reactive_only','reset_each','source_boundary','fixed_pairs')
engines=('exec','fork'); queues=('clustered','reordered','repeated')
events=('unchanged','late_A','late_B','late_C','mid_A','two_changes')
groups={(x['engine'],x['queue'],x['event'],x['policy']):x for x in r['summary']['groups']}
pairs={(x['engine'],x['queue'],x['event'],x['baseline']):x for x in r['summary']['paired_comparisons']}
lines=['# Held-out descriptive tables','',
 'Each timing is the median of three observations within one engine, queue, event and policy. These are fixed synthetic cases, not a production event distribution. Milliseconds include measured planning time and exclude initial database/grant setup and first-worker startup. Full times remain in results.json.','',
 '| Engine | Queue | Event | Candidate | Threshold | Reactive | Reset each | Source boundary | Fixed pairs |',
 '|---|---|---|---:|---:|---:|---:|---:|---:|']
for engine in engines:
 for queue in queues:
  for event in events:
   line=[engine,queue,event]+[f'{groups[engine,queue,event,p]["median_post_start_ms"]:.2f}' for p in policies]
   lines.append('| '+' | '.join(line)+' |')
lines+=['','## Candidate / threshold paired ratios','',
 'A ratio below one favors the candidate; above one favors threshold. Each cell is the median of the three within-repeat ratios, not a ratio of medians. This is descriptive, without significance or general-superiority claims.','',
 '| Engine | Queue | Unchanged | Late A | Late B | Late C | Mid A | Two changes |',
 '|---|---|---:|---:|---:|---:|---:|---:|']
for engine in engines:
 for queue in queues:
  lines.append('| '+' | '.join([engine,queue]+[f'{pairs[engine,queue,e,"threshold"]["median_ratio"]:.3f}' for e in events])+' |')
lines+=['','## Frozen cut sets','',
 '| Engine | Queue | Candidate | Threshold | Source boundary |',
 '|---|---|---|---|---|']
for engine in engines:
 for queue in queues:
  plans=r['plans'][engine][queue]
  lines.append('| '+' | '.join([engine,queue]+[str(plans[p]['cuts']) for p in ('minimax','threshold','source_boundary')])+' |')
lines+=['','## Authorized work','',
 'Counters sum three repeats for each row. Every completed report is either preserved or repaired. Revoked-source tasks are canceled.','',
 '| Engine | Queue | Event | Candidate preserved / repaired | Threshold preserved / repaired | Authorized each |',
 '|---|---|---|---:|---:|---:|']
for engine in engines:
 for queue in queues:
  for event in events:
   a=groups[engine,queue,event,'minimax']; b=groups[engine,queue,event,'threshold']
   lines.append('| '+' | '.join([engine,queue,event,f'{a["preserved"]} / {a["repaired"]}',f'{b["preserved"]} / {b["repaired"]}',str(a['allowed_tasks'])])+' |')
(out/'tables.md').write_text('\n'.join(lines)+'\n')
print(json.dumps({'cases':len(r['cases']),'authorized':sum(x['allowed_tasks'] for x in r['cases']),'committed':sum(x['committed'] for x in r['cases']),'canceled':sum(x['canceled'] for x in r['cases']),'forbidden':sum(x['forbidden_effects'] for x in r['cases']),'source_unchanged':r['source_unchanged'],'driver_seconds':r['total_driver_wall_ms']/1000},indent=2))
