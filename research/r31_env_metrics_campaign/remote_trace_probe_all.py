import sys,json
sys.path.insert(0,'/home/ubuntu/load-testing/r30-q-v2')
import d3_locust_adapter as a
for family,seed,level in [('nhpp', 310000, 0.25), ('mmpp', 310001, 0.25), ('pareto', 310002, 0.25), ('onoff', 310003, 0.25), ('nhpp', 310004, 0.25), ('mmpp', 310005, 0.25), ('pareto', 310006, 0.25), ('onoff', 310007, 0.25), ('nhpp', 310008, 0.25), ('mmpp', 310009, 0.25), ('pareto', 310010, 0.25), ('onoff', 310011, 0.25), ('nhpp', 310012, 0.5), ('mmpp', 310013, 0.5), ('pareto', 310014, 0.5), ('onoff', 310015, 0.5), ('pareto', 310016, 0.5), ('onoff', 310017, 0.5), ('mmpp', 319018, 0.25), ('pareto', 319019, 0.25), ('onoff', 319020, 0.25), ('nhpp', 319021, 0.25), ('onoff', 319022, 0.25), ('nhpp', 319023, 0.25)]:
 t=a.build_trace_from_registration(family,seed,900,level)
 print(json.dumps(dict(family=family,seed=seed,level=level,identity=a.am.trace_identity(t),event_hash=a.planned_event_hash(t),count=len(t['events']))))
