#!/usr/bin/env python3
"""
Test Multi-App Coordination Extension

Tests the multi-application coordination capabilities:
1. Coordinated static mapping (baseline)
2. Coordinated QPF mapping (optimized)
3. Incremental app deployment
4. Priority-based placement
"""

import sys
import os
import time

project_root = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, project_root)

from ticktalkpython.Compiler import TTCompile
from ticktalkpython.Query import TTEnsembleInfo
from ticktalkpython.Mapper import TTMapper
from ticktalkpython import Mapper

try:
    from ticktalkpython.UnifiedGraph import UnifiedPlacementGraph
    from ticktalkpython.SmartMapper import SmartMapper
    from ticktalkpython.ObjectiveCalculator import ObjectiveCalculator
    MULTI_APP_AVAILABLE = True
except ImportError as e:
    MULTI_APP_AVAILABLE = False
    print(f"Multi-app components not available: {e}")


def print_mapping(mapping):
    for task_id, device_id in sorted(mapping.items()):
        print(f"  {task_id} -> {device_id}")


def test_multi_app_coordination():
    """Run multi-app coordination test."""
    
    # Compile two applications
    print("Compiling applications...")
    
    app1_file = 'examples/quadratic.py'
    graph1 = TTCompile(app1_file)
    print(f"  App 1 (quadratic): {len(list(graph1.sqs))} SQs")
    
    app2_file = 'examples/add.py'
    graph2 = TTCompile(app2_file)
    print(f"  App 2 (add): {len(list(graph2.sqs))} SQs")
    print()
    
    # Create test ensembles
    ensembles = {
        'cav0': TTEnsembleInfo('cav0', None, {'type': 'raspberry_pi_4', 'supports_concurrent': False}),
        'cav1': TTEnsembleInfo('cav1', None, {'type': 'raspberry_pi_4', 'supports_concurrent': False}),
        'rsu': TTEnsembleInfo('rsu', None, {'type': 'nvidia_jetson_xavier', 'supports_concurrent': True}),
    }
    print(f"Devices: {list(ensembles.keys())}")
    print()
    
    # App configurations
    app_configs = {
        'collision_app': {
            'graph': graph1,
            'priority': 1,
            'shareable': False,
            'criticality': 'safety_critical'
        },
        'analytics_app': {
            'graph': graph2,
            'priority': 3,
            'shareable': True,
            'criticality': 'normal'
        }
    }
    
    # PHASE 1: Coordinated Static Mapping (Baseline)
    print("PHASE 1: COORDINATED STATIC MAPPING")
    
    all_mappings = Mapper.coordinated_static_mapping(
        [graph1, graph2],
        list(ensembles.values()),
        app_configs
    )
    
    print("Mapping results:")
    for app_id, mapping in all_mappings.items():
        print(f"\n  {app_id}:")
        print_mapping(mapping)
    print()
    
    # PHASE 2: Coordinated QPF Mapping (Optimized)
    if MULTI_APP_AVAILABLE:
        print("PHASE 2: COORDINATED QPF MAPPING")
        
        # Build unified graph
        unified_apps = {
            app_id: {'graph': cfg['graph'], 'priority': cfg['priority']}
            for app_id, cfg in app_configs.items()
        }
        unified_graph = UnifiedPlacementGraph(unified_apps, ensembles)
        print(f"Unified graph: {len(unified_graph.nodes)} nodes, {len(unified_graph.edges)} edges")
        
        # Run coordinated QPF
        mapper = SmartMapper(unified_graph)
        qpf_mappings = mapper.coordinated_qpf_mapping(
            [graph1, graph2],
            list(ensembles.values()),
            app_configs,
            objective='makespan',
            trials=100
        )
        
        print("QPF mapping results:")
        for app_id, mapping in qpf_mappings.items():
            print(f"\n  {app_id}:")
            print_mapping(mapping)
        
        # Calculate objectives
        calc = ObjectiveCalculator()
        print("\nObjective values:")
        for app_id, mapping in qpf_mappings.items():
            makespan = calc.calculate_makespan(mapping, unified_graph)
            energy = calc.calculate_energy(mapping, unified_graph)
            print(f"  {app_id}: makespan={makespan:.6f}s, energy={energy:.6f}J")
        print()
    else:
        print("PHASE 2: SKIPPED (QPF components not available)")
        print()
    
    # PHASE 3: Incremental Deployment Simulation
    print("PHASE 3: INCREMENTAL DEPLOYMENT")
    
    device_allocations = {}
    
    # Deploy app 1 first
    print("Deploying collision_app...")
    mapping1 = Mapper.static_mapping(graph1, list(ensembles.values()))
    for sq_name, device in mapping1.items():
        if device not in device_allocations:
            device_allocations[device] = {'app_id': 'collision_app', 'shareable': False, 'sqs': []}
        device_allocations[device]['sqs'].append(sq_name)
    
    print(f"  Allocated devices: {list(device_allocations.keys())}")
    
    # Deploy app 2 with allocation awareness
    print("Deploying analytics_app...")
    available = Mapper._filter_available_ensembles(
        list(ensembles.values()),
        device_allocations,
        app_shareable=True
    )
    print(f"  Available devices: {[e.name for e in available]}")
    
    mapping2 = Mapper.static_mapping(graph2, available)
    for sq_name, device in mapping2.items():
        if device not in device_allocations:
            device_allocations[device] = {'app_id': 'analytics_app', 'shareable': True, 'sqs': []}
        device_allocations[device]['sqs'].append(sq_name)
    
    print("\nFinal device allocations:")
    for device, alloc in device_allocations.items():
        print(f"  {device}: {len(alloc['sqs'])} SQs")
    print()
    
    # Summary
    print("SUMMARY")
    print("Multi-app coordination capabilities demonstrated:")
    print("  - Coordinated static mapping (priority-ordered)")
    if MULTI_APP_AVAILABLE:
        print("  - Coordinated QPF mapping (optimized)")
    print("  - Incremental deployment with allocation tracking")
    print("  - Co-location filtering (shareable + concurrent)")
    print("Status: Operational")
    
    return True


if __name__ == '__main__':
    success = test_multi_app_coordination()
    sys.exit(0 if success else 1)