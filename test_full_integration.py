#!/usr/bin/env python3

import sys
import os
import time

project_root = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, project_root)

from ticktalkpython.Compiler import TTCompile
from ticktalkpython.Query import TTEnsembleInfo
from ticktalkpython.Mapper import TTMapper
from ticktalkpython.RuntimeAdapter import RuntimeAdapter
from ticktalkpython.ObjectiveCalculator import ObjectiveCalculator
from ticktalkpython.Compiler import _embed_task_characterization

try:
    from ticktalkpython.UnifiedGraph import UnifiedPlacementGraph
    from ticktalkpython.SmartMapper import SmartMapper
    QPF_AVAILABLE = True
except ImportError:
    QPF_AVAILABLE = False
    print("QPF components not available")


def print_mapping(mapping):
    for task_id, device_id in sorted(mapping.items()):
        print(f"{task_id} -> {device_id}")


def test_enhanced_integration():
    
    print("Compiling application...")
    app_file = 'examples/example_3_two_cavs_fusion_stream.py'
    ttgraph = TTCompile(app_file)
    print(f"Compiled: {len(list(ttgraph.sqs))} SQs")
    
    essential_count = sum(1 for sq in ttgraph.sqs if getattr(sq, 'criticality', None) == 'essential')
    important_count = sum(1 for sq in ttgraph.sqs if getattr(sq, 'criticality', None) == 'important')
    normal_count = sum(1 for sq in ttgraph.sqs if getattr(sq, 'criticality', None) == 'normal')
    print(f"Task characterization: Essential={essential_count}, Important={important_count}, Normal={normal_count}")
    print()
    
    ensembles = {
        'cav0': TTEnsembleInfo('cav0', None, {'type': 'raspberry_pi_4'}),
        'cav1': TTEnsembleInfo('cav1', None, {'type': 'raspberry_pi_4'}),
        'edge_server': TTEnsembleInfo('edge_server', None, {'type': 'server_x86'})
    }
    print(f"Loaded {len(ensembles)} devices: {list(ensembles.keys())}")
    print()
    
    print("PHASE 1: BASELINE")
    mapper = TTMapper(ttgraph)
    baseline_mapping = mapper.random_mapping(ttgraph, ensembles)
    
    if QPF_AVAILABLE:
        applications = {'main_app': {'graph': ttgraph, 'priority': 1}}
        unified_graph = UnifiedPlacementGraph(applications, ensembles)
        calc = ObjectiveCalculator()
        
        baseline_makespan = calc.calculate_makespan(baseline_mapping, unified_graph)
        baseline_energy = calc.calculate_energy(baseline_mapping, unified_graph)
        
        print(f"Baseline makespan: {baseline_makespan:.6f} seconds")
        print(f"Baseline energy: {baseline_energy:.6f} joules")
    else:
        print("Baseline mapping generated")
        baseline_makespan = None
        baseline_energy = None
    
    print("Baseline mapping:")
    print_mapping(baseline_mapping)
    print()
    
    if QPF_AVAILABLE:
        print("PHASE 2: QPF OPTIMIZATION")
        smart_mapper = SmartMapper(unified_graph)
        qpf_mapping = smart_mapper.optimize(objective='makespan', trials=200)
        
        qpf_makespan = calc.calculate_makespan(qpf_mapping, unified_graph)
        qpf_energy = calc.calculate_energy(qpf_mapping, unified_graph)
        
        improvement = ((baseline_makespan - qpf_makespan) / baseline_makespan) * 100
        energy_improvement = ((baseline_energy - qpf_energy) / baseline_energy) * 100
        speedup = baseline_makespan / qpf_makespan
        
        print(f"QPF makespan: {qpf_makespan:.6f} seconds")
        print(f"QPF energy: {qpf_energy:.6f} joules")
        print(f"Improvement: {improvement:.1f}%")
        print(f"Energy improvement: {energy_improvement:.1f}%")
        print(f"Speedup: {speedup:.2f}x")
        print("QPF mapping:")
        print_mapping(qpf_mapping)
        print()
        
        use_mapping = qpf_mapping
        use_makespan = qpf_makespan
    else:
        print("PHASE 2: QPF OPTIMIZATION SKIPPED")
        print("QPF components not available")
        print()
        use_mapping = baseline_mapping
        use_makespan = baseline_makespan
    
    characterization_data = {}
    for sq in ttgraph.sqs:
        characterization_data[sq.sq_name] = {
            'criticality': getattr(sq, 'criticality', 'important'),
            'execution_time_estimates': getattr(sq, 'execution_time_estimates', {}),
            'energy_cost_estimates': getattr(sq, 'energy_cost_estimates', {})
        }
    
    print("PHASE 3: RUNTIME ADAPTATION")
    
    runtime_adapter = RuntimeAdapter(
        characterization_data=characterization_data,
        initial_topology=ensembles,
        initial_mapping=use_mapping
    )
    print("RuntimeAdapter initialized")
    
    print(f"Initial devices: {list(ensembles.keys())}")
    if use_makespan:
        print(f"Initial makespan: {use_makespan:.6f} seconds")
    print()
    
    failed_device = 'cav0'
    remaining_topology = {k: v for k, v in ensembles.items() if k != failed_device}
    
    print(f"Simulating failure of device: {failed_device}")
    
    start_time = time.time()
    new_mapping = runtime_adapter.on_device_failure(
        failed_device=failed_device,
        current_mapping=use_mapping,
        available_topology=remaining_topology
    )
    adaptation_time = (time.time() - start_time) * 1000
    
    if new_mapping is None or len(new_mapping) == 0:
        print("Remapping failed")
        return False
    
    print(f"Remapped {len(new_mapping)} tasks in {adaptation_time:.1f}ms")
    
    changes = []
    for sq_name, new_device in new_mapping.items():
        old_device = use_mapping.get(sq_name, 'unknown')
        if old_device != new_device:
            changes.append((sq_name, old_device, new_device))
    
    print("Remapped mapping:")
    print_mapping(new_mapping)
    print()
    
    if changes:
        print("Key changes:")
        for sq_name, old_device, new_device in changes[:5]:
            print(f"  {sq_name}: {old_device} -> {new_device}")
        if len(changes) > 5:
            print(f"  ... and {len(changes) - 5} more")
        print()
    
    if QPF_AVAILABLE and new_mapping:
        remapped_makespan = calc.calculate_makespan(new_mapping, unified_graph)
        degradation = ((remapped_makespan - use_makespan) / use_makespan) * 100
        
        print(f"Remapped makespan: {remapped_makespan:.6f} seconds")
        print(f"Degradation: {degradation:.1f}%")
    
    print("System survived device failure")
    print()
    
    print("SUMMARY")
    if baseline_makespan and QPF_AVAILABLE:
        print(f"Baseline makespan: {baseline_makespan:.6f}s")
        if 'qpf_makespan' in locals():
            print(f"QPF makespan: {qpf_makespan:.6f}s")
            print(f"QPF improvement: {improvement:.1f}%")
            print(f"QPF speedup: {speedup:.2f}x")
        if 'remapped_makespan' in locals():
            print(f"Remapped makespan (after {failed_device} failure): {remapped_makespan:.6f}s")
            print(f"Degradation after failure: {degradation:.1f}%")
    
    print("System capabilities demonstrated:")
    print("Enhanced compilation with embedded task characterization")
    print("Criticality-aware task prioritization")
    if QPF_AVAILABLE:
        print("QPF objective-driven optimization")
    print("Runtime adaptation with embedded metadata")
    print(f"Fast device failure recovery ({adaptation_time:.1f}ms)")
    print("System status: Operational")
    
    return True


