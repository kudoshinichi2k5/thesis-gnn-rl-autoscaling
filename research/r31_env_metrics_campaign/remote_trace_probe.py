import sys,json
sys.path.insert(0,'/home/ubuntu/load-testing/r30-q-v2')
import d3_locust_adapter as a
t=a.build_trace_from_registration('nhpp',310000,900,.25)
print(json.dumps({'identity':a.am.trace_identity(t),'event_hash':a.planned_event_hash(t),'count':len(t['events'])}))
