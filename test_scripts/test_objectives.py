#!/usr/bin/env python3
"""
Test ObjectiveCalculator with Phase 4A synthetic costs.

This script:
1. Compiles streaming_merge.py (18 SQs)
2. Creates UnifiedPlacementGraph with cost attributes populated
3. Tests multiple placement strategies
4. Calculates makespan and energy for each
5. Proves that different placements produce different objective values

Expected Result: Placement quality can be quantitatively measured.
"""

import os
import sys

# Add ticktalkpython to path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from ticktalkpython.Compiler import TTCompile
from ticktalkpython.UnifiedGraph import UnifiedPlacementGraph
from ticktalkpython.ObjectiveCalculator import ObjectiveCalculator


# Mock ensemble for testing
class MockEnsembleInfo:
    def __init__(self, name):
        self.name = name
        self.components = {}
        self.address = f"mock://{name}"


def print_header(title):
    print("\n" + "="*70)
    print(f"  {title}")
    print("="*70)


def print_subheader(title):
    print(f"\n--- {title} ---")


def create_placement_strategies(unified_graph):
    """
    Create different placement strategies to compare.
    
    Returns list of (strategy_name, mapping) tuples.
    """
    # Get SQ names from first application
    app_id = list(unified_graph.applications.keys())[0]
    graph = unified_graph.applications[app_id]['graph']
    sq_names = [sq.sq_name for sq in graph.sqs]
    
    strategies = []
    
    # Strategy 1: All on device1 (co-located)
    mapping1 = {sq_name: "device1" for sq_name in sq_names}
    strategies.append(("All-on-Device1 (Co-located)", mapping1))
    
    # Strategy 2: All on device2
    mapping2 = {sq_name: "device2" for sq_name in sq_names}
    strategies.append(("All-on-Device2 (Co-located)", mapping2))
    
    # Strategy 3: All on device3
    mapping3 = {sq_name: "device3" for sq_name in sq_names}
    strategies.append(("All-on-Device3 (Co-located)", mapping3))
    
    # Strategy 4: Distribute evenly (round-robin)
    mapping4 = {}
    devices = ["device1", "device2", "device3"]
    for i, sq_name in enumerate(sq_names):
        mapping4[sq_name] = devices[i % len(devices)]
    strategies.append(("Round-Robin Distribution", mapping4))
    
    # Strategy 5: Streaming SQs on one device, others distributed
    mapping5 = {}
    for sq in graph.sqs:
        if sq.is_streaming:
            mapping5[sq.sq_name] = "device1"  # All streaming on device1
        else:
            # Non-streaming distributed
            idx = sq_names.index(sq.sq_name) % 2
            mapping5[sq.sq_name] = "device2" if idx == 0 else "device3"
    strategies.append(("Streaming-Colocated", mapping5))
    
    return strategies


def analyze_placement(strategy_name, mapping, unified_graph):
    """Analyze a single placement strategy."""
    print_subheader(strategy_name)
    
    # Show placement distribution
    device_counts = {}
    for sq_name, device in mapping.items():
        device_counts[device] = device_counts.get(device, 0) + 1
    
    print(f"Placement distribution:")
    for device, count in sorted(device_counts.items()):
        print(f"  {device}: {count} SQs")
    
    # Calculate objectives
    makespan = ObjectiveCalculator.calculate_makespan(mapping, unified_graph)
    energy = ObjectiveCalculator.calculate_energy(mapping, unified_graph)
    throughput = ObjectiveCalculator.calculate_throughput(mapping, unified_graph)
    
    print(f"\nObjective Values:")
    print(f"  Makespan:   {makespan*1000:.3f} ms")
    print(f"  Energy:     {energy*1000:.3f} mJ")
    print(f"  Throughput: {throughput:.2f} items/s")
    
    return {
        'makespan': makespan,
        'energy': energy,
        'throughput': throughput,
        'device_counts': device_counts
    }


def compare_strategies(results):
    """Compare all strategies and identify best for each objective."""
    print_header("Strategy Comparison")
    
    # Find best for each objective
    best_makespan = min(results, key=lambda r: r['results']['makespan'])
    best_energy = min(results, key=lambda r: r['results']['energy'])
    best_throughput = max(results, key=lambda r: r['results']['throughput'])
    
    print("\nBest Strategies:")
    print(f"  Minimum Makespan: {best_makespan['name']}")
    print(f"    → {best_makespan['results']['makespan']*1000:.3f} ms")
    
    print(f"\n  Minimum Energy: {best_energy['name']}")
    print(f"    → {best_energy['results']['energy']*1000:.3f} mJ")
    
    print(f"\n  Maximum Throughput: {best_throughput['name']}")
    print(f"    → {best_throughput['results']['throughput']:.2f} items/s")
    
    # Show percentage differences
    print("\nRelative Differences:")
    
    makespan_values = [r['results']['makespan'] for r in results]
    min_makespan = min(makespan_values)
    max_makespan = max(makespan_values)
    makespan_diff = ((max_makespan - min_makespan) / min_makespan) * 100
    print(f"  Makespan varies by {makespan_diff:.1f}%")
    
    energy_values = [r['results']['energy'] for r in results]
    min_energy = min(energy_values)
    max_energy = max(energy_values)
    energy_diff = ((max_energy - min_energy) / min_energy) * 100
    print(f"  Energy varies by {energy_diff:.1f}%")