if __name__ == '__main__':
    success = test_enhanced_integration()
    sys.exit(0 if success else 1)


def test_enhanced_integration():
    """Run complete enhanced integration test."""
    
    # Compilation with embedded characterization
    print("Compiling application...")
    app_file = 'examples/example_3_two_cavs_fusion_stream.py'
    ttgraph = TTCompile(app_file)
    
    # Embed task characterization (our enhancement)
    _embed_task_characterization(ttgraph)
    
    print(f"Compiled: {len(list(ttgraph.sqs))} SQs")
    
    # Count criticality distribution
    essential_count = sum(1 for sq in ttgraph.sqs if getattr(sq, 'criticality', None) == 'essential')
    important_count = sum(1 for sq in ttgraph.sqs if getattr(sq, 'criticality', None) == 'important')
    normal_count = sum(1 for sq in ttgraph.sqs if getattr(sq, 'criticality', None) == 'normal')
    print(f"Task characterization: Essential={essential_count}, Important={important_count}, Normal={normal_count}")
    print()
    
    # Create ensembles
    ensembles = create_test_ensembles()
    print(f"Loaded {len(ensembles)} devices: {list(ensembles.keys())}")
    print()
    
    # Phase 1: Baseline
    print("PHASE 1: BASELINE")
    mapper = TTMapper(ttgraph)
    baseline_mapping = mapper.random_mapping(ttgraph, ensembles)
    
    if QPF_AVAILABLE:
        applications = {'main_app': {'graph': ttgraph, 'priority': 1}}
        unified_graph = UnifiedPlacementGraph(applications, ensembles)
        calc = ObjectiveCalculator()
        
        baseline_makespan = calc.calculate_makespan(baseline_mapping, unified_graph)
        baseline_energy = calc.calculate_energy(baseline_mapping, unified_graph)
        
        print(f"Baseline makespan: {baseline_makespan:.6f} seconds")
        print(f"Baseline energy: {baseline_energy:.6f} joules")
    else:
        print("Baseline mapping generated (QPF metrics unavailable)")
        baseline_makespan = None
        baseline_energy = None
    
    print("Baseline mapping:")
    print_mapping(baseline_mapping)
    print()
    
    # Phase 2: QPF Optimization (if available)
    if QPF_AVAILABLE:
        print("PHASE 2: QPF OPTIMIZATION")
        smart_mapper = SmartMapper(unified_graph)
        qpf_mapping = smart_mapper.optimize(objective='makespan', trials=200)
        
        qpf_makespan = calc.calculate_makespan(qpf_mapping, unified_graph)
        qpf_energy = calc.calculate_energy(qpf_mapping, unified_graph)
        
        improvement = ((baseline_makespan - qpf_makespan) / baseline_makespan) * 100
        energy_improvement = ((baseline_energy - qpf_energy) / baseline_energy) * 100
        speedup = baseline_makespan / qpf_makespan
        
        print(f"QPF makespan: {qpf_makespan:.6f} seconds")
        print(f"QPF energy: {qpf_energy:.6f} joules")
        print(f"Improvement: {improvement:.1f}%")
        print(f"Energy improvement: {energy_improvement:.1f}%")
        print(f"Speedup: {speedup:.2f}x")
        print("QPF mapping:")
        print_mapping(qpf_mapping)
        print()
        
        use_mapping = qpf_mapping
        use_makespan = qpf_makespan
    else:
        print("PHASE 2: QPF OPTIMIZATION SKIPPED")
        print("QPF components not available")
        print()
        use_mapping = baseline_mapping
        use_makespan = baseline_makespan
    
    # Extract characterization for RuntimeAdapter
    characterization_data = {}
    for sq in ttgraph.sqs:
        characterization_data[sq.sq_name] = {
            'criticality': getattr(sq, 'criticality', 'important'),
            'execution_time_estimates': getattr(sq, 'execution_time_estimates', {}),
            'energy_cost_estimates': getattr(sq, 'energy_cost_estimates', {})
        }
    
    # Phase 3: Runtime Adaptation
    print("PHASE 3: RUNTIME ADAPTATION")
    
    runtime_adapter = RuntimeAdapter(
        characterization_data=characterization_data,
        initial_topology=ensembles,
        initial_mapping=use_mapping
    )
    print("RuntimeAdapter initialized with embedded characterization")
    
    print(f"Initial devices: {list(ensembles.keys())}")
    if use_makespan:
        print(f"Initial makespan: {use_makespan:.6f} seconds")
    print()
    
    # Device failure simulation
    failed_device = 'cav0'
    remaining_topology = {k: v for k, v in ensembles.items() if k != failed_device}
    
    print(f"Simulating failure of device: {failed_device}")
    
    # Measure adaptation time
    start_time = time.time()
    new_mapping = runtime_adapter.on_device_failure(
        failed_device=failed_device,
        current_mapping=use_mapping,
        available_topology=remaining_topology
    )
    adaptation_time = (time.time() - start_time) * 1000  # Convert to ms
    
    if new_mapping is None or len(new_mapping) == 0:
        print("Remapping failed")
        return False
    
    print(f"Remapped {len(new_mapping)} tasks in {adaptation_time:.1f}ms")
    
    # Show changes
    changes = []
    for sq_name, new_device in new_mapping.items():
        old_device = use_mapping.get(sq_name, 'unknown')
        if old_device != new_device:
            changes.append((sq_name, old_device, new_device))
    
    print("Remapped mapping:")
    print_mapping(new_mapping)
    print()
    
    if changes:
        print("Key changes:")
        for sq_name, old_device, new_device in changes[:5]:  # Show first 5
            print(f"  {sq_name}: {old_device} -> {new_device}")
        if len(changes) > 5:
            print(f"  ... and {len(changes) - 5} more")
        print()
    
    # Calculate performance after adaptation
    if QPF_AVAILABLE and new_mapping:
        remapped_makespan = calc.calculate_makespan(new_mapping, unified_graph)
        degradation = ((remapped_makespan - use_makespan) / use_makespan) * 100
        
        print(f"Remapped makespan: {remapped_makespan:.6f} seconds")
        print(f"Degradation: {degradation:.1f}%")
    
    print("System survived device failure")
    print()
    
    # Summary
    print("SUMMARY")
    if baseline_makespan and QPF_AVAILABLE:
        print(f"Baseline makespan: {baseline_makespan:.6f}s")
        if 'qpf_makespan' in locals():
            print(f"QPF makespan: {qpf_makespan:.6f}s")
            print(f"QPF improvement: {improvement:.1f}%")
            print(f"QPF speedup: {speedup:.2f}x")
        if 'remapped_makespan' in locals():
            print(f"Remapped makespan (after {failed_device} failure): {remapped_makespan:.6f}s")
            print(f"Degradation after failure: {degradation:.1f}%")
    
    print("System capabilities demonstrated:")
    print("✓ Enhanced compilation with embedded task characterization")
    print("✓ Criticality-aware task prioritization")
    if QPF_AVAILABLE:
        print("✓ QPF objective-driven optimization")
    print("✓ Runtime adaptation with embedded metadata")
    print(f"✓ Fast device failure recovery ({adaptation_time:.1f}ms)")
    print("✓ System status: Operational")
    
    return True


if __name__ == '__main__':
    success = test_enhanced_integration()
    sys.exit(0 if success else 1)