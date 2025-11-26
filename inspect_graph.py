# for inspecting the results in the streaming merage pickle file
'''
import pickle

# Load the compiled graph
with open('./output/streaming_merge.pickle', 'rb') as f:
    graph = pickle.load(f)

print("="*60)
print("DETAILED SQ INSPECTION")
print("="*60)

# Find a streaming SQ (sinusoid_sampler-14)
streaming_sq = None
regular_sq = None
stateful_sq = None

for sq in graph.sqs:
    if 'sinusoid_sampler' in sq.sq_name and streaming_sq is None:
        streaming_sq = sq
    elif sq.sq_name == 'ADD-16' and regular_sq is None:
        regular_sq = sq
    elif 'movingAverage' in sq.sq_name and stateful_sq is None:
        stateful_sq = sq

# Inspect streaming SQ
if streaming_sq:
    print(f"\n### STREAMING SQ: {streaming_sq.sq_name} ###")
    attrs = [attr for attr in dir(streaming_sq) if not attr.startswith('_')]
    for attr in attrs:
        try:
            val = getattr(streaming_sq, attr)
            if not callable(val):
                print(f"  {attr}: {val}")
        except:
            pass

# Inspect stateful SQ
if stateful_sq:
    print(f"\n### STATEFUL SQ: {stateful_sq.sq_name} ###")
    attrs = [attr for attr in dir(stateful_sq) if not attr.startswith('_')]
    for attr in attrs:
        try:
            val = getattr(stateful_sq, attr)
            if not callable(val):
                print(f"  {attr}: {val}")
        except:
            pass

# Check for pattern/topology info
print("\n" + "="*60)
print("CHECKING FOR PATTERN/TOPOLOGY ATTRIBUTES")
print("="*60)

test_sq = graph.sqs[0]
attrs_to_check = ['pattern', 'num_inputs', 'num_outputs', 'is_sequential', 
                  'is_persistent', 'is_singleton', 'input_arcs', 'output_arcs']

for attr in attrs_to_check:
    if hasattr(test_sq, attr):
        print(f"✓ {attr} exists")
    else:
        print(f"✗ {attr} NOT FOUND")

# Check arcs
print("\n" + "="*60)
print("ARC INFORMATION")
print("="*60)
print(f"Graph has 'source_vars': {hasattr(graph, 'source_vars')}")
if hasattr(graph, 'source_vars'):
    print(f"Number of source_vars: {len(graph.source_vars)}")
    print("Source vars (arcs):")
    for i, arc in enumerate(graph.source_vars[:5]):  # First 5
        print(f"  Arc {i}: {type(arc)}")
        arc_attrs = [a for a in dir(arc) if not a.startswith('_')]
        for attr in arc_attrs[:10]:
            try:
                val = getattr(arc, attr)
                if not callable(val):
                    print(f"    {attr}: {val}")
            except:
                pass
'''

'''
# for inspecting the results in the oscillations pickle file
import pickle

# Load the new graph
with open('./output/oscillate.pickle', 'rb') as f:
    graph = pickle.load(f)

print(f"Graph name: {graph.graph_name}")
print(f"Number of SQs: {len(graph.sqs)}")
print(f"Number of clocks: {len(graph.clock_dictionary)}")

print("\n" + "="*60)
print("SQ NAMES AND TYPES")
print("="*60)

for sq in graph.sqs:
    print(f"\nSQ: {sq.sq_name}")
    print(f"  Function: {sq.function_name}")
    print(f"  Firing rule: {sq.firing_rule_type}")
    print(f"  Pattern: {sq.pattern}")
    print(f"  Is streaming: {sq.is_streaming}")
    print(f"  Run sequentially: {sq.run_sequentially}")
    print(f"  Inputs: {sq.n_input_ports}")
    print(f"  Outputs: {len(sq.opps)}")
    if sq.firing_rule_kwargs:
        print(f"  Firing rule kwargs: {sq.firing_rule_kwargs}")
    if sq.execution_kwargs:
        print(f"  Execution kwargs: {sq.execution_kwargs}")
    if sq.constraints:
        print(f"  Constraints: {sq.constraints}")
'''

# for inspecting a real world camera system example
import pickle

# Load the new graph
with open('./output/example_1_camera_sq.pickle', 'rb') as f:
    graph = pickle.load(f)

print(f"Graph name: {graph.graph_name}")
print(f"Number of SQs: {len(graph.sqs)}")
print(f"Number of clocks: {len(graph.clock_dictionary)}")

print("\n" + "="*60)
print("SQ NAMES AND TYPES")
print("="*60)

for sq in graph.sqs:
    print(f"\nSQ: {sq.sq_name}")
    print(f"  Function: {sq.function_name}")
    print(f"  Firing rule: {sq.firing_rule_type}")
    print(f"  Pattern: {sq.pattern}")
    print(f"  Is streaming: {sq.is_streaming}")
    print(f"  Run sequentially: {sq.run_sequentially}")
    print(f"  Inputs: {sq.n_input_ports}")
    print(f"  Outputs: {len(sq.opps)}")
    if sq.firing_rule_kwargs:
        print(f"  Firing rule kwargs: {sq.firing_rule_kwargs}")
    if sq.execution_kwargs:
        print(f"  Execution kwargs: {sq.execution_kwargs}")
    if sq.constraints:
        print(f"  Constraints: {sq.constraints}")