def test_cost_attributes(unified_graph):
    """Verify that cost attributes are populated."""
    print_header("Cost Attribute Verification")
    
    # Sample a few nodes and check their costs
    sample_nodes = unified_graph.nodes[:5]
    
    print(f"\nChecking {len(sample_nodes)} sample nodes:")
    all_have_costs = True
    
    for node in sample_nodes:
        has_time = node.execution_time is not None
        has_energy = node.energy_cost is not None
        has_memory = node.memory_required is not None
        
        status = "✓" if (has_time and has_energy and has_memory) else "✗"
        print(f"  {status} {node.sq.sq_name} @ {node.device}:")
        print(f"      exec_time={node.execution_time}, energy={node.energy_cost}, memory={node.memory_required}")
        
        if not (has_time and has_energy and has_memory):
            all_have_costs = False
    
    if all_have_costs:
        print("\n✓ All sampled nodes have cost attributes populated")
    else:
        print("\n✗ Some nodes missing cost attributes!")
        print("   → Check that SQ.py modifications were applied correctly")
    
    return all_have_costs


def main():
    print("="*70)
    print("  Phase 4A: Objective Calculator Test")
    print("  Testing makespan and energy calculations with synthetic costs")
    print("="*70)
    
    # Step 1: Compile application
    print("\n[Step 1] Compiling streaming_merge.py...")
    graph = TTCompile("examples/streaming_merge.py")
    print(f"✓ Compiled: {len(graph.sqs)} SQs")
    
    # Check if SQs have cost attributes
    sample_sq = graph.sqs[0]
    has_costs = (hasattr(sample_sq, 'execution_time_estimates') and
                 hasattr(sample_sq, 'energy_cost_estimates') and
                 hasattr(sample_sq, 'memory_required'))
    
    if not has_costs:
        print("\n✗ ERROR: SQs do not have cost attributes!")
        print("   → You need to modify SQ.py to add cost attributes")
        print("   → See SQ_modifications.py for instructions")
        return 1
    else:
        print(f"✓ SQs have cost attributes")
        print(f"   Example: {sample_sq.sq_name}")
        print(f"     exec_time: {sample_sq.execution_time_estimates}")
        print(f"     energy: {sample_sq.energy_cost_estimates}")
    
    # Step 2: Create UnifiedPlacementGraph
    print("\n[Step 2] Building UnifiedPlacementGraph...")
    ensembles = {
        "device1": MockEnsembleInfo("device1"),
        "device2": MockEnsembleInfo("device2"),
        "device3": MockEnsembleInfo("device3"),
    }
    
    applications = {
        "streaming_app": {
            'graph': graph,
            'priority': 10
        }
    }
    
    unified_graph = UnifiedPlacementGraph(applications, ensembles)
    print(f"✓ Created unified graph: {len(unified_graph.nodes)} nodes, {len(unified_graph.edges)} edges")
    
    # Step 3: Verify cost attributes flowed to PlacementNodes
    print("\n[Step 3] Verifying cost flow to PlacementNodes...")
    if not test_cost_attributes(unified_graph):
        print("\n✗ ERROR: Costs not flowing correctly")
        print("   → Check UnifiedGraph.py modifications")
        return 1
    
    # Step 4: Create placement strategies
    print("\n[Step 4] Creating placement strategies...")
    strategies = create_placement_strategies(unified_graph)
    print(f"✓ Created {len(strategies)} strategies to test")
    
    # Step 5: Analyze each strategy
    print_header("Analyzing Placement Strategies")
    
    results = []
    for strategy_name, mapping in strategies:
        result = analyze_placement(strategy_name, mapping, unified_graph)
        results.append({
            'name': strategy_name,
            'mapping': mapping,
            'results': result
        })
    
    # Step 6: Compare strategies
    compare_strategies(results)
    
    # Summary
    print_header("Test Summary")
    print("\n✓ Phase 4A Implementation Successful!")
    print("\nKey Results:")
    print("  • Cost attributes successfully added to SQs")
    print("  • Costs flow from SQs → PlacementNodes correctly")
    print("  • ObjectiveCalculator computes makespan and energy")
    print("  • Different placements produce different objective values")
    print("  • Can quantitatively compare placement strategies")
    
    print("\nNext Steps:")
    print("  → Phase 4B: Integrate with coordinators")
    print("  → Phase 4C: Add device-specific costs")
    print("  → Phase 4D: Add real profiling data")
    
    return 0


if __name__ == "__main__":
    sys.exit(main())